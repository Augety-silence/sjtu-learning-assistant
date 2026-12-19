from __future__ import annotations

import hashlib
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from sjtu_learning_assistant.course_markdown_sync import CourseMarkdownSync
from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.local_settings import (
    ARCHIVE_LAYOUT_MARKER, ARCHIVE_LAYOUT_VERSION, LocalSettings, SettingsStore,
)
from sjtu_learning_assistant.material_tree import build_material_tree
from sjtu_learning_assistant.models import Base, Course, CourseFile, CourseFolder

NOW = datetime(2026, 12, 19, tzinfo=timezone.utc)


class LegacyLayoutSettingsTests(TestCase):
    def test_legacy_true_migrates_once_and_keeps_other_preferences(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SettingsStore(Path(directory) / "settings.json")
            old = LocalSettings(archive_root=str(Path(directory) / "archive"),
                                organize_by_category=True, ai_enabled=True,
                                theme_mode="dark", mail_account="fixture").to_dict()
            store.path.write_text(json.dumps(old), encoding="utf-8")
            migrated = store.load(environ={})
            self.assertFalse(migrated.organize_by_category)
            self.assertTrue(migrated.ai_enabled)
            self.assertEqual("dark", migrated.theme_mode)
            self.assertEqual("fixture", migrated.mail_account)
            saved = json.loads(store.path.read_text())
            self.assertEqual(ARCHIVE_LAYOUT_VERSION, saved[ARCHIVE_LAYOUT_MARKER])
            self.assertNotIn(ARCHIVE_LAYOUT_MARKER, migrated.to_dict())
            self.assertTrue(store.update({"organize_by_category": True}).organize_by_category)
            self.assertTrue(store.load(environ={}).organize_by_category)

    def test_legacy_false_and_explicit_new_true_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SettingsStore(Path(directory) / "settings.json")
            store.path.write_text(json.dumps(LocalSettings().to_dict()))
            self.assertFalse(store.load(environ={}).organize_by_category)
            store.save(LocalSettings(organize_by_category=True))
            self.assertTrue(store.load(environ={}).organize_by_category)

    def test_new_version_profile_preserves_explicit_new_layout_choice(self):
        from sjtu_learning_assistant.version_bridge import project_local_settings
        from sjtu_learning_assistant.version_profiles import prepare_profile
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            store = SettingsStore(root / "settings.json")
            store.save(LocalSettings(archive_root=str(root / "archive"), organize_by_category=True))
            result = prepare_profile(root, "2.2.0", supported_revisions={"0016"},
                                     settings_projector=project_local_settings)
            migrated = SettingsStore(result["profile"] / "settings.json").load(environ={})
            self.assertTrue(migrated.organize_by_category)
            self.assertEqual(str(root / "archive"), migrated.archive_root)


class LegacyCourseArchiveMigrationTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.archive = self.root / "archive"
        self.archive.mkdir()
        self.engine = create_engine("sqlite+pysqlite:///" + str(self.root / "test.db"))
        Base.metadata.create_all(self.engine)
        self.addCleanup(self.engine.dispose)
        self.store = SettingsStore(self.root / "settings.json")
        self.store.save(LocalSettings(archive_root=str(self.archive)))
        self.service = DashboardService(self.engine, settings_store=self.store,
                                       local_projects_path=self.root / "projects.json")
        self.addCleanup(self.service.close)
        self.old = self.archive / "2026-2027 Fall/测试课程/其他/lecture.pdf"
        self.old.parent.mkdir(parents=True)
        self.content = b"existing local PDF bytes"
        self.old.write_bytes(self.content)
        with Session(self.engine) as session, session.begin():
            course = Course(source_id="course", name="测试课程", term_name="2026-2027 Fall", raw_data={})
            session.add(course)
            session.flush()
            root = CourseFolder(source_id="root", course_id=course.id, name="course files",
                                is_active=True, last_seen_at=NOW, raw_data={})
            session.add(root)
            session.flush()
            folder = CourseFolder(source_id="folder", course_id=course.id, name="Week 1",
                                  parent_folder_id=root.id, is_active=True, last_seen_at=NOW, raw_data={})
            session.add(folder)
            session.flush()
            session.add(CourseFile(source_id="file", course_id=course.id, folder_id=folder.id,
                filename="lecture.pdf", display_name="lecture.pdf", size=len(self.content),
                local_path=str(self.old), download_status="downloaded", download_attempts=2,
                downloaded_size=len(self.content), download_sha256=hashlib.sha256(self.content).hexdigest(),
                ai_category="other", ai_model="deprecated-model", is_active=True,
                last_seen_at=NOW, raw_data={}))
            self.course_id, self.folder_id = course.id, folder.id
        self.target = self.archive / "2026-2027 Fall/测试课程/Week 1/lecture.pdf"

    def record(self):
        with Session(self.engine) as session:
            return session.scalar(select(CourseFile).where(CourseFile.source_id == "file"))

    def test_startup_worker_migrates_without_ai_and_keeps_download_metadata(self):
        runner = Mock(side_effect=AssertionError("must not call AI"))
        settings = self.store.load()
        worker = CourseMarkdownSync(lambda: settings, self.service._course_markdown_paths,
                                    runner, archive_migrator=self.service._migrate_course_archive)
        worker.run_once()
        self.assertEqual("disabled", worker.status()["status"])
        self.assertEqual("completed", worker.status()["archive_migration"]["status"])
        self.assertEqual(self.content, self.target.read_bytes())
        self.assertFalse(self.old.exists())
        record = self.record()
        self.assertEqual(str(self.target), record.local_path)
        self.assertEqual(2, record.download_attempts)
        self.assertEqual("downloaded", record.download_status)
        self.assertEqual(hashlib.sha256(self.content).hexdigest(), record.download_sha256)
        runner.assert_not_called()
        with patch.object(self.service, "_new_archive_service", side_effect=AssertionError("already migrated")):
            worker.run_once()
        self.assertEqual("completed", worker.status()["archive_migration"]["status"])

    def test_sync_metadata_change_migrates_again_and_manual_category_stays(self):
        self.service._migrate_course_archive()
        with Session(self.engine) as session, session.begin():
            folder = session.get(CourseFolder, self.folder_id)
            folder.name = "Week 2"
        result = self.service._migrate_course_archive()
        renamed = self.target.parent.with_name("Week 2") / self.target.name
        self.assertEqual(1, result["moved"])
        self.assertEqual(self.content, renamed.read_bytes())
        with Session(self.engine) as session, session.begin():
            file = session.scalar(select(CourseFile).where(CourseFile.source_id == "file"))
            file.manual_override, file.manual_category = True, "courseware"
        result = self.service._migrate_course_archive()
        manual_target = self.archive / "2026-2027 Fall/测试课程/课件/lecture.pdf"
        self.assertEqual(self.content, manual_target.read_bytes())
        self.assertTrue(self.record().manual_override)
        self.assertEqual("courseware", self.record().manual_category)

    def _registered_knowledge(self, *, newline="\n", matching_hash=True):
        old_relative = self.old.relative_to(self.archive).as_posix()
        knowledge = self.archive / "Knowledge Markdown"
        mirror = knowledge / "Courses" / (old_relative + ".md")
        mirror.parent.mkdir(parents=True)
        body = "---\nsource: " + json.dumps(old_relative, ensure_ascii=False) + "\n---\n# 已付费编译正文\n"
        # 编译器存储LF；显式构造字节，避免测试被Windows默认CRLF转换污染摘要。
        payload = body.replace("\n", newline).encode("utf-8")
        mirror.write_bytes(payload)
        item = {"text_ready": True, "status": "completed", "source_hash": hashlib.sha256(self.content).hexdigest(),
                "mirror_hash": hashlib.sha256(payload if matching_hash else body.encode("utf-8")).hexdigest(), "attempts": 1,
                "paid_checkpoint": {"calls": 3, "approved": True}}
        marker = knowledge / "99_System/Course-Sync.json"
        marker.parent.mkdir(parents=True)
        marker.write_text(json.dumps({"version": 1, "source_root": str(self.archive), "items": {old_relative: item}}))
        return old_relative, knowledge, mirror, item, marker

    def _assert_registered_knowledge_moves(self, *, newline="\n"):
        old_relative, knowledge, mirror, item, marker = self._registered_knowledge(newline=newline)
        previous_bytes = mirror.read_bytes()
        result = self.service._migrate_course_archive()
        self.assertEqual("completed", result["status"], result["issues"])
        self.assertEqual(1, result["knowledge_migrated"])
        new_relative = self.target.relative_to(self.archive).as_posix()
        state = json.loads(marker.read_text())
        self.assertEqual({new_relative}, set(state["items"]))
        self.assertEqual(item["paid_checkpoint"], state["items"][new_relative]["paid_checkpoint"])
        self.assertEqual(old_relative, state["items"][new_relative]["compilation_source"])
        new_mirror = knowledge / "Courses" / (new_relative + ".md")
        self.assertIn("已付费编译正文", new_mirror.read_text())
        self.assertEqual(hashlib.sha256(new_mirror.read_bytes()).hexdigest(), state["items"][new_relative]["mirror_hash"])
        self.assertFalse(mirror.exists())
        backup = knowledge / "90_Inbox/PreviousPaths" / old_relative / (hashlib.sha256(previous_bytes).hexdigest() + ".md")
        self.assertEqual(previous_bytes, backup.read_bytes())
        self.assertEqual(0, self.service._migrate_course_archive()["moved"])

    def test_registered_knowledge_moves_without_paid_recompilation(self):
        self._assert_registered_knowledge_moves()

    def test_registered_crlf_knowledge_moves_with_matching_byte_digest(self):
        self._assert_registered_knowledge_moves(newline="\r\n")

    def test_crlf_change_after_registration_keeps_original_knowledge(self):
        old_relative, knowledge, mirror, item, marker = self._registered_knowledge(newline="\r\n", matching_hash=False)
        previous_bytes = mirror.read_bytes()
        result = self.service._migrate_course_archive()
        self.assertEqual("pending", result["status"])
        self.assertEqual(0, result["knowledge_migrated"])
        self.assertTrue(any("旧知识稿被人工修改" in issue for issue in result["issues"]))
        self.assertEqual(previous_bytes, mirror.read_bytes())
        self.assertEqual({old_relative}, set(json.loads(marker.read_text())["items"]))
        self.assertEqual(self.content, self.target.read_bytes())

    def test_conflict_preserves_both_files_and_stale_ai_does_not_control_tree(self):
        self.target.parent.mkdir(parents=True)
        self.target.write_bytes(b"user created different content")
        result = self.service._migrate_course_archive()
        self.assertEqual(1, result["moved"])
        moved = Path(self.record().local_path)
        self.assertNotEqual(self.target, moved)
        self.assertEqual(self.content, moved.read_bytes())
        self.assertEqual(b"user created different content", self.target.read_bytes())
        with Session(self.engine) as session:
            tree = build_material_tree(session, organize_by_category=False)
        course = tree["root"]["children"][0]["children"][0]
        self.assertEqual("Week 1", course["children"][0]["name"])
        file = course["children"][0]["children"][0]
        self.assertEqual("courseware", file["category"])

    def test_sync_in_progress_or_migration_error_does_not_change_file_or_sync_state(self):
        self.service._sync_lock.acquire()
        try:
            self.assertEqual("pending", self.service._migrate_course_archive()["status"])
            self.assertTrue(self.old.is_file())
        finally:
            self.service._sync_lock.release()
        settings = self.store.load()
        worker = CourseMarkdownSync(lambda: settings, self.service._course_markdown_paths, Mock(),
                                    archive_migrator=Mock(side_effect=RuntimeError("private path")))
        worker.run_once()
        self.assertEqual("disabled", worker.status()["status"])
        self.assertEqual("pending", worker.status()["archive_migration"]["status"])
        self.assertNotIn("private path", str(worker.status()))
        self.assertTrue(self.old.is_file())

    def test_locally_edited_original_is_preserved_without_repeating_migration(self):
        edited = b"edited by user after download; keep this version"
        self.old.write_bytes(edited)
        result = self.service._migrate_course_archive()
        self.assertEqual("completed", result["status"])
        self.assertEqual(edited, self.target.read_bytes())
        self.assertEqual(hashlib.sha256(self.content).hexdigest(), self.record().download_sha256)
        self.assertTrue(result["issues"])
        with patch.object(self.service, "_new_archive_service", side_effect=AssertionError("already migrated")):
            self.assertEqual("completed", self.service._migrate_course_archive()["status"])

    def test_already_canvas_organized_files_are_not_read_again_at_startup(self):
        self.target.parent.mkdir(parents=True)
        self.old.rename(self.target)
        with Session(self.engine) as session, session.begin():
            record = session.scalar(select(CourseFile).where(CourseFile.source_id == "file"))
            record.local_path = str(self.target)
        with patch("sjtu_learning_assistant.archive_service.ArchiveService._file_digest",
                   side_effect=AssertionError("must not rescan existing contents")):
            result = self.service._migrate_course_archive()
        self.assertEqual("completed", result["status"])
        self.assertEqual(1, result["unchanged"])
