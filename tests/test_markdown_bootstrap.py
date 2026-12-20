"""Current-term output may bootstrap course sync only with its own verified state."""
from datetime import datetime, timezone
import hashlib
import json
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from sjtu_learning_assistant.course_markdown_sync import CourseMarkdownSync
from sjtu_learning_assistant.current_term_markdown import (
    CurrentTermMarkdown, ready_records, validate_current_term_bootstrap,
)
from sjtu_learning_assistant.local_settings import LocalSettings
from sjtu_learning_assistant.models import Base, Course, CourseFile


@pytest.fixture
def foundation(tmp_path):
    root = tmp_path / "archive"
    root.mkdir()
    engine = create_engine("sqlite:///" + str(tmp_path / "app.db"))
    Base.metadata.create_all(engine)
    settings = LocalSettings(archive_root=str(root), current_term_md_enabled=True,
                             course_markdown_enabled=True)
    payload = "关系查询的本学期基础原稿。".encode()
    stamp = datetime(2026, 12, 20, tzinfo=timezone.utc)
    with Session(engine) as session, session.begin():
        session.add(Course(id=11, source_id="100501", name="数据库", term_name="2026 秋", raw_data={}))
        session.flush()
        session.add(CourseFile(id=22, source_id="1001", course_id=11, display_name="lecture.txt",
            size=len(payload), source_updated_at=stamp, last_seen_at=stamp, is_active=True))
    def download(source_id, directory, size, cancelled):
        path = directory / "source.bin"
        path.write_bytes(payload)
        sha = hashlib.sha256(payload).hexdigest()
        (directory / "download.json").write_text(json.dumps({"source_id": source_id, "size": len(payload), "sha256": sha}))
        return path, len(payload), sha
    current = CurrentTermMarkdown(engine, lambda: settings, download)
    assert current.run_once()["completed"] == 1
    runner = Mock(side_effect=AssertionError("No model is needed to bootstrap the manifest"))
    worker = CourseMarkdownSync(lambda: settings, lambda: [], runner,
        bootstrap_validator=lambda source, target: validate_current_term_bootstrap(engine, source))
    yield engine, root, settings, worker, runner
    worker.close()
    engine.dispose()


def test_current_term_first_bootstraps_course_sync_without_rewriting(foundation):
    engine, root, settings, worker, runner = foundation
    records = ready_records(engine, root)
    assert len(records) == 1
    md = root / records[0]["md_path"]
    before = md.read_bytes()
    assert validate_current_term_bootstrap(engine, root)
    worker.run_once()
    assert worker.status()["status"] != "blocked"
    marker = root / "Knowledge Markdown" / "99_System" / "Course-Sync.json"
    assert marker.is_file()
    assert json.loads(marker.read_text())["items"] == {}
    assert md.read_bytes() == before
    runner.assert_not_called()


@pytest.mark.parametrize("location", ["", "Current Term", "Current Term/Documents"])
def test_unknown_files_block_and_are_preserved(foundation, location):
    engine, root, settings, worker, runner = foundation
    stranger = root / "Knowledge Markdown" / location / "my-notes.txt"
    stranger.write_text("人工笔记保留", encoding="utf-8")
    assert not validate_current_term_bootstrap(engine, root)
    worker.run_once()
    assert worker.status()["status"] == "blocked"
    assert stranger.read_text() == "人工笔记保留"
    assert not (root / "Knowledge Markdown" / "99_System" / "Course-Sync.json").exists()


def test_unknown_directory_symlink_blocks_without_following(foundation):
    engine, root, settings, worker, runner = foundation
    outside = root.parent / "manual"
    outside.mkdir()
    note = outside / "note.txt"
    note.write_text("保留", encoding="utf-8")
    (root / "Knowledge Markdown" / "Current Term" / "unknown").symlink_to(outside, target_is_directory=True)
    assert not validate_current_term_bootstrap(engine, root)
    worker.run_once()
    assert worker.status()["status"] == "blocked"
    assert note.read_text() == "保留"


def test_modified_registered_md_is_not_accepted_or_overwritten(foundation):
    engine, root, settings, worker, runner = foundation
    md = root / ready_records(engine, root)[0]["md_path"]
    revised = md.read_text() + "\n人工修订"
    md.write_text(revised, encoding="utf-8")
    worker.run_once()
    assert worker.status()["status"] == "blocked"
    assert md.read_text() == revised


def test_unregistered_foundation_is_rejected_without_validator(foundation):
    engine, root, settings, worker, runner = foundation
    worker.bootstrap_validator = None
    worker.run_once()
    assert worker.status()["status"] == "blocked"
    assert not (root / "Knowledge Markdown" / "99_System" / "Course-Sync.json").exists()
