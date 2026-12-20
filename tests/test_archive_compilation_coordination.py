"""手动归档与后台编译协调；真实进程锁及合成在途付费响应。"""
from contextlib import contextmanager
import errno
import json
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from office_fixtures import build_pdf, knowledge_response
from sjtu_learning_assistant import course_markdown_sync as sync_module
from sjtu_learning_assistant import knowledge_documents as documents
from sjtu_learning_assistant.course_markdown_sync import CourseMarkdownSync
from sjtu_learning_assistant.knowledge_documents import KnowledgeTargetBusy, target_lock
from sjtu_learning_assistant.local_settings import LocalSettings


@pytest.fixture
def held_target(tmp_path):
    target = tmp_path / "Knowledge Markdown"
    script = """from pathlib import Path
import sys
from sjtu_learning_assistant.knowledge_documents import target_lock
with target_lock(Path(sys.argv[1])):
    print('ready', flush=True)
    sys.stdin.readline()
"""
    process = subprocess.Popen([sys.executable, "-c", script, str(target)],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True)
    def release():
        if process.poll() is None:
            process.stdin.write("\n")
            process.stdin.flush()
            process.wait(timeout=5)
    try:
        assert process.stdout.readline().strip() == "ready", process.stderr.read()
        yield target, release
    finally:
        release()
        process.stdin.close()
        process.stdout.close()
        process.stderr.close()


def test_default_lock_is_nonblocking_and_keeps_companion_file(held_target):
    target, release = held_target
    path = target / "99_System" / "Document-Compiler.lock"
    identity = path.stat().st_ino
    started = time.monotonic()
    with pytest.raises(KnowledgeTargetBusy):
        with target_lock(target):
            pytest.fail("真实进程仍持锁")
    assert time.monotonic() - started < .5
    release()
    with target_lock(target):
        assert path.stat().st_ino == identity
    # Windows msvcrt 的字节锁禁止另一个句柄读取；解锁后验证仍是同一文件和原内容。
    assert path.stat().st_ino == identity and path.read_bytes() == b"0"


def test_waiting_lock_acquires_after_real_holder_releases(held_target):
    target, release = held_target
    checkpoint = Mock()
    timer = threading.Timer(.12, release)
    timer.start()
    try:
        with target_lock(target, wait_timeout=2, checkpoint=checkpoint):
            assert checkpoint.call_count >= 3
    finally:
        timer.join(timeout=5)


def test_waiting_lock_times_out_without_deleting_lock(held_target):
    target, _ = held_target
    started = time.monotonic()
    with pytest.raises(KnowledgeTargetBusy):
        with target_lock(target, wait_timeout=.12):
            pytest.fail("不应取得仍持有的锁")
    assert .10 <= time.monotonic() - started < 1
    assert (target / "99_System" / "Document-Compiler.lock").is_file()


@pytest.mark.skipif(sys.platform == 'win32', reason='POSIX flock 错误分类')
@pytest.mark.parametrize('code', (errno.EACCES, errno.EBADF, errno.EIO))
def test_permission_and_other_io_errors_are_not_lock_contention(tmp_path, monkeypatch, code):
    import fcntl
    failure = PermissionError(code, 'synthetic permission error') if code == errno.EACCES else OSError(code, 'synthetic IO error')
    locking = Mock(side_effect=failure)
    monkeypatch.setattr(fcntl, 'flock', locking)
    sleep = Mock(side_effect=AssertionError('非竞争错误不得等待'))
    monkeypatch.setattr(documents.time, 'sleep', sleep)
    with pytest.raises(OSError) as result:
        with target_lock(tmp_path / 'output', wait_timeout=2):
            pass
    assert result.value is failure
    locking.assert_called_once()
    sleep.assert_not_called()


def test_wait_checkpoint_can_cancel_without_claiming_busy(held_target):
    target, release = held_target
    calls = []
    def checkpoint():
        calls.append(1)
        if len(calls) == 3:
            raise RuntimeError('synthetic cancellation')
    with pytest.raises(RuntimeError, match='synthetic cancellation'):
        with target_lock(target, wait_timeout=2, checkpoint=checkpoint):
            pass
    release()
    with target_lock(target):
        pass


