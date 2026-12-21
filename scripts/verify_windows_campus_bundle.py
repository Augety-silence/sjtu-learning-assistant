"""验证 Windows 安装包的校园 WebView2 资源及实际原生导航、会话与退出。"""
from __future__ import annotations

import argparse
import json
import os
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

CHECK_NAMES = frozenset((
    "native_created", "loopback_navigation_only", "navigation_completed",
    "document_rendered", "no_application_bridge", "http_only_cookie",
    "private_cookie_roundtrip", "transcription_cookie_roundtrip",
    "public_state_redacted", "profile_isolation", "mounted_in_host",
    "hidden_keeps_session", "remounted_same_page", "navigation_history",
    "shutdown_completed", "business_contexts_created", "business_windows_independent",
    "business_close_isolated",
))

DIAGNOSTIC_STAGES = frozenset((
    "not_started", "worker_start", "shown_wait", "host_wait", "host_core",
    "host_ready", "native_launch", "native_core", "navigation", "document",
    "cookies", "profile_isolation", "mount", "hide", "remount", "history",
    "business_contexts", "native_shutdown", "host_close", "cleanup", "complete",
))
ERROR_TYPES = frozenset(("none", "TimeoutError", "RuntimeError", "OSError",
                         "ValueError", "TypeError", "AttributeError", "unknown"))
APPLICATION_JS = ("campus_questionnaire_transport.js", "campus_web_dom.js", "shuiyuan_transport.js", "campus_library_transport.js")


