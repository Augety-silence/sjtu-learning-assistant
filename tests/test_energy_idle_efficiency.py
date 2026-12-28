"""Regression tests ensuring idle background workers avoid high-frequency polling and disk churn."""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from sjtu_learning_assistant.desktop_instance import DesktopInstance
from sjtu_learning_assistant.facility_monitor import FacilityMonitorService
from sjtu_learning_assistant.recording_asr_service import RecordingASRService
from sjtu_learning_assistant.transcript_service import (
    AIContext,
    NOTES_CONTRACT,
    NOTES_PROMPT_VERSION,
    TranscriptService,
    _sha256,
)


def test_transcript_service_caches_unchanged_batches_and_backs_off_when_idle(tmp_path):
    now = [datetime(2026, 12, 28, 0, 0, tzinfo=timezone.utc)]
    service = TranscriptService(
        tmp_path / "transcripts",
        memory_root=tmp_path / "memory",
        autostart_worker=False,
        now_provider=lambda: now[0],
    )
    try:
        # Seed 25 terminal batches directly on disk.
        batches_dir = service.root / "batches"
        for idx in range(25):
            bid = f"{idx:032x}"
            payload = {
                "id": bid,
                "status": "completed",
                "source_only": False,
                "created_at": f"2026-12-27T00:00:{idx:02d}+00:00",
                "updated_at": f"2026-12-27T00:00:{idx:02d}+00:00",
                "jobs": [{"id": f"{idx + 100:032x}", "source_id": f"c1:v{idx}", "status": "completed"}],
            }
            (batches_dir / f"{bid}.json").write_text(json.dumps(payload), encoding="utf-8")

        read_calls = [0]
        orig_read = service._read_json

        def counted_read(path: Path):
            read_calls[0] += 1
            return orig_read(path)

        with patch.object(service, "_read_json", side_effect=counted_read):
            first = service._all_batches()
            assert len(first) == 25
            assert read_calls[0] == 25

            # Second read with unchanged files must hit stat cache (0 file opens).
            second = service._all_batches()
            assert len(second) == 25
            assert read_calls[0] == 25

            # Idle worker wait must back off to >= 60s instead of 1s/2s.
            assert service._next_worker_wait(source_only=False) == 60.0
            assert service._next_worker_wait(source_only=True) == 60.0
            assert read_calls[0] == 25

            # Waiting batch with future retry computes exact bounded delay.
            waiting_id = f"{999:032x}"
            waiting = {
                "id": waiting_id,
                "status": "waiting_remote",
                "source_only": False,
                "created_at": "2026-12-28T00:00:00+00:00",
                "updated_at": "2026-12-28T00:00:00+00:00",
                "jobs": [
                    {
                        "id": f"{1999:032x}",
                        "source_id": "c1:v999",
                        "status": "waiting_remote",
                        "next_retry_at": (now[0] + timedelta(seconds=12)).isoformat(),
                    }
                ],
            }
            service._write_json(batches_dir / f"{waiting_id}.json", waiting)
            wait = service._next_worker_wait(source_only=False)
            assert 11.0 <= wait <= 13.0
    finally:
        service.close()


