"""独立验收冻结 EXE 在旧 WebView2 目录拒写时正常启动、选备用目录并保留资料。"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import verify_windows_normal_startup as normal
from sjtu_learning_assistant import __version__

CHECK = "windows_fallback_startup"
MAX_REPORT = 64 * 1024
FAILURE_ENTRIES = frozenset({"listener", "job", "command_line", "userdata_switches", "userdata_selection"})
ACL_SCRIPT = r"""
param([string]$Config, [string]$Mode)
$ErrorActionPreference = 'Stop'
$cfg = Get-Content -LiteralPath $Config -Raw | ConvertFrom-Json
function Test-SyntheticAclRestored([string]$ActualSddl, [string]$OriginalSddl) {
    $actual = [System.Security.AccessControl.RawSecurityDescriptor]::new($ActualSddl)
    $original = [System.Security.AccessControl.RawSecurityDescriptor]::new($OriginalSddl)
    # Set-Acl 会设置内核管理的 AutoInherited 位，只有此位可不同；实际权限必须完全一致。
    $delta = [int]$actual.ControlFlags -bxor [int]$original.ControlFlags
    if (($delta -ne 0) -and ($delta -ne 1024)) { return $false }
    if (($actual.Owner.Value -cne $original.Owner.Value) -or
        ($actual.Group.Value -cne $original.Group.Value) -or
        ($null -eq $actual.DiscretionaryAcl) -or ($null -eq $original.DiscretionaryAcl)) {
        return $false
    }
    $actualBytes = New-Object byte[] $actual.DiscretionaryAcl.BinaryLength
    $originalBytes = New-Object byte[] $original.DiscretionaryAcl.BinaryLength
    $actual.DiscretionaryAcl.GetBinaryForm($actualBytes, 0)
    $original.DiscretionaryAcl.GetBinaryForm($originalBytes, 0)
    return ([Convert]::ToBase64String($actualBytes) -ceq [Convert]::ToBase64String($originalBytes))
}
if ($Mode -eq 'deny') {
    $saved = @($cfg.acl_paths | ForEach-Object {
        @{path=$_; sddl=(Get-Acl -LiteralPath $_).Sddl}
    })
    ConvertTo-Json -InputObject $saved -Depth 4 | Set-Content -LiteralPath $cfg.acl_backup -Encoding UTF8
    $acl = Get-Acl -LiteralPath $cfg.denied
    $sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
    $rule = [System.Security.AccessControl.FileSystemAccessRule]::new(
        $sid, [System.Security.AccessControl.FileSystemRights]::Write,
        ([System.Security.AccessControl.InheritanceFlags]::ContainerInherit -bor
         [System.Security.AccessControl.InheritanceFlags]::ObjectInherit),
        [System.Security.AccessControl.PropagationFlags]::None,
        [System.Security.AccessControl.AccessControlType]::Deny)
    $acl.AddAccessRule($rule)
    Set-Acl -LiteralPath $cfg.denied -AclObject $acl
} elseif ($Mode -eq 'restore') {
    # Windows PowerShell 5.1 输出根 JSON 数组为单个对象；再用 @() 会产生嵌套数组。
    $saved = Get-Content -LiteralPath $cfg.acl_backup -Raw | ConvertFrom-Json
    foreach ($item in $saved) {
        $acl = Get-Acl -LiteralPath $item.path
        $acl.SetSecurityDescriptorSddlForm($item.sddl,
            [System.Security.AccessControl.AccessControlSections]::Access)
        Set-Acl -LiteralPath $item.path -AclObject $acl
    }
    foreach ($item in $saved) {
        if (-not (Test-SyntheticAclRestored (Get-Acl -LiteralPath $item.path).Sddl $item.sddl)) {
            throw 'Synthetic ACL restoration did not match'
        }
    }
} else { throw 'Unsupported synthetic ACL operation' }
'{"ok":true}'
"""


def require(value, stage="environment", reason="invalid_input"):
    if not value:
        raise normal.GateError(stage, reason)


def report_base(application, index):
    return {"schema_version": 1, "check": CHECK, "ok": False, "version": __version__,
        "executable_sha256": normal.file_hash(application), "frontend_sha256": normal.file_hash(index),
        "scope": {"synthetic_only": True, "frozen_application_invoked": False,
                  "real_school_accounts_used": False, "paid_operations_requested": False},
        "stage": "environment", "reason": "invalid_input", "proof": None,
        "failure_evidence": {},
        "acl_denial_verified": False, "acl_restored": False,
        "history_preserved": False, "learning_preserved": False,
        "actual_userdata_matches_fallback": False, "actual_userdata_avoids_denied": False}


def safe_failure_evidence(value):
    cleaned = normal.safe_launch_evidence(value)
    result = {key: cleaned[key] for key in ("target_info_initial_blank", "target_info_mismatch") if key in cleaned}
    if type(value) is dict and type(value.get("failure_entry")) is str and value["failure_entry"] in FAILURE_ENTRIES:
        result["failure_entry"] = value["failure_entry"]
    return result


def prepare_fixture(root):
    profile = root / "资料 根" / "version-profiles" / ".".join(__version__.split(".")[:2])
    denied = profile / "webview" / "EBWebView"
    denied.mkdir(parents=True)
    # 预建版本目录必须有有效 metadata，避免 bootstrap 在 Core 创建前拒绝它。
    (profile / "profile.json").write_text(json.dumps({"format": 1, "line": profile.name,
        "version": __version__, "database_seed": "empty", "original_profile_preserved": True}), encoding="utf-8")
    history = denied / "synthetic-history.bin"
    history.write_bytes(b"synthetic historical browser sentinel; preserve exact bytes")
    learning = profile / "data" / "synthetic-learning-note.md"
    learning.parent.mkdir()
    learning.write_text("# 合成学习资料\n保留原始学习记录。\n", encoding="utf-8")
    private = root / "runtime"
    private.mkdir()
    identity = hashlib.sha256(os.path.normcase(str(profile.resolve())).encode()).hexdigest()[:20]
    # 预期目录与真实无参数启动共用隔离环境，避免 Windows KnownFolder 布局调整后误报。
    env = normal.isolated_environment(private, root / "资料 根", 0)
    fallback = Path(env["LOCALAPPDATA"]) / "SJTU-Learning-Assistant" / "browser-data" / identity / "desktop" / "default"
    return {"data_root": str(root / "资料 根"), "private": str(private), "denied": str(denied),
        "fallback": str(fallback), "history": str(history), "learning": str(learning),
        "history_sha256": normal.file_hash(history), "learning_sha256": normal.file_hash(learning),
        "acl_backup": str(root / "private-acl.json"), "acl_paths": [str(denied), str(history)]}


def run_acl(config, mode):
    system = os.environ.get("SystemRoot") or os.environ.get("SYSTEMROOT")
    require(system and Path(system).is_absolute())
    executable = Path(system) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    require(executable.is_file())
    script = config.parent / "private-acl.ps1"
    if not script.exists():
        script.write_text(ACL_SCRIPT, encoding="utf-8-sig")
    env = {key: value for key, value in os.environ.items() if key.casefold() != "psmodulepath"}
    env["PSModulePath"] = str(executable.parent / "Modules")
    completed = subprocess.run([str(executable), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
        "-File", str(script), "-Config", str(config), "-Mode", mode], env=env,
        stdin=subprocess.DEVNULL, capture_output=True, timeout=15,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    require(completed.returncode == 0, "cleanup" if mode == "restore" else "environment", "native_failure")
    require(json.loads(completed.stdout.decode("utf-8-sig").strip()) == {"ok": True}, "environment", "invalid_response")


def verify_denied(path):
    probe = path / ".synthetic-fallback-denied-probe"
    try:
        with probe.open("xb"):
            pass
    except PermissionError:
        return True
    finally:
        if probe.exists():
            probe.unlink()
    return False


def userdata_checks(argv, port, fallback, denied):
    ports = [value for value in argv if value.startswith("--remote-debugging-port=")]
    paths = [value.split("=", 1)[1] for value in argv if value.startswith("--user-data-dir=")]
    require(ports == [f"--remote-debugging-port={port}"] and len(paths) == 1, "page", "wrong_target")
    actual = userdata_path(paths[0])
    fallback, denied = userdata_path(fallback), userdata_path(denied)
    return {"actual_userdata_matches_fallback": actual in {fallback, fallback / "EBWebView"},
            "actual_userdata_avoids_denied": actual != denied and not actual.is_relative_to(denied.parent)}


def userdata_path(value):
    path = Path(value).resolve()
    if sys.platform == "win32":
        raw = str(path)
        if raw.casefold().startswith("\\\\?\\unc\\"):
            raw = "\\\\" + raw[8:]
        elif (raw.startswith("\\\\?\\") and len(raw) > 6
              and raw[4].isascii() and raw[4].isalpha() and raw[5:7] == ":\\"):
            raw = raw[4:]
        path = Path(raw)
    return path


class ExitedEdgeObservation(Exception):
    """已核对本次 Job 身份的 Edge 进程在命令行读取前或期间退出。"""


class FallbackProcess(normal.OwnedWindowsProcess):
    def __init__(self, application, env, cwd, *, fallback, denied, evidence):
        self.fallback, self.denied, self.evidence = fallback, denied, evidence
        super().__init__(application, env, cwd)

    def _job_pids(self):
        # 私有 Job 的成员列表；不按名称查询系统进程。
        buffer = ctypes.create_string_buffer(8 + 128 * ctypes.sizeof(ctypes.c_size_t))
        require(self.kernel.QueryInformationJobObject(self.job, 3, buffer, len(buffer), None), "page", "native_failure")
        count = ctypes.cast(ctypes.byref(buffer, 4), ctypes.POINTER(wintypes.DWORD))[0]
        require(0 < count <= 128, "page", "invalid_response")
        return list((ctypes.c_size_t * count).from_buffer(buffer, 8))

    def _command_line(self, pid, *, observed_in_job=False):
        handle = self.kernel.OpenProcess(0x1000, False, pid)
        if not handle and observed_in_job and ctypes.get_last_error() == 87:
            raise ExitedEdgeObservation()
        require(handle, "page", "native_failure")
        try:
            member = wintypes.BOOL()
            require(self.kernel.IsProcessInJob(handle, self.job, ctypes.byref(member)) and member.value, "page", "wrong_target")
            def require_live(value, reason):
                if not value:
                    code = wintypes.DWORD()
                    if self.kernel.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value != 259:
                        raise ExitedEdgeObservation()
                require(value, "page", reason)
            ntdll = ctypes.WinDLL("ntdll")
            query = ntdll.NtQueryInformationProcess
            query.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)]
            query.restype = ctypes.c_long
            needed = wintypes.ULONG()
            status = query(handle, 60, None, 0, ctypes.byref(needed)) & 0xffffffff
            require_live(status in {0xC0000004, 0xC0000023, 0x80000005}, "invalid_response")
            require(0 < needed.value <= MAX_REPORT, "page", "invalid_response")
            buffer = ctypes.create_string_buffer(needed.value)
            require_live(query(handle, 60, buffer, len(buffer), ctypes.byref(needed)) == 0, "native_failure")
            class UnicodeString(ctypes.Structure):
                _fields_ = [("length", wintypes.USHORT), ("maximum", wintypes.USHORT), ("pointer", ctypes.c_void_p)]
            value = UnicodeString.from_buffer(buffer)
            address = ctypes.addressof(buffer)
            require(value.length % 2 == 0 and value.pointer and address <= value.pointer
                    and value.pointer + value.length <= address + len(buffer), "page", "invalid_response")
            command = ctypes.wstring_at(value.pointer, value.length // 2)
            shell = ctypes.WinDLL("shell32")
            parse = shell.CommandLineToArgvW
            parse.argtypes, parse.restype = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)], ctypes.POINTER(wintypes.LPWSTR)
            count = ctypes.c_int()
            arguments = parse(command, ctypes.byref(count))
            require(arguments and 0 < count.value <= 512, "page", "invalid_response")
            try:
                return [arguments[index] for index in range(count.value)]
            finally:
                free = self.kernel.LocalFree
                free.argtypes, free.restype = [ctypes.c_void_p], ctypes.c_void_p
                free(arguments)
        finally:
            self.kernel.CloseHandle(handle)

    def owns_listener(self, port):
        entry = "listener"
        try:
            if not super().owns_listener(port):
                return False
            if self.evidence:
                return True
            matches = []
            entry = "job"
            for pid in self._job_pids():
                entry = "job"
                image = self._process_identity(pid)
                if image is not None and image.name.casefold() == "msedgewebview2.exe":
                    try:
                        entry = "command_line"
                        argv = self._command_line(pid, observed_in_job=True)
                    except ExitedEdgeObservation:
                        continue
                    if f"--remote-debugging-port={port}" in argv and not any(arg.startswith("--type=") for arg in argv):
                        entry = "userdata_switches"
                        matches.append(userdata_checks(argv, port, self.fallback, self.denied))
            entry = "userdata_selection"
            require(len(matches) == 1 and all(matches[0].values()), "page", "wrong_target")
            self.evidence.update(matches[0])
            return True
        except normal.GateError:
            # 只记录原失败调用边界，不吞异常，也不追加原生查询。
            self.evidence["failure_entry"] = entry
            raise


def worker(bundle, config, output):
    value = json.loads(config.read_text(encoding="utf-8"))
    application = bundle / "SJTU Learning Assistant.exe"
    index, _ = normal.frontend_snapshot(bundle)
    report = report_base(application, index)
    evidence = {}
    try:
        def factory(app, env, cwd):
            process = FallbackProcess(app, env, cwd,
                fallback=Path(value["fallback"]), denied=Path(value["denied"]), evidence=evidence)
            report["scope"]["frozen_application_invoked"] = True
            return process
        report["proof"] = normal.run_launch(application, index, Path(value["data_root"]),
            Path(value["private"]), time.monotonic() + 110, native_factory=factory)
        report.update(evidence)
        report.update(ok=True, stage="complete", reason="ok")
    except normal.GateError as error:
        report.update(stage=error.stage, reason=error.reason)
        report["failure_evidence"] = safe_failure_evidence({**error.evidence, **evidence})
        for key in ("actual_userdata_matches_fallback", "actual_userdata_avoids_denied"):
            if type(evidence.get(key)) is bool:
                report[key] = evidence[key]
    except Exception:
        report.update(stage="environment", reason="unexpected_failure")
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, sort_keys=True)
    return 0 if report["ok"] else 1


def supervise(command, output, *, popen=subprocess.Popen):
    process = popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        code = process.wait(timeout=115)
    except subprocess.TimeoutExpired:
        try:
            process.kill()
        except (OSError, ProcessLookupError):
            pass
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            raise normal.GateError("cleanup", "cleanup_failed") from None
        raise normal.GateError("environment", "timeout") from None
    require(not output.is_symlink() and output.is_file() and 0 < output.stat().st_size <= MAX_REPORT,
            "environment", "invalid_response")
    value = json.loads(output.read_text(encoding="utf-8"))
    require(type(value) is dict and type(value.get("ok")) is bool and (code == 0) == value["ok"], "environment", "invalid_response")
    return value


def validate_native(value, expected):
    require(type(value) is dict and set(value) == set(expected), "environment", "invalid_response")
    for key in ("schema_version", "check", "version", "executable_sha256", "frontend_sha256"):
        require(type(value[key]) is type(expected[key]) and value[key] == expected[key], "resources", "invalid_response")
    require(value["stage"] in normal.STAGES and value["reason"] in normal.REASONS | {"ok"}
            and type(value["ok"]) is bool, "environment", "invalid_response")
    scope = value["scope"]
    require(type(scope) is dict and set(scope) == set(expected["scope"])
            and all(type(flag) is bool for flag in scope.values()) and scope["synthetic_only"] is True
            and scope["real_school_accounts_used"] is False and scope["paid_operations_requested"] is False,
            "environment", "invalid_response")
    for key in ("acl_denial_verified", "acl_restored", "history_preserved", "learning_preserved",
                "actual_userdata_matches_fallback", "actual_userdata_avoids_denied"):
        require(type(value[key]) is bool, "environment", "invalid_response")
    require(type(value["failure_evidence"]) is dict and value["failure_evidence"] == safe_failure_evidence(value["failure_evidence"]),
            "environment", "invalid_response")
    if value["ok"]:
        require(value["stage"] == "complete" and value["reason"] == "ok"
                and scope["frozen_application_invoked"] is True and value["actual_userdata_matches_fallback"] is True
                and value["actual_userdata_avoids_denied"] is True and value["failure_evidence"] == {},
                "environment", "invalid_response")
        proof = value["proof"]
        require(type(proof) is dict and set(proof) == {"ok", "stage", "reason", "normal_gui_invoked",
            "argv_no_parameters", "app_shell", "bridge_ready", "real_bridge_readback", "window_and_page_owned",
            "normal_closed", "owned_children_reaped", "profile", "target_info_initial_blank"}
            and type(proof["target_info_initial_blank"]) is bool, "environment", "invalid_response")
        normal.validate_launch_result(proof)
    else:
        require(value["proof"] is None, "environment", "invalid_response")


def verify(bundle, output):
    require(sys.platform == "win32" and os.environ.get("GITHUB_ACTIONS") == "true", "environment", "unsupported_environment")
    bundle, output = bundle.resolve(), output.absolute()
    require(not output.exists() and not output.is_symlink() and not output.is_relative_to(bundle))
    application = bundle / "SJTU Learning Assistant.exe"
    require(application.is_file() and not application.is_symlink())
    index, _ = normal.frontend_snapshot(bundle)
    report = report_base(application, index)
    output.parent.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="sjtu-fallback-", dir=output.parent))
    config, worker_output = root / "private-config.json", root / "worker.json"
    value = None
    try:
        value = prepare_fixture(root)
        config.write_text(json.dumps(value), encoding="utf-8")
        run_acl(config, "deny")
        report["acl_denial_verified"] = verify_denied(Path(value["denied"]))
        require(report["acl_denial_verified"], "environment", "invalid_response")
        native = supervise([sys.executable, str(Path(__file__).resolve()), "--bundle", str(bundle),
            "--output", str(worker_output), "--config", str(config), "--worker"], worker_output)
        validate_native(native, report)
        for key in ("proof", "scope", "actual_userdata_matches_fallback", "actual_userdata_avoids_denied", "stage", "reason", "failure_evidence"):
            report[key] = native[key]
        require(native["executable_sha256"] == report["executable_sha256"]
                and native["frontend_sha256"] == report["frontend_sha256"], "resources", "resources_changed")
        require(native["ok"] is True, native["stage"], native["reason"])
    except normal.GateError as error:
        report.update(stage=error.stage, reason=error.reason)
    except Exception:
        report.update(stage="environment", reason="unexpected_failure")
    finally:
        if value is not None:
            try:
                if Path(value["acl_backup"]).is_file():
                    run_acl(config, "restore")
                    report["acl_restored"] = True
                report["history_preserved"] = normal.file_hash(Path(value["history"])) == value["history_sha256"]
                report["learning_preserved"] = normal.file_hash(Path(value["learning"])) == value["learning_sha256"]
            except Exception:
                report.update(stage="cleanup", reason="cleanup_failed")
        report["ok"] = (report["stage"] == "complete" and report["reason"] == "ok"
            and all(report[key] is True for key in ("acl_denial_verified", "acl_restored", "history_preserved",
                "learning_preserved", "actual_userdata_matches_fallback", "actual_userdata_avoids_denied")))
        try:
            unchanged = (normal.file_hash(application) == report["executable_sha256"]
                         and normal.file_hash(index) == report["frontend_sha256"])
        except OSError:
            unchanged = False
        if not unchanged:
            report.update(ok=False, stage="resources", reason="resources_changed")
        with output.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, sort_keys=True)
            stream.write("\n")
        if report["acl_restored"]:
            shutil.rmtree(root, ignore_errors=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--config", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.worker:
            return worker(args.bundle.resolve(), args.config, args.output)
        report = verify(args.bundle, args.output)
        print("Windows 独立备用目录验收：" + ("通过" if report["ok"] else "失败"))
        return 0 if report["ok"] else 1
    except Exception:
        print("Windows 独立备用目录验收未完成。", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
