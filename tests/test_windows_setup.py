"""Setup 门禁参数及执行失败传播。"""
from pathlib import Path
import subprocess
import json
import shutil
import tempfile
import types
import unittest
from unittest import mock

from scripts.verify_windows_setup import run_setup, verify_setup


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

    def exercise_isolated_setup(self, *, mutate_settings=False, gui_failure=False, gui_mutates_settings=False):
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

            with mock.patch("scripts.verify_windows_setup.sys.platform", "win32"), \
                 mock.patch.dict("os.environ", {"GITHUB_ACTIONS": "true"}), \
                 mock.patch.dict("sys.modules", {"winreg": registry}), \
                 mock.patch("scripts.verify_windows_setup.run_setup", side_effect=install) as install_mock, \
                 mock.patch("scripts.verify_windows_setup.subprocess.run", side_effect=office), \
                 mock.patch("scripts.verify_windows_setup.verify_bundle", side_effect=campus) as campus_mock:
                if mutate_settings or gui_failure or gui_mutates_settings:
                    with self.assertRaises(ValueError if gui_failure else RuntimeError):
                        verify_setup(setup, bundle, output)
                else:
                    verify_setup(setup, bundle, output)
            self.assertEqual(install_mock.call_count, 2)
            campus_mock.assert_called_once()
            return json.loads(output.read_text())

    def test_installed_validation_uses_real_profile_shape_and_preserves_files(self):
        report = self.exercise_isolated_setup()
        self.assertTrue(report["ok"])
        self.assertTrue(report["data_preserved_after_first_install"])
        self.assertTrue(report["data_preserved_after_second_install"])
        self.assertTrue(report["configuration_preserved"])
        self.assertTrue(report["data_preserved_after_office"])
        self.assertTrue(report["installed_campus_check"])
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
