"""独立备用目录门禁的真实调用边界、拒绝路径及 ACL 恢复责任测试。"""
from __future__ import annotations

import json
from pathlib import Path, PureWindowsPath
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts import verify_windows_fallback_startup as gate


def fixture_bundle(tmp_path, monkeypatch):
    bundle = tmp_path / "合成 应用"
    bundle.mkdir()
    application = bundle / "SJTU Learning Assistant.exe"
    application.write_bytes(b"synthetic executable; not native proof")
    index = bundle / "index.html"
    index.write_bytes(b"synthetic frontend; not native proof")
    monkeypatch.setattr(gate.normal, "frontend_snapshot", lambda path: (index, {}))
    monkeypatch.setattr(gate.sys, "platform", "win32")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    return bundle, application, index


def launch_proof():
    value = {key: True for key in ("ok", "normal_gui_invoked", "argv_no_parameters", "app_shell", "bridge_ready",
        "real_bridge_readback", "window_and_page_owned", "normal_closed", "owned_children_reaped")}
    value.update(stage="complete", reason="ok", target_info_initial_blank=False, profile={"version": gate.__version__,
        "line": ".".join(gate.__version__.split(".")[:2]), "database_seed": "empty", "sqlite_integrity": "ok",
        "sqlite_revision": gate.normal.expected_schema_version(), "empty_learning_tables": True,
        "settings_json_present": False})
    return value


def native_fixture(application, index):
    report = gate.report_base(application, index)
    report.update(ok=True, stage="complete", reason="ok", proof=launch_proof(),
        actual_userdata_matches_fallback=True, actual_userdata_avoids_denied=True)
    report["scope"]["frozen_application_invoked"] = True
    return report


@pytest.mark.parametrize(("platform", "local_directory"), [
    ("win32", "home/AppData/Local"), ("linux", "local"), ("darwin", "local"),
])
def test_fixture_has_valid_existing_profile_and_preserves_empty_database_contract(
    tmp_path, monkeypatch, platform, local_directory,
):
    monkeypatch.setattr(gate.sys, "platform", platform)
    value = gate.prepare_fixture(tmp_path)
    profile = Path(value["denied"]).parent.parent
    metadata = json.loads((profile / "profile.json").read_text())
    assert metadata == {"format": 1, "line": profile.name, "version": gate.__version__,
                        "database_seed": "empty", "original_profile_preserved": True}
    assert not (profile / "data/app.db").exists()
    assert gate.normal.file_hash(Path(value["history"])) == value["history_sha256"]
    assert gate.normal.file_hash(Path(value["learning"])) == value["learning_sha256"]
    private = tmp_path / "runtime"
    expected_local = private / local_directory
    assert Path(value["fallback"]).is_relative_to(expected_local)
    env = gate.normal.isolated_environment(private, Path(value["data_root"]), 12345)
    assert Path(env["LOCALAPPDATA"]) == expected_local
    assert Path(value["fallback"]).relative_to(expected_local).parts[:2] == (
        "SJTU-Learning-Assistant", "browser-data",
    )


@pytest.mark.parametrize("kind", ("folder", "ebwebview", "denied", "outside", "duplicate", "wrong-port"))
def test_actual_user_data_directory_is_bound_to_expected_private_fallback(tmp_path, kind):
    fallback, denied = tmp_path / "private/local/fallback", tmp_path / "old/webview/EBWebView"
    actual = fallback / "EBWebView" if kind == "ebwebview" else fallback
    if kind == "denied": actual = denied
    if kind == "outside": actual = tmp_path / "unrelated"
    argv = ["msedgewebview2.exe", "--remote-debugging-port=12345", "--user-data-dir=" + str(actual)]
    if kind == "duplicate": argv.append("--user-data-dir=" + str(actual))
    if kind == "wrong-port": argv[1] = "--remote-debugging-port=23456"
    if kind in {"duplicate", "wrong-port"}:
        with pytest.raises(gate.normal.GateError): gate.userdata_checks(argv, 12345, fallback, denied)
    else:
        result = gate.userdata_checks(argv, 12345, fallback, denied)
        assert result["actual_userdata_matches_fallback"] == (kind in {"folder", "ebwebview"})
        assert result["actual_userdata_avoids_denied"] == (kind != "denied")


