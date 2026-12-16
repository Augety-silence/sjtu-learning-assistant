"""WebView2 下载验签的失败隔离以及 Windows 安装行为。"""
from pathlib import Path
import json
import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from scripts import prepare_webview2_runtime as runtime


VALID_SIGNATURE = dict(schema=1, stage="signature", outcome="valid", file_present=True,
                       signature_status="Valid", microsoft_publisher=True, timestamp_present=True, exception_chain=[])


class RuntimePreparationTests(unittest.TestCase):
    def test_signed_bootstrapper_is_published_with_source_and_notice(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "中文 空格"
            with mock.patch.object(runtime, "download_bootstrapper", side_effect=lambda path: path.write_bytes(b"MZ" + b"x" * 2048)), \
                 mock.patch.object(runtime, "verify_signature", return_value=VALID_SIGNATURE) as signature:
                result = runtime.prepare_runtime(destination, Path("verify.ps1"))
            signature.assert_called_once()
            self.assertTrue((destination / "MicrosoftEdgeWebview2Setup.exe").is_file())
            self.assertEqual(result["source"], runtime.DOWNLOAD_URL)
            self.assertEqual(len(result["sha256"]), 64)
            self.assertIn("SmartScreen", (destination / "webview2-notice.txt").read_text(encoding="utf-8-sig"))
            diagnostic = json.loads((destination / "webview2-diagnostic.json").read_text(encoding="utf-8"))
            self.assertEqual(diagnostic["result"], "prepared")
            self.assertEqual(diagnostic["signature"], VALID_SIGNATURE)
            self.assertEqual(diagnostic["size"], 2050)
            self.assertEqual(diagnostic["sha256"], result["sha256"])

    def test_failure_removes_stale_and_unverified_binary(self):
        for failure in (RuntimeError("invalid Microsoft signature"), subprocess.TimeoutExpired("verify", 35)):
            with self.subTest(failure=type(failure).__name__), tempfile.TemporaryDirectory() as directory:
                destination = Path(directory)
                (destination / "MicrosoftEdgeWebview2Setup.exe").write_bytes(b"stale")
                with mock.patch.object(runtime, "download_bootstrapper", side_effect=lambda path: path.write_bytes(b"MZ" + b"x" * 2048)), \
                     mock.patch.object(runtime, "verify_signature", side_effect=failure):
                    with self.assertRaises(type(failure)):
                        runtime.prepare_runtime(destination, Path("verify.ps1"))
                self.assertEqual([path.name for path in destination.iterdir()], ["webview2-diagnostic.json"])

    def test_download_failure_leaves_no_distributable(self):
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(runtime, "download_bootstrapper", side_effect=OSError("network")):
                with self.assertRaises(OSError):
                    runtime.prepare_runtime(Path(directory), Path("verify.ps1"))
            self.assertEqual([path.name for path in Path(directory).iterdir()], ["webview2-diagnostic.json"])

    def test_signature_process_has_deadline_and_argument_boundaries(self):
        with mock.patch.object(runtime.subprocess, "run", return_value=subprocess.CompletedProcess(
                [], 0, json.dumps(VALID_SIGNATURE), "")) as run:
            runtime.verify_signature(Path("中文 空格/bootstrap.exe"), Path("中文 空格/verify.ps1"))
        args, kwargs = run.call_args
        self.assertIn(str(Path("中文 空格/bootstrap.exe").resolve()), args[0])
        self.assertIn(str(Path("中文 空格/verify.ps1").resolve()), args[0])
        self.assertEqual(kwargs["timeout"], 35)
        self.assertTrue(kwargs["check"])
        self.assertEqual(kwargs["encoding"], "utf-8")
        self.assertEqual(kwargs["errors"], "replace")
        self.assertTrue(args[0][0].endswith(str(Path("System32") / "WindowsPowerShell" / "v1.0" / "powershell.exe")))

    def test_signature_process_isolates_only_child_module_path_and_preserves_parent(self):
        variables = {"SystemRoot": r"C:\Trusted Windows", "PSModulePath": "untrusted-pwsh-modules",
                     "PSMODULEPATH": "another-untrusted-value", "WEBVIEW2_PRESERVED": "unchanged"}
        with mock.patch.dict(runtime.os.environ, variables, clear=True), mock.patch.object(runtime.subprocess, "run",
                return_value=subprocess.CompletedProcess([], 0, json.dumps(VALID_SIGNATURE), "")) as run:
            original = dict(runtime.os.environ)
            runtime.verify_signature(Path("中文 空格/bootstrap.exe"), Path("中文 空格/verify.ps1"))
            self.assertEqual(dict(runtime.os.environ), original)
        child = run.call_args.kwargs["env"]
        expected = str(Path(r"C:\Trusted Windows") / "System32" / "WindowsPowerShell" / "v1.0" / "Modules")
        self.assertEqual(child["PSModulePath"], expected)
        self.assertEqual([key for key in child if key.casefold() == "psmodulepath"], ["PSModulePath"])
        self.assertEqual(child["WEBVIEW2_PRESERVED"], "unchanged")
        self.assertEqual([value for key, value in child.items() if key.casefold() == "systemroot"], [r"C:\Trusted Windows"])

    def test_signature_failure_exposes_only_whitelisted_metadata(self):
        for status, publisher in (("NotSigned", True), ("NotTrusted", True), ("HashMismatch", True),
                                  ("UnknownError", True), ("NotSupportedFileFormat", True),
                                  ("Incompatible", True), ("Unknown", True), ("Valid", False)):
            with self.subTest(status=status, publisher=publisher):
                diagnostic = dict(VALID_SIGNATURE, outcome="rejected", signature_status=status,
                                  microsoft_publisher=publisher, timestamp_present=False)
                failure = subprocess.CalledProcessError(1, ["/private/secret-path"],
                    output=json.dumps(diagnostic), stderr="SECRET_TOKEN /private/credential.pem")
                with mock.patch.object(runtime.subprocess, "run", side_effect=failure):
                    with self.assertRaises(runtime.SignatureVerificationError) as caught:
                        runtime.verify_signature(Path("SECRET_TOKEN.exe"), Path("secret.ps1"))
                self.assertEqual(caught.exception.diagnostic, diagnostic)
                self.assertNotIn("SECRET_TOKEN", str(caught.exception))
                self.assertNotIn("private", str(caught.exception))

    def test_untrusted_output_and_exit_status_cannot_authorize_signature(self):
        malformed = ["SECRET_TOKEN /private/path", json.dumps(dict(VALID_SIGNATURE, secret="SECRET_TOKEN")),
                     json.dumps(dict(VALID_SIGNATURE, signature_status="SECRET_TOKEN")),
                     json.dumps(dict(VALID_SIGNATURE, outcome=[])),
                     json.dumps(dict(VALID_SIGNATURE, signature_status=[])),
                     json.dumps(dict(VALID_SIGNATURE, microsoft_publisher="true")),
                     json.dumps(dict(VALID_SIGNATURE, file_present=False)),
                     json.dumps(dict(VALID_SIGNATURE, timestamp_present=None)),
                     json.dumps(dict(VALID_SIGNATURE, schema=True)), "x" * 8193]
        for output in malformed:
            for returncode in (0, 1):
                with self.subTest(output=output[:80], returncode=returncode):
                    response = subprocess.CompletedProcess([], 0, output, "SECRET_TOKEN")
                    failure = subprocess.CalledProcessError(1, ["secret-path"], output=output, stderr="SECRET_TOKEN")
                    with mock.patch.object(runtime.subprocess, "run", return_value=response,
                                           side_effect=failure if returncode else None):
                        with self.assertRaises(runtime.SignatureVerificationError) as caught:
                            runtime.verify_signature(Path("bootstrap.exe"), Path("verify.ps1"))
                    self.assertEqual(caught.exception.diagnostic["outcome"], "invalid_response")
                    self.assertNotIn("SECRET_TOKEN", str(caught.exception))
        with mock.patch.object(runtime.subprocess, "run", side_effect=subprocess.CalledProcessError(
                1, ["secret-path"], output=json.dumps(VALID_SIGNATURE), stderr="SECRET_TOKEN")):
            with self.assertRaises(runtime.SignatureVerificationError) as caught:
                runtime.verify_signature(Path("bootstrap.exe"), Path("verify.ps1"))
        self.assertEqual(caught.exception.diagnostic["outcome"], "invalid_response")

    def test_signature_timeout_and_process_error_are_sanitized(self):
        for failure, outcome in ((subprocess.TimeoutExpired(["SECRET_TOKEN"], 35,
                                    output=b"SECRET_TOKEN", stderr=b"secret-path"), "timeout"),
                                 (OSError("SECRET_TOKEN /private/path"), "process_error")):
            with self.subTest(outcome=outcome), mock.patch.object(runtime.subprocess, "run", side_effect=failure):
                with self.assertRaises(runtime.SignatureVerificationError) as caught:
                    runtime.verify_signature(Path("bootstrap.exe"), Path("verify.ps1"))
            self.assertEqual(caught.exception.diagnostic["outcome"], outcome)
            self.assertNotIn("SECRET_TOKEN", str(caught.exception))

    def test_signature_file_missing_and_api_errors_remain_distinct(self):
        cases = [dict(VALID_SIGNATURE, outcome="file_missing", file_present=False,
                      signature_status=None, microsoft_publisher=None, timestamp_present=None)]
        cases += [dict(VALID_SIGNATURE, outcome=outcome,
                       file_present=None if outcome == "api_file_error" else True,
                       signature_status=None, microsoft_publisher=None, timestamp_present=None)
                  for outcome in sorted(runtime.SIGNATURE_API_ERRORS)]
        for diagnostic in cases:
            with self.subTest(outcome=diagnostic["outcome"]), mock.patch.object(runtime.subprocess, "run",
                    side_effect=subprocess.CalledProcessError(1, ["secret-path"],
                        output=json.dumps(diagnostic), stderr="SECRET_TOKEN")):
                with self.assertRaises(runtime.SignatureVerificationError) as caught:
                    runtime.verify_signature(Path("bootstrap.exe"), Path("verify.ps1"))
            self.assertEqual(caught.exception.diagnostic, diagnostic)

    def test_api_failure_metadata_cannot_claim_known_signature_results(self):
        for outcome in runtime.SIGNATURE_API_ERRORS:
            for changes in (dict(signature_status="Valid"), dict(microsoft_publisher=True),
                            dict(timestamp_present=True), dict(file_present=False),
                            dict(file_present=True if outcome == "api_file_error" else None)):
                with self.subTest(outcome=outcome, changes=changes):
                    diagnostic = dict(VALID_SIGNATURE, outcome=outcome,
                                      file_present=None if outcome == "api_file_error" else True,
                                      signature_status=None, microsoft_publisher=None, timestamp_present=None)
                    diagnostic.update(changes)
                    self.assertIsNone(runtime._signature_diagnostic(json.dumps(diagnostic)))

    def test_lookup_exception_chain_accepts_only_public_types_and_int32_codes(self):
        diagnostic = dict(VALID_SIGNATURE, outcome="api_lookup_error", signature_status=None,
                          microsoft_publisher=None, timestamp_present=None)
        for chain in ([], [dict(type="RuntimeException", hresult=-2146233087)],
                      [dict(type="unknown", hresult=0), dict(type="CryptographicException", hresult=-2146893808),
                       dict(type="IOException", hresult=-2147024891)]):
            with self.subTest(chain=chain):
                expected = dict(diagnostic, exception_chain=chain)
                self.assertEqual(runtime._signature_diagnostic(json.dumps(expected)), expected)
                with mock.patch.object(runtime.subprocess, "run", side_effect=subprocess.CalledProcessError(
                        1, ["SECRET_TOKEN"], output=json.dumps(expected), stderr="SECRET_TOKEN")):
                    with self.assertRaises(runtime.SignatureVerificationError) as caught:
                        runtime.verify_signature(Path("bootstrap.exe"), Path("verify.ps1"))
                self.assertEqual(caught.exception.diagnostic, expected)
                self.assertNotIn("SECRET_TOKEN", str(caught.exception))
        malformed = (None, {}, "RuntimeException", [dict(type="SECRET_TOKEN", hresult=0)],
                     [dict(type="RuntimeException", hresult="-1")], [dict(type="RuntimeException", hresult=True)],
                     [dict(type="RuntimeException", hresult=1.0)], [dict(type="RuntimeException", hresult=2147483648)],
                     [dict(type="RuntimeException", hresult=-2147483649)],
                     [dict(type="RuntimeException", hresult=0, message="SECRET_TOKEN")],
                     [dict(type="RuntimeException", hresult=0)] * 4)
        for chain in malformed:
            with self.subTest(chain=chain):
                self.assertIsNone(runtime._signature_diagnostic(json.dumps(dict(diagnostic, exception_chain=chain))))
        for outcome in ("valid", "rejected", "file_missing", "api_status_error", "api_publisher_error", "api_timestamp_error"):
            self.assertIsNone(runtime._signature_diagnostic(json.dumps(dict(VALID_SIGNATURE, outcome=outcome,
                exception_chain=[dict(type="RuntimeException", hresult=0)]))))

    def test_failure_keeps_safe_download_proof_and_cleans_binary(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            diagnostic = dict(VALID_SIGNATURE, outcome="rejected", signature_status="NotTrusted")
            failure = subprocess.CalledProcessError(1, ["SECRET_TOKEN"], output=json.dumps(diagnostic), stderr="SECRET_TOKEN")
            with mock.patch.object(runtime, "download_bootstrapper", side_effect=lambda path: path.write_bytes(b"MZ" + b"x" * 2048)), \
                 mock.patch.object(runtime.subprocess, "run", side_effect=failure):
                with self.assertRaises(runtime.SignatureVerificationError):
                    runtime.prepare_runtime(destination, Path("SECRET_TOKEN.ps1"))
            self.assertEqual([path.name for path in destination.iterdir()], ["webview2-diagnostic.json"])
            text = (destination / "webview2-diagnostic.json").read_text(encoding="utf-8")
            result = json.loads(text)
            self.assertEqual(result["signature"], diagnostic)
            self.assertEqual(result["size"], 2050)
            self.assertEqual(len(result["sha256"]), 64)
            self.assertEqual(result["result"], "failed")
            self.assertNotIn("SECRET_TOKEN", text)
            self.assertNotIn(directory, text)

    def test_cli_failure_does_not_print_original_exception_or_traceback(self):
        output = io.StringIO()
        with mock.patch.object(sys, "argv", ["prepare", "--destination", "SECRET_TOKEN"]), \
             mock.patch.object(runtime, "prepare_runtime", side_effect=RuntimeError("SECRET_TOKEN /private/path")), \
             mock.patch.object(sys, "stderr", output):
            with self.assertRaises(SystemExit) as caught:
                runtime.main()
        self.assertEqual(caught.exception.code, 1)
        self.assertIn("webview2-diagnostic.json", output.getvalue())
        self.assertNotIn("SECRET_TOKEN", output.getvalue())
        self.assertNotIn("Traceback", output.getvalue())

    def test_https_downgrade_is_rejected(self):
        with self.assertRaises(ValueError):
            runtime.HTTPSRedirectHandler().redirect_request(None, None, 302, "", {}, "http://example.com/runtime.exe")

    def test_download_rejects_oversized_or_non_executable_response(self):
        for data in (b"not an executable" * 100, b"MZ" + b"x" * 2048):
            with self.subTest(data=data[:2]), tempfile.TemporaryDirectory() as directory:
                response = mock.MagicMock()
                response.__enter__.return_value = response
                response.geturl.return_value = "https://download.microsoft.com/runtime.exe"
                response.headers = {"Content-Length": str(runtime.MAX_BYTES + 1)} if data[:2] == b"MZ" else {}
                response.read.side_effect = [data, b""]
                opener = mock.Mock()
                opener.open.return_value = response
                with mock.patch.object(runtime.urllib.request, "build_opener", return_value=opener):
                    with self.assertRaises(ValueError):
                        runtime._download_bootstrapper(Path(directory) / "bootstrap.exe")

    def test_download_has_total_deadline(self):
        with tempfile.TemporaryDirectory() as directory:
            response = mock.MagicMock()
            response.__enter__.return_value = response
            response.geturl.return_value = "https://download.microsoft.com/runtime.exe"
            response.headers = {}
            opener = mock.Mock()
            opener.open.return_value = response
            with mock.patch.object(runtime.urllib.request, "build_opener", return_value=opener), \
                 mock.patch.object(runtime.time, "monotonic", side_effect=[0, runtime.DOWNLOAD_SECONDS + 1]):
                with self.assertRaises(TimeoutError):
                    runtime._download_bootstrapper(Path(directory) / "bootstrap.exe")

    def test_download_requires_legal_declared_size_and_complete_content(self):
        data = b"MZ" + b"x" * 2048
        for declared in ("4096", "1024", "-2050", "+2050", " 2050", "2e3", "２０５０", "0", "", str(runtime.MAX_BYTES + 1)):
            with self.subTest(declared=declared), tempfile.TemporaryDirectory() as directory:
                response = mock.MagicMock()
                response.__enter__.return_value = response
                response.geturl.return_value = "https://download.microsoft.com/runtime.exe"
                response.headers = {"Content-Length": declared}
                response.read.side_effect = [data, b""]
                opener = mock.Mock()
                opener.open.return_value = response
                with mock.patch.object(runtime.urllib.request, "build_opener", return_value=opener):
                    with self.assertRaises(ValueError):
                        runtime._download_bootstrapper(Path(directory) / "bootstrap.exe")

    def test_download_accepts_complete_response_with_or_without_length(self):
        data = b"MZ" + b"x" * 2048
        for headers in ({}, {"Content-Length": str(len(data))}):
            with self.subTest(headers=headers), tempfile.TemporaryDirectory() as directory:
                response = mock.MagicMock()
                response.__enter__.return_value = response
                response.geturl.return_value = "https://download.microsoft.com/runtime.exe"
                response.headers = headers
                response.read.side_effect = [data, b""]
                opener = mock.Mock()
                opener.open.return_value = response
                target = Path(directory) / "bootstrap.exe"
                with mock.patch.object(runtime.urllib.request, "build_opener", return_value=opener):
                    runtime._download_bootstrapper(target)
                self.assertEqual(target.read_bytes(), data)

    def test_download_worker_has_hard_deadline_and_partial_file_is_cleaned(self):
        with tempfile.TemporaryDirectory() as directory:
            def slow_worker(arguments, **kwargs):
                Path(arguments[-1]).write_bytes(b"MZpartial")
                self.assertEqual(kwargs["timeout"], runtime.DOWNLOAD_SECONDS)
                self.assertTrue(kwargs["check"])
                raise subprocess.TimeoutExpired(arguments, kwargs["timeout"])
            with mock.patch.object(runtime.subprocess, "run", side_effect=slow_worker):
                with self.assertRaises(subprocess.TimeoutExpired):
                    runtime.prepare_runtime(Path(directory), Path("verify.ps1"))
            self.assertEqual([path.name for path in Path(directory).iterdir()], ["webview2-diagnostic.json"])

    def test_continuously_active_download_worker_is_killed_and_reaped(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            worker = root / "slow-worker.py"
            pid_path = root / "worker.pid"
            worker.write_text(
                "import os,sys,time\nfrom pathlib import Path\n" +
                "Path(" + repr(str(pid_path)) + ").write_text(str(os.getpid()))\n" +
                "with Path(sys.argv[-1]).open('wb') as output:\n" +
                "    while True:\n        output.write(b'x');output.flush();time.sleep(0.01)\n", encoding="utf-8")
            start = time.monotonic()
            with mock.patch.object(runtime, "__file__", str(worker)), \
                 mock.patch.object(runtime, "DOWNLOAD_SECONDS", 0.5):
                with self.assertRaises(subprocess.TimeoutExpired):
                    runtime.prepare_runtime(root / "output", Path("verify.ps1"))
            self.assertLess(time.monotonic() - start, 5)
            self.assertEqual([path.name for path in (root / "output").iterdir()], ["webview2-diagnostic.json"])
            pid = int(pid_path.read_text())
            if sys.platform != "win32":
                with self.assertRaises(ProcessLookupError):
                    os.kill(pid, 0)
            else:
                import ctypes
                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.OpenProcess.restype = ctypes.c_void_p
                handle = kernel32.OpenProcess(0x1000, False, pid)
                if handle:
                    try:
                        code = ctypes.c_ulong()
                        self.assertTrue(kernel32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code)))
                        self.assertNotEqual(code.value, 259)
                    finally:
                        kernel32.CloseHandle(ctypes.c_void_p(handle))


@unittest.skipUnless(sys.platform == "win32", "需要 Windows PowerShell")
class NativeRuntimeInstallerTests(unittest.TestCase):
    def run_powershell(self, body, *, timeout=15):
        script = Path(__file__).resolve().parents[1] / "scripts" / "install_webview2_runtime.ps1"
        with tempfile.TemporaryDirectory() as directory:
            harness = Path(directory) / "中文 测试.ps1"
            harness.write_text("$ErrorActionPreference = 'Stop'\n. '" + str(script).replace("'", "''") + "'\n" + body, encoding="utf-8-sig")
            return subprocess.run(["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(harness)],
                                  capture_output=True, timeout=timeout)

    def test_existing_runtime_skips_even_missing_bootstrapper(self):
        result = self.run_powershell("function Get-WebView2Version { return '123.0.0.1' }\nfunction Invoke-OwnedProcess { throw 'must not start' }\nInstall-WebView2Runtime 'missing.exe' 'missing.ps1'\n")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_unsigned_and_non_microsoft_signers_are_rejected(self):
        for status, subject in (("NotSigned", "O=Microsoft Corporation"), ("Valid", "CN=Other, O=Other Company, C=US")):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory:
                executable = Path(directory) / "fake.exe"
                executable.write_bytes(b"MZ")
                body = "function Get-AuthenticodeSignature { return [pscustomobject]@{ Status='" + status + "'; SignerCertificate=[pscustomobject]@{ Subject='" + subject + "' }; TimeStamperCertificate=$null } }\n"
                body += "try { Test-MicrosoftSignature '" + str(executable).replace("'", "''") + "'; exit 9 } catch { exit 0 }\n"
                result = self.run_powershell(body)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_native_signature_diagnostics_cover_status_publisher_and_timestamp(self):
        cases = [(status, True, False, "rejected") for status in
                 ("UnknownError", "NotSigned", "HashMismatch", "NotTrusted", "NotSupportedFileFormat", "Incompatible")]
        cases += [("Valid", False, True, "rejected"), ("Valid", True, False, "valid"),
                  ("Valid", True, True, "valid"), ("SECRET_TOKEN", True, True, "rejected")]
        for status, publisher, timestamp, outcome in cases:
            with self.subTest(status=status, publisher=publisher, timestamp=timestamp), tempfile.TemporaryDirectory() as directory:
                executable = Path(directory) / "SECRET_TOKEN.exe"
                executable.write_bytes(b"MZ")
                subject = "CN=SECRET_TOKEN, O=Microsoft Corporation, C=US" if publisher else "CN=SECRET_TOKEN, O=Other Company"
                time_certificate = "[pscustomobject]@{ Subject='SECRET_TIMESTAMP' }" if timestamp else "$null"
                body = "function Get-AuthenticodeSignature { return [pscustomobject]@{ Status='" + status + "'; SignerCertificate=[pscustomobject]@{ Subject='" + subject + "' }; TimeStamperCertificate=" + time_certificate + " } }\n"
                body += "try { $result = Test-MicrosoftSignature '" + str(executable).replace("'", "''") + "'; $result | ConvertTo-Json -Compress } catch { $_.Exception.Data['WebView2SignatureDiagnostic'] | ConvertTo-Json -Compress }\n"
                result = self.run_powershell(body)
                self.assertEqual(result.returncode, 0, result.stderr)
                text = result.stdout.decode("utf-8", errors="replace").lstrip("\ufeff")
                diagnostic = json.loads(text)
                self.assertEqual(diagnostic["outcome"], outcome)
                self.assertEqual(diagnostic["signature_status"], status if status != "SECRET_TOKEN" else "Unknown")
                self.assertEqual(diagnostic["microsoft_publisher"], publisher)
                self.assertEqual(diagnostic["timestamp_present"], timestamp)
                self.assertNotIn("SECRET_TOKEN", text)
                self.assertNotIn("SECRET_TIMESTAMP", text)
                self.assertNotIn(directory, text)
                self.assertEqual(diagnostic["exception_chain"], [])

    def test_native_missing_file_and_api_exception_are_safe_and_distinct(self):
        for body, expected in (("Test-MicrosoftSignature 'SECRET_TOKEN-missing.exe'", "file_missing"),
                               ("function Test-Path { return $true }\nfunction Get-AuthenticodeSignature { throw 'SECRET_TOKEN /private/path' }\nTest-MicrosoftSignature 'SECRET_TOKEN.exe'", "api_lookup_error"),
                               ("function Test-Path { throw 'SECRET_TOKEN /private/path' }\nTest-MicrosoftSignature 'SECRET_TOKEN.exe'", "api_file_error"),
                               ("function Test-Path { return $true }\nfunction Get-AuthenticodeSignature { return [pscustomobject]@{} }\nTest-MicrosoftSignature 'SECRET_TOKEN.exe'", "api_status_error"),
                               ("function Test-Path { return $true }\nfunction Get-AuthenticodeSignature { return [pscustomobject]@{ Status='Valid'; SignerCertificate=[pscustomobject]@{}; TimeStamperCertificate=$null } }\nTest-MicrosoftSignature 'SECRET_TOKEN.exe'", "api_publisher_error"),
                               ("function Test-Path { return $true }\nfunction Get-AuthenticodeSignature { return [pscustomobject]@{ Status='Valid'; SignerCertificate=[pscustomobject]@{ Subject='O=Microsoft Corporation' } } }\nTest-MicrosoftSignature 'SECRET_TOKEN.exe'", "api_timestamp_error")):
            with self.subTest(expected=expected):
                result = self.run_powershell("try {\n" + body + "\nexit 9 } catch { $_.Exception.Data['WebView2SignatureDiagnostic'] | ConvertTo-Json -Compress -Depth 4 }\n")
                self.assertEqual(result.returncode, 0, result.stderr)
                text = result.stdout.decode("utf-8", errors="replace").lstrip("\ufeff")
                diagnostic = json.loads(text)
                self.assertEqual(diagnostic["outcome"], expected)
                self.assertIsNone(diagnostic["signature_status"])
                self.assertIsNone(diagnostic["microsoft_publisher"])
                self.assertIsNone(diagnostic["timestamp_present"])
                if expected == "api_lookup_error":
                    self.assertTrue(diagnostic["exception_chain"])
                    self.assertIsNotNone(runtime._signature_diagnostic(text))
                else:
                    self.assertEqual(diagnostic["exception_chain"], [])
                self.assertNotIn("SECRET_TOKEN", text)
                self.assertNotIn("private", text)
                self.assertEqual(result.stderr, b"")

    def test_native_lookup_exception_chain_is_bounded_and_contains_no_messages(self):
        body = """function Test-Path { return $true }
function Get-AuthenticodeSignature {
    $fourth = [System.Security.Cryptography.CryptographicException]::new('SECRET_FOURTH')
    $third = [System.IO.IOException]::new('SECRET_THIRD', $fourth)
    $second = [System.NotImplementedException]::new('SECRET_SECOND', $third)
    throw [System.InvalidOperationException]::new('SECRET_FIRST /private/credentials.pem', $second)
}
try { Test-MicrosoftSignature 'SECRET_TOKEN.exe'; exit 9 } catch {
    $_.Exception.Data['WebView2SignatureDiagnostic'] | ConvertTo-Json -Compress -Depth 4
}
"""
        result = self.run_powershell(body)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = result.stdout.decode("utf-8", errors="replace").lstrip("\ufeff")
        diagnostic = runtime._signature_diagnostic(text)
        self.assertIsNotNone(diagnostic)
        self.assertEqual(diagnostic["outcome"], "api_lookup_error")
        chain = diagnostic["exception_chain"]
        self.assertEqual(len(chain), 3)
        self.assertIn("unknown", [error["type"] for error in chain])
        self.assertTrue(all(type(error["hresult"]) is int for error in chain))
        self.assertNotIn("SECRET", text)
        self.assertNotIn("private", text)
        self.assertEqual(result.stderr, b"")

    def test_native_python_uses_system_powershell_and_receives_safe_missing_file(self):
        powershell = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        self.assertTrue(powershell.is_file())
        script = Path(__file__).resolve().parents[1] / "scripts" / "install_webview2_runtime.ps1"
        with self.assertRaises(runtime.SignatureVerificationError) as caught:
            runtime.verify_signature(Path("SECRET_TOKEN-missing.exe"), script)
        self.assertEqual(caught.exception.diagnostic["outcome"], "file_missing")
        self.assertNotIn("SECRET_TOKEN", str(caught.exception))

    def test_native_signature_under_polluted_parent_modules_is_valid_for_system_file(self):
        root = Path(os.environ["SystemRoot"])
        executable = root / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        script = Path(__file__).resolve().parents[1] / "scripts" / "install_webview2_runtime.ps1"
        pwsh_modules = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "PowerShell" / "7" / "Modules"
        polluted = str(pwsh_modules) + os.pathsep + os.environ.get("PSModulePath", "")
        with mock.patch.dict(os.environ, {"PSModulePath": polluted}):
            original = dict(os.environ)
            result = runtime.verify_signature(executable, script)
            self.assertEqual(dict(os.environ), original)
        self.assertEqual(result["outcome"], "valid")
        self.assertEqual(result["signature_status"], "Valid")
        self.assertTrue(result["microsoft_publisher"])
        self.assertEqual(result["exception_chain"], [])

    def test_native_unsigned_script_under_polluted_parent_is_rejected_by_signature(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "install_webview2_runtime.ps1"
        pwsh_modules = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "PowerShell" / "7" / "Modules"
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "中文 空格 未签名.ps1"
            target.write_text("# unsigned fixture; never executed\n", encoding="utf-8-sig")
            with mock.patch.dict(os.environ, {"PSModulePath": str(pwsh_modules)}):
                original = dict(os.environ)
                with self.assertRaises(runtime.SignatureVerificationError) as caught:
                    runtime.verify_signature(target, script)
                self.assertEqual(dict(os.environ), original)
        self.assertEqual(caught.exception.diagnostic["outcome"], "rejected")
        self.assertEqual(caught.exception.diagnostic["signature_status"], "NotSigned")
        self.assertFalse(caught.exception.diagnostic["microsoft_publisher"])
        self.assertEqual(caught.exception.diagnostic["exception_chain"], [])

    def test_native_owned_powershell_isolates_child_and_keeps_other_environment(self):
        import base64

        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "owned-environment.json"
            child = r"""$ErrorActionPreference = 'Stop'
$paths = @($env:PSModulePath -split ';')
$builtin = [System.IO.Path]::Combine($PSHOME, 'Modules')
$pwshModules = [System.IO.Path]::Combine([System.IO.Path]::GetDirectoryName((Get-Command pwsh -CommandType Application).Source), 'Modules')
$result = [ordered]@{
    builtin_present = [bool]($paths -contains $builtin)
    polluted_path_absent = [bool]($paths -notcontains 'untrusted-parent-module-path')
    ps7_modules_absent = [bool]($paths -notcontains $pwshModules)
    other_environment_preserved = [bool]($env:WEBVIEW2_PRESERVED -eq 'yes' -and $env:WEBVIEW2_PS7_PROBE -eq $pwshModules)
}
"""
            child += "[System.IO.File]::WriteAllText('" + str(report).replace("'", "''") + "', ($result | ConvertTo-Json -Compress))\n"
            child += "if (-not ($result.builtin_present -and $result.polluted_path_absent -and $result.ps7_modules_absent -and $result.other_environment_preserved)) { exit 23 }\nexit 0\n"
            encoded = base64.b64encode(child.encode("utf-16-le")).decode("ascii")
            body = r"""$native = [System.IO.Path]::Combine($env:SystemRoot, 'System32\WindowsPowerShell\v1.0\powershell.exe')
$pwshModules = [System.IO.Path]::Combine([System.IO.Path]::GetDirectoryName((Get-Command pwsh -CommandType Application).Source), 'Modules')
$polluted = 'untrusted-parent-module-path;' + $pwshModules
$env:PSModulePath = $polluted
$env:WEBVIEW2_PRESERVED = 'yes'
$env:WEBVIEW2_PS7_PROBE = $pwshModules
"""
            body += "Invoke-OwnedProcess $native '-NoLogo -NoProfile -NonInteractive -EncodedCommand " + encoded + "' 10\n"
            body += "if ($env:PSModulePath -ne $polluted) { throw 'parent environment changed' }\n"
            result = self.run_powershell(body)
            self.assertTrue(report.is_file(), "child environment checks did not produce a report")
            checks = json.loads(report.read_text(encoding="utf-8-sig"))
        self.assertEqual(checks, dict(builtin_present=True, polluted_path_absent=True,
                                      ps7_modules_absent=True, other_environment_preserved=True))
        self.assertEqual(result.returncode, 0, "native owned process environment checks failed")

    def test_native_owned_process_nonzero_is_failure(self):
        result = self.run_powershell("try { Invoke-OwnedProcess (Join-Path $env:SystemRoot 'System32\\cmd.exe') '/c exit 23' 2; exit 9 } catch { exit 0 }\n")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_native_owned_process_timeout_is_failure(self):
        result = self.run_powershell("try { Invoke-OwnedProcess (Join-Path $env:SystemRoot 'System32\\WindowsPowerShell\\v1.0\\powershell.exe') '-NoProfile -Command Start-Sleep -Seconds 60' 1; exit 9 } catch { exit 0 }\n")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_signature_worker_failure_never_starts_bootstrapper(self):
        result = self.run_powershell("function Get-WebView2Version { return '' }\nfunction Invoke-OwnedProcess { param($File,$Arguments,$TimeoutSeconds) if ($TimeoutSeconds -ne 30) { exit 9 }; throw 'signature failure' }\ntry { Install-WebView2Runtime 'missing.exe' 'missing.ps1'; exit 8 } catch { exit 0 }\n")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_successful_exit_without_runtime_is_failure(self):
        body = "function Get-WebView2Version { return '' }\nfunction Invoke-OwnedProcess {}\ntry { Install-WebView2Runtime 'missing.exe' 'missing.ps1'; exit 9 } catch { exit 0 }\n"
        result = self.run_powershell(body, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)


@unittest.skipUnless(sys.platform == "win32", "需要 Windows PowerShell")
class NativeSignatureProbeTests(unittest.TestCase):
    def run_probe_powershell(self, body):
        script = Path(__file__).resolve().parents[1] / "scripts" / "diagnose_webview2_signature.ps1"
        with tempfile.TemporaryDirectory() as directory:
            harness = Path(directory) / "中文 诊断.ps1"
            harness.write_text(". '" + str(script).replace("'", "''") + "'\n" + body, encoding="utf-8-sig")
            powershell = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
            result = subprocess.run([str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(harness)],
                                    capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.decode("utf-8", errors="replace").lstrip("\ufeff")

    def test_probe_redacts_paths_credentials_urls_and_pem_before_truncation(self):
        synthetic_pat = "gh" + "p_" + "T" * 32
        synthetic_jwt = "ey" + "J" + "X" * 15 + "." + "Y" * 15 + "." + "Z" * 15
        text = (
            "Native signature API unavailable; controlled=C:\\Temp\\controlled-probe.exe; "
            "runner=C:\\Temp\\private\\nested.bin; quoted='C:\\Users\\SyntheticUser\\Secret Folder\\credentials.pem'; "
            "unix='/Users/alice/private/credentials.pem'; unc='\\\\server\\user\\credential'; "
            "token=SECRET_TOKEN; password='SECRET_PASSWORD'; api_key=SECRET_API; "
            "Authorization: Bearer SECRET_AUTH; url=https://SECRET_USER:SECRET_PASS@example.invalid/path; "
            "key=-----BEGIN " + "PRIVATE KEY-----\nSECRET_PEM\n-----END PRIVATE KEY-----; "
            "pat=" + synthetic_pat + "; jwt=" + synthetic_jwt + "; "
            "Expected native failure remains."
        )
        body = "$value = '" + text.replace("'", "''") + "'\n"
        body += "Protect-WebView2ProbeText $value @('C:\\Temp\\controlled-probe.exe','C:\\Temp\\private') 512 | ConvertTo-Json -Compress\n"
        output = json.loads(self.run_probe_powershell(body))
        self.assertLessEqual(len(output), 512)
        self.assertIn("Native signature API unavailable", output)
        self.assertIn("Expected native failure remains", output)
        for sensitive in ("SECRET", "SyntheticUser", "alice", "credentials.pem", "C:\\", "/Users/", "server", synthetic_pat, synthetic_jwt):
            self.assertNotIn(sensitive, output)

    def test_probe_text_budget_rejects_out_of_range_and_limits_output(self):
        body = """$value = 'token=SECRET_TOKEN; ' + ('Native API unavailable. ' * 2000)
@{
    message = Protect-WebView2ProbeText $value @() 448
    error_id = Protect-WebView2ProbeText $value @() 64
    invalid = $(try { Protect-WebView2ProbeText $value @() 513; 'accepted' } catch { 'rejected' })
} | ConvertTo-Json -Compress
"""
        value = json.loads(self.run_probe_powershell(body))
        self.assertLessEqual(len(value["message"]), 448)
        self.assertLessEqual(len(value["error_id"]), 64)
        self.assertLessEqual(len(value["message"]) + len(value["error_id"]), 512)
        self.assertNotIn("SECRET", json.dumps(value))
        self.assertEqual(value["invalid"], "rejected")

    def test_probe_public_exception_chain_is_bounded_and_scrubs_native_messages(self):
        body = r"""$failure = [System.InvalidOperationException]::new('Native API unavailable; token=SECRET_TOKEN; path=C:\Users\SyntheticUser\credentials.pem')
for ($index = 0; $index -lt 8; $index++) {
    $failure = [System.InvalidOperationException]::new(('Native API unavailable. ' * 100) + '; password=SECRET_PASSWORD', $failure)
}
$record = [System.Management.Automation.ErrorRecord]::new($failure, 'token=SECRET_ID; NativeFailure', [System.Management.Automation.ErrorCategory]::InvalidOperation, $null)
Get-WebView2ProbeError $record @('C:\Users\SyntheticUser\credentials.pem') | ConvertTo-Json -Compress -Depth 8
"""
        value = json.loads(self.run_probe_powershell(body))
        self.assertEqual(len(value["exception_chain"]), 6)
        for item in value["exception_chain"]:
            self.assertRegex(item["type"], r"^(System|Microsoft)\.")
            self.assertIs(type(item["hresult"]), int)
            self.assertGreaterEqual(item["hresult"], -2147483648)
            self.assertLessEqual(item["hresult"], 2147483647)
        self.assertLessEqual(len(value["message"]) + len(value["error_id"]), 512)
        self.assertIn("Native API unavailable", value["message"])
        self.assertNotIn("SECRET", json.dumps(value))
        self.assertNotIn("SyntheticUser", json.dumps(value))
        self.assertNotIn("credentials.pem", json.dumps(value))

    def test_probe_records_hash_and_signature_without_running_executable(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "SECRET-probe.exe"
            target.write_bytes(b"MZ" + b"x" * 64)
            literal = str(target).replace("'", "''")
            body = """function Get-AuthenticodeSignature {
    return [pscustomobject]@{ Status='Valid'; SignerCertificate=[pscustomobject]@{ Subject='CN=SECRET, O=Microsoft Corporation' } }
}
"""
            body += "Get-WebView2ProbeRecord 'bootstrapper' '" + literal + "' @('" + literal + "') | ConvertTo-Json -Compress -Depth 8\n"
            value = json.loads(self.run_probe_powershell(body))
            self.assertEqual(value["outcome"], "queried")
            self.assertTrue(value["file_present"])
            self.assertEqual(value["size"], 66)
            self.assertEqual(len(value["sha256"]), 64)
            self.assertEqual(value["signature_status"], "Valid")
            self.assertTrue(value["microsoft_publisher"])
            self.assertEqual(value["exception_chain"], [])
            self.assertEqual(value["message"], "")
            self.assertNotIn("SECRET", json.dumps(value))
            self.assertNotIn(directory, json.dumps(value))
