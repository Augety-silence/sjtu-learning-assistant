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


if __name__ == '__main__':
    unittest.main()
