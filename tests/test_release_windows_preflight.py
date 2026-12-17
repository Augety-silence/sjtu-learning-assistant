"""Windows 真 ACL 与原生窗口先行门禁的顺序和执行上限。"""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ReleaseWindowsPreflightTests(unittest.TestCase):
    def setUp(self):
        source = (ROOT / '.github/workflows/release.yml').read_text()
        self.preflight = source.split('  windows-preflight:\n', 1)[1].split('  windows-release:\n', 1)[0]
        self.name = 'Windows browser ACL recovery and native working-area checks'
        self.step = self.preflight.split('      - name: ' + self.name + '\n', 1)[1].split('      - name:', 1)[0]

    def test_parallel_packaging_cannot_publish_without_native_preflight(self):
        source = (ROOT / '.github/workflows/release.yml').read_text()
        build = source.split('  windows-release:\n', 1)[1].split('  macos-release:\n', 1)[0]
        publish = source.split('  publish-release:\n', 1)[1].split('  publish-macos-zip:\n', 1)[0]
        self.assertIn('needs: initialize', build)
        self.assertIn('needs: [initialize, release-checks, windows-preflight, windows-release, macos-release]', publish)
        for job in ('release-checks', 'windows-preflight', 'windows-release', 'macos-release'):
            self.assertIn("needs." + job + ".result == 'success'", publish)
        self.assertNotIn('continue-on-error', publish)

    def test_medium_token_is_a_bounded_native_gate_with_preserved_report(self):
        source = (ROOT / '.github/workflows/release.yml').read_text()
        build = source.split('  windows-release:\n', 1)[1].split('  macos-release:\n', 1)[0]
        step = build.split('      - name: Verify no-argument EXE under a restricted Medium token\n', 1)[1].split('      - name:', 1)[0]
        self.assertIn('timeout-minutes: 5', step)
        self.assertIn('scripts/verify_windows_medium_startup.py', step)
        self.assertIn('$PSNativeCommandUseErrorActionPreference = $true', step)
        self.assertNotIn('continue-on-error', step)
        self.assertIn('build/windows-medium-startup.json', build.split('      - name: Preserve frozen Windows campus native checks', 1)[1])
        fallback = build.split('      - name: Verify real EXE recovery from an unwritable old WebView2 directory\n', 1)[1].split('      - name:', 1)[0]
        self.assertIn("if: ${{ !cancelled() && steps.windows_build.conclusion == 'success' }}", fallback)
        self.assertNotIn('continue-on-error', fallback)
        self.assertNotIn('medium', fallback)
        self.assertIn('id: windows_build', build.split('      - name: Preserve frozen candidate', 1)[0])

    def test_acl_and_native_checks_run_before_migration_and_full_suite(self):
        position = self.preflight.index(self.name)
        self.assertLess(position, self.preflight.index('Check local credentials, startup and Wiki path migration first'))
        self.assertLess(position, self.preflight.index('Full Windows tests without packaging'))
        self.assertIn('python -m pytest -vv -o faulthandler_timeout=120 tests', self.preflight)

    def test_dedicated_step_is_bounded_and_propagates_native_command_errors(self):
        self.assertIn('timeout-minutes: 3', self.step)
        self.assertIn('shell: pwsh', self.step)
        self.assertIn('$ErrorActionPreference = "Stop"', self.step)
        self.assertIn('$PSNativeCommandUseErrorActionPreference = $true', self.step)
        self.assertIn('python -m pytest -vv -o faulthandler_timeout=30', self.step)

    def test_actual_storage_acl_and_native_geometry_files_are_all_executed(self):
        for name in ('tests/test_windows_browser_storage.py', 'tests/test_windows_browser_storage_acl.py', 'tests/test_windows_window_geometry.py'):
            self.assertIn(name, self.step)
        self.assertNotIn('continue-on-error', self.step)
        self.assertNotIn('if:', self.step)


    def test_runtime_installer_and_diagnostics_fail_before_full_packaging(self):
        name = 'Windows runtime installer and setup argument checks'
        step = self.preflight.split('      - name: ' + name + '\n', 1)[1].split('      - name:', 1)[0]
        self.assertLess(self.preflight.index(name), self.preflight.index('Full Windows tests without packaging'))
        self.assertIn('timeout-minutes: 5', step)
        self.assertIn('$PSNativeCommandUseErrorActionPreference = $true', step)
        for file in ('tests/test_webview2_runtime.py', 'tests/test_windows_setup.py', 'tests/test_windows_startup_error.py', 'tests/test_windows_runtime_startup_error.py', 'tests/test_windows_campus_startup_feedback.py'):
            self.assertIn(file, step)
        self.assertNotIn('continue-on-error', step)
        self.assertNotIn('if:', step)


if __name__ == '__main__':
    unittest.main()
