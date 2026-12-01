"""用真实 HTTP 适配器和 SQLite 验证局部拒绝、检查点及失败恢复。"""
import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

import sync_data_to_db as sync
from sjtu_learning_assistant.canvas_sync import CanvasCheckError
from sjtu_learning_assistant.diagnostic_bundle import DiagnosticBundleService
from sjtu_learning_assistant.models import Base, Course, CourseFile, SyncState
from sjtu_learning_assistant.repository import persist_canvas_data
from sjtu_learning_assistant.sync_diagnostics import diagnostic_run


@pytest.fixture
def engine():
    value = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(value)
    yield value
    value.dispose()


def courses():
    return [{"id": i, "name": f"合成课程{i}", "course_code": str(i)} for i in range(1, 14)]


def run(engine, *, denied=401, probe=200, fail_resource="files", log=None, skipped=()):
    calls = []
    def respond(request):
        calls.append(request.url.path)
        if request.url.path == "/api/v1/courses":
            if request.url.params.get("per_page") == "1":
                return httpx.Response(probe, json=[])
            return httpx.Response(200, json=courses())
        if denied is not None and request.url.path == f"/api/v1/courses/3/{fail_resource}":
            return httpx.Response(denied, json={"errors": [{"message": "private server body"}]})
        if request.url.path.endswith("/files"):
            source = int(request.url.path.split("/")[-2])
            return httpx.Response(200, json=[{"id": source * 100, "filename": "fixture.pdf"}], headers={"ETag": f"etag-{source}"})
        return httpx.Response(200, json=[])
    def client(*args):
        return httpx.Client(base_url="https://oc.sjtu.edu.cn", transport=httpx.MockTransport(respond), trust_env=False)
    with patch.object(sync, "build_http_client", side_effect=client), patch("sjtu_learning_assistant.course_material_sync.sync_historical_materials", return_value={"courses": 0, "files": 0, "issues": []}), diagnostic_run(log):
        return sync.sync_canvas(engine, saved_token="fixture", notify=False, download=False, skipped_course_ids=skipped), calls


def test_third_course_local_401_keeps_cache_and_finishes_other_courses(engine, tmp_path):
    persist_canvas_data(engine, raw_courses=[courses()[2]], announcements_by_course={}, assignments_by_course={},
                        files_by_course={"3": [{"id": 300, "filename": "old.pdf"}]}, file_cursors={"3": "old-etag"})
    result, calls = run(engine, log=tmp_path / "stages.jsonl")
    assert result["status"] == "partial"
    assert result["issues"] == [{"course_id": "3", "resource": "files", "http": 401}]
    assert "/api/v1/courses/13/files" in calls
    with Session(engine) as db:
        assert len(db.scalars(select(Course)).all()) == 13
        assert db.scalar(select(CourseFile).where(CourseFile.source_id == "300")).filename == "old.pdf"
        assert db.scalar(select(SyncState).where(SyncState.resource == "course:3:files")).cursor == "old-etag"
        scope = db.scalar(select(SyncState).where(SyncState.resource == "courses"))
        assert len(json.loads(scope.cursor)["course_ids"]) == 13
    exported = DiagnosticBundleService._stage_metadata((tmp_path / "stages.jsonl").read_text())
    assert '"course_id": 3' in exported and '"authorization_scope": "resource"' in exported
    assert "private server body" not in exported and "Authorization" not in exported


@pytest.mark.parametrize("probe", [401, 429, 500])
def test_global_or_unconfirmed_auth_stops_but_keeps_prior_checkpoints(engine, tmp_path, probe):
    persist_canvas_data(engine, raw_courses=[{"id": 99, "name": "旧范围"}], announcements_by_course={}, assignments_by_course={})
    with Session(engine) as db:
        before = db.scalar(select(SyncState).where(SyncState.resource == "courses"))
        old_cursor, old_success = before.cursor, before.last_success_at
    with pytest.raises(CanvasCheckError) as caught:
        run(engine, probe=probe, log=tmp_path / "stages.jsonl")
    assert caught.value.status_code == probe
    with Session(engine) as db:
        assert {row.source_id for row in db.scalars(select(Course)).all()} == {"99", "1", "2"}
        state = db.scalar(select(SyncState).where(SyncState.resource == "courses"))
        assert (state.cursor, state.last_success_at) == (old_cursor, old_success)
    rows = [json.loads(line) for line in (tmp_path / "stages.jsonl").read_text().splitlines()]
    assert not any(row["stage"] == "persist" for row in rows)


@pytest.mark.parametrize("status", [403, 404])
def test_hidden_resource_needs_no_auth_probe(engine, tmp_path, status):
    result, calls = run(engine, denied=status, log=tmp_path / "stages.jsonl")
    assert result["status"] == "partial"
    assert calls.count("/api/v1/courses") == 1


def test_folder_failure_does_not_discard_successful_file_list(engine, tmp_path):
    result, _ = run(engine, denied=403, fail_resource="folders", log=tmp_path / "stages.jsonl")
    assert result["issues"][0]["resource"] == "folders"
    with Session(engine) as db:
        assert db.scalar(select(CourseFile).where(CourseFile.source_id == "300")) is not None
        assert db.scalar(select(SyncState).where(SyncState.resource == "course:3:files")).cursor == "etag-3"


def test_retry_after_permission_recovers_updates_missing_resource_without_duplicates(engine, tmp_path):
    run(engine, log=tmp_path / "first.jsonl")
    result, _ = run(engine, denied=None, log=tmp_path / "retry.jsonl")
    assert result["status"] == "completed" and result["issues"] == []
    with Session(engine) as db:
        assert len(db.scalars(select(Course)).all()) == 13
        assert len(db.scalars(select(CourseFile)).all()) == 13
        assert db.scalar(select(SyncState).where(SyncState.resource == "course:3:files")).cursor == "etag-3"


def test_manual_skip_makes_no_course_resource_requests_and_can_be_reversed(engine, tmp_path):
    result, calls = run(engine, skipped=("3",), log=tmp_path / "skip.jsonl")
    assert result["courses"] == 12 and result["skipped_courses"] == ["3"]
    assert result["issues"] == []
    assert not any(path.startswith("/api/v1/courses/3/") for path in calls)
    result, calls = run(engine, denied=None, log=tmp_path / "restore.jsonl")
    assert result["courses"] == 13 and "/api/v1/courses/3/files" in calls


def test_skipped_courses_setting_round_trips_and_old_settings_preserve_consent(tmp_path):
    from sjtu_learning_assistant.local_settings import SettingsError, SettingsStore
    store = SettingsStore(tmp_path / "settings.json")
    store.update({"canvas_skipped_course_ids": [3, "3", "7"], "recording_asr_enabled": True, "recording_asr_paused": False})
    assert store.load().canvas_skipped_course_ids == ("3", "7")
    for invalid in (True, [True], ["../3"], [0]):
        with pytest.raises(SettingsError): store.update({"canvas_skipped_course_ids": invalid})
    old = json.loads(store.path.read_text())
    old.pop("canvas_skipped_course_ids")
    store.path.write_text(json.dumps(old))
    restored = store.load()
    assert restored.canvas_skipped_course_ids == () and restored.recording_asr_enabled and not restored.recording_asr_paused
