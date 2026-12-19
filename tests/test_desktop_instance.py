from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from sjtu_learning_assistant.desktop_instance import DesktopInstance, DesktopInstanceError, restore_window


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
