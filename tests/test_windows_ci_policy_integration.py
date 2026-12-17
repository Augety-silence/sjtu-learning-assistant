"""CI 策略须在子进程启动前生效，退出和启动失败均须恢复。"""
import ctypes
from pathlib import Path

import pytest

from scripts import verify_windows_normal_startup as normal
from scripts import windows_ci_webview2_policy as policy_module


class Function:
    def __init__(self, name, events, spawn_ok):
        self.name, self.events, self.spawn_ok = name, events, spawn_ok

    def __call__(self, *args):
        self.events.append(self.name)
        if self.name == 'CreateJobObjectW':
            return 1
        if self.name == 'CreateProcessW':
            if self.spawn_ok:
                info = ctypes.cast(args[-1], ctypes.POINTER(normal.PROCESSINFO)).contents
                info.process, info.thread = 2, 3
            return self.spawn_ok
        if self.name == 'ResumeThread':
            return 0
        return True


class Library:
    def __init__(self, events, spawn_ok):
        self.events, self.spawn_ok, self.functions = events, spawn_ok, {}

    def __getattr__(self, name):
        if name not in self.functions:
            self.functions[name] = Function(name, self.events, self.spawn_ok)
        return self.functions[name]


@pytest.mark.parametrize('spawn_ok', [True, False])
def test_policy_installed_before_process_and_restored_after_native_handles(monkeypatch, tmp_path, spawn_ok):
    events = []
    library = Library(events, spawn_ok)
    monkeypatch.setattr(ctypes, 'WinDLL', lambda *a, **k: library, raising=False)

    class Lease:
        def close(self):
            events.append('restore_policy')

    def install(application, env):
        assert application.name == 'SJTU Learning Assistant.exe'
        assert env == {'WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS': '--remote-debugging-port=1234'}
        events.append('install_policy')
        return Lease()

    monkeypatch.setattr(policy_module, 'install_ci_policy', install)
    application = tmp_path / 'SJTU Learning Assistant.exe'
    env = {'WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS': '--remote-debugging-port=1234'}
    if spawn_ok:
        native = normal.OwnedWindowsProcess(application, env, tmp_path)
        assert native.cleanup()
        assert native.cleanup()
    else:
        with pytest.raises(normal.GateError) as caught:
            normal.OwnedWindowsProcess(application, env, tmp_path)
        assert caught.value.stage == 'spawn'
    assert events.index('install_policy') < events.index('CreateProcessW')
    assert events.index('restore_policy') > max(i for i, item in enumerate(events) if item == 'CloseHandle')
    assert events.count('restore_policy') == 1


def test_policy_restore_failure_cannot_pass_cleanup():
    native = normal.OwnedWindowsProcess.__new__(normal.OwnedWindowsProcess)
    native.info, native.job = normal.PROCESSINFO(), None

    class Lease:
        def close(self):
            raise OSError('synthetic registry restoration failure')

    native.ci_policy = Lease()
    assert native.cleanup() is False