def test_denied_probe_requires_real_permission_error_and_does_not_replace_existing_files(tmp_path, monkeypatch):
    original = Path.open
    calls = []
    def denied(path, *args, **kwargs):
        calls.append(path)
        raise PermissionError("synthetic ACL denial")
    monkeypatch.setattr(Path, "open", denied)
    assert gate.verify_denied(tmp_path) is True
    assert calls == [tmp_path / ".synthetic-fallback-denied-probe"]
    monkeypatch.setattr(Path, "open", original)
    assert gate.verify_denied(tmp_path) is False
    assert not list(tmp_path.iterdir())


def test_owned_edge_only_is_queried_and_renderer_switches_are_excluded(tmp_path, monkeypatch):
    fallback, denied = tmp_path / "fallback", tmp_path / "old/EBWebView"
    process = object.__new__(gate.FallbackProcess)
    process.fallback, process.denied, process.evidence = fallback, denied, {}
    monkeypatch.setattr(gate.normal.OwnedWindowsProcess, "owns_listener", lambda self, port: True)
    monkeypatch.setattr(process, "_job_pids", lambda: [11, 12, 13])
    monkeypatch.setattr(process, "_process_identity", lambda pid: Path("msedgewebview2.exe") if pid != 13 else None)
    queries = []
    def arguments(pid, *, observed_in_job=False):
        assert observed_in_job
        queries.append(pid)
        return ["msedgewebview2.exe", "--remote-debugging-port=12345", "--user-data-dir=" + str(fallback),
                *( ["--type=renderer"] if pid == 12 else [])]
    monkeypatch.setattr(process, "_command_line", arguments)
    assert process.owns_listener(12345)
    assert queries == [11, 12]
    assert all(process.evidence.values())
    assert process.owns_listener(12345)
    assert queries == [11, 12]


@pytest.mark.parametrize("kind", ("drive", "unc", "denied", "volume"))
def test_windows_extended_path_prefix_preserves_fallback_and_denial_identity(monkeypatch, kind):
    class ResolvedWindowsPath(PureWindowsPath):
        def resolve(self): return self
    monkeypatch.setattr(gate, "Path", ResolvedWindowsPath)
    monkeypatch.setattr(gate.sys, "platform", "win32")
    fallback = ResolvedWindowsPath(r"C:\private\fallback")
    denied = ResolvedWindowsPath(r"C:\old\webview\EBWebView")
    actual = "\\\\?\\" + str(denied if kind == "denied" else fallback)
    if kind == "unc":
        fallback = ResolvedWindowsPath(r"\\server\share\private\fallback")
        actual = r"\\?\UNC\server\share\private\fallback"
    elif kind == "volume":
        actual = r"\\?\Volume{synthetic}\private\fallback"
    result = gate.userdata_checks(["msedgewebview2.exe", "--remote-debugging-port=12345",
        "--user-data-dir=" + actual], 12345, fallback, denied)
    assert result["actual_userdata_matches_fallback"] == (kind in {"drive", "unc"})
    assert result["actual_userdata_avoids_denied"] == (kind != "denied")


@pytest.mark.parametrize("order", ((11, 12), (12, 11)))
@pytest.mark.parametrize("child", ("exited", "permission", "no-primary", "wrong-path"))
def test_only_verified_exited_child_is_ignored_with_unique_valid_main(tmp_path, monkeypatch, order, child):
    process = object.__new__(gate.FallbackProcess)
    process.fallback, process.denied, process.evidence = tmp_path / "fallback", tmp_path / "old/EBWebView", {}
    monkeypatch.setattr(gate.normal.OwnedWindowsProcess, "owns_listener", lambda self, port: True)
    monkeypatch.setattr(process, "_job_pids", lambda: order)
    monkeypatch.setattr(process, "_process_identity", lambda pid: Path("msedgewebview2.exe"))
    def arguments(pid, *, observed_in_job=False):
        assert observed_in_job
        if pid == 12 or child == "no-primary":
            if child == "permission": raise gate.normal.GateError("page", "native_failure")
            raise gate.ExitedEdgeObservation()
        actual = tmp_path / "unrelated" if child == "wrong-path" else process.fallback
        return ["msedgewebview2.exe", "--remote-debugging-port=12345", "--user-data-dir=" + str(actual)]
    monkeypatch.setattr(process, "_command_line", arguments)
    if child == "exited":
        assert process.owns_listener(12345)
        assert all(process.evidence.values())
    else:
        with pytest.raises(gate.normal.GateError): process.owns_listener(12345)
        assert process.evidence == {"failure_entry": "command_line" if child == "permission" else "userdata_selection"}


