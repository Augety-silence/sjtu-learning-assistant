from __future__ import annotations

import os
import errno
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from sjtu_learning_assistant.desktop_instance import DesktopInstance, DesktopInstanceError, restore_window
from sjtu_learning_assistant import desktop_instance as desktop


def test_duplicate_requests_window_and_owner_keeps_lock(tmp_path):
    first, second, third = (DesktopInstance(tmp_path) for _ in range(3))
    shown = threading.Event()
    try:
        assert first.acquire()
        assert not second.acquire()
        # 请求发生于 UI 初始化前，之后仍必须恢复窗口。
        first.watch(shown.set)
        assert shown.wait(2)
        assert not first.request.exists()
        assert not third.acquire()
        assert first.path.exists()
    finally:
        first.close()
        second.close()
        third.close()


def test_close_releases_lock_without_replacing_inode(tmp_path):
    first = DesktopInstance(tmp_path)
    assert first.acquire()
    identity = first.path.stat().st_ino
    first.close()
    next_instance = DesktopInstance(tmp_path)
    try:
        assert next_instance.acquire()
        assert next_instance.path.stat().st_ino == identity
    finally:
        next_instance.close()


def test_process_crash_releases_lock_and_pending_request_is_consumed(tmp_path):
    code = (
        "import sys,time; from pathlib import Path; "
        "from sjtu_learning_assistant.desktop_instance import DesktopInstance; "
        "owner=DesktopInstance(Path(sys.argv[1])); assert owner.acquire(); "
        "print('ready',flush=True); time.sleep(30)"
    )
    process = subprocess.Popen((sys.executable, "-u", "-c", code, str(tmp_path)), stdout=subprocess.PIPE, text=True)
    try:
        assert process.stdout.readline().strip() == "ready"
        duplicate = DesktopInstance(tmp_path)
        assert not duplicate.acquire()
        assert duplicate.request.exists()
        process.kill()
        process.wait(timeout=5)
        recovered = DesktopInstance(tmp_path)
        try:
            assert recovered.acquire()
            shown = threading.Event()
            recovered.watch(shown.set)
            assert shown.wait(2)
            assert not recovered.request.exists()
        finally:
            recovered.close()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


def test_concurrent_process_starts_have_only_one_owner(tmp_path):
    gate = tmp_path / "start-gate"
    code = """
import sys,time
from pathlib import Path
from sjtu_learning_assistant.desktop_instance import DesktopInstance
root,gate=map(Path,sys.argv[1:])
print('ready',flush=True)
while not gate.exists(): time.sleep(.01)
owner=DesktopInstance(root)
primary=owner.acquire()
print('primary' if primary else 'duplicate',flush=True)
if primary: time.sleep(2)
owner.close()
"""
    processes = [subprocess.Popen((sys.executable, "-u", "-c", code, str(tmp_path), str(gate)), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(4)]
    try:
        assert all(process.stdout.readline().strip() == "ready" for process in processes)
        gate.touch()
        results = [process.communicate(timeout=8) for process in processes]
        assert all(process.returncode == 0 for process in processes), results
        assert sum(stdout.strip() == "primary" for stdout, _ in results) == 1
        assert sum(stdout.strip() == "duplicate" for stdout, _ in results) == 3
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)


def test_pending_requests_merge_without_replace_and_survive_until_watch(tmp_path):
    owner, second, third = (DesktopInstance(tmp_path) for _ in range(3))
    shown = threading.Event()
    try:
        assert owner.acquire()
        with patch.object(desktop.os, 'replace', side_effect=AssertionError('同一唤回意图不能替换共享文件')) as replace:
            assert not second.acquire()
            identity = owner.request.stat().st_ino
            assert owner.request.read_bytes() == b''
            assert not third.acquire()
            assert owner.request.stat().st_ino == identity
            assert owner.request.exists() and owner.fd is not None
            replace.assert_not_called()
        owner.watch(shown.set)
        assert shown.wait(2) and not owner.request.exists()
    finally:
        owner.close()
        second.close()
        third.close()


