"""自检报告及本地合成登录页的协议检查；不调用真实校园服务。"""
from __future__ import annotations

import importlib.util
from http.client import HTTPConnection
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("windows_campus_native_test", ROOT / "sjtu_learning_assistant/windows_campus_self_test.py")
native_test = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(native_test)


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
        self.assertEqual({"schema_version", "result", "reason", "renderer", "synthetic_only", "checks"}, set(report))
        checks["private_cookie_roundtrip"] = False
        self.assertEqual("failed", native_test._report(checks, "ok")["result"])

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
