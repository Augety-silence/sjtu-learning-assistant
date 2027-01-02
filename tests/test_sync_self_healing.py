"""Regression tests for sync self-healing and accurate progress reporting."""
from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from office_fixtures import build_pdf, build_pptx
from sjtu_learning_assistant.course_markdown_sync import CourseMarkdownSync
from sjtu_learning_assistant.course_sync_recovery import issue_items
from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.knowledge_documents import compilation_fingerprint, digest
from sjtu_learning_assistant.local_settings import LocalSettings
from sjtu_learning_assistant.markdown_progress import course_progress
from sjtu_learning_assistant.transcript_service import TranscriptService


class SyncSelfHealingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.source = self.root / "archive"
        self.source.mkdir()
        self.target = self.source / "Knowledge Markdown"
        self.marker = self.target / "99_System" / "Course-Sync.json"

    def _pdf(self, rel: str, pages: tuple[str, ...]) -> Path:
        path = self.source / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        return build_pdf(path, pages)

    def test_stale_failed_recovery_on_completed_item_is_auto_cleared_and_never_shown(self):
        pdf = self._pdf("管理会计/chapter8.pdf", ("Pricing decisions and markup.",))
        relative = pdf.relative_to(self.source).as_posix()
        mirror = self.target / "Courses" / (relative + ".md")
        mirror.parent.mkdir(parents=True, exist_ok=True)
        mirror.write_text("# chapter8\n\nPricing decisions.", encoding="utf-8")
        mirror_hash = digest(mirror.read_bytes())
        source_hash = digest(pdf.read_bytes())
        fp = compilation_fingerprint(source_hash)

        state = {
            "version": 1,
            "source_root": str(self.source),
            "quota": {"day": "2027-01-02", "used": 0},
            "items": {
                relative: {
                    "status": "completed",
                    "text_ready": True,
                    "mirror_hash": mirror_hash,
                    "source_hash": source_hash,
                    "fingerprint": fp,
                    "error": None,
                    "last_recovery": {
                        "request_id": "old-failed-req",
                        "action": "retry",
                        "status": "failed",
                        "phase": "failed",
                        "error": "精炼总结来源审校未通过；草稿与旧正式稿均保留。",
                    },
                }
            },
        }
        # Even before a worker cycle runs, issue_items filters stale failed recovery on completed/retained items.
        self.assertEqual([], issue_items(state))
        retained_state = {
            "items": {
                "book.pdf": {
                    "status": "retained",
                    "text_ready": True,
                    "mirror_hash": mirror_hash,
                    "auto_paused": True,
                    "last_recovery": {"status": "failed", "action": "retry"},
                }
            }
        }
        self.assertEqual([], issue_items(retained_state))

        self.marker.parent.mkdir(parents=True, exist_ok=True)
        self.marker.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        settings = LocalSettings(archive_root=str(self.source), course_markdown_enabled=True, ai_enabled=False)
        worker = CourseMarkdownSync(lambda: settings, lambda: [pdf], Mock(), today=lambda: "2027-01-02")
        self.addCleanup(worker.close)
        worker.run_once()

        saved = json.loads(self.marker.read_text(encoding="utf-8"))["items"][relative]
        self.assertEqual("completed", saved["status"])
        self.assertNotIn("last_recovery", saved)
        self.assertNotIn("error", saved)
        self.assertEqual([], worker.status()["issue_items"])

    def test_oversized_valid_pptx_auto_extracts_local_text_without_error(self):
        pptx = self.source / "数据库原理" / "week15.pptx"
        pptx.parent.mkdir(parents=True, exist_ok=True)
        build_pptx(pptx)
        relative = pptx.relative_to(self.source).as_posix()
        self.marker.parent.mkdir(parents=True, exist_ok=True)
        self.marker.write_text(
            json.dumps(
                {
                    "version": 1,
                    "source_root": str(self.source),
                    "quota": {"day": "2027-01-02", "used": 0},
                    "items": {
                        relative: {
                            "status": "failed",
                            "text_ready": False,
                            "error": "原件超过 100 MiB，已停止视觉编译。超大 PPTX 的文字进度请查看本学期本地转换。",
                        }
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        settings = LocalSettings(archive_root=str(self.source), course_markdown_enabled=True, ai_enabled=False)
        worker = CourseMarkdownSync(lambda: settings, lambda: [pptx], Mock(), today=lambda: "2027-01-02")
        self.addCleanup(worker.close)
        with patch("sjtu_learning_assistant.course_markdown_sync.MAX_SOURCE_BYTES", 5):
            worker.run_once()

        status = worker.status()
        self.assertEqual(0, status["failed"])
        self.assertEqual(1, status["retained"])
        self.assertEqual([], status["issue_items"])
        saved = json.loads(self.marker.read_text(encoding="utf-8"))["items"][relative]
        self.assertEqual("retained", saved["status"])
        self.assertTrue(saved["text_ready"])
        self.assertEqual(["oversize_pptx_text_only"], saved["skipped_parts"])
        self.assertNotIn("error", saved)
        mirror = self.target / "Courses" / (relative + ".md")
        self.assertTrue(mirror.is_file())
        content = mirror.read_text(encoding="utf-8")
        self.assertIn("converted_by: local-text", content)
        self.assertIn("弹性", content)

        progress = course_progress(self.source, [pptx])
        self.assertEqual(1, progress["completed"])
        self.assertEqual(0, progress["failed"])
        self.assertEqual(0, progress["ai_failed"])
        self.assertEqual([], progress["issues"])

    def test_transient_timeout_on_ready_file_clears_when_ai_disabled_under_auto_execute(self):
        pdf = self._pdf("市场调研/guide.pdf", ("Marketing simulation guide.",))
        relative = pdf.relative_to(self.source).as_posix()
        mirror = self.target / "Courses" / (relative + ".md")
        mirror.parent.mkdir(parents=True, exist_ok=True)
        mirror.write_text("# guide\n\nMarketing simulation guide.", encoding="utf-8")
        mirror_hash = digest(mirror.read_bytes())
        source_hash = digest(pdf.read_bytes())
        fp = compilation_fingerprint(source_hash)

        self.marker.parent.mkdir(parents=True, exist_ok=True)
        self.marker.write_text(
            json.dumps(
                {
                    "version": 1,
                    "source_root": str(self.source),
                    "quota": {"day": "2027-01-02", "used": 0},
                    "items": {
                        relative: {
                            "status": "failed",
                            "text_ready": True,
                            "mirror_hash": mirror_hash,
                            "source_hash": source_hash,
                            "fingerprint": fp,
                            "attempts": 1,
                            "error": "AI 请求超时，请检查网络或稍后重试。",
                        }
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        settings = LocalSettings(archive_root=str(self.source), course_markdown_enabled=True, ai_enabled=False)
        worker = CourseMarkdownSync(
            lambda: settings,
            lambda: [pdf],
            Mock(),
            auto_execute_errors=True,
            today=lambda: "2027-01-02",
        )
        self.addCleanup(worker.close)
        worker.run_once()

        saved = json.loads(self.marker.read_text(encoding="utf-8"))["items"][relative]
        self.assertEqual("pending", saved["status"])
        self.assertNotIn("error", saved)
        self.assertEqual(1, saved["attempts"])
        progress = course_progress(self.source, [pdf])
        self.assertEqual(0, progress["failed"])
        self.assertEqual(0, progress["ai_failed"])

    def test_course_progress_tracked_separates_managed_files_from_untracked_copies_and_avoids_double_count(self):
        tracked_ok = self._pdf("course/ok.pdf", ("ok",))
        tracked_bad = self._pdf("course/bad.pdf", ("bad",))
        duplicate_copy = self._pdf("course/其他/ok.pdf", ("ok",))
        mirror = self.target / "Courses" / (tracked_ok.relative_to(self.source).as_posix() + ".md")
        mirror.parent.mkdir(parents=True, exist_ok=True)
        mirror.write_text("# ok", encoding="utf-8")
        self.marker.parent.mkdir(parents=True, exist_ok=True)
        self.marker.write_text(
            json.dumps(
                {
                    "version": 1,
                    "source_root": str(self.source),
                    "items": {
                        tracked_ok.relative_to(self.source).as_posix(): {
                            "status": "completed",
                            "text_ready": True,
                            "mirror_hash": digest(mirror.read_bytes()),
                        },
                        tracked_bad.relative_to(self.source).as_posix(): {
                            "status": "failed",
                            "text_ready": False,
                            "error": "提取失败",
                        },
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        result = course_progress(self.source, [tracked_ok, tracked_bad])
        self.assertEqual(3, result["total"])
        self.assertEqual(1, result["failed"])
        # Unready failed file must NOT be double-counted as ai_failed.
        self.assertEqual(0, result["ai_failed"])
        self.assertEqual(1, len(result["issues"]))
        self.assertEqual("conversion", result["issues"][0]["code"])
        # Tracked stats reflect only managed Canvas files (ignoring untracked duplicate copy).
        self.assertEqual(2, result["tracked"]["total"])
        self.assertEqual(1, result["tracked"]["completed"])
        self.assertEqual(1, result["tracked"]["failed"])
        self.assertEqual(0, result["tracked"]["pending"])
        self.assertTrue(duplicate_copy.is_file())

    def test_markdown_sync_progress_recoveries_only_returns_active_jobs(self):
        service = DashboardService.__new__(DashboardService)
        service._effective_settings = lambda: LocalSettings(archive_root=str(self.source))
        service._course_markdown_paths = lambda: []
        service.local_projects_path = self.root / "projects.json"
        service.now = lambda: datetime(2027, 1, 2, tzinfo=timezone.utc)
        service._course_markdown_instance = Mock()
        service._course_markdown_instance.status.return_value = {
            "status": "idle",
            "issue_items": [
                {"source_id": "a" * 16, "name": "old.pptx", "last_recovery": {"status": "failed"}},
                {"source_id": "b" * 16, "name": "done.pptx", "last_recovery": {"status": "completed"}},
                {"source_id": "c" * 16, "name": "live.pptx", "last_recovery": {"status": "running"}},
            ],
        }
        snapshot = service.markdown_sync_progress()
        self.assertEqual(["live.pptx"], [row["name"] for row in snapshot["recoveries"]])

    def test_transcript_validation_auto_paused_auto_wakes_once_with_content_recovery(self):
        vdir = self.root / "transcripts" / "v1" / "videos" / ("1" * 32)
        vdir.mkdir(parents=True, exist_ok=True)
        raw = "WEBVTT\n\n00:00:01.000 --> 00:00:05.000\n今天讲解线性规划对偶理论。\n"
        (vdir / "raw.vtt").write_text(raw, encoding="utf-8")
        raw_sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        (vdir / "lesson.md").write_text("lesson", encoding="utf-8")
        (vdir / "original.md").write_text("original", encoding="utf-8")
        manifest = {
            "status": "completed",
            "raw_sha256": raw_sha,
            "video": {"title": "建模与优化 · 第1周"},
            "source": {"source_id": "sjtu-video:1:1"},
            "artifacts": {
                "lesson": {"path": "lesson.md", "sha256": hashlib.sha256(b"lesson").hexdigest()},
                "original": {"path": "original.md", "sha256": hashlib.sha256(b"original").hexdigest()},
            },
            "lesson_notes": {
                "status": "pending",
                "error_code": "validation",
                "auto_paused": True,
                "attempts": 1,
                "auto_recovery_version": "bounded-patches-topics-20261123-v2",
            },
        }
        (vdir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        context = Mock(enabled=True, client=Mock(), model="deepseek-chat", endpoint_fingerprint="ep")
        service = TranscriptService(
            self.root / "transcripts" / "v1",
            autostart_worker=False,
            ai_context_provider=lambda: context,
            notes_auto_recovery=True,
        )
        self.addCleanup(service.close)
        captured = {}

        def fake_compile(*args, **kwargs):
            captured.update(kwargs)
            return "# 课堂总结\n\n线性规划对偶理论。", {"content_recovery": ["citation-block-v3"]}

        with patch("sjtu_learning_assistant.transcript_service.compile_summary", side_effect=fake_compile):
            worked = service._backfill_lesson(vdir)

        self.assertTrue(worked)
        self.assertTrue(captured.get("content_recovery"))
        self.assertEqual(1, captured.get("recovery_epoch"))
        updated = json.loads((vdir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual("completed", updated["lesson_notes"]["status"])

    def test_transcript_validation_auto_paused_promotes_once_even_when_ai_disabled(self):
        from sjtu_learning_assistant.markdown_progress import transcript_progress

        vdir = self.root / "transcripts" / "v1" / "videos" / ("2" * 32)
        vdir.mkdir(parents=True, exist_ok=True)
        raw = "WEBVTT\n\n00:00:01.000 --> 00:00:05.000\n今天讲解梯度下降。\n"
        (vdir / "raw.vtt").write_text(raw, encoding="utf-8")
        raw_sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        (vdir / "lesson.md").write_text("lesson", encoding="utf-8")
        (vdir / "original.md").write_text("original", encoding="utf-8")
        manifest = {
            "status": "raw_ready",
            "raw_sha256": raw_sha,
            "video": {"title": "机器学习 · 第2周"},
            "source": {"source_id": "sjtu-video:1:2"},
            "artifacts": {
                "lesson": {"path": "lesson.md", "sha256": hashlib.sha256(b"lesson").hexdigest()},
                "original": {"path": "original.md", "sha256": hashlib.sha256(b"original").hexdigest()},
            },
            "lesson_notes": {
                "status": "pending",
                "error_code": "validation",
                "auto_paused": True,
                "attempts": 2,
                "auto_recovery_version": "bounded-patches-topics-20261123-v2",
            },
        }
        (vdir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        disabled_context = Mock(enabled=False, client=None, model="", endpoint_fingerprint="")
        service = TranscriptService(
            self.root / "transcripts" / "v1",
            autostart_worker=False,
            ai_context_provider=lambda: disabled_context,
            notes_auto_recovery=True,
        )
        self.addCleanup(service.close)
        service._backfill_next_lesson()

        updated = json.loads((vdir / "manifest.json").read_text(encoding="utf-8"))
        notes = updated["lesson_notes"]
        self.assertTrue(notes.get("content_recovery"))
        self.assertEqual(1, notes.get("recovery_epoch"))
        self.assertEqual(2, notes.get("attempts"))
        self.assertNotIn("auto_paused", notes)
        self.assertNotIn("error_code", notes)

        progress = transcript_progress(self.root / "transcripts" / "v1")
        self.assertEqual(1, progress["completed"])
        self.assertEqual(0, progress["ai_failed"])
        self.assertEqual([], progress["issues"])

        # Re-pausing after content_recovery was already tried must remain bounded (no second promotion).
        notes.update(error_code="validation", auto_paused=True)
        (vdir / "manifest.json").write_text(json.dumps(updated, ensure_ascii=False), encoding="utf-8")
        service._next_notes_scan = 0.0
        service._backfill_next_lesson()
        still_paused = json.loads((vdir / "manifest.json").read_text(encoding="utf-8"))["lesson_notes"]
        self.assertTrue(still_paused.get("auto_paused"))
        self.assertEqual(1, still_paused.get("recovery_epoch"))

    def test_oversized_pptx_respects_target_boundary_and_deleted_or_edited_mirror(self):
        # 1) Oversized PPTX inside target (Knowledge Markdown/) must be rejected before extraction.
        self.marker.parent.mkdir(parents=True, exist_ok=True)
        self.marker.write_text(
            json.dumps({"version": 1, "source_root": str(self.source), "quota": {"day": "2027-01-02", "used": 0}, "items": {}}),
            encoding="utf-8",
        )
        inside_target = self.target / "Courses" / "nested.pptx"
        inside_target.parent.mkdir(parents=True, exist_ok=True)
        build_pptx(inside_target)
        settings = LocalSettings(archive_root=str(self.source), course_markdown_enabled=True, ai_enabled=False)
        worker = CourseMarkdownSync(lambda: settings, lambda: [inside_target], Mock(), today=lambda: "2027-01-02")
        self.addCleanup(worker.close)
        with patch("sjtu_learning_assistant.course_markdown_sync.MAX_SOURCE_BYTES", 5):
            worker.run_once()
        self.assertEqual(1, worker.status()["failed"])
        self.assertIn("自动输出不能再次作为来源", worker.status()["issues"][0])

        # 2) Deleting the generated mirror of a retained oversized PPTX must pause auto-update instead of recreating.
        pptx = self.source / "数据库原理" / "big.pptx"
        pptx.parent.mkdir(parents=True, exist_ok=True)
        build_pptx(pptx)
        worker2 = CourseMarkdownSync(lambda: settings, lambda: [pptx], Mock(), today=lambda: "2027-01-02")
        self.addCleanup(worker2.close)
        with patch("sjtu_learning_assistant.course_markdown_sync.MAX_SOURCE_BYTES", 5):
            worker2.run_once()
        mirror = self.target / "Courses" / "数据库原理" / "big.pptx.md"
        self.assertTrue(mirror.is_file())
        mirror.unlink()
        with patch("sjtu_learning_assistant.course_markdown_sync.MAX_SOURCE_BYTES", 5):
            worker2.run_once()
        self.assertFalse(mirror.exists())
        self.assertIn("已被删除", worker2.status()["issues"][0])

    def test_needs_ai_reports_completed_count_and_clears_stale_diagnosis_and_emf_issue(self):
        done_pdf = self._pdf("会计/done.pdf", ("Done lecture.",))
        pending_pdf = self._pdf("会计/guide.pdf", ("Simulation guide.",))
        done_rel = done_pdf.relative_to(self.source).as_posix()
        pending_rel = pending_pdf.relative_to(self.source).as_posix()

        for pdf in (done_pdf, pending_pdf):
            rel = pdf.relative_to(self.source).as_posix()
            m = self.target / "Courses" / (rel + ".md")
            m.parent.mkdir(parents=True, exist_ok=True)
            m.write_text(f"# {pdf.stem}\n\ncontent", encoding="utf-8")

        done_hash = digest(done_pdf.read_bytes())
        pending_hash = digest(pending_pdf.read_bytes())
        done_mhash = digest((self.target / "Courses" / (done_rel + ".md")).read_bytes())
        pending_mhash = digest((self.target / "Courses" / (pending_rel + ".md")).read_bytes())

        self.marker.parent.mkdir(parents=True, exist_ok=True)
        self.marker.write_text(
            json.dumps(
                {
                    "version": 1,
                    "source_root": str(self.source),
                    "quota": {"day": "2027-01-02", "used": 0},
                    "items": {
                        done_rel: {
                            "status": "completed",
                            "text_ready": True,
                            "mirror_hash": done_mhash,
                            "source_hash": done_hash,
                            "fingerprint": compilation_fingerprint(done_hash),
                        },
                        pending_rel: {
                            "status": "pending",
                            "text_ready": True,
                            "mirror_hash": pending_mhash,
                            "source_hash": pending_hash,
                            "fingerprint": compilation_fingerprint(pending_hash),
                            "attempts": 1,
                            "diagnosis": {
                                "code": "request_outcome_unknown",
                                "reason": "请求结果不确定",
                                "automatic_allowed": False,
                            },
                        },
                        "db/emf_pre.pptx": {
                            "status": "source_only",
                            "text_ready": True,
                            "local_only": True,
                            "error": "已恢复逐页文字。媒体压缩比异常，未解压，视觉编译暂停。",
                        },
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        # Auto-isolated EMF-ratio PPTX with verified local text is not surfaced as an unactionable issue.
        self.assertEqual([], issue_items(json.loads(self.marker.read_text(encoding="utf-8"))))

        settings = LocalSettings(archive_root=str(self.source), course_markdown_enabled=True, ai_enabled=False)
        worker = CourseMarkdownSync(
            lambda: settings,
            lambda: [done_pdf, pending_pdf],
            Mock(),
            auto_execute_errors=True,
            today=lambda: "2027-01-02",
        )
        self.addCleanup(worker.close)
        worker.run_once()

        status = worker.status()
        self.assertEqual("needs_ai", status["status"])
        self.assertEqual(1, status["completed"])
        self.assertEqual(1, status["pending"])
        saved_pending = json.loads(self.marker.read_text(encoding="utf-8"))["items"][pending_rel]
        self.assertNotIn("diagnosis", saved_pending)


if __name__ == "__main__":
    unittest.main()
