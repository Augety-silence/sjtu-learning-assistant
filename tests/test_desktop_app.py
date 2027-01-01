from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from desktop_app import (
    DesktopBridge,
    DesktopScheduler,
    _authorize_native_drop_paths,
    _enable_macos_window_material,
    _initialize_desktop_window,
    _install_native_file_drop_bridge,
    _macos_dragged_file_paths,
    _native_file_drop_paths,
    _promote_drop_listener_to_capture,
    _notify_database_recovery,
    _static_index_url,
    _report_startup_error,
    main,
    run_desktop_app,
    safe_message,
)
from sjtu_learning_assistant.diagnostic_bundle import DiagnosticBundleError
from sjtu_learning_assistant.database import DatabaseConfigError
from sjtu_learning_assistant.desktop_database import DesktopDatabaseError
from sjtu_learning_assistant.cloud_storage import (
    delete_user_token as delete_cloud_user_token,
    save_user_token as save_cloud_user_token,
)


class DesktopAppKeyringBackendTests(unittest.TestCase):
    def _import_with_platform(self, backend=None, platform_name="darwin"):
        environment = os.environ.copy()
        if backend is None:
            environment.pop("PYTHON_KEYRING_BACKEND", None)
        else:
            environment.__setitem__("PYTHON_KEYRING_BACKEND", backend)
        script = (
            "import os; "
            "import desktop_app; "
            f"backend = {backend!r}; "
            "os.environ.pop(\"PYTHON_KEYRING_BACKEND\", None); "
            "backend is None or os.environ.__setitem__(\"PYTHON_KEYRING_BACKEND\", backend); "
            f"desktop_app._configure_keyring_backend({platform_name!r}); "
            "print(os.environ.get(\"PYTHON_KEYRING_BACKEND\"))"
        )
        return subprocess.run(
            (sys.executable, "-c", script),
            check=True,
            capture_output=True,
            text=True,
            env=environment,
        ).stdout.strip()

    def test_darwin_sets_native_keyring_backend_by_default(self):
        self.assertEqual(
            "keyring.backends.macOS.Keyring",
            self._import_with_platform(),
        )

    def test_windows_sets_native_keyring_backend_by_default(self):
        self.assertEqual(
            "keyring.backends.Windows.WinVaultKeyring",
            self._import_with_platform(platform_name="win32"),
        )

    def test_darwin_preserves_existing_keyring_backend(self):
        self.assertEqual(
            "custom.backend.Keyring",
            self._import_with_platform(backend="custom.backend.Keyring"),
        )


class FakeKeyring:
    def __init__(self):
        self.values = {}

    def set_password(self, service, account, value):
        self.values[(service, account)] = value

    def get_password(self, service, account):
        return self.values.get((service, account))

    def delete_password(self, service, account):
        self.values.pop((service, account), None)


class FakeService:
    def health(self):
        return {"status": "ok"}

    def overview(self):
        return {"courses": 0}

    def deadlines(self, hours):
        return [{"hours": hours}]

    def messages(self, kind):
        return [{"kind": kind}]

    def material_tree(self):
        return {"root": {"id": "root", "children": []}}

    def sync_status(self):
        return {"status": "idle"}

    def trigger_sync(self):
        return {"status": "accepted"}

    def download_material(self, source_id):
        return {"source_id": source_id, "status": "downloaded"}

    def move_material(self, source_id, target_node_id):
        return {
            "source_id": source_id,
            "target_node_id": target_node_id,
            "status": "saved",
        }

    def restore_material_auto(self, source_id):
        return {"source_id": source_id, "status": "saved"}

    def open_material(self, source_id):
        return {"source_id": source_id, "status": "opened"}

    def reveal_material(self, source_id):
        return {"source_id": source_id, "status": "revealed"}

    def settings_status(self):
        return {"missing": []}

    def ai_chat(self, messages):
        return {"reply": messages[-1]["content"], "model": "qwen"}

    def ai_attachment_ingest(self, path):
        return {"id": 7, "name": Path(path).name, "status": "local"}

    def local_projects_list(self):
        return {"items": []}

    def local_projects_add(self, source_root, target_root):
        return {
            "id": "0123456789abcdef01234567",
            "source_root": source_root,
            "target_root": target_root,
        }

    def local_projects_refresh(self, project_id):
        return {"id": project_id, "status": "refreshed"}

    def local_projects_remove(self, project_id):
        return {"project_id": project_id, "removed": True}

    def open_external(self, url):
        return {"url": url, "status": "opened"}


class FakeLearningService:
    def assignments_list(self, category):
        return {"category": category, "items": []}

    def assignment_detail(self, course_id, assignment_id):
        return {"course_id": course_id, "id": assignment_id}

    def can_submit(self, course_id, assignment_id, submission_type=None):
        return {"can_submit": True, "submission_types": [submission_type]}

    def submit_text(self, course_id, assignment_id, text):
        return {"verified": True, "text": text}

    def submit_url(self, course_id, assignment_id, url):
        return {"verified": True, "url": url}

    def submit_local_file(self, course_id, assignment_id, path):
        return {"verified": True, "path": path}

    def pan_list(self, path, page, page_size):
        return {"remote_path": path, "page": page, "page_size": page_size, "items": []}

    def submit_cloud_file(self, course_id, assignment_id, path):
        return {"verified": True, "remote_path": path}

    def open_external_assignment(self, course_id, assignment_id):
        return {"status": "requires_external_submission"}


class FakeBackupManager:
    def __init__(self):
        self.starts = 0
        self.remove_local_values = []

    def status(self):
        return {
            "status": "idle",
            "available": True,
            "availability_message": None,
            "counts": {
                "canvas": 1,
                "mail": 2,
                "ready": 2,
                "missing_local": 1,
                "total": 3,
            },
            "progress": None,
            "last_result": None,
        }

    def start(self, *, remove_local):
        self.starts += 1
        self.remove_local_values.append(remove_local)
        return {"status": "started" if self.starts == 1 else "already_running"}


class FakeDiagnosticBundle:
    def __init__(self, error=None):
        self.destinations = []
        self.error = error

    def export(self, destination):
        self.destinations.append(destination)
        if self.error is not None:
            raise self.error
        return {
            "status": "created",
            "filename": "debug.zip",
            "size": 123,
            "entry_count": 3,
        }