@pytest.mark.parametrize("stage", ("size", "read"))
@pytest.mark.parametrize("exited", (False, True))
def test_ntquery_failure_checks_exit_code_without_masking_live_access_denial(tmp_path, monkeypatch, stage, exited):
    process = object.__new__(gate.FallbackProcess)
    process.job = 7
    def membership(handle, job, output):
        output._obj.value = True
        return True
    def exit_code(handle, output):
        output._obj.value = 0 if exited else 259
        return True
    kernel = SimpleNamespace(OpenProcess=Mock(return_value=9), IsProcessInJob=Mock(side_effect=membership),
        GetExitCodeProcess=Mock(side_effect=exit_code), CloseHandle=Mock())
    process.kernel = kernel
    queries = []
    def query(handle, information, buffer, size, needed):
        queries.append(information)
        needed._obj.value = 128
        return 0xC0000004 if buffer is None and stage == "read" else 0xC0000022
    monkeypatch.setattr(gate.ctypes, "WinDLL", lambda name: SimpleNamespace(NtQueryInformationProcess=query), raising=False)
    expected = gate.ExitedEdgeObservation if exited else gate.normal.GateError
    with pytest.raises(expected) as caught: process._command_line(11, observed_in_job=True)
    if not exited:
        assert caught.value.stage == "page"
        assert caught.value.reason == ("invalid_response" if stage == "size" else "native_failure")
    assert queries == ([60] if stage == "size" else [60, 60])
    kernel.OpenProcess.assert_called_once_with(0x1000, False, 11)
    kernel.GetExitCodeProcess.assert_called_once()
    kernel.CloseHandle.assert_called_once_with(9)


@pytest.mark.parametrize("error,observed,exited", ((87, True, True), (87, False, False), (5, True, False)))
def test_failed_open_is_exited_only_after_verified_job_identity(monkeypatch, error, observed, exited):
    process = object.__new__(gate.FallbackProcess)
    process.kernel = SimpleNamespace(OpenProcess=Mock(return_value=0), CloseHandle=Mock())
    monkeypatch.setattr(gate.ctypes, "get_last_error", lambda: error, raising=False)
    expected = gate.ExitedEdgeObservation if exited else gate.normal.GateError
    with pytest.raises(expected): process._command_line(11, observed_in_job=observed)
    process.kernel.CloseHandle.assert_not_called()


@pytest.mark.parametrize("failure", ("denial", "worker", "timeout", "restore", "history", "learning", "hash", "binary-change", "proof"))
def test_controller_restores_owned_acl_and_rejects_incomplete_success(tmp_path, monkeypatch, failure):
    bundle, application, index = fixture_bundle(tmp_path, monkeypatch)
    output = tmp_path / "evidence/result.json"
    phases, snapshots = [], []
    def acl(config, mode):
        value = json.loads(config.read_text())
        phases.append(mode)
        snapshots.append(value)
        if mode == "deny":
            Path(value["acl_backup"]).write_text("synthetic SDDL backup, never public")
        elif failure == "restore":
            raise gate.normal.GateError("cleanup", "cleanup_failed")
    monkeypatch.setattr(gate, "run_acl", acl)
    monkeypatch.setattr(gate, "verify_denied", lambda path: failure != "denial")
    def supervise(command, worker_output):
        if failure in {"worker", "timeout"}:
            raise gate.normal.GateError("environment", "timeout" if failure == "timeout" else "native_failure")
        value = snapshots[0]
        if failure in {"history", "learning"}: Path(value[failure]).write_text("changed synthetic sentinel")
        report = native_fixture(application, index)
        if failure == "hash": report["frontend_sha256"] = "0" * 64
        if failure == "binary-change": application.write_bytes(b"changed synthetic executable")
        if failure == "proof": report["proof"]["normal_closed"] = False
        return report
    monkeypatch.setattr(gate, "supervise", supervise)
    report = gate.verify(bundle, output)
    assert not report["ok"]
    assert phases == ["deny", "restore"]
    assert report["acl_restored"] == (failure != "restore")
    assert report["history_preserved"] == (failure not in {"history", "restore"})
    assert report["learning_preserved"] == (failure not in {"learning", "restore"})
    assert snapshots[0]["data_root"] not in output.read_text()
    assert "synthetic SDDL" not in output.read_text()