@pytest.mark.parametrize('kind', ['directory', 'oversized', 'symlink', 'hardlink', 'permissions'])
def test_abnormal_pending_request_is_rejected_without_modifying_target(tmp_path, kind):
    if os.name == 'nt' and kind in {'symlink', 'hardlink', 'permissions'}:
        pytest.skip('POSIX链接创建与文件权限检查')
    owner, duplicate = DesktopInstance(tmp_path), DesktopInstance(tmp_path)
    assert owner.acquire()
    external = tmp_path / 'external'
    external.write_bytes(b'keep')
    try:
        if kind == 'directory':
            owner.request.mkdir()
        elif kind == 'symlink':
            owner.request.symlink_to(external)
        elif kind == 'hardlink':
            os.link(external, owner.request)
        else:
            owner.request.write_bytes(b'x' * (1025 if kind == 'oversized' else 1))
            owner.request.chmod(0o600 if kind == 'oversized' else 0o644)
        before = owner.request.lstat()
        with pytest.raises(DesktopInstanceError, match='请求文件'):
            duplicate.acquire()
        assert owner.request.lstat().st_ino == before.st_ino
        assert external.read_bytes() == b'keep'
    finally:
        owner.close()
        duplicate.close()


def test_watch_rejects_link_without_reading_or_unlinking_it(tmp_path):
    if os.name == 'nt':
        pytest.skip('创建符号链接需要Windows额外权限')
    owner = DesktopInstance(tmp_path)
    assert owner.acquire()
    external = tmp_path / 'external'
    external.write_bytes(b'keep')
    owner.request.symlink_to(external)
    shown = Mock()
    try:
        owner.watch(shown)
        time.sleep(0.3)
        shown.assert_not_called()
        assert owner.request.is_symlink() and external.read_bytes() == b'keep'
    finally:
        owner.close()


def windows_error(code):
    error = PermissionError(errno.EACCES, 'Windows删除中的请求文件')
    error.winerror = code
    return error


def fake_request_clock(monkeypatch):
    elapsed = [0.0]
    monkeypatch.setattr(desktop, 'monotonic', lambda: elapsed[0])
    monkeypatch.setattr(desktop, 'sleep', lambda duration: elapsed.__setitem__(0, elapsed[0] + duration))
    monkeypatch.setattr(desktop.sys, 'platform', 'win32')
    return elapsed


@pytest.mark.parametrize('code', [None, 5, 32, 33, 87])
def test_existing_request_directory_is_rejected_before_windows_open_error(tmp_path, monkeypatch, code):
    owner, duplicate = DesktopInstance(tmp_path), DesktopInstance(tmp_path)
    assert owner.acquire()
    owner.request.mkdir()
    sentinel = owner.request / 'untouched'
    sentinel.write_bytes(b'keep')
    identity = owner.request.lstat().st_ino
    elapsed = fake_request_clock(monkeypatch)
    original_open = os.open
    request_opens = []

    def opening(path, flags, mode=0o777):
        if Path(path) == owner.request:
            request_opens.append(path)
            raise (PermissionError(errno.EACCES, '目录不能按文件打开') if code is None
                   else windows_error(code))
        return original_open(path, flags, mode)

    monkeypatch.setattr(desktop.os, 'open', opening)
    try:
        with pytest.raises(DesktopInstanceError, match='请求文件无效'):
            duplicate.acquire()
        assert not request_opens and elapsed[0] == 0
        assert owner.request.lstat().st_ino == identity and sentinel.read_bytes() == b'keep'
        assert duplicate.fd is None and owner.fd is not None
    finally:
        owner.close()
        duplicate.close()


def test_valid_pending_request_merges_without_opening_windows_shared_target(tmp_path, monkeypatch):
    owner, duplicate = DesktopInstance(tmp_path), DesktopInstance(tmp_path)
    assert owner.acquire()
    owner.request.write_bytes(b'')
    owner.request.chmod(0o600)
    identity = owner.request.stat().st_ino
    elapsed = fake_request_clock(monkeypatch)
    original_open = os.open
    request_opens = []

    def opening(path, flags, mode=0o777):
        if Path(path) == owner.request:
            request_opens.append(path)
            raise windows_error(5)
        return original_open(path, flags, mode)

    monkeypatch.setattr(desktop.os, 'open', opening)
    try:
        assert not duplicate.acquire()
        assert not request_opens and elapsed[0] == 0
        assert owner.request.stat().st_ino == identity and owner.request.read_bytes() == b''
        assert duplicate.fd is None
    finally:
        owner.close()
        duplicate.close()


