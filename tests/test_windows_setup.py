"""Setup 门禁参数及执行失败传播。"""
from pathlib import Path
import subprocess
import json
import shutil
import tempfile
import types
import unittest
import re
from unittest import mock
from contextlib import closing
import sqlite3

from scripts.verify_windows_setup import (run_setup, verify_setup, verify_installed_bootstrap,
                                         verify_installed_normal_startup, normal_startup, __version__)


class InstallerPreprocessorTests(unittest.TestCase):
    def test_pascal_character_literals_do_not_start_preprocessor_lines(self):
        # Inno 在 Pascal 编译前预处理全部节，续行行首的 #13 会被当成未知指令。
        script = Path(__file__).resolve().parents[1] / "packaging/windows-installer.iss"
        source = script.read_text(encoding="utf-8-sig")
        code = source.split("[Code]", 1)[1]
        self.assertEqual(re.findall(r"(?m)^\s*#\d[^\r\n]*", code), [])

    def test_manual_upgrade_keeps_stable_identity_previous_directory_and_user_mode(self):
        source = (Path(__file__).resolve().parents[1] / "packaging/windows-installer.iss").read_text(encoding="utf-8-sig")
        setup = source.split("[Setup]", 1)[1].split("[InstallDelete]", 1)[0]
        directives = dict(re.findall(r"(?m)^([A-Za-z]+)=(.+)$", setup))
        self.assertEqual(directives["AppId"], "{{A167694E-E57C-4B43-9272-D97F94658C1D}")
        self.assertEqual(directives["PrivilegesRequired"], "lowest")
        self.assertEqual(directives["PrivilegesRequiredOverridesAllowed"], "dialog")
        self.assertEqual(directives["UsePreviousAppDir"], "yes")
        self.assertEqual(directives["UsePreviousPrivileges"], "yes")
        self.assertEqual(directives["UsePreviousTasks"], "yes")
        self.assertEqual(directives["CloseApplications"], "yes")
        self.assertIn("*.pyd", directives["CloseApplicationsFilter"].split(","))
        self.assertEqual(directives["RestartApplications"], "no")

    def test_installer_only_deletes_program_internal_directory_never_user_profiles(self):
        source = (Path(__file__).resolve().parents[1] / "packaging/windows-installer.iss").read_text(encoding="utf-8-sig")
        install_delete = source.split("[InstallDelete]", 1)[1].split("[Files]", 1)[0]
        self.assertEqual(re.findall(r'Name:\s*"([^"]+)"', install_delete), ["{app}\\_internal"])
        self.assertNotIn("[UninstallDelete]", source)
        self.assertNotRegex(source, r"(?i)\b(?:DelTree|DeleteFile|RegDeleteKeyIncludingSubkeys)\s*\(")
        self.assertIn('Flags: ignoreversion recursesubdirs createallsubdirs', source)

    def test_missing_runtime_cannot_be_silently_authorized(self):
        source = (Path(__file__).resolve().parents[1] / "packaging/windows-installer.iss").read_text(encoding="utf-8-sig")
        prepare = source.split("function PrepareToInstall", 1)[1].split("function CanLaunchApplication", 1)[0]
        self.assertLess(prepare.index("if IsWebView2Installed then exit;"), prepare.index("if WizardSilent then begin"))
        self.assertLess(prepare.index("if WizardSilent then begin"), prepare.index("RuntimeAttempted := True;"))
        silent = prepare.split("if WizardSilent then begin", 1)[1].split("end;", 1)[0]
        self.assertIn("Result :=", silent)
        self.assertIn("exit;", silent)
        self.assertIn("MB_YESNO) <> IDYES", prepare)


