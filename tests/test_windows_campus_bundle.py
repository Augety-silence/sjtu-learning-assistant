"""Windows 校园安装包门禁的失败路径；真正 WebView2 由 Windows CI 执行。"""
from __future__ import annotations

import importlib.util
import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("windows_campus_bundle_verifier", ROOT / "scripts" / "verify_windows_campus_bundle.py")
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)


def synthetic_pe(machine=0x8664):
    data = bytearray(128)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 64)
    data[64:68] = b"PE\0\0"
    struct.pack_into("<H", data, 68, machine)
    return data


def passed_report():
    return {"schema_version": 2, "result": "passed", "reason": "ok", "renderer": "edgechromium", "synthetic_only": True, "checks": dict.fromkeys(gate.CHECK_NAMES, True), "diagnostics": {"stage": "complete", "failure_stage": "none", "error_type": "none", "worker_entered": True, "host_resolved": True, "ui_requested": 20, "ui_completed": 20}}


class WindowsCampusBundleTests(unittest.TestCase):
    def test_frozen_report_requires_all_three_real_business_context_checks(self):
        for key in ('business_contexts_created', 'business_windows_independent', 'business_close_isolated'):
            for omitted in (False, True):
                report = passed_report()
                if omitted: report['checks'].pop(key)
                else: report['checks'][key] = False
                with self.assertRaises(ValueError): gate.validate_report(report)

    def test_business_native_trace_preserves_only_fixed_boolean_evidence(self):
        import io
        value = dict(type='windows_campus_business_check', step='first_context_closed', survivor_ready=True,
                     shared_account=True, cookie='synthetic-private', draft='synthetic-private', url='synthetic-private')
        with patch.object(sys, 'stdout', io.StringIO()) as output:
            gate.print_native_checks(json.dumps(value))
        self.assertEqual(dict(type=value['type'], step=value['step'], survivor_ready=True, shared_account=True),
                         json.loads(output.getvalue()))

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="synthetic-windows-campus-package-")
        self.addCleanup(temporary.cleanup)
        self.bundle = Path(temporary.name).resolve() / "package"
        self.bundle.mkdir()
        self.executable = self.bundle / "SJTU Learning Assistant.exe"
        self.executable.write_bytes(synthetic_pe())
        self.paths = (
            "webview/lib/Microsoft.Web.WebView2.Core.dll",
            "webview/lib/Microsoft.Web.WebView2.WinForms.dll",
            "webview/lib/runtimes/win-x64/native/WebView2Loader.dll",
            "pythonnet/runtime/Python.Runtime.dll",
        )
        for relative in self.paths:
            path = self.bundle / "_internal" / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(synthetic_pe())
        script = self.bundle / "_internal/webview/js/api.js"
        script.parent.mkdir(parents=True)
        script.write_text("// synthetic packaged bridge asset", encoding="utf-8")
        (self.bundle / "_internal/python312.dll").write_bytes(synthetic_pe())
        (self.bundle / "_internal/base_library.zip").write_bytes(b"synthetic stdlib archive")
        app = self.bundle / "_internal/sjtu_learning_assistant"
        app.mkdir()
        for name in gate.APPLICATION_JS:
            (app / name).write_text("// synthetic campus transport")
        frontend = self.bundle / "_internal/dashboard-web/dist"
        (frontend / "assets").mkdir(parents=True)
        (frontend / "index.html").write_text('<script src="./assets/index.js"></script><link rel="stylesheet" href="./assets/index.css">')
        (frontend / "assets/index.js").write_text('import "./lazy.js";')
        (frontend / "assets/lazy.js").write_text('export default "synthetic";')
        (frontend / "assets/index.css").write_text("body { color: black }")

    def test_missing_each_required_assembly_or_javascript_fails(self):
        for relative in self.paths + ("webview/js/api.js", "python312.dll", "base_library.zip",
                                       *("sjtu_learning_assistant/" + name for name in gate.APPLICATION_JS),
                                       "dashboard-web/dist/index.html", "dashboard-web/dist/assets/index.js",
                                       "dashboard-web/dist/assets/index.css", "dashboard-web/dist/assets/lazy.js"):
            path = self.bundle / "_internal" / relative
            data = path.read_bytes()
            path.unlink()
            with self.subTest(resource=relative), self.assertRaises(ValueError):
                gate.verify_resources(self.bundle)
            path.write_bytes(data)

    def test_x86_loader_and_text_disguised_as_dll_fail(self):
        loader = self.bundle / "_internal" / self.paths[2]
        loader.write_bytes(synthetic_pe(0x14C))
        with self.assertRaises(ValueError):
            gate.verify_resources(self.bundle)
        loader.write_bytes(synthetic_pe())
        (self.bundle / "_internal" / self.paths[0]).write_text("not a Windows assembly")
        with self.assertRaises(ValueError):
            gate.verify_resources(self.bundle)

    def test_duplicate_python_runtime_fails(self):
        (self.bundle / "_internal/Python.Runtime.dll").write_bytes(synthetic_pe())
        with self.assertRaises(ValueError):
            gate.verify_resources(self.bundle)

    def test_missing_false_non_boolean_or_private_report_fields_fail(self):
        reports = []
        for field, value in (("schema_version", True), ("result", "failed"), ("renderer", "wkwebview"), ("synthetic_only", 1)):
            report = passed_report()
            report[field] = value
            reports.append(report)
        for value in (False, 1, "true"):
            report = passed_report()
            report["checks"]["private_cookie_roundtrip"] = value
            reports.append(report)
        report = passed_report()
        report["checks"].pop("navigation_completed")
        reports.append(report)
        report = passed_report()
        report["cookies"] = "synthetic-private"
        reports.append(report)
        for report in reports:
            with self.subTest(report=report), self.assertRaises(ValueError):
                gate.validate_report(report)

    def test_private_or_incomplete_diagnostics_cannot_claim_success(self):
        for field, value in (("stage", "host_ready"), ("failure_stage", "host_core"), ("error_type", "private-cookie"), ("worker_entered", False), ("host_resolved", False), ("ui_requested", True), ("ui_completed", 19)):
            report = passed_report()
            report["diagnostics"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                gate.validate_report(report)
        report = passed_report()
        report["diagnostics"]["exception_text"] = "private-cookie"
        with self.assertRaises(ValueError):
            gate.validate_report_shape(report)

    def test_actual_frozen_executable_command_and_isolated_environment(self):
        output = self.bundle.parent / "proof.json"

        def run(command, **options):
            self.assertEqual([str(self.executable), "--windows-campus-self-test", "--output"], command[:3])
            self.assertEqual("keyring.backends.fail.Keyring", options["env"]["PYTHON_KEYRING_BACKEND"])
            self.assertEqual("utf-8", options["encoding"])
            self.assertNotIn("OPENAI_API_KEY", options["env"])
            self.assertFalse(Path(options["cwd"]).is_relative_to(self.bundle))
            Path(command[3]).write_text(json.dumps(passed_report()), encoding="utf-8")
            return subprocess.CompletedProcess(command, 0, "synthetic-private stdout", "")

        with patch.object(sys, "platform", "win32"), patch.dict("os.environ", {"OPENAI_API_KEY": "synthetic-private"}):
            proof = gate.verify_bundle(self.executable, output=output, runner=run)
        self.assertEqual("SJTU Learning Assistant.exe", proof["tool"])
        self.assertEqual("passed", proof["native"]["result"])
        self.assertNotIn("synthetic-private", output.read_text())

    def test_failed_process_never_accepts_a_passed_report(self):
        native_output = self.bundle.parent / "native-report.json"
        def run(command, **options):
            Path(command[3]).write_text(json.dumps(passed_report()))
            return subprocess.CompletedProcess(command, 7, "synthetic-private", "synthetic-private")

        with patch.object(sys, "platform", "win32"), self.assertRaisesRegex(ValueError, "进程验收失败"):
            gate.verify_bundle(self.executable, native_output=native_output, runner=run)
        preserved = json.loads(native_output.read_text())
        self.assertEqual(7, preserved["process_returncode"])
        self.assertEqual(set(gate.CHECK_NAMES), set(preserved["native"]["checks"]))

    def test_timeout_and_absent_report_fail_without_output_leak(self):
        def timeout(command, **options):
            raise subprocess.TimeoutExpired(command, 95, "synthetic-private")

        def missing(command, **options):
            return subprocess.CompletedProcess(command, 0, "synthetic-private", "")

        for run in (timeout, missing):
            with self.subTest(run=run), patch.object(sys, "platform", "win32"), self.assertRaises(ValueError) as failure:
                gate.verify_bundle(self.executable, runner=run)
            self.assertNotIn("synthetic-private", str(failure.exception))

    def test_invalid_or_placeholder_report_does_not_produce_proof(self):
        output = self.bundle.parent / "proof.json"

        def run(command, **options):
            Path(command[3]).write_text('{"result":"passed"}')
            return subprocess.CompletedProcess(command, 0, "", "")

        with patch.object(sys, "platform", "win32"), self.assertRaises(ValueError):
            gate.verify_bundle(self.executable, output=output, runner=run)
        self.assertFalse(output.exists())

    def test_non_windows_fails_before_native_execution(self):
        def run(*arguments, **options):
            self.fail("must not run on another OS")

        with patch.object(sys, "platform", "darwin"), self.assertRaises(ValueError):
            gate.verify_bundle(self.executable, runner=run)


class WindowsCampusBuildGateTests(unittest.TestCase):
    def test_spec_keeps_javascript_and_native_runtime_resources(self):
        source = (ROOT / "packaging/windows.spec").read_text(encoding="utf-8")
        self.assertIn('collect_data_files("webview", subdir="js")', source)
        self.assertIn('collect_data_files("webview", subdir="lib")', source)
        self.assertIn('collect_dynamic_libs("webview")', source)
        self.assertIn('distribution("pythonnet")', source)
        self.assertIn('Python.Runtime.dll', source)

    def test_packaged_native_gate_precedes_zip_and_installer(self):
        source = (ROOT / "scripts/build_windows_app.ps1").read_text(encoding="utf-8")
        index = source.index("scripts/verify_windows_campus_bundle.py")
        self.assertLess(source.index("packaging/windows.spec"), index)
        self.assertLess(index, source.index("scripts/package_windows_portable.py"))
        self.assertIn("Windows campus native verification failed", source)

    def test_ci_and_release_have_actual_source_native_preflight(self):
        for name in ("ci.yml", "release.yml"):
            source = (ROOT / ".github/workflows" / name).read_text(encoding="utf-8")
            self.assertIn("sjtu_learning_assistant.windows_campus_self_test", source)


if __name__ == "__main__":
    unittest.main()


def test_captured_native_diagnostics_are_bounded_and_redacted(capsys):
    rows = [dict(type='windows_campus_initial_check', step='navigation_failed',
                 phase='failed', core_present=True, session_ready=False, elapsed_ms=123,
                 url='https://private.invalid/?token=secret', error='private-secret', pending_count=999999),
            dict(type='windows_campus_surface_check', step='window_open', placement='detached',
                 surface_mode='window', popup_count=1, popup_ready=True, window_visible=True)]
    gate.print_native_checks('private-secret\n' + '\n'.join(json.dumps(row) for row in rows))
    output = capsys.readouterr().out
    assert 'private' not in output and 'secret' not in output and '999999' not in output
    actual = [json.loads(line) for line in output.splitlines()]
    assert actual[0]['core_present'] is True and actual[1]['placement'] == 'detached'
