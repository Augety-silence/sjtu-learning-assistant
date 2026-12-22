"""有意义的升级边界测试：字节校验、取消、平台选择与原子回退。"""
import hashlib
import os
import json
import io
import tempfile
import threading
import unittest
import zipfile
import stat
import plistlib
from pathlib import Path
from unittest.mock import patch
import httpx
from sjtu_learning_assistant.automatic_update import download_package, AutomaticUpdater
from sjtu_learning_assistant.update_service import DownloadPlan, UpdateService, UpdateServiceError, ChecksumMismatchError, UnsafeUpdateURLError
from sjtu_learning_assistant.update_installer import atomic_install, extract_windows_package
from sjtu_learning_assistant import update_installer

URL = 'https://github.com/Augety-silence/sjtu-learning-assistant/releases/download/v2.0.1/app.dmg'

class AutomaticUpdateTests(unittest.TestCase):
    def test_non_object_update_cache_does_not_interrupt_startup(self):
        for payload in ([], None, 'cached', 1, False):
            with self.subTest(payload=payload):
                cache = self.root / 'status.json'
                original = json.dumps(payload).encode('utf-8')
                cache.write_bytes(original)
                updater = AutomaticUpdater(None, self.root, self.root / 'app', lambda _: None)
                self.assertEqual('idle', updater.status()['phase'])
                self.assertEqual(original, cache.read_bytes())

    def test_invalid_update_cache_fields_are_ignored_without_overwriting(self):
        invalid_fields = (
            ('phase', []), ('phase', {}), ('phase', None), ('phase', 'unknown'),
            ('message', {}), ('message', []), ('message', 1),
            ('version', []), ('version', None),
            ('received', '10'), ('received', True), ('received', -1),
            ('total', []), ('total', False), ('total', -1),
        )
        for key, value in invalid_fields:
            with self.subTest(field=key, value=value):
                cache = self.root / 'status.json'
                original = json.dumps({'phase': 'failed', 'message': '已保留原安装包', key: value}).encode('utf-8')
                cache.write_bytes(original)
                updater = AutomaticUpdater(None, self.root, self.root / 'app', lambda _: None)
                state = updater.status()
                self.assertEqual('idle', state['phase'])
                self.assertIsInstance(state['message'], str)
                self.assertEqual(0, state['received'])
                self.assertEqual(0, state['total'])
                self.assertEqual(original, cache.read_bytes())

    def test_unreadable_update_json_is_non_critical_and_preserved(self):
        for original in (b'{', b'\xff', ('[' * 2000 + ']' * 2000).encode('utf-8')):
            with self.subTest(kind=original[:1], size=len(original)):
                cache = self.root / 'status.json'
                cache.write_bytes(original)
                updater = AutomaticUpdater(None, self.root, self.root / 'app', lambda _: None)
                self.assertEqual('idle', updater.status()['phase'])
                self.assertEqual(original, cache.read_bytes())

    def test_valid_update_history_and_optional_fields_survive_restart(self):
        for phase in ('idle', 'failed', 'cancelled', 'completed'):
            with self.subTest(phase=phase):
                payload = {'phase': phase, 'message': '已保留原安装包', 'version': '2.1.5',
                           'backup': None, 'backup_cleanup': {'deleted': [], 'retained': ['合成备份']}}
                cache = self.root / 'status.json'
                original = json.dumps(payload, ensure_ascii=False).encode('utf-8')
                cache.write_bytes(original)
                updater = AutomaticUpdater(None, self.root, self.root / 'app', lambda _: None)
                self.assertEqual({**payload, 'received': 0, 'total': 0}, updater.status())
                self.assertEqual(original, cache.read_bytes())

    def test_interrupted_update_recovers_all_active_phases_without_writing_cache(self):
        for phase in ('downloading', 'verifying', 'preparing', 'waiting', 'installing'):
            with self.subTest(phase=phase):
                payload = {'phase': phase, 'message': '正在更新', 'version': '2.1.5', 'received': 10, 'total': 20}
                cache = self.root / 'status.json'
                original = json.dumps(payload).encode('utf-8')
                cache.write_bytes(original)
                updater = AutomaticUpdater(None, self.root, self.root / 'app', lambda _: None)
                self.assertEqual({**payload, 'phase': 'failed', 'message': '上次更新未完成，可重新检查更新。'}, updater.status())
                self.assertEqual(original, cache.read_bytes())

    def test_corrupt_update_cache_allows_a_new_download_and_keeps_profile(self):
        cache_root = self.root / 'updates'
        cache_root.mkdir()
        (cache_root / 'status.json').write_text('null', encoding='utf-8')
        profile = self.root / 'settings.json'
        profile.write_bytes(b'synthetic-original-profile')
        updater = AutomaticUpdater(self.service(lambda _: httpx.Response(200, content=self.payload)),
                                   cache_root, self.root / 'installed.app', lambda _: None)
        staged = self.root / 'staged.app'
        with patch('sjtu_learning_assistant.automatic_update.sys.platform', 'darwin'), \
             patch.object(update_installer, 'prepare_package', return_value=staged):
            updater.start(self.plan)
            updater.thread.join(5)
        self.assertFalse(updater.thread.is_alive())
        self.assertEqual('waiting', updater.status()['phase'])
        self.assertEqual(b'synthetic-original-profile', profile.read_bytes())

    def test_update_cache_does_not_hide_unexpected_programming_errors(self):
        (self.root / 'status.json').write_text('{}', encoding='utf-8')
        with patch.object(Path, 'read_text', side_effect=RuntimeError('synthetic programming failure')):
            with self.assertRaisesRegex(RuntimeError, 'synthetic programming failure'):
                AutomaticUpdater(None, self.root, self.root / 'app', lambda _: None)

    def test_inaccessible_update_cache_does_not_interrupt_startup(self):
        for operation in ('is_file', 'read_text'):
            with self.subTest(operation=operation):
                cache = self.root / 'status.json'
                original = b'{"phase":"failed","message":"saved"}'
                cache.write_bytes(original)
                with patch.object(Path, operation, side_effect=PermissionError('synthetic cache access denied')):
                    updater = AutomaticUpdater(None, self.root, self.root / 'app', lambda _: None)
                self.assertEqual('idle', updater.status()['phase'])
                self.assertEqual(original, cache.read_bytes())

    def test_windows_wrong_package_version_is_rejected_before_executable_runs(self):
        target = self.root / 'installed'
        target.mkdir()
        job = self.root / 'windows-job'
        job.mkdir()
        extracted = self.root / 'extracted'
        extracted.mkdir()
        (extracted / 'SJTU Learning Assistant.exe').write_bytes(b'synthetic')
        def startup(argv, **kwargs):
            Path(argv[-1]).write_text('{"result":"passed","data_isolated":true,"network_blocked":true}')
        with patch.object(update_installer.sys, 'platform', 'win32'), \
             patch.object(update_installer, 'extract_windows_package', return_value=extracted), \
             patch('sjtu_learning_assistant.update_windows_version.file_version', return_value='2.1.0'), \
             patch.object(update_installer, '_run', side_effect=startup) as run:
            with self.assertRaises(UpdateServiceError):
                update_installer.prepare_package(job / 'release.zip', target, '2.1.2', job)
        run.assert_not_called()
        self.assertTrue(target.is_dir())
        self.assertFalse(list(self.root.glob('.installed.update-*')))

    def test_macos_wrong_package_version_is_rejected_before_signature_or_startup(self):
        old, new = self.root / 'installed.app', self.root / 'downloaded.app'
        for bundle, version in ((old, '2.1.1'), (new, '2.1.0')):
            contents = bundle / 'Contents'
            (contents / 'MacOS').mkdir(parents=True)
            (contents / 'MacOS/SJTU Learning Assistant').write_bytes(b'synthetic')
            (contents / 'Info.plist').write_bytes(plistlib.dumps(dict(CFBundleExecutable='SJTU Learning Assistant',
                CFBundleIdentifier='edu.sjtu.synthetic', CFBundleShortVersionString=version, CFBundleVersion=version)))
        with patch.object(update_installer, '_run') as run, self.assertRaises(UpdateServiceError):
            update_installer.validate_macos_bundle(new, old, '2.1.2')
        run.assert_not_called()
        self.assertTrue(old.is_dir())

    def test_macos_zip_keeps_bundle_links_and_uses_ditto(self):
        archive = self.root / 'package.zip'
        prefix = 'SJTU Learning Assistant.app/Contents/Frameworks/Test.framework/'
        with zipfile.ZipFile(archive, 'w') as z:
            z.writestr('SJTU Learning Assistant.app/Contents/Info.plist', b'fixture')
            z.writestr(prefix + 'Versions/A/Test', b'fixture')
            link = zipfile.ZipInfo(prefix + 'Versions/Current')
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(link, b'A')
            z.writestr('__MACOSX/SJTU Learning Assistant.app/._Contents', b'metadata')
        def ditto(argv):
            self.assertEqual(['/usr/bin/ditto', '-x', '-k'], argv[:3])
            (Path(argv[-1]) / 'SJTU Learning Assistant.app').mkdir()
        with patch.object(update_installer, '_run', side_effect=ditto):
            result = update_installer.extract_macos_package(archive, self.root / 'extracted')
        self.assertEqual(self.root / 'extracted/SJTU Learning Assistant.app', result)

    def test_macos_zip_rejects_unsafe_paths_and_escaping_links_before_extraction(self):
        for name, link, value, extra in [
            ('../outside', False, b'bad', None),
            ('/absolute', False, b'bad', None),
            ('first.app/Contents/link', True, b'../../outside', None),
            ('first.app/Contents/link', True, b'/tmp/outside', None),
            ('first.app/Contents/link', True, b'target', 'first.app/Contents/link/injected'),
            ('first.app/Contents/one', False, b'bad', 'second.app/Contents/two'),
        ]:
            with self.subTest(name=name, value=value):
                archive = self.root / 'unsafe.zip'
                with zipfile.ZipFile(archive, 'w') as z:
                    info = zipfile.ZipInfo(name)
                    if link:
                        info.create_system = 3
                        info.external_attr = (stat.S_IFLNK | 0o777) << 16
                    z.writestr(info, value)
                    if extra:
                        z.writestr(extra, b'bad')
                with patch.object(update_installer, '_run') as runner, self.assertRaises(UpdateServiceError):
                    update_installer.extract_macos_package(archive, self.root / 'never-extracted')
                runner.assert_not_called()
                self.assertFalse((self.root / 'never-extracted').exists())

    def test_mac_zip_updater_passes_zip_to_installer(self):
        plan = DownloadPlan('2.1.2', 'app.zip', URL.replace('app.dmg', 'app.zip'),
                            len(self.payload), self.plan.sha256, None, URL)
        prepared = []
        updater = AutomaticUpdater(self.service(lambda _: httpx.Response(200, content=self.payload)),
                                   self.root / 'update', self.root / 'installed.app', lambda _: None)
        with patch('sjtu_learning_assistant.automatic_update.sys.platform', 'darwin'), \
             patch.object(update_installer, 'prepare_package', side_effect=lambda package, *args: prepared.append(package) or self.root/'staged.app'):
            updater._run(plan)
        self.assertEqual('waiting', updater.status()['phase'])
        self.assertEqual('.zip', prepared[0].suffix)

    def test_prepare_mac_zip_still_checks_identity_and_startup(self):
        target = self.root / 'old.app'
        target.mkdir()
        job = self.root / 'job'
        job.mkdir()
        package = job / 'release.zip'
        app = self.root / 'new.app'
        executable = app / 'Contents/MacOS/SJTU Learning Assistant'
        executable.parent.mkdir(parents=True)
        executable.write_bytes(b'synthetic')
        def startup(argv, **kwargs):
            Path(argv[-1]).write_text('{"result":"passed","data_isolated":true,"network_blocked":true}')
        with patch.object(update_installer.sys, 'platform', 'darwin'), \
             patch.object(update_installer, 'extract_macos_package', return_value=app), \
             patch.object(update_installer, 'validate_macos_bundle') as validate, \
             patch.object(update_installer, '_run', side_effect=startup) as run:
            staged = update_installer.prepare_package(package, target, '2.1.2', job)
        self.assertEqual(2, validate.call_count)
        self.assertIn('--startup-self-test', run.call_args.args[0])
        self.assertTrue((staged / 'Contents/MacOS/SJTU Learning Assistant').is_file())
        self.assertTrue(target.is_dir())

    def setUp(self):
        # 自动安装路径仅保留在Mac；Windows手动下载由独立delivery套件验收。
        platform = patch('sjtu_learning_assistant.automatic_update.sys.platform', 'darwin')
        platform.start()
        self.addCleanup(platform.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.payload = b'official-package-bytes'
        self.plan = DownloadPlan('2.0.1', 'app.dmg', URL, len(self.payload), hashlib.sha256(self.payload).hexdigest(), None, URL)
    def tearDown(self):
        self.temp.cleanup()
    def service(self, handler):
        return UpdateService('2.0.0', transport=httpx.MockTransport(handler))
    def test_exact_bytes_are_verified_and_atomically_completed(self):
        progress=[]
        result=download_package(self.service(lambda _: httpx.Response(200, content=self.payload)), self.plan, self.root/'package', progress.append, threading.Event())
        self.assertEqual(result.read_bytes(), self.payload)
        self.assertEqual(progress[-1], len(self.payload))
        self.assertFalse((self.root/'package.part').exists())
    def test_wrong_hash_never_produces_installable_file(self):
        with self.assertRaises(ChecksumMismatchError):
            download_package(self.service(lambda _: httpx.Response(200, content=b'X'*len(self.payload))), self.plan, self.root/'package', lambda _: None, threading.Event())
        self.assertFalse((self.root/'package').exists())
        self.assertFalse((self.root/'package.part').exists())
    def test_untrusted_redirect_is_rejected(self):
        with self.assertRaises(UnsafeUpdateURLError):
            download_package(self.service(lambda _: httpx.Response(302, headers={'Location':'https://evil.example/package'})), self.plan, self.root/'package', lambda _: None, threading.Event())
    def test_truncated_package_is_rejected(self):
        with self.assertRaises(UpdateServiceError):
            download_package(self.service(lambda _: httpx.Response(200, content=self.payload[:-1])), self.plan, self.root/'package', lambda _: None, threading.Event())
    def test_cancel_removes_partial_download(self):
        cancel=threading.Event(); cancel.set()
        with self.assertRaisesRegex(UpdateServiceError, '取消'):
            download_package(self.service(lambda _: httpx.Response(200, content=self.payload)), self.plan, self.root/'package', lambda _: None, cancel)
        self.assertFalse((self.root/'package.part').exists())
    def test_duplicate_start_keeps_single_worker(self):
        entered, release = threading.Event(), threading.Event()
        updater = AutomaticUpdater(self.service(lambda _: httpx.Response(200, content=self.payload)), self.root, self.root/'app', lambda _: None)
        def run(_): entered.set(); release.wait(5)
        with patch.object(updater, '_run', run):
            updater.start(self.plan); entered.wait(3)
            first=updater.thread
            updater.start(self.plan)
            self.assertIs(updater.thread,first)
            release.set(); first.join(3)
    def test_failed_relaunch_restores_original_directory(self):
        target,stage=self.root/'app',self.root/'stage'
        target.mkdir();stage.mkdir()
        (target/'version').write_text('old');(stage/'version').write_text('new')
        calls=[]
        def launch(app):
            calls.append((app/'version').read_text())
            if calls[-1]=='new': raise OSError('launch rejected')
        with self.assertRaises(OSError): atomic_install(stage,target,launch)
        self.assertEqual((target/'version').read_text(),'old')
        self.assertEqual(calls,['new','old'])
    def test_successful_install_preserves_old_package(self):
        target,stage=self.root/'app',self.root/'stage';target.mkdir();stage.mkdir()
        (target/'old').write_text('preserved');(stage/'new').write_text('ready')
        backup=atomic_install(stage,target,lambda _:None)
        self.assertTrue((backup/'old').is_file());self.assertTrue((target/'new').is_file())
    def test_actual_portable_zip_root_is_supported(self):
        archive=self.root/'package.zip'
        with zipfile.ZipFile(archive,'w') as z:
            z.writestr('SJTU Learning Assistant.exe',b'PE fixture')
            z.writestr('_internal/support.txt',b'support')
        result=extract_windows_package(archive,self.root/'out')
        self.assertEqual(result,self.root/'out')

    def test_windows_transient_lock_retries_and_preserves_backup(self):
        target, stage = self.root/'app', self.root/'stage'
        target.mkdir(); stage.mkdir()
        (target/'old').write_text('preserved')
        (stage/'new').write_text('ready')
        original_rename = Path.rename
        calls = []
        lock = PermissionError('sharing violation'); lock.winerror = 32
        def rename(source, destination):
            if source == target and not calls:
                calls.append('locked')
                raise lock
            return original_rename(source, destination)
        with patch.object(update_installer.sys, 'platform', 'win32'), patch.object(Path, 'rename', rename), patch.object(update_installer.time, 'sleep') as sleep:
            backup = atomic_install(stage, target, lambda _: None)
        sleep.assert_called_once_with(.2)
        self.assertEqual((backup/'old').read_text(), 'preserved')
        self.assertEqual((target/'new').read_text(), 'ready')

    def test_permission_denial_does_not_retry_or_change_old_package(self):
        target, stage = self.root/'app', self.root/'stage'
        target.mkdir(); stage.mkdir()
        (target/'old').write_text('preserved')
        error = PermissionError('access denied'); error.winerror = 5
        with patch.object(update_installer.sys, 'platform', 'win32'), patch.object(Path, 'rename', side_effect=error), patch.object(update_installer.time, 'sleep') as sleep:
            with self.assertRaises(PermissionError): atomic_install(stage, target, lambda _: None)
        sleep.assert_not_called()
        self.assertEqual((target/'old').read_text(), 'preserved')

    def test_persistent_windows_lock_exits_without_moving_old_package(self):
        target, stage = self.root/'app', self.root/'stage'
        target.mkdir(); stage.mkdir()
        (target/'old').write_text('preserved')
        error = PermissionError('sharing violation'); error.winerror = 33
        with patch.object(update_installer.sys, 'platform', 'win32'), patch.object(Path, 'rename', side_effect=error), patch.object(update_installer.time, 'monotonic', side_effect=[0, 31]), patch.object(update_installer.time, 'sleep') as sleep:
            with self.assertRaises(PermissionError): atomic_install(stage, target, lambda _: None)
        sleep.assert_not_called()
        self.assertEqual((target/'old').read_text(), 'preserved')

    def test_shutdown_timeout_restores_preferences_and_scheduler(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from sjtu_learning_assistant.update_shutdown import prepare_update_shutdown
        settings=SimpleNamespace(ai_enabled=True,recording_asr_paused=False)
        store=Mock();store.load.return_value=settings
        sync=threading.Lock();sync.acquire()
        worker=Mock()
        service=SimpleNamespace(settings_store=store,_ai_task_lock=threading.Lock(),_ai_task_threads={},_sync_lock=sync,_course_markdown_instance=worker,prepare_recording_asr_quit=Mock(return_value=True))
        scheduler=Mock()
        with patch('sjtu_learning_assistant.update_shutdown.APP_SUPPORT_DIR',self.root), self.assertRaises(UpdateServiceError):
            prepare_update_shutdown(service,scheduler,timeout=0)
        self.assertFalse(service._updating)
        store.update.assert_any_call(dict(ai_enabled=True,recording_asr_paused=False))
        scheduler.start.assert_called_once()
        worker.close.assert_not_called()

    def test_shutdown_waits_for_tasks_before_helper_launch(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from sjtu_learning_assistant.update_shutdown import prepare_update_shutdown
        store=Mock();store.load.return_value=SimpleNamespace(ai_enabled=True,recording_asr_paused=False)
        service=SimpleNamespace(settings_store=store,_ai_task_lock=threading.Lock(),_ai_task_threads={},_sync_lock=threading.Lock(),prepare_recording_asr_quit=Mock(return_value=True))
        scheduler=Mock()
        with patch('sjtu_learning_assistant.update_shutdown.APP_SUPPORT_DIR',self.root):
            restore=prepare_update_shutdown(service,scheduler)
        self.assertTrue(service._updating)
        service.prepare_recording_asr_quit.assert_called_once()
        restore()
        store.update.assert_any_call(dict(ai_enabled=True,recording_asr_paused=False))

    def test_portable_paths_cannot_escape_output(self):
        archive=self.root/'package.zip'
        for name in ('../evil.exe','C:/evil.exe','a\\evil.exe','App/../evil.exe'):
            with self.subTest(name=name):
                with zipfile.ZipFile(archive,'w') as z:z.writestr(name,b'x')
                if '\\' in name:
                    archive.write_bytes(archive.read_bytes().replace(name.replace('\\','/').encode(),name.encode()))
                with self.assertRaises(UpdateServiceError):extract_windows_package(archive,self.root/'out')
                self.assertFalse((self.root/'evil.exe').exists())


class InstallBackupCleanupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.profile = self.root / 'profile'
        self.updates = self.profile / 'updates'
        self.updates.mkdir(parents=True)
        self.target = self.root / 'SJTU Learning Assistant.app'
        self.staged = self.root / ('.' + self.target.name + '.update-' + 'a' * 32 + '.app')

    def tearDown(self):
        self.temp.cleanup()

    def bundle(self, path, version='2.1.1', identity='edu.sjtu.synthetic'):
        contents = path / 'Contents'
        (contents / 'MacOS').mkdir(parents=True)
        (contents / 'MacOS/SJTU Learning Assistant').write_bytes(b'synthetic')
        (contents / 'Info.plist').write_bytes(plistlib.dumps(dict(
            CFBundleExecutable='SJTU Learning Assistant',
            CFBundleIdentifier=identity,
            CFBundleShortVersionString=version,
            CFBundleVersion=version,
        )))
        return path

    def history(self, letter, identity='edu.sjtu.synthetic'):
        return self.bundle(self.root / ('.' + self.target.name + '.backup-' + letter * 32), identity=identity)

    def manifest(self):
        path = self.updates / 'install.json'
        path.write_text(json.dumps(dict(
            target=str(self.target), staged=str(self.staged), parent_pid=42,
            version='2.1.2', status=str(self.updates / 'status.json'),
        )))
        return path

    def apply(self, runner):
        with patch.object(update_installer.sys, 'platform', 'darwin'), \
             patch('sjtu_learning_assistant.database.APP_SUPPORT_DIR', self.profile), \
             patch.object(update_installer, 'parent_alive', return_value=False), \
             patch.object(update_installer, '_run', side_effect=runner):
            return update_installer.apply_update(self.manifest())

    def test_successful_update_cleans_exact_same_app_history_after_validation(self):
        self.bundle(self.target)
        self.bundle(self.staged, version='2.1.2')
        old = self.history('b')
        foreign = self.history('c', identity='edu.other.application')
        malformed = self.bundle(self.root / ('.' + self.target.name + '.backup-previous'))
        other = self.bundle(self.root / ('.Other.app.backup-' + 'd' * 32))
        launches = []
        def run(argv, **kwargs):
            if argv[0] == '/usr/bin/open':
                launches.append(argv)
                self.assertTrue(old.exists())
        self.assertEqual(0, self.apply(run))
        self.assertEqual(1, len(launches))
        self.assertFalse(old.exists())
        self.assertTrue(foreign.is_dir())
        self.assertTrue(malformed.is_dir())
        self.assertTrue(other.is_dir())
        status = json.loads((self.updates / 'status.json').read_text())
        self.assertEqual('completed', status['phase'])
        self.assertIsNone(status['backup'])
        self.assertEqual(2, len(status['backup_cleanup']['deleted']))
        self.assertIn(str(foreign), status['backup_cleanup']['retained'])
        self.assertEqual('2.1.2', plistlib.loads((self.target / 'Contents/Info.plist').read_bytes())['CFBundleVersion'])

    def test_failed_new_launch_restores_old_app_and_never_cleans_history(self):
        self.bundle(self.target)
        self.bundle(self.staged, version='2.1.2')
        history = self.history('b')
        launches = []
        def run(argv, **kwargs):
            if argv[0] == '/usr/bin/open':
                version = plistlib.loads((self.target / 'Contents/Info.plist').read_bytes())['CFBundleVersion']
                launches.append(version)
                if version == '2.1.2':
                    raise OSError('synthetic startup failure')
        self.assertEqual(2, self.apply(run))
        self.assertEqual(['2.1.2', '2.1.1'], launches)
        self.assertTrue(history.is_dir())
        self.assertEqual('2.1.1', plistlib.loads((self.target / 'Contents/Info.plist').read_bytes())['CFBundleVersion'])

    def test_cleanup_rejects_symlink_bundle_and_symlink_identity_file(self):
        self.bundle(self.target, version='2.1.2')
        original = self.history('b')
        link = self.root / ('.' + self.target.name + '.backup-' + 'c' * 32)
        link.symlink_to(original, target_is_directory=True)
        linked_identity = self.history('d')
        info = linked_identity / 'Contents/Info.plist'
        info.unlink()
        info.symlink_to(self.target / 'Contents/Info.plist')
        linked_contents = self.root / ('.' + self.target.name + '.backup-' + 'e' * 32)
        linked_contents.mkdir()
        (linked_contents / 'Contents').symlink_to(self.target / 'Contents', target_is_directory=True)
        result = update_installer.cleanup_macos_install_backups(self.target)
        self.assertFalse(original.exists())
        self.assertTrue(link.is_symlink())
        self.assertTrue(linked_identity.is_dir())
        self.assertTrue(linked_contents.is_dir())
        self.assertTrue((self.target / 'Contents/Info.plist').is_file())
        self.assertEqual({str(link), str(linked_identity), str(linked_contents)}, set(result['retained']))

    def test_cleanup_failure_does_not_turn_installed_update_into_failed_state(self):
        self.bundle(self.target)
        self.bundle(self.staged, version='2.1.2')
        history = self.history('b')
        with patch.object(update_installer.shutil, 'rmtree', side_effect=OSError('synthetic cleanup denial')):
            self.assertEqual(0, self.apply(lambda *args, **kwargs: None))
        status = json.loads((self.updates / 'status.json').read_text())
        self.assertEqual('completed', status['phase'])
        self.assertTrue(history.is_dir())
        self.assertTrue(Path(status['backup']).is_dir())
        self.assertIn(str(history), status['backup_cleanup']['retained'])
        self.assertEqual([], status['backup_cleanup']['deleted'])

    def test_unknown_current_app_identity_preserves_all_backup_candidates(self):
        self.target.mkdir()
        history = self.history('b')
        result = update_installer.cleanup_macos_install_backups(self.target)
        self.assertTrue(history.is_dir())
        self.assertEqual([], result['deleted'])
        self.assertTrue(result['error'])

    @unittest.skipIf(os.name == "nt", "POSIX mkfifo unavailable on Windows")
    def test_cleanup_refuses_non_regular_identity_without_opening_it(self):
        import os
        self.bundle(self.target, version='2.1.2')
        candidate = self.history('b')
        info = candidate / 'Contents/Info.plist'
        info.unlink()
        os.mkfifo(info)
        with patch.object(update_installer.os, 'open', wraps=os.open) as opened:
            result = update_installer.cleanup_macos_install_backups(self.target)
        self.assertTrue(candidate.is_dir())
        self.assertEqual([str(candidate)], result['retained'])
        self.assertEqual([], result['deleted'])
        self.assertEqual(1, opened.call_count)


class StaleProcessGuardTests(unittest.TestCase):
    """安装前必须清掉从 .backup-* 旧包运行的进程，且超时不得强制结束。"""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.target = self.root / 'SJTU Learning Assistant.app'
        self.staged = self.root / ('.' + self.target.name + '.update-' + 'b' * 32 + '.app')
        for bundle, payload in ((self.target, b'old-binary'), (self.staged, b'new-binary')):
            (bundle / 'Contents/MacOS').mkdir(parents=True)
            (bundle / 'Contents/MacOS/SJTU Learning Assistant').write_bytes(payload)
            (bundle / 'Contents/Info.plist').write_bytes(plistlib.dumps(dict(
                CFBundleExecutable='SJTU Learning Assistant',
                CFBundleIdentifier='edu.sjtu.synthetic',
            )))
        (self.target / 'old.txt').write_text('preserved')
        (self.staged / 'new.txt').write_text('ready')
        self.backup = self.root / ('.' + self.target.name + '.backup-' + '9' * 32)
        self.backup_executable = str(self.backup / 'Contents/MacOS/SJTU Learning Assistant')

    def tearDown(self):
        self.temp.cleanup()

    def test_process_running_from_backup_bundle_is_detected(self):
        listing = '  901 /Applications/.SJTU Learning Assistant.app.backup-9/Contents/MacOS/SJTU Learning Assistant\n'
        completed = type('Result', (), dict(stdout=listing))()
        with patch.object(update_installer.sys, 'platform', 'darwin'), \
                patch.object(update_installer.subprocess, 'run', return_value=completed), \
                patch.object(update_installer, 'macos_pid_executable', return_value=self.backup_executable):
            found = update_installer.macos_bundle_processes(self.target)
        self.assertEqual([901], [item['pid'] for item in found])
        self.assertEqual('.' + self.target.name + '.backup-' + '9' * 32, found[0]['bundle'])

    def test_install_quits_stale_process_before_replacing_bundle(self):
        target_binary = str(self.target / 'Contents/MacOS/SJTU Learning Assistant')
        stale = dict(pid=901, executable=self.backup_executable, bundle=self.backup.name)
        launched = dict(pid=902, executable=target_binary, bundle=self.target.name)
        terminated = []
        with patch.object(update_installer.sys, 'platform', 'darwin'), \
                patch.object(update_installer, 'macos_bundle_processes',
                             side_effect=[[stale], [], [launched]]), \
                patch.object(update_installer, '_macos_terminate',
                             side_effect=terminated.append):
            backup = atomic_install(self.staged, self.target, lambda _: None)
        self.assertEqual([901], terminated)
        self.assertEqual('preserved', (backup / 'old.txt').read_text())
        self.assertEqual('ready', (self.target / 'new.txt').read_text())

    def test_install_aborts_without_killing_when_stale_process_ignores_quit(self):
        stale = dict(pid=901, executable=self.backup_executable, bundle=self.backup.name)
        with patch.object(update_installer.sys, 'platform', 'darwin'), \
                patch.object(update_installer, 'macos_bundle_processes', return_value=[stale]), \
                patch.object(update_installer, '_macos_terminate') as terminate, \
                patch.object(update_installer.time, 'monotonic', side_effect=[0, 31]), \
                patch.object(update_installer.os, 'kill') as kill, \
                patch.object(update_installer.time, 'sleep'):
            with self.assertRaises(UpdateServiceError):
                atomic_install(self.staged, self.target, lambda _: None)
        terminate.assert_called_once_with(901)
        kill.assert_not_called()
        self.assertTrue((self.target / 'old.txt').is_file())
        self.assertTrue((self.staged / 'new.txt').is_file())

    def test_launch_confirmation_rejects_process_from_replaced_binary(self):
        stale_backup = dict(pid=901, executable=self.backup_executable, bundle=self.backup.name)
        with patch.object(update_installer, 'macos_bundle_processes', return_value=[stale_backup]), \
                patch.object(update_installer.time, 'monotonic', side_effect=[0, 31]), \
                patch.object(update_installer.time, 'sleep'):
            with self.assertRaises(UpdateServiceError):
                update_installer.wait_macos_bundle_launch(self.target, timeout=30)

    def test_launch_confirmation_reports_pid_and_digest(self):
        target_binary = str(self.target / 'Contents/MacOS/SJTU Learning Assistant')
        running = dict(pid=902, executable=target_binary, bundle=self.target.name)
        digest = hashlib.sha256((self.target / 'Contents/MacOS/SJTU Learning Assistant').read_bytes()).hexdigest()
        with patch.object(update_installer, 'macos_bundle_processes', return_value=[running]):
            result = update_installer.wait_macos_bundle_launch(self.target, expected_sha256=digest, timeout=30)
        self.assertEqual(902, result['pid'])
        self.assertEqual(digest, result['sha256'])
