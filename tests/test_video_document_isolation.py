from __future__ import annotations

import hashlib
from unittest.mock import Mock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from desktop_app import DesktopBridge
from sjtu_learning_assistant.dashboard_service import DashboardError, DashboardService
from sjtu_learning_assistant.models import Base, Course
from sjtu_learning_assistant.transcript_service import TranscriptError, TranscriptService


SOURCE = "sjtu-video:12:99"
LECTURE = "# 已归档课堂讲义\n\n这份讲义仍可以阅读。\n"


@pytest.fixture
def local_video(tmp_path):
    forbidden = Mock(side_effect=AssertionError("本测试禁止网络或AI调用"))
    transcripts = TranscriptService(
        tmp_path / "transcripts", memory_root=tmp_path / "memory",
        autostart_worker=False, enable_phase1=False,
        subtitle_fetcher=forbidden, ai_context_provider=forbidden,
    )
    directory = transcripts._video_dir(SOURCE)
    directory.mkdir()
    raw = b"not webvtt"
    lecture = LECTURE.encode("utf-8")
    (directory / "raw.vtt").write_bytes(raw)
    (directory / "lecture-summary.md").write_bytes(lecture)
    raw_hash = hashlib.sha256(raw).hexdigest()
    manifest = {
        "source": {"source_id": SOURCE}, "status": "raw_ready", "raw_sha256": raw_hash,
        "artifacts": {
            "raw_vtt": {"path": "raw.vtt", "sha256": raw_hash},
            "lesson_summary": {"path": "lecture-summary.md", "sha256": hashlib.sha256(lecture).hexdigest()},
        },
    }
    transcripts._write_json(directory / "manifest.json", manifest)
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(Course(source_id="12", name="测试课程", raw_data={}))
        session.commit()
    dashboard = DashboardService(engine, archive_root=tmp_path / "archive")
    dashboard._transcript_service_instance = transcripts
    yield dashboard, transcripts, directory, manifest
    forbidden.assert_not_called()
    transcripts.close()
    engine.dispose()


def test_ready_lecture_survives_invalid_subtitle_with_explicit_failure_through_bridge(local_video):
    dashboard, transcripts, _directory, _manifest = local_video
    assert transcripts.learning_document(SOURCE)["content"] == LECTURE
    response = DesktopBridge(dashboard).invoke("transcript_learning_segments", {"course_id": 12, "source_id": SOURCE})
    assert response["ok"], response
    result = response["data"]
    assert result["document"]["content"] == LECTURE
    assert result["segments"] == result["available_ranges"] == []
    assert result["status"] == "empty"
    assert result["processing_state"] == "failed"
    assert result["stage"] == "subtitle"
    assert result["error_code"] == "local_subtitle_corrupt"
    assert "重新获取字幕" in result["error_message"]
    assert result["is_processing"] is result["auto_retryable"] is result["processing_done"] is False
    assert result["retryable"] is True


@pytest.mark.parametrize("unusable", ["missing", "hash_mismatch"])
def test_invalid_or_missing_lecture_cannot_bypass_subtitle_failure(local_video, unusable):
    dashboard, transcripts, directory, manifest = local_video
    if unusable == "missing":
        (directory / "lecture-summary.md").unlink()
    elif unusable == "hash_mismatch":
        (directory / "lecture-summary.md").write_text("被改写的未核验讲义", encoding="utf-8")
    assert transcripts.learning_document(SOURCE)["status"] != "ready"
    with pytest.raises(DashboardError, match="重新获取字幕"):
        dashboard.transcript_learning_segments(12, SOURCE)


def test_wrong_source_lecture_never_exposes_content(local_video):
    dashboard, transcripts, directory, manifest = local_video
    manifest["source"]["source_id"] = "sjtu-video:12:100"
    transcripts._write_json(directory / "manifest.json", manifest)
    result = dashboard.transcript_learning_segments(12, SOURCE)
    assert result["document"]["status"] == "error"
    assert "content" not in result["document"]
    assert result["segments"] == []


def test_foreign_course_is_rejected_before_any_document_or_segment_read(local_video):
    dashboard, transcripts, _directory, _manifest = local_video
    with patch.object(transcripts, "learning_document") as document, patch.object(transcripts, "learning_segments") as segments:
        with pytest.raises(DashboardError, match="不属于当前课程"):
            dashboard.transcript_learning_segments(12, "sjtu-video:13:99")
        document.assert_not_called()
        segments.assert_not_called()


@pytest.mark.parametrize("error", [TranscriptError("未知分段读取错误"), RuntimeError("未知实现错误")])
def test_unrelated_errors_are_not_hidden_by_ready_lecture(local_video, error):
    dashboard, transcripts, _directory, _manifest = local_video
    with patch.object(transcripts, "learning_segments", side_effect=error), patch.object(transcripts, "learning_document", wraps=transcripts.learning_document) as document:
        with pytest.raises((DashboardError, RuntimeError), match="未知"):
            dashboard.transcript_learning_segments(12, SOURCE)
        document.assert_not_called()


def test_normal_segment_result_retains_processing_and_document(local_video):
    dashboard, transcripts, _directory, _manifest = local_video
    original = {"status": "processing", "segments": [], "is_processing": True, "processing_state": "processing"}
    with patch.object(transcripts, "learning_segments", return_value=original.copy()) as segments:
        result = dashboard.transcript_learning_segments(12, SOURCE)
    assert {key: result[key] for key in original} == original
    assert result["document"]["content"] == LECTURE
    segments.assert_called_once_with(SOURCE)
