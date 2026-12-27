from contextlib import contextmanager
import json
import queue
import re
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from webview.errors import JavascriptException, WebViewException
from webview.util import js_bridge_call
from webview.window import Window

from sjtu_learning_assistant import windows_window_lifecycle as lifecycle_module
from sjtu_learning_assistant.windows_window_lifecycle import (
    WindowsScriptCancelled,
    WindowsScriptError,
    WindowsWindowLifecycle,
)


class NativeEvent:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, callback):
        self.handlers.append(callback)
        return self

    def __isub__(self, callback):
        self.handlers.remove(callback)
        return self

    def fire(self, *args):
        for callback in list(self.handlers):
            callback(*args)


@contextmanager
def native_window(*, mode="success", result=None, deferred=False, timeout=5.0, cleanup_flush_error=False):
    """使用真实 pywebview Window 包装，并控制 UI 线程和模拟 Task。"""
    actions = queue.Queue()
    errors, tasks, scripts, script_threads, gui_calls, queued_actions = [], [], [], [], [], []
    submitted, registered = threading.Event(), threading.Event()
    closing, closed = NativeEvent(), NativeEvent()
    form = SimpleNamespace(FormClosing=closing, FormClosed=closed, IsDisposed=False, Disposing=False)
    state = SimpleNamespace(mode=mode, result=result, deferred=deferred)
    window = Window("lifecycle", "test", None)
    window.events.before_load.set()
    window.events._pywebviewready.set()

    class Task:
        def __init__(self):
            self.reads = 0
            self.observed = False
            self.complete = threading.Event()
            if state.mode not in {"pending", "transition-fault", "transition-cancel"}:
                self.complete.set()

        def check(self):
            if form.IsDisposed:
                raise AssertionError("Managed Task accessed after close")

        @property
        def IsCompleted(self):
            self.check()
            # 确定性模拟：读取完成状态时从运行中进入 fault/cancel 终态。
            if state.mode.startswith("transition-"):
                state.mode = state.mode.removeprefix("transition-")
                self.complete.set()
            return self.complete.is_set()

        @property
        def IsCanceled(self):
            self.check()
            return state.mode == "cancel"

        @property
        def IsFaulted(self):
            self.check()
            return state.mode == "fault"

        @property
        def Exception(self):
            self.check()
            self.observed = True
            return RuntimeError("synthetic managed exception")

        @property
        def Result(self):
            self.check()
            self.reads += 1
            if state.mode in {"cancel", "fault"}:
                raise AssertionError("Failed Task.Result must not be read")
            if state.mode == "result-error":
                raise RuntimeError("synthetic private result error")
            return json.dumps(state.result)

        def ContinueWith(self, *_args):
            raise AssertionError("Python CLR Task continuation must not be installed")

    def execute(script):
        if form.IsDisposed:
            raise AssertionError("Script submitted after close")
        scripts.append(script)
        script_threads.append(threading.current_thread())
        if state.mode == "submit-error":
            submitted.set()
            raise RuntimeError("synthetic private submission error")
        task = Task()
        tasks.append(task)
        submitted.set()
        return task

    renderer = SimpleNamespace(
        webview=SimpleNamespace(IsDisposed=False, Disposing=False, ExecuteScriptAsync=execute),
        evaluate_js=lambda *_args: pytest.fail("unsafe renderer must be replaced before navigation"),
    )
    other_renderer = SimpleNamespace(evaluate_js=lambda *_args: "other-window")
    form.browser = renderer
    window.native = form

    def begin(callback):
        registered.set()
        if state.mode == "schedule-error":
            raise RuntimeError("synthetic private scheduling error")
        if state.deferred:
            queued_actions.append(callback)
        else:
            actions.put(callback)

    form.BeginInvoke = begin

    def gui_evaluate(script, uid, parse_json):
        assert uid == window.uid
        gui_calls.append((script, parse_json))
        return renderer.evaluate_js(script, parse_json)

    window.gui = SimpleNamespace(renderer="edgechromium", evaluate_js=gui_evaluate)

    def pump():
        while True:
            callback = actions.get()
            if callback is None:
                return
            try:
                callback()
            except BaseException as exc:
                errors.append(exc)

    ui = threading.Thread(target=pump, name="test-winforms-ui")
    ui.start()

    def on_ui(callback):
        complete = threading.Event()

        def invoke():
            try:
                callback()
            finally:
                complete.set()

        actions.put(invoke)
        assert complete.wait(2), "UI callback did not finish"

    def request_close(cancel=False):
        def close():
            args = SimpleNamespace(Cancel=cancel)
            closing.fire(form, args)
            if not args.Cancel:
                form.IsDisposed = True
                closed.fire(form, None)

        on_ui(close)

    def flush():
        if cleanup_flush_error:
            raise AssertionError("synthetic flush failure")
        for callback in queued_actions:
            actions.put(callback)
        queued_actions.clear()
        on_ui(lambda: None)

    lifecycle = None
    try:
        with patch("sjtu_learning_assistant.windows_window_lifecycle._windows_action", return_value=lambda fn: fn):
            lifecycle = WindowsWindowLifecycle(window, timeout=timeout)
            # 通过真实同步事件安装本实例执行器。
            window.events.before_show.set()
            yield SimpleNamespace(
                window=window, lifecycle=lifecycle, tasks=tasks, scripts=scripts,
                gui_calls=gui_calls, errors=errors, ui=ui, script_threads=script_threads,
                form=form, closing=closing, closed=closed, state=state, submitted=submitted,
                registered=registered, request_close=request_close, flush=flush,
                other_renderer=other_renderer, queued_actions=queued_actions,
            )
    finally:
        try:
            if lifecycle is not None:
                assert lifecycle.close(), "Registered JS caller did not return at cleanup"
        finally:
            try:
                flush()
            finally:
                # 收回断言或 flush 失败，也必须让非 daemon UI 线程退出。
                actions.put(None)
                ui.join(2)
                assert not ui.is_alive()
                assert not errors