class _FrontendReferences(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and attrs.get("src"):
            self.paths.append(attrs["src"])
        elif tag == "link" and attrs.get("rel") in {"stylesheet", "modulepreload"}:
            self.paths.append(attrs.get("href", ""))


def _frontend_resources(directory):
    index = _regular(directory / "index.html")
    parser = _FrontendReferences()
    parser.feed(index.read_text(encoding="utf-8"))
    if not parser.paths:
        raise ValueError("安装包缺少实际前端脚本或样式")
    pending = [(directory, name) for name in parser.paths]
    visited = set()
    while pending:
        parent, name = pending.pop()
        parts = urlsplit(name)
        if parts.scheme or parts.netloc or not parts.path:
            raise ValueError("安装包前端资源不是有效的本地文件")
        base = directory if parts.path.startswith(("/", "assets/")) else parent
        resource = (base / parts.path.lstrip("/")).resolve()
        if not resource.is_relative_to(directory.resolve()):
            raise ValueError("安装包前端资源越过打包目录")
        _regular(resource)
        if resource in visited:
            continue
        visited.add(resource)
        if resource.suffix == ".js":
            text = resource.read_text(encoding="utf-8")
            # Vite static imports, literal dynamic imports and preload maps.
            # Arbitrary URL strings can describe optional PDF.js adapters that
            # are deliberately supplied only when those adapters are enabled.
            references = re.findall(r"(?:from\s*|import\s*\(?\s*)[\"']((?:\.{1,2}/|/)[^\"'\s]+\.(?:js|css))[\"']", text)
            references.extend(re.findall(r"[\"'](assets/[^\"'\s]+\.(?:js|css))[\"']", text))
            pending.extend((resource.parent, reference) for reference in references)
    if not any(item.suffix == ".js" for item in visited) or not any(item.suffix == ".css" for item in visited):
        raise ValueError("安装包缺少实际前端脚本或样式")



def _regular(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
        raise ValueError("安装包缺少有效的校园浏览器资源")
    return path


def _pe(path, *, x64=False):
    _regular(path)
    with path.open("rb") as stream:
        header = stream.read(64)
        if len(header) != 64 or header[:2] != b"MZ":
            raise ValueError("校园浏览器 DLL 不是有效的 Windows 二进制")
        offset = struct.unpack_from("<I", header, 60)[0]
        if offset > path.stat().st_size - 6:
            raise ValueError("校园浏览器 DLL 的 PE 头无效")
        stream.seek(offset)
        pe = stream.read(6)
    if pe[:4] != b"PE\0\0" or (x64 and struct.unpack_from("<H", pe, 4)[0] != 0x8664):
        raise ValueError("校园浏览器 DLL 的架构或 PE 头无效")


def verify_resources(bundle):
    bundle = Path(bundle).resolve()
    internal = bundle / "_internal"
    webview = internal / "webview"
    _pe(webview / "lib" / "Microsoft.Web.WebView2.Core.dll")
    _pe(webview / "lib" / "Microsoft.Web.WebView2.WinForms.dll")
    loaders = [webview / "lib" / "runtimes" / "win-x64" / "native" / "WebView2Loader.dll", webview / "lib" / "win-x64" / "WebView2Loader.dll"]
    loader = next((path for path in loaders if path.is_file()), None)
    if loader is None:
        raise ValueError("安装包缺少 x64 WebView2Loader.dll")
    _pe(loader, x64=True)
    runtimes = [internal / "pythonnet" / "runtime" / "Python.Runtime.dll", internal / "Python.Runtime.dll"]
    present = [path for path in runtimes if path.is_file()]
    if len(present) != 1:
        raise ValueError("安装包缺少唯一的 Python.Runtime.dll")
    _pe(present[0])
    _regular(webview / "js" / "api.js")
    _pe(internal / "python312.dll", x64=True)
    _regular(internal / "base_library.zip")
    for name in APPLICATION_JS:
        _regular(internal / "sjtu_learning_assistant" / name)
    _frontend_resources(internal / "dashboard-web" / "dist")
    return {"webview2_assemblies": True, "x64_loader": True, "pythonnet_runtime": True, "javascript_resources": True, "cpython_runtime": True, "application_javascript": True, "frontend_resources": True}


def validate_report_shape(value):
    expected = {"schema_version", "result", "reason", "renderer", "synthetic_only", "checks", "diagnostics"}
    if type(value) is not dict or set(value) != expected:
        raise ValueError("原生校园浏览器报告格式无效")
    reasons = {"ok", "unsupported_platform", "native_startup_failed", "navigation_failed", "cookie_failed", "mount_failed", "shutdown_failed", "timeout", "check_failed"}
    if any(type(value[field]) is not str for field in ("result", "reason", "renderer")):
        raise ValueError("Windows 原生校园浏览器报告字段无效")
    if type(value["schema_version"]) is not int or value["schema_version"] != 2 or value["result"] not in {"passed", "failed"} or value["reason"] not in reasons or value["renderer"] != "edgechromium" or value["synthetic_only"] is not True:
        raise ValueError("Windows 原生校园浏览器报告字段无效")
    checks = value["checks"]
    if type(checks) is not dict or set(checks) != CHECK_NAMES or any(type(flag) is not bool for flag in checks.values()):
        raise ValueError("原生校园浏览器报告缺少实际导航、会话或退出验证")
    diagnostics = value["diagnostics"]
    fields = {"stage", "failure_stage", "error_type", "worker_entered", "host_resolved", "ui_requested", "ui_completed"}
    if type(diagnostics) is not dict or set(diagnostics) != fields:
        raise ValueError("原生校园浏览器阶段诊断无效")
    if any(type(diagnostics[field]) is not str for field in ("stage", "failure_stage", "error_type")) or diagnostics["stage"] not in DIAGNOSTIC_STAGES or diagnostics["failure_stage"] not in DIAGNOSTIC_STAGES | {"none"} or diagnostics["error_type"] not in ERROR_TYPES:
        raise ValueError("原生校园浏览器阶段诊断无效")
    if any(type(diagnostics[field]) is not bool for field in ("worker_entered", "host_resolved")) or any(type(diagnostics[field]) is not int or not 0 <= diagnostics[field] <= 10000 for field in ("ui_requested", "ui_completed")) or diagnostics["ui_completed"] > diagnostics["ui_requested"]:
        raise ValueError("原生校园浏览器阶段诊断无效")
    return value


def validate_report(value):
    validate_report_shape(value)
    if value["result"] != "passed" or value["reason"] != "ok" or any(flag is not True for flag in value["checks"].values()):
        raise ValueError("原生校园浏览器报告缺少实际导航、会话或退出验证")
    diagnostics = value["diagnostics"]
    if diagnostics["stage"] != "complete" or diagnostics["failure_stage"] != "none" or diagnostics["error_type"] != "none" or not diagnostics["worker_entered"] or not diagnostics["host_resolved"] or not 0 < diagnostics["ui_requested"] == diagnostics["ui_completed"]:
        raise ValueError("原生校园浏览器没有完整运行并退出")
    return value


def print_native_checks(raw):
    """只公开有限的原生准备状态，不打印捕获输出中的地址、路径或异常正文。"""
    if type(raw) is not str: return
    steps = {'core_ready','session_wait','session_ready','session_failed','navigation_dispatch',
        'navigation_ready','navigation_failed','background_popup','window_open','window_close',
        'window_reopen','embedded_restore','user_click','popup_ready','popup_session','popup_close',
        'popup_embedded_restore','history_forward','history_back', 'contexts_ready','pages_ready',
        'windows_ready','first_window_closed','first_context_closed','contexts_cleanup',
        'secondary_core_wait','secondary_core_ready','secondary_session_wait',
        'secondary_session_ready','secondary_cookie_read','secondary_cookie_complete'}
    phases = {'opening','loaded','authenticating','failed','blocked','clearing','cleared','closed','unknown'}
    web_errors = {'Unknown','ConnectionAborted','ConnectionReset','Disconnected','HostNameNotResolved',
        'CannotConnect','Timeout','OperationCanceled','RedirectFailed','UnexpectedError',
        'CertificateCommonNameIsIncorrect','CertificateExpired','CertificateIsInvalid','CertificateRevoked',
        'ClientCertificateContainsErrors','ValidAuthenticationCredentialsRequired','ValidProxyAuthenticationRequired',
        'ErrorHttpInvalidServerResponse','unknown'}
    booleans = {'core_present','session_ready','stopping','clearing','navigation_seen','navigation_success',
        'login_requested','first_requested','popup_ready','window_visible', 'independent_cores',
        'shared_account','pages_independent','windows_independent','survivor_ready','cleanup_completed'}
    integers = {'elapsed_ms','pending_count','request_allowed','request_blocked','popup_count'}
    emitted = 0
    for line in raw[:256000].splitlines():
        if len(line) > 4096: continue
        try: value = json.loads(line)
        except (ValueError, TypeError): continue
        if type(value) is not dict or value.get('type') not in {'windows_campus_initial_check','windows_campus_surface_check','windows_campus_business_check'} or value.get('step') not in steps: continue
        safe = {'type': value['type'], 'step': value['step']}
        for key in booleans:
            if type(value.get(key)) is bool: safe[key] = value[key]
        for key in integers:
            if type(value.get(key)) is int and 0 <= value[key] <= 75000: safe[key] = value[key]
        if value.get('phase') in phases: safe['phase'] = value['phase']
        if value.get('web_error') in web_errors: safe['web_error'] = value['web_error']
        if value.get('placement') in {'embedded','detached','hidden','unknown'}: safe['placement'] = value['placement']
        if value.get('surface_mode') in {'embedded','window','hidden','unknown'}: safe['surface_mode'] = value['surface_mode']
        print(json.dumps(safe, ensure_ascii=False, sort_keys=True))
        emitted += 1
        if emitted >= 64: break


def verify_bundle(executable, *, output=None, native_output=None, runner=subprocess.run):
    if sys.platform != "win32":
        raise ValueError("Windows 校园浏览器安装包必须在 Windows 上验收")
    executable = Path(executable).resolve()
    _regular(executable)
    resources = verify_resources(executable.parent)
    with tempfile.TemporaryDirectory(prefix="sjtu-windows-campus-gate-") as directory:
        private = Path(directory)
        report = private / "native-report.json"
        env = os.environ.copy()
        for key in tuple(env):
            if key.startswith(("SJTU_", "OPENAI_", "ANTHROPIC_", "AZURE_")) or key.lower() in {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}:
                env.pop(key, None)
        env.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHON_KEYRING_BACKEND="keyring.backends.fail.Keyring")
        for variable, name in (("USERPROFILE", "home"), ("APPDATA", "roaming"), ("LOCALAPPDATA", "local"), ("SJTU_APP_SUPPORT_DIR", "support")):
            path = private / name
            path.mkdir()
            env[variable] = str(path)
        try:
            completed = runner([str(executable), "--windows-campus-self-test", "--output", str(report)], cwd=private, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=95)
        except subprocess.TimeoutExpired:
            raise ValueError("Windows 原生校园浏览器验收超时") from None
        print_native_checks(getattr(completed, 'stdout', None))
        if native_output is not None and not report.is_symlink() and report.is_file() and 0 < report.stat().st_size <= 8192:
            try:
                native = validate_report_shape(json.loads(report.read_text(encoding="utf-8")))
            except (OSError, ValueError, TypeError):
                native = None
            if native is not None:
                destination = Path(native_output)
                destination.parent.mkdir(parents=True, exist_ok=True)
                with destination.open("x", encoding="utf-8") as stream:
                    json.dump({"process_returncode": completed.returncode, "native": native}, stream, ensure_ascii=False, sort_keys=True)
                    stream.write("\n")
        if completed.returncode != 0:
            raise ValueError("Windows 原生校园浏览器进程验收失败")
        if report.is_symlink() or not report.is_file() or not 0 < report.stat().st_size <= 8192:
            raise ValueError("原生校园浏览器没有返回有效报告")
        try:
            value = validate_report(json.loads(report.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            raise ValueError("原生校园浏览器报告无法读取") from None
    proof = {"check": "windows_campus_browser", "tool": executable.name, "returncode": 0, "resources": resources, "native": value}
    if output is not None:
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8") as stream:
            json.dump(proof, stream, sort_keys=True, ensure_ascii=False)
            stream.write("\n")
    return proof


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--native-output", type=Path)
    arguments = parser.parse_args(argv)
    try:
        verify_bundle(arguments.executable, output=arguments.output, native_output=arguments.native_output)
    except (ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print("Windows 原生校园浏览器、Cookie 回传与退出验收通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
