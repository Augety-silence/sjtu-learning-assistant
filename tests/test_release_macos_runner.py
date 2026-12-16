"""原生 Mac 托管 runner 选择的白名单与同 run 门禁契约。"""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ReleaseMacosRunnerTests(unittest.TestCase):
    def setUp(self):
        self.source = (ROOT / '.github/workflows/release.yml').read_text()
        self.option = self.source.split('      macos_runner:\n', 1)[1].split('      replace_published:\n', 1)[0]
        self.initialize = self.source.split('  initialize:\n', 1)[1].split('  release-checks:\n', 1)[0]
        self.mac = self.source.split('  macos-release:\n', 1)[1].split('  publish-release:\n', 1)[0]

    def test_choice_has_only_two_hosted_labels_and_defaults_to_15(self):
        self.assertIn('type: choice', self.option)
        self.assertIn('default: macos-15', self.option)
        choices = tuple(line.strip()[2:] for line in self.option.splitlines() if line.strip().startswith('- '))
        self.assertEqual(('macos-15', 'macos-26'), choices)
        self.assertNotIn('self-hosted', self.mac)
        self.assertNotIn('macos-latest', self.mac)

    def test_tag_push_uses_15_and_dispatch_selection_is_validated(self):
        self.assertIn("github.event_name == 'workflow_dispatch' && inputs.macos_runner || 'macos-15'", self.initialize)
        self.assertIn('case "$MACOS_RUNNER_SELECTION" in', self.initialize)
        self.assertIn('macos-15|macos-26) ;;', self.initialize)
        self.assertIn('exit 1 ;;', self.initialize)
        self.assertIn('macos_runner: ${{ steps.identity.outputs.macos_runner }}', self.initialize)

    def test_runs_on_uses_two_constants_instead_of_raw_input(self):
        self.assertIn("runs-on: ${{ needs.initialize.outputs.macos_runner == 'macos-26' && 'macos-26' || 'macos-15' }}", self.mac)
        self.assertNotIn('runs-on: ${{ inputs.macos_runner }}', self.source)
        self.assertNotIn('runs-on: ${{ needs.initialize.outputs.macos_runner }}', self.source)
        self.assertIn('needs: initialize', self.mac)
        self.assertIn('scripts/prepare_release_evidence.py --platform macos', self.mac)
        self.assertIn('SJTU-release-evidence-macos-${{ github.run_id }}-${{ github.run_attempt }}', self.mac)

    @unittest.skipIf(sys.platform == 'win32', '白名单在 Ubuntu 初始化执行；Windows 保留静态契约验证。')
    def test_invalid_runner_is_rejected_by_the_actual_shell_whitelist(self):
        beginning = self.initialize.split('          case "$MACOS_RUNNER_SELECTION" in\n', 1)[1].split('          esac\n', 1)[0]
        guard = 'case "$MACOS_RUNNER_SELECTION" in\n' + beginning + 'esac\n'
        for label, accepted in (('macos-15', True), ('macos-26', True), ('self-hosted', False), ('macos-26-large', False), ('macos-99', False), ('macos-26; echo injected', False)):
            result = subprocess.run(('bash', '-c', guard), env={'PATH': '/usr/bin:/bin', 'MACOS_RUNNER_SELECTION': label}, capture_output=True, text=True)
            with self.subTest(label=label):
                self.assertEqual(accepted, result.returncode == 0)

    def test_same_run_native_and_publisher_requirements_remain(self):
        publisher = self.source.split('  publish-release:\n', 1)[1].split('  publish-macos-zip:\n', 1)[0]
        for job in ('initialize', 'release-checks', 'windows-release', 'macos-release'):
            self.assertIn("needs." + job + ".result == 'success'", publisher)
        self.assertIn('--release-run "$GITHUB_RUN_ID" --run-attempt "$GITHUB_RUN_ATTEMPT"', publisher)
        self.assertIn('default: false', self.source.split('      use_local_macos:\n', 1)[1].split('  push:\n', 1)[0])


if __name__ == '__main__':
    unittest.main()