def call_in_thread(callback):
    done = threading.Event()
    outcome = SimpleNamespace(value=None, error=None)

    def call():
        try:
            outcome.value = callback()
        except BaseException as exc:
            outcome.error = exc
        finally:
            done.set()

    thread = threading.Thread(target=call, name="test-js-reply")
    thread.start()
    return thread, done, outcome


def join_call(thread, done, outcome):
    assert done.wait(2), "JS caller did not return"
    thread.join(2)
    assert not thread.is_alive()
    return outcome


def semantic_call(callback):
    # 成功语义由真实 UI 线程执行；不把主机调度时间计入合成脚本期限。
    # 只替换产品模块的 time 绑定，调用收回和夹具清理仍有真实期限。
    with patch.object(lifecycle_module, "time", SimpleNamespace(monotonic=lambda: 0.0)):
        outcome = join_call(*call_in_thread(callback))
        if outcome.error is not None:
            raise outcome.error
        return outcome.value


@pytest.mark.parametrize("value", [None, True, 17, "text", "{broken", {"a": [1, "中文"]}, ["a", 2]])
def test_real_window_json_wrapper_and_run_js_semantics(value):
    with native_window(result=json.dumps(value)) as native:
        assert semantic_call(lambda: native.window.evaluate_js("source()")) == value
        assert semantic_call(lambda: native.window.run_js("plain()")) == json.dumps(value)
        assert all(thread is native.ui for thread in native.script_threads)
        assert native.other_renderer.evaluate_js() == "other-window"
        assert native.lifecycle.active_requests == 0
        assert len(native.tasks) == 2
        assert all(task.reads == 1 for task in native.tasks)


