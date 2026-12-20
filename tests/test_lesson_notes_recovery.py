from __future__ import annotations

import hashlib
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.transcript_service import AIContext, TranscriptError, TranscriptService
from sjtu_learning_assistant.transcript_notes import PROMPT_VERSION
from tests.test_transcript_notes import NotesClient, RAW, SOURCE


class LessonNotesRecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "transcripts"
        self.client = NotesClient()
        self.context = lambda: AIContext(self.client, "deepseek-chat", "endpoint", True)
        self.service = TranscriptService(
            self.root, autostart_worker=False, notes_auto_recovery=True,
            ai_context_provider=self.context,
            subtitle_fetcher=lambda _: self.fail("讲稿恢复不得重新下载字幕"),
        )
        self.addCleanup(self.service.close)
        self.directory = self.service._video_dir(SOURCE)
        self.directory.mkdir()
        # 与生产原稿存储一致，哈希和落盘使用同一字节，避免 Windows 文本换行转换。
        raw_bytes = RAW.encode("utf-8")
        (self.directory / "raw.vtt").write_bytes(raw_bytes)
        raw_hash = hashlib.sha256(raw_bytes).hexdigest()
        self.manifest = {
            "source": {"source_id": SOURCE}, "course": {"id": "12", "name": "经济学"},
            "video": {"title": "第三讲"}, "raw_sha256": raw_hash,
            "status": "raw_ready", "artifacts": {},
        }
        self.service._save_lesson_notes(self.directory, self.manifest, RAW)
        self.manifest["lesson_notes"].update(
            error_code="timeout", auto_paused=True, attempts=8, recovery_epoch=3,
            fingerprint=hashlib.sha256((PROMPT_VERSION + "deepseek-chat" + "endpoint" + raw_hash).encode()).hexdigest(),
        )
        self.save()

    def save(self):
        self.service._write_json(self.directory / "manifest.json", self.manifest)

    def current(self):
        return self.service._read_json(self.directory / "manifest.json")

    def test_transient_retry_preserves_paid_checkpoints_attempts_and_epoch(self):
        checkpoint = self.directory / "lesson-checkpoints" / "provider" / "reserved.json"
        self.service._write_json(checkpoint, {"reserved": True, "approved": True})
        previous = checkpoint.read_bytes()
        result = self.service.retry_lesson_notes(SOURCE, "transient-001")
        self.assertEqual("queued", result["status"])
        notes = self.current()["lesson_notes"]
        self.assertEqual(8, notes["attempts"])
        self.assertEqual(3, notes["recovery_epoch"])
        self.assertFalse(notes["auto_paused"])
        self.assertEqual(previous, checkpoint.read_bytes())
        self.assertEqual([], list((self.root / "batches").iterdir()))
        self.assertTrue(self.service._notes_wake.is_set())

    def test_repeated_request_and_restart_do_not_reopen_completed_summary(self):
        self.service.retry_lesson_notes(SOURCE, "transient-002")
        self.service._backfill_next_lesson()
        self.assertEqual("completed", self.current()["lesson_notes"]["status"])
        before = (self.directory / "manifest.json").read_bytes()
        resumed = TranscriptService(self.root, autostart_worker=False, ai_context_provider=self.context)
        self.addCleanup(resumed.close)
        result = resumed.retry_lesson_notes(SOURCE, "transient-002")
        self.assertTrue(result["replayed"])
        self.assertEqual(before, (self.directory / "manifest.json").read_bytes())
        with self.assertRaises(TranscriptError):
            resumed.retry_lesson_notes(SOURCE, "transient-002", content_recovery=True)

    def test_validation_requires_explicit_bounded_content_recovery(self):
        self.manifest["lesson_notes"]["error_code"] = "validation"
        self.save()
        blocked = self.service.retry_lesson_notes(SOURCE, "validation-001")
        self.assertEqual("failure_requires_review", blocked["code"])
        queued = self.service.retry_lesson_notes(SOURCE, "validation-002", content_recovery=True)
        self.assertEqual("content_review", queued["code"])
        with patch("sjtu_learning_assistant.transcript_service.compile_summary", side_effect=ValueError("课堂总结来源审校未通过")) as compiler:
            self.service._backfill_next_lesson()
        self.assertTrue(compiler.call_args.kwargs["content_recovery"])
        self.assertEqual(3, compiler.call_args.kwargs["recovery_epoch"])
        self.assertEqual("pending", self.current()["lesson_notes"]["status"])
        self.assertTrue(self.current()["lesson_notes"]["auto_paused"])
        self.assertFalse((self.directory / "lecture-summary.md").exists())

    def test_explicit_content_retry_publishes_only_after_real_source_review(self):
        self.manifest["lesson_notes"].update(error_code="validation", attempts=2)
        self.save()
        self.service.retry_lesson_notes(SOURCE, "validation-003", content_recovery=True)
        self.service._backfill_next_lesson()
        current = self.current()
        self.assertEqual("completed", current["lesson_notes"]["status"])
        self.assertTrue(any("task" in call for call in self.client.calls))
        self.assertIn("citation-block-v3", current["lesson_notes"]["report"]["content_recovery"])
        self.assertEqual(RAW, (self.directory / "raw.vtt").read_text(encoding="utf-8"))
        self.assertEqual([], list((self.root / "batches").iterdir()))

    def test_source_hash_and_manual_edits_block_without_model_call(self):
        (self.directory / "raw.vtt").write_bytes((RAW + "改动").encode("utf-8"))
        self.assertEqual("source_hash_mismatch", self.service.retry_lesson_notes(SOURCE, "bad-source-001")["code"])
        (self.directory / "raw.vtt").write_bytes(RAW.encode("utf-8"))
        lesson = self.directory / "lesson.md"
        manual = lesson.read_text(encoding="utf-8") + "\n人工补充"
        lesson.write_text(manual, encoding="utf-8")
        self.assertEqual("user_modified", self.service.retry_lesson_notes(SOURCE, "manual-note-001")["code"])
        self.assertEqual(manual, lesson.read_text(encoding="utf-8"))
        self.assertEqual([], self.client.calls)

    def test_changed_raw_newline_bytes_remain_blocked_without_normalizing_hash(self):
        raw = self.directory / "raw.vtt"
        self.assertEqual(RAW.encode("utf-8"), raw.read_bytes())
        modified = RAW.replace("\n", "\r\n").encode("utf-8")
        self.assertNotEqual(self.manifest["raw_sha256"], hashlib.sha256(modified).hexdigest())
        raw.write_bytes(modified)
        lesson = (self.directory / "lesson.md").read_bytes()
        result = self.service.retry_lesson_notes(SOURCE, "changed-newlines-001")
        self.assertEqual("blocked", result["status"])
        self.assertEqual("source_hash_mismatch", result["code"])
        self.assertEqual(modified, raw.read_bytes())
        self.assertEqual(lesson, (self.directory / "lesson.md").read_bytes())
        self.assertEqual([], self.client.calls)

    def test_authentication_and_unknown_failures_are_not_retried(self):
        for index, code in enumerate(("authentication", "storage", "rate_limit_or_quota", "task_error")):
            self.manifest["lesson_notes"]["error_code"] = code
            self.save()
            result = self.service.retry_lesson_notes(SOURCE, f"blocked-{index:03}", content_recovery=True)
            self.assertEqual("failure_requires_review", result["code"])
        self.assertEqual([], self.client.calls)

    def test_missing_completed_summary_is_queued_and_backfilled(self):
        self.service.retry_lesson_notes(SOURCE, "missing-summary-000")
        self.service._backfill_next_lesson()
        self.assertEqual("completed", self.current()["lesson_notes"]["status"])
        (self.directory / "lecture-summary.md").unlink()
        result = self.service.retry_lesson_notes(SOURCE, "missing-summary-001")
        self.assertEqual("queued", result["status"])
        self.service._backfill_next_lesson()
        self.assertTrue((self.directory / "lecture-summary.md").is_file())

    def test_new_request_ids_do_not_refill_manual_recovery_budget(self):
        self.assertEqual("queued", self.service.retry_lesson_notes(SOURCE, "budget-001")["status"])
        self.assertEqual("queued", self.service.retry_lesson_notes(SOURCE, "budget-002")["status"])
        result = self.service.retry_lesson_notes(SOURCE, "budget-003")
        self.assertEqual("manual_recovery_limit", result["code"])
        self.assertEqual(8, self.current()["lesson_notes"]["attempts"])
        self.assertEqual(3, self.current()["lesson_notes"]["recovery_epoch"])

    def test_invalid_identity_and_unsafe_path_are_rejected(self):
        for source, request in (("../private", "request-001"), (SOURCE, "../escape"), (SOURCE, "short")):
            with self.subTest(source=source), self.assertRaises(TranscriptError):
                self.service.retry_lesson_notes(source, request)
        self.directory.rename(self.directory.with_name("saved"))
        self.directory.symlink_to(self.directory.with_name("saved"), target_is_directory=True)
        with self.assertRaises(TranscriptError):
            self.service.retry_lesson_notes(SOURCE, "symlink-001")

    def test_dashboard_wrapper_invokes_only_the_lightweight_capability(self):
        dashboard = DashboardService.__new__(DashboardService)
        dashboard._client_lock = threading.RLock()
        dashboard._transcript_service_instance = self.service
        result = dashboard.transcript_lesson_notes_retry(SOURCE, "dashboard-001")
        self.assertEqual("queued", result["status"])
        self.assertEqual([], list((self.root / "batches").iterdir()))


if __name__ == "__main__":
    unittest.main()