def normal_proof(executable_sha="a" * 64, frontend_sha="b" * 64):
    profile = dict(version=__version__, line=".".join(__version__.split(".")[:2]),
        database_seed="empty", sqlite_integrity="ok", sqlite_revision=normal_startup.expected_schema_version(),
        empty_learning_tables=True, settings_json_present=False)
    launch = dict(ok=True, stage="complete", reason="ok", normal_gui_invoked=True,
        argv_no_parameters=True, app_shell=True, bridge_ready=True, real_bridge_readback=True,
        window_and_page_owned=True, normal_closed=True, owned_children_reaped=True, profile=profile)
    clean = dict(launch, executable_sha256=executable_sha, frontend_sha256=frontend_sha,
                 synthetic_only=True, cache_seed="none")
    corrupt = dict(launch, executable_sha256=executable_sha, frontend_sha256=frontend_sha,
        synthetic_only=True, cache_seed="null_after_normal_bootstrap", bootstrap=dict(launch), cache_preserved=True)
    return dict(schema_version=1, check="windows_normal_startup", ok=True, version=__version__,
        stage="complete", reason="ok", executable_sha256=executable_sha, frontend_sha256=frontend_sha,
        scope=dict(synthetic_only=True, real_school_accounts_used=False, paid_operations_requested=False,
                   bridge_actions=["settings_status", "overview"], debug_port_ci_only=True),
        cases={"clean": clean, "corrupt-cache": corrupt})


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

    def test_repeated_setup_uses_installer_registry_directory_without_dir_override(self):
        with mock.patch("scripts.verify_windows_setup.subprocess.run") as run:
            run_setup(Path("安装器 空格.exe"), Path("原安装 目录"), Path("日志 空格.txt"),
                      use_previous_directory=True)
        command = run.call_args.args[0]
        self.assertFalse(any(value.startswith("/DIR=") for value in command))
        self.assertIn("/LOG=日志 空格.txt", command)
        self.assertIn("/NORESTART", command)

    def test_real_install_is_refused_outside_isolated_ci(self):
        with mock.patch.dict("os.environ", {"GITHUB_ACTIONS": "false"}):
            with self.assertRaises(RuntimeError):
                verify_setup(Path("setup.exe"), Path("bundle"), Path("report.json"))

    def exercise_isolated_setup(self, *, mutate_settings=False, gui_failure=False, gui_mutates_settings=False,
                               bootstrap_failure=False, normal_failure=None, normal_mutates_settings=False,
                               ignores_previous_directory=False, uninstall_mutates_settings=False,
                               uninstall_mutates_installed_config=False, uninstall_failure=False,
                               missing_uninstaller=False, uninstall_removed_file=None):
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

            def install(_setup, destination, _log, *, env, use_previous_directory=False):
                # 重建程序资料，保留安装目录的非程序文件；不触碰隔离数据根。
                expected_previous = state.get("installed") is not None
                self.assertEqual(use_previous_directory, expected_previous)
                state["installed"] = destination
                if use_previous_directory:
                    self.assertEqual((destination / "SJTU Learning Assistant.exe").read_bytes(),
                                     b"synthetic previous program bytes")
                if ignores_previous_directory and use_previous_directory:
                    destination = root / "wrong installation directory"
                shutil.rmtree(destination / "_internal", ignore_errors=True)
                shutil.copytree(bundle, destination, dirs_exist_ok=True)
                if not missing_uninstaller:
                    (destination / "unins000.exe").write_bytes(b"synthetic-uninstaller")
                self.assertTrue((Path(env["SJTU_VERSION_ROOT"]) / "version-profiles/2.1/settings.json").is_file())

            def office(arguments, **kwargs):
                if Path(arguments[0]).name == "unins000.exe":
                    if uninstall_failure:
                        raise subprocess.CalledProcessError(1, arguments)
                    if uninstall_mutates_settings:
                        (state["data_root"] / "version-profiles/2.1/settings.json").write_text("{}")
                    if uninstall_mutates_installed_config:
                        (state["installed"] / "version-profiles/2.1/config.json").unlink()
                    if uninstall_removed_file:
                        (state["data_root"] / uninstall_removed_file).unlink()
                    shutil.rmtree(state["installed"] / "_internal", ignore_errors=True)
                    (state["installed"] / "SJTU Learning Assistant.exe").unlink()
                    return subprocess.CompletedProcess(arguments, 0)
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

            def normal(executable, normal_output):
                self.assertEqual(executable.name, "SJTU Learning Assistant.exe")
                self.assertIn("中文安装 目录", str(executable))
                self.assertFalse(normal_output.exists())
                self.assertFalse(normal_output.is_relative_to(state["data_root"]))
                if normal_mutates_settings:
                    (state["data_root"] / "version-profiles/2.1/settings.json").write_text("{}")
                if normal_failure:
                    return normal_failure
                return normal_proof()

            with mock.patch("scripts.verify_windows_setup.sys.platform", "win32"), \
                 mock.patch.dict("os.environ", {"GITHUB_ACTIONS": "true"}), \
                 mock.patch.dict("sys.modules", {"winreg": registry}), \
                 mock.patch("scripts.verify_windows_setup.run_setup", side_effect=install) as install_mock, \
                 mock.patch("scripts.verify_windows_setup.subprocess.run", side_effect=office), \
                 mock.patch("scripts.verify_windows_setup.verify_bundle", side_effect=campus) as campus_mock, \
                 mock.patch("scripts.verify_windows_setup.verify_installed_bootstrap", side_effect=bootstrap) as bootstrap_mock, \
                 mock.patch("scripts.verify_windows_setup.verify_installed_normal_startup", side_effect=normal) as normal_mock:
                if (mutate_settings or gui_failure or gui_mutates_settings or bootstrap_failure or normal_failure
                        or normal_mutates_settings or ignores_previous_directory or uninstall_mutates_settings
                        or uninstall_mutates_installed_config or uninstall_failure or missing_uninstaller
                        or uninstall_removed_file):
                    error = subprocess.CalledProcessError if uninstall_failure else ValueError if gui_failure else RuntimeError
                    with self.assertRaises(error):
                        verify_setup(setup, bundle, output)
                else:
                    verify_setup(setup, bundle, output)
            self.assertEqual(install_mock.call_count, 2)
            campus_mock.assert_called_once()
            if gui_failure:
                bootstrap_mock.assert_not_called()
            else:
                bootstrap_mock.assert_called_once()
            if gui_failure or bootstrap_failure:
                normal_mock.assert_not_called()
            else:
                normal_mock.assert_called_once()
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
        self.assertTrue(report["installed_normal_startup_check"])
        self.assertTrue(report["installed_main_invoked"])
        self.assertTrue(report["installed_backend_check"])
        self.assertTrue(report["data_preserved_after_normal_startup"])
        self.assertEqual(report["installed_normal_startup_proof"], normal_proof())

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

    def test_installed_normal_startup_failure_preserves_safe_proof_and_fails_setup(self):
        proof = normal_startup.failure_report("environment", "timeout")
        report = self.exercise_isolated_setup(normal_failure=proof)
        self.assertFalse(report["ok"])
        self.assertTrue(report["installed_campus_check"])
        self.assertTrue(report["installed_bootstrap_check"])
        self.assertFalse(report["installed_normal_startup_check"])
        self.assertFalse(report["installed_main_invoked"])
        self.assertFalse(report["installed_backend_check"])
        self.assertEqual(report["installed_normal_startup_proof"], proof)

    def test_failed_normal_close_cannot_be_reported_as_installed_backend_success(self):
        proof = normal_proof()
        proof["ok"] = False
        proof["cases"]["clean"]["normal_closed"] = False
        report = self.exercise_isolated_setup(normal_failure=proof)
        self.assertTrue(report["installed_main_invoked"])
        self.assertFalse(report["installed_backend_check"])
        self.assertFalse(report["ok"])

    def test_configuration_is_checked_after_installed_normal_startup(self):
        report = self.exercise_isolated_setup(normal_mutates_settings=True)
        self.assertTrue(report["installed_normal_startup_check"])
        self.assertFalse(report["configuration_preserved"])
        self.assertFalse(report["data_preserved_after_normal_startup"])
        self.assertFalse(report["ok"])

    def test_ignored_previous_directory_cannot_pass_using_unchanged_first_install(self):
        report = self.exercise_isolated_setup(ignores_previous_directory=True)
        self.assertFalse(report["resources_match"])
        self.assertFalse(report["obsolete_internal_removed"])
        self.assertFalse(report["ok"])

    def test_uninstall_mutating_user_settings_fails_saved_report(self):
        report = self.exercise_isolated_setup(uninstall_mutates_settings=True)
        self.assertFalse(report["configuration_preserved"])
        self.assertFalse(report["ok"])

    def test_uninstall_deleting_non_program_configuration_fails_saved_report(self):
        report = self.exercise_isolated_setup(uninstall_mutates_installed_config=True)
        self.assertFalse(report["non_program_files_preserved"])
        self.assertFalse(report["ok"])

    def test_uninstaller_failure_is_not_reported_as_success(self):
        report = self.exercise_isolated_setup(uninstall_failure=True)
        self.assertFalse(report["ok"])

    def test_missing_uninstaller_cannot_skip_required_preservation_check(self):
        report = self.exercise_isolated_setup(missing_uninstaller=True)
        self.assertFalse(report["ok"])

    def test_uninstall_deleting_credentials_or_browser_profile_fails_saved_report(self):
        for relative_path in ("credentials/setup-test-encrypted.bin", "campus-browser/Default/Preferences"):
            with self.subTest(relative_path=relative_path):
                report = self.exercise_isolated_setup(uninstall_removed_file=relative_path)
                self.assertFalse(report["configuration_preserved"])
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