def test_windows_lstat_and_create_sharing_conflicts_recover_within_bound(tmp_path, monkeypatch):
    owner, duplicate = DesktopInstance(tmp_path), DesktopInstance(tmp_path)
    assert owner.acquire()
    elapsed = fake_request_clock(monkeypatch)
    original_open, original_lstat = os.open, Path.lstat
    failures = [5, 32, 33]
    probes = []

    def checking(path, *args, **kwargs):
        if path == owner.request and failures:
            probes.append(path)
            raise windows_error(failures[0])
        return original_lstat(path, *args, **kwargs)

    def opening(path, flags, mode=0o777):
        if Path(path) == owner.request and failures:
            raise windows_error(failures.pop(0))
        return original_open(path, flags, mode)

    monkeypatch.setattr(Path, 'lstat', checking)
    monkeypatch.setattr(desktop.os, 'open', opening)
    try:
        assert not duplicate.acquire()
        assert not failures and probes and 0 < elapsed[0] <= 1
        assert owner.request.exists() and owner.request.read_bytes() == b''
        assert duplicate.fd is None
    finally:
        owner.close()
        duplicate.close()


def test_pending_consumed_between_exclusive_open_and_lstat_is_republished(tmp_path, monkeypatch):
    owner, duplicate = DesktopInstance(tmp_path), DesktopInstance(tmp_path)
    assert owner.acquire()
    original_open = os.open
    raced = []
    def opening(path, flags, mode=0o777):
        if Path(path) == owner.request and not raced:
            raced.append(True)
            raise FileExistsError(errno.EEXIST, '请求已被watch消费')
        return original_open(path, flags, mode)
    monkeypatch.setattr(desktop.os, 'open', opening)
    try:
        assert not duplicate.acquire()
        assert raced and owner.request.exists()
    finally:
        owner.close()
        duplicate.close()


@pytest.mark.skipif(os.name == 'nt', reason='POSIX允许watch在新descriptor关闭前unlink')
def test_new_marker_consumed_before_fstat_does_not_fail_or_republish(tmp_path, monkeypatch):
    owner, duplicate = DesktopInstance(tmp_path), DesktopInstance(tmp_path)
    assert owner.acquire()
    original_open = os.open
    requests = []
    def opening(path, flags, mode=0o777):
        descriptor = original_open(path, flags, mode)
        if Path(path) == owner.request:
            requests.append(path)
            owner.request.unlink()
            assert os.fstat(descriptor).st_nlink == 0
        return descriptor
    monkeypatch.setattr(desktop.os, 'open', opening)
    try:
        assert not duplicate.acquire()
        assert len(requests) == 1 and not owner.request.exists() and duplicate.fd is None
    finally:
        owner.close()
        duplicate.close()


def test_windows_deleting_request_recovers_without_replacement(tmp_path, monkeypatch):
    owner, duplicate = DesktopInstance(tmp_path), DesktopInstance(tmp_path)
    assert owner.acquire()
    elapsed = fake_request_clock(monkeypatch)
    original_open = os.open
    failures = [5, 32, 33]
    def opening(path, flags, mode=0o777):
        if Path(path) == owner.request and failures:
            raise windows_error(failures.pop(0))
        return original_open(path, flags, mode)
    monkeypatch.setattr(desktop.os, 'open', opening)
    try:
        assert not duplicate.acquire()
        assert not failures and 0 < elapsed[0] <= 1
        assert owner.request.exists() and owner.request.read_bytes() == b''
    finally:
        owner.close()
        duplicate.close()