@pytest.mark.parametrize("initial_blank", (False, True))
def test_controller_accepts_only_real_main_proof_and_all_preservation_flags(tmp_path, monkeypatch, initial_blank):
    bundle, application, index = fixture_bundle(tmp_path, monkeypatch)
    phases = []
    def acl(config, mode):
        phases.append(mode)
        if mode == "deny":
            value = json.loads(config.read_text())
            Path(value["acl_backup"]).write_text("synthetic SDDL")
    monkeypatch.setattr(gate, "run_acl", acl)
    monkeypatch.setattr(gate, "verify_denied", lambda path: True)
    def supervise(*args):
        value = native_fixture(application, index)
        value["proof"]["target_info_initial_blank"] = initial_blank
        return value
    monkeypatch.setattr(gate, "supervise", supervise)
    output = tmp_path / "evidence/result.json"
    report = gate.verify(bundle, output)
    assert report["ok"] and phases == ["deny", "restore"]
    assert report["proof"]["normal_closed"] and report["proof"]["owned_children_reaped"]
    assert report["proof"]["target_info_initial_blank"] is initial_blank
    assert report["scope"]["frozen_application_invoked"] is True
    assert set(report) == set(gate.report_base(application, index))
    assert list(output.parent.iterdir()) == [output]


@pytest.mark.parametrize("kind,replacement", [("wrong-type", value) for value in (0, 1, "false", None, [], {})] +
    [("missing", None), ("unknown", {"arbitrary_extra": True}), ("unknown", {"target_info_mismatch": "url"})])
def test_native_proof_requires_current_boolean_metadata_and_exact_fields(tmp_path, monkeypatch, kind, replacement):
    _, application, index = fixture_bundle(tmp_path, monkeypatch)
    expected = gate.report_base(application, index)
    value = native_fixture(application, index)
    if kind == "missing":
        value["proof"].pop("target_info_initial_blank")
    elif kind == "unknown":
        value["proof"].update(replacement)
    else:
        value["proof"]["target_info_initial_blank"] = replacement
    with pytest.raises(gate.normal.GateError) as caught:
        gate.validate_native(value, expected)
    assert (caught.value.stage, caught.value.reason) == ("environment", "invalid_response")


@pytest.mark.parametrize("field,replacement", (("schema_version", True), ("version", "old"),
    ("stage", "private/path"), ("scope", {"synthetic_only": True}), ("proof", {"ok": True}),
    ("actual_userdata_matches_fallback", 1), ("actual_userdata_avoids_denied", False)))
def test_worker_report_cannot_self_authorize_incomplete_or_private_proof(tmp_path, monkeypatch, field, replacement):
    _, application, index = fixture_bundle(tmp_path, monkeypatch)
    expected = gate.report_base(application, index)
    value = native_fixture(application, index)
    value[field] = replacement
    with pytest.raises(gate.normal.GateError): gate.validate_native(value, expected)


