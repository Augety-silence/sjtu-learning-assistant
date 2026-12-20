"""自检报告及本地合成登录页的协议检查；不调用真实校园服务。"""
from __future__ import annotations

import importlib.util
import io
from http.client import HTTPConnection
import json
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("windows_campus_native_test", ROOT / "sjtu_learning_assistant/windows_campus_self_test.py")
native_test = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(native_test)


class CoreEvent:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self

    def __isub__(self, handler):
        self.handlers.remove(handler)
        return self

    def fire(self, args):
        for handler in tuple(self.handlers):
            handler(None, args)


class WindowsCampusSelfTestTests(unittest.TestCase):
    def _business_context_harness(self, *, shared_core=False, close_damages_other=False):
        from sjtu_learning_assistant import campus_web
        cache = SimpleNamespace(account_epoch=lambda: 3)
        host = SimpleNamespace(IsDisposed=False)
        fixture = SimpleNamespace(nonce='synthetic-nonce', url='http://127.0.0.1:12345')
        processes, launches = [], []
        class Core:
            def Equals(self, other): return shared_core or self is other
            def Navigate(self, address): self.path = address.removeprefix(fixture.url)
        class Form:
            def __init__(self, identity):
                self.Handle, self.Visible, self.IsDisposed = identity, False, False
            def Close(self):
                self.Visible = False
                if close_damages_other: processes[1].browser.surface_window.Visible = False
        class Process:
            def __init__(self, site):
                self.returncode = None
                self.browser = SimpleNamespace(context=site, site=site, session_cache=cache, core=Core(),
                    web=SimpleNamespace(IsDisposed=False, CreationProperties=SimpleNamespace(UserDataFolder=site)),
                    host_container=SimpleNamespace(Parent=None), surface_window=Form(len(processes) + 1), draft='', placement='hidden')
            def poll(self): return self.returncode
            def handle(self, command):
                assert command == dict(command='present', site=self.browser.site, mode='window')
                self.browser.surface_window.Visible = True
                self.browser.host_container.Parent = self.browser.surface_window
                self.browser.placement = 'detached'
            def close(self):
                self.returncode = 0
                self.browser.web.IsDisposed = self.browser.surface_window.IsDisposed = True
                self.browser.surface_window.Visible = False
        def launcher(arguments, **kwargs):
            launches.append(arguments)
            process = Process(arguments[arguments.index('--site') + 1])
            processes.append(process)
            return process
        class Service:
            def __init__(self, root, *, launcher, multi_context):
                assert multi_context is True
                self.launcher, self.children = launcher, {}
            def for_site(self, site):
                return self.children.setdefault(site, SimpleNamespace(processes={}, states={}, _read_events=lambda *args: None))
            def close_context(self, site): self.children[site].processes['default'].close()
            def close(self):
                for child in self.children.values(): child.processes['default'].close()
        def evaluate(host, browser, source, diagnostics):
            if '#synthetic-marker' in source:
                return json.dumps(fixture.nonce + ':' + browser.core.path) in source
            if '===' in source:
                return browser.draft == json.loads(source.split('===', 1)[1].strip())
            browser.draft = json.loads(source.split('=', 1)[1])
            return browser.draft
        checks = dict.fromkeys(native_test.CHECK_NAMES, False)
        def finite_wait(predicate, **kwargs):
            if not predicate(): raise RuntimeError('synthetic-condition-failed')
        with patch.object(native_test, '__package__', 'sjtu_learning_assistant'), \
             patch.object(campus_web, 'CampusWebService', Service), \
             patch.object(native_test, '_on_ui', side_effect=lambda host, operation, diagnostics: operation()), \
             patch.object(native_test, '_wait', side_effect=finite_wait), \
             patch.object(native_test, '_wait_native_core'), patch.object(native_test, '_wait_native_session'), \
             patch.object(native_test, '_native_cookies', return_value=[dict(name='SYNTHETIC_MODEL_SELF_TEST', value=fixture.nonce, http_only=True)]), \
             patch.object(native_test, '_business_loopback_guard', return_value=dict(allowed=1, blocked=0)), \
             patch.object(native_test, '_evaluate_main', side_effect=evaluate), patch.object(native_test, '_trace'):
            error = None
            try:
                native_test._exercise_business_contexts(Path('synthetic-root'), host, fixture, checks, launcher, native_test._Diagnostics())
            except RuntimeError as failure:
                error = failure
        return checks, processes, launches, error

    def test_business_context_runner_launches_two_fixed_sites_and_cleans_both(self):
        checks, processes, launches, error = self._business_context_harness()
        self.assertIsNone(error)
        self.assertTrue(all(checks[key] for key in ('business_contexts_created', 'business_windows_independent', 'business_close_isolated')))
        self.assertEqual([['--profile', 'default', '--site', site, '--context', site]
            for site in ('library_seat', 'meeting')], launches)
        self.assertTrue(all(process.poll() == 0 and process.browser.web.IsDisposed for process in processes))

    def test_shared_core_cannot_pass_business_context_check_and_still_cleans_both(self):
        checks, processes, _, error = self._business_context_harness(shared_core=True)
        self.assertIsNotNone(error)
        self.assertFalse(checks['business_contexts_created'])
        self.assertTrue(all(process.poll() == 0 for process in processes))

    def test_closing_first_window_cannot_hide_second_or_pass_close_isolation(self):
        checks, processes, _, error = self._business_context_harness(close_damages_other=True)
        self.assertIsNotNone(error)
        self.assertFalse(checks['business_close_isolated'])
        self.assertTrue(all(process.poll() == 0 for process in processes))

    def test_each_business_check_is_required_for_native_success(self):
        for field in ('business_contexts_created', 'business_windows_independent', 'business_close_isolated'):
            checks = dict.fromkeys(native_test.CHECK_NAMES, True)
            checks[field] = False
            self.assertEqual('failed', native_test._report(checks, 'ok')['result'])

    def test_delayed_shown_does_not_spend_the_core_initialization_budget(self):
        clock = [0.0]
        host = SimpleNamespace(webview=SimpleNamespace(CoreWebView2=None))
        def shown_wait(timeout):
            clock[0] = 9.0
            return True
        window = SimpleNamespace(events=SimpleNamespace(shown=SimpleNamespace(wait=shown_wait)))
        budgets = []
        def wait(predicate, timeout):
            budgets.append(timeout)
            if len(budgets) == 1:
                self.assertTrue(predicate())
                return
            self.assertFalse(predicate())
            self.assertEqual(20.0, timeout)
            clock[0] += 15
            host.webview.CoreWebView2 = object()
            self.assertTrue(predicate())
        with patch.object(native_test.time, 'monotonic', side_effect=lambda: clock[0]), \
             patch.object(native_test, '_native_host', return_value=host), \
             patch.object(native_test, '_on_ui', side_effect=lambda host, operation, diagnostics: operation()), \
             patch.object(native_test, '_wait', side_effect=wait):
            self.assertIs(host, native_test._await_host(window, native_test._Diagnostics(), timeout=20))
        self.assertEqual([11.0, 20.0], budgets)
        self.assertEqual(24.0, clock[0])

    def test_observed_ensure_start_limits_core_wait_without_restarting_initialization(self):
        clock = [0.0]
        host = SimpleNamespace(webview=SimpleNamespace(CoreWebView2=None))
        def shown_wait(timeout):
            clock[0] = 9.0
            return True
        window = SimpleNamespace(events=SimpleNamespace(shown=SimpleNamespace(wait=shown_wait)))
        diagnostics, trace = native_test._Diagnostics(), native_test._HostTrace()
        trace.core_started = 1.0
        budgets = []
        def wait(predicate, timeout):
            budgets.append(timeout)
            if len(budgets) == 1:
                self.assertTrue(predicate())
                return
            self.assertFalse(predicate())
            self.assertEqual(12.0, timeout)
            clock[0] += timeout
            raise TimeoutError('synthetic finite core wait')
        with patch.object(native_test.time, 'monotonic', side_effect=lambda: clock[0]), \
             patch.object(native_test, '_native_host', return_value=host), \
             patch.object(native_test, '_on_ui', side_effect=lambda host, operation, diagnostics: operation()), \
             patch.object(native_test, '_wait', side_effect=wait), patch.object(sys, 'stdout', io.StringIO()), \
             self.assertRaises(TimeoutError):
            native_test._await_host(window, diagnostics, timeout=20, trace=trace)
        self.assertEqual('host_core', diagnostics.stage)
        self.assertEqual(21.0, clock[0])
        self.assertEqual(21.0, trace.await_deadline)

    def test_native_core_and_session_wait_use_their_production_phase_start(self):
        host = object()
        browser = SimpleNamespace(_core_initialization_started=2.0, _session_restore_started=8.0,
            core=None, session_ready=False, stopping=False, clearing=False, phase='opening', session_pending=[])
        budgets = []
        def wait(predicate, timeout):
            budgets.append(timeout)
            self.assertFalse(predicate())
            if len(budgets) == 1:browser.core = object()
            else:browser.session_ready = True
            self.assertTrue(predicate())
        with patch.object(native_test.time, 'monotonic', return_value=10.0), \
             patch.object(native_test, '_on_ui', side_effect=lambda host, operation, diagnostics: operation()), \
             patch.object(native_test, '_wait', side_effect=wait), patch.object(native_test, '_trace'):
            native_test._wait_native_core(host, browser, native_test._Diagnostics())
            native_test._wait_native_session(host, browser, native_test._Diagnostics())
        self.assertEqual([12.0, 10.0], budgets)

    def test_preclose_core_failure_stops_host_wait_before_timeout(self):
        event = CoreEvent()
        host = SimpleNamespace(webview=SimpleNamespace(CoreWebView2=None, CoreWebView2InitializationCompleted=event))
        shown = threading.Event()
        shown.set()
        window = SimpleNamespace(events=SimpleNamespace(shown=shown))
        diagnostics = native_test._Diagnostics()
        trace = native_test._HostTrace()
        trace.snapshot_once = lambda *_: None
        original_observe = trace.observe
        def observe(host, diagnostics):
            original_observe(host, diagnostics)
            event.fire(SimpleNamespace(IsSuccess=False, InitializationException=RuntimeError('synthetic-private-text')))
        trace.observe = observe
        with patch.object(native_test, '_native_host', return_value=host), \
             patch.object(native_test, '_on_ui', side_effect=lambda host, operation, diagnostics: operation()), \
             patch.object(sys, 'stdout', io.StringIO()) as output:
            with self.assertRaises(RuntimeError):
                native_test._await_host(window, diagnostics, timeout=1, trace=trace)
        self.assertTrue(trace.core_initialization_failed)
        self.assertEqual('host_core', diagnostics.stage)
        self.assertNotIn('synthetic-private-text', output.getvalue())

    def test_postclose_abort_does_not_become_preclose_core_failure(self):
        event = CoreEvent()
        host = SimpleNamespace(webview=SimpleNamespace(CoreWebView2=None, CoreWebView2InitializationCompleted=event))
        diagnostics = native_test._Diagnostics()
        trace = native_test._HostTrace()
        trace.observe(host, diagnostics)
        diagnostics.mark('host_core')
        diagnostics.failed(TimeoutError('synthetic-private-text'))
        trace.after_close = True
        with patch.object(sys, 'stdout', io.StringIO()) as output:
            event.fire(SimpleNamespace(IsSuccess=False, InitializationException=RuntimeError('synthetic-private-text')))
        self.assertFalse(trace.core_initialization_failed)
        self.assertEqual('host_core', diagnostics.failure_stage)
        self.assertEqual('TimeoutError', diagnostics.error_type)
        self.assertNotIn('synthetic-private-text', output.getvalue())

    def test_initial_snapshot_excludes_private_text_and_limits_counters(self):
        browser=SimpleNamespace(core=object(),session_ready=True,stopping=False,clearing=False,
            phase='loaded',session_pending=[{}]*40,url='https://private.invalid/?token=private-cookie')
        output=io.StringIO()
        with patch.object(sys,'stdout',output):
            native_test._initial_trace('navigation_failed',browser,time.monotonic(),
                SimpleNamespace(requests=['/login','/first']),dict(allowed=20000,blocked=0),
                dict(seen=True,success=False,error='private-cookie'))
        value=json.loads(output.getvalue())
        self.assertEqual(32,value['pending_count'])
        self.assertEqual(10000,value['request_allowed'])
        self.assertEqual('unknown',value['web_error'])
        self.assertTrue(value['first_requested'])
        self.assertNotIn('private',output.getvalue())

    def test_session_ready_is_required_before_first_navigation_budget_starts(self):
        browser=SimpleNamespace(core=None,session_ready=False,stopping=False,clearing=False,
            phase='opening',session_pending=[])
        def wait(predicate, timeout):
            self.assertGreater(timeout, 11)
            self.assertLessEqual(timeout, 12)
            self.assertFalse(predicate())
            browser.core=object()
            self.assertFalse(predicate())
            browser.session_ready=True
            self.assertTrue(predicate())
        with patch.object(native_test,'_on_ui',side_effect=lambda host,operation,diagnostics:operation()), \
             patch.object(native_test,'_wait',side_effect=wait),patch.object(native_test,'_trace') as trace:
            native_test._wait_native_session(object(),browser,native_test._Diagnostics())
        self.assertEqual(['session_wait','session_ready'],[call.args[0]['step'] for call in trace.call_args_list])

    def test_failed_session_is_not_waited_or_retried_as_a_navigation(self):
        browser=SimpleNamespace(core=object(),session_ready=False,stopping=True,clearing=False,
            phase='failed',session_pending=[])
        with patch.object(native_test,'_on_ui',side_effect=lambda host,operation,diagnostics:operation()), \
             patch.object(native_test,'_trace') as trace,self.assertRaises(RuntimeError):
            native_test._wait_native_session(object(),browser,native_test._Diagnostics())
        self.assertEqual(['session_wait','session_failed'],[call.args[0]['step'] for call in trace.call_args_list])

    def test_windowed_trace_uses_inherited_stdout_when_python_stream_is_missing(self):
        with patch.object(sys,'stdout',None),patch.object(native_test.os,'write') as write:
            native_test._trace(dict(type='windows_campus_initial_check',step='core_ready'))
        self.assertEqual(1,write.call_args.args[0])
        self.assertEqual('core_ready',json.loads(write.call_args.args[1])['step'])

    def test_diagnostic_stream_failure_cannot_fail_the_native_checks(self):
        from unittest.mock import Mock
        stream=SimpleNamespace(write=Mock(side_effect=OSError('synthetic-closed-pipe')),flush=Mock())
        with patch.object(sys,'stdout',stream),patch.object(native_test.os,'write',side_effect=OSError()), \
             patch.object(sys,'platform','linux'):
            native_test._trace(dict(type='windows_campus_initial_check',step='core_ready'))

    def test_first_failure_reason_survives_host_close_and_cleanup(self):
        value={'reason':'timeout'}
        native_test._retain_failure(value,'shutdown_failed')
        native_test._retain_failure(value,'native_startup_failed')
        self.assertEqual('timeout',value['reason'])
        value={'reason':'ok'}
        native_test._retain_failure(value,'shutdown_failed')
        native_test._retain_failure(value,'native_startup_failed')
        self.assertEqual('shutdown_failed',value['reason'])

    def test_surface_trace_is_fixed_and_contains_no_page_cookie_or_draft(self):
        browser=SimpleNamespace(surface_window=SimpleNamespace(IsDisposed=False,Visible=True),
            placement='detached',surface_mode='window',_popups=[{'ready':False} for _ in range(6)],
            url='https://private.invalid/?token=private-cookie',draft='private-draft')
        output=io.StringIO()
        with patch.object(sys,'stdout',output):
            native_test._surface_trace('user_popup_ready',browser)
        value=json.loads(output.getvalue())
        self.assertEqual('user_popup_ready',value['step'])
        self.assertEqual(4,value['popup_count'])
        self.assertFalse(value['popup_ready'])
        self.assertTrue(value['window_visible'])
        self.assertNotIn('private',output.getvalue())
        with self.assertRaises(ValueError): native_test._surface_trace('private-page',browser)

    def test_trusted_popup_click_uses_native_input_press_and_release(self):
        calls=[]
        def cdp(method,arguments,completed):
            calls.append((method,arguments))
            completed({},None)
        browser=SimpleNamespace(_cdp=cdp)
        with patch.object(native_test,'_evaluate_main',return_value={'x':120.5,'y':40.5}), \
             patch.object(native_test,'_on_ui',side_effect=lambda host,operation,diagnostics:operation()):
            native_test._trusted_popup_click(object(),browser)
        self.assertEqual(['mousePressed','mouseReleased'],[call[1]['type'] for call in calls])
        self.assertTrue(all(method=='Input.dispatchMouseEvent' and args['button']=='left'
            and args['x']==120.5 and args['y']==40.5 for method,args in calls))

    def test_trusted_popup_input_error_is_finite_and_does_not_send_release(self):
        calls=[]
        def cdp(method,arguments,completed):
            calls.append(method)
            completed(None,RuntimeError('synthetic-native-input-error'))
        with patch.object(native_test,'_evaluate_main',return_value={'x':10,'y':10}), \
             patch.object(native_test,'_on_ui',side_effect=lambda host,operation,diagnostics:operation()), \
             self.assertRaises(TimeoutError):
            native_test._trusted_popup_click(object(),SimpleNamespace(_cdp=cdp))
        self.assertEqual(['Input.dispatchMouseEvent'],calls)

    def test_non_windows_writes_failure_instead_of_claiming_native_success(self):
        with tempfile.TemporaryDirectory() as name:
            output = Path(name) / "result.json"
            with patch.object(sys, "platform", "darwin"):
                self.assertEqual(2, native_test.run_self_test(output))
            report = json.loads(output.read_text())
        self.assertEqual("failed", report["result"])
        self.assertEqual("unsupported_platform", report["reason"])
        self.assertEqual(set(native_test.CHECK_NAMES), set(report["checks"]))
        self.assertTrue(all(value is False for value in report["checks"].values()))

    def test_existing_report_cannot_be_overwritten(self):
        with tempfile.TemporaryDirectory() as name:
            output = Path(name) / "result.json"
            output.write_text("previous evidence")
            self.assertEqual(2, native_test.run_self_test(output))
            self.assertEqual("previous evidence", output.read_text())

    def test_report_contains_only_boolean_checks_and_no_private_payload(self):
        checks = dict.fromkeys(native_test.CHECK_NAMES, True)
        report = native_test._report(checks, "ok")
        self.assertEqual("passed", report["result"])
        self.assertEqual({"schema_version", "result", "reason", "renderer", "synthetic_only", "checks", "diagnostics"}, set(report))
        checks["private_cookie_roundtrip"] = False
        self.assertEqual("failed", native_test._report(checks, "ok")["result"])

    def test_worker_waits_for_delayed_shown_host_and_main_core(self):
        shown = threading.Event()
        host = SimpleNamespace(webview=SimpleNamespace(CoreWebView2=None))
        window = SimpleNamespace(events=SimpleNamespace(shown=shown))
        diagnostics = native_test._Diagnostics()
        present = threading.Event()

        def arrive():
            time.sleep(0.02)
            shown.set()
            time.sleep(0.02)
            present.set()
            time.sleep(0.02)
            host.webview.CoreWebView2 = object()

        def resolve(window):
            if not present.is_set():
                raise RuntimeError("host not ready")
            return host

        thread = threading.Thread(target=arrive)
        thread.start()
        with patch.object(native_test, "_native_host", side_effect=resolve), patch.object(native_test, "_on_ui", side_effect=lambda host, operation, diagnostics: operation()):
            self.assertIs(host, native_test._await_host(window, diagnostics, timeout=1))
        thread.join()
        self.assertEqual("host_ready", diagnostics.stage)
        self.assertTrue(diagnostics.host_resolved)

    def test_missing_shown_fails_with_finite_wait_and_no_host_access(self):
        window = SimpleNamespace(events=SimpleNamespace(shown=threading.Event()))
        diagnostics = native_test._Diagnostics()
        with patch.object(native_test, "_native_host") as resolve, self.assertRaises(TimeoutError):
            native_test._await_host(window, diagnostics, timeout=0.01)
        resolve.assert_not_called()
        self.assertEqual("shown_wait", diagnostics.stage)

    def test_ui_uses_begin_invoke_and_fails_if_callback_never_runs(self):
        host = SimpleNamespace(InvokeRequired=True, BeginInvoke=lambda callback: None)
        diagnostics = native_test._Diagnostics()
        with patch.dict(sys.modules, {"System": SimpleNamespace(Action=lambda callback: callback)}), self.assertRaises(TimeoutError):
            native_test._on_ui(host, lambda: True, diagnostics, timeout=0.01)
        self.assertEqual(1, diagnostics.ui_requested)
        self.assertEqual(0, diagnostics.ui_completed)

    def test_first_failure_stage_survives_shutdown_without_exception_text(self):
        diagnostics = native_test._Diagnostics()
        diagnostics.mark("host_core")
        diagnostics.failed(TimeoutError("private-cookie value"))
        diagnostics.mark("cleanup")
        diagnostics.failed(RuntimeError("another private value"))
        value = diagnostics.snapshot()
        self.assertEqual("host_core", value["failure_stage"])
        self.assertEqual("TimeoutError", value["error_type"])
        self.assertNotIn("private", json.dumps(value))

    def test_host_trace_records_known_hresult_without_exception_text_or_report_changes(self):
        class PrivateException:
            HResult = -2147467260

            def GetType(self):
                return SimpleNamespace(Name="COMException")

            def __str__(self):
                raise AssertionError("exception text must not be read")

        diagnostics = native_test._Diagnostics()
        diagnostics.mark("host_core")
        before = diagnostics.snapshot()
        output = io.StringIO()
        trace = native_test._HostTrace()
        with patch.object(sys, "stdout", output):
            trace.emit("host_core_completed", diagnostics, success=False, error=PrivateException())
        value = json.loads(output.getvalue())
        self.assertEqual("COMException", value["error_type"])
        self.assertEqual(0x80004004, value["hresult"])
        self.assertIs(False, value["success"])
        self.assertEqual("host_core", value["phase"])
        self.assertEqual(before, diagnostics.snapshot())
        self.assertNotIn("PrivateException", output.getvalue())

    def test_host_trace_filters_unknown_exception_name_hresult_and_phase(self):
        private = SimpleNamespace(GetType=lambda: SimpleNamespace(Name="private_cookie_exception"),
                                  HResult=0x12345678)
        diagnostics = native_test._Diagnostics()
        diagnostics.stage = "private_path"
        output = io.StringIO()
        with patch.object(sys, "stdout", output):
            native_test._HostTrace().emit("host_core_completed", diagnostics, success=False, error=private)
        value = json.loads(output.getvalue())
        self.assertEqual("unknown", value["error_type"])
        self.assertIsNone(value["hresult"])
        self.assertEqual("not_started", value["phase"])
        self.assertNotIn("private", output.getvalue())

    def test_host_trace_relative_time_is_bounded_and_unknown_stage_is_not_emitted(self):
        output = io.StringIO()
        with patch.object(native_test.time, "monotonic", side_effect=[100, 100.123, 90, 1000]), \
             patch.object(sys, "stdout", output):
            trace = native_test._HostTrace()
            diagnostics = native_test._Diagnostics()
            trace.emit("shown", diagnostics)
            trace.emit("host_resolved", diagnostics)
            trace.emit("host_core_ready", diagnostics)
            trace.emit("private_cookie_stage", diagnostics)
        self.assertEqual([123, 0, 75000], [json.loads(line)["elapsed_ms"] for line in output.getvalue().splitlines()])

    def test_existing_core_needs_no_initialization_event_subscription(self):
        shown = threading.Event()
        shown.set()
        host = SimpleNamespace(webview=SimpleNamespace(CoreWebView2=object()))
        window = SimpleNamespace(events=SimpleNamespace(shown=shown))
        output = io.StringIO()
        diagnostics = native_test._Diagnostics()
        trace = native_test._HostTrace()
        with patch.object(native_test, "_native_host", return_value=host), \
             patch.object(native_test, "_on_ui", side_effect=lambda host, operation, diagnostics: operation()), \
             patch.object(sys, "stdout", output):
            self.assertIs(host, native_test._await_host(window, diagnostics, timeout=0.1, trace=trace))
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(["await_started", "shown", "host_resolved", "core_await_started", "host_core_available", "host_core_ready"],
                         [value["stage"] for value in events])
        self.assertTrue(all(value["success"] is True for value in events))
        self.assertIsNone(trace.handler)

    def test_close_aborted_core_event_is_distinguished_from_waiting_and_detached(self):
        event = CoreEvent()
        control = SimpleNamespace(CoreWebView2=None, CoreWebView2InitializationCompleted=event)
        exception = SimpleNamespace(GetType=lambda: SimpleNamespace(Name="COMException"), HResult=-2147467260)
        host = SimpleNamespace(webview=control,
            Close=lambda: event.fire(SimpleNamespace(IsSuccess=False, InitializationException=exception)))
        diagnostics = native_test._Diagnostics()
        diagnostics.mark("host_core")
        trace = native_test._HostTrace()
        trace.observe(host, diagnostics)
        self.assertEqual(1, len(event.handlers))
        output = io.StringIO()
        with patch.object(native_test, "_on_ui", side_effect=lambda host, operation, diagnostics: operation()), \
             patch.object(sys, "stdout", output):
            native_test._close_host(host, diagnostics, trace)
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(["host_close", "host_core_completed"], [value["stage"] for value in events])
        self.assertTrue(all(value["phase"] == "host_close" for value in events))
        self.assertIs(False, events[1]["success"])
        self.assertEqual(0x80004004, events[1]["hresult"])
        self.assertTrue(all(value["after_close"] is True for value in events))
        trace.detach()
        self.assertEqual([], event.handlers)

    def test_await_trace_uses_its_own_origin_and_preserves_schema_two(self):
        diagnostics = native_test._Diagnostics()
        diagnostics.mark("shown_wait")
        output = io.StringIO()
        with patch.object(native_test.time, "monotonic", side_effect=[100, 106, 107]), patch.object(sys, "stdout", output):
            trace = native_test._HostTrace()
            trace.begin_await(diagnostics, 104, 124)
            trace.emit("shown", diagnostics)
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([6000, 7000], [event["elapsed_ms"] for event in events])
        self.assertEqual([2000, 3000], [event["await_elapsed_ms"] for event in events])
        self.assertEqual([18000, 17000], [event["remaining_ms"] for event in events])
        report = native_test._report(dict.fromkeys(native_test.CHECK_NAMES, False), "timeout", diagnostics)
        self.assertEqual(2, report["schema_version"])
        self.assertNotIn("await_elapsed_ms", report["diagnostics"])

    def test_before_show_subscribes_on_host_and_records_only_profile_booleans(self):
        event = CoreEvent()
        with tempfile.TemporaryDirectory(prefix="synthetic-private-profile-") as directory:
            profile = Path(directory)
            control = SimpleNamespace(CoreWebView2=None, CoreWebView2InitializationCompleted=event,
                IsHandleCreated=True, IsDisposed=False, CreationProperties=SimpleNamespace(UserDataFolder=str(profile)))
            host = SimpleNamespace(webview=control, IsHandleCreated=True, IsDisposed=False, InvokeRequired=False)
            diagnostics = native_test._Diagnostics()
            trace = native_test._HostTrace()
            output = io.StringIO()
            state = SimpleNamespace(_state={"storage_path": str(profile), "private_mode": False})
            with patch.dict(sys.modules, {"webview": state}), patch.object(native_test, "_native_host", return_value=host), \
                 patch.object(sys, "stdout", output):
                trace.before_show(object(), diagnostics, profile)
            events = [json.loads(line) for line in output.getvalue().splitlines()]
            details = next(value for value in events if value["stage"] == "host_profile")
            self.assertTrue(details["profile_matches"])
            self.assertTrue(details["profile_exists"])
            self.assertTrue(details["profile_access_writable"])
            self.assertTrue(details["private_mode_disabled"])
            self.assertEqual(1, len(event.handlers))
            self.assertIs(False, events[-1]["trace_available"])
            self.assertNotIn(directory, output.getvalue())
            trace.detach()

    def test_single_callback_probe_preserves_one_original_ensure_call_and_restores_trace(self):
        calls = []
        class Browser:
            def __init__(self):
                self.webview = SimpleNamespace(EnsureCoreWebView2Async=lambda value: calls.append(value))
            def setup_webview2_environment(self):
                def _callback(task):
                    self.webview.EnsureCoreWebView2Async(task.Result)
                return _callback
        browser = Browser()
        diagnostics = native_test._Diagnostics()
        output = io.StringIO()
        previous = sys.gettrace()
        try:
            sys.settrace(None)
            with patch.object(sys, "stdout", output):
                trace = native_test._HostTrace()
                trace.install_callback_observer(SimpleNamespace(browser=browser), diagnostics)
                callback = browser.setup_webview2_environment()
                callback(SimpleNamespace(Result="synthetic-env", IsCompleted=True, IsFaulted=False, IsCanceled=False))
            self.assertIsNone(sys.gettrace())
        finally:
            sys.settrace(previous)
        self.assertEqual(["synthetic-env"], calls)
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(["callback_observer", "environment_callback", "host_core_call_site", "host_core_call_returned"],
                         [value["stage"] for value in events])
        self.assertIs(True, events[1]["task_completed"])
        self.assertIs(False, events[1]["task_faulted"])
        self.assertNotIn("synthetic-env", output.getvalue())

    def test_callback_result_failure_is_distinguished_from_an_ensure_call(self):
        calls = []
        class PrivateError(RuntimeError):
            HResult = 0x80004004
            def __str__(self):
                raise AssertionError("private exception text must not be read")
        class FailedTask:
            IsCompleted, IsFaulted, IsCanceled = True, True, False
            @property
            def Result(self):
                raise PrivateError("private-cookie")
        class Browser:
            webview = SimpleNamespace(EnsureCoreWebView2Async=lambda value: calls.append(value))
            def setup_webview2_environment(self):
                def _callback(task):
                    self.webview.EnsureCoreWebView2Async(task.Result)
                return _callback
        previous = sys.gettrace()
        output = io.StringIO()
        try:
            sys.settrace(None)
            with patch.object(sys, "stdout", output):
                trace = native_test._HostTrace()
                browser = Browser()
                trace.install_callback_observer(SimpleNamespace(browser=browser), native_test._Diagnostics())
                with self.assertRaises(PrivateError):
                    browser.setup_webview2_environment()(FailedTask())
            self.assertIsNone(sys.gettrace())
        finally:
            sys.settrace(previous)
        self.assertEqual([], calls)
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertIs(True, events[1]["task_faulted"])
        self.assertEqual("host_core_call_failed", events[-1]["stage"])
        self.assertEqual(0x80004004, events[-1]["hresult"])
        self.assertNotIn("private-cookie", output.getvalue())

    def test_observer_skips_unknown_code_and_existing_debugger_without_replacing_native(self):
        diagnostics = native_test._Diagnostics()
        output = io.StringIO()
        with patch.object(sys, "stdout", output), patch.object(sys, "settrace") as settrace:
            native_test._HostTrace().install_callback_observer(SimpleNamespace(browser=object()), diagnostics)
        settrace.assert_not_called()
        self.assertIs(False, json.loads(output.getvalue())["trace_available"])
        class Browser:
            def setup_webview2_environment(self):
                def _callback(task):
                    self.webview.EnsureCoreWebView2Async(task.Result)
                return _callback
        output = io.StringIO()
        sentinel = object()
        with patch.object(sys, "stdout", output), patch.object(sys, "gettrace", return_value=sentinel), \
             patch.object(sys, "settrace") as settrace:
            native_test._HostTrace().install_callback_observer(SimpleNamespace(browser=Browser()), diagnostics)
        settrace.assert_not_called()
        self.assertIs(False, json.loads(output.getvalue())["trace_available"])

    def test_frozen_missing_stdout_and_diagnostic_failure_do_not_change_continuation(self):
        calls = []
        class Browser:
            webview = SimpleNamespace(EnsureCoreWebView2Async=lambda value: calls.append(value))
            def setup_webview2_environment(self):
                def _callback(task):
                    self.webview.EnsureCoreWebView2Async(task.Result)
                return _callback
        previous = sys.gettrace()
        try:
            sys.settrace(None)
            trace = native_test._HostTrace()
            browser = Browser()
            with patch.object(sys, "stdout", None):
                trace.install_callback_observer(SimpleNamespace(browser=browser), native_test._Diagnostics())
                browser.setup_webview2_environment()(SimpleNamespace(Result="first", IsCompleted=True, IsFaulted=False, IsCanceled=False))
            self.assertIsNone(sys.gettrace())
            trace = native_test._HostTrace()
            trace.install_callback_observer(SimpleNamespace(browser=browser), native_test._Diagnostics())
            with patch.object(trace, "emit", side_effect=RuntimeError("synthetic diagnostic failure")):
                browser.setup_webview2_environment()(SimpleNamespace(Result="second", IsCompleted=True, IsFaulted=False, IsCanceled=False))
            trace.restore_callback_observer()
            self.assertIsNone(sys.gettrace())
        finally:
            sys.settrace(previous)
        self.assertEqual(["first", "second"], calls)

    def test_trace_output_or_subscription_failure_does_not_change_host_behavior(self):
        class BrokenOutput:
            def write(self, text):
                raise OSError("synthetic stdout closed")

        trace = native_test._HostTrace()
        diagnostics = native_test._Diagnostics()
        with patch.object(sys, "stdout", BrokenOutput()):
            trace.emit("shown", diagnostics)
        trace.observe(SimpleNamespace(webview=SimpleNamespace(CoreWebView2=None)), diagnostics)
        trace.detach()
        self.assertEqual("not_started", diagnostics.stage)

    def test_limited_shown_and_before_close_snapshots_are_boolean_and_precede_close(self):
        diagnostics = native_test._Diagnostics()
        trace = native_test._HostTrace()
        trace.expected_profile = Path('/private-account')
        calls = []
        trace.snapshot_host = lambda host, state, profile: calls.append((state.stage, trace.after_close, profile))
        host = SimpleNamespace(Close=lambda: calls.append(('closed', trace.after_close)))
        diagnostics.mark('host_core')
        trace.snapshot_once('shown', host, diagnostics)
        trace.snapshot_once('shown', host, diagnostics)
        with patch.object(native_test, '_on_ui', side_effect=lambda host, operation, diagnostics: operation()), \
             patch.object(sys, 'stdout', io.StringIO()):
            native_test._close_host(host, diagnostics, trace)
        self.assertEqual([('host_core', False, trace.expected_profile),
                          ('host_close', False, trace.expected_profile), ('closed', True)], calls)
        self.assertEqual({'shown', 'before_close'}, trace.snapshot_phases)
        self.assertNotIn('snapshot_phases', diagnostics.snapshot())

    def test_fixture_performs_real_http_redirect_and_http_only_cookie(self):
        fixture = native_test._Fixture("synthetic-only-nonce")
        fixture.start()
        try:
            connection = HTTPConnection("127.0.0.1", fixture.server.server_port, timeout=3)
            connection.request("GET", "/login")
            initial = connection.getresponse()
            self.assertEqual(302, initial.status)
            self.assertIn("HttpOnly", initial.getheader("Set-Cookie"))
            self.assertIn("synthetic-only-nonce", initial.getheader("Set-Cookie"))
            initial.read()
            connection.close()
            with urlopen(fixture.url + "/login", timeout=3) as response:
                self.assertEqual(fixture.url + "/first", response.url)
                page = response.read().decode("utf-8")
            self.assertIn("synthetic-only-nonce:/first", page)
            self.assertIn("<script>window.open('/second','synthetic-script-popup');",page)
            self.assertIn("window.__syntheticPopupAttempted=true;",page)
            self.assertIn('id=synthetic-popup href=/second target=_blank',page)
            self.assertIn("synthetic-untouched", page)
            self.assertNotIn("pywebview", page)
            self.assertEqual(["/login", "/login", "/first"], fixture.requests)
        finally:
            fixture.close()


if __name__ == "__main__":
    unittest.main()
