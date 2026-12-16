"""Setup 门禁参数及执行失败传播。"""
from pathlib import Path
import subprocess
import json
import shutil
import tempfile
import types
import unittest
from unittest import mock
from contextlib import closing
import sqlite3

from scripts.verify_windows_setup import run_setup, verify_setup, verify_installed_bootstrap, __version__


class WindowsSetupTests(unittest.TestCase):
    def test_real_setup_preserves_unicode_argument_boundaries_and_is_bounded(self):
        with mock.patch("scripts.verify_windows_setup.subprocess.run") as run:
            run_setup(Path("安装器 空格.exe"), Path("中文 目录"), Path("日志 空格.txt"))
        args, kwargs = run.call_args
        self.assertIn("/DIR=中文 目录", args[0])
        self.assertEqual(kwargs["timeout"], 420)
        self.assertTrue(kwargs["check"])

    def test_setup_failure_propagates(self):
        with mock.patch("scripts.verify_windows_setup.subprocess.run", side_effect=subprocess.CalledProcessError(1, "setup")):
            with self.assertRaises(subprocess.CalledProcessError):
                run_setup(Path("setup.exe"), Path("app"), Path("log"))

    def test_real_install_is_refused_outside_isolated_ci(self):
        with mock.patch.dict("os.environ", {"GITHUB_ACTIONS": "false"}):
            with self.assertRaises(RuntimeError):
                verify_setup(Path("setup.exe"), Path("bundle"), Path("report.json"))

    def exercise_isolated_setup(self, *, mutate_settings=False, gui_failure=False, gui_mutates_settings=False,
                               bootstrap_failure=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            setup = root / "setup.exe"
            setup.write_bytes(b"synthetic")
            bundle = root / "bundle"
            (bundle / "_internal").mkdir(parents=True)
            (bundle / "SJTU Learning Assistant.exe").write_bytes(b"synthetic-executable")
            (bundle / "_internal" / ".hidden").write_bytes(b"hidden-resource")
            output = root / "report.json"
            state = {}
            registry = types.SimpleNamespace(HKEY_CURRENT_USER=1, HKEY_LOCAL_MACHINE=2,
                KEY_WOW64_32KEY=512, KEY_WOW64_64KEY=256, KEY_READ=1,
                OpenKey=mock.Mock(side_effect=FileNotFoundError))

            def install(_setup, destination, _log, *, env):
                # 重建程序资料，保留安装目录的非程序文件；不触碰隔离数据根。
                shutil.rmtree(destination / "_internal", ignore_errors=True)
                shutil.copytree(bundle, destination, dirs_exist_ok=True)
                self.assertTrue((Path(env["SJTU_VERSION_ROOT"]) / "version-profiles/2.1/settings.json").is_file())

            def office(arguments, **kwargs):
                data_root = Path(kwargs["env"]["SJTU_VERSION_ROOT"])
                state["data_root"] = data_root
                if mutate_settings:
                    (data_root / "version-profiles/2.1/settings.json").write_text("{}")
                Path(arguments[-1]).write_text(json.dumps({"ok": True, "production_writes": 0}))
                return subprocess.CompletedProcess(arguments, 0)

            def campus(executable):
                self.assertEqual(executable.name, "SJTU Learning Assistant.exe")
                self.assertIn("中文安装 目录", str(executable))
                if gui_failure:
                    raise ValueError("Windows 原生校园浏览器进程验收失败")
                if gui_mutates_settings:
                    (state["data_root"] / "version-profiles/2.1/settings.json").write_text("{}")
                return {"check": "windows_campus_browser", "returncode": 0, "native": {"result": "passed"}}

            def bootstrap(executable, cold_root, _output):
                self.assertEqual(executable.name, "SJTU Learning Assistant.exe")
                self.assertNotEqual(cold_root, state["data_root"])
                self.assertFalse(cold_root.exists())
                if bootstrap_failure:
                    raise RuntimeError("安装后 bootstrap 失败。")
                return {"normal_gui_invoked": False, "sqlite_integrity": "ok"}

            with mock.patch("scripts.verify_windows_setup.sys.platform", "win32"), \
                 mock.patch.dict("os.environ", {"GITHUB_ACTIONS": "true"}), \
                 mock.patch.dict("sys.modules", {"winreg": registry}), \
                 mock.patch("scripts.verify_windows_setup.run_setup", side_effect=install) as install_mock, \
                 mock.patch("scripts.verify_windows_setup.subprocess.run", side_effect=office), \
                 mock.patch("scripts.verify_windows_setup.verify_bundle", side_effect=campus) as campus_mock, \
                 mock.patch("scripts.verify_windows_setup.verify_installed_bootstrap", side_effect=bootstrap) as bootstrap_mock:
                if mutate_settings or gui_failure or gui_mutates_settings or bootstrap_failure:
                    with self.assertRaises(ValueError if gui_failure else RuntimeError):
                        verify_setup(setup, bundle, output)
                else:
                    verify_setup(setup, bundle, output)
            self.assertEqual(install_mock.call_count, 2)
            campus_mock.assert_called_once()
            if gui_failure:
                bootstrap_mock.assert_not_called()
            else:
                bootstrap_mock.assert_called_once()
            return json.loads(output.read_text())

    def test_installed_validation_uses_real_profile_shape_and_preserves_files(self):
        report = self.exercise_isolated_setup()
        self.assertTrue(report["ok"])
        self.assertTrue(report["data_preserved_after_first_install"])
        self.assertTrue(report["data_preserved_after_second_install"])
        self.assertTrue(report["configuration_preserved"])
        self.assertTrue(report["data_preserved_after_office"])
        self.assertTrue(report["installed_campus_check"])
        self.assertTrue(report["installed_bootstrap_check"])
        self.assertTrue(report["non_program_files_preserved"])
        self.assertTrue(report["resources_match"])
        self.assertTrue(report["obsolete_internal_removed"])

    def test_installed_application_mutating_config_fails_validation(self):
        report = self.exercise_isolated_setup(mutate_settings=True)
        self.assertFalse(report["ok"])
        self.assertFalse(report["configuration_preserved"])

    def test_installed_native_gui_failure_propagates_and_reports_failure(self):
        report = self.exercise_isolated_setup(gui_failure=True)
        self.assertFalse(report["ok"])
        self.assertFalse(report["installed_campus_check"])

    def test_configuration_is_checked_again_after_installed_native_gui(self):
        report = self.exercise_isolated_setup(gui_mutates_settings=True)
        self.assertTrue(report["data_preserved_after_office"])
        self.assertTrue(report["installed_campus_check"])
        self.assertFalse(report["configuration_preserved"])
        self.assertFalse(report["ok"])

    def test_installed_bootstrap_failure_propagates_and_reports_failure(self):
        report = self.exercise_isolated_setup(bootstrap_failure=True)
        self.assertTrue(report["installed_campus_check"])
        self.assertFalse(report["installed_bootstrap_check"])
        self.assertFalse(report["ok"])


class InstalledBootstrapTests(unittest.TestCase):
    def exercise(self, *, report_change=None, metadata_version=None, revision="0022",
                 missing_database=False, process_failure=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            application = root / "中文安装 目录" / "SJTU Learning Assistant.exe"
            cold = root / "首次启动 空白资料根"
            output = root / "result.json"
            application.parent.mkdir()
            application.write_bytes(b"synthetic")
            line = ".".join(__version__.split(".")[:2])

            def child(arguments, **kwargs):
                self.assertEqual(arguments, [str(application), "--version-compat-check", str(output),
                                           "--root", str(cold), "--step", "read"])
                self.assertFalse(cold.exists())
                self.assertEqual(kwargs["timeout"], 120)
                self.assertTrue(kwargs["check"])
                env = kwargs["env"]
                self.assertEqual(env["SJTU_VERSION_ROOT"], str(cold))
                self.assertEqual(env["SJTU_APP_SUPPORT_DIR"], str(cold))
                self.assertIn(str(cold), env["SJTU_DATABASE_URL"])
                self.assertEqual(env["PYTHON_KEYRING_BACKEND"], "keyring.backends.fail.Keyring")
                self.assertNotIn("OPENAI_API_KEY", env)
                self.assertNotIn("SJTU_UNSAFE_SETTING", env)
                self.assertNotIn("https_proxy", env)
                for key in ("USERPROFILE", "APPDATA", "LOCALAPPDATA"):
                    self.assertTrue(Path(env[key]).is_relative_to(root))
                if process_failure:
                    raise process_failure
                profile = cold / "version-profiles" / line
                profile.mkdir(parents=True)
                value = {"version": __version__, "line": line, "created": True, "database_seed": "empty",
                         "storage": "encrypted_local_file", "system_keychain_accessed": False,
                         "probe_present": False, "probe_is_updated": False, "original_profile_preserved": True}
                value.update(report_change or {})
                output.write_text(json.dumps(value), encoding="utf-8")
                (profile / "profile.json").write_text(json.dumps({"format": 1, "line": line,
                    "version": metadata_version or __version__, "database_seed": "empty",
                    "original_profile_preserved": True}), encoding="utf-8")
                if not missing_database:
                    database = profile / "data" / "app.db"
                    database.parent.mkdir()
                    with closing(sqlite3.connect(database)) as connection:
                        connection.execute("CREATE TABLE alembic_version(version_num TEXT)")
                        connection.execute("INSERT INTO alembic_version VALUES(?)", (revision,))
                        connection.commit()
                return subprocess.CompletedProcess(arguments, 0)

            with mock.patch.dict("os.environ", {"OPENAI_API_KEY": "synthetic", "SJTU_UNSAFE_SETTING": "synthetic",
                                                 "https_proxy": "http://127.0.0.1:9"}), \
                 mock.patch("scripts.verify_windows_setup.subprocess.run", side_effect=child) as runner:
                if report_change or metadata_version or revision != "0022" or missing_database or process_failure:
                    with self.assertRaises(type(process_failure) if process_failure else ValueError):
                        verify_installed_bootstrap(application, cold, output)
                    proof = None
                else:
                    proof = verify_installed_bootstrap(application, cold, output)
            runner.assert_called_once()
            return proof

    def test_cold_root_executes_existing_read_cli_and_checks_sqlite(self):
        proof = self.exercise()
        self.assertTrue(proof["profile_created"])
        self.assertEqual(proof["sqlite_integrity"], "ok")
        self.assertEqual(proof["sqlite_revision"], "0022")
        self.assertFalse(proof["normal_gui_invoked"])

    def test_unsafe_or_wrong_runtime_report_is_rejected(self):
        for change in ({"version": "0.0.0"}, {"line": "2.0"}, {"created": False},
                       {"database_seed": "compatible_snapshot"}, {"storage": "system_keyring"},
                       {"system_keychain_accessed": True}, {"system_keychain_accessed": 0},
                       {"probe_present": True}, {"probe_is_updated": True}, {"original_profile_preserved": False}):
            with self.subTest(change=change):
                self.exercise(report_change=change)

    def test_database_or_profile_mismatch_is_rejected(self):
        for kwargs in ({"metadata_version": "0.0.0"}, {"revision": "0016"}, {"missing_database": True}):
            with self.subTest(kwargs=kwargs):
                self.exercise(**kwargs)

    def test_child_nonzero_and_timeout_are_propagated(self):
        for error in (subprocess.CalledProcessError(3, "synthetic"), subprocess.TimeoutExpired("synthetic", 120)):
            with self.subTest(error=type(error).__name__):
                self.exercise(process_failure=error)

    def test_existing_data_root_is_rejected_before_running_child(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch("scripts.verify_windows_setup.subprocess.run") as runner:
            root = Path(directory)
            (root / "sentinel").write_text("keep", encoding="utf-8")
            with self.assertRaises(ValueError):
                verify_installed_bootstrap(root / "app.exe", root, root / "result.json")
            self.assertEqual((root / "sentinel").read_text(), "keep")
            runner.assert_not_called()

    def test_relative_or_existing_report_is_rejected_before_running_child(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch("scripts.verify_windows_setup.subprocess.run") as runner:
            root = Path(directory)
            existing = root / "existing.json"
            existing.write_text("keep", encoding="utf-8")
            for output in (Path("relative.json"), existing):
                with self.subTest(output=output), self.assertRaises(ValueError):
                    verify_installed_bootstrap(root / "app.exe", root / "new cold", output)
            self.assertEqual(existing.read_text(), "keep")
            runner.assert_not_called()
