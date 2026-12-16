"""Canvas 本机登录的固定桥接与凭据隔离。"""
from types import SimpleNamespace
from unittest.mock import Mock
import unittest

from desktop_app import DesktopBridge


class CanvasWebBridgeTests(unittest.TestCase):
    def setUp(self):
        self.bridge = DesktopBridge(SimpleNamespace())
        self.campus = Mock(supported=True)
        self.campus.connect_canvas.return_value = {"status": "signed_in", "site": "canvas", "url": "https://oc.sjtu.edu.cn/", "reused": True}
        self.bridge._campus_browser = self.campus

    def test_empty_request_uses_only_native_saved_connection(self):
        result = self.bridge.invoke("canvas_web_connect", {})
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"], dict(self.campus.connect_canvas.return_value, supported=True, presentation="embedded"))
        self.campus.connect_canvas.assert_called_once_with()

    def test_renderer_cannot_inject_credentials_profile_or_url(self):
        for payload in ({"token": "renderer-secret"}, {"profile": "secondary"}, {"url": "https://example.invalid/"}, {"session_url": "private-session"}):
            with self.subTest(payload=tuple(payload)):
                result = self.bridge.invoke("canvas_web_connect", payload)
                self.assertFalse(result["ok"])
                self.assertNotIn("renderer-secret", str(result))
                self.assertNotIn("private-session", str(result))
        self.campus.connect_canvas.assert_not_called()

    def test_native_failures_keep_the_public_status(self):
        for status in ("missing_token", "invalid_token", "needs_login", "network_error", "busy"):
            with self.subTest(status=status):
                self.campus.connect_canvas.return_value = {"status": status, "site": "canvas"}
                self.assertEqual(self.bridge.invoke("canvas_web_connect", {})["data"], {"status": status, "site": "canvas", "supported": True, "presentation": "embedded"})
