"""Windows 发布身份不能由配置、无效签名或旧报告冒充。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile
import unittest
from unittest import mock

from scripts import windows_release_signing as signing


SUBJECT = "CN=Test Publisher, O=Test Publisher, C=CN"
THUMBPRINT = "A" * 40
REQUIRED = {
    "SJTU_WINDOWS_SIGNING_MODE": "required",
    "SJTU_WINDOWS_CERTIFICATE_SHA1": THUMBPRINT,
    "SJTU_WINDOWS_PUBLISHER_SUBJECT": SUBJECT,
}


def native_record(data=b"test-final-executable", signed=True):
    return dict(schema=1, sha256=hashlib.sha256(data).hexdigest(),
        signature_status="Valid" if signed else "NotSigned",
        signer_subject=SUBJECT if signed else "", signer_thumbprint=THUMBPRINT if signed else "",
        timestamp_present=signed, signtool_verified=signed)


class WindowsSigningPolicyTests(unittest.TestCase):
    def test_unsigned_identity_preflight_never_accesses_certificate_or_signs(self):
        with mock.patch.object(signing.subprocess, "run") as run:
            result = signing.check_identity({})
        self.assertFalse(result["identity_ready"])
        self.assertEqual(result["mode"], "unsigned")
        run.assert_not_called()

    def test_required_identity_preflight_requires_matching_native_certificate(self):
        record = dict(schema=1, mode="required", identity_ready=True, signer_subject=SUBJECT,
                      signer_thumbprint=THUMBPRINT, certificate_chain_verified=True,
                      smartscreen_reputation="not-measured")
        with mock.patch.object(signing.sys, "platform", "win32"), \
             mock.patch.object(signing.shutil, "which", return_value="pwsh.exe"), \
             mock.patch.object(signing.subprocess, "run", return_value=subprocess.CompletedProcess(
                 [], 0, stdout=json.dumps(record))) as run:
            self.assertEqual(signing.check_identity(REQUIRED), record)
            self.assertIn("-CheckIdentity", run.call_args.args[0])
            self.assertNotIn("-TargetFile", run.call_args.args[0])
        for updates in ({"identity_ready": False}, {"signer_subject": "CN=Wrong"},
                        {"certificate_chain_verified": False}, {"identity_ready": 1}):
            with self.subTest(updates=updates), mock.patch.object(signing.sys, "platform", "win32"), \
                 mock.patch.object(signing, "native_command", return_value=["pwsh.exe"]), \
                 mock.patch.object(signing.subprocess, "run", return_value=subprocess.CompletedProcess(
                     [], 0, stdout=json.dumps(dict(record, **updates)))), self.assertRaises(ValueError):
                signing.check_identity(REQUIRED)

    def test_final_verification_uses_verify_only_and_does_not_sign_again(self):
        with mock.patch.object(signing.shutil, "which", return_value="pwsh.exe"):
            command = signing.native_command(Path("app.exe"), signing.signing_config(REQUIRED), verify_only=True)
        self.assertIn("-VerifyOnly", command)
        self.assertIn("-TargetFile", command)
        self.assertNotIn("-CheckIdentity", command)

    def test_unsigned_default_is_explicit_and_never_guarantees_reputation(self):
        config = signing.signing_config({})
        report = signing.validate_native_record(native_record(signed=False), config,
                                               native_record()["sha256"])
        self.assertEqual(report["trust_status"], "unsigned")
        self.assertFalse(report["publisher_verified"])
        self.assertEqual(report["smartscreen_reputation"], "not-measured")

    def test_partial_or_typo_configuration_cannot_silently_fall_back(self):
        for env in ({"SJTU_WINDOWS_CERTIFICATE_SHA1": THUMBPRINT},
                    {"SJTU_WINDOWS_SIGNING_MODE": "require"},
                    {"SJTU_WINDOWS_SIGNING_MODE": "required"},
                    dict(REQUIRED, SJTU_WINDOWS_CERTIFICATE_SHA1="bad")):
            with self.subTest(env=env), self.assertRaises(ValueError):
                signing.signing_config(env)

    def test_signing_arguments_are_structured_and_contain_no_password(self):
        config = signing.signing_config(REQUIRED)
        file = Path("C:/中文 空格/app.exe")
        with mock.patch.object(signing.shutil, "which", return_value="pwsh.exe"):
            command = signing.native_command(file, config)
        self.assertIn(str(file), command)
        self.assertIn(SUBJECT, command)
        self.assertNotIn("/p", command)
        self.assertEqual(command[command.index("-Thumbprint") + 1], THUMBPRINT)

    def test_unsafe_timestamp_and_tool_values_are_rejected(self):
        for updates in ({"SJTU_WINDOWS_TIMESTAMP_URL": "https://user:secret@timestamp.example"},
                        {"SJTU_WINDOWS_TIMESTAMP_URL": "file:///tmp/tsa"},
                        {"SJTU_WINDOWS_TIMESTAMP_URL": "https://timestamp.example/\n"},
                        {"SJTU_WINDOWS_SIGNTOOL_PATH": "cmd.exe"}):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                signing.signing_config(dict(REQUIRED, **updates))

    def test_valid_pinned_signature_is_verified_but_not_a_reputation_promise(self):
        native = native_record()
        result = signing.validate_native_record(native, signing.signing_config(REQUIRED), native["sha256"])
        self.assertTrue(result["publisher_verified"])
        self.assertEqual(result["trust_status"], "signed-and-verified")
        self.assertEqual(result["smartscreen_reputation"], "not-measured")

    def test_unsigned_wrong_identity_bad_signature_and_missing_timestamp_fail(self):
        cases = [native_record(signed=False)]
        for updates in ({"signature_status": "HashMismatch"}, {"signer_subject": "CN=Other"},
                        {"signer_thumbprint": "B" * 40}, {"timestamp_present": False},
                        {"signtool_verified": False}, {"timestamp_present": "true"}):
            cases.append(dict(native_record(), **updates))
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ValueError):
                signing.validate_native_record(case, signing.signing_config(REQUIRED), native_record()["sha256"])

    def test_unpinned_signature_is_not_a_verified_publisher(self):
        native = native_record()
        report = signing.validate_native_record(native, {"mode": "unsigned"}, native["sha256"])
        self.assertFalse(report["publisher_verified"])
        self.assertEqual(report["trust_status"], "signed-unpinned")

    def test_final_byte_mismatch_or_inconsistent_unsigned_record_is_rejected(self):
        with self.assertRaises(ValueError):
            signing.validate_native_record(native_record(), signing.signing_config(REQUIRED), "b" * 64)
        forged = dict(native_record(signed=False), timestamp_present=True)
        with self.assertRaises(ValueError):
            signing.validate_native_record(forged, {"mode": "unsigned"}, forged["sha256"])

    def test_process_error_removes_previous_success_and_has_no_failed_report(self):
        with tempfile.TemporaryDirectory() as folder:
            file, output = Path(folder) / "app.exe", Path(folder) / "result.json"
            file.write_bytes(b"test-final-executable")
            output.write_text('{"publisher_verified": true}')
            with mock.patch.object(signing.sys, "platform", "win32"), \
                 mock.patch.object(signing, "native_command", return_value=["pwsh.exe"]), \
                 mock.patch.object(signing.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "pwsh")):
                with self.assertRaises(RuntimeError):
                    signing.verify_file(file, output, REQUIRED)
            self.assertFalse(output.exists())

    def test_incomplete_signing_config_clears_previous_success_report(self):
        with tempfile.TemporaryDirectory() as folder:
            file, output = Path(folder) / "app.exe", Path(folder) / "result.json"
            file.write_bytes(b"test-final-executable")
            output.write_text('{"publisher_verified": true}')
            with mock.patch.object(signing.sys, "platform", "win32"), self.assertRaises(ValueError):
                signing.verify_file(file, output, {"SJTU_WINDOWS_CERTIFICATE_SHA1": THUMBPRINT})
            self.assertFalse(output.exists())

    def test_report_is_bound_to_actual_final_file_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            file, output = Path(folder) / "app.exe", Path(folder) / "result.json"
            file.write_bytes(b"test-final-executable")
            completed = subprocess.CompletedProcess([], 0, stdout=json.dumps(native_record()))
            with mock.patch.object(signing.sys, "platform", "win32"), \
                 mock.patch.object(signing, "native_command", return_value=["pwsh.exe"]), \
                 mock.patch.object(signing.subprocess, "run", return_value=completed) as run:
                report = signing.verify_file(file, output, REQUIRED)
                self.assertEqual(report, json.loads(output.read_text()))
                self.assertEqual(report["size"], file.stat().st_size)
                self.assertEqual(run.call_args.kwargs["timeout"], 180)
                self.assertTrue(run.call_args.kwargs["check"])
                file.write_bytes(b"modified after report")
                with self.assertRaises(ValueError):
                    signing.verify_file(file, output, REQUIRED)
            self.assertFalse(output.exists())


@unittest.skipUnless(sys.platform == "win32", "需要真实 Windows Authenticode API")
class WindowsNativeSigningTests(unittest.TestCase):
    def test_missing_certificate_identity_preflight_cannot_pass(self):
        with self.assertRaises(RuntimeError):
            signing.check_identity(dict(REQUIRED, SJTU_WINDOWS_CERTIFICATE_SHA1="0" * 40))

    def test_self_signed_identity_is_rejected_and_temporary_certificate_removed(self):
        shell = shutil.which("pwsh.exe") or shutil.which("powershell.exe")
        create = ("$c=New-SelfSignedCertificate -Type CodeSigningCert -Subject 'CN=SJTU Signing Test Only' "
                  "-CertStoreLocation 'Cert:\\CurrentUser\\My'; "
                  "@{subject=$c.Subject;thumbprint=$c.Thumbprint}|ConvertTo-Json -Compress")
        value = subprocess.run((shell, "-NoProfile", "-NonInteractive", "-Command", create),
                               check=True, capture_output=True, text=True, timeout=45)
        identity = json.loads(value.stdout)
        thumbprint = identity["thumbprint"]
        self.assertRegex(thumbprint, "^[0-9A-F]{40}$")
        try:
            env = dict(REQUIRED, SJTU_WINDOWS_CERTIFICATE_SHA1=thumbprint,
                       SJTU_WINDOWS_PUBLISHER_SUBJECT=identity["subject"])
            with self.assertRaises(RuntimeError):
                signing.check_identity(env)
        finally:
            subprocess.run((shell, "-NoProfile", "-NonInteractive", "-Command",
                            "Remove-Item -LiteralPath 'Cert:\\CurrentUser\\My\\" + thumbprint + "' -Force -DeleteKey"),
                           check=True, capture_output=True, text=True, timeout=30)

    def test_real_unsigned_mode_only_reads_the_executable_and_records_actual_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            executable = Path(folder) / "中文 空格.exe"
            shutil.copyfile(sys.executable, executable)
            before = executable.read_bytes()
            report = signing.verify_file(executable, Path(folder) / "result.json", {})
            self.assertEqual(report["sha256"], hashlib.sha256(before).hexdigest())
            self.assertEqual(executable.read_bytes(), before)
            self.assertFalse(report["publisher_verified"])
            self.assertIn(report["signature_status"], {"Valid", "NotSigned"})

    def test_absent_pinned_certificate_cannot_create_a_verified_release(self):
        with tempfile.TemporaryDirectory() as folder:
            executable, output = Path(folder) / "app.exe", Path(folder) / "result.json"
            shutil.copyfile(sys.executable, executable)
            env = dict(REQUIRED, SJTU_WINDOWS_CERTIFICATE_SHA1="0" * 40)
            with self.assertRaises(RuntimeError):
                signing.verify_file(executable, output, env)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