@pytest.mark.parametrize("method,expected", [("evaluate_js", None), ("run_js", "null")])
def test_success_semantics_are_independent_of_delayed_ui_dispatch(method, expected):
    with native_window(result="null", deferred=True, timeout=0.5) as native:
        # 超过夹具原 0.5 秒期限的可控排队，仍必须在真实 UI 线程读一次结果。
        with patch.object(lifecycle_module, "time", SimpleNamespace(monotonic=lambda: 0.0)):
            thread, done, outcome = call_in_thread(lambda: getattr(native.window, method)("source()"))
            assert native.registered.wait(2)
            assert not done.wait(0.6)
            assert not native.scripts
            assert native.lifecycle.active_requests == 1
            native.flush()
            join_call(thread, done, outcome)
            assert outcome.error is None
            assert outcome.value == expected
        assert native.script_threads == [native.ui]
        assert native.lifecycle.active_requests == 0
        assert len(native.tasks) == 1
        assert native.tasks[0].reads == 1


def test_real_window_javascript_exception_is_preserved():
    value = {"pywebviewJavascriptError420": True, "name": "TypeError", "message": "synthetic JS fault"}
    with native_window(result=json.dumps(value)) as native:
        with pytest.raises(JavascriptException) as error:
            native.window.evaluate_js("throw new TypeError()")
        assert error.value.args[0]["name"] == "TypeError"
        assert "pywebviewJavascriptError420" not in error.value.args[0]


def test_real_window_promise_callback_registration_and_resolution_are_preserved():
    with native_window(result="true") as native:
        values = []
        assert native.window.evaluate_js("Promise.resolve({answer:42})", values.append) is True
        script = native.scripts[-1]
        assert "_isPromise(value)" in script
        assert ".then(function evaluate_async" in script
        assert ".catch(function evaluate_async" in script
        callback_id = re.search(r'_asyncCallback\(pywebview.stringify\(result\), "([a-f0-9]+)"', script).group(1)
        js_bridge_call(native.window, "pywebviewAsyncCallback", json.dumps({"answer": 42}), callback_id)
        assert values == [{"answer": 42}]
        assert callback_id not in native.window._callbacks


@pytest.mark.parametrize("mode,error_type", [
    ("fault", WindowsScriptError), ("cancel", WindowsScriptCancelled),
    ("submit-error", WindowsScriptError), ("schedule-error", WindowsScriptError),
    ("result-error", WindowsScriptError),
])
def test_managed_failure_and_cancellation_release_callers_without_failed_result(mode, error_type):
    with native_window(mode=mode) as native:
        with pytest.raises(error_type) as error:
            native.window.evaluate_js("source()")
        assert "synthetic private" not in str(error.value)
        assert native.lifecycle.active_requests == 0
        if mode in {"fault", "cancel"}:
            assert native.tasks[0].reads == 0
        if mode == "fault":
            assert native.tasks[0].observed
        native.state.mode, native.state.result = "success", json.dumps({"recovered": True})
        assert native.window.evaluate_js("source()") == {"recovered": True}


@pytest.mark.parametrize("terminal,error_type", [("fault", WindowsScriptError), ("cancel", WindowsScriptCancelled)])
def test_transition_to_failed_terminal_state_is_checked_before_result_read(terminal, error_type):
    with native_window(mode="transition-" + terminal) as native:
        with pytest.raises(error_type, match="执行失败" if terminal == "fault" else "已取消"):
            native.window.evaluate_js("transitions-during-status-read()")
        assert native.tasks[0].reads == 0
        if terminal == "fault":
            assert native.tasks[0].observed
        assert native.lifecycle.active_requests == 0


@pytest.mark.parametrize("failure", ["close", "flush"])
def test_fixture_cleanup_failure_still_stops_and_joins_ui_thread(failure):
    # 子进程和外层期限保证旧夹具泄漏线程时，红例本身也能结束。
    script = '''
import json
import sys
sys.path.insert(0, sys.argv[1])
from test_windows_window_lifecycle import native_window
failure = sys.argv[2]
observed = None
try:
    with native_window(cleanup_flush_error=failure == "flush") as native:
        real_close = native.lifecycle.close
        if failure == "close":
            native.lifecycle.close = lambda: False
except AssertionError as error:
    observed = str(error)
expected = "Registered JS caller did not return at cleanup" if failure == "close" else "synthetic flush failure"
assert observed == expected, (observed, expected)
assert not native.ui.is_alive(), "UI thread leaked after cleanup assertion"
if failure == "close":
    native.lifecycle.close = real_close
    assert real_close()
print(json.dumps(dict(failure=failure, assertion_preserved=True, ui_stopped=True)))
'''
    result = subprocess.run(
        [sys.executable, "-c", script, str(Path(__file__).resolve().parent), failure],
        capture_output=True, text=True, timeout=5,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"failure": failure, "assertion_preserved": True, "ui_stopped": True}