class DesktopBridgeTests(unittest.TestCase):
    def setUp(self):
        self.bridge = DesktopBridge(FakeService())

    def test_only_invoke_is_public_bridge_method(self):
        methods = [name for name in dir(self.bridge) if not name.startswith("_")]
        self.assertEqual(["invoke"], methods)

    def test_allowlisted_actions_and_parameter_validation(self):
        self.assertEqual(168, self.bridge.invoke("deadlines", {"window": "7d"})["data"]["items"][0]["hours"])
        self.assertEqual("not_allowed", self.bridge.invoke("__dict__")["error"]["code"])
        self.assertEqual("operation_failed", self.bridge.invoke("messages", {"kind": "secret"})["error"]["code"])
        self.assertEqual("operation_failed", self.bridge.invoke("material_open", {"source_id": ""})["error"]["code"])
        chat = self.bridge.invoke("ai_chat", {"messages": [{"role": "user", "content": "你好"}]})
        self.assertEqual("你好", chat["data"]["reply"])
        self.assertEqual("operation_failed", self.bridge.invoke("ai_chat", {})["error"]["code"])
        moved = self.bridge.invoke(
            "material_move",
            {"source_id": "file-1", "target_node_id": "category:course-1:other"},
        )
        self.assertEqual("category:course-1:other", moved["data"]["target_node_id"])
        self.assertEqual(
            "operation_failed",
            self.bridge.invoke("material_move", {"source_id": "file-1"})["error"]["code"],
        )
        self.assertEqual(
            "operation_failed",
            self.bridge.invoke(
                "material_move",
                {"source_id": "file-1", "target_node_id": 1},
            )["error"]["code"],
        )

    def test_student_ui_rejects_teacher_management_actions(self):
        for action in ("gradebook", "gradebook_export", "roster", "roster_export",
                       "academic_export_reveal", "grading", "grading_submissions",
                       "grading_submission", "grading_update"):
            with self.subTest(action=action):
                result = self.bridge.invoke(action, {"course_id": 1})
                self.assertFalse(result["ok"])
                self.assertEqual("not_allowed", result["error"]["code"])

    def test_retired_local_projects_are_not_exposed(self):
        for action in ("local_projects_list", "local_projects_add", "local_projects_refresh", "local_projects_remove"):
            self.assertEqual("not_allowed", self.bridge.invoke(action, {})["error"]["code"])

    def test_debug_bundle_export_is_allowlisted_and_does_not_return_path(self):
        bundle = FakeDiagnosticBundle()
        bridge = DesktopBridge(
            FakeService(),
            save_file_picker=lambda default_name: f"/Users/alice/Desktop/{default_name}",
            diagnostic_bundle=bundle,
        )
        response = bridge.invoke("debug_bundle_export", {})
        self.assertTrue(response["ok"])
        self.assertEqual("created", response["data"]["status"])
        self.assertEqual("debug.zip", response["data"]["filename"])
        self.assertNotIn("/Users/alice", str(response))
        self.assertEqual(1, len(bundle.destinations))
        self.assertRegex(bundle.destinations[0], r"sjtu-learning-assistant-debug-\d{8}_\d{6}\.zip$")

    def test_debug_bundle_cancel_is_safe_and_does_not_write(self):
        bundle = FakeDiagnosticBundle()
        bridge = DesktopBridge(
            FakeService(),
            save_file_picker=lambda _default_name: None,
            diagnostic_bundle=bundle,
        )
        self.assertEqual(
            {"ok": True, "data": {"status": "cancelled"}},
            bridge.invoke("debug_bundle_export"),
        )
        self.assertEqual([], bundle.destinations)

    def test_debug_bundle_error_is_sanitized(self):
        bundle = FakeDiagnosticBundle(
            DiagnosticBundleError(
                "token=fake-token [ph_EMAIL_4_ph] /Users/alice/private"
            )
        )
        bridge = DesktopBridge(
            FakeService(),
            save_file_picker=lambda _default_name: "/tmp/debug.zip",
            diagnostic_bundle=bundle,
        )
        response = bridge.invoke("debug_bundle_export")
        self.assertEqual("operation_failed", response["error"]["code"])
        self.assertNotIn("fake-token", str(response))
        self.assertNotIn("[ph_EMAIL_4_ph]", str(response))
        self.assertNotIn("/Users/alice", str(response))

    def test_assignment_action_names_match_public_contract(self):
        bridge = DesktopBridge(FakeService(), FakeLearningService())
        expected = {
            "assignments_list",
            "detail",
            "can_submit",
            "submit_text",
            "submit_url",
            "pick_local_file",
            "register_local_file",
            "submit_local_file",
            "pan_list",
            "submit_cloud_file",
            "open_external_assignment",
        }
        self.assertTrue(expected.issubset(bridge._handlers))
        self.assertFalse({f"assignment_{name}" for name in expected} & set(bridge._handlers))

    def test_assignment_actions_validate_payloads_and_keep_fake_compatibility(self):
        bridge = DesktopBridge(FakeService(), FakeLearningService())
        self.assertEqual("all", bridge.invoke("assignments_list", {})["data"]["category"])
        self.assertEqual("today", bridge.invoke("assignments_list", {"category": "today"})["data"]["category"])
        self.assertTrue(bridge.invoke("submit_text", {"course_id": 1, "assignment_id": 2, "text": "答案"})["data"]["verified"])
        self.assertEqual("operation_failed", bridge.invoke("submit_text", {"course_id": "1", "assignment_id": 2, "text": "答案"})["error"]["code"])
        self.assertEqual("operation_failed", bridge.invoke("submit_url", {"course_id": 1, "assignment_id": 2, "url": "file:///tmp/a"})["error"]["code"])
        self.assertEqual("operation_failed", bridge.invoke("pan_list", {"remote_path": "../secret"})["error"]["code"])
        valid_pan = bridge.invoke("pan_list", {"remote_path": ["课程", "作业"], "page": 2, "page_size": 20})
        self.assertEqual("课程/作业", valid_pan["data"]["remote_path"])
        for invalid_path in ([".."], ["课程/作业"], [1], "课程/作业", [""], ["课程", "a\\b"]):
            with self.subTest(invalid_path=invalid_path):
                self.assertEqual(
                    "operation_failed",
                    bridge.invoke("pan_list", {"remote_path": invalid_path})["error"]["code"],
                )
        cloud = bridge.invoke(
            "submit_cloud_file",
            {"course_id": 1, "assignment_id": 2, "remote_path": ["课程", "report.pdf"]},
        )
        self.assertEqual("课程/report.pdf", cloud["data"]["remote_path"])
        self.assertEqual("operation_failed", self.bridge.invoke("assignments_list", {})["error"]["code"])
        self.assertEqual("ok", self.bridge.invoke("health")["data"]["status"])

    def test_backup_actions_require_explicit_local_retention_choice(self):
        manager = FakeBackupManager()
        bridge = DesktopBridge(FakeService(), backup_manager=manager)
        self.assertEqual(
            {
                "backup_status",
                "backup_start",
                "backup_token_save",
                "backup_token_delete",
            },
            {name for name in bridge._handlers if name.startswith("backup_")},
        )
        status = bridge.invoke("backup_status", {})
        self.assertTrue(status["ok"])
        self.assertEqual(1, status["data"]["counts"]["missing_local"])
        self.assertEqual(
            {
                "status",
                "available",
                "availability_message",
                "counts",
                "progress",
                "last_result",
            },
            set(status["data"]),
        )
        self.assertEqual(
            "started",
            bridge.invoke("backup_start", {"remove_local": False})["data"]["status"],
        )
        self.assertEqual(
            "already_running",
            bridge.invoke("backup_start", {"remove_local": True})["data"]["status"],
        )
        self.assertEqual([False, True], manager.remove_local_values)
        self.assertEqual(
            "operation_failed",
            bridge.invoke("backup_status", {"unexpected": True})["error"]["code"],
        )
        for payload in (
            {},
            {"remove_local": 1},
            {"remove_local": "false"},
            {"remove_local": False, "unexpected": True},
        ):
            with self.subTest(payload=payload):
                self.assertEqual(
                    "operation_failed",
                    bridge.invoke("backup_start", payload)["error"]["code"],
                )
        self.assertEqual("operation_failed", self.bridge.invoke("backup_status")["error"]["code"])

    def test_backup_token_actions_use_keychain_without_echoing_secret(self):
        keyring = FakeKeyring()
        service = FakeService()
        notifications = []
        service.notify_cloud_credentials_saved = lambda: notifications.append('saved')
        bridge = DesktopBridge(service)

        def save(value):
            save_cloud_user_token(value, keyring_module=keyring)

        def delete():
            delete_cloud_user_token(keyring_module=keyring)

        secret = "pan-user-token-private-value"
        with (
            patch("desktop_app.save_user_token", side_effect=save) as save_mock,
            patch("desktop_app.delete_user_token", side_effect=delete) as delete_mock,
        ):
            saved = bridge.invoke("backup_token_save", {"token": f"  {secret}  "})
            self.assertEqual({"ok": True, "data": {"configured": True}}, saved)
            self.assertNotIn(secret, str(saved))
            self.assertEqual([secret], list(keyring.values.values()))
            save_mock.assert_called_once_with(f"  {secret}  ")

            for payload in ({}, {"token": ""}, {"token": 42}, {"token": secret, "extra": True}):
                with self.subTest(payload=payload):
                    response = bridge.invoke("backup_token_save", payload)
                    self.assertEqual("operation_failed", response["error"]["code"])
                    self.assertNotIn(secret, str(response))

            deleted = bridge.invoke("backup_token_delete", {})
            deleted_again = bridge.invoke("backup_token_delete")
            self.assertEqual({"ok": True, "data": {"configured": False}}, deleted)
            self.assertEqual(deleted, deleted_again)
            self.assertEqual({}, keyring.values)
            self.assertEqual(2, delete_mock.call_count)
            self.assertEqual(['saved'], notifications)
            self.assertEqual(
                "operation_failed",
                bridge.invoke("backup_token_delete", {"token": secret})["error"]["code"],
            )

    def test_ai_attachment_ingest_is_strictly_allowlisted(self):
        absolute_path = str(Path(tempfile.gettempdir()) / "lecture-notes.md")
        result = self.bridge.invoke(
            "ai_attachment_ingest", {"path": absolute_path}
        )
        self.assertTrue(result["ok"])
        self.assertEqual("lecture-notes.md", result["data"]["name"])
        self.assertNotIn("path", result["data"])
        for payload in (
            {},
            {"path": "relative.txt"},
            {"path": absolute_path, "extra": True},
            {"path": 42},
            {"path": absolute_path + "\x00"},
            {"path": r"\\server\share\lecture-notes.md"},
            {"path": r"\\?\C:\lecture-notes.md"},
        ):
            with self.subTest(payload=payload):
                self.assertEqual(
                    "operation_failed",
                    self.bridge.invoke("ai_attachment_ingest", payload)["error"]["code"],
                )

        if sys.platform != "win32":
            posix_path_with_backslash = "/\\lecture-notes.md"
            result = self.bridge.invoke(
                "ai_attachment_ingest", {"path": posix_path_with_backslash}
            )
            self.assertTrue(result["ok"])
            self.assertEqual("\\lecture-notes.md", result["data"]["name"])

    def test_local_file_must_come_from_native_picker(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            selected = Path(directory) / "answer.txt"
            selected.write_text("answer")
            bridge = DesktopBridge(FakeService(), FakeLearningService(), file_picker=lambda: str(selected))
            picked = bridge.invoke("pick_local_file")["data"]
            self.assertEqual("answer.txt", picked["name"])
            picked_payload = {"course_id": 1, "assignment_id": 2, "path": picked["path"]}
            self.assertTrue(bridge.invoke("submit_local_file", picked_payload)["data"]["verified"])
            self.assertEqual("operation_failed", bridge.invoke("submit_local_file", picked_payload)["error"]["code"])

            dropped = Path(directory) / "中文答案.txt"
            dropped.write_text("answer")
            unauthorized = bridge.invoke(
                "register_local_file",
                {"path": str(dropped), "drop_token": "forged"},
            )
            self.assertEqual("operation_failed", unauthorized["error"]["code"])
            capability = _authorize_native_drop_paths((str(dropped),))[0]
            registered = bridge.invoke("register_local_file", capability)["data"]
            self.assertEqual("中文答案.txt", registered["name"])
            dropped_payload = {"course_id": 1, "assignment_id": 2, "path": registered["path"]}
            self.assertTrue(bridge.invoke("submit_local_file", dropped_payload)["data"]["verified"])
            self.assertEqual("operation_failed", bridge.invoke("submit_local_file", dropped_payload)["error"]["code"])
            self.assertEqual(
                "operation_failed",
                bridge.invoke("register_local_file", capability)["error"]["code"],
            )

            for invalid in ("relative.txt", str(Path(directory)), str(dropped) + "\x00"):
                with self.subTest(path=invalid):
                    self.assertEqual(
                        "operation_failed",
                        bridge.invoke(
                            "register_local_file",
                            {"path": invalid, "drop_token": "forged"},
                        )["error"]["code"],
                    )

    def test_errors_are_sanitized_or_hidden(self):
        text = safe_message("postgresql://user:password@db/token=placeholder /Users/example/private/file")
        self.assertNotIn("password", text)
        self.assertNotIn("abcdef", text)
        self.assertNotIn("/Users/alice", text)

        self.bridge._handlers["explode"] = lambda _payload: (_ for _ in ()).throw(RuntimeError("token=top-secret"))
        response = self.bridge.invoke("explode")
        self.assertEqual("internal_error", response["error"]["code"])
        self.assertNotIn("top-secret", str(response))

    def test_safe_message_sanitizes_values_crossing_original_truncation_boundary(self):
        cases = (
            (
                "credential URL",
                "postgresql://alice:boundary-password",
                "@db.local/private",
                ("postgresql://alice", "boundary-password"),
            ),
            (
                "token",
                "token=",
                "boundary-token-value",
                ("token", "boundary-token-value"),
            ),
            (
                "local absolute path",
                "/Users",
                "/alice/Secrets/file.txt",
                ("/Users", "alice/Secrets"),
            ),
        )

        for label, before_boundary, after_boundary, sensitive_fragments in cases:
            with self.subTest(label=label):
                prefix = "x".ljust(399 - len(before_boundary), "x") + " "
                value = prefix + before_boundary + after_boundary
                self.assertEqual(400, len(prefix + before_boundary))
                self.assertGreater(len(value), 400)

                text = safe_message(value)

                self.assertLessEqual(len(text), 400)
                for fragment in sensitive_fragments:
                    self.assertNotIn(fragment, text)
                self.assertIn("[已隐藏]", text)


class DesktopStartupLifecycleTests(unittest.TestCase):
    def setUp(self):
        # 生命周期锁与原生服务同属支持目录；测试不能互相唤回、也不能占用用户目录。
        directory = tempfile.TemporaryDirectory(prefix="sjtu-instance-startup-test-")
        self.addCleanup(directory.cleanup)
        support = patch("desktop_app.APP_SUPPORT_DIR", Path(directory.name).resolve())
        support.start()
        self.addCleanup(support.stop)

    def test_duplicate_start_recovers_existing_instance_before_database_and_ui_initialization(self):
        from sjtu_learning_assistant.desktop_instance import DesktopInstance
        with tempfile.TemporaryDirectory() as directory:
            owner = DesktopInstance(Path(directory))
            shown = threading.Event()
            try:
                self.assertTrue(owner.acquire())
                with (
                    patch("desktop_app.APP_SUPPORT_DIR", Path(directory)),
                    patch("desktop_app._configure_desktop_logging"),
                    patch("desktop_app.create_database_engine") as database,
                    patch("desktop_app._prepare_desktop_browser_storage") as storage,
                    patch("desktop_app.STATIC_INDEX", SimpleNamespace(is_file=lambda: False)),
                ):
                    self.assertEqual(0, run_desktop_app())
                database.assert_not_called()
                storage.assert_not_called()
                owner.watch(shown.set)
                self.assertTrue(shown.wait(2))
            finally:
                owner.close()

    def test_legacy_broker_conflict_reports_actionable_error_without_starting_window(self):
        from sjtu_learning_assistant.campus_web import CampusWebError
        for category in ("execution", "connection"):
            with self.subTest(category=category), patch(
                "sjtu_learning_assistant.campus_web_automation.CampusWebBroker.start",
                side_effect=CampusWebError("另一个应用实例正在管理网页会话。", category=category),
            ):
                fixture = self._run_windows_frontend_fixture()
                self.assertEqual(2, fixture.code)
                fixture.webview.create_window.assert_not_called()
                fixture.report.assert_called_once()
                self.assertIn("旧版或项目测试版", fixture.report.call_args.args[0])
                fixture.engine.dispose.assert_called_once_with()

    def test_static_index_url_is_content_addressed(self):
        payload = b"<html>current frontend</html>"
        with tempfile.TemporaryDirectory() as directory:
            index = Path(directory) / "index.html"
            index.write_bytes(payload)
            with patch("desktop_app.STATIC_INDEX", index):
                url = _static_index_url()

        fingerprint = hashlib.sha256(payload).hexdigest()[:16]
        self.assertEqual(
            f"{index.as_uri()}?build={fingerprint}",
            url,
        )

    def test_database_configuration_error_is_reported_at_startup(self):
        webview = SimpleNamespace()
        with (
            patch("desktop_app.STATIC_INDEX", SimpleNamespace(is_file=lambda: True)),
            patch.dict("sys.modules", {"webview": webview}),
            patch("desktop_app._install_macos_native_file_drop_hook"),
            patch("sjtu_learning_assistant.desktop_web_storage.install_desktop_web_storage", return_value=False),
            patch(
                "desktop_app.create_database_engine",
                side_effect=DatabaseConfigError("database configuration invalid"),
            ),
            patch("desktop_app._report_startup_error") as report,
        ):
            self.assertEqual(2, run_desktop_app())

        report.assert_called_once()
        self.assertIn("database configuration invalid", report.call_args.args[0])

    def test_desktop_database_initialization_error_is_reported_and_engine_closed(self):
        engine = Mock()
        engine.dialect.name = "sqlite"
        webview = SimpleNamespace()
        with (
            patch("sjtu_learning_assistant.desktop_web_storage.install_desktop_web_storage", return_value=False),
            patch("desktop_app.STATIC_INDEX", SimpleNamespace(is_file=lambda: True)),
            patch.dict("sys.modules", {"webview": webview}),
            patch("desktop_app._install_macos_native_file_drop_hook"),
            patch("desktop_app.create_database_engine", return_value=engine),
            patch(
                "desktop_app.initialize_desktop_database",
                side_effect=DesktopDatabaseError("database initialization failed"),
            ),
            patch("desktop_app._report_startup_error") as report,
        ):
            self.assertEqual(2, run_desktop_app())

        report.assert_called_once()
        self.assertIn("database initialization failed", report.call_args.args[0])
        engine.dispose.assert_called_once_with()

    def test_macos_windowed_startup_error_uses_native_dialog(self):
        with (
            patch("desktop_app.sys.platform", "darwin"),
            patch("desktop_app.sys.stderr", None),
            patch("desktop_app.subprocess.run") as runner,
        ):
            _report_startup_error("界面启动失败")

        arguments = runner.call_args.args[0]
        self.assertEqual("/usr/bin/osascript", arguments[0])
        self.assertEqual("--", arguments[-2])
        self.assertEqual("界面启动失败", arguments[-1])
        runner.assert_called_once_with(
            arguments,
            check=False,
            capture_output=True,
            text=True,
        )

    def test_database_recovery_sends_user_notification(self):
        sender = Mock()
        recovery = Mock(requires_notice=True)
        recovery.user_message.return_value = "数据库已从快照恢复。"
        with patch("desktop_app.database_recovery_result", return_value=recovery):
            _notify_database_recovery(Mock(), sender=sender)

        sender.send.assert_called_once_with(
            "SJTU Learning Assistant",
            "本地数据库已自动恢复",
            "数据库已从快照恢复。",
        )

    def test_macos_material_keeps_nonzero_dynamic_window_background(self):
        native = Mock()
        window = SimpleNamespace(native=native)
        material_base = Mock()
        material_color = object()
        material_base.colorWithAlphaComponent_.return_value = material_color
        appkit = SimpleNamespace(
            NSColor=SimpleNamespace(windowBackgroundColor=Mock(return_value=material_base)),
            NSWindowTitleHidden=object(),
        )
        app_helper = SimpleNamespace(callAfter=lambda callback: callback())

        with (
            patch("desktop_app.sys.platform", "darwin"),
            patch.dict(
                "sys.modules",
                AppKit=appkit,
                PyObjCTools=SimpleNamespace(AppHelper=app_helper),
            ),
        ):
            _enable_macos_window_material(window)

        material_base.colorWithAlphaComponent_.assert_called_once_with(0.08)
        native.setOpaque_.assert_called_once_with(False)
        native.setBackgroundColor_.assert_called_once_with(material_color)
        native.setHasShadow_.assert_called_once_with(True)
        native.setTitlebarAppearsTransparent_.assert_called_once_with(True)
        native.setTitleVisibility_.assert_called_once_with(appkit.NSWindowTitleHidden)
        native.setMovableByWindowBackground_.assert_called_once_with(False)

    @unittest.skipIf(sys.platform == "win32", "macOS native drop adapter uses POSIX file URLs")
    def test_native_drop_bridge_forwards_only_real_unique_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first = root / "first.txt"
            second = root / "second.pdf"
            first.write_text("first", encoding="utf-8")
            second.write_bytes(b"%PDF")
            event = {
                "dataTransfer": {
                    "files": [
                        {"name": first.name, "pywebviewFullPath": str(first)},
                        {"name": first.name, "pywebviewFullPath": str(first)},
                        {"name": second.name, "pywebviewFullPath": str(second)},
                        {"name": "missing", "pywebviewFullPath": str(root / "missing")},
                    ]
                }
            }
            self.assertEqual(
                (str(first), str(second)), _native_file_drop_paths(event)
            )
            event_without_joined_paths = {
                "dataTransfer": {"files": [{"name": "download-display-name"}]}
            }
            self.assertEqual(
                (str(first), str(second)),
                _native_file_drop_paths(
                    event_without_joined_paths,
                    [
                        ("download-display-name", str(first)),
                        (second.name, str(second)),
                    ],
                ),
            )

            class NativeURL:
                def __init__(self, value):
                    self.value = value

                def filePathURL(self):
                    return self

                def absoluteString(self):
                    return "file://" + self.value.replace(" ", "%20")

            pasteboard = SimpleNamespace(
                readObjectsForClasses_options_=lambda _classes, _options: [
                    NativeURL(str(first)),
                    NativeURL(str(second)),
                ]
            )
            sender = SimpleNamespace(
                draggingSource=lambda: None,
                draggingPasteboard=lambda: pasteboard,
            )
            self.assertEqual(
                (str(first), str(second)),
                _macos_dragged_file_paths(
                    sender,
                    url_class=object(),
                    file_urls_only_key=object(),
                ),
            )

            localhost_url = SimpleNamespace(
                filePathURL=lambda: SimpleNamespace(
                    absoluteString=lambda: "file://localhost" + str(first).replace(" ", "%20")
                )
            )
            localhost_sender = SimpleNamespace(
                draggingSource=lambda: None,
                draggingPasteboard=lambda: SimpleNamespace(
                    readObjectsForClasses_options_=lambda _classes, _options: [localhost_url]
                ),
            )
            self.assertEqual(
                (str(first),),
                _macos_dragged_file_paths(
                    localhost_sender, url_class=object(), file_urls_only_key=object()
                ),
            )

            class DropEvent:
                callback = None

                def __iadd__(self, callback):
                    self.callback = callback
                    return self

            drop = DropEvent()
            document = SimpleNamespace(events=SimpleNamespace(drop=drop))
            window = SimpleNamespace(
                events=SimpleNamespace(loaded=SimpleNamespace(wait=lambda _timeout: True)),
                dom=SimpleNamespace(document=document),
                evaluate_js=Mock(),
            )
            _install_native_file_drop_bridge(window)
            self.assertIsNotNone(drop.callback)
            drop.callback(event)
            script = window.evaluate_js.call_args.args[0]
            self.assertIn("sjtu-native-file-drop", script)
            self.assertIn(json.dumps(str(first.resolve()), ensure_ascii=False), script)
            self.assertIn(json.dumps(str(second.resolve()), ensure_ascii=False), script)
            self.assertIn("drop_token", script)
            self.assertIn('"paths"', script)

    def test_windows_forged_webview_path_is_not_forwarded_to_ai_ingest(self):
        with tempfile.TemporaryDirectory() as temporary:
            forged = Path(temporary) / "private.txt"
            forged.write_text("private", encoding="utf-8")

            class DropEvent:
                callback = None

                def __iadd__(self, callback):
                    self.callback = callback
                    return self

            drop = DropEvent()
            window = SimpleNamespace(
                events=SimpleNamespace(loaded=SimpleNamespace(wait=lambda _timeout: True)),
                dom=SimpleNamespace(
                    document=SimpleNamespace(events=SimpleNamespace(drop=drop))
                ),
                evaluate_js=Mock(),
            )
            event = {
                "dataTransfer": {
                    "files": [
                        {
                            "name": forged.name,
                            "pywebviewFullPath": str(forged),
                        }
                    ]
                }
            }
            with (
                patch("desktop_app._REQUIRE_NATIVE_DROP_RECORD", True),
                patch(
                    "desktop_app._install_trusted_native_drop_queue",
                    return_value={},
                ),
            ):
                _install_native_file_drop_bridge(window)
                drop.callback(event)

            script = window.evaluate_js.call_args.args[0]
            self.assertIn('"paths": []', script)
            self.assertNotIn(str(forged.resolve()), script)
            self.assertNotIn("drop_token", script)

    def test_native_drop_ignores_path_probe_permission_error(self):
        event = {"dataTransfer": {"files": [{"pywebviewFullPath": "/restricted/file.pdf"}]}}
        with patch.object(Path, "is_file", side_effect=PermissionError("denied")):
            self.assertEqual((), _native_file_drop_paths(event))

    def test_native_drop_listener_is_promoted_to_capture_phase(self):
        handler = object()
        document = SimpleNamespace(_event_handler_ids={handler: "handler123"})
        window = SimpleNamespace(evaluate_js=Mock())

        _promote_drop_listener_to_capture(window, document, handler)

        script = window.evaluate_js.call_args.args[0]
        self.assertIn("removeEventListener('drop',h)", script)
        self.assertIn("addEventListener('drop',h,{capture:true})", script)
        self.assertIn('p._eventHandlers["handler123"]', script)

    def _run_windows_frontend_fixture(self, invalid_resources=False, backend_error=None, settings_error=None, service_error=None):
        from contextlib import nullcontext
        from sjtu_learning_assistant.campus_web_automation import CampusWebBroker
        from sjtu_learning_assistant.frontend_startup import FrontendResourceError

        # 冲突用例提供自己的错误；其他启动用例不启动实际本机 IPC。
        broker_start = (nullcontext() if isinstance(CampusWebBroker.start, Mock) else
                        patch.object(CampusWebBroker, 'start', return_value=Mock()))
        order = list()
        engine = Mock()
        engine.dialect.name = "postgresql"
        dashboard, learning, scheduler, backup_manager = Mock(), Mock(), Mock(), Mock()
        dashboard.settings_store.load.return_value = SimpleNamespace(mail_account="synthetic")
        dashboard.settings_store.load.side_effect = settings_error
        loader = Mock()
        scripts = Mock()
        window = SimpleNamespace(uid='windows-startup', evaluate_js=Mock())
        loader.attach.side_effect = lambda value, **kwargs: order.append("attach")
        loader.arm_timeout.side_effect = lambda: order.append("arm")
        scheduler.start.side_effect = lambda: order.append("scheduler")
        dashboard.start_current_term_markdown.side_effect = lambda: order.append("current_term")
        dashboard.start_course_markdown_sync.side_effect = lambda: order.append("course_md")
        dashboard.start_transcript_markdown_sync.side_effect = lambda: order.append("transcript_md")
        dashboard.start_recording_asr_sync.side_effect = lambda: order.append("asr")
        webview = SimpleNamespace(
            create_window=Mock(return_value=window),
            start=Mock(side_effect=backend_error or (lambda *args, **kwargs: order.append("webview"))),
        )
        with (
            patch("desktop_app.sys.platform", "win32"),
            patch.dict("sys.modules", dict(webview=webview)),
            patch("desktop_app.STATIC_INDEX", SimpleNamespace(is_file=lambda: True)),
            patch("desktop_app._configure_desktop_logging"),
            patch("desktop_app._install_macos_native_file_drop_hook"),
            patch("desktop_app._install_macos_background_lifecycle"),
            patch("desktop_app._install_recording_asr_quit_guard", side_effect=lambda *args: order.append("quit_guard")),
            patch("desktop_app._static_index_url", side_effect=AssertionError("Windows must not use file URLs")),
            patch("desktop_app.create_database_engine", return_value=engine),
            patch("desktop_app.DashboardService", return_value=dashboard, side_effect=service_error),
            patch("desktop_app.DesktopLearningService", return_value=learning),
            patch("desktop_app.BackupManager", return_value=backup_manager),
            patch("desktop_app.DiagnosticBundleService"),
            patch("desktop_app.DesktopBridge"),
            broker_start,
            patch("desktop_app.TimetableService"),
            patch("desktop_app.DesktopScheduler", return_value=scheduler),
            patch("desktop_app.WindowsFrontendLoader", return_value=loader) as loader_factory,
            patch("desktop_app.WindowsWindowLifecycle", return_value=scripts) as scripts_factory,
            patch("desktop_app._report_startup_error") as report,
        ):
            if invalid_resources:
                loader_factory.side_effect = FrontendResourceError("synthetic missing resource")
            code = run_desktop_app()
        return SimpleNamespace(
            code=code, order=order, engine=engine, dashboard=dashboard, learning=learning,
            scheduler=scheduler, backup=backup_manager, loader=loader,
            loader_factory=loader_factory, webview=webview, window=window, report=report,
            scripts=scripts, scripts_factory=scripts_factory,
        )

    def test_windows_unreadable_settings_report_preserves_cleanup_before_gui(self):
        from sjtu_learning_assistant.local_settings import SettingsError

        for stage in ("service", "settings"):
            with self.subTest(stage=stage):
                error = SettingsError("password=synthetic-private; C:\\Users\\private\\settings.json")
                options = {"service_error" if stage == "service" else "settings_error": error}
                fixture = self._run_windows_frontend_fixture(**options)
                self.assertEqual(2, fixture.code)
                fixture.webview.create_window.assert_not_called()
                fixture.webview.start.assert_not_called()
                fixture.report.assert_called_once()
                message = fixture.report.call_args.args[0]
                self.assertIn("读取权限", message)
                self.assertIn("原配置已保留", message)
                self.assertNotIn("synthetic-private", message)
                self.assertNotIn("C:\\Users", message)
                fixture.engine.dispose.assert_called_once_with()
                if stage == "settings":
                    fixture.dashboard.close.assert_called_once_with()
                    fixture.learning.close.assert_called_once_with()
                else:
                    fixture.dashboard.close.assert_not_called()
                    fixture.learning.close.assert_not_called()

    def test_windows_loader_precedes_latest_background_startup_and_preserves_cleanup(self):
        from sjtu_learning_assistant.frontend_startup import BOOTSTRAP_HTML

        fixture = self._run_windows_frontend_fixture()
        self.assertEqual(0, fixture.code)
        self.assertEqual(
            ("attach", "quit_guard", "scheduler", "current_term", "course_md", "transcript_md", "arm", "webview"),
            tuple(fixture.order),
        )
        # School cookies depend on the initialized native host. Before GUI
        # startup only the callback is registered; it is not dispatched yet.
        self.assertTrue(callable(fixture.window._sjtu_recording_asr_start))
        fixture.dashboard.start_recording_asr_sync.assert_not_called()
        fixture.loader_factory.assert_called_once()
        fixture.scripts_factory.assert_called_once_with(fixture.window)
        fixture.scripts.close.assert_called_once_with()
        fixture.loader.attach.assert_called_once_with(fixture.window, start_timeout=False)
        fixture.loader.arm_timeout.assert_called_once_with()
        self.assertEqual(("SJTU 学习助手", None), fixture.webview.create_window.call_args.args)
        self.assertEqual(BOOTSTRAP_HTML, fixture.webview.create_window.call_args.kwargs.get("html"))
        self.assertFalse(fixture.webview.create_window.call_args.kwargs.get("transparent"))
        self.assertFalse(fixture.webview.create_window.call_args.kwargs.get("vibrancy"))
        self.assertEqual(_initialize_desktop_window, next(iter(fixture.webview.start.call_args.args)))
        fixture.report.assert_not_called()
        fixture.scheduler.stop.assert_called_once_with()
        fixture.backup.close.assert_called_once_with()
        fixture.dashboard.close.assert_called_once_with()
        fixture.learning.close.assert_called_once_with()
        fixture.engine.dispose.assert_called_once_with()

    def test_real_invalid_proxy_is_reported_before_gui_with_safe_message_and_cleanup(self):
        import httpx
        from sjtu_learning_assistant.jaccount import JAccountService

        authority = "proxy-user" + ":" + "proxy-secret" + "@synthetic-proxy.invalid"
        for value in ("http://" + authority + ":bad", "unsupported://" + authority):
            with self.subTest(scheme=value.split(":")[0]), tempfile.TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                settings = root / "settings.json"
                credentials = root / "local-config" / "credentials-v1.bin"
                credentials.parent.mkdir()
                settings.write_bytes(b'{"synthetic":"settings preserved"}')
                credentials.write_bytes(b"synthetic credential bytes preserved")
                before = (settings.read_bytes(), credentials.read_bytes())
                excluded = {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}
                environment = {key: content for key, content in os.environ.items() if key.upper() not in excluded}
                environment.update(HTTPS_PROXY=value, NO_PROXY="", SJTU_VERSION_ROOT=str(root), SJTU_APP_SUPPORT_DIR=str(root))
                with patch.dict(os.environ, environment, clear=True), \
                     patch("desktop_app.JAccountService", side_effect=lambda: JAccountService(root)), \
                     patch("desktop_app._prepare_desktop_browser_storage", return_value=root / "web-storage"), \
                     patch("desktop_app.LOGGER") as logger, \
                     patch.object(httpx.HTTPTransport, "handle_request", side_effect=AssertionError("network must not run")) as network:
                    fixture = self._run_windows_frontend_fixture()
                self.assertEqual(fixture.code, 2)
                fixture.report.assert_called_once()
                message = fixture.report.call_args.args[0]
                self.assertIn("HTTPS_PROXY", message)
                self.assertIn("原配置已保留", message)
                logger.warning.assert_called_once_with("系统代理配置启动失败；exception_type=%s", "JAccountError")
                log = " ".join(str(arg) for arg in logger.warning.call_args.args)
                for sensitive in ("proxy-user", "proxy-secret", "synthetic-proxy.invalid", directory):
                    self.assertNotIn(sensitive, message + log)
                fixture.webview.create_window.assert_not_called()
                fixture.webview.start.assert_not_called()
                fixture.scheduler.start.assert_not_called()
                for closer in (fixture.scheduler.stop, fixture.backup.close, fixture.dashboard.close,
                               fixture.learning.close, fixture.engine.dispose):
                    closer.assert_called_once_with()
                self.assertEqual((settings.read_bytes(), credentials.read_bytes()), before)
                network.assert_not_called()

    def test_non_proxy_jaccount_startup_error_is_not_mislabeled_or_swallowed(self):
        from sjtu_learning_assistant.jaccount import JAccountError

        error = JAccountError("network", "synthetic service error")
        with patch("desktop_app.JAccountService", side_effect=error), patch("desktop_app.LOGGER") as logger:
            with self.assertRaises(JAccountError) as caught:
                self._run_windows_frontend_fixture()
        self.assertIs(caught.exception, error)
        logger.warning.assert_not_called()

    def test_real_tls_configuration_failure_is_safe_before_gui_and_preserves_cleanup(self):
        from contextlib import nullcontext
        import httpx
        from sjtu_learning_assistant.jaccount import JAccountService

        for case in ("missing", "malformed", "directory", "permission"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                certificate = root / "private-synthetic-certificate.pem"
                if case in ("malformed", "permission"):
                    certificate.write_bytes(b"synthetic preserved certificate bytes")
                elif case == "directory":
                    certificate.mkdir()
                settings = root / "settings.json"
                credentials = root / "local-config" / "credentials-v1.bin"
                credentials.parent.mkdir()
                settings.write_bytes(b'{"synthetic":"settings preserved"}')
                credentials.write_bytes(b"synthetic credential bytes preserved")
                before = (settings.read_bytes(), credentials.read_bytes())
                excluded = {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}
                environment = {key: content for key, content in os.environ.items() if key.upper() not in excluded}
                environment.update(SSL_CERT_FILE=str(certificate), NO_PROXY="", SJTU_VERSION_ROOT=str(root), SJTU_APP_SUPPORT_DIR=str(root))
                permission = (patch("ssl.create_default_context", side_effect=PermissionError(13, "synthetic certificate denied", str(certificate)))
                              if case == "permission" else nullcontext())
                with patch.dict(os.environ, environment, clear=True), permission, \
                     patch("desktop_app.JAccountService", side_effect=lambda: JAccountService(root)), \
                     patch("desktop_app._prepare_desktop_browser_storage", return_value=root / "web-storage"), \
                     patch("desktop_app.LOGGER") as logger, \
                     patch.object(httpx.HTTPTransport, "handle_request", side_effect=AssertionError("network must not run")) as network:
                    before_environment = dict(os.environ)
                    fixture = self._run_windows_frontend_fixture()
                    self.assertEqual(dict(os.environ), before_environment)
                self.assertEqual(fixture.code, 2)
                fixture.report.assert_called_once()
                message = fixture.report.call_args.args[0]
                self.assertIn("TLS 初始化失败", message)
                self.assertIn("SSL_CERT_FILE", message)
                self.assertIn("SSL_CERT_DIR", message)
                self.assertIn("原配置已保留", message)
                logger.warning.assert_called_once_with("TLS 初始化启动失败；exception_type=%s", "JAccountError")
                log = " ".join(str(arg) for arg in logger.warning.call_args.args)
                for sensitive in (directory, certificate.name, "synthetic certificate denied", "synthetic credential bytes"):
                    self.assertNotIn(sensitive, message + log)
                fixture.webview.create_window.assert_not_called()
                fixture.webview.start.assert_not_called()
                fixture.scheduler.start.assert_not_called()
                for closer in (fixture.scheduler.stop, fixture.backup.close, fixture.dashboard.close,
                               fixture.learning.close, fixture.engine.dispose):
                    closer.assert_called_once_with()
                self.assertEqual((settings.read_bytes(), credentials.read_bytes()), before)
                if case in ("malformed", "permission"):
                    self.assertEqual(certificate.read_bytes(), b"synthetic preserved certificate bytes")
                elif case == "directory":
                    self.assertTrue(certificate.is_dir())
                else:
                    self.assertFalse(certificate.exists())
                network.assert_not_called()

    def test_unrelated_client_io_startup_error_is_not_mislabeled_or_swallowed(self):
        import httpx
        from sjtu_learning_assistant.jaccount import JAccountService

        errors = (FileNotFoundError(2, "unrelated client file", "other-synthetic-file"),
                  PermissionError(13, "unrelated client permission", "other-synthetic-file"),
                  IsADirectoryError(21, "unrelated client directory"), OSError("unrelated client IO"))
        for error in errors:
            with self.subTest(error_type=type(error).__name__), tempfile.TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                excluded = {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}
                environment = {key: content for key, content in os.environ.items() if key.upper() not in excluded}
                environment.update(SJTU_VERSION_ROOT=str(root), SJTU_APP_SUPPORT_DIR=str(root))
                with patch.dict(os.environ, environment, clear=True), \
                     patch("desktop_app.JAccountService", side_effect=lambda: JAccountService(root)), \
                     patch("desktop_app._prepare_desktop_browser_storage", return_value=root / "web-storage"), \
                     patch.object(httpx, "Client", side_effect=error), patch("desktop_app.LOGGER") as logger:
                    with self.assertRaises(type(error)) as caught:
                        self._run_windows_frontend_fixture()
                self.assertIs(caught.exception, error)
                logger.warning.assert_not_called()

    def test_windows_missing_resources_start_no_background_and_close_all_services(self):
        fixture = self._run_windows_frontend_fixture(invalid_resources=True)
        self.assertEqual(2, fixture.code)
        self.assertEqual(tuple(), tuple(fixture.order))
        fixture.loader.attach.assert_not_called()
        fixture.webview.create_window.assert_not_called()
        fixture.webview.start.assert_not_called()
        fixture.scheduler.start.assert_not_called()
        fixture.dashboard.start_current_term_markdown.assert_not_called()
        fixture.dashboard.start_course_markdown_sync.assert_not_called()
        fixture.dashboard.start_transcript_markdown_sync.assert_not_called()
        fixture.dashboard.start_recording_asr_sync.assert_not_called()
        fixture.report.assert_called_once_with("synthetic missing resource")
        fixture.scheduler.stop.assert_called_once_with()
        fixture.backup.close.assert_called_once_with()
        fixture.dashboard.close.assert_called_once_with()
        fixture.learning.close.assert_called_once_with()
        fixture.engine.dispose.assert_called_once_with()

    def test_windows_backend_failure_has_specific_safe_hint_and_closes_services(self):
        private = r" C:\Users\fixture-user\private Bearer fixture-secret password=fixture-password"
        cases = (
            (RuntimeError("WebView2 Runtime is not installed" + private), "未找到可用的 Microsoft Edge WebView2 Runtime"),
            (ModuleNotFoundError("missing" + private, name="clr"), "pythonnet/CLR"),
            (OSError("WebView2Loader.dll" + private), "安装包中的 WebView2 界面组件无法加载"),
            (RuntimeError("unknown" + private), "本机诊断日志"),
        )
        for error, expected in cases:
            with self.subTest(expected=expected):
                fixture = self._run_windows_frontend_fixture(backend_error=error)
                self.assertEqual(2, fixture.code)
                fixture.report.assert_called_once()
                message = fixture.report.call_args.args[0]
                self.assertIn(expected, message)
                self.assertIn("logs/desktop.log", message)
                self.assertNotIn("fixture-user", message)
                self.assertNotIn("fixture-secret", message)
                self.assertNotIn("fixture-password", message)
                if expected == "本机诊断日志":
                    self.assertNotIn("WebView2 Runtime", message)
                fixture.loader.attach.assert_called_once_with(fixture.window, start_timeout=False)
                fixture.loader.arm_timeout.assert_called_once_with()
                fixture.scripts.close.assert_called_once_with()
                fixture.scheduler.stop.assert_called_once_with()
                fixture.backup.close.assert_called_once_with()
                fixture.dashboard.close.assert_called_once_with()
                fixture.learning.close.assert_called_once_with()
                fixture.engine.dispose.assert_called_once_with()

    def test_startup_does_not_require_credentials_and_closes_services(self):
        engine = Mock()
        engine.dialect.name = "postgresql"
        dashboard = Mock()
        learning = Mock()
        scheduler = Mock()
        backup_manager = Mock()
        dashboard.settings_store.load.return_value = SimpleNamespace(mail_account="student")
        class ClosingEvent:
            def __iadd__(self, handler):
                return self
        webview = SimpleNamespace(
            OPEN_DIALOG=1,
            FOLDER_DIALOG=2,
            windows=[],
            create_window=Mock(return_value=SimpleNamespace(uid="startup", evaluate_js=Mock(), events=SimpleNamespace(closing=ClosingEvent()))),
            start=Mock(),
        )
        index_payload = b"<html>packaged frontend</html>"
        static_index = SimpleNamespace(
            is_file=lambda: True,
            as_uri=lambda: "file:///index.html",
            read_bytes=lambda: index_payload,
        )
        with (
            patch("sjtu_learning_assistant.desktop_web_storage.install_desktop_web_storage", return_value=False),
            tempfile.TemporaryDirectory(prefix="sjtu-startup-test-") as support_directory,
            patch("desktop_app.APP_SUPPORT_DIR", Path(support_directory)),
            patch("sjtu_learning_assistant.campus_web_automation.CampusWebBroker"),
            patch("desktop_app.sys.platform", "darwin"),
            patch.dict("sys.modules", {"webview": webview}),
            patch("desktop_app.STATIC_INDEX", static_index),
            patch("desktop_app.create_database_engine", return_value=engine),
            patch("desktop_app.DashboardService", return_value=dashboard),
            patch("desktop_app.DesktopLearningService", return_value=learning),
            patch("desktop_app.BackupManager", return_value=backup_manager) as manager_factory,
            patch("desktop_app.DesktopScheduler", return_value=scheduler),
        ):
            self.assertEqual(0, run_desktop_app())

        create_window_call = webview.create_window.call_args
        dashboard.start_transcript_markdown_sync.assert_called_once_with()
        fingerprint = hashlib.sha256(index_payload).hexdigest()[:16]
        self.assertEqual(
            ("SJTU 学习助手", f"file:///index.html?build={fingerprint}"),
            create_window_call.args,
        )
        self.assertEqual(1280, create_window_call.kwargs["width"])
        self.assertEqual(820, create_window_call.kwargs["height"])
        self.assertEqual((960, 640), create_window_call.kwargs["min_size"])
        self.assertEqual("#EAF1FB", create_window_call.kwargs["background_color"])
        self.assertTrue(create_window_call.kwargs["transparent"])
        self.assertTrue(create_window_call.kwargs["vibrancy"])
        self.assertTrue(create_window_call.kwargs["text_select"])
        self.assertEqual(_initialize_desktop_window, webview.start.call_args.args[0])
        self.assertEqual((webview.create_window.return_value,), webview.start.call_args.args[1])
        start_kwargs = webview.start.call_args.kwargs
        self.assertFalse(start_kwargs["debug"])
        self.assertFalse(start_kwargs["private_mode"])
        self.assertTrue(start_kwargs["storage_path"].endswith("webview"))
        manager_factory.assert_called_once_with(
            engine,
            archive_root=dashboard.archive_root,
            mail_attachments_root=dashboard.mail_attachments_root,
            mail_account="student",
        )
        backup_manager.close.assert_called_once_with()
        dashboard.close.assert_called_once_with()
        learning.close.assert_called_once_with()
        engine.dispose.assert_called_once_with()


class WindowsNativeDropLifecycleTests(unittest.TestCase):
    class Event:
        def __init__(self):
            self.handlers = []

        def __iadd__(self, handler):
            self.handlers.append(handler)
            return self

        def fire(self):
            for handler in self.handlers:
                handler()

    def test_single_windows_worker_preserves_trusted_drop_payload_and_closes_when_idle(self):
        import desktop_app as app

        ready, forwarded = threading.Event(), threading.Event()
        drop, closed = self.Event(), self.Event()
        scripts = []
        class Drop:
            def __iadd__(self, handler):
                drop.handlers.append(handler)
                ready.set()
                return self
        document = SimpleNamespace(events=SimpleNamespace(drop=Drop()))
        def evaluate(script):
            scripts.append(script)
            if "sjtu-native-file-drop" in script:
                forwarded.set()
        window = SimpleNamespace(events=SimpleNamespace(closed=closed,
            loaded=SimpleNamespace(wait=lambda timeout: True)), dom=SimpleNamespace(document=document),
            evaluate_js=evaluate)
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "真实拖放.txt"
            source.write_text("synthetic", encoding="utf-8")
            native = {"paths": app._TrustedNativeDropQueue()}
            with patch("desktop_app.sys.platform", "win32"), \
                 patch("desktop_app._enable_macos_window_material"), \
                 patch("desktop_app._MACOS_NATIVE_DROP_HOOK_INSTALLED", False), \
                 patch("desktop_app._REQUIRE_NATIVE_DROP_RECORD", True), \
                 patch("desktop_app._WindowsNativeDropWorker.document", return_value=document), \
                 patch("desktop_app._WindowsDropScriptBridge.evaluate_js", side_effect=evaluate), \
                 patch("desktop_app._install_trusted_native_drop_queue", return_value=native):
                _initialize_desktop_window(window)
                worker = window._sjtu_native_drop_worker
                try:
                    self.assertTrue(ready.wait(2))
                    self.assertTrue(worker.thread.daemon)
                    _initialize_desktop_window(window)
                    self.assertIs(worker, window._sjtu_native_drop_worker)
                    self.assertFalse(forwarded.is_set())
                    native["paths"] += [(source.name, str(source))]
                    event = {"dataTransfer": {"files": [{"name": source.name}]}}
                    callback = threading.Thread(target=drop.handlers[0], args=(event,))
                    callback.start()
                    callback.join(2)
                    self.assertFalse(callback.is_alive())
                    self.assertTrue(forwarded.wait(2))
                    self.assertIn(json.dumps(str(source.resolve()), ensure_ascii=False), scripts[-1])
                    self.assertIn("drop_token", scripts[-1])
                    self.assertEqual([], native["paths"])
                finally:
                    closed.fire()
                    worker.thread.join(2)
                self.assertFalse(worker.thread.is_alive())
                self.assertFalse(worker.submit("after-close"))

    def test_full_windows_queue_is_bounded_and_close_discards_pending_work(self):
        import desktop_app as app

        entered, release = threading.Event(), threading.Event()
        closed = self.Event()
        window = SimpleNamespace(events=SimpleNamespace(closed=closed), evaluate_js=Mock())
        def initialize(_window):
            entered.set()
            release.wait(2)
        with patch("desktop_app.sys.platform", "win32"), \
             patch("desktop_app._enable_macos_window_material"), \
             patch("desktop_app._MACOS_NATIVE_DROP_HOOK_INSTALLED", False), \
             patch("desktop_app._install_native_file_drop_bridge", side_effect=initialize) as installer:
            _initialize_desktop_window(window)
            worker = window._sjtu_native_drop_worker
            try:
                self.assertTrue(entered.wait(1))
                for number in range(8):
                    self.assertTrue(worker.submit(str(number)))
                self.assertFalse(worker.submit("overflow"))
                self.assertEqual(worker.pending.qsize(), 8)
                _initialize_desktop_window(window)
                self.assertIs(worker, window._sjtu_native_drop_worker)
                installer.assert_called_once_with(window)
                closed.fire()
                self.assertFalse(worker.submit("closed"))
            finally:
                release.set()
                worker.thread.join(2)
            self.assertFalse(worker.thread.is_alive())
            window.evaluate_js.assert_not_called()

    def test_other_platforms_keep_synchronous_drop_initialization(self):
        for platform_name in ("darwin", "linux"):
            window = SimpleNamespace()
            callers = []
            with self.subTest(platform=platform_name), \
                 patch("desktop_app.sys.platform", platform_name), \
                 patch("desktop_app._enable_macos_window_material"), \
                 patch("desktop_app._MACOS_NATIVE_DROP_HOOK_INSTALLED", False), \
                 patch("desktop_app._install_native_file_drop_bridge", side_effect=lambda _: callers.append(threading.current_thread())):
                _initialize_desktop_window(window)
                self.assertEqual(callers, [threading.current_thread()])
                self.assertFalse(hasattr(window, "_sjtu_native_drop_worker"))

    def test_faulted_native_tasks_do_not_hold_initializer_or_dom_threads(self):
        # 使用相同的 native Task 故障边界；专用桥不能调用有问题的同步 evaluate_js。
        # 子进程正常退出，并明确验证 owned worker 已释放；不人为释放 semaphore。
        script = r'''
import ast, json, logging, threading, sys, tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import desktop_app as app
import webview
from webview import util
scenario, parse_json = sys.argv[1], sys.argv[2] == 'true'
tree = ast.parse((Path(webview.__file__).parent / 'platforms/edgechromium.py').read_text())
edge = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'EdgeChrome')
method = next(node for node in edge.body if isinstance(node, ast.FunctionDef) and node.name == 'evaluate_js')
faulted, ready = threading.Event(), threading.Event()
class Generic:
    def __class_getitem__(cls, _): return lambda callback: callback
class NativeTask:
    def __init__(self, code): self.code = code; self.fail = scenario == 'init' or 'sjtu-native-file-drop' in code
    IsCompleted = True
    IsCanceled = False
    @property
    def IsFaulted(self): return self.fail
    @property
    def Exception(self): faulted.set(); return RuntimeError('synthetic native Task fault')
    @property
    def Result(self):
        assert not self.fail, 'faulted Task.Result must never be read'
        value = ['drop'] if 'getOwnPropertyNames' in self.code else 'synthetichandler' if 'var handlerId' in self.code else None
        return json.dumps(json.dumps(value))
    def ContinueWith(self, callback, scheduler):
        def continuation():
            try: callback(self)
            except RuntimeError: faulted.set()
        threading.Thread(target=continuation, daemon=True).start()
namespace = dict(json=json, Semaphore=threading.Semaphore, Func=Generic, Object=object,
    Action=Generic, Task=Generic, String=str, logger=logging.getLogger('synthetic'))
exec(compile(ast.Module(body=[method], type_ignores=[]), '<unmodified EdgeChrome>', 'exec'), namespace)
backend = SimpleNamespace(webview=SimpleNamespace(Invoke=lambda action:action(),
    ExecuteScriptAsync=lambda code:NativeTask(code)),
    syncContextTaskScheduler=object(), js_result_semaphore=threading.Semaphore(0))
class Closed:
    def __init__(self): self.handlers=[]
    def __iadd__(self, handler): self.handlers.append(handler); return self
    def __isub__(self, handler): self.handlers.remove(handler); return self
    def fire(self):
        for handler in self.handlers: handler()
closed = Closed()
document = SimpleNamespace(_event_handlers={'drop': []})
class Drop:
    def __iadd__(self, handler): document._event_handlers['drop'].append(handler); ready.set(); return self
document.events = SimpleNamespace(drop=Drop())
window = SimpleNamespace(events=SimpleNamespace(closed=closed, loaded=SimpleNamespace(wait=lambda timeout:True)),
    dom=SimpleNamespace(document=document, _elements={}),
    evaluate_js=lambda code:(_ for _ in ()).throw(AssertionError('unbounded pywebview evaluate_js invoked')))
def native_script(code):
    if 'removeEventListener' in code: ready.set()
    return NativeTask(code)
form = SimpleNamespace(FormClosing=Closed(), IsDisposed=False, Disposing=False,
    browser=SimpleNamespace(webview=SimpleNamespace(IsDisposed=False, Disposing=False, ExecuteScriptAsync=native_script)),
    BeginInvoke=lambda action:action())
event_threads=[]
class RecordedThread(threading.Thread):
    def __init__(self, *args, **kwargs): super().__init__(*args, **kwargs); event_threads.append(self)
with tempfile.TemporaryDirectory() as directory:
    source=Path(directory)/'drop.txt'; source.write_text('synthetic')
    with patch.object(app.sys,'platform','win32'), patch.object(app,'_enable_macos_window_material'), \
         patch.object(app,'_MACOS_NATIVE_DROP_HOOK_INSTALLED',False), \
         patch.object(app,'_REQUIRE_NATIVE_DROP_RECORD',False), patch.object(util,'Thread',RecordedThread), \
         patch.object(app,'_windows_drop_script_host',return_value=(form, lambda callback:callback)):
        initializer=threading.Thread(target=app._initialize_desktop_window,args=(window,))
        initializer.start(); initializer.join(2)
        assert not initializer.is_alive()
        worker=window._sjtu_native_drop_worker
        if scenario == 'drop':
            assert ready.wait(2)
            for _ in range(12):
                event={'type':'drop','dataTransfer':{'files':[{'name':source.name,'pywebviewFullPath':str(source)}]}}
                util.js_bridge_call(window,'pywebviewEventHandler',{'event':event,'nodeId':'document'},'eventHandler')
                event_threads[-1].join(2)
                assert not event_threads[-1].is_alive() and not event_threads[-1].daemon
        assert faulted.wait(2)
        assert worker.thread.is_alive() and worker.thread.daemon and worker.pending.qsize() <= 8
        app._initialize_desktop_window(window)
        assert window._sjtu_native_drop_worker is worker
        closed.fire()
        worker.thread.join(2)
        assert not worker.thread.is_alive()
        assert worker.closed.is_set() and not worker.submit('after-close')
        if scenario == 'drop':
            count=worker.pending.qsize()
            util.js_bridge_call(window,'pywebviewEventHandler',{'event':event,'nodeId':'document'},'eventHandler')
            event_threads[-1].join(2)
            assert not event_threads[-1].is_alive() and worker.pending.qsize() == count
        print(json.dumps({'ok':True,'owned_daemon_only':True,'synthetic_only':True}))
'''
        for scenario, parse_json in (("init", "true"), ("drop", "true"), ("init", "false")):
            with self.subTest(scenario=scenario, parse_json=parse_json):
                result = subprocess.run([sys.executable, "-c", script, scenario, parse_json],
                    check=True, capture_output=True, text=True, timeout=12)
                self.assertEqual(json.loads(result.stdout), {"ok": True, "owned_daemon_only": True, "synthetic_only": True})


class WindowsDropScriptSafetyTests(unittest.TestCase):
    class Event(WindowsNativeDropLifecycleTests.Event):
        def __init__(self):
            super().__init__()
            self.value = threading.Event()

        def __isub__(self, handler):
            self.handlers.remove(handler)
            return self

        def is_set(self):
            return self.value.is_set()

        def fire(self):
            self.value.set()
            for handler in list(self.handlers):
                handler()

    @contextmanager
    def native(self, *, mode="success", loaded=True, deferred=False, timeout=5):
        import queue
        import desktop_app as app

        actions, errors = queue.Queue(), []
        closed, closing = self.Event(), self.Event()
        ready, queued, listener_ready = threading.Event(), threading.Event(), threading.Event()
        scripts, tasks, deferred_actions, script_threads = [], [], [], []
        window = SimpleNamespace(events=SimpleNamespace(closed=closed, loaded=threading.Event()),
            dom=SimpleNamespace(_elements={}), evaluate_js=Mock(side_effect=AssertionError("同步桥不应被调用")))
        if loaded:
            window.events.loaded.set()

        class Task:
            def __init__(self, script):
                self.script, self.reads, self.observed = script, 0, threading.Event()
                self.complete = threading.Event()
                if mode != "pending" and not (mode == "listener-pending" and "var handlerId" in script):
                    self.complete.set()

            @property
            def IsCompleted(self): return self.complete.is_set()

            @property
            def IsFaulted(self): return mode == "fault"

            @property
            def IsCanceled(self):
                if mode == "cancel": self.observed.set()
                return mode == "cancel"

            @property
            def Exception(self):
                self.observed.set()
                return RuntimeError("synthetic managed fault")

            @property
            def Result(self):
                self.reads += 1
                if mode in {"fault", "cancel"}: raise RuntimeError("不能读取失败 Task.Result")
                value = ["drop"] if "getOwnPropertyNames" in self.script else "synthetichandler" if "var handlerId" in self.script else None
                return json.dumps(json.dumps(value))

        form = SimpleNamespace(FormClosing=closing, IsDisposed=False, Disposing=False)

        def execute(script):
            if form.IsDisposed: raise RuntimeError("已销毁 native control")
            scripts.append(script)
            script_threads.append(threading.current_thread())
            if mode == "submit-fault":
                ready.set()
                raise RuntimeError("synthetic native submission fault")
            task = Task(script)
            tasks.append(task)
            ready.set()
            if "var handlerId" in script: listener_ready.set()
            return task

        def begin(action):
            queued.set()
            if deferred: deferred_actions.append(action)
            else: actions.put(action)

        form.browser = SimpleNamespace(webview=SimpleNamespace(IsDisposed=False, Disposing=False, ExecuteScriptAsync=execute))
        form.BeginInvoke = begin

        def pump():
            while True:
                action = actions.get()
                if action is None: return
                try: action()
                except BaseException as error: errors.append(error)

        ui = threading.Thread(target=pump, name="synthetic-winforms-ui")
        ui.start()
        worker = app._WindowsNativeDropWorker(window)
        window._sjtu_native_drop_worker = worker
        worker.scripts.timeout = timeout

        def request_close(cancel=False):
            done = threading.Event()
            def close_on_ui():
                try:
                    args = SimpleNamespace(Cancel=cancel)
                    for handler in list(closing.handlers): handler(form, args)
                    if not args.Cancel:
                        form.IsDisposed = True
                        closed.fire()
                finally: done.set()
            actions.put(close_on_ui)
            if not done.wait(2): raise AssertionError("native close 未返还")

        def flush():
            done = threading.Event()
            for action in deferred_actions: actions.put(action)
            deferred_actions.clear()
            actions.put(done.set)
            if not done.wait(2): raise AssertionError("late delegate 未返还")

        try:
            with patch.object(app, "_windows_drop_script_host", return_value=(form, lambda action: action)), \
                 patch.object(app, "_REQUIRE_NATIVE_DROP_RECORD", False):
                worker.start()
                yield SimpleNamespace(window=window, worker=worker, form=form, ready=ready, queued=queued,
                    listener_ready=listener_ready,
                    scripts=scripts, tasks=tasks, ui=ui, script_threads=script_threads,
                    close=request_close, flush=flush, errors=errors)
        finally:
            worker.close()
            actions.put(None)
            ui.join(2)
            self.assertFalse(worker.thread.is_alive())
            self.assertFalse(ui.is_alive())
            self.assertEqual(errors, [])
            window.evaluate_js.assert_not_called()

    def test_close_during_loaded_wait_releases_worker_without_native_submission(self):
        with self.native(loaded=False) as state:
            state.close()
            state.worker.thread.join(2)
            self.assertFalse(state.worker.thread.is_alive())
            self.assertEqual(state.scripts, [])
            state.window.events.loaded.set()
            self.assertFalse(state.worker.submit("late"))
            self.assertEqual(state.window.dom._elements, {})

    def test_close_during_script_wait_returns_and_late_task_cannot_register_listener(self):
        with self.native(mode="pending") as state:
            self.assertTrue(state.ready.wait(2))
            state.close()
            self.assertFalse(state.worker.thread.is_alive())
            self.assertEqual(state.worker.pending.qsize(), 0)
            state.tasks[0].complete.set()
            state.flush()
            self.assertEqual(len(state.scripts), 1)
            self.assertEqual(state.tasks[0].reads, 0)
            self.assertEqual(state.window.dom._elements, {})
            self.assertIsNone(state.worker.scripts.current)
            self.assertIsNone(state.worker.scripts.form)

    def test_queued_ui_delegate_after_close_does_not_touch_disposed_control(self):
        with self.native(deferred=True) as state:
            self.assertTrue(state.queued.wait(2))
            state.close()
            self.assertFalse(state.worker.thread.is_alive())
            state.flush()
            self.assertEqual(state.scripts, [])
            self.assertFalse(state.worker.submit("after-close"))

    def test_close_during_listener_registration_prevents_late_capture_and_cleans_python_listener(self):
        with self.native(mode="listener-pending") as state:
            self.assertTrue(state.listener_ready.wait(2))
            state.close()
            self.assertFalse(state.worker.thread.is_alive())
            state.tasks[-1].complete.set()
            state.flush()
            self.assertEqual(state.window.dom._elements, {})
            self.assertFalse(hasattr(state.window, "_sjtu_drop_handler"))
            self.assertFalse(any("removeEventListener" in script for script in state.scripts))

    def test_native_submission_exception_stays_inside_ui_delegate_and_worker_can_close(self):
        with self.native(mode="submit-fault") as state:
            self.assertTrue(state.ready.wait(2))
            state.close()
            self.assertFalse(state.worker.thread.is_alive())
            self.assertEqual(state.tasks, [])
            self.assertEqual(state.errors, [])

    def test_native_fault_and_cancellation_are_observed_without_result_or_continuation(self):
        for mode in ("fault", "cancel"):
            with self.subTest(mode=mode), self.native(mode=mode) as state:
                self.assertTrue(state.ready.wait(2))
                self.assertTrue(state.tasks[0].observed.wait(2))
                state.close()
                self.assertFalse(state.worker.thread.is_alive())
                self.assertEqual(state.tasks[0].reads, 0)
                self.assertEqual(state.window.dom._elements, {})
                self.assertEqual(state.script_threads, [state.ui])

    def test_never_completed_native_task_has_bounded_wait_and_releases_worker(self):
        with self.native(mode="pending", timeout=0.08) as state:
            self.assertTrue(state.ready.wait(2))
            state.worker.thread.join(2)
            self.assertFalse(state.worker.thread.is_alive())
            self.assertTrue(state.worker.closed.is_set())
            self.assertIsNone(state.worker.scripts.current)
            self.assertEqual(state.tasks[0].reads, 0)

    def test_rejected_exit_keeps_successful_drop_bridge_usable_and_accepted_exit_cleans_it(self):
        with self.native() as state:
            # 完整使用依赖包的 Element 生成事件/注册监听，不用 mock 替换这些步骤。
            completed = threading.Event()
            original = state.form.browser.webview.ExecuteScriptAsync
            def execute(script):
                task = original(script)
                if "synthetic-ready" in script: completed.set()
                return task
            state.form.browser.webview.ExecuteScriptAsync = execute
            state.worker.submit("window.dispatchEvent(new CustomEvent('synthetic-ready'))")
            self.assertTrue(completed.wait(2))
            self.assertTrue(hasattr(state.window, "_sjtu_drop_handler"))
            state.close(cancel=True)
            self.assertFalse(state.worker.closed.is_set())
            self.assertTrue(state.worker.thread.is_alive())
            completed.clear()
            self.assertTrue(state.worker.submit("window.dispatchEvent(new CustomEvent('synthetic-ready'))"))
            self.assertTrue(completed.wait(2))
            self.assertTrue(all(thread is state.ui for thread in state.script_threads))
            state.close()
            self.assertFalse(state.worker.thread.is_alive())
            self.assertFalse(hasattr(state.window, "_sjtu_drop_handler"))
            self.assertEqual(state.window.dom._elements, {})
            self.assertEqual(state.form.FormClosing.handlers, [])


class DesktopMcpStdioTests(unittest.TestCase):
    @patch("desktop_app.sys.frozen", True, create=True)
    @patch("desktop_app.sys.argv", ["app", "--mcp-stdio"])
    def test_windowed_mcp_mode_requires_stdio_streams(self):
        with (
            patch("desktop_app.sys.stdin", None),
            patch("desktop_app.sys.stdout", None),
            patch("sjtu_learning_assistant.helper_stdio.restore_helper_stdio", return_value=False),
            patch("desktop_app._report_startup_error") as report,
            patch("desktop_app.create_database_engine") as create_engine,
        ):
            self.assertEqual(2, main())
        report.assert_not_called()  # CLI pipe failure must not open a desktop dialog.
        create_engine.assert_not_called()


class DesktopBackgroundSyncTests(unittest.TestCase):
    @patch("desktop_app.sys.frozen", True, create=True)
    @patch(
        "desktop_app.sys.argv",
        ["app", "--background-sync", "--email", "student-id"],
    )
    def test_forwards_selected_background_sync_options(self):
        with (
            patch("sync_data_to_db.main", return_value=0) as sync_main,
            patch("desktop_app._configure_desktop_logging") as configure_logging,
        ):
            self.assertEqual(0, main())
        configure_logging.assert_called_once_with()
        sync_main.assert_called_once_with(["--email", "student-id"])


class DesktopSchedulerTests(unittest.TestCase):
    def test_scheduler_repeats_survives_task_error_and_stops(self):
        first_call_failed = threading.Event()
        second_call_completed = threading.Event()
        calls = []

        def task():
            calls.append("called")
            if len(calls) == 1:
                first_call_failed.set()
                raise RuntimeError("ignored")
            second_call_completed.set()

        scheduler = DesktopScheduler(task, interval_seconds=0.01)
        worker = None
        first_observed = False
        second_observed = False
        try:
            scheduler.start()
            worker = scheduler._thread
            scheduler.start()
            self.assertIs(scheduler._thread, worker)
            first_observed = first_call_failed.wait(timeout=5)
            second_observed = second_call_completed.wait(timeout=5)
        finally:
            scheduler.stop()
            worker = scheduler._thread if worker is None else worker
            if worker is not None:
                worker.join(timeout=5)

        self.assertTrue(first_observed, "first task call did not fail within the watchdog")
        self.assertTrue(second_observed, "scheduler did not retry after the first task failure")
        self.assertGreaterEqual(len(calls), 2)
        self.assertIsNotNone(worker)
        self.assertFalse(worker.is_alive(), "scheduler worker remained alive after stop and join")


class IntegrationAuditRegressionTests(unittest.TestCase):
    def test_ai_chat_stream_start_validates_skill_ids(self):
        service = Mock()
        service.ai_chat_stream_start.return_value = {"task": {"id": "task-1"}}
        bridge = DesktopBridge(service)

        valid = bridge.invoke(
            "ai_chat_stream_start",
            {
                "session_id": "session-1",
                "content": "你好",
                "skill_ids": ["course-knowledge", " u-abc123 "],
            },
        )
        self.assertTrue(valid["ok"])
        service.ai_chat_stream_start.assert_called_once_with(
            "session-1",
            "你好",
            "auto",
            "standard",
            None,
            None,
            None,
            skill_ids=["course-knowledge", "u-abc123"],
        )

        service.ai_chat_stream_start.reset_mock()
        empty = bridge.invoke(
            "ai_chat_stream_start",
            {"session_id": "session-1", "content": "你好", "skill_ids": []},
        )
        self.assertTrue(empty["ok"])
        service.ai_chat_stream_start.assert_called_once_with(
            "session-1", "你好", "auto", "standard", None, None, None
        )

        for bad_skill_ids in (
            "bad",
            123,
            [123],
            [""],
            ["   "],
            ["bad\x00id"],
            ["x" * 41],
            [f"s-{i}" for i in range(21)],
        ):
            with self.subTest(skill_ids=bad_skill_ids):
                service.ai_chat_stream_start.reset_mock()
                response = bridge.invoke(
                    "ai_chat_stream_start",
                    {"session_id": "session-1", "content": "你好", "skill_ids": bad_skill_ids},
                )
                self.assertFalse(response["ok"])
                self.assertEqual("operation_failed", response["error"]["code"])
                service.ai_chat_stream_start.assert_not_called()

    def test_bridge_lazy_service_singletons_are_thread_safe(self):
        import time
        from concurrent.futures import ThreadPoolExecutor

        class SlowFake:
            init_count = 0
            lock = threading.Lock()

            def __init__(self, *args, **kwargs):
                time.sleep(0.01)
                with type(self).lock:
                    type(self).init_count += 1

            def dispatch(self, *args, **kwargs):
                return {"ok": True}

            def pending(self):
                return {"items": []}

            def status(self):
                return {"connected": False}

            def has_login(self):
                return False

            def academic_records(self):
                return {"items": []}

        class FakeFacilities(SlowFake):
            init_count = 0
            lock = threading.Lock()

        class FakeShuiyuan(SlowFake):
            init_count = 0
            lock = threading.Lock()

        class FakeMarket(SlowFake):
            init_count = 0
            lock = threading.Lock()

        class FakeJAccount(SlowFake):
            init_count = 0
            lock = threading.Lock()

        class FakeJAccountContent(SlowFake):
            init_count = 0
            lock = threading.Lock()

        class FakeCampusSSO(SlowFake):
            init_count = 0
            lock = threading.Lock()

        service = FakeService()
        service.engine = Mock()
        timetable = SimpleNamespace(jaccount=None)
        bridge = DesktopBridge(service, timetable_service=timetable)

        workers = 6
        with (
            patch("sjtu_learning_assistant.campus_facilities.validate"),
            patch("sjtu_learning_assistant.campus_facilities.CampusFacilitiesService", FakeFacilities),
            patch("sjtu_learning_assistant.shuiyuan.validate"),
            patch("sjtu_learning_assistant.shuiyuan.ShuiyuanService", FakeShuiyuan),
            patch("sjtu_learning_assistant.market_link.MarketSetup", FakeMarket),
            patch("desktop_app.JAccountService", FakeJAccount),
            patch("desktop_app.JAccountContent", FakeJAccountContent),
            patch("desktop_app.CampusSSOService", FakeCampusSSO),
        ):
            def run_concurrent(action, payload):
                barrier = threading.Barrier(workers)

                def call(_):
                    barrier.wait(timeout=5)
                    return bridge.invoke(action, payload)

                with ThreadPoolExecutor(max_workers=workers) as pool:
                    results = list(pool.map(call, range(workers)))
                self.assertTrue(all(item["ok"] for item in results), results)

            run_concurrent("campus_facilities_query", {"action": "rooms"})
            run_concurrent("shuiyuan_status", {})
            run_concurrent("market_pending", {})
            run_concurrent("jaccount_academics", {})
            run_concurrent("campus_sso_status", {})

        self.assertEqual(1, FakeFacilities.init_count)
        self.assertEqual(1, FakeShuiyuan.init_count)
        self.assertEqual(1, FakeMarket.init_count)
        self.assertEqual(1, FakeJAccount.init_count)
        self.assertEqual(1, FakeJAccountContent.init_count)
        self.assertEqual(1, FakeCampusSSO.init_count)
        self.assertIs(timetable.jaccount, bridge._jaccount)

    def test_bridge_new_without_init_initializes_service_lock_and_lazy_getters_concurrently(self):
        import time
        from concurrent.futures import ThreadPoolExecutor

        class SlowFake:
            init_count = 0
            lock = threading.Lock()

            def __init__(self, *args, **kwargs):
                time.sleep(0.01)
                with type(self).lock:
                    type(self).init_count += 1

            def dispatch(self, *args, **kwargs):
                return {"ok": True}

            def pending(self):
                return {"items": []}

            def status(self):
                return {"connected": False}

            def has_login(self):
                return False

            def academic_records(self):
                return {"items": []}

        class FakeFacilities(SlowFake):
            init_count = 0
            lock = threading.Lock()

        class FakeShuiyuan(SlowFake):
            init_count = 0
            lock = threading.Lock()

        class FakeMarket(SlowFake):
            init_count = 0
            lock = threading.Lock()

        class FakeJAccount(SlowFake):
            init_count = 0
            lock = threading.Lock()

        class FakeJAccountContent(SlowFake):
            init_count = 0
            lock = threading.Lock()

        class FakeCampusSSO(SlowFake):
            init_count = 0
            lock = threading.Lock()

        workers = 6
        bare_bridge = DesktopBridge.__new__(DesktopBridge)
        lock_barrier = threading.Barrier(workers)

        def acquire_lock(_):
            lock_barrier.wait(timeout=5)
            return bare_bridge._service_lock()

        with ThreadPoolExecutor(max_workers=workers) as pool:
            locks = list(pool.map(acquire_lock, range(workers)))
        self.assertEqual(1, len({id(lock) for lock in locks}))
        self.assertIs(locks[0], bare_bridge._service_init_lock)

        service = FakeService()
        service.engine = Mock()
        bridge = DesktopBridge.__new__(DesktopBridge)
        bridge._service = service
        bridge._campus_service = lambda: Mock()
        bridge._timetable = SimpleNamespace(jaccount=None)

        with (
            patch("sjtu_learning_assistant.campus_facilities.validate"),
            patch("sjtu_learning_assistant.campus_facilities.CampusFacilitiesService", FakeFacilities),
            patch("sjtu_learning_assistant.shuiyuan.validate"),
            patch("sjtu_learning_assistant.shuiyuan.ShuiyuanService", FakeShuiyuan),
            patch("sjtu_learning_assistant.market_link.MarketSetup", FakeMarket),
            patch("desktop_app.JAccountService", FakeJAccount),
            patch("desktop_app.JAccountContent", FakeJAccountContent),
            patch("desktop_app.CampusSSOService", FakeCampusSSO),
        ):
            def run_concurrent(fn):
                barrier = threading.Barrier(workers)

                def call(_):
                    barrier.wait(timeout=5)
                    return fn()

                with ThreadPoolExecutor(max_workers=workers) as pool:
                    return list(pool.map(call, range(workers)))

            self.assertTrue(all(item["ok"] for item in run_concurrent(lambda: bridge._campus_facilities_query({"action": "rooms"}))))
            self.assertTrue(all(item["ok"] for item in run_concurrent(lambda: bridge._shuiyuan("status", {}))))
            self.assertTrue(all("items" in item for item in run_concurrent(lambda: bridge._market_action("pending", {}))))
            self.assertEqual(1, len({id(item) for item in run_concurrent(bridge._jaccount_service)}))
            self.assertEqual(1, len({id(item) for item in run_concurrent(bridge._campus_sso_service)}))
            self.assertEqual(1, len({id(item) for item in run_concurrent(bridge._jaccount_contents)}))

        self.assertEqual(1, FakeFacilities.init_count)
        self.assertEqual(1, FakeShuiyuan.init_count)
        self.assertEqual(1, FakeMarket.init_count)
        self.assertEqual(1, FakeJAccount.init_count)
        self.assertEqual(1, FakeJAccountContent.init_count)
        self.assertEqual(1, FakeCampusSSO.init_count)
        self.assertIs(bridge._timetable.jaccount, bridge._jaccount)

    @unittest.skipIf(sys.platform == "win32", "POSIX signal handler test")
    def test_shutdown_signal_handler_avoids_logging_inside_signal_handler(self):
        import signal
        from desktop_app import _install_shutdown_signal_handlers

        window = SimpleNamespace(destroy=Mock())
        scheduled = []
        app = SimpleNamespace(isRunning=lambda: True, terminate_=Mock())
        appkit = SimpleNamespace(NSApplication=SimpleNamespace(sharedApplication=lambda: app))
        app_helper = SimpleNamespace(callAfter=lambda callback, *args: scheduled.append((callback, args)))

        with (
            patch("desktop_app.sys.platform", "darwin"),
            patch.dict(
                "sys.modules",
                AppKit=appkit,
                PyObjCTools=SimpleNamespace(AppHelper=app_helper),
            ),
            patch("desktop_app.LOGGER") as logger,
        ):
            restore = _install_shutdown_signal_handlers(window)
            try:
                os.kill(os.getpid(), signal.SIGTERM)
                logger.info.assert_not_called()
                self.assertEqual(1, len(scheduled))
                callback, args = scheduled[0]
                callback(*args)
                logger.info.assert_called_once()
                app.terminate_.assert_called_once_with(None)
            finally:
                restore()
            logger.info.assert_called_once()

    @unittest.skipIf(sys.platform == "win32", "POSIX SIGTERM signal delivery test")
    def test_run_desktop_app_graceful_shutdown_on_sigterm(self):
        import signal
        from contextlib import nullcontext
        from sjtu_learning_assistant.campus_web_automation import CampusWebBroker

        with tempfile.TemporaryDirectory(prefix="sjtu-sigterm-test-") as directory:
            static_index = Path(directory) / "index.html"
            static_index.write_text("<html></html>", encoding="utf-8")
            engine = Mock()
            engine.dialect.name = "postgresql"
            dashboard, learning, scheduler, backup_manager = Mock(), Mock(), Mock(), Mock()
            dashboard.settings_store.load.return_value = SimpleNamespace(mail_account="synthetic")
            window = SimpleNamespace(
                uid="sigterm-window",
                evaluate_js=Mock(),
                destroy=Mock(),
                events=SimpleNamespace(closing=[]),
            )

            def start_and_signal(*_args, **_kwargs):
                os.kill(os.getpid(), signal.SIGTERM)

            webview = SimpleNamespace(
                create_window=Mock(return_value=window),
                start=Mock(side_effect=start_and_signal),
            )
            before_sigterm = signal.getsignal(signal.SIGTERM)
            before_sigint = signal.getsignal(signal.SIGINT)
            broker_patch = (
                nullcontext()
                if isinstance(CampusWebBroker.start, Mock)
                else patch.object(CampusWebBroker, "start", return_value=Mock())
            )

            with (
                patch("desktop_app.APP_SUPPORT_DIR", Path(directory).resolve()),
                patch("desktop_app.sys.platform", "linux"),
                patch.dict("sys.modules", dict(webview=webview)),
                patch("desktop_app.STATIC_INDEX", static_index),
                patch("desktop_app._configure_desktop_logging"),
                patch("desktop_app._install_macos_native_file_drop_hook"),
                patch("desktop_app._install_macos_background_lifecycle"),
                patch("desktop_app._install_recording_asr_quit_guard"),
                patch("desktop_app.create_database_engine", return_value=engine),
                patch("desktop_app.DashboardService", return_value=dashboard),
                patch("desktop_app.DesktopLearningService", return_value=learning),
                patch("desktop_app.BackupManager", return_value=backup_manager),
                patch("desktop_app.DiagnosticBundleService"),
                patch("desktop_app.DesktopBridge"),
                broker_patch,
                patch("desktop_app.TimetableService"),
                patch("desktop_app.DesktopScheduler", return_value=scheduler),
            ):
                code = run_desktop_app()

            self.assertEqual(0, code)
            window.destroy.assert_called_once_with()
            dashboard.close.assert_called_once_with()
            learning.close.assert_called_once_with()
            scheduler.stop.assert_called_once_with()
            engine.dispose.assert_called_once_with()
            self.assertIs(before_sigterm, signal.getsignal(signal.SIGTERM))
            self.assertIs(before_sigint, signal.getsignal(signal.SIGINT))

    def test_ai_chat_sessions_and_stream_start_failure_cleanup(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session
        from sjtu_learning_assistant.ai_tasks import AITaskLedger
        from sjtu_learning_assistant.chat_steering import ChatSteeringControl, create_chat_task
        from sjtu_learning_assistant.dashboard_service import DashboardService
        from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
        from sjtu_learning_assistant.local_settings import SettingsStore
        from sjtu_learning_assistant.models import AITask
        from sjtu_learning_assistant.sensitive_config import SensitiveConfigVault

        with tempfile.TemporaryDirectory(prefix="sjtu-chat-audit-test-") as directory:
            root = Path(directory)
            engine = create_engine(f"sqlite:///{root / 'app.db'}")
            bootstrap_sqlite(engine)
            settings = SettingsStore(root / "settings.json")
            settings.update({"ai_key_saved": True})
            dashboard = DashboardService(
                engine,
                archive_root=root / "archive",
                settings_store=settings,
                ai_key_loader=lambda: "synthetic",
            )
            try:
                session_id = dashboard.ai_chat_new("deepseek-chat", "standard", "general")["id"]
                task, original_id = create_chat_task(
                    dashboard.ai_tasks,
                    {"page_id": "ai-chat"},
                    session_id,
                    "请总结重点。",
                    "deepseek-chat",
                    [],
                )
                task_id = task["task"]["id"]
                dashboard.ai_tasks.claim_execution(task_id)
                dashboard.ai_tasks.start(task_id)
                call_index, allowed = dashboard.ai_tasks.reserve_call(task_id, 400)
                dashboard.ai_tasks.record_call(
                    task_id,
                    call_index,
                    model="deepseek-chat",
                    requested_output_tokens=allowed,
                    response={"usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30}},
                )
                owner = dashboard.ai_tasks.execution_owner(task_id)
                control = ChatSteeringControl(dashboard.ai_tasks, task_id, session_id, original_id)
                control.configure_output_checkpoint(
                    execution_id=owner["execution_id"],
                    model="deepseek-chat",
                    depth="standard",
                    vault=SensitiveConfigVault(),
                )
                control.save_output_checkpoint("已有第一段输出。", continuations=1)
                real_alive = dashboard.ai_tasks._owner_alive
                with patch.object(
                    AITaskLedger,
                    "_owner_alive",
                    staticmethod(lambda payload: False if payload == owner else real_alive(payload)),
                ):
                    dashboard.ai_tasks.release_execution(task_id)

                    # A-08: sidebar sessions list must not report dead-owner tasks as running.
                    sessions_listing = dashboard.ai_chat_sessions()
                    self.assertEqual(1, len(sessions_listing["items"]))
                    self.assertNotEqual("running", sessions_listing["items"][0]["task_state"])

                    # Still resumable after recovery; now fail between claim and launch (A-04).
                    session_state = dashboard.ai_chat_session(session_id)
                    revision = session_state["resumable_output_revision"]
                    self.assertIsNotNone(revision)

                    with patch.object(dashboard.ai_tasks, "get", side_effect=RuntimeError("boom")):
                        with self.assertRaises(RuntimeError):
                            dashboard.ai_chat_stream_start(
                                session_id,
                                "继续",
                                resume_task_id=task_id,
                                resume_revision=revision,
                            )

                new_owner = dashboard.ai_tasks.execution_owner(task_id)
                self.assertIsNotNone(new_owner)
                self.assertFalse(AITaskLedger._owner_alive(new_owner))
                with Session(engine) as session:
                    row = session.get(AITask, task_id)
                    self.assertIsNotNone(row)
                    self.assertEqual("failed", row.status)
            finally:
                dashboard.close()
                engine.dispose()

    def test_local_foundation_ready_accepts_original_archive_local_paths(self):
        from datetime import datetime, timezone
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session
        from sjtu_learning_assistant.course_markdown_sync import CourseMarkdownSync
        from sjtu_learning_assistant.current_term_markdown import (
            CONVERSION_REVISION,
            SOURCE,
            file_fingerprint,
            version_of,
        )
        from sjtu_learning_assistant.dashboard_service import DashboardService
        from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
        from sjtu_learning_assistant.local_settings import LocalSettings, SettingsStore
        from sjtu_learning_assistant.models import Course, CourseFile, SyncState

        with tempfile.TemporaryDirectory(prefix="sjtu-b03-test-") as directory:
            root = Path(directory).resolve()
            archive_root = root / "archive"
            archive_root.mkdir()
            engine = create_engine(f"sqlite:///{root / 'app.db'}")
            bootstrap_sqlite(engine)
            settings_store = SettingsStore(root / "settings.json")
            settings_store.update({"archive_root": str(archive_root)})
            dashboard = DashboardService(engine, archive_root=archive_root, settings_store=settings_store)
            try:
                relative = "学习助手原件/hash0/slides_0.pptx"
                pptx_file = archive_root / relative
                pptx_file.parent.mkdir(parents=True, exist_ok=True)
                pptx_file.write_bytes(b"pptx-placeholder")
                md_relative = "Knowledge Markdown/Current Term/Documents/key0/doc.md"
                md_file = archive_root / md_relative
                md_file.parent.mkdir(parents=True, exist_ok=True)
                md_file.write_text("# Slide Notes\n\nContent\n", encoding="utf-8")

                with Session(engine) as session, session.begin():
                    course = Course(
                        source_id="course-0",
                        name="Course 0",
                        term_name="2026-2027 Fall",
                        raw_data={"term": {"name": "2026-2027 Fall"}},
                    )
                    session.add(course)
                    session.flush()
                    cf = CourseFile(
                        source_id="file-0",
                        course_id=course.id,
                        display_name="slides_0.pptx",
                        filename="slides_0.pptx",
                        size=120 * 1024 * 1024,
                        local_path=str(pptx_file),
                        download_status="downloaded",
                        downloaded_size=120 * 1024 * 1024,
                        last_seen_at=datetime.now(timezone.utc),
                    )
                    session.add(cf)
                    session.flush()
                    fp = file_fingerprint(pptx_file)
                    md_fp = file_fingerprint(md_file)
                    job = {
                        "schema": 1,
                        "root": str(archive_root),
                        "key": "key0",
                        "source_id": cf.source_id,
                        "version": version_of(cf),
                        "state": "complete",
                        "originally_downloaded": False,
                        "original_policy": "local",
                        "original_archive": {
                            "local_path": str(pptx_file),
                            "sha256": fp["sha256"],
                        },
                        "temporary_fingerprint": {"size": fp["size"], "sha256": fp["sha256"]},
                        "md_path": md_relative,
                        "md_fingerprint": md_fp,
                        "assets": {},
                        "conversion_revision": CONVERSION_REVISION,
                    }
                    session.add(
                        SyncState(
                            source=SOURCE,
                            resource="key0",
                            cursor=json.dumps(job, ensure_ascii=False),
                            status="idle",
                        )
                    )

                self.assertTrue(
                    dashboard._local_foundation_ready(archive_root, relative),
                    "expected _local_foundation_ready=True for absolute original_archive.local_path",
                )

                # Also verify _local_foundation_ready handles root-relative original_archive.local_path
                relative_row = {
                    "state": "complete",
                    "originally_downloaded": False,
                    "original_archive": {"local_path": relative},
                }
                with patch(
                    "sjtu_learning_assistant.current_term_markdown.ready_records",
                    return_value=[relative_row],
                ):
                    self.assertTrue(
                        dashboard._local_foundation_ready(archive_root, relative),
                        "expected _local_foundation_ready=True for root-relative original_archive.local_path",
                    )

                # Also verify cross-device original_archive.local_relative succeeds when local_path points elsewhere
                cross_device_row = {
                    "state": "complete",
                    "originally_downloaded": False,
                    "original_archive": {
                        "local_path": f"/Users/other/Archive/{relative}",
                        "local_relative": relative,
                    },
                }
                with patch(
                    "sjtu_learning_assistant.current_term_markdown.ready_records",
                    return_value=[cross_device_row],
                ):
                    self.assertTrue(
                        dashboard._local_foundation_ready(archive_root, relative),
                        "expected _local_foundation_ready=True for cross-device original_archive.local_relative",
                    )

                normalized_relative_row = {
                    "state": "complete",
                    "originally_downloaded": False,
                    "original_archive": {
                        "local_path": f"/Users/other/Archive/{relative}",
                        "local_relative": f"./{relative}",
                    },
                }
                with patch(
                    "sjtu_learning_assistant.current_term_markdown.ready_records",
                    return_value=[normalized_relative_row],
                ):
                    self.assertTrue(
                        dashboard._local_foundation_ready(archive_root, relative),
                        "expected _local_foundation_ready=True when local_relative normalizes to target",
                    )

                mismatched_cross_device_row = {
                    "state": "complete",
                    "originally_downloaded": False,
                    "original_archive": {
                        "local_path": f"/Users/other/Archive/{relative}",
                        "local_relative": "学习助手原件/other/other.pptx",
                    },
                }
                with patch(
                    "sjtu_learning_assistant.current_term_markdown.ready_records",
                    return_value=[mismatched_cross_device_row],
                ):
                    self.assertFalse(
                        dashboard._local_foundation_ready(archive_root, relative),
                        "expected _local_foundation_ready=False when neither local_relative nor local_path matches",
                    )

                # Verify CourseMarkdownSync retains oversize PPTX instead of failing.
                manifest_path = archive_root / "Knowledge Markdown" / "99_System" / "Course-Sync.json"
                manifest_path.parent.mkdir(parents=True, exist_ok=True)
                manifest_path.write_text(
                    json.dumps(
                        {
                            "version": 1,
                            "source_root": str(archive_root),
                            "items": {},
                            "quota": {"day": "2026-11-14", "used": 0},
                        }
                    ),
                    encoding="utf-8",
                )
                sync_worker = CourseMarkdownSync(
                    lambda: LocalSettings(
                        archive_root=str(archive_root),
                        ai_enabled=True,
                        ai_key_saved=True,
                        course_markdown_enabled=True,
                        course_markdown_daily_calls=100,
                    ),
                    lambda: [pptx_file],
                    Mock(),
                    foundation_ready=dashboard._local_foundation_ready,
                )
                with patch("sjtu_learning_assistant.course_markdown_sync.MAX_SOURCE_BYTES", 5):
                    sync_worker.run_once()
                status = sync_worker.status()
                self.assertEqual(1, status["retained"])
                self.assertEqual(0, status["failed"])
                self.assertEqual([], status["issue_items"])
            finally:
                dashboard.close()
                engine.dispose()

    def test_download_cloud_course_original_normalizes_naive_and_aware_timestamps(self):
        from datetime import datetime, timezone
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session
        from sjtu_learning_assistant.cloud_storage import CloudIntegrityError
        from sjtu_learning_assistant.dashboard_service import DashboardService
        from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
        from sjtu_learning_assistant.models import Course, CourseFile

        with tempfile.TemporaryDirectory(prefix="sjtu-b06-test-") as directory:
            root = Path(directory)
            engine = create_engine(f"sqlite:///{root / 'app.db'}")
            bootstrap_sqlite(engine)
            dashboard = DashboardService(engine, archive_root=root / "archive")
            try:
                backed_up = datetime(2026, 5, 1, 8, 0, 0, tzinfo=timezone.utc)
                naive_updated = datetime(2026, 5, 1, 10, 0, 0)
                aware_same = datetime(2026, 5, 1, 10, 0, 0, tzinfo=timezone.utc)
                aware_newer = datetime(2026, 5, 1, 11, 0, 0, tzinfo=timezone.utc)

                with Session(engine) as session, session.begin():
                    course = Course(
                        source_id="c-1",
                        name="Course 1",
                        term_name="2026-2027 Fall",
                        raw_data={},
                    )
                    session.add(course)
                    session.flush()
                    record = CourseFile(
                        source_id="f-1",
                        course_id=course.id,
                        display_name="notes.pdf",
                        filename="notes.pdf",
                        size=1024,
                        source_updated_at=aware_same,
                        downloaded_source_updated_at=naive_updated,
                        cloud_path="2026/Course 1/notes.pdf",
                        cloud_size=1024,
                        cloud_backed_up_at=backed_up,
                        download_sha256="a" * 64,
                        is_active=True,
                        hidden=False,
                        last_seen_at=backed_up,
                    )
                    session.add(record)
                    session.flush()
                    record_id = record.id

                with Session(engine) as session:
                    record = session.get(CourseFile, record_id)
                    session.expunge(record)

                fake_provider = Mock()
                fake_provider.__enter__ = Mock(return_value=fake_provider)
                fake_provider.__exit__ = Mock(return_value=False)

                # Simulate fresh row having mixed naive downloaded_source_updated_at and aware source_updated_at.
                with (
                    patch.object(dashboard, "_cloud_segments", return_value=("2026", "Course 1", "notes.pdf")),
                    patch.object(dashboard, "_cloud_provider", return_value=fake_provider),
                    patch(
                        "sjtu_learning_assistant.streaming_storage.receive_cloud_original",
                        return_value={"ok": True},
                    ) as receive_mock,
                ):
                    orig_get = Session.get

                    def get_mixed(sess, model, ident, **kw):
                        obj = orig_get(sess, model, ident, **kw)
                        if obj is not None and model is CourseFile:
                            obj.downloaded_source_updated_at = naive_updated
                            obj.source_updated_at = aware_same
                        return obj

                    with patch.object(Session, "get", get_mixed):
                        res = dashboard._download_cloud_course_original(record, root / "dl", lambda: False)
                    self.assertEqual({"ok": True}, res)
                    receive_mock.assert_called_once()

                    def get_mismatched(sess, model, ident, **kw):
                        obj = orig_get(sess, model, ident, **kw)
                        if obj is not None and model is CourseFile:
                            obj.downloaded_source_updated_at = naive_updated
                            obj.source_updated_at = aware_newer
                        return obj

                    with patch.object(Session, "get", get_mismatched):
                        with self.assertRaises(CloudIntegrityError):
                            dashboard._download_cloud_course_original(record, root / "dl", lambda: False)
            finally:
                dashboard.close()
                engine.dispose()


if __name__ == "__main__":
    unittest.main()
