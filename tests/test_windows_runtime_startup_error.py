"""版本 runtime hook 的窗口化失败诊断，不启动应用或读取真实用户配置。"""
import ctypes
from concurrent.futures import ThreadPoolExecutor
import io
from pathlib import Path
import runpy
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest


HOOK = Path(__file__).resolve().parents[1] / "packaging/runtime_hooks/version_bridge.py"


class VersionProfileError(RuntimeError):
    pass


def invoke_hook(monkeypatch, root, *, error=None, option=None, frozen=True,
                stderr=None, messagebox=None, local_root=None, platform="win32"):
    entry = Mock(side_effect=error)
    module = ModuleType("sjtu_learning_assistant.version_bridge")
    module.runtime_entry = entry
    dialog = messagebox or Mock()
    with monkeypatch.context() as context:
        context.setitem(sys.modules, module.__name__, module)
        context.setattr(sys, "platform", platform)
        context.setattr(sys, "frozen", frozen, raising=False)
        context.setattr(sys, "argv", ["synthetic-app.exe"] + ([option] if option else []))
        context.setattr(sys, "stderr", stderr)
        context.setenv("LOCALAPPDATA", str(root) if local_root is None else local_root)
        context.setattr(ctypes, "windll", SimpleNamespace(user32=SimpleNamespace(MessageBoxW=dialog)), raising=False)
        try:
            namespace = runpy.run_path(str(HOOK))
        except BaseException as caught:
            return caught, entry, dialog
    return namespace, entry, dialog


def log_path(root):
    return root / "SJTU Learning Assistant/logs/startup.log"


def test_normal_success_keeps_runtime_behavior_without_creating_diagnostics(tmp_path, monkeypatch):
    result, entry, dialog = invoke_hook(monkeypatch, tmp_path)
    assert isinstance(result, dict)
    entry.assert_called_once_with()
    dialog.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_windowed_failure_shows_fixed_chinese_and_exits_without_changing_profile(tmp_path, monkeypatch):
    original = tmp_path / "SJTU Learning Assistant/version-profiles/2.1/profile.json"
    original.parent.mkdir(parents=True)
    original.write_bytes(b"synthetic-original-corrupt-profile")
    error = VersionProfileError("synthetic-secret /Users/private/profile.json")
    result, entry, dialog = invoke_hook(monkeypatch, tmp_path, error=error)
    assert isinstance(result, SystemExit) and result.code == 1
    entry.assert_called_once_with()
    dialog.assert_called_once()
    args = dialog.call_args.args
    assert args[0] is None and args[2:] == ("SJTU 学习助手", 0x10)
    assert "版本配置初始化失败" in args[1] and "原资料已保留" in args[1]
    assert "synthetic-secret" not in args[1] and "/Users/private" not in args[1]
    assert original.read_bytes() == b"synthetic-original-corrupt-profile"
    log = log_path(tmp_path).read_text(encoding="utf-8")
    assert "stage=version_runtime error_type=VersionProfileError" in log
    assert "synthetic-secret" not in log and "/Users/private" not in log
    assert log_path(tmp_path).stat().st_size <= 16 * 1024


def test_failure_with_console_keeps_safe_stderr_and_does_not_create_empty_profile(tmp_path, monkeypatch):
    stderr = io.StringIO()
    result, _, dialog = invoke_hook(monkeypatch, tmp_path, error=RuntimeError("private-secret"), stderr=stderr)
    assert isinstance(result, SystemExit) and result.code == 1
    assert "版本配置初始化失败" in stderr.getvalue()
    assert "private-secret" not in stderr.getvalue()
    dialog.assert_called_once()
    assert not (tmp_path / "SJTU Learning Assistant/version-profiles").exists()