def test_transcript_notes_backfill_avoids_re_reading_completed_manifests_and_backs_off(tmp_path):
    now = [datetime(2026, 12, 28, 0, 0, tzinfo=timezone.utc)]
    ai_ctx = AIContext(object(), "qwen-plus", "ep-hash", True)
    service = TranscriptService(
        tmp_path / "transcripts",
        memory_root=tmp_path / "memory",
        autostart_worker=False,
        ai_context_provider=lambda: ai_ctx,
        now_provider=lambda: now[0],
        notes_workers=3,
    )
    try:
        videos_root = service.root / "videos"
        raw_text = "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nHello\n"
        raw_sha = _sha256(raw_text.encode("utf-8"))
        for idx in range(15):
            vid_dir = videos_root / f"{idx + 1:032x}"
            vid_dir.mkdir(parents=True)
            (vid_dir / "raw.vtt").write_text(raw_text, encoding="utf-8")
            manifest = {
                "status": "completed",
                "raw_sha256": raw_sha,
                "artifacts": {"lesson": {"path": "lesson.md"}},
                "lesson_notes": {
                    "contract": NOTES_CONTRACT,
                    "status": "completed",
                    "prompt_version": NOTES_PROMPT_VERSION,
                    "raw_sha256": raw_sha,
                },
            }
            (vid_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        read_calls = [0]
        lock_calls = [0]
        orig_read = service._read_json
        orig_lock = service._lesson_lock

        def counted_read(path: Path):
            read_calls[0] += 1
            return orig_read(path)

        def counted_lock(directory: Path):
            lock_calls[0] += 1
            return orig_lock(directory)

        with (
            patch.object(service, "_read_json", side_effect=counted_read),
            patch.object(service, "_lesson_lock", side_effect=counted_lock),
        ):
            service._next_notes_scan = 0.0
            service._backfill_next_lesson()
            # First scan reads each manifest exactly once (not 4x!) and acquires 0 locks.
            assert read_calls[0] == 15
            assert lock_calls[0] == 0
            assert service._last_notes_wait == 60.0

            # Second idle scan hits stat cache: 0 reads, 0 locks, still 60s backoff.
            service._next_notes_scan = 0.0
            service._backfill_next_lesson()
            assert read_calls[0] == 15
            assert lock_calls[0] == 0
            assert service._last_notes_wait == 60.0
    finally:
        service.close()


def test_recording_asr_caches_unchanged_jobs_and_backs_off_when_idle(tmp_path):
    settings = SimpleNamespace(
        archive_root=str(tmp_path / "archive"),
        asr_enabled=False,
        asr_paused=False,
        asr_provider="siliconflow",
    )
    (tmp_path / "archive").mkdir()
    svc = RecordingASRService(
        settings=lambda: settings,
        discover_sources=lambda: [],
        fetch_subtitles=lambda _sid: None,
        fetch_playback=lambda _sid: None,
        key_provider=lambda: "",
        markdown_root=lambda: tmp_path / "archive" / "Knowledge Markdown",
        root=tmp_path / "asr",
    )
    try:
        for idx in range(10):
            sid = f"sjtu-video:101:{idx + 1}"
            jdir = svc._directory(sid)
            jdir.mkdir(parents=True, exist_ok=True)
            job = {
                "source_id": sid,
                "course_id": "101",
                "course_name": "Test",
                "title": f"L{idx}",
                "term_name": "2026-2027 Fall",
                "state": "completed",
                "attempts": 0,
                "request_count": 0,
                "chunks": [],
            }
            (jdir / "job.json").write_text(json.dumps(job), encoding="utf-8")

        jobs1 = svc._load_jobs()
        assert len(jobs1) == 10
        assert len(svc._jobs_cache) == 10

        with patch("sjtu_learning_assistant.recording_asr_service._read", side_effect=AssertionError("should use cache")):
            jobs2 = svc._load_jobs()
            assert len(jobs2) == 10

        assert svc._next_wait_seconds(jobs2, allow_network=False) == 30.0

        # Future local retry computes exact bounded delay.
        future_job = {
            "source_id": "sjtu-video:101:999",
            "state": "publication_error",
            "next_local_retry_at": time.time() + 8.0,
            "chunks": [{"state": "response_saved"}],
        }
        wait = svc._next_wait_seconds([future_job], allow_network=False)
        assert 6.0 <= wait <= 9.0
    finally:
        svc.close()


def test_transcript_notes_backfill_skips_corrupt_artifacts_without_blocking_others(tmp_path):
    service = TranscriptService(
        tmp_path / "transcripts",
        memory_root=tmp_path / "memory",
        autostart_worker=False,
    )
    try:
        videos = service.root / "videos"
        raw = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nhello\n"
        digest = _sha256(raw.encode("utf-8"))
        broken = videos / ("1" * 32)
        broken.mkdir(parents=True)
        (broken / "raw.vtt").write_text(raw, encoding="utf-8")
        broken_manifest = json.dumps(
            {"status": "completed", "raw_sha256": digest, "artifacts": ["sync-conflict"]}
        )
        (broken / "manifest.json").write_text(broken_manifest, encoding="utf-8")
        healthy = videos / ("2" * 32)
        healthy.mkdir(parents=True)
        (healthy / "raw.vtt").write_text(raw, encoding="utf-8")
        (healthy / "manifest.json").write_text(
            json.dumps({"status": "completed", "raw_sha256": digest, "artifacts": {}}),
            encoding="utf-8",
        )
        service._next_notes_scan = 0.0
        service._backfill_next_lesson()
        assert (healthy / "lesson.md").is_file()
        assert (broken / "manifest.json").read_text(encoding="utf-8") == broken_manifest
        assert service._last_notes_wait == 1.0
    finally:
        service.close()


def test_recording_asr_save_invalidates_cached_job_even_with_unchanged_stat(tmp_path):
    settings = SimpleNamespace(
        archive_root=str(tmp_path / "archive"),
        recording_asr_enabled=True,
        recording_asr_paused=False,
        asr_provider="siliconflow",
    )
    (tmp_path / "archive").mkdir()
    svc = RecordingASRService(
        settings=lambda: settings,
        discover_sources=lambda: [],
        fetch_subtitles=lambda _sid: None,
        fetch_playback=lambda _sid: None,
        key_provider=lambda: "",
        markdown_root=lambda: tmp_path / "archive" / "Knowledge Markdown",
        root=tmp_path / "asr",
    )
    try:
        source_id = "sjtu-video:101:1"
        directory = svc._directory(source_id)
        directory.mkdir(parents=True)
        path = directory / "job.json"
        job = {
            "source_id": source_id,
            "course_id": "101",
            "course_name": "Test",
            "title": "L",
            "term_name": "T",
            "state": "failed",
            "attempts": 0,
            "request_count": 0,
            "chunks": [],
        }
        path.write_text(json.dumps(job), encoding="utf-8")
        before = path.lstat()
        assert svc._load_jobs()[0]["state"] == "failed"
        job["state"] = "completed"
        svc._save(job)
        original_lstat = Path.lstat

        def coarse_lstat(self):
            info = original_lstat(self)
            if self == path:
                return SimpleNamespace(
                    st_mode=info.st_mode,
                    st_mtime_ns=before.st_mtime_ns,
                    st_size=before.st_size,
                )
            return info

        with patch.object(Path, "lstat", coarse_lstat):
            loaded = svc._load_jobs()
        assert loaded[0]["state"] == "completed"
    finally:
        svc.close()


def test_facility_monitor_backs_off_when_no_active_tasks(tmp_path):
    now = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
    monitor = FacilityMonitorService(
        tmp_path / "monitor",
        availability=lambda *_a, **_k: {"status": "monitoring", "available": False},
        booking=lambda *_a, **_k: {"status": "failed"},
        now=lambda: now,
    )
    try:
        assert monitor.tick() == 60.0
    finally:
        monitor.close()


def test_desktop_instance_watch_wakes_promptly_and_closes_cleanly(tmp_path):
    owner = DesktopInstance(tmp_path)
    assert owner.acquire() is True
    shown = threading.Event()
    try:
        owner.watch(shown.set)
        second = DesktopInstance(tmp_path)
        assert second.acquire() is False
        assert shown.wait(1.5), "watch did not consume activation request promptly"
        started = time.monotonic()
        owner.close()
        assert time.monotonic() - started < 0.8
    finally:
        owner.close()