def test_windows_byte_lock_retries_and_unlocks(tmp_path, monkeypatch):
    locking = Mock(side_effect=[OSError(errno.EACCES, 'byte locked'), None, None])
    windows = SimpleNamespace(LK_NBLCK=2, LK_UNLCK=0, locking=locking)
    monkeypatch.setattr(documents, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setitem(sys.modules, 'msvcrt', windows)
    with target_lock(tmp_path / 'output', wait_timeout=1):
        pass
    assert [call.args[1:] for call in locking.call_args_list] == [(2, 1), (2, 1), (0, 1)]


def test_windows_access_denied_is_not_retried(tmp_path, monkeypatch):
    failure = PermissionError(errno.EACCES, 'access denied')
    failure.winerror = 5
    locking = Mock(side_effect=failure)
    monkeypatch.setattr(documents, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setitem(sys.modules, 'msvcrt', SimpleNamespace(LK_NBLCK=2, LK_UNLCK=0, locking=locking))
    with pytest.raises(PermissionError) as result:
        with target_lock(tmp_path / 'output', wait_timeout=1):
            pass
    assert result.value is failure
    locking.assert_called_once()


@pytest.fixture
def worker(tmp_path):
    source = tmp_path / 'archive'
    source.mkdir()
    settings = LocalSettings(archive_root=str(source), course_markdown_enabled=True,
                             ai_enabled=True, ai_key_saved=True)
    service = CourseMarkdownSync(lambda: settings, Mock(return_value=[]), Mock())
    yield service, source
    service.close()


def test_archive_pause_skips_new_cycle_and_resumes_after_nested_exit(worker):
    service, source = worker
    migrator = Mock(return_value={'status': 'completed'})
    service.archive_migrator = migrator
    service._manual_requests['synthetic'] = {'request_id': 'persisted-request'}
    service._cancel = threading.Event()
    previous = service._cancel
    with service.pause_for_archive():
        assert previous.is_set()
        service._wake.clear()
        with service.pause_for_archive():
            service.run_once()
            assert service.status()['status'] == 'paused'
        assert not service._wake.is_set()
        service.run_once()
        migrator.assert_not_called()
        service.paths.assert_not_called()
        assert service._cancel is previous and service._manual_requests
        assert not (source / 'Knowledge Markdown').exists()
    assert service._wake.is_set()
    service._cycle = Mock()
    service.run_once()
    service._cycle.assert_called_once()
    assert service._cancel is not previous and not service._cancel.is_set()
    assert service._manual_requests


def test_pause_at_target_lock_does_not_replace_cancel_event(worker, monkeypatch):
    service, _ = worker
    previous = service._cancel
    service._cycle = Mock()
    @contextmanager
    def concurrent_pause(target):
        with target_lock(target), service.pause_for_archive():
            yield
    monkeypatch.setattr(sync_module, 'target_lock', concurrent_pause)
    service.run_once()
    service._cycle.assert_not_called()
    assert service._cancel is previous and previous.is_set()
    assert service.status()['status'] == 'paused' and service._wake.is_set()


def test_pause_receives_inflight_response_and_preserves_paid_checkpoint(worker):
    service, source = worker
    path = build_pdf(source / 'lecture.pdf', ('合成第一页',))
    service.paths = lambda: [path]
    entered, release = threading.Event(), threading.Event()
    calls = []
    def runner(model, system, content):
        calls.append(system)
        entered.set()
        assert release.wait(5)
        return knowledge_response(model, system, content)
    service.runner = runner
    cycle = threading.Thread(target=service.run_once)
    cycle.start()
    try:
        assert entered.wait(5)
        previous = service._cancel
        with service.pause_for_archive():
            assert service._cancel is previous and previous.is_set()
            release.set()
            cycle.join(timeout=5)
            assert not cycle.is_alive()
            target = source / 'Knowledge Markdown'
            receipts = list(target.glob('90_Inbox/Documents/*/*/responses/page-0001-*.json'))
            assert len(receipts) == 1 and json.loads(receipts[0].read_text())['response']
            manifest = json.loads((target / '99_System/Course-Sync.json').read_text())
            assert manifest['quota']['used'] == 1 and len(calls) == 1
            assert service.status()['status'] == 'paused'
            with target_lock(target):
                pass  # 原worker已排空并释放锁，手动整理可继续。
        assert service._wake.is_set()
    finally:
        release.set()
        cycle.join(timeout=5)