def test_timeout_is_bounded_and_does_not_disable_open_window():
    with native_window(mode="pending", timeout=0.05) as native:
        started = time.monotonic()
        with pytest.raises(TimeoutError, match="等待超时"):
            native.window.evaluate_js("slow()")
        assert time.monotonic() - started < 1
        assert native.tasks[0].reads == 0
        assert native.lifecycle.active_requests == 0
        native.state.mode, native.state.result = "success", '"next"'
        assert native.window.evaluate_js("next()") == "next"


def test_timeout_before_dispatch_prevents_late_script_submission():
    with native_window(deferred=True, timeout=0.05) as native:
        with pytest.raises(TimeoutError):
            native.window.evaluate_js("slow-ui()")
        native.flush()
        assert not native.scripts
        assert not native.tasks


@pytest.mark.parametrize("deferred", [False, True])
def test_accepted_native_close_releases_inflight_call_and_rejects_late_replies(deferred):
    with native_window(mode="pending", deferred=deferred, timeout=5) as native:
        thread, done, outcome = call_in_thread(lambda: native.window.evaluate_js("inflight()"))
        assert (native.registered if deferred else native.submitted).wait(2)
        assert native.lifecycle.active_requests == 1
        native.request_close()
        join_call(thread, done, outcome)
        assert outcome.error is None
        assert outcome.value is None
        assert native.lifecycle.active_requests == 0
        calls = len(native.gui_calls)
        native.window.events._pywebviewready.clear()
        native.window.events.before_load.clear()
        started = time.monotonic()
        assert native.window.evaluate_js("late reply") is None
        assert native.window.run_js("late raw script") is None
        assert time.monotonic() - started < 0.2
        assert len(native.gui_calls) == calls
        native.flush()
        assert all(task.reads == 0 for task in native.tasks)
        assert len(native.scripts) == (0 if deferred else 1)


def test_cancelled_close_keeps_window_and_inflight_script_usable():
    with native_window(mode="pending", timeout=5) as native:
        # 模拟先于本回调执行的 pywebview 原有退出保护。
        def quit_guard(_sender, args):
            args.Cancel = True

        native.closing.handlers.insert(0, quit_guard)
        thread, done, outcome = call_in_thread(lambda: native.window.evaluate_js("inflight()"))
        assert native.submitted.wait(2)
        native.request_close()
        assert not done.is_set()
        assert not native.form.IsDisposed
        native.state.mode, native.state.result = "success", '"after-cancel"'
        native.tasks[0].complete.set()
        join_call(thread, done, outcome)
        assert outcome.error is None
        assert outcome.value == "after-cancel"
        assert native.window.run_js("still open") == '"after-cancel"'
        native.closing.handlers.remove(quit_guard)
        native.request_close()
        assert native.window.evaluate_js("closed") is None


def test_actual_pywebview_business_thread_reply_after_close_never_reaches_renderer():
    with native_window(result="null") as native:
        entered, release = threading.Event(), threading.Event()
        threads = []

        def business():
            entered.set()
            assert release.wait(2)
            return {"completed": True}

        def create_thread(*args, **kwargs):
            thread = threading.Thread(*args, **kwargs)
            threads.append(thread)
            return thread

        native.window._functions["business"] = business
        with patch("webview.util.Thread", side_effect=create_thread):
            js_bridge_call(native.window, "business", [], "value")
        assert entered.wait(2)
        native.request_close()
        release.set()
        for thread in threads:
            thread.join(2)
            assert not thread.is_alive()
        assert not native.gui_calls
        assert not native.scripts


