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
        self.assertEqual(["shown", "host_resolved", "host_core_available", "host_core_ready"],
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
        trace.detach()
        self.assertEqual([], event.handlers)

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
            self.assertIn("synthetic-untouched", page)
            self.assertNotIn("pywebview", page)
            self.assertEqual(["/login", "/login", "/first"], fixture.requests)
        finally:
            fixture.close()


if __name__ == "__main__":
    unittest.main()