@pytest.mark.parametrize('probe_conflict', [False, True])
def test_windows_deleting_request_failure_is_bounded_and_reported(tmp_path, monkeypatch, probe_conflict):
    owner, duplicate = DesktopInstance(tmp_path), DesktopInstance(tmp_path)
    assert owner.acquire()
    elapsed = fake_request_clock(monkeypatch)
    original_open, original_lstat = os.open, Path.lstat
    calls = []
    def checking(path, *args, **kwargs):
        if probe_conflict and path == owner.request:
            raise windows_error(32)
        return original_lstat(path, *args, **kwargs)
    def opening(path, flags, mode=0o777):
        if Path(path) == owner.request:
            calls.append(path)
            raise windows_error(32)
        return original_open(path, flags, mode)
    monkeypatch.setattr(Path, 'lstat', checking)
    monkeypatch.setattr(desktop.os, 'open', opening)
    try:
        with pytest.raises(DesktopInstanceError) as error:
            duplicate.acquire()
        assert error.value.__cause__.winerror == 32
        assert elapsed[0] == 1 and len(calls) <= 52
        assert not owner.request.exists() and duplicate.fd is None
    finally:
        owner.close()
        duplicate.close()


@pytest.mark.parametrize('code', [None, 87])
def test_other_permission_errors_are_not_retried(tmp_path, monkeypatch, code):
    owner, duplicate = DesktopInstance(tmp_path), DesktopInstance(tmp_path)
    assert owner.acquire()
    elapsed = fake_request_clock(monkeypatch)
    original_open = os.open
    failure = PermissionError(errno.EACCES, '权限失败') if code is None else windows_error(code)
    def opening(path, flags, mode=0o777):
        if Path(path) == owner.request:
            raise failure
        return original_open(path, flags, mode)
    monkeypatch.setattr(desktop.os, 'open', opening)
    try:
        with pytest.raises(DesktopInstanceError) as error:
            duplicate.acquire()
        assert error.value.__cause__ is failure and elapsed[0] == 0
    finally:
        owner.close()
        duplicate.close()


@pytest.mark.skipif(os.name == "nt", reason="POSIX 私有目录及符号链接契约")
@pytest.mark.parametrize("target", ("directory", "lock"))
def test_symlink_is_rejected_without_modifying_target(tmp_path, target):
    external = tmp_path / "untouched"
    external.write_bytes(b"keep")
    owner = DesktopInstance(tmp_path)
    owner.directory.parent.mkdir()
    if target == "directory":
        owner.directory.symlink_to(external)
    else:
        owner.directory.mkdir(mode=0o700)
        owner.path.symlink_to(external)
    with pytest.raises(DesktopInstanceError):
        owner.acquire()
    assert external.read_bytes() == b"keep"


def test_macos_restore_runs_on_ui_thread_and_unminimizes():
    native = Mock()
    native.isMiniaturized.return_value = True
    app = Mock()
    queued = []
    appkit = SimpleNamespace(NSApplication=SimpleNamespace(sharedApplication=lambda: app))
    helper = SimpleNamespace(callAfter=queued.append)
    with patch("sjtu_learning_assistant.desktop_instance.sys.platform", "darwin"), patch.dict(sys.modules, {"AppKit": appkit, "PyObjCTools": SimpleNamespace(AppHelper=helper)}):
        restore_window(SimpleNamespace(native=native))
    native.makeKeyAndOrderFront_.assert_not_called()
    queued.pop()()
    native.deminiaturize_.assert_called_once_with(None)
    native.makeKeyAndOrderFront_.assert_called_once_with(None)
    app.activateIgnoringOtherApps_.assert_called_once_with(True)


def test_windows_restore_runs_on_ui_thread_and_restores_minimized_form():
    states = SimpleNamespace(Minimized=1, Normal=2)
    native = Mock(IsDisposed=False, WindowState=states.Minimized)
    queued = []
    native.BeginInvoke.side_effect = queued.append
    with patch("sjtu_learning_assistant.desktop_instance.sys.platform", "win32"), patch.dict(sys.modules, {"System": SimpleNamespace(Action=lambda action: action), "System.Windows.Forms": SimpleNamespace(FormWindowState=states)}):
        restore_window(SimpleNamespace(native=native))
    native.Show.assert_not_called()
    queued.pop()()
    assert native.WindowState == states.Normal
    native.Show.assert_called_once_with()
    native.Activate.assert_called_once_with()
