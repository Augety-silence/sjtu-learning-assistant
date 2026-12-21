"""Secondary profile readiness and isolation use synthetic browsers only."""
from __future__ import annotations

import importlib.util
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


native_test = load_module("windows_profile_native_test", "sjtu_learning_assistant/windows_campus_self_test.py")
gate = load_module("windows_profile_bundle_gate", "scripts/verify_windows_campus_bundle.py")


class MountReached(Exception):
    """Stop after the profile check, before unrelated native surface checks."""


class Event:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self

    def fire(self):
        for handler in self.handlers:
            handler(None, SimpleNamespace(IsSuccess=True, WebErrorStatus="Unknown"))


class WindowsProfileReadinessTests(unittest.TestCase):
    def exercise_profile(self, *, core_ready=False, session_ready=False,
                         failure=None, cookie_value=None):
        from sjtu_learning_assistant import campus_web, campus_web_native_host

        fixture = SimpleNamespace(nonce="synthetic-nonce", url="http://127.0.0.1:12345",
                                  server=SimpleNamespace(server_port=12345), requests=[])
        rows = [dict(name=name, value=fixture.nonce, http_only=True) for name in
                ("synthetic_http_only", "SYNTHETIC_MODEL_SELF_TEST", "SYNTHETIC_TRANSCRIPTION_SELF_TEST")]
        reads, wait_states = [], []

        class Core:
            Settings = SimpleNamespace(IsWebMessageEnabled=False, AreHostObjectsAllowed=False)
            WebResourceRequested = Event()
            CookieManager = SimpleNamespace(CreateCookie=lambda *args: SimpleNamespace(),
                                            AddOrUpdateCookie=lambda cookie: None)

            def AddWebResourceRequestedFilter(self, *args):
                pass

        def browser(primary):
            core = Core()
            return SimpleNamespace(core=core if primary or core_ready else None,
                web=SimpleNamespace(CoreWebView2=core, NavigationCompleted=Event()),
                session_ready=primary or session_ready, phase="opening", stopping=False,
                clearing=False, session_pending=[], _popups=[], surface_window=None)

        primary, secondary = browser(True), browser(False)
        if failure == "core_failed":
            secondary.phase = "failed"
        if failure == "session_failed":
            secondary.core = secondary.web.CoreWebView2
            secondary.phase = "blocked"

        def read_secondary(*, timeout):
            reads.append((secondary.core is not None, secondary.session_ready, timeout))
            self.assertIsNotNone(secondary.core, "secondary cookie read preceded its own core")
            self.assertTrue(secondary.session_ready, "secondary cookie read preceded its own session")
            if failure in {"cookie_failed", "cookie_timeout", "cookie_unknown"}:
                errors = {"cookie_failed": RuntimeError, "cookie_timeout": TimeoutError,
                          "cookie_unknown": LookupError}
                raise errors[failure]("synthetic-private-error")
            return [] if cookie_value is None else [dict(value=cookie_value)]

        secondary.live_cookie_rows = read_secondary
        primary.live_cookie_rows = lambda **kwargs: rows
        processes = [SimpleNamespace(browser=item, poll=lambda: None) for item in (primary, secondary)]

        class Service:
            supported = True

            def __init__(self, root, *, launcher):
                self.processes, self.states = {}, {}
                self.launcher = lambda *args, **kwargs: processes[len(self.processes)]

            def _read_events(self, *args):
                pass

            def navigate(self, *args):
                fixture.requests.extend(("/login", "/first"))
                primary.web.NavigationCompleted.fire()

            def status(self):
                return dict(states=[dict(phase="loaded")])

            def school_model_cookie_snapshot(self):
                return rows

            def transcription_cookie_snapshot(self):
                return rows

            def close(self):
                self.processes.clear()

        def wait(predicate, timeout=10.0):
            if predicate():
                return
            wait_states.append((secondary.core is not None, secondary.session_ready))
            if failure == "core_timeout" or (failure == "session_timeout" and secondary.core is not None):
                raise TimeoutError("synthetic-private-timeout")
            if secondary.core is None:
                secondary.core = secondary.web.CoreWebView2
            else:
                secondary.session_ready = True
            self.assertTrue(predicate(), "synthetic phase did not become ready")

        diagnostics = native_test._Diagnostics()
        original_mark = diagnostics.mark

        def mark(stage):
            original_mark(stage)
            if stage == "mount":
                raise MountReached()

        diagnostics.mark = mark
        checks = dict.fromkeys(native_test.CHECK_NAMES, False)
        modules = {"Microsoft.Web.WebView2.Core": SimpleNamespace(
            CoreWebView2WebResourceContext=SimpleNamespace(All=0)),
            "System.Windows.Forms": SimpleNamespace(Application=SimpleNamespace(OpenForms=SimpleNamespace(Count=1)))}
        with patch.dict(sys.modules, modules), \
             patch.object(native_test, "__package__", "sjtu_learning_assistant"), \
             patch.object(campus_web, "CampusWebService", Service), \
             patch.object(campus_web_native_host, "native_launcher", return_value=object()), \
             patch.object(native_test, "_on_ui", side_effect=lambda host, operation, diagnostics: operation()), \
             patch.object(native_test, "_wait", side_effect=wait), \
             patch.object(native_test, "_native_cookies", return_value=rows), \
             patch.object(native_test, "_evaluate_main", return_value=True), \
             patch.object(native_test, "_surface_trace"), \
             patch.object(native_test.threading, "Thread", return_value=SimpleNamespace(start=lambda: None)), \
             patch.object(native_test, "_trace") as trace:
            error = None
            try:
                native_test._exercise(Path("synthetic-root"), object(), fixture, checks, object(), diagnostics)
            except Exception as caught:
                error = caught
        return checks, reads, wait_states, error, diagnostics, [call.args[0] for call in trace.call_args_list]

    def test_secondary_raw_webview_core_is_not_its_own_core_or_session_readiness(self):
        checks, reads, states, error, _, trace = self.exercise_profile()
        self.assertIsInstance(error, MountReached)
        self.assertTrue(checks["profile_isolation"])
        self.assertEqual([(False, False), (True, False)], states)
        self.assertEqual([(True, True, 5.0)], reads)
        self.assertEqual(["secondary_core_wait", "secondary_core_ready", "secondary_session_wait",
                          "secondary_session_ready", "secondary_cookie_read", "secondary_cookie_complete"],
                         [row["step"] for row in trace if row["step"].startswith("secondary_")])

    def test_secondary_ready_core_still_waits_for_its_own_session(self):
        checks, reads, states, error, _, _ = self.exercise_profile(core_ready=True)
        self.assertIsInstance(error, MountReached)
        self.assertTrue(checks["profile_isolation"])
        self.assertEqual([(True, False)], states)
        self.assertEqual([(True, True, 5.0)], reads)

    def test_failed_or_timed_out_secondary_never_reads_cookies(self):
        for failure, expected in (("core_failed", RuntimeError), ("session_failed", RuntimeError),
                                  ("core_timeout", TimeoutError), ("session_timeout", TimeoutError)):
            with self.subTest(failure=failure):
                checks, reads, _, error, diagnostics, _ = self.exercise_profile(failure=failure)
                self.assertIsInstance(error, expected)
                self.assertEqual([], reads)
                self.assertFalse(checks["profile_isolation"])
                self.assertEqual("profile_isolation", diagnostics.failure_stage)

    def test_cookie_errors_remain_failures_and_do_not_emit_completion(self):
        for failure, expected in (("cookie_failed", RuntimeError), ("cookie_timeout", TimeoutError),
                                  ("cookie_unknown", LookupError)):
            with self.subTest(failure=failure):
                checks, reads, _, error, diagnostics, trace = self.exercise_profile(
                    core_ready=True, session_ready=True, failure=failure)
                self.assertIsInstance(error, expected)
                self.assertEqual([(True, True, 5.0)], reads)
                self.assertFalse(checks["profile_isolation"])
                self.assertEqual("profile_isolation", diagnostics.failure_stage)
                self.assertNotIn("secondary_cookie_complete", [row["step"] for row in trace])
                self.assertEqual("unknown" if failure == "cookie_unknown" else expected.__name__, diagnostics.error_type)

    def test_any_matching_nonce_still_fails_isolation(self):
        checks, _, _, error, _, _ = self.exercise_profile(
            core_ready=True, session_ready=True, cookie_value="synthetic-nonce")
        self.assertIsInstance(error, MountReached)
        self.assertFalse(checks["profile_isolation"])
        self.assertEqual("failed", native_test._report(checks, "ok")["result"])

    def test_secondary_diagnostics_are_fixed_and_redacted_by_bundle_gate(self):
        browser = SimpleNamespace(core=object(), session_ready=True, stopping=False, clearing=False,
            phase="loaded", session_pending=[], url="synthetic-private-url", cookie="synthetic-private-cookie")
        with patch.object(sys, "stdout", io.StringIO()) as output:
            native_test._initial_trace("secondary_cookie_complete", browser, native_test.time.monotonic())
        value = json.loads(output.getvalue())
        self.assertTrue(value["core_present"])
        self.assertTrue(value["session_ready"])
        value.update(url=browser.url, cookie=browser.cookie, error="synthetic-private-error")
        with patch.object(sys, "stdout", io.StringIO()) as output:
            gate.print_native_checks(json.dumps(value))
        self.assertEqual("secondary_cookie_complete", json.loads(output.getvalue())["step"])
        self.assertNotIn("private", output.getvalue())
        with self.assertRaises(ValueError):
            native_test._initial_trace("secondary_private-cookie", browser, native_test.time.monotonic())


if __name__ == "__main__":
    unittest.main()