def test_timeout_kills_only_the_spawned_worker_and_never_accepts_stale_success(tmp_path):
    output = tmp_path / "worker.json"
    class Process:
        def __init__(self): self.killed = False; self.waits = []
        def wait(self, timeout):
            self.waits.append(timeout)
            if not self.killed:
                output.write_text('{"ok":true}')
                raise subprocess.TimeoutExpired("synthetic-owned-worker", timeout)
            return 1
        def kill(self): self.killed = True
    process = Process()
    with pytest.raises(gate.normal.GateError) as caught:
        gate.supervise(["synthetic-worker"], output, popen=lambda *args, **kwargs: process)
    assert caught.value.reason == "timeout" and process.killed and process.waits == [115, 4]


def test_unreaped_worker_is_cleanup_failure_instead_of_completed_startup(tmp_path):
    class Process:
        def wait(self, timeout): raise subprocess.TimeoutExpired("synthetic-owned-worker", timeout)
        def kill(self): pass
    with pytest.raises(gate.normal.GateError) as caught:
        gate.supervise(["synthetic-worker"], tmp_path / "worker.json", popen=lambda *args, **kwargs: Process())
    assert caught.value.stage == "cleanup" and caught.value.reason == "cleanup_failed"


def test_worker_reuses_single_normal_launch_with_original_deadline_and_safe_report(tmp_path, monkeypatch):
    bundle, application, index = fixture_bundle(tmp_path, monkeypatch)
    private = tmp_path / "fixture"
    private.mkdir()
    value = gate.prepare_fixture(private)
    config = private / "private-config.json"
    config.write_text(json.dumps(value))
    calls = []
    def process(app, env, cwd, **options):
        calls.append((app, cwd, options))
        options["evidence"].update(actual_userdata_matches_fallback=True, actual_userdata_avoids_denied=True)
        return object()
    def launch(app, frontend, root, runtime, deadline, *, native_factory):
        assert app == application and frontend == index and root == Path(value["data_root"])
        assert runtime == Path(value["private"]) and deadline == 210
        native_factory(app, {}, runtime)
        return launch_proof()
    monkeypatch.setattr(gate, "FallbackProcess", process)
    monkeypatch.setattr(gate.normal, "run_launch", launch)
    monkeypatch.setattr(gate.time, "monotonic", lambda: 100)
    output = private / "worker.json"
    assert gate.worker(bundle, config, output) == 0
    report = json.loads(output.read_text())
    gate.validate_native(report, gate.report_base(application, index))
    assert len(calls) == 1 and report["proof"]["normal_gui_invoked"]
    assert report["scope"]["frozen_application_invoked"]
    assert value["data_root"] not in output.read_text()


@pytest.mark.parametrize("entry", (None, "userdata_selection"))
def test_worker_preserves_original_failure_metadata_and_verified_userdata(tmp_path, monkeypatch, entry):
    bundle, application, index = fixture_bundle(tmp_path, monkeypatch)
    private = tmp_path / "fixture"
    private.mkdir()
    config = private / "config.json"
    value = gate.prepare_fixture(private)
    config.write_text(json.dumps(value))
    error = gate.normal.GateError("page", "wrong_target")
    error.evidence = {"target_info_initial_blank": True, "target_info_mismatch": "url",
                      "raw_url": "https://private.invalid/", "targetId": "private-target"}
    calls = []
    def process(app, env, cwd, **options):
        calls.append("factory")
        options["evidence"].update(actual_userdata_matches_fallback=True, actual_userdata_avoids_denied=True)
        if entry:
            options["evidence"]["failure_entry"] = entry
    def launch(app, frontend, root, runtime, deadline, *, native_factory):
        assert deadline == 210
        native_factory(app, {}, runtime)
        raise error
    monkeypatch.setattr(gate, "FallbackProcess", process)
    monkeypatch.setattr(gate.normal, "run_launch", launch)
    monkeypatch.setattr(gate.time, "monotonic", lambda: 100)
    output = private / "worker.json"
    assert gate.worker(bundle, config, output) == 1
    report = json.loads(output.read_text())
    expected = {"target_info_initial_blank": True, "target_info_mismatch": "url"}
    if entry:
        expected["failure_entry"] = entry
    assert report["failure_evidence"] == expected
    assert (report["stage"], report["reason"], report["proof"]) == ("page", "wrong_target", None)
    assert report["actual_userdata_matches_fallback"] and report["actual_userdata_avoids_denied"]
    assert calls == ["factory"] and "private-" not in output.read_text()
    gate.validate_native(report, gate.report_base(application, index))