class InstalledNormalStartupTests(unittest.TestCase):
    def exercise(self, *, change=None, process_failure=None, returncode=0, mutate=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = root / "中文安装 目录" / "学习助手"
            frontend = bundle / "_internal/dashboard-web/dist"
            (frontend / "assets").mkdir(parents=True)
            application = bundle / "SJTU Learning Assistant.exe"
            application.write_bytes(b"synthetic-installed-executable")
            index = frontend / "index.html"
            index.write_text('<!doctype html><script src="assets/app.js"></script>', encoding="utf-8")
            resource = frontend / "assets/app.js"
            resource.write_text("synthetic-react-resource", encoding="utf-8")
            output = root / "normal-proof.json"
            expected = normal_proof(normal_startup.file_hash(application), normal_startup.file_hash(index))
            if change:
                change(expected)
            process = mock.Mock()
            process.wait.return_value = returncode
            if process_failure:
                process.wait.side_effect = [process_failure, -9]
            supervisor = normal_startup.supervise_worker

            def spawn(command, **kwargs):
                self.assertEqual(command, [normal_startup.sys.executable,
                    str(Path(normal_startup.__file__).resolve()), "--bundle", str(bundle),
                    "--output", str(output), "--worker"])
                self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
                self.assertEqual(kwargs["stdout"], subprocess.DEVNULL)
                self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
                output.write_text(json.dumps(expected), encoding="utf-8")
                if mutate == "executable":
                    application.write_bytes(b"changed-after-launch")
                if mutate == "index":
                    index.write_text("changed-after-launch", encoding="utf-8")
                return process

            def controlled(command, result):
                return supervisor(command, result, popen=spawn)

            with mock.patch("scripts.verify_windows_setup.sys.platform", "win32"), \
                 mock.patch.dict("os.environ", {"GITHUB_ACTIONS": "true"}), \
                 mock.patch.object(normal_startup, "supervise_worker", side_effect=controlled) as runner:
                proof = verify_installed_normal_startup(application, output)
            runner.assert_called_once()
            self.assertEqual(process.wait.call_args_list[0], mock.call(timeout=115))
            if process_failure:
                process.kill.assert_called_once_with()
                self.assertEqual(process.wait.call_args_list[-1], mock.call(timeout=4))
            else:
                process.kill.assert_not_called()
            return proof, expected

    def test_installed_executable_reuses_complete_owned_worker_proof(self):
        proof, expected = self.exercise()
        self.assertEqual(proof, expected)
        self.assertTrue(proof["ok"])
        self.assertTrue(proof["cases"]["clean"]["argv_no_parameters"])
        self.assertTrue(proof["cases"]["corrupt-cache"]["bootstrap"]["normal_closed"])
        self.assertTrue(proof["cases"]["corrupt-cache"]["cache_preserved"])

    def test_incomplete_or_wrong_native_success_is_rejected_by_existing_supervisor(self):
        changes = (
            lambda value: value["cases"].pop("corrupt-cache"),
            lambda value: value["cases"]["clean"].update(normal_closed=False),
            lambda value: value["cases"]["clean"].update(window_and_page_owned=False),
            lambda value: value["cases"]["clean"].update(real_bridge_readback=False),
            lambda value: value["cases"]["corrupt-cache"]["bootstrap"].update(argv_no_parameters=False),
            lambda value: value["cases"]["corrupt-cache"].update(cache_preserved=False),
            lambda value: value["scope"].update(real_school_accounts_used=True),
            lambda value: value.update(version="0.0.0"),
        )
        for change in changes:
            with self.subTest(change=change):
                proof, _ = self.exercise(change=change)
                self.assertFalse(proof["ok"])

    def test_installed_hash_mismatch_and_post_launch_changes_are_rejected(self):
        def wrong_hash(value):
            value["executable_sha256"] = "c" * 64
            for case in value["cases"].values():
                case["executable_sha256"] = "c" * 64
        def wrong_frontend(value):
            value["frontend_sha256"] = "d" * 64
            for case in value["cases"].values():
                case["frontend_sha256"] = "d" * 64
        for change, mutate in ((wrong_hash, None), (wrong_frontend, None),
                               (None, "executable"), (None, "index")):
            with self.subTest(mutate=mutate, change=change):
                proof, _ = self.exercise(change=change, mutate=mutate)
                self.assertFalse(proof["ok"])
                self.assertEqual((proof["stage"], proof["reason"]), ("resources", "resources_changed"))

    def test_timeout_reaps_owned_worker_and_rejects_preexisting_success(self):
        proof, _ = self.exercise(process_failure=subprocess.TimeoutExpired("synthetic", 115))
        self.assertEqual(proof, normal_startup.failure_report("environment", "timeout"))

    def test_nonzero_worker_cannot_claim_installed_normal_success(self):
        proof, _ = self.exercise(returncode=2)
        self.assertFalse(proof["ok"])

    def test_invalid_inputs_and_non_ci_are_refused_before_worker(self):
        with tempfile.TemporaryDirectory() as directory, \
             mock.patch.object(normal_startup, "supervise_worker") as worker:
            root = Path(directory)
            application = root / "installed" / "SJTU Learning Assistant.exe"
            application.parent.mkdir()
            application.write_bytes(b"synthetic")
            output = root / "result.json"
            with mock.patch.dict("os.environ", {"GITHUB_ACTIONS": "false"}):
                with self.assertRaises(RuntimeError):
                    verify_installed_normal_startup(application, output)
            with mock.patch("scripts.verify_windows_setup.sys.platform", "win32"), \
                 mock.patch.dict("os.environ", {"GITHUB_ACTIONS": "true"}):
                for candidate, result in ((Path("app.exe"), output), (application, Path("relative.json")),
                        (application, application.parent / "report.json"), (root / "missing.exe", output)):
                    with self.subTest(candidate=candidate, result=result), self.assertRaises(ValueError):
                        verify_installed_normal_startup(candidate, result)
                output.write_text("keep", encoding="utf-8")
                with self.assertRaises(ValueError):
                    verify_installed_normal_startup(application, output)
                self.assertEqual(output.read_text(), "keep")
            worker.assert_not_called()

    def test_unexpected_worker_exception_is_safely_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            application = root / "installed" / "SJTU Learning Assistant.exe"
            application.parent.mkdir()
            application.write_bytes(b"synthetic")
            frontend = application.parent / "_internal/dashboard-web/dist"
            frontend.mkdir(parents=True)
            (frontend / "index.html").write_text("synthetic-index", encoding="utf-8")
            with mock.patch("scripts.verify_windows_setup.sys.platform", "win32"), \
                 mock.patch.dict("os.environ", {"GITHUB_ACTIONS": "true"}), \
                 mock.patch.object(normal_startup, "supervise_worker", side_effect=RuntimeError("Bearer private-token /private/user")):
                proof = verify_installed_normal_startup(application, root / "result.json")
            self.assertEqual(proof, normal_startup.failure_report("environment", "unexpected_failure"))
            self.assertNotIn("private-token", json.dumps(proof))
