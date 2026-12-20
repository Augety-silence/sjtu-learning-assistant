"""GitHub 签名模式、证书身份和 runner 选择不能静默降级。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.windows_signing_ci import resolve
from tests.test_windows_release_signing import REQUIRED

ROOT = Path(__file__).resolve().parents[1]


class WindowsSigningCITests(unittest.TestCase):
    def test_no_certificate_keeps_hosted_build_explicitly_unsigned(self):
        self.assertEqual(resolve({}), dict(mode="unsigned", runner=["windows-latest"]))
        self.assertEqual(resolve({"SJTU_WINDOWS_SIGNING_MODE": ""}), resolve({}))

    def test_complete_identity_selects_only_the_dedicated_signing_runner(self):
        result = resolve(dict(REQUIRED, SJTU_WINDOWS_SIGNING_RUNNER="self-hosted"))
        self.assertEqual(result, dict(mode="required", runner=["self-hosted", "Windows", "X64", "sjtu-code-signing"]))

    def test_partial_identity_unknown_mode_and_unprovisioned_runner_are_rejected(self):
        for values in (REQUIRED, {"SJTU_WINDOWS_SIGNING_MODE": "require"},
                       {"SJTU_WINDOWS_PUBLISHER_SUBJECT": "CN=Partial"},
                       {"SJTU_WINDOWS_SIGNING_RUNNER": "self-hosted"},
                       dict(REQUIRED, SJTU_WINDOWS_SIGNING_RUNNER="arbitrary-runner"),
                       dict(REQUIRED, SJTU_WINDOWS_SIGNING_RUNNER="self-hosted", SJTU_WINDOWS_CERTIFICATE_SHA1="")):
            with self.subTest(values=values), self.assertRaises(ValueError):
                resolve(values)

    def test_actual_cli_outputs_only_valid_mode_and_json_labels(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "outputs"
            environment = {key: value for key, value in os.environ.items() if not key.startswith("SJTU_WINDOWS_")}
            result = subprocess.run((sys.executable, str(ROOT / "scripts/windows_signing_ci.py"),
                                     "--github-output", str(output)), env=environment, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            fields = dict(line.split("=", 1) for line in output.read_text().splitlines())
            self.assertEqual(fields["windows_signing_mode"], "unsigned")
            self.assertEqual(json.loads(fields["windows_signing_runner"]), ["windows-latest"])

    def test_actual_cli_failure_does_not_write_success_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "outputs"
            environment = {key: value for key, value in os.environ.items() if not key.startswith("SJTU_WINDOWS_")}
            environment.update(REQUIRED)
            result = subprocess.run((sys.executable, str(ROOT / "scripts/windows_signing_ci.py"),
                                     "--github-output", str(output)), env=environment, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(output.exists())

    def test_release_checks_identity_before_packaging_and_keeps_native_publication_gates(self):
        source = (ROOT / ".github/workflows/release.yml").read_text()
        initialize = source.split("  initialize:\n", 1)[1].split("  release-checks:\n", 1)[0]
        build = source.split("  windows-release:\n", 1)[1].split("  macos-release:\n", 1)[0]
        self.assertLess(initialize.index("scripts/windows_signing_ci.py"), initialize.index("Initialize draft only"))
        self.assertIn("fromJSON(needs.initialize.outputs.windows_signing_runner)", build)
        self.assertIn("needs.initialize.outputs.windows_signing_mode", build)
        self.assertLess(build.index("--preflight"), build.index("./scripts/build_windows_app.ps1"))
        self.assertIn("windows-publisher-signatures-${{ github.run_id }}-${{ github.run_attempt }}", build)
        self.assertNotIn("continue-on-error", build)


if __name__ == "__main__":
    unittest.main()