def test_controller_preserves_failed_worker_metadata_without_changing_failure(tmp_path, monkeypatch):
    bundle, application, index = fixture_bundle(tmp_path, monkeypatch)
    phases = []
    def acl(config, mode):
        phases.append(mode)
        if mode == "deny":
            value = json.loads(config.read_text())
            Path(value["acl_backup"]).write_text("synthetic SDDL")
    native = native_fixture(application, index)
    native.update(ok=False, stage="page", reason="wrong_target", proof=None,
                  failure_evidence={"target_info_initial_blank": False, "failure_entry": "userdata_selection"})
    monkeypatch.setattr(gate, "run_acl", acl)
    monkeypatch.setattr(gate, "verify_denied", lambda path: True)
    monkeypatch.setattr(gate, "supervise", lambda *args: native)
    report = gate.verify(bundle, tmp_path / "evidence/result.json")
    assert not report["ok"] and (report["stage"], report["reason"]) == ("page", "wrong_target")
    assert report["failure_evidence"] == native["failure_evidence"]
    assert phases == ["deny", "restore"] and report["acl_restored"]
    assert report["history_preserved"] and report["learning_preserved"]


@pytest.mark.parametrize("metadata", [{"target_info_initial_blank": 1}, {"target_info_mismatch": "https://private.invalid/"},
    {"failure_entry": "private-value"}, {"failure_entry": True}, {"unknown": True}, "private-text", []])
def test_failure_metadata_rejects_wrong_types_and_unknown_fields(tmp_path, monkeypatch, metadata):
    _, application, index = fixture_bundle(tmp_path, monkeypatch)
    native = native_fixture(application, index)
    native.update(ok=False, stage="page", reason="wrong_target", proof=None, failure_evidence=metadata)
    with pytest.raises(gate.normal.GateError, match="invalid_response"):
        gate.validate_native(native, gate.report_base(application, index))


def test_listener_failure_records_fixed_boundary_and_reraises_same_error(monkeypatch):
    process = object.__new__(gate.FallbackProcess)
    process.evidence = {}
    error = gate.normal.GateError("page", "wrong_target")
    calls = []
    def original(self, port):
        calls.append(port)
        raise error
    monkeypatch.setattr(gate.normal.OwnedWindowsProcess, "owns_listener", original)
    with pytest.raises(gate.normal.GateError) as caught:
        process.owns_listener(12345)
    assert caught.value is error
    assert calls == [12345] and process.evidence == {"failure_entry": "listener"}


def test_acl_command_uses_clean_system_powershell_and_no_private_output(tmp_path, monkeypatch):
    config = tmp_path / "private-config.json"
    config.write_text("{}")
    system = tmp_path / "windows"
    executable = system / "System32/WindowsPowerShell/v1.0/powershell.exe"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"synthetic system interpreter")
    monkeypatch.setenv("SystemRoot", str(system))
    monkeypatch.setenv("PSMODULEPATH", "synthetic-polluted-PS7-path")
    commands = []
    def run(command, **options):
        commands.append((command, options))
        return subprocess.CompletedProcess(command, 0, b'{"ok":true}\r\n', b"")
    monkeypatch.setattr(gate.subprocess, "run", run)
    gate.run_acl(config, "deny")
    command, options = commands[0]
    assert command[0] == str(executable) and command[-1] == "deny"
    module_paths = {key: value for key, value in options["env"].items() if key.casefold() == "psmodulepath"}
    assert module_paths == {"PSModulePath": str(executable.parent / "Modules")}
    assert gate.os.environ["PSMODULEPATH"] == "synthetic-polluted-PS7-path"
    assert options["timeout"] == 15 and options["capture_output"] is True
    assert "SetSecurityDescriptorSddlForm" in (tmp_path / "private-acl.ps1").read_text(encoding="utf-8-sig")
    assert "AccessControlSections]::Access" in gate.ACL_SCRIPT