def test_main_cleanup_drains_registered_callers_and_detaches_only_own_handlers():
    with native_window(mode="pending", timeout=5) as native:
        other = lambda *_args: None
        native.closing += other
        thread, done, outcome = call_in_thread(lambda: native.window.evaluate_js("pending()"))
        assert native.submitted.wait(2)
        assert native.lifecycle.close(timeout=0.5)
        join_call(thread, done, outcome)
        assert outcome.error is None
        assert native.closing.handlers == [other]
        assert not native.closed.handlers
        assert native.window.evaluate_js("after cleanup") is None
        assert native.lifecycle.close()


@pytest.mark.parametrize("method,event_name", [("evaluate_js", "_pywebviewready"), ("run_js", "before_load")])
def test_close_also_cancels_public_api_readiness_wait(method, event_name):
    with native_window(timeout=5) as native:
        getattr(native.window.events, event_name).clear()
        thread, done, outcome = call_in_thread(lambda: getattr(native.window, method)("before-ready()"))
        # 等待本实例登记调用，不用固定睡眠，也不等待其他 pywebview/CLR 线程。
        with native.lifecycle._lock:
            deadline = time.monotonic() + 2
            while not native.lifecycle._public_active:
                remaining = deadline - time.monotonic()
                assert remaining > 0
                native.lifecycle._lock.wait(min(0.05, remaining))
        started = time.monotonic()
        assert native.lifecycle.close(timeout=0.5)
        join_call(thread, done, outcome)
        assert time.monotonic() - started < 0.5
        assert outcome.error is None
        assert not native.gui_calls
        assert not native.scripts


def test_close_reclaims_all_concurrent_requests_for_this_window():
    with native_window(mode="pending", timeout=5) as native:
        callers = [call_in_thread(lambda: native.window.evaluate_js("pending()")) for _ in range(5)]
        with native.lifecycle._lock:
            deadline = time.monotonic() + 2
            while len(native.tasks) < 5:
                remaining = deadline - time.monotonic()
                assert remaining > 0
                native.lifecycle._lock.wait(min(0.05, remaining))
        assert native.lifecycle.active_requests == 5
        native.request_close()
        assert native.lifecycle.close(timeout=0.5)
        for thread, done, outcome in callers:
            join_call(thread, done, outcome)
            assert outcome.error is None
        assert native.lifecycle.active_requests == 0
        assert all(task.reads == 0 for task in native.tasks)


def test_original_public_api_startup_error_classes_are_preserved():
    with native_window() as native:
        native.window.events._pywebviewready.clear()
        with patch("sjtu_learning_assistant.windows_window_lifecycle.time.monotonic", side_effect=[0, 21]):
            with pytest.raises(WebViewException, match="Main window failed to start"):
                native.window.evaluate_js("before-ready()")
        native.window.events._pywebviewready.set()
        native.window.gui = None
        with pytest.raises(WebViewException, match="GUI is not initialized"):
            native.window.evaluate_js("no-gui()")
        assert native.lifecycle.active_requests == 0


def test_no_native_import_until_before_show_and_failed_install_never_uses_unsafe_renderer():
    window = Window("install", "test", None)
    window.events._pywebviewready.set()
    window.gui = SimpleNamespace(renderer="edgechromium", evaluate_js=lambda *_args: pytest.fail("unsafe fallback"))
    with patch("sjtu_learning_assistant.windows_window_lifecycle._windows_action") as action:
        lifecycle = WindowsWindowLifecycle(window)
        action.assert_not_called()
        # 直接调用处理器；正常 pywebview 会记录订阅者异常。
        with pytest.raises(WindowsScriptError):
            lifecycle._install()
        with pytest.raises(WindowsScriptError, match="初始化失败"):
            window.evaluate_js("probe()")
        assert lifecycle.close()


@pytest.mark.parametrize("timeout", [0, -1, 31])
def test_invalid_request_timeout_rejected(timeout):
    with pytest.raises(ValueError):
        WindowsWindowLifecycle(Window("timeout", "test", None), timeout=timeout)
