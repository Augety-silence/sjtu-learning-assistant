"""把 JS 请求绑定到单个 Windows 窗口，避免 Python CLR Task continuation。

pywebview 5.4 的 EdgeChrome 脚本执行器无限等待 semaphore，并在 Python
managed continuation 内读取 Task.Result。只替换本窗口的执行器，保留
Window 的 JSON、Promise 和 JS 异常包装；同步 before_show 前不导入原生模块。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import wraps
import json
import threading
import time
from typing import Any


class WindowsScriptError(RuntimeError):
    """仅含 Python 信息的脚本失败，不携带 managed 异常正文。"""


class WindowsScriptCancelled(WindowsScriptError):
    """窗口仍打开时，WebView2 取消了脚本。"""


def _windows_action():
    from System import Action  # type: ignore[import-not-found]

    return Action


@dataclass(eq=False)
class _Request:
    submitted: threading.Event = field(default_factory=threading.Event)
    task: Any = None
    error: Exception | None = None
    finished: bool = False


class WindowsWindowLifecycle:
    """拒绝窗口关闭后的回包，释放本窗口正在等待的 Python 调用。

    已提交的 WebView2 Task 没有取消接口。关窗停止 Python 轮询，不声称已
    撤销 managed Task。提交只使用短 UI 委托，不注册 Python Task.ContinueWith。
    """

    def __init__(self, window, *, timeout: float = 10.0):
        if not 0 < timeout <= 30:
            raise ValueError("Window script timeout must be within 30 seconds")
        self.timeout = timeout
        self._window = window
        self._lock = threading.Condition(threading.RLock())
        self._stopped = threading.Event()
        self._active: set[_Request] = set()
        self._public_active = 0
        self._form = None
        self._control = None
        self._action = None
        self._install_error: WindowsScriptError | None = None
        # 保留固定委托对象，移除事件时只处理本实例的回调。
        self._before_show_handler = self._install
        self._closing_handler = self._native_closing
        self._closed_handler = self._native_closed
        self._closed_event_handler = self.stop
        self._guard_public_method("evaluate_js")
        self._guard_public_method("run_js")
        window.events.before_show += self._before_show_handler
        window.events.closed += self._closed_event_handler

    def _guard_public_method(self, name: str) -> None:
        original = getattr(self._window, name)
        window = self._window
        body = getattr(original, "__wrapped__", None)
        event_name = "_pywebviewready" if name == "evaluate_js" else "before_load"

        @wraps(original)
        def guarded(*args, **kwargs):
            with self._lock:
                if self._stopped.is_set():
                    # 与 winforms.evaluate_js 在窗口已移除时的返回值一致。
                    return None
                if self._install_error is not None:
                    raise self._install_error
                self._public_active += 1
                self._lock.notify_all()
            try:
                if callable(body) and getattr(original, "__self__", None) is window:
                    # 只把 API 装饰器的 20 秒就绪等待改成可停止等待。
                    # 继续执行原函数正文及 JSON、Promise、JS 异常处理。
                    from webview.errors import WebViewException

                    ready = getattr(window.events, event_name)
                    deadline = time.monotonic() + 20
                    while True:
                        with self._lock:
                            if self._stopped.is_set():
                                return None
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise WebViewException("Main window failed to start")
                        if ready.wait(min(0.05, remaining)):
                            break
                    with self._lock:
                        if self._stopped.is_set():
                            return None
                        if window.gui is None:
                            raise WebViewException("GUI is not initialized")
                    return body(window, *args, **kwargs)
                return original(*args, **kwargs)
            finally:
                with self._lock:
                    self._public_active -= 1
                    self._lock.notify_all()

        setattr(self._window, name, guarded)

    def _install(self, *_args) -> None:
        """before_show 同步执行，位于原生浏览器构造后、Show 之前。"""
        with self._lock:
            if self._stopped.is_set() or self._form is not None:
                return
            try:
                form = self._window.native
                renderer = form.browser
                control = renderer.webview
                action = _windows_action()
                self._form, self._control, self._action = form, control, action
                form.FormClosing += self._closing_handler
                form.FormClosed += self._closed_handler
                # 同时覆盖 evaluate_js 和 run_js，只替换本实例的方法。
                renderer.evaluate_js = self.evaluate_js
            except Exception:
                # pywebview 会捕获 before_show 订阅者异常。
                # 后续调用必须明确报初始化失败，避免回到旧执行路径。
                self._install_error = WindowsScriptError("窗口脚本生命周期初始化失败")
                raise self._install_error from None

    def _native_closing(self, _sender, args) -> None:
        # 本回调晚于 pywebview 的确认和退出保护；取消关窗时保持窗口可用。
        if not args.Cancel:
            self.stop()

    def _native_closed(self, *_args) -> None:
        self.stop()
        self._detach_native_handlers()

    def stop(self, *_args) -> None:
        with self._lock:
            self._stopped.set()
            for request in self._active:
                request.submitted.set()
            self._lock.notify_all()

    @property
    def active_requests(self) -> int:
        with self._lock:
            return len(self._active)

    def _detach_native_handlers(self) -> None:
        with self._lock:
            form = self._form
            self._form = self._control = self._action = None
        if form is not None:
            for event, handler in (("FormClosing", self._closing_handler), ("FormClosed", self._closed_handler)):
                try:
                    current = getattr(form, event)
                    current -= handler
                    setattr(form, event, current)
                except Exception:
                    # 已释放的原生窗口可能已经清除了事件。
                    pass

    def close(self, *, timeout: float = 2.0) -> bool:
        """停止后在期限内收回已登记调用，不等待全局线程。"""
        if not 0 <= timeout <= 5:
            raise ValueError("Window cleanup timeout must be within 5 seconds")
        self.stop()
        deadline = time.monotonic() + timeout
        with self._lock:
            while self._active or self._public_active:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._lock.wait(remaining)
            drained = not self._active and not self._public_active
        self._detach_native_handlers()
        window, self._window = self._window, None
        if window is not None:
            window.events.before_show -= self._before_show_handler
            window.events.closed -= self._closed_event_handler
        return drained

    def evaluate_js(self, script: str, parse_json: bool):
        request = _Request()
        deadline = time.monotonic() + self.timeout
        with self._lock:
            if self._stopped.is_set():
                return None
            if self._install_error is not None:
                raise self._install_error
            form, control, action = self._form, self._control, self._action
            if form is None or control is None:
                raise WindowsScriptError("窗口脚本尚未就绪")
            self._active.add(request)

        def dispatch():
            # managed 异常留在短 UI 委托内；停止或超时后的排队委托不再调用 CLR。
            with self._lock:
                try:
                    if self._stopped.is_set() or request.finished:
                        return
                    if form.IsDisposed or form.Disposing or control.IsDisposed or control.Disposing:
                        request.error = WindowsScriptError("窗口脚本控件已关闭")
                    else:
                        request.task = control.ExecuteScriptAsync(script)
                except Exception:
                    request.error = WindowsScriptError("窗口脚本提交失败")
                finally:
                    request.submitted.set()
                    self._lock.notify_all()

        try:
            # 与原生 FormClosing 串行登记；停止后不再提交 managed 委托。
            with self._lock:
                if self._stopped.is_set():
                    return None
                try:
                    form.BeginInvoke(action(dispatch))
                except Exception:
                    raise WindowsScriptError("窗口脚本调度失败") from None
            while True:
                with self._lock:
                    if self._stopped.is_set():
                        return None
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("窗口脚本等待超时")
                    if request.submitted.is_set():
                        if request.error is not None:
                            raise request.error
                        task = request.task
                        if task is None:
                            raise WindowsScriptError("窗口脚本未提交")
                        try:
                            if task.IsCompleted:
                                # 完成后终态不可再变；先确认完成，再判断成功。
                                if task.IsCanceled:
                                    raise WindowsScriptCancelled("窗口脚本已取消")
                                if task.IsFaulted:
                                    _ = task.Exception  # 观察 fault，绝不读取失败 Task.Result。
                                    raise WindowsScriptError("窗口脚本执行失败")
                                payload = str(task.Result)
                                return self._decode_result(payload, parse_json)
                        except (WindowsScriptError, json.JSONDecodeError):
                            raise
                        except Exception:
                            raise WindowsScriptError("窗口脚本结果读取失败") from None
                    self._lock.wait(min(0.05, remaining))
        finally:
            with self._lock:
                request.finished = True
                request.task = None
                self._active.discard(request)
                self._lock.notify_all()

    @staticmethod
    def _decode_result(payload: str, parse_json: bool):
        # WebView2 返回 JSON 编码的 JS 结果。pywebview 上层通常再包装一层
        # JSON 字符串；run_js 只解析第一层，与原执行器保持一致。
        result = json.loads(payload)
        if parse_json and result is not None:
            try:
                return json.loads(result)
            except (TypeError, ValueError):
                pass
        return result
