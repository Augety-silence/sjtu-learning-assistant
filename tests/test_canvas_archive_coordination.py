"""Canvas 整理与真实编译锁竞争；验证原件、回执、并发与关闭行为。"""
from contextlib import contextmanager
import hashlib
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from desktop_app import DesktopBridge
from sjtu_learning_assistant.archive_service import ArchiveFileContext, ArchiveService
from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.knowledge_documents import target_lock, KnowledgeTargetBusy


def organizer(root):
    source = root / "2026 秋" / "课程" / "其他" / "lecture.pdf"
    source.parent.mkdir(parents=True)
    content = b"retained downloaded original"
    source.write_bytes(content)
    context = ArchiveFileContext(
        source_id="canvas-42", course_name="课程", term_name="2026 秋",
        display_name="lecture.pdf", expected_size=len(content), source_updated_at=None,
        local_path=str(source), download_status="downloaded", download_attempts=1,
        downloaded_size=len(content), downloaded_sha256=hashlib.sha256(content).hexdigest(),
        downloaded_source_updated_at=None, folder_names=("Week 1",),
        canvas_folder_names=("Week 1",), course_id=1)
    service = ArchiveService(SimpleNamespace(), None, archive_root=root,
                             organize_by_category=False)
    service._load_contexts = lambda **kw: [context]
    service._update_local_path = Mock()
    return service, source, content


def dashboard(root, archive, worker=None):
    service = object.__new__(DashboardService)
    service._client_lock = threading.RLock()
    service._closed = False
    service._effective_settings = lambda: SimpleNamespace(
        archive_root=str(root), organize_by_category=False)
    service._new_archive_service = Mock(return_value=archive)
    service._close_archive_service = Mock()
    service._notify_course_markdown_sync = Mock()
    if worker is not None:
        service._course_markdown_instance = worker
    return service


def test_organize_waits_for_real_background_lock_and_keeps_original(tmp_path):
    archive, source, content = organizer(tmp_path)
    target = tmp_path / "Knowledge Markdown"
    held, release = threading.Event(), threading.Event()
    def compile_in_flight():
        with target_lock(target):
            held.set()
            assert release.wait(3)
    thread = threading.Thread(target=compile_in_flight)
    thread.start()
    assert held.wait(3)
    events = []
    @contextmanager
    def pause():
        events.append("pause")
        release.set()
        yield
        events.append("resume")
    service = dashboard(tmp_path, archive, SimpleNamespace(pause_for_archive=pause))
    try:
        result = DesktopBridge(service).invoke("archive_organize")
        assert result["ok"] is True
        assert result["data"]["moved"] == 1
        assert result["data"]["failed"] == 0
        assert (tmp_path / "2026 秋/课程/Week 1/lecture.pdf").read_bytes() == content
        assert not source.exists()
        assert events == ["pause", "resume"]
    finally:
        release.set()
        thread.join(3)
    service._close_archive_service.assert_called_once_with(archive)


def test_timeout_is_safe_bridge_error_without_moving_files(tmp_path):
    archive, source, content = organizer(tmp_path)
    archive.organize_current_term = Mock(side_effect=KnowledgeTargetBusy("busy"))
    service = dashboard(tmp_path, archive)
    result = DesktopBridge(service).invoke("archive_organize")
    assert result["ok"] is False
    assert result["error"]["code"] == "operation_failed"
    assert "后台知识库" in result["error"]["message"]
    assert "internal_error" not in result["error"]["code"]
    assert source.read_bytes() == content
    service._close_archive_service.assert_called_once_with(archive)
    assert service._archive_organize_lock.acquire(blocking=False)
    service._archive_organize_lock.release()


def test_fast_duplicate_does_not_start_second_migration(tmp_path):
    archive, _, _ = organizer(tmp_path)
    entered, release = threading.Event(), threading.Event()
    original = archive.organize_current_term
    def organize(**kwargs):
        entered.set()
        assert release.wait(3)
        return original(**kwargs)
    archive.organize_current_term = Mock(side_effect=organize)
    service = dashboard(tmp_path, archive)
    results = []
    thread = threading.Thread(target=lambda: results.append(service.organize_archive()))
    thread.start()
    assert entered.wait(3)
    try:
        result = DesktopBridge(service).invoke("archive_organize")
        assert result["ok"] is False
        assert "正在整理" in result["error"]["message"]
        assert archive.organize_current_term.call_count == 1
    finally:
        release.set()
        thread.join(3)
    assert results[0]["moved"] == 1


def test_close_checkpoint_stops_wait_and_preserves_files(tmp_path):
    archive, source, content = organizer(tmp_path)
    service = dashboard(tmp_path, archive)
    service._closed = True
    with target_lock(tmp_path / "Knowledge Markdown"):
        result = DesktopBridge(service).invoke("archive_organize")
    assert result["ok"] is False
    assert "关闭" in result["error"]["message"]
    assert source.read_bytes() == content
    service._close_archive_service.assert_called_once_with(archive)


def test_manual_migration_uses_wait_but_background_default_still_fast(tmp_path):
    archive, source, _ = organizer(tmp_path)
    service = dashboard(tmp_path, archive)
    with target_lock(tmp_path / "Knowledge Markdown"):
        with pytest.raises(KnowledgeTargetBusy):
            archive.organize_current_term(all_courses=True)
    assert source.exists()
    archive.organize_current_term = Mock(wraps=archive.organize_current_term)
    assert service.organize_archive()["moved"] == 1
    archive.organize_current_term.assert_called_once_with(
        all_courses=True, lock_wait_seconds=30)
