"""在隔离账户中验收真实 Windows 校园 WebView2；仅使用本地合成页面。"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

CHECK_NAMES = (
    "native_created", "loopback_navigation_only", "navigation_completed",
    "document_rendered", "no_application_bridge", "http_only_cookie",
    "private_cookie_roundtrip", "transcription_cookie_roundtrip",
    "public_state_redacted", "profile_isolation", "mounted_in_host",
    "hidden_keeps_session", "remounted_same_page", "navigation_history",
    "shutdown_completed", "business_contexts_created", "business_windows_independent",
    "business_close_isolated",
)


def _scaled_mount_cases(client_width, client_height):
    """在真实控件上验证100/150/200比例的CSS输入；不改操作系统DPI。"""
    for scale in (1, 1.5, 2):
        width, height = client_width/scale, client_height/scale
        yield scale, dict(x=width*.55,y=height*.15,width=width*.4,height=height*.65), dict(width=width,height=height)


DIAGNOSTIC_STAGES = frozenset((
    "not_started", "worker_start", "shown_wait", "host_wait", "host_core",
    "host_ready", "native_launch", "native_core", "navigation", "document",
    "cookies", "profile_isolation", "mount", "hide", "remount", "history",
    "business_contexts", "native_shutdown", "host_close", "cleanup", "complete",
))
ERROR_TYPES = frozenset(("none", "TimeoutError", "RuntimeError", "OSError",
                         "ValueError", "TypeError", "AttributeError", "unknown"))
NAVIGATION_ERRORS = frozenset(('Unknown','ConnectionAborted','ConnectionReset','Disconnected','HostNameNotResolved',
    'CannotConnect','Timeout','OperationCanceled','RedirectFailed','UnexpectedError',
    'CertificateCommonNameIsIncorrect','CertificateExpired','CertificateIsInvalid','CertificateRevoked',
    'ClientCertificateContainsErrors','ValidAuthenticationCredentialsRequired','ValidProxyAuthenticationRequired',
    'ErrorHttpInvalidServerResponse'))


class _Diagnostics:
    """有限状态字段；不收集异常正文、文件路径或浏览器内容。"""
    def __init__(self):
        self.stage = "not_started"
        self.failure_stage = "none"
        self.error_type = "none"
        self.worker_entered = False
        self.host_resolved = False
        self.ui_requested = 0
        self.ui_completed = 0

    def mark(self, stage):
        if stage not in DIAGNOSTIC_STAGES:
            raise ValueError("自检诊断阶段无效")
        self.stage = stage

    def failed(self, error):
        if self.failure_stage == "none":
            self.failure_stage = self.stage
            name = type(error).__name__
            self.error_type = name if name in ERROR_TYPES else "unknown"

    def snapshot(self):
        return dict(vars(self))


class _HostTrace:
    """只向 stdout 写有限诊断，不改变 schema 2 的报告字段。"""
    ERROR_NAMES = frozenset(("none", "COMException", "ArgumentException",
        "InvalidOperationException", "ObjectDisposedException",
        "WebView2RuntimeNotFoundException", "AggregateException", "RuntimeError", "OSError",
        "TimeoutError", "unknown"))
    HRESULTS = frozenset((0x80004004, 0x80004005, 0x80070002,
                         0x80070005, 0x8007007E, 0x8007139F))
    STAGES = frozenset(("shown", "host_resolved", "host_core_available",
        "host_core_completed", "host_core_ready", "host_close", "await_started",
        "before_show", "host_snapshot", "host_profile", "callback_observer",
        "environment_callback", "host_core_call_site", "host_core_call_returned",
        "host_core_call_failed", "core_await_started"))
    BOOL_FIELDS = frozenset(("trace_available", "task_completed", "task_faulted",
        "task_canceled", "task_state_readable", "host_handle_created", "host_disposed",
        "control_handle_created", "control_disposed", "core_present", "invoke_required", "profile_matches",
        "profile_exists", "profile_access_writable", "profile_not_symlink", "private_mode_disabled",
        "host_visible", "control_visible"))

    def __init__(self):
        self.started = time.monotonic()
        self.control = self.handler = None
        self.await_started = self.await_deadline = None
        self.after_close = False
        self.core_initialization_failed = False
        self.core_started = None
        self.callback_code = self.callback_browser = self.python_probe = None
        self.previous_trace = self.trace_thread = None
        self.expected_profile = None
        self.snapshot_phases = set()

    def snapshot_once(self, phase, host, diagnostics):
        if phase not in {"shown", "before_close"} or phase in self.snapshot_phases:
            return
        self.snapshot_phases.add(phase)
        if self.expected_profile is not None:
            self.snapshot_host(host, diagnostics, self.expected_profile)

    def emit(self, stage, diagnostics, *, success=True, error=None, state=None):
        if stage not in self.STAGES:
            return
        name, hresult = "none", None
        if error is not None:
            name = type(error).__name__
            try:
                name = str(error.GetType().Name)
            except Exception:
                pass
            name = name if name in self.ERROR_NAMES else "unknown"
            try:
                code = int(error.HResult) & 0xffffffff
                if code in self.HRESULTS:
                    hresult = code
            except Exception:
                pass
        try:
            now = time.monotonic()
            elapsed = min(75000, max(0, round((now - self.started) * 1000)))
            phase = diagnostics.stage if diagnostics.stage in DIAGNOSTIC_STAGES else "not_started"
            value = dict(type="windows_campus_host", stage=stage,
                phase=phase, elapsed_ms=elapsed, success=bool(success),
                error_type=name, hresult=hresult, after_close=self.after_close,
                ui_requested=min(10000, max(0, diagnostics.ui_requested)),
                ui_completed=min(10000, max(0, diagnostics.ui_completed)))
            if self.await_started is not None and self.await_deadline is not None:
                value.update(await_elapsed_ms=min(75000, max(0, round((now - self.await_started) * 1000))),
                             remaining_ms=min(75000, max(0, round((self.await_deadline - now) * 1000))))
            if type(state) is dict:
                value.update({key: flag for key, flag in state.items()
                              if key in self.BOOL_FIELDS and type(flag) is bool})
            print(json.dumps(value), flush=True)
        except Exception:
            pass

    def begin_await(self, diagnostics, started, deadline):
        self.await_started, self.await_deadline = started, deadline
        self.emit("await_started", diagnostics)

    def snapshot_host(self, host, diagnostics, expected_profile):
        """只读属性；os.access 仅作为访问提示，不替代生产资料目录验收。"""
        state = {}
        try:
            control = host.webview
            state.update(host_handle_created=bool(host.IsHandleCreated), host_disposed=bool(host.IsDisposed),
                         control_handle_created=bool(control.IsHandleCreated), control_disposed=bool(control.IsDisposed),
                         core_present=control.CoreWebView2 is not None, invoke_required=bool(host.InvokeRequired))
            for key, obj in (("host_visible", host), ("control_visible", control)):
                value = getattr(obj, "Visible", None)
                if type(value) is bool:
                    state[key] = value
        except Exception:
            pass
        self.emit("host_snapshot", diagnostics, state=state)
        state = {}
        try:
            from webview import _state
            expected = Path(expected_profile).resolve()
            actual = Path(str(host.webview.CreationProperties.UserDataFolder)).resolve()
            state.update(profile_matches=actual == expected and Path(_state["storage_path"]).resolve() == expected,
                         profile_exists=expected.is_dir(), profile_access_writable=os.access(expected, os.W_OK),
                         profile_not_symlink=not Path(expected_profile).is_symlink(),
                         private_mode_disabled=_state["private_mode"] is False)
        except Exception:
            pass
        self.emit("host_profile", diagnostics, state=state)

    def install_callback_observer(self, host, diagnostics):
        """仅观察 pywebview 5.4 已排队的 Python continuation，不调用原生方法。"""
        try:
            browser = host.browser
            method = browser.setup_webview2_environment
            code = method.__func__.__code__
            candidates = [value for value in code.co_consts if type(value) is type(code)
                          and value.co_name == "_callback"
                          and set(value.co_names) == {"webview", "EnsureCoreWebView2Async", "Result"}
                          and value.co_varnames == ("task",)]
            previous = sys.gettrace()
            # 不覆盖已有 debugger/profiler；未知依赖代码继续原验收。
            if len(candidates) != 1 or previous is not None:
                self.emit("callback_observer", diagnostics, state={"trace_available": False})
                return
            self.callback_code, self.callback_browser = candidates[0], browser
            self.previous_trace, self.trace_thread = previous, threading.get_ident()
            active = {}

            def observer(frame, event, argument):
                try:
                    if frame.f_code is not self.callback_code or frame.f_locals.get("self") is not self.callback_browser:
                        return None
                    identity = id(frame)
                    if event == "call":
                        active[identity] = {"failed": False, "line_seen": False}
                        state = {"task_state_readable": False}
                        try:
                            task = frame.f_locals["task"]
                            state = dict(task_completed=bool(task.IsCompleted), task_faulted=bool(task.IsFaulted),
                                         task_canceled=bool(task.IsCanceled), task_state_readable=True)
                        except Exception:
                            pass
                        self.emit("environment_callback", diagnostics, state=state)
                    elif event == "line" and identity in active and not active[identity]["line_seen"]:
                        active[identity]["line_seen"] = True
                        # 该单语句先读取 task.Result；正常返回才证明 Ensure 已调用并返回。
                        if not self.after_close:self.core_started = time.monotonic()
                        self.emit("host_core_call_site", diagnostics)
                    elif event == "exception" and identity in active:
                        active[identity]["failed"] = True
                        if not self.after_close:self.core_initialization_failed = True
                        self.emit("host_core_call_failed", diagnostics, success=False, error=argument[1])
                    elif event == "return":
                        value = active.pop(identity, {"failed": True})
                        if not value["failed"]:
                            self.emit("host_core_call_returned", diagnostics)
                        self.restore_callback_observer()
                    return observer
                except BaseException:
                    # 诊断故障绝不能传播到 pywebview 原 continuation。
                    return None

            self.python_probe = observer
            sys.settrace(observer)
            self.emit("callback_observer", diagnostics, state={"trace_available": True})
        except Exception:
            self.emit("callback_observer", diagnostics, state={"trace_available": False})

    def restore_callback_observer(self):
        try:
            if threading.get_ident() == self.trace_thread and sys.gettrace() is self.python_probe:
                sys.settrace(self.previous_trace)
        except Exception:
            pass

    def before_show(self, window, diagnostics, expected_profile):
        """5.4 before_show 同步运行于 Form 所在 STA，早于 Show/Application.Run。"""
        try:
            self.expected_profile = expected_profile
            host = _native_host(window)
            self.emit("before_show", diagnostics)
            self.snapshot_host(host, diagnostics, expected_profile)
            self.observe(host, diagnostics)
            self.install_callback_observer(host, diagnostics)
        except Exception:
            self.emit("callback_observer", diagnostics, state={"trace_available": False})

    def observe(self, host, diagnostics):
        control = host.webview
        if self.control is control and self.handler is not None:
            return
        if control.CoreWebView2 is not None:
            self.emit("host_core_available", diagnostics)
            return

        def completed(_sender, args):
            try:
                success = bool(args.IsSuccess)
                # 关闭之后的 Abort 只记录清理诊断，不改写关闭前的初始化结论。
                if not self.after_close:self.core_initialization_failed = not success
                self.emit("host_core_completed", diagnostics, success=success,
                    error=None if success else args.InitializationException)
            except Exception:
                pass

        try:
            control.CoreWebView2InitializationCompleted += completed
            self.control, self.handler = control, completed
        except Exception:
            pass

    def detach(self):
        self.restore_callback_observer()
        try:
            if self.control is not None and self.handler is not None:
                self.control.CoreWebView2InitializationCompleted -= self.handler
        except Exception:
            pass
        self.control = self.handler = None


def _report(checks, reason, diagnostics=None):
    diagnostics = diagnostics or _Diagnostics()
    passed = reason == "ok" and all(checks.values())
    if reason == "ok" and not passed:
        reason = "check_failed"
    return {
        "schema_version": 2, "result": "passed" if passed else "failed",
        "reason": reason, "renderer": "edgechromium", "synthetic_only": True,
        "checks": dict(checks), "diagnostics": diagnostics.snapshot(),
    }


def _write_report(output, value):
    try:
        with Path(output).open("x", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, sort_keys=True)
            stream.write("\n")
        return True
    except OSError:
        return False


def _wait(predicate, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.04)
    raise TimeoutError("合成原生验收超时")


def _trace(value):
    """只写固定诊断；windowed冻结EXE也保留继承的stdout管道。"""
    raw = (json.dumps(value) + '\n').encode('utf-8')
    if sys.stdout is not None:
        try:
            print(raw.decode('utf-8'),end='',flush=True)
            return
        except Exception:
            pass
    try:
        os.write(1,raw)
        return
    except OSError:
        pass
    if sys.platform != 'win32': return
    try:
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.GetStdHandle.argtypes = [wintypes.DWORD]
        kernel.GetStdHandle.restype = wintypes.HANDLE
        kernel.WriteFile.argtypes = [wintypes.HANDLE,wintypes.LPVOID,wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),wintypes.LPVOID]
        kernel.WriteFile.restype = wintypes.BOOL
        handle = kernel.GetStdHandle(-11)
        if handle in (None,0,ctypes.c_void_p(-1).value): return
        buffer = ctypes.create_string_buffer(raw)
        written = wintypes.DWORD()
        kernel.WriteFile(handle,buffer,len(raw),ctypes.byref(written),None)
    except Exception:
        pass


def _initial_trace(step,browser,started,fixture=None,guard=None,progress=None):
    if step not in {'core_ready','session_wait','session_ready','session_failed',
            'navigation_dispatch','navigation_ready','navigation_failed',
            'secondary_core_wait','secondary_core_ready','secondary_session_wait',
            'secondary_session_ready','secondary_cookie_read','secondary_cookie_complete'}:
        raise ValueError('原生初始验收步骤无效')
    guard,progress = guard or {},progress or {}
    phase = browser.phase if browser.phase in {'opening','loaded','authenticating','failed','blocked','clearing','cleared','closed'} else 'unknown'
    requests = fixture.requests if fixture is not None else ()
    _trace(dict(type='windows_campus_initial_check',step=step,phase=phase,
        elapsed_ms=min(75000,max(0,round((time.monotonic()-started)*1000))),
        core_present=browser.core is not None,session_ready=bool(browser.session_ready),
        stopping=bool(browser.stopping),clearing=bool(browser.clearing),
        pending_count=min(32,len(browser.session_pending)),
        navigation_seen=bool(progress.get('seen')),navigation_success=bool(progress.get('success')),
        web_error=progress.get('error') if progress.get('error') in NAVIGATION_ERRORS else 'unknown',
        login_requested='/login' in requests,first_requested='/first' in requests,
        request_allowed=min(10000,max(0,guard.get('allowed',0))),
        request_blocked=min(10000,max(0,guard.get('blocked',0)))))


def _wait_native_core(host, browser, diagnostics):
    """与生产 Core 期限相同；界面构造耗时不挤占 Core 初始化。"""
    from sjtu_learning_assistant.campus_web_windows import CORE_STARTUP_SECONDS
    started = getattr(browser, '_core_initialization_started', time.monotonic())
    def ready():
        def read():
            if browser.stopping or browser.phase in {'failed', 'blocked'}:
                raise RuntimeError('原生网页 Core 初始化失败')
            return browser.core is not None
        return _on_ui(host, read, diagnostics)
    _wait(ready, timeout=max(0.01, started + CORE_STARTUP_SECONDS - time.monotonic()))


def _wait_native_session(host,browser,diagnostics):
    """Cookie恢复单独验收；尚未就绪的命令不能提前占用页面导航期限。"""
    from sjtu_learning_assistant.campus_web_windows import SESSION_STARTUP_SECONDS
    started=getattr(browser, '_session_restore_started', time.monotonic())
    trace=lambda step:_on_ui(host,lambda:_initial_trace(step,browser,started),diagnostics)
    trace('session_wait')
    def ready():
        def read():
            if browser.stopping or browser.phase in {'failed','blocked'}:
                raise RuntimeError('原生网页会话初始化失败')
            return browser.core is not None and browser.session_ready
        return _on_ui(host,read,diagnostics)
    try:
        _wait(ready, timeout=max(0.01, started + SESSION_STARTUP_SECONDS - time.monotonic()))
    except Exception:
        trace('session_failed')
        raise
    trace('session_ready')


def _retain_failure(result,reason):
    if result.get('reason')=='ok': result['reason']=reason


def _on_ui(host, operation, diagnostics=None, timeout=5.0):
    from System import Action
    result = []
    errors = []
    ready = threading.Event()
    if diagnostics is not None:
        diagnostics.ui_requested += 1

    def apply():
        try:
            result.append(operation())
        except Exception as error:
            errors.append(error)
        finally:
            if diagnostics is not None:
                diagnostics.ui_completed += 1
            ready.set()

    if host.InvokeRequired:
        host.BeginInvoke(Action(apply))
    else:
        apply()
    if not ready.wait(timeout):
        raise TimeoutError("合成宿主 UI 操作超时")
    if errors:
        raise errors[0]
    return result[0]


def _native_host(window):
    from webview.platforms.winforms import BrowserView
    host = BrowserView.instances.get(window.uid)
    if host is None:
        raise RuntimeError("合成原生宿主尚未就绪")
    return host


def _await_host(window, diagnostics, timeout=20.0, *, trace=None):
    """pywebview 先启动 worker，再创建 Form；等待 shown 和主 Core。"""
    started = time.monotonic()
    deadline = started + timeout
    diagnostics.mark("shown_wait")
    if trace is not None:
        trace.begin_await(diagnostics, started, deadline)
    if not window.events.shown.wait(timeout):
        raise TimeoutError("合成宿主未显示")
    if trace is not None:
        trace.emit("shown", diagnostics)
    diagnostics.mark("host_wait")
    resolved = []

    def ready():
        try:
            resolved.append(_native_host(window))
            return True
        except RuntimeError:
            return False

    _wait(ready, timeout=max(0.01, deadline - time.monotonic()))
    host = resolved[0]
    diagnostics.host_resolved = True
    if trace is not None:
        trace.emit("host_resolved", diagnostics)
    diagnostics.mark("host_core")
    core_started = time.monotonic()
    if trace is not None and trace.core_started is not None:
        core_started = min(core_started, trace.core_started)
    core_deadline = core_started + timeout
    if trace is not None:
        trace.await_started, trace.await_deadline = core_started, core_deadline
        trace.emit("core_await_started", diagnostics)
        def observe():
            trace.snapshot_once("shown", host, diagnostics)
            trace.observe(host, diagnostics)
        _on_ui(host, observe, diagnostics)
    def core_ready():
        def read():
            if trace is not None and trace.core_initialization_failed:
                raise RuntimeError("合成主网页初始化失败")
            return host.webview.CoreWebView2 is not None
        return _on_ui(host, read, diagnostics)
    _wait(core_ready, timeout=max(0.01, core_deadline - time.monotonic()))
    diagnostics.mark("host_ready")
    if trace is not None:
        trace.emit("host_core_ready", diagnostics)
    return host


def _close_host(host, diagnostics, trace=None):
    diagnostics.mark("host_close")
    def close():
        try:
            if trace is not None:
                trace.snapshot_once("before_close", host, diagnostics)
                trace.after_close = True
                trace.emit("host_close", diagnostics)
            host.Close()
        finally:
            if trace is not None:
                trace.restore_callback_observer()
    _on_ui(host, close, diagnostics)


def _evaluate_main(host, browser, source, diagnostics=None):
    """在页面主世界检查桥接，避免隔离世界中的假阴性。"""
    from System import Action, String
    from System.Threading.Tasks import Task, TaskScheduler
    ready = threading.Event()
    values = []

    def start():
        scheduler = TaskScheduler.FromCurrentSynchronizationContext()

        def finished(task):
            try:
                values.append(json.loads(str(task.Result)))
            except Exception:
                values.append(None)
            ready.set()

        browser.web.ExecuteScriptAsync(source).ContinueWith(
            Action[Task[String]](finished), scheduler,
        )

    _on_ui(host, start, diagnostics)
    if not ready.wait(10):
        raise TimeoutError("合成页面未返回结果")
    return values[0]


def _native_cookies(host, browser, url, diagnostics=None):
    from System import Action
    from System.Collections.Generic import List
    from System.Threading.Tasks import Task, TaskScheduler
    from Microsoft.Web.WebView2.Core import CoreWebView2Cookie
    ready = threading.Event()
    rows = []
    errors = []

    def start():
        scheduler = TaskScheduler.FromCurrentSynchronizationContext()

        def finished(task):
            try:
                rows.extend({
                    "name": str(cookie.Name), "value": str(cookie.Value),
                    "http_only": bool(cookie.IsHttpOnly),
                } for cookie in task.Result)
            except Exception as error:
                errors.append(error)
            ready.set()

        browser.web.CoreWebView2.CookieManager.GetCookiesAsync(url).ContinueWith(
            Action[Task[List[CoreWebView2Cookie]]](finished), scheduler,
        )

    _on_ui(host, start, diagnostics)
    if not ready.wait(10) or errors:
        raise TimeoutError("合成 Cookie 未返回")
    return rows


def _trusted_popup_click(host, browser, diagnostics=None):
    """通过真实WebView2输入事件点击合成链接，检查IsUserInitiated路径。"""
    point = _evaluate_main(host, browser,
        "(() => {const r=document.querySelector('#synthetic-popup').getBoundingClientRect();"
        "return {x:r.x+r.width/2,y:r.y+r.height/2};})()", diagnostics)
    for event in ('mousePressed', 'mouseReleased'):
        ready = threading.Event()
        errors = []
        def completed(_, error):
            if error is not None: errors.append(error)
            ready.set()
        _on_ui(host, lambda: browser._cdp('Input.dispatchMouseEvent',
            dict(type=event,x=point['x'],y=point['y'],button='left',clickCount=1),completed), diagnostics)
        if not ready.wait(5) or errors: raise TimeoutError('合成用户点击未完成')


def _surface_trace(step, browser):
    """固定步骤诊断写stdout，保留已有报告schema和阶段白名单。"""
    if step not in {'background_popup', 'window_open', 'window_close', 'window_reopen',
            'embedded_restore', 'user_popup_click', 'user_popup_ready', 'popup_session',
            'popup_close', 'popup_embedded_restore', 'history_forward', 'history_back'}:
        raise ValueError('网页呈现自检步骤无效')
    form = getattr(browser, 'surface_window', None)
    popups = getattr(browser, '_popups', ())
    placement = browser.placement if browser.placement in {'embedded','detached','hidden'} else 'unknown'
    mode = browser.surface_mode if browser.surface_mode in {'embedded','window','hidden'} else 'unknown'
    _trace(dict(type='windows_campus_surface_check',step=step,
        placement=placement,surface_mode=mode,popup_count=min(4,len(popups)),
        popup_ready=any(bool(item.get('ready')) for item in popups),
        window_visible=bool(form is not None and not form.IsDisposed and form.Visible)))


class _Fixture:
    def __init__(self, nonce):
        self.nonce = nonce
        self.requests = []
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = urlsplit(self.path).path
                fixture.requests.append(path)
                if path == "/login":
                    self.send_response(302)
                    self.send_header("Location", "/first")
                    self.send_header("Set-Cookie", f"synthetic_http_only={nonce}; Path=/; HttpOnly; SameSite=Lax")
                    self.end_headers()
                    return
                if path not in {"/first", "/second", "/favicon.ico"}:
                    self.send_error(404)
                    return
                body = ("<!doctype html><meta charset=utf-8><title>合成校园页面</title>"
                        f"<p id=synthetic-marker>{nonce}:{path}</p>"
                        "<input id=synthetic-password type=password value=synthetic-untouched>"
                        "<textarea id=synthetic-draft></textarea>"
                        "<a id=synthetic-popup href=/second target=_blank>合成新页面</a>"
                        # 由页面自身在解析时发起，避免ExecuteScriptAsync授予宿主脚本用户激活。
                        + ("<script>window.open('/second','synthetic-script-popup');"
                           "window.__syntheticPopupAttempted=true;</script>" if path=='/first' else '')).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *arguments):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def start(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def _business_trace(step, **flags):
    """两业务检查只输出固定步骤和布尔值，不输出网址、账户或草稿。"""
    if step not in {'contexts_ready', 'pages_ready', 'windows_ready', 'first_window_closed',
                    'first_context_closed', 'contexts_cleanup'}:
        raise ValueError('多业务原生检查步骤无效')
    allowed = {'independent_cores', 'shared_account', 'pages_independent', 'windows_independent',
               'survivor_ready', 'cleanup_completed'}
    _trace(dict(type='windows_campus_business_check', step=step,
                **{key: value for key, value in flags.items() if key in allowed and type(value) is bool}))


def _business_loopback_guard(host, browser, fixture, diagnostics):
    from Microsoft.Web.WebView2.Core import CoreWebView2WebResourceContext
    guard = dict(allowed=0, blocked=0)
    def install():
        core = browser.core
        def requested(_, arguments):
            parts = urlsplit(str(arguments.Request.Uri))
            if parts.scheme == 'http' and parts.hostname == '127.0.0.1' and parts.port == fixture.server.server_port:
                guard['allowed'] += 1
            else:
                guard['blocked'] += 1
                arguments.Response = core.Environment.CreateWebResourceResponse(None, 403, 'Blocked', 'Content-Type: text/plain')
        core.AddWebResourceRequestedFilter('*', CoreWebView2WebResourceContext.All)
        core.WebResourceRequested += requested
        browser._synthetic_business_guard = requested
    _on_ui(host, install, diagnostics)
    return guard


def _exercise_business_contexts(root, host, fixture, checks, launcher, diagnostics):
    """同账户两个固定业务的真实 Core、Form 和退出隔离；仅访问合成页面。"""
    from .campus_web import CampusWebService
    service = CampusWebService(root, launcher=launcher, multi_context=True)
    sites = ('library_seat', 'meeting')
    processes, browsers, guards = [], [], []
    completed = False
    run_ui = lambda operation: _on_ui(host, operation, diagnostics)
    diagnostics.mark('business_contexts')
    try:
        # 两个初始化先发出，再分别等待；不复用单业务浏览器或串行导航同一页面。
        for site in sites:
            child = service.for_site(site)
            process = service.launcher(['--profile', 'default', '--site', site, '--context', site],
                                      env={'SJTU_APP_SUPPORT_DIR': str(root)})
            processes.append(process)
            child.processes['default'] = process
            child.states['default'] = dict(phase='opening', site=site, host='')
            threading.Thread(target=child._read_events, args=('default', process), daemon=True).start()
        _wait(lambda: all(process.browser is not None and process.poll() is None for process in processes))
        browsers = [process.browser for process in processes]
        for browser in browsers:
            _wait_native_core(host, browser, diagnostics)
            _wait_native_session(host, browser, diagnostics)
        independent = run_ui(lambda: browsers[0].web is not browsers[1].web
            and not browsers[0].core.Equals(browsers[1].core)
            and str(browsers[0].web.CreationProperties.UserDataFolder) != str(browsers[1].web.CreationProperties.UserDataFolder)
            and all(browser.context == site and browser.site == site for browser, site in zip(browsers, sites)))
        shared = browsers[0].session_cache is browsers[1].session_cache
        account_epoch = browsers[1].session_cache.account_epoch()
        shared = shared and all(any(row['name'] == 'SYNTHETIC_MODEL_SELF_TEST'
            and row['value'] == fixture.nonce and row['http_only'] for row in
            _native_cookies(host, browser, 'https://my.sjtu.edu.cn', diagnostics)) for browser in browsers)
        checks['business_contexts_created'] = independent and shared
        _business_trace('contexts_ready', independent_cores=independent, shared_account=shared)
        if not checks['business_contexts_created']:
            raise RuntimeError('两个业务上下文或共享合成会话未核实')
        paths = ('/first', '/second')
        drafts = ('synthetic-library-draft', 'synthetic-meeting-draft')
        for browser, path in zip(browsers, paths):
            guards.append(_business_loopback_guard(host, browser, fixture, diagnostics))
            # 固定业务路由会拒绝普通 loopback navigate；测试直接调用真实 Core，
            # 不修改 SITES，不放宽生产上下文检查，也不连接真实校园入口。
            run_ui(lambda browser=browser, path=path: browser.core.Navigate(fixture.url + path))
        def page_ready(browser, path):
            return _evaluate_main(host, browser,
                f"document.querySelector('#synthetic-marker')?.textContent === {json.dumps(fixture.nonce + ':' + path)}",
                diagnostics) is True
        _wait(lambda: all(page_ready(browser, path) for browser, path in zip(browsers, paths)))
        for browser, draft in zip(browsers, drafts):
            _evaluate_main(host, browser, f"document.querySelector('#synthetic-draft').value={json.dumps(draft)}", diagnostics)
        def drafts_preserved():
            return all(_evaluate_main(host, browser,
                f"document.querySelector('#synthetic-draft').value === {json.dumps(draft)}", diagnostics) is True
                for browser, draft in zip(browsers, drafts))
        pages = drafts_preserved() and all(guard['allowed'] > 0 and guard['blocked'] == 0 for guard in guards)
        pages = pages and run_ui(lambda: all(browser.site == site and browser.context == site
            for browser, site in zip(browsers, sites)))
        _business_trace('pages_ready', pages_independent=pages)
        for process, site in zip(processes, sites):
            run_ui(lambda process=process, site=site: process.handle(dict(command='present', site=site, mode='window')))
        _wait(lambda: run_ui(lambda: all(browser.placement == 'detached' and browser.surface_window.Visible
            and browser.host_container.Parent == browser.surface_window for browser in browsers)))
        forms = [browser.surface_window for browser in browsers]
        windows = run_ui(lambda: forms[0] is not forms[1] and forms[0].Handle != forms[1].Handle
            and all(not browser.web.IsDisposed for browser in browsers))
        checks['business_windows_independent'] = pages and windows and drafts_preserved()
        _business_trace('windows_ready', windows_independent=checks['business_windows_independent'])
        if not checks['business_windows_independent']:
            raise RuntimeError('两个业务窗口或独立页面未核实')
        run_ui(forms[0].Close)
        _wait(lambda: run_ui(lambda: not forms[0].Visible and forms[1].Visible))
        survivor = processes[1].poll() is None and drafts_preserved() and run_ui(lambda: not host.IsDisposed)
        _business_trace('first_window_closed', survivor_ready=survivor)
        service.close_context(sites[0])
        _wait(lambda: processes[0].poll() == 0)
        survivor = survivor and processes[1].poll() is None and run_ui(lambda:
            browsers[0].web.IsDisposed and forms[0].IsDisposed and not browsers[1].web.IsDisposed and forms[1].Visible)
        survivor = survivor and page_ready(browsers[1], paths[1]) and _evaluate_main(host, browsers[1],
            f"document.querySelector('#synthetic-draft').value === {json.dumps(drafts[1])}", diagnostics) is True
        survivor = survivor and browsers[1].session_cache.account_epoch() == account_epoch and any(
            row['name'] == 'SYNTHETIC_MODEL_SELF_TEST' and row['value'] == fixture.nonce and row['http_only']
            for row in _native_cookies(host, browsers[1], 'https://my.sjtu.edu.cn', diagnostics))
        survivor = survivor and all(guard['blocked'] == 0 for guard in guards)
        checks['business_close_isolated'] = survivor
        _business_trace('first_context_closed', survivor_ready=survivor)
        if not survivor:
            raise RuntimeError('关闭一个业务影响了另一业务')
    finally:
        try:
            service.close()
            completed = bool(processes) and all(process.poll() == 0 for process in processes) and run_ui(lambda:
                all(browser.web.IsDisposed and (browser.surface_window is None or browser.surface_window.IsDisposed)
                    for browser in browsers))
        finally:
            if not completed:
                checks['business_close_isolated'] = False
            _business_trace('contexts_cleanup', cleanup_completed=completed)
    if not completed:
        raise RuntimeError('多业务原生控件未完整退出')


def _exercise(root, window, fixture, checks, host, diagnostics):
    from .campus_web import CampusWebService
    from .campus_web_native_host import native_launcher
    from Microsoft.Web.WebView2.Core import CoreWebView2WebResourceContext
    from System.Windows.Forms import Application

    service = CampusWebService(root, launcher=native_launcher(lambda: _native_host(window)))
    process = None
    browser = None
    run_ui = lambda operation: _on_ui(host, operation, diagnostics)
    present = lambda mode: run_ui(lambda: process.handle(dict(command='present',site='web',mode=mode)))
    trace_surface = lambda step: run_ui(lambda: _surface_trace(step,browser))
    evaluate = lambda source: _evaluate_main(host, browser, source, diagnostics)
    reason = "native_startup_failed"
    try:
        diagnostics.mark("native_launch")
        process = service.launcher(
            ["--profile", "default", "--site", "web"],
            env={"SJTU_APP_SUPPORT_DIR": str(root)},
        )
        _wait(lambda: process.browser is not None and process.poll() is None)
        browser = process.browser
        diagnostics.mark("native_core")
        _wait_native_core(host, browser, diagnostics)
        run_ui(lambda:_initial_trace('core_ready',browser,time.monotonic()))
        _wait_native_session(host,browser,diagnostics)
        checks["native_created"] = service.supported is True and run_ui(lambda: Application.OpenForms.Count == 1)
        service.processes["default"] = process
        service.states["default"] = {"phase": "opening", "site": "web", "host": ""}
        threading.Thread(target=service._read_events, args=("default", process), daemon=True).start()

        guard = {"installed": False, "allowed": 0, "blocked": 0}
        progress = dict(seen=False,success=False,error='unknown')

        def install_guard():
            core = browser.web.CoreWebView2

            def requested(sender, arguments):
                parts = urlsplit(str(arguments.Request.Uri))
                if parts.scheme == "http" and parts.hostname == "127.0.0.1" and parts.port == fixture.server.server_port:
                    guard["allowed"] += 1
                else:
                    guard["blocked"] += 1
                    arguments.Response = core.Environment.CreateWebResourceResponse(None, 403, "Blocked", "Content-Type: text/plain")

            core.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All)
            core.WebResourceRequested += requested
            def completed(sender,args):
                error=str(getattr(args,'WebErrorStatus','Unknown'))
                progress.update(seen=True,success=bool(args.IsSuccess),error=error if error in NAVIGATION_ERRORS else 'unknown')
            browser.web.NavigationCompleted += completed
            browser._synthetic_request_guard = requested
            browser._synthetic_navigation_probe = completed
            guard["installed"] = True

        run_ui(install_guard)
        reason = "navigation_failed"
        diagnostics.mark("navigation")
        navigation_started=time.monotonic()
        trace_navigation=lambda step:run_ui(lambda:_initial_trace(step,browser,navigation_started,fixture,guard,progress))
        trace_navigation('navigation_dispatch')
        service.navigate("web", "default", "url", fixture.url + "/login")
        def loaded():
            phase=run_ui(lambda:browser.phase)
            if phase in {'failed','blocked'} or process.poll() is not None:
                raise RuntimeError('合成页面首次导航失败')
            return progress['seen'] and progress['success'] and '/first' in fixture.requests and any(
                row.get('phase')=='loaded' for row in service.status()['states'])
        try:
            _wait(loaded)
        except Exception:
            trace_navigation('navigation_failed')
            raise
        trace_navigation('navigation_ready')
        checks["navigation_completed"] = True
        diagnostics.mark("document")
        trace_surface('background_popup')
        _wait(lambda: evaluate('window.__syntheticPopupAttempted===true') is True)
        if run_ui(lambda: bool(browser._popups)): raise RuntimeError('页面后台脚本不应创建弹窗')
        marker = json.dumps(fixture.nonce + ":/first")
        _wait(lambda: evaluate(f"document.querySelector('#synthetic-marker')?.textContent === {marker}") is True)
        checks["document_rendered"] = True
        checks["no_application_bridge"] = evaluate("typeof window.pywebview === 'undefined' && typeof window.__sjtuDesktopBridge === 'undefined'") is True
        checks["no_application_bridge"] = checks["no_application_bridge"] and run_ui(lambda: not browser.web.CoreWebView2.Settings.IsWebMessageEnabled and not browser.web.CoreWebView2.Settings.AreHostObjectsAllowed)
        checks["loopback_navigation_only"] = guard["installed"] and guard["allowed"] > 0 and guard["blocked"] == 0

        reason = "cookie_failed"
        diagnostics.mark("cookies")
        rows = _native_cookies(host, browser, fixture.url, diagnostics)
        checks["http_only_cookie"] = any(row["name"] == "synthetic_http_only" and row["value"] == fixture.nonce and row["http_only"] for row in rows)
        checks["http_only_cookie"] = checks["http_only_cookie"] and evaluate("!document.cookie.includes('synthetic_http_only')") is True

        def inject_campus_cookies():
            manager = browser.web.CoreWebView2.CookieManager
            for domain, name in (("my.sjtu.edu.cn", "SYNTHETIC_MODEL_SELF_TEST"), ("translate.sjtu.edu.cn", "SYNTHETIC_TRANSCRIPTION_SELF_TEST")):
                cookie = manager.CreateCookie(name, fixture.nonce, domain, "/")
                cookie.IsHttpOnly = True
                cookie.IsSecure = True
                manager.AddOrUpdateCookie(cookie)

        run_ui(inject_campus_cookies)
        private = browser.live_cookie_rows(timeout=5.0)
        checks["private_cookie_roundtrip"] = any(row.get("name") == "SYNTHETIC_MODEL_SELF_TEST" and row.get("value") == fixture.nonce and row.get("http_only") is True for row in private)
        model = service.school_model_cookie_snapshot()
        checks["private_cookie_roundtrip"] = checks["private_cookie_roundtrip"] and any(row.get("name") == "SYNTHETIC_MODEL_SELF_TEST" and row.get("value") == fixture.nonce for row in model)
        transcription = service.transcription_cookie_snapshot()
        checks["transcription_cookie_roundtrip"] = any(row.get("name") == "SYNTHETIC_TRANSCRIPTION_SELF_TEST" and row.get("value") == fixture.nonce for row in transcription)
        checks["public_state_redacted"] = fixture.nonce not in json.dumps(service.status())

        diagnostics.mark("profile_isolation")
        secondary = service.launcher(["--profile", "secondary", "--site", "web"], env={"SJTU_APP_SUPPORT_DIR": str(root)})
        service.processes["secondary"] = secondary
        _wait(lambda: secondary.browser is not None)
        secondary_started = time.monotonic()
        trace_secondary = lambda step: run_ui(lambda: _initial_trace(step, secondary.browser, secondary_started))
        trace_secondary('secondary_core_wait')
        _wait_native_core(host, secondary.browser, diagnostics)
        trace_secondary('secondary_core_ready')
        trace_secondary('secondary_session_wait')
        _wait_native_session(host, secondary.browser, diagnostics)
        trace_secondary('secondary_session_ready')
        trace_secondary('secondary_cookie_read')
        checks["profile_isolation"] = not any(row.get("value") == fixture.nonce for row in secondary.browser.live_cookie_rows(timeout=5.0))
        trace_secondary('secondary_cookie_complete')

        reason = "mount_failed"
        diagnostics.mark("mount")
        rect = {"x": 20, "y": 60, "width": 700, "height": 440}
        original = browser.web
        def viewport_size():
            client = getattr(host, "webview", host).ClientSize
            return {"width": int(client.Width), "height": int(client.Height)}
        service.mount("web", "default", rect, viewport=run_ui(viewport_size), fit_content=True)
        _wait(lambda: run_ui(lambda: browser.host_container.Parent == host and browser.host_container.Visible))
        checks["mounted_in_host"] = run_ui(lambda: browser.web.Parent == browser.host_container and browser.host_container.Width == 700 and browser.host_container.Height == 440 and Application.OpenForms.Count == 1)
        # 合成不同CSS/native比例，检查真实WebView2父控件的定位与裁剪。
        # 这不等于在用户Windows桌面切换系统到200%DPI。
        dimensions = run_ui(viewport_size)
        def expected_bounds():
            from System.Drawing import Point
            main=host.webview
            origin=host.PointToClient(main.PointToScreen(Point(0,0)))
            left,top=round(origin.X+main.ClientSize.Width*.55),round(origin.Y+main.ClientSize.Height*.15)
            right=min(host.ClientSize.Width,round(origin.X+main.ClientSize.Width*.95))
            bottom=min(host.ClientSize.Height,round(origin.Y+main.ClientSize.Height*.8))
            return left,top,right-left,bottom-top
        expected=run_ui(expected_bounds)
        for scale, css_rect, css_viewport in _scaled_mount_cases(dimensions['width'],dimensions['height']):
            service.mount('web','default',css_rect,viewport=css_viewport,fit_content=True)
            def matches():
                panel=browser.host_container
                actual=(panel.Left,panel.Top,panel.Width,panel.Height)
                return panel.Visible and all(abs(actual[i]-expected[i])<=1 for i in range(4))
            _wait(lambda:run_ui(matches))
            checks['mounted_in_host']=checks['mounted_in_host'] and browser.web is original
        service.mount('web','default',rect,viewport=run_ui(viewport_size),fit_content=True)
        _wait(lambda:run_ui(lambda:browser.host_container.Width==700 and browser.host_container.Height==440))
        # 显式独立Form复用同一WebView2，关闭、迟到挂载和恢复嵌入不丢草稿。
        draft = json.dumps('synthetic-unsaved-draft')
        evaluate(f"document.querySelector('#synthetic-draft').value={draft}")
        trace_surface('window_open')
        present('window')
        _wait(lambda: run_ui(lambda: browser.placement == 'detached' and browser.surface_window.Visible
            and browser.host_container.Parent == browser.surface_window))
        standalone = browser.surface_window
        run_ui(lambda: browser.mount(rect,False))
        run_ui(lambda: browser.expire_mount_lease(browser.mount_lease_token))
        checks['mounted_in_host'] = checks['mounted_in_host'] and run_ui(lambda:
            browser.web is original and standalone.Visible and browser.placement == 'detached')
        trace_surface('window_close')
        run_ui(standalone.Close)
        _wait(lambda: run_ui(lambda: browser.placement == 'hidden' and not standalone.Visible))
        independent_preserved = (not run_ui(lambda: standalone.IsDisposed) and
            evaluate(f"document.querySelector('#synthetic-draft').value==={draft}") is True)
        run_ui(lambda: browser.mount(rect,True))
        independent_preserved = independent_preserved and run_ui(lambda: browser.placement == 'hidden')
        trace_surface('window_reopen')
        present('window')
        _wait(lambda: run_ui(lambda: standalone.Visible and browser.surface_window is standalone))
        independent_preserved = independent_preserved and browser.web is original
        trace_surface('embedded_restore')
        present('embedded')
        _wait(lambda: run_ui(lambda: browser.host_container.Parent == host and browser.placement == 'embedded'))
        checks['mounted_in_host'] = checks['mounted_in_host'] and independent_preserved
        diagnostics.mark("hide")
        service.mount("web", "default", rect, visible=False)
        _wait(lambda: run_ui(lambda: not browser.host_container.Visible))
        checks["hidden_keeps_session"] = independent_preserved and process.poll() is None and browser.web is original and bool(browser.live_cookie_rows(timeout=5.0))
        diagnostics.mark("remount")
        service.mount("web", "default", rect)
        _wait(lambda: run_ui(lambda: browser.host_container.Visible))
        checks["remounted_same_page"] = browser.web is original and evaluate(
            f"document.querySelector('#synthetic-marker')?.textContent === {marker} && "
            f"document.querySelector('#synthetic-draft').value==={draft}") is True

        # 脚本弹窗被拒绝；真实用户点击创建同会话的新WebView2，主页面不被覆盖。
        # 在1:1页面缩放的独立Form中发送CDP输入，避免合成点击坐标的缩放歧义。
        present('window')
        trace_surface('user_popup_click')
        _trusted_popup_click(host,browser,diagnostics)
        trace_surface('user_popup_ready')
        _wait(lambda: run_ui(lambda: len(browser._popups)==1 and browser._popups[0]['ready']))
        popup = browser._popups[0]
        child = type('SyntheticChild',(),{'web':popup['web']})()
        _wait(lambda: _evaluate_main(host,child,
            f"document.querySelector('#synthetic-marker')?.textContent === {json.dumps(fixture.nonce+':/second')}",diagnostics) is True)
        trace_surface('popup_session')
        child_cookies = _native_cookies(host,child,fixture.url,diagnostics)
        checks['http_only_cookie'] = checks['http_only_cookie'] and any(row['name']=='synthetic_http_only'
            and row['value']==fixture.nonce and row['http_only'] for row in child_cookies)
        checks['no_application_bridge'] = checks['no_application_bridge'] and run_ui(lambda:
            not child.web.CoreWebView2.Settings.IsWebMessageEnabled and not child.web.CoreWebView2.Settings.AreHostObjectsAllowed)
        checks['remounted_same_page'] = checks['remounted_same_page'] and evaluate(
            f"document.querySelector('#synthetic-marker')?.textContent === {marker} && "
            f"document.querySelector('#synthetic-draft').value==={draft}") is True
        trace_surface('popup_close')
        run_ui(popup['form'].Close)
        _wait(lambda: run_ui(lambda: not browser._popups and child.web.IsDisposed))
        trace_surface('popup_embedded_restore')
        present('embedded')
        _wait(lambda: run_ui(lambda: browser.placement == 'embedded'))

        reason = "navigation_failed"
        diagnostics.mark("history")
        trace_surface('history_forward')
        service.navigate("web", "default", "url", fixture.url + "/second")
        second_marker = json.dumps(fixture.nonce + ":/second")
        _wait(lambda: evaluate(f"document.querySelector('#synthetic-marker')?.textContent === {second_marker}") is True)
        trace_surface('history_back')
        service.navigate("web", "default", "back")
        _wait(lambda: evaluate(f"document.querySelector('#synthetic-marker')?.textContent === {marker}") is True)
        checks["navigation_history"] = True
        checks["loopback_navigation_only"] = checks["loopback_navigation_only"] and guard["blocked"] == 0
        # 先确认合成校园 Cookie 已落私有账户缓存，再同时恢复两个新业务 Core。
        reason = 'mount_failed'
        saved = threading.Event()
        run_ui(lambda: browser.checkpoint_session(saved.set))
        if not saved.wait(10):
            raise TimeoutError('合成账户会话未保存完成')
        _exercise_business_contexts(root, host, fixture, checks, service.launcher, diagnostics)
        reason = "ok"
    except Exception as error:
        diagnostics.failed(error)
        raise
    finally:
        diagnostics.mark("native_shutdown")
        try:
            service.close()
            checks["shutdown_completed"] = bool(service.processes) and all(item.poll() == 0 for item in service.processes.values()) and (browser is None or run_ui(lambda:
                (browser.web is None or browser.web.IsDisposed or browser.host_container.IsDisposed)
                and not browser._popups and (browser.surface_window is None or browser.surface_window.IsDisposed)))
        except Exception as error:
            diagnostics.failed(error)
            checks["shutdown_completed"] = False
        if not checks["shutdown_completed"] and reason == "ok":
            reason = "shutdown_failed"
    return reason


def run_self_test(output: Path) -> int:
    """固定 CLI 模式调用；结果仅包含有限的布尔检查，不返回正文或 Cookie。"""
    output = Path(output)
    checks = dict.fromkeys(CHECK_NAMES, False)
    diagnostics = _Diagnostics()
    if output.exists() or not output.parent.is_dir():
        return 2
    if sys.platform != "win32":
        _write_report(output, _report(checks, "unsupported_platform", diagnostics))
        return 2
    root = Path(tempfile.mkdtemp(prefix="sjtu-windows-campus-self-test-", dir=output.parent))
    (root / "campus-web-local-test.json").write_text(json.dumps({"session_cache": "local_test", "web_access": "full"}), encoding="utf-8")
    environment = {key: os.environ.get(key) for key in ("SJTU_APP_SUPPORT_DIR", "SJTU_VERSION_ROOT", "PYTHON_KEYRING_BACKEND")}
    os.environ["SJTU_APP_SUPPORT_DIR"] = str(root)
    os.environ.pop("SJTU_VERSION_ROOT", None)
    os.environ["PYTHON_KEYRING_BACKEND"] = "keyring.backends.fail.Keyring"
    fixture = _Fixture(secrets.token_hex(16))
    fixture.start()
    result = {"reason": "native_startup_failed"}
    report_lock = threading.Lock()

    def timeout():
        diagnostics.failed(TimeoutError())
        with report_lock:
            _write_report(output, _report(checks, "timeout", diagnostics))
        os._exit(1)

    watchdog = threading.Timer(75.0, timeout)
    watchdog.daemon = True
    watchdog.start()
    host_trace = _HostTrace()
    try:
        import webview
        window = webview.create_window("合成 Windows 校园浏览器验收", html="<!doctype html><title>合成验收容器</title>", width=960, height=640, js_api=None)
        window.events.before_show += lambda: host_trace.before_show(window, diagnostics, root / "host-profile")

        def worker():
            diagnostics.worker_entered = True
            diagnostics.mark("worker_start")
            host = None
            try:
                host = _await_host(window, diagnostics, trace=host_trace)
                result["reason"] = _exercise(root, window, fixture, checks, host, diagnostics)
            except TimeoutError as error:
                diagnostics.failed(error)
                result["reason"] = "timeout"
            except Exception as error:
                diagnostics.failed(error)
                stage = diagnostics.failure_stage
                result["reason"] = ("navigation_failed" if stage in {"navigation", "document", "history"}
                                    else "cookie_failed" if stage in {"cookies", "profile_isolation"}
                                    else "mount_failed" if stage in {"mount", "hide", "remount"}
                                    else "native_startup_failed")
            finally:
                if host is None:
                    # Core readiness can fail after Form creation; close the
                    # existing host without retrying its initialization wait.
                    try:
                        host = _native_host(window)
                    except Exception:
                        pass
                if host is not None:
                    try:
                        _close_host(host, diagnostics, host_trace)
                    except Exception as error:
                        diagnostics.failed(error)
                        _retain_failure(result,'shutdown_failed')

        # This profile is temporary and isolated. Avoid pywebview's private-mode
        # cookie clearing during an early close before its main Core initializes.
        webview.start(worker, gui="edgechromium", private_mode=False, storage_path=str(root / "host-profile"), debug=False, http_server=False)
    except Exception as error:
        diagnostics.failed(error)
        _retain_failure(result,'native_startup_failed')
    finally:
        watchdog.cancel()
        host_trace.detach()
        diagnostics.mark("cleanup")
        fixture.close()
        deadline = time.monotonic() + 15
        while True:
            try:
                shutil.rmtree(root)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    diagnostics.failed(OSError())
                    _retain_failure(result,'shutdown_failed')
                    break
                time.sleep(0.1)
        for key, previous in environment.items():
            if previous is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = previous
    if result["reason"] == "ok" and all(checks.values()):
        diagnostics.mark("complete")
    value = _report(checks, result["reason"], diagnostics)
    with report_lock:
        written = _write_report(output, value)
    return 0 if written and value["result"] == "passed" else 1


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    raise SystemExit(run_self_test(parser.parse_args().output))
