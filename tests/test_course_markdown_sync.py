from __future__ import annotations

import json
import os
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import unquote

from office_fixtures import build_pdf, knowledge_response
from sjtu_learning_assistant.course_markdown_sync import CourseMarkdownSync
from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.ai_classifier import AIClassificationError
from sjtu_learning_assistant.knowledge_compiler import KnowledgeCompilerError
from sjtu_learning_assistant.local_settings import LocalSettings, SettingsError, SettingsStore
from desktop_app import DesktopBridge


class CourseMarkdownSyncTests(unittest.TestCase):
    def test_verified_large_slides_use_foundation_only_and_old_paths_leave_retry_list(self):
        self.paths.clear()
        path = self.path.with_suffix(".pptx")
        path.write_bytes(b"downloaded")
        self.paths.append(path)
        self.worker.foundation_ready = Mock(return_value=True)
        with patch("sjtu_learning_assistant.course_markdown_sync.MAX_SOURCE_BYTES", 5):
            self.worker.run_once()
        self.worker.foundation_ready.assert_called_once_with(self.source, path.relative_to(self.source).as_posix())
        self.assertEqual(1, self.worker.status()["retained"])
        self.assertEqual(0, self.worker.status()["failed"])
        self.assertEqual([], self.worker.status()["issue_items"])
        self.runner.assert_not_called()
        self.worker.foundation_ready.return_value = False
        with patch("sjtu_learning_assistant.course_markdown_sync.MAX_SOURCE_BYTES", 5):
            self.worker.run_once()
        self.assertEqual(1, len(self.worker.status()["issue_items"]))
        self.paths.clear()
        self.worker.run_once()
        self.assertEqual([], self.worker.status()["issue_items"])

    def test_stale_deleted_mirror_pause_auto_recovers_when_mirror_is_restored(self):
        self.worker.run_once()
        marker = self.target / '99_System/Course-Sync.json'
        state = json.loads(marker.read_text(encoding='utf-8'))
        relative = self.path.relative_to(self.source).as_posix()
        item = state['items'][relative]
        item.update(status='failed', error='对应 MD 已被删除，自动更新暂停。',
                    auto_paused=True, attempts=14, auto_execute_attempts=13,
                    auto_execute_version='auto-execute-errors-20261226-v1')
        marker.write_text(json.dumps(state, ensure_ascii=False), encoding='utf-8')
        worker = CourseMarkdownSync(lambda: self.settings, lambda: self.paths, self.runner,
                                    today=lambda: self.day, now_provider=lambda: self.now,
                                    auto_execute_errors=True)
        self.addCleanup(worker.close)
        worker.run_once()
        final = json.loads(marker.read_text(encoding='utf-8'))['items'][relative]
        self.assertEqual('completed', final.get('status'))
        self.assertFalse(final.get('auto_paused'))
        self.assertEqual(0, worker.status()['failed'])
        mirror = self.target / 'Courses' / (relative + '.md')
        original = mirror.read_bytes()
        mirror.unlink()
        self.runner.reset_mock()
        for _ in range(2):
            worker.run_once()
            self.assertEqual('failed', json.loads(marker.read_text(encoding='utf-8'))['items'][relative]['status'])
            self.assertFalse(mirror.exists())
        self.runner.assert_not_called()
        mirror.write_bytes(original)
        worker.run_once()
        self.assertEqual('completed', json.loads(marker.read_text(encoding='utf-8'))['items'][relative]['status'])

    def test_changed_mirror_recovers_wiki_before_following_model_tasks(self):
        observed = []
        self.worker.max_documents_per_cycle = 1
        def recover(*, cancelled):
            self.assertFalse(cancelled())
            self.assertIn("course-summary-v1", self.mirror.read_text())
            observed.append("recover")
            return dict(issues=[])
        def build(*args):
            observed.append("build")
            return dict(issues=[])
        self.worker.wiki_recover = recover
        self.worker.wiki_rebuilder = build
        self.worker.run_once()
        self.assertEqual(["recover", "build"], observed)
        self.worker.run_once()
        self.assertEqual(["recover", "build", "build"], observed)

    def test_wiki_partial_and_complete_course_counts_reach_app(self):
        self.worker.wiki_rebuilder = lambda runner, cancelled: dict(
            status="partial", published_courses=2, completed_courses=1,
            partial_courses=1, covered_sources=9, total_sources=12,
            reviewed_sources=9, pending_sources=3)
        self.worker.run_once()
        wiki = self.worker.status()["wiki"]
        self.assertEqual(1, wiki["completed_courses"])
        self.assertEqual(1, wiki["partial_courses"])
        self.assertEqual(2, wiki["published_courses"])
        self.assertEqual(9, wiki["covered_sources"])
        self.assertEqual("partial", wiki["status"])

    def test_wiki_batch_progress_is_visible_before_final_publication(self):
        self.worker.wiki_progress = True
        observed = []
        def rebuild(runner, cancelled, *, on_progress):
            on_progress(dict(reviewed_sources=6, completed_batches=1, total_batches=2,
                             current_course="数据库", current_batch=1,
                             covered_sources=0, total_sources=12, pending_sources=12,
                             model_response="private response"))
            observed.append(dict(self.worker.status()["wiki"]))
            return dict(status="partial", built=0, cached=0, failed=0, issues=[],
                        reviewed_sources=6, completed_batches=1, total_batches=2,
                        current_course="数据库", current_batch=1,
                        covered_sources=0, total_sources=12, pending_sources=12,
                        next_retry_at="2026-11-14T00:05:00+00:00")
        self.worker.wiki_rebuilder = rebuild
        self.worker.run_once()
        self.assertTrue(observed)
        self.assertEqual("running", observed[0]["status"])
        self.assertEqual(6, observed[0]["reviewed_sources"])
        self.assertEqual(0, observed[0]["covered_sources"])
        self.assertNotIn("model_response", observed[0])
        final = self.worker.status()["wiki"]
        self.assertEqual(1, final["completed_batches"])
        self.assertEqual("数据库", final["current_course"])
        self.assertEqual("2026-11-14T00:05:00+00:00", final["next_retry_at"])

    def test_settings_change_immediately_pauses_wiki_and_ignores_late_progress(self):
        self.worker.wiki_progress = True
        observed = []
        def rebuild(runner, cancelled, *, on_progress):
            on_progress(dict(reviewed_sources=6, completed_batches=1, total_batches=2,
                             covered_sources=0))
            self.worker.notify(settings_changed=True)
            observed.append(dict(self.worker.status()["wiki"]))
            on_progress(dict(reviewed_sources=12, completed_batches=2, total_batches=2,
                             covered_sources=12))
            return dict(status="complete", built=1, cached=0, failed=0, issues=[],
                        reviewed_sources=12, completed_batches=2, total_batches=2,
                        covered_sources=12)
        self.worker.wiki_rebuilder = rebuild
        self.worker.run_once()
        self.assertEqual("paused", observed[0]["status"])
        final = self.worker.status()["wiki"]
        self.assertEqual("paused", final["status"])
        self.assertEqual(6, final["reviewed_sources"])
        self.assertEqual(0, final["covered_sources"])

    def test_wiki_batch_progress_survives_outer_failure_without_raw_error(self):
        self.worker.wiki_progress = True
        def rebuild(runner, cancelled, *, on_progress):
            on_progress(dict(reviewed_sources=6, completed_batches=1, total_batches=2,
                             covered_sources=0))
            raise RuntimeError("private model response")
        self.worker.wiki_rebuilder = rebuild
        self.worker.run_once()
        final = self.worker.status()["wiki"]
        self.assertEqual("unavailable", final["status"])
        self.assertEqual(6, final["reviewed_sources"])
        self.assertEqual(1, final["completed_batches"])
        self.assertNotIn("private model response", str(final))

    def test_automatic_slices_rotate_and_do_not_increment_failure_attempts(self):
        self.paths.append(build_pdf(self.path.parent / "next.pdf", ("Next",)))
        worker = CourseMarkdownSync(lambda: self.settings, lambda: self.paths, self.runner,
            max_documents_per_cycle=1, slice_calls=1, now_provider=lambda: self.now)
        self.addCleanup(worker.close)
        wiki = Mock(return_value={"built": 0, "cached": 0, "failed": 0, "issues": []})
        worker.wiki_rebuilder = wiki
        worker.run_once()
        state = json.loads((self.target / "99_System/Course-Sync.json").read_text(encoding="utf-8"))
        self.assertEqual(0, worker.status()["failed"])
        self.assertTrue(worker.status()["has_runnable"])
        self.assertEqual(0, next(i for i in state["items"].values() if i.get("last_dispatched_at"))["attempts"])
        wiki.assert_not_called()
        self.now += timedelta(seconds=1)
        worker.run_once()
        state = json.loads((self.target / "99_System/Course-Sync.json").read_text(encoding="utf-8"))
        self.assertEqual(2, sum(bool(i.get("last_dispatched_at")) for i in state["items"].values()))
        for _ in range(12):
            self.now += timedelta(seconds=1)
            worker.run_once()
        self.assertEqual(2, worker.status()["completed"])
        self.assertEqual(0, worker.status()["failed"])

    def test_continuing_document_slices_refresh_wiki_within_one_interval(self):
        self.paths.append(build_pdf(self.path.parent / "next.pdf", ("Next",)))
        worker = CourseMarkdownSync(lambda: self.settings, lambda: self.paths, self.runner,
            max_documents_per_cycle=1, slice_calls=1, now_provider=lambda: self.now)
        self.addCleanup(worker.close)
        wiki = Mock(return_value={"built": 0, "cached": 0, "failed": 0, "issues": []})
        worker.wiki_rebuilder = wiki
        worker.run_once()
        self.assertTrue(worker.status()["has_runnable"])
        wiki.assert_not_called()
        self.now += timedelta(seconds=worker.interval + 1)
        worker.run_once()
        self.assertTrue(worker.status()["has_runnable"])
        wiki.assert_called_once()

    def test_document_retry_cooldown_does_not_starve_readable_course_wiki(self):
        self.worker.max_documents_per_cycle = 1
        self.runner.side_effect = RuntimeError("model temporarily unavailable")
        result = dict(status="partial", built=0, cached=1, failed=0,
                      total_courses=1, published_courses=1, completed_courses=0, partial_courses=1, total_sources=2,
                      covered_sources=1, pending_sources=1, catalog_complete=True,
                      issues=[])
        wiki = Mock(return_value=result)
        self.worker.wiki_rebuilder = wiki
        self.worker.run_once()
        state = self.worker.status()
        self.assertIsNotNone(state["next_retry_at"])
        self.assertFalse(state["has_runnable"])
        self.assertEqual(1, state["failed"])
        wiki.assert_called_once()
        self.assertEqual(result, state["wiki"])
        self.assertTrue(self.mirror.is_file())

    def test_wiki_coverage_counts_survive_independent_markdown_status(self):
        result = dict(status="partial", built=2, cached=3, failed=1,
                      total_courses=8, published_courses=5, total_sources=20,
                      covered_sources=12, pending_sources=8, catalog_complete=False,
                      issues=["部分课程仍等待总结。"])
        self.worker.wiki_rebuilder = Mock(return_value=result)
        self.worker.run_once()
        self.assertEqual(result, self.worker.status()["wiki"])
        self.assertEqual(1, self.worker.status()["completed"])
        self.assertEqual("completed_with_warnings", self.worker.status()["status"])

    def test_unexpected_wiki_failure_has_safe_feedback_and_independent_cooldown(self):
        wiki = Mock(side_effect=RuntimeError("private model response"))
        self.worker.wiki_rebuilder = wiki
        self.worker.run_once()
        state = self.worker.status()
        wiki.assert_called_once()
        self.assertEqual("unavailable", state["wiki"]["status"])
        self.assertIn("原 MD 保留", state["wiki"]["error"])
        self.assertNotIn("private model response", str(state))
        self.assertEqual(1, state["completed"])
        self.worker.run_once()
        self.assertEqual(1, wiki.call_count)
        self.now += timedelta(seconds=61)
        self.worker.run_once()
        self.assertEqual(2, wiki.call_count)
        self.assertTrue(self.mirror.is_file())

    def test_wiki_result_after_cancellation_stays_paused(self):
        def rebuild(runner, cancelled):
            self.worker.notify(settings_changed=True)
            return dict(status="complete", built=1, cached=0, failed=0,
                        total_courses=1, published_courses=1, total_sources=1,
                        covered_sources=1, pending_sources=0,
                        catalog_complete=True, issues=[])
        self.worker.wiki_rebuilder = rebuild
        self.worker.run_once()
        self.assertEqual("paused", self.worker.status()["wiki"]["status"])
        self.runner.assert_not_called()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / "archive"
        self.path = self.source / "2026" / "课程 #1" / "课件(1).pdf"
        self.path.parent.mkdir(parents=True)
        build_pdf(self.path)
        self.settings = LocalSettings(archive_root=str(self.source), ai_enabled=True, ai_key_saved=True,
                                      course_markdown_enabled=True, course_markdown_daily_calls=100)
        self.paths = [self.path]
        self.runner = Mock(side_effect=knowledge_response)
        self.day = "2026-11-14"
        self.now = datetime(2026, 11, 14, tzinfo=timezone.utc)
        self.worker = self.new_worker()
        self.target = self.source / "Knowledge Markdown"
        self.mirror = self.target / "Courses" / self.path.relative_to(self.source).with_name(self.path.name + ".md")

    def new_worker(self):
        return CourseMarkdownSync(lambda: self.settings, lambda: self.paths, self.runner, today=lambda: self.day, now_provider=lambda: self.now)

    def tearDown(self):
        self.worker.close()
        self.temp.cleanup()

    def test_exact_archive_journal_disambiguates_identical_content_and_survives_restart(self):
        from sjtu_learning_assistant.course_path_migration import record_course_moves, sync_course_path_changes
        self.worker.run_once()
        old=self.path.relative_to(self.source).as_posix()
        other=self.path.parent/'Duplicate.pdf'
        other.write_bytes(self.path.read_bytes()); self.paths.append(other)
        self.worker.run_once(); calls=self.runner.call_count
        new=self.path.parent/'Canvas'/self.path.name
        next_other=self.path.parent/'Canvas'/'Duplicate.pdf'
        new.parent.mkdir()
        # 先持久化准确来源映射，再模拟归档进程在移动后退出。
        record_course_moves(self.source,[(self.path,new),(other,next_other)])
        self.path.rename(new);other.rename(next_other);self.paths[:]=[new,next_other]
        result=sync_course_path_changes(self.source,self.paths)
        self.assertEqual(2,result['migrated']);self.assertEqual([],result['issues'])
        self.worker.run_once()
        self.assertEqual(calls,self.runner.call_count)
        state=json.loads((self.target/'99_System/Course-Sync.json').read_text())
        self.assertEqual(old,state['items'][new.relative_to(self.source).as_posix()]['compilation_source'])

    def test_multiple_moves_before_sync_reuse_existing_paid_checkpoint(self):
        from sjtu_learning_assistant.course_path_migration import record_course_moves, sync_course_path_changes
        self.worker.run_once()
        calls = self.runner.call_count
        old = self.path.relative_to(self.source).as_posix()
        original_state = json.loads((self.target / '99_System/Course-Sync.json').read_text(encoding='utf-8'))
        middle = self.path.parent / 'Canvas' / self.path.name
        final = self.path.parent / 'Final' / self.path.name
        middle.parent.mkdir()
        final.parent.mkdir()
        record_course_moves(self.source, list(((self.path, middle),)))
        self.path.rename(middle)
        record_course_moves(self.source, list(((middle, final),)))
        middle.rename(final)
        self.paths.clear()
        self.paths.append(final)
        result = sync_course_path_changes(self.source, self.paths)
        self.assertEqual(dict(migrated=1, issues=list()), result)
        self.worker.run_once()
        self.assertEqual(calls, self.runner.call_count)
        state = json.loads((self.target / '99_System/Course-Sync.json').read_text(encoding='utf-8'))
        current = state.get('items').get(final.relative_to(self.source).as_posix())
        self.assertEqual(old, current.get('compilation_source'))
        self.assertEqual(original_state.get('items').get(old).get('document'), current.get('document'))
        self.assertNotIn(old, state.get('items'))
        self.assertFalse(self.mirror.exists())

    def test_move_after_completed_sync_uses_nearest_registered_path(self):
        from sjtu_learning_assistant.course_path_migration import record_course_moves, sync_course_path_changes
        self.worker.run_once()
        calls = self.runner.call_count
        middle = self.path.parent / 'Canvas' / self.path.name
        final = self.path.parent / 'Final' / self.path.name
        middle.parent.mkdir()
        final.parent.mkdir()
        record_course_moves(self.source, list(((self.path, middle),)))
        self.path.rename(middle)
        self.assertEqual(1, sync_course_path_changes(self.source, list((middle,))).get('migrated'))
        record_course_moves(self.source, list(((middle, final),)))
        middle.rename(final)
        self.paths.clear()
        self.paths.append(final)
        self.assertEqual(1, sync_course_path_changes(self.source, list((final,))).get('migrated'))
        self.worker.run_once()
        self.assertEqual(calls, self.runner.call_count)
        self.assertTrue((self.target / 'Courses' / (final.relative_to(self.source).as_posix() + '.md')).is_file())

    def test_multiple_moves_preserve_manual_note_and_skip_paid_recompilation(self):
        from sjtu_learning_assistant.course_path_migration import record_course_moves, sync_course_path_changes
        self.worker.run_once()
        calls = self.runner.call_count
        manual = self.mirror.read_text(encoding='utf-8') + '\n人工笔记\n'
        self.mirror.write_text(manual, encoding='utf-8')
        middle = self.path.parent / 'Canvas' / self.path.name
        final = self.path.parent / 'Final' / self.path.name
        middle.parent.mkdir()
        final.parent.mkdir()
        record_course_moves(self.source, ((self.path, middle),))
        self.path.rename(middle)
        record_course_moves(self.source, ((middle, final),))
        middle.rename(final)
        self.paths.clear()
        self.paths.append(final)
        result = sync_course_path_changes(self.source, self.paths)
        self.assertEqual(0, result.get('migrated'))
        self.assertIn('迁移暂停', ' '.join(result.get('issues')))
        self.worker.run_once()
        self.assertEqual(calls, self.runner.call_count)
        self.assertEqual(manual, self.mirror.read_text(encoding='utf-8'))
        self.assertTrue(final.is_file())

    def test_corrupt_move_chain_keeps_registered_note_and_reports_issue(self):
        from sjtu_learning_assistant.course_path_migration import sync_course_path_changes
        self.worker.run_once()
        old_note = self.mirror.read_bytes()
        marker = self.target / '99_System/Course-Sync.json'
        old_state = marker.read_bytes()
        final = self.path.parent / 'Final' / self.path.name
        final.parent.mkdir()
        self.path.rename(final)
        relative = final.relative_to(self.source).as_posix()
        missing = '2026/课程 #1/Missing.pdf'
        journal = self.target / '99_System/Course-Path-Moves.json'
        for previous in (relative, 123):
            with self.subTest(previous=previous):
                moves = dict(((relative, missing), (missing, previous)))
                journal.write_text(json.dumps(dict(version=1, moves=moves)), encoding='utf-8')
                result = sync_course_path_changes(self.source, (final,))
                self.assertEqual(0, result.get('migrated'))
                self.assertIn('记录损坏', ' '.join(result.get('issues')))
                self.assertEqual(old_state, marker.read_bytes())
                self.assertEqual(old_note, self.mirror.read_bytes())

    def test_canvas_path_migration_reuses_compiled_note_without_model_calls(self):
        self.worker.run_once()
        calls=self.runner.call_count
        old_relative=self.path.relative_to(self.source).as_posix()
        state_before=json.loads((self.target / '99_System/Course-Sync.json').read_text())
        checkpoint_bytes={str(p.relative_to(self.target)):p.read_bytes() for p in (self.target/'90_Inbox/Documents').rglob('*') if p.is_file()}
        new=self.path.parent/'Week 1'/'Deep'/'课件(1).pdf'
        new.parent.mkdir(parents=True); self.path.rename(new); self.paths[:]=[new]
        self.worker.run_once()
        self.assertEqual(calls,self.runner.call_count)
        state=json.loads((self.target/'99_System/Course-Sync.json').read_text())
        relative=new.relative_to(self.source).as_posix()
        self.assertNotIn(old_relative,state['items'])
        self.assertEqual(old_relative,state['items'][relative]['compilation_source'])
        self.assertEqual(state_before['items'][old_relative]['document'],state['items'][relative]['document'])
        self.assertEqual(checkpoint_bytes,{str(p.relative_to(self.target)):p.read_bytes() for p in (self.target/'90_Inbox/Documents').rglob('*') if p.is_file()})
        mirror=self.target/'Courses'/(relative+'.md')
        self.assertIn('source: '+json.dumps(relative,ensure_ascii=False),mirror.read_text())
        self.assertFalse(self.mirror.exists())
        import re
        for link in re.findall(r'\]\(([^)]+)\)',mirror.read_text()):
            if link.startswith('../'): self.assertTrue((mirror.parent/unquote(link)).is_file(),link)
    def test_path_migration_preserves_manual_note_and_prevents_recompilation(self):
        self.worker.run_once(); calls=self.runner.call_count
        self.mirror.write_text(self.mirror.read_text()+'\n人工笔记\n')
        new=self.path.parent/'Week 1'/self.path.name
        new.parent.mkdir(); self.path.rename(new); self.paths[:]=[new]
        self.worker.run_once(); self.worker.run_once()
        self.assertEqual(calls,self.runner.call_count)
        self.assertIn('人工笔记',self.mirror.read_text())
        state=json.loads((self.target/'99_System/Course-Sync.json').read_text())
        self.assertNotIn(new.relative_to(self.source).as_posix(),state['items'])
        self.assertIn('迁移暂停',' '.join(self.worker.status()['issues']))
    def test_path_migration_also_runs_without_enabled_ai(self):
        from sjtu_learning_assistant.course_path_migration import sync_course_path_changes
        self.worker.run_once(); calls=self.runner.call_count
        new=self.path.parent/'Canvas'/self.path.name
        new.parent.mkdir(); self.path.rename(new)
        self.settings=replace(self.settings,ai_enabled=False,course_markdown_enabled=False)
        result=sync_course_path_changes(self.source,[new])
        self.assertEqual(1,result['migrated']); self.assertEqual([],result['issues'])
        self.assertEqual(calls,self.runner.call_count)
        self.assertEqual(0,sync_course_path_changes(self.source,[new])['migrated'])
    def test_pending_path_migration_keeps_paid_checkpoint_identity(self):
        from sjtu_learning_assistant.knowledge_documents import digest
        self.worker=CourseMarkdownSync(lambda:self.settings,lambda:self.paths,self.runner,slice_calls=1)
        self.worker.run_once()
        old_relative=self.path.relative_to(self.source).as_posix()
        old_id=digest(old_relative.encode())[:16]
        new=self.path.parent/'Week 1'/self.path.name
        new.parent.mkdir(); self.path.rename(new); self.paths[:]=[new]
        for _ in range(8): self.worker.run_once()
        state=json.loads((self.target/'99_System/Course-Sync.json').read_text())
        self.assertEqual('completed',state['items'][new.relative_to(self.source).as_posix()]['status'])
        self.assertEqual([old_id],[p.name for p in (self.target/'90_Inbox/Documents').iterdir()])

    def test_existing_download_to_corresponding_md_and_new_download_incremental(self):
        original = self.path.read_bytes()
        self.worker.run_once()
        self.assertTrue(self.mirror.is_file())
        self.assertEqual("completed", self.worker.status()["status"])
        self.assertEqual(original, self.path.read_bytes())
        self.worker.run_once()
        self.assertEqual(4, self.runner.call_count)
        new = build_pdf(self.path.parent / "new.pdf", ("New slide",))
        self.paths.append(new)
        self.worker.run_once()
        self.assertEqual(7, self.runner.call_count)
        self.assertEqual(2, self.worker.status()["completed"])

    def test_wiki_rebuild_runs_before_and_after_conversion_and_failure_keeps_md(self):
        seen = []
        def rebuild(runner, cancelled):
            self.assertFalse(cancelled())
            seen.append(self.mirror.read_text(encoding="utf-8"))
            if len(seen) == 1:
                return {"built": 0, "cached": 0, "failed": 0, "issues": []}
            raise RuntimeError("independent wiki failure")
        self.worker.wiki_rebuilder = rebuild
        original = self.path.read_bytes()
        self.worker.run_once()
        self.assertEqual(2, len(seen))
        self.assertIn("multimodal_status: pending", seen[0])
        self.assertIn("contract: course-summary-v1", seen[1])
        self.assertEqual("completed_with_warnings", self.worker.status()["status"])
        self.assertEqual(1, self.worker.status()["completed"])
        self.assertEqual(original, self.path.read_bytes())
        self.assertIn("原 MD 保留", " ".join(self.worker.status()["issues"]))

    def test_mirror_images_are_relative_and_url_encoded(self):
        self.worker.run_once()
        import re
        self.assertIn('[课件 p.1]', self.mirror.read_text(encoding='utf-8'))
        evidence = list((self.target / '90_Inbox').rglob('pages/page-*.md'))
        self.assertEqual(2, len(evidence))
        self.assertTrue(all(p.is_file() for p in evidence))

    def test_reverified_visual_evidence_links_resolve_in_course_mirror(self):
        def runner(model, system, content):
            if '这是来源矛盾的原图复核' in system:
                return knowledge_response(model, system, content) + '\n原图复核完成'
            if '来源审校员' in system:
                payload = json.loads(content)
                if payload.get('pages') and '原图复核完成' not in payload['pages'][0]['text']:
                    return '{"approved":false,"issues":["第1页：转写矛盾"]}'
            return knowledge_response(model, system, content)
        self.runner.side_effect = runner
        self.worker.run_once()
        import re
        evidence = list((self.target / '90_Inbox').rglob('*-visual-*.md'))
        self.assertEqual(1, len(evidence))
        self.assertIn('原图复核完成', evidence[0].read_text(encoding='utf-8'))

    def test_source_revision_updates_generated_mirror_keeps_previous(self):
        self.worker.run_once()
        old = self.mirror.read_text(encoding="utf-8")
        build_pdf(self.path, ("Changed slide",))
        self.worker.run_once()
        self.assertNotEqual(old, self.mirror.read_text(encoding="utf-8"))
        self.assertEqual(2, len(list(self.target.rglob("document.md"))))

    def test_manual_edits_protected_even_if_source_changes(self):
        self.worker.run_once()
        self.mirror.write_text("我的笔记", encoding="utf-8")
        build_pdf(self.path, ("Changed slide",))
        self.worker.run_once()
        self.assertEqual("我的笔记", self.mirror.read_text(encoding="utf-8"))
        self.assertEqual(4, self.runner.call_count)
        self.assertEqual(1, self.worker.status()["failed"])

    def test_legacy_daily_budget_does_not_stop_compilation_and_restarts_reuse_all(self):
        self.settings = replace(self.settings, course_markdown_daily_calls=1)
        self.worker.run_once()
        self.assertTrue(self.mirror.exists())
        self.assertIn("contract: course-summary-v1", self.mirror.read_text(encoding="utf-8"))
        self.assertEqual("completed", self.worker.status()["status"])
        restart = self.new_worker()
        restart.run_once()
        self.assertEqual(4, self.runner.call_count)
        self.day = "2026-11-15"
        restart.run_once()
        self.assertTrue(self.mirror.exists())
        self.assertEqual(4, self.runner.call_count)

    def test_all_text_markdown_ready_even_when_visual_service_fails(self):
        self.settings = replace(self.settings, course_markdown_daily_calls=1)
        self.paths.append(build_pdf(self.path.parent / "second.pdf", ("Second",)))
        self.runner.side_effect = RuntimeError("unavailable")
        self.worker.run_once()
        self.assertEqual(2, self.worker.status()["text_ready"])
        self.assertEqual(2, len(list((self.target / "Courses").rglob("*.md"))))
        self.assertEqual(2, self.runner.call_count)

    def test_missing_ai_does_not_block_local_basic_markdown(self):
        self.settings = replace(self.settings, ai_enabled=False, ai_key_saved=False)
        self.worker.run_once()
        self.assertTrue(self.mirror.is_file())
        self.assertEqual(1, self.worker.status()["text_ready"])
        self.assertEqual("needs_ai", self.worker.status()["status"])
        self.runner.assert_not_called()

    def test_text_compilation_does_not_use_chat_preview_400k_limit(self):
        self.settings = replace(self.settings, course_markdown_daily_calls=1)
        build_pdf(self.path, tuple("Long text " * 350 for _ in range(130)))
        self.runner.side_effect = RuntimeError("unavailable")
        self.worker.run_once()
        self.assertTrue(self.mirror.is_file())
        self.assertGreater(len(self.mirror.read_text(encoding="utf-8")), 400_000)
        self.assertIn("## 第 130 页", self.mirror.read_text(encoding="utf-8"))
        self.assertEqual(1, self.worker.status()["text_ready"])

    def test_mid_cycle_midnight_resets_quota_before_next_call(self):
        self.settings = replace(self.settings, course_markdown_daily_calls=2)
        def runner(*args):
            if self.runner.call_count == 1:
                self.day = "2026-11-15"
            return knowledge_response(*args)
        self.runner.side_effect = runner
        self.worker.run_once()
        marker = json.loads((self.target / "99_System/Course-Sync.json").read_text(encoding="utf-8"))
        self.assertEqual({"day": "2026-11-15", "used": 3}, marker["quota"])
        self.worker.run_once()
        self.assertEqual(3, self.worker.status()["calls_today"])

    def test_first_database_failure_can_recover_and_lock_scaffold_is_safe(self):
        broken = CourseMarkdownSync(lambda: self.settings, Mock(side_effect=RuntimeError()), self.runner)
        broken.run_once()
        self.assertEqual("blocked", broken.status()["status"])
        self.worker.run_once()
        self.assertTrue(self.mirror.is_file())
        other = self.source / "other-root"
        other.mkdir()
        self.settings = replace(self.settings, archive_root=str(other))
        skeleton = other / "Knowledge Markdown/99_System"
        skeleton.mkdir(parents=True)
        (skeleton / "Document-Compiler.lock").write_bytes(b"0")
        self.paths = [build_pdf(other / "new.pdf", ("Recovered",))]
        self.worker.run_once()
        self.assertEqual("completed", self.worker.status()["status"])

    def test_failed_calls_count_and_bad_file_is_isolated(self):
        self.runner.side_effect = RuntimeError("secret request")
        for _ in range(4):
            self.worker.run_once()
        self.assertEqual(1, self.runner.call_count)
        self.assertNotIn("secret request", str(self.worker.status()))
        self.assertEqual(1, self.worker.status()["calls_today"])
        self.runner.side_effect = knowledge_response
        good = build_pdf(self.path.parent / "good.pdf", ("Good",))
        self.paths.append(good)
        self.worker.run_once()
        self.assertEqual(1, self.worker.status()["completed"])

    def test_failed_course_retry_survives_restart_without_three_attempt_lock(self):
        self.runner.side_effect = RuntimeError('unavailable')
        for delay in (0, 301, 901, 2701):
            self.now += timedelta(seconds=delay)
            self.worker.run_once()
        self.assertEqual(4, self.runner.call_count)
        restarted = self.new_worker()
        self.addCleanup(restarted.close)
        restarted.run_once()
        self.assertEqual(4, self.runner.call_count)
        self.now += timedelta(hours=2, seconds=1)
        self.runner.side_effect = knowledge_response
        restarted.run_once()
        self.assertEqual(1, restarted.status()['completed'])

    def test_disabled_is_readonly_and_does_not_load_ai(self):
        self.settings = replace(self.settings, course_markdown_enabled=False)
        self.worker.run_once()
        self.assertFalse(self.target.exists())
        self.runner.assert_not_called()

    def test_cancellation_from_settings_does_not_commit_response(self):
        def runner(*_):
            self.settings = replace(self.settings, course_markdown_enabled=False)
            self.worker.notify(settings_changed=True)
            return "result"
        self.runner.side_effect = runner
        self.worker.run_once()
        self.assertTrue(self.mirror.exists())
        self.assertNotIn("## AI 解读", self.mirror.read_text(encoding="utf-8"))
        self.assertEqual(1, self.runner.call_count)

    def test_unmanaged_output_and_symlinks_are_rejected(self):
        self.target.mkdir()
        (self.target / "user.md").write_text("笔记", encoding="utf-8")
        self.worker.run_once()
        self.assertEqual("blocked", self.worker.status()["status"])
        self.assertEqual(["user.md"], [p.name for p in self.target.iterdir()])
        self.runner.assert_not_called()

    def test_path_outside_archive_never_sent(self):
        self.paths = [build_pdf(self.root / "outside.pdf")]
        self.worker.run_once()
        self.runner.assert_not_called()
        self.assertEqual(1, self.worker.status()["failed"])

    def test_mirror_replace_crash_recovers_without_repeated_api(self):
        real_write = __import__("sjtu_learning_assistant.course_markdown_sync", fromlist=["_atomic_write"])._atomic_write
        def fail(path, body):
            if path == self.mirror and "converted_by: libreoffice" in body:
                raise OSError("disk failure")
            return real_write(path, body)
        with patch("sjtu_learning_assistant.course_markdown_sync._atomic_write", side_effect=fail):
            self.worker.run_once()
        self.worker.run_once()
        self.assertTrue(self.mirror.is_file())
        self.assertEqual(4, self.runner.call_count)

    def test_contract_upgrade_keeps_old_mirror_until_lecture_is_complete(self):
        self.worker.run_once()
        previous = self.mirror.read_bytes()
        marker = self.target / '99_System/Course-Sync.json'
        state = json.loads(marker.read_text(encoding='utf-8'))
        state['items'][self.path.relative_to(self.source).as_posix()]['fingerprint'] = 'old-contract'
        marker.write_text(json.dumps(state), encoding='utf-8')
        # 不依赖模型成功也不能回退覆盖成原文稿。
        self.settings = replace(self.settings, course_markdown_daily_calls=1)
        self.runner.side_effect = RuntimeError("unavailable")
        with patch('sjtu_learning_assistant.course_markdown_sync.compilation_fingerprint', return_value='new-prompt'), patch('sjtu_learning_assistant.knowledge_summary.SUMMARY_VERSION', 'new-prompt'):
            self.worker.run_once()
        self.assertEqual(previous, self.mirror.read_bytes())
        self.assertEqual('completed_with_warnings', self.worker.status()['status'])

    def test_settings_migration_retains_values_does_not_enable_silently(self):
        store = SettingsStore(self.root / "settings.json")
        payload = self.settings.to_dict()
        del payload["course_markdown_enabled"]
        del payload["course_markdown_daily_calls"]
        store.path.write_text(json.dumps(payload), encoding="utf-8")
        loaded = store.load(environ={})
        self.assertFalse(loaded.course_markdown_enabled)
        self.assertTrue(loaded.auto_download_current_term)
        self.assertEqual(str(self.source), loaded.archive_root)
        self.assertEqual(0, store.update({"course_markdown_daily_calls": 0}).course_markdown_daily_calls)
        for value in (True, -1, 1001, 1.5):
            with self.assertRaises(SettingsError):
                store.update({"course_markdown_daily_calls": value})

    def test_download_and_sync_completion_notify_and_bridge_accepts_documents(self):
        archive = Mock()
        archive.download_file_by_source_id.return_value = SimpleNamespace(status="downloaded", source_id="1", size=2)
        dashboard = DashboardService(SimpleNamespace(), archive_root=self.source, archive_service_factory=lambda: archive)
        automatic = Mock()
        automatic.status.return_value = {"status": "completed", "issues": []}
        dashboard._course_markdown_instance = automatic
        dashboard.settings_store = SettingsStore(self.root / "dashboard-settings.json")
        dashboard.update_settings({"theme_mode": "dark"})
        automatic.notify.assert_not_called()
        dashboard.update_settings({"course_markdown_enabled": True})
        automatic.notify.assert_called_once_with(settings_changed=True)
        automatic.notify.reset_mock()
        dashboard.download_material("1")
        automatic.notify.assert_called_once_with(settings_changed=False)
        dashboard._sync_lock.acquire()
        dashboard._release_sync_when_done(SimpleNamespace(wait=lambda **kwargs: 0))
        self.assertEqual(2, automatic.notify.call_count)
        dashboard.knowledge_compiler_start = Mock(return_value={"accepted": True})
        bridge = DesktopBridge(dashboard)
        result = bridge.invoke("knowledge_compiler_start", {"mode": "documents", "source_root": str(self.source), "target_root": str(self.target)})
        self.assertTrue(result["ok"])
        self.assertTrue(bridge.invoke("course_markdown_status")["ok"])
        self.assertFalse(bridge.invoke("course_markdown_status", {"bad": True})["ok"])
        dashboard.close()
        automatic.close.assert_called_once()

    def test_knowledge_ai_retains_safe_api_error_and_uses_complete_output_budget(self):
        dashboard = DashboardService(SimpleNamespace())
        dashboard._effective_settings = lambda: self.settings
        dashboard.ai_key_loader = lambda: 'synthetic-test-key'
        client = Mock()
        dashboard.ai_client_factory = Mock(return_value=client)
        client.chat_completion.side_effect = AIClassificationError('AI 请求超时，请检查网络或稍后重试。', category='timeout')
        with self.assertRaisesRegex(KnowledgeCompilerError, '请求超时'):
            dashboard._run_knowledge_compiler_ai('qwen', '合成编译任务', '合成课件')
        self.assertEqual(8192, client.chat_completion.call_args.kwargs['max_tokens'])
        self.assertEqual(240, dashboard.ai_client_factory.call_args.kwargs['timeout'].read)
        client.close.assert_called_once()
        dashboard.close()

    def test_cross_device_reanchors_course_sync_manifest_and_preserves_restored_items(self):
        from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
        from sjtu_learning_assistant.markdown_progress import course_progress
        self.worker.run_once()
        calls = self.runner.call_count
        marker = self.target / "99_System/Course-Sync.json"
        state = json.loads(marker.read_text(encoding="utf-8"))
        relative = self.path.relative_to(self.source).as_posix()
        state["source_root"] = "/Users/other/Documents/SJTU Study"
        state["items"]["2026/课程 #1/云盘恢复.pdf"] = {
            "status": "completed",
            "text_ready": True,
            "contract": "course-summary-v1",
            "mirror_hash": state["items"][relative]["mirror_hash"],
            "restored_from_cloud": True,
        }
        restored_mirror = self.target / "Courses/2026/课程 #1/云盘恢复.pdf.md"
        restored_mirror.write_bytes(self.mirror.read_bytes())
        state["items"]["2026/课程 #1/旧失败.pdf"] = {"status": "failed", "error": "stale"}
        marker.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")

        ck = CompiledKnowledge(lambda: self.settings, self.root / "projects.json")
        self.assertEqual(2, ck.sources()["count"])
        self.assertEqual([], course_progress(self.source, [self.path])["issues"])

        self.worker.run_once()
        self.assertEqual(calls, self.runner.call_count)
        updated = json.loads(marker.read_text(encoding="utf-8"))
        self.assertEqual(str(self.source), updated["source_root"])
        self.assertEqual("completed", updated["items"]["2026/课程 #1/云盘恢复.pdf"]["status"])
        self.assertEqual("missing", updated["items"]["2026/课程 #1/旧失败.pdf"]["status"])

    def test_foreign_source_root_with_traversal_key_is_rejected(self):
        self.worker.run_once()
        marker = self.target / "99_System/Course-Sync.json"
        state = json.loads(marker.read_text(encoding="utf-8"))
        state["source_root"] = "/Users/other/Documents/SJTU Study"
        state["items"]["../../outside.pdf"] = {"status": "completed", "text_ready": True}
        marker.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        self.worker.run_once()
        self.assertEqual("blocked", self.worker.status()["status"])


if __name__ == "__main__":
    unittest.main()