@pytest.mark.parametrize("option", ["--office-self-test", "--windows-campus-self-test", "--version-compat-check"])
def test_helper_errors_are_unchanged_and_do_not_show_normal_startup_dialog(tmp_path, monkeypatch, option):
    error = RuntimeError("helper-original-error")
    result, entry, dialog = invoke_hook(monkeypatch, tmp_path, error=error, option=option)
    assert result is error
    entry.assert_called_once_with()
    dialog.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_non_frozen_error_is_unchanged(tmp_path, monkeypatch):
    error = RuntimeError("dev-original-error")
    result, _, dialog = invoke_hook(monkeypatch, tmp_path, error=error, frozen=False)
    assert result is error
    dialog.assert_not_called()
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_other_platforms_keep_original_failure_behavior(tmp_path, monkeypatch, platform):
    error = VersionProfileError("original-error")
    result, _, dialog = invoke_hook(monkeypatch, tmp_path, error=error, platform=platform)
    assert result is error
    dialog.assert_not_called()
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("option", ["--office-self-test", "--windows-campus-self-test", "--version-compat-check"])
def test_helper_system_exit_is_not_converted_to_failure(tmp_path, monkeypatch, option):
    exit_status = SystemExit(0)
    result, _, dialog = invoke_hook(monkeypatch, tmp_path, error=exit_status, option=option)
    assert result is exit_status
    dialog.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_unavailable_log_does_not_block_error_dialog(tmp_path, monkeypatch):
    result, _, dialog = invoke_hook(monkeypatch, tmp_path, error=RuntimeError("private-secret"), local_root="relative-root")
    assert isinstance(result, SystemExit) and result.code == 1
    dialog.assert_called_once()
    assert "日志无法保存" in dialog.call_args.args[1]
    assert not list(tmp_path.iterdir())


def test_full_log_is_preserved_and_never_grows_past_limit(tmp_path, monkeypatch):
    log = log_path(tmp_path)
    log.parent.mkdir(parents=True)
    prior = b"x" * (16 * 1024)
    log.write_bytes(prior)
    result, _, dialog = invoke_hook(monkeypatch, tmp_path, error=RuntimeError("private-secret"))
    assert isinstance(result, SystemExit) and result.code == 1
    assert log.read_bytes() == prior
    assert "日志无法保存" in dialog.call_args.args[1]


def test_concurrent_failures_cannot_exceed_log_limit(tmp_path, monkeypatch):
    namespace, _, _ = invoke_hook(monkeypatch, tmp_path)
    log = log_path(tmp_path)
    log.parent.mkdir(parents=True)
    prior = b"x" * (16 * 1024 - 100)
    log.write_bytes(prior)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    write = namespace["_write_failure_log"]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: write("VersionProfileError"), range(8)))
    assert sum(results) == 1
    assert log.stat().st_size <= 16 * 1024
    assert log.read_bytes().startswith(prior)


def test_messagebox_failure_still_exits_with_safe_log(tmp_path, monkeypatch):
    dialog = Mock(side_effect=OSError("private-native-error"))
    result, _, _ = invoke_hook(monkeypatch, tmp_path, error=RuntimeError("private-secret"), messagebox=dialog)
    assert isinstance(result, SystemExit) and result.code == 1
    assert "error_type=RuntimeError" in log_path(tmp_path).read_text(encoding="utf-8")
    assert "private" not in log_path(tmp_path).read_text(encoding="utf-8")


def test_unrecognized_exception_name_does_not_enter_diagnostics(tmp_path, monkeypatch):
    sensitive_name = type("synthetic_private_exception_name", (Exception,), {})
    result, _, dialog = invoke_hook(monkeypatch, tmp_path, error=sensitive_name("private-secret"))
    assert isinstance(result, SystemExit) and result.code == 1
    assert "error_type=unknown" in log_path(tmp_path).read_text(encoding="utf-8")
    assert "synthetic_private" not in log_path(tmp_path).read_text(encoding="utf-8")
    assert "synthetic_private" not in dialog.call_args.args[1]
