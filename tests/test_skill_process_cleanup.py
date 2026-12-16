import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from sjtu_learning_assistant import skill_packages


class SkillProcessCleanupTests(unittest.TestCase):
    def make_process(self):
        return SimpleNamespace(pid=12345, wait=Mock(return_value=0), kill=Mock())

    def windows_os(self):
        return SimpleNamespace(name='nt', environ={'SystemRoot': r'C:\Windows'})

    def test_windows_stops_tree_with_bounded_hidden_system_taskkill(self):
        process = self.make_process()
        with patch.object(skill_packages, 'os', self.windows_os()), \
             patch.object(subprocess, 'CREATE_NO_WINDOW', 0x08000000, create=True), \
             patch.object(subprocess, 'run', return_value=SimpleNamespace(returncode=0)) as run:
            self.assertTrue(skill_packages._stop_timed_out_script(process))
        run.assert_called_once_with(
            [r'C:\Windows\System32\taskkill.exe', '/PID', '12345', '/T', '/F'],
            capture_output=True, timeout=5, creationflags=0x08000000,
        )
        process.wait.assert_called_once_with(timeout=5)
        process.kill.assert_not_called()

    def test_windows_failed_tree_cleanup_kills_parent_without_claiming_tree_stopped(self):
        for failure in (SimpleNamespace(returncode=1), subprocess.TimeoutExpired('taskkill', 5), OSError('unavailable')):
            with self.subTest(failure=type(failure).__name__):
                process = self.make_process()
                arguments = {'side_effect': failure} if isinstance(failure, Exception) else {'return_value': failure}
                with patch.object(skill_packages, 'os', self.windows_os()), \
                     patch.object(subprocess, 'run', **arguments):
                    self.assertFalse(skill_packages._stop_timed_out_script(process))
                process.kill.assert_called_once_with()
                process.wait.assert_called_once_with(timeout=5)

    def test_windows_reap_timeout_does_not_wait_without_limit(self):
        process = self.make_process()
        process.wait.side_effect = subprocess.TimeoutExpired('script', 5)
        with patch.object(skill_packages, 'os', self.windows_os()), \
             patch.object(subprocess, 'run', return_value=SimpleNamespace(returncode=0)):
            self.assertFalse(skill_packages._stop_timed_out_script(process))
        process.wait.assert_called_once_with(timeout=5)

    def test_parent_kill_failure_still_reaps_with_limit(self):
        process = self.make_process()
        process.kill.side_effect = OSError('cannot kill')
        process.wait.side_effect = OSError('cannot reap')
        with patch.object(skill_packages, 'os', self.windows_os()), \
             patch.object(subprocess, 'run', return_value=SimpleNamespace(returncode=1)):
            self.assertFalse(skill_packages._stop_timed_out_script(process))
        process.wait.assert_called_once_with(timeout=5)

    def test_posix_stops_session_and_reaps_with_limit(self):
        process = self.make_process()
        killpg = Mock()
        with patch.object(skill_packages, 'os', SimpleNamespace(name='posix', killpg=killpg)), \
             patch.object(skill_packages, 'signal', SimpleNamespace(SIGKILL=9)):
            self.assertTrue(skill_packages._stop_timed_out_script(process))
        killpg.assert_called_once_with(12345, 9)
        process.wait.assert_called_once_with(timeout=5)
        process.kill.assert_not_called()

    def test_posix_missing_session_still_reaps(self):
        process = self.make_process()
        with patch.object(skill_packages, 'os', SimpleNamespace(name='posix', killpg=Mock(side_effect=ProcessLookupError()))), \
             patch.object(skill_packages, 'signal', SimpleNamespace(SIGKILL=9)):
            self.assertTrue(skill_packages._stop_timed_out_script(process))
        process.wait.assert_called_once_with(timeout=5)

    def test_posix_failed_group_cleanup_does_not_claim_stopped(self):
        process = self.make_process()
        with patch.object(skill_packages, 'os', SimpleNamespace(name='posix', killpg=Mock(side_effect=OSError()))), \
             patch.object(skill_packages, 'signal', SimpleNamespace(SIGKILL=9)):
            self.assertFalse(skill_packages._stop_timed_out_script(process))
        process.kill.assert_called_once_with()
        process.wait.assert_called_once_with(timeout=5)

    def configured_packages(self, directory):
        root = Path(directory)
        packages = skill_packages.SkillPackages(root / 'skills.json', root)
        packages.get = Mock(return_value=dict(id='test', source='user', allow_scripts=True, files=['scripts/test.py']))
        packages._package_file = Mock(return_value=root / 'scripts/test.py')
        packages.local_environment = Mock(return_value={})
        return packages

    def test_windows_script_launch_has_no_console_window(self):
        with tempfile.TemporaryDirectory() as directory:
            packages = self.configured_packages(directory)
            process = SimpleNamespace(returncode=0, wait=Mock(return_value=0))
            environment = SimpleNamespace(name='nt', environ=dict(os.environ))
            with patch.object(skill_packages, 'os', environment), \
                 patch.object(skill_packages, 'script_interpreter', return_value='python'), \
                 patch.object(subprocess, 'CREATE_NO_WINDOW', 0x08000000, create=True), \
                 patch.object(subprocess, 'Popen', return_value=process) as launch:
                result = packages.run_script('test', 'scripts/test.py', [])
            self.assertEqual(result['exit_code'], 0)
            self.assertEqual(launch.call_args.kwargs['creationflags'], 0x08000000)
            self.assertFalse(launch.call_args.kwargs['start_new_session'])
            process.wait.assert_called_once_with(timeout=45)

    def test_script_timeout_reports_confirmed_or_unconfirmed_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            packages = self.configured_packages(directory)
            for stopped, message in ((True, '已停止'), (False, '无法确认所有脚本进程已停止')):
                with self.subTest(stopped=stopped):
                    process = SimpleNamespace(wait=Mock(side_effect=subprocess.TimeoutExpired('script', 45)))
                    with patch.object(skill_packages, 'script_interpreter', return_value='python'), \
                         patch.object(subprocess, 'Popen', return_value=process), \
                         patch.object(skill_packages, '_stop_timed_out_script', return_value=stopped) as cleanup:
                        with self.assertRaisesRegex(skill_packages.SkillPackageError, message):
                            packages.run_script('test', 'scripts/test.py', [])
                    cleanup.assert_called_once_with(process)
                    process.wait.assert_called_once_with(timeout=45)


if __name__ == '__main__':
    unittest.main()
