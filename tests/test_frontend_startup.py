from pathlib import Path
from types import SimpleNamespace
import json
import subprocess
import sys
import threading
import tempfile
import unittest
from unittest.mock import Mock, patch

from sjtu_learning_assistant.frontend_startup import (
    FrontendResourceError, UI_HOST, WindowsFrontendLoader, frontend_url, validate_frontend,
)


class Event:
    def __init__(self): self.handlers = []
    def __iadd__(self, handler): self.handlers.append(handler); return self
    def fire(self, *args):
        for handler in self.handlers: handler(*args)


class FrontendStartupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)

    def make_index(self, directory=None):
        folder = directory or self.root
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'assets').mkdir(exist_ok=True)
        (folder / 'assets' / 'entry.js').write_text('console.log("test")')
        index = folder / 'index.html'
        index.write_text('<html><script src="./assets/entry.js?build=1"></script></html>')
        return index

    def test_supported_special_paths_do_not_appear_in_url(self):
        for name in ('normal', 'SJTU Learning Assistant', '中文 资料', 'percent%20', 'hash#目录'):
            with self.subTest(name=name):
                index = self.make_index(self.root / name)
                loader = WindowsFrontendLoader(index)
                self.assertTrue(loader.url.startswith(f'https://{UI_HOST}/index.html?build='))
                self.assertNotIn('file:', loader.url)
                self.assertNotIn(name, loader.url)

    def test_missing_entry_is_clear_error(self):
        with self.assertRaisesRegex(FrontendResourceError, '缺少界面入口'):
            validate_frontend(self.root / 'index.html')

    def test_missing_direct_asset_is_clear_error(self):
        index = self.make_index()
        (self.root / 'assets' / 'entry.js').unlink()
        with self.assertRaisesRegex(FrontendResourceError, 'entry.js'):
            validate_frontend(index)

    def test_percent_encoded_asset_decodes_once(self):
        index = self.make_index()
        (self.root / 'literal%20.js').write_text('test')
        index.write_text('<script src="literal%2520.js"></script>')
        self.assertEqual(16, len(validate_frontend(index)))

    def test_root_relative_assets_and_hash_are_separate(self):
        index = self.make_index()
        index.write_text('<script src="/assets/entry.js#fragment"></script>')
        self.assertEqual(16, len(validate_frontend(index)))

    def test_outside_reference_is_rejected(self):
        index = self.make_index()
        index.write_text('<script src="../outside.js"></script>')
        with self.assertRaisesRegex(FrontendResourceError, '超出'):
            validate_frontend(index)

    def test_encoded_outside_reference_is_rejected(self):
        index = self.make_index()
        index.write_text('<script src="%2e%2e/outside.js"></script>')
        with self.assertRaisesRegex(FrontendResourceError, '超出'):
            validate_frontend(index)

    def test_invalid_fingerprint_rejected(self):
        with self.assertRaises(ValueError): frontend_url('bad#path')

    def fake_window(self, core):
        window = SimpleNamespace(events=SimpleNamespace(loaded=Event(), closed=Event()), html=[], native=SimpleNamespace())
        window.load_html = window.html.append
        window.native.webview = SimpleNamespace(CoreWebView2=core)
        window.native.Invoke = lambda action: action()
        window.evaluate_js = lambda _script: {}
        self.addCleanup(window.events.closed.fire)
        return window

    def test_mapping_precedes_navigation_and_only_runs_once(self):
        index = self.make_index()
        calls = []
        core = SimpleNamespace(NavigationCompleted=Event(), NavigationStarting=Event())
        core.SetVirtualHostNameToFolderMapping = lambda *args: calls.append(('map', args))
        def navigate(url):
            calls.append(('navigate', url))
            core.NavigationStarting.fire(core, SimpleNamespace(Uri=url, NavigationId=1))
        core.Navigate = navigate
        window = self.fake_window(core)
        loader = WindowsFrontendLoader(index)
        loader.attach(window)
        modules = {
            'System': SimpleNamespace(Action=lambda fn: fn),
            'Microsoft.Web.WebView2.Core': SimpleNamespace(
                CoreWebView2HostResourceAccessKind=SimpleNamespace(DenyCors='deny-cors'),
            ),
        }
        with patch.dict('sys.modules', modules):
            window.events.loaded.fire()
            window.events.loaded.fire()
        self.assertEqual(['map', 'navigate'], [call[0] for call in calls])
        self.assertEqual((UI_HOST, str(index.parent.resolve()), 'deny-cors'), calls[0][1])
        self.assertEqual(loader.url, calls[1][1])
        window.evaluate_js = lambda _script: dict(frontend_url=loader.url, app_shell=True, bridge_ready=True)
        core.NavigationCompleted.fire(core, SimpleNamespace(IsSuccess=True, NavigationId=1))
        self.assertTrue(loader._finished.wait(1))
        self.assertEqual('loaded', loader._state)

    def test_navigation_failure_surfaces_specific_status(self):
        index = self.make_index()
        reports = []
        loader = WindowsFrontendLoader(index, report=reports.append)
        loader._window = self.fake_window(SimpleNamespace())
        loader._state = 'navigating'
        loader._navigation_starting(None, SimpleNamespace(Uri=loader.url, NavigationId=1))
        loader._navigation_completed(None, SimpleNamespace(IsSuccess=False, NavigationId=1, WebErrorStatus='FileNotFound'))
        self.assertEqual('failed', loader._state)
        self.assertIn('FileNotFound', reports[0])
        self.assertNotIn(str(self.root), reports[0])

    def test_mapping_failure_never_navigates_or_leaks_exception(self):
        index = self.make_index()
        reports = []
        calls = []
        core = SimpleNamespace(NavigationCompleted=Event())
        def mapping(*_args): raise RuntimeError('secret/user/path')
        core.SetVirtualHostNameToFolderMapping = mapping
        core.Navigate = calls.append
        window = self.fake_window(core)
        loader = WindowsFrontendLoader(index, report=reports.append)
        loader.attach(window)
        with patch.dict('sys.modules', {
            'System': SimpleNamespace(Action=lambda fn: fn),
            'Microsoft.Web.WebView2.Core': SimpleNamespace(CoreWebView2HostResourceAccessKind=SimpleNamespace(DenyCors='deny')),
        }):
            window.events.loaded.fire()
        self.assertEqual([], calls)
        self.assertNotIn('secret/user/path', reports[0])

    def test_frozen_probe_finishes_report_and_preserves_exit_code_with_native_threads(self):
        # 合成子进程仅验证退出收尾；正式发行仍须执行真实原生界面验收。
        script = '''
import sys, threading
from pathlib import Path
from sjtu_learning_assistant import frontend_self_test as probe
sys.frozen = True
code = int(sys.argv[2])
def fake_run(path):
    threading.Thread(target=threading.Event().wait, args=(60,), daemon=False).start()
    probe._write_report(path, {"exit_code": code})
    return code
probe.run = fake_run
raise SystemExit(probe.main([sys.argv[1]]))
'''
        for code in (0, 2):
            with self.subTest(code=code):
                report = self.root / f'probe-{code}.json'
                result = subprocess.run((sys.executable, '-c', script, str(report), str(code)),
                    capture_output=True, timeout=15)
                self.assertEqual(code, result.returncode)
                self.assertEqual({'exit_code': code}, json.loads(report.read_text(encoding='utf-8')))

    def test_local_base_directory_and_root_relative_assets(self):
        index = self.make_index()
        for source in ('<base href="./assets/"><script src="entry.js"></script>',
                       '<base href="./nested/"><script src="/assets/entry.js"></script>'):
            index.write_text(source)
            self.assertEqual(16, len(validate_frontend(index)))

    def test_invalid_or_external_base_is_rejected(self):
        index = self.make_index()
        for base in ('https://example.invalid/', '../', '%2e%2e/', 'file:///C:/private/', r'assets\\bad/'):
            with self.subTest(base=base):
                index.write_text('<base href="' + base + '"><script src="entry.js"></script>')
                with self.assertRaises(FrontendResourceError):
                    validate_frontend(index)
        index.write_text('<base href="./"><base href="./assets/">')
        with self.assertRaisesRegex(FrontendResourceError, '重复'):
            validate_frontend(index)

    def test_missing_resource_under_base_is_diagnosed_without_raw_path(self):
        index = self.make_index()
        index.write_text('<base href="./missing/"><script src="entry.js"></script>')
        with self.assertRaisesRegex(FrontendResourceError, 'entry.js') as caught:
            validate_frontend(index)
        self.assertNotIn(str(self.root), str(caught.exception))

    def test_deferred_attach_does_not_spend_native_startup_budget(self):
        loader = WindowsFrontendLoader(self.make_index())
        window = self.fake_window(None)
        with patch('sjtu_learning_assistant.frontend_startup.threading.Timer') as timer:
            loader.attach(window, start_timeout=False)
            timer.assert_not_called()
            self.assertEqual('bootstrap', loader._state)
            loader.arm_timeout()
            timer.assert_called_once_with(30, loader._timed_out)
            timer.return_value.start.assert_called_once_with()
            loader.arm_timeout()
            timer.assert_called_once()

    def test_deferred_loader_cannot_arm_after_close(self):
        loader = WindowsFrontendLoader(self.make_index())
        window = self.fake_window(None)
        with patch('sjtu_learning_assistant.frontend_startup.threading.Timer') as timer:
            loader.attach(window, start_timeout=False)
            window.events.closed.fire()
            loader.arm_timeout()
            timer.assert_not_called()
            window.events.loaded.fire()
            self.assertEqual('closed', loader._state)

    def test_terminal_state_cannot_arm_even_before_finish_event(self):
        for state in ('failed', 'closed', 'loaded'):
            with self.subTest(state=state):
                loader = WindowsFrontendLoader(self.make_index())
                loader._window = self.fake_window(None)
                loader._state = state
                with patch('sjtu_learning_assistant.frontend_startup.threading.Timer') as timer:
                    loader.arm_timeout()
                    timer.assert_not_called()

    def test_failure_uses_independent_fixed_metadata_log(self):
        success, failures, reports = [], [], []
        loader = WindowsFrontendLoader(self.make_index(), log=success.append,
                                       error_log=failures.append, report=reports.append)
        loader._window = self.fake_window(None)
        loader._state = 'mapping'
        loader._timed_out()
        self.assertEqual([], success)
        self.assertEqual(['frontend-startup stage=mapping code=timeout'], failures)
        self.assertEqual(1, len(reports))
        loader._timed_out()
        self.assertEqual(1, len(failures))

    def test_initialization_without_loaded_event_has_bounded_failure(self):
        reports, reported = [], threading.Event()
        def report(message):
            reports.append(message)
            reported.set()
        loader = WindowsFrontendLoader(self.make_index(), report=report, timeout_seconds=0.03)
        window = self.fake_window(None)
        loader.attach(window)
        self.assertTrue(reported.wait(1))
        self.assertEqual('failed', loader._state)
        self.assertIn('初始化超时', reports[0])
        self.assertIn('数据目录写入权限', reports[0])
        self.assertNotIn(str(self.root), reports[0])
        window.events.loaded.fire()
        self.assertEqual('failed', loader._state)

    def test_close_cancels_initialization_and_rejects_late_loaded(self):
        reports = []
        loader = WindowsFrontendLoader(self.make_index(), report=reports.append)
        window = self.fake_window(None)
        loader.attach(window)
        window.events.closed.fire()
        loader._timed_out()
        window.events.loaded.fire()
        self.assertEqual('closed', loader._state)
        self.assertTrue(loader._finished.is_set())
        self.assertEqual([], reports)

    def test_mapping_is_queued_on_ui_and_rejects_late_work_after_close(self):
        calls, queued = [], []
        core = SimpleNamespace(NavigationCompleted=Event())
        core.SetVirtualHostNameToFolderMapping = lambda *args: calls.append('map')
        core.Navigate = lambda url: calls.append('navigate')
        window = self.fake_window(core)
        window.native.BeginInvoke = queued.append
        loader = WindowsFrontendLoader(self.make_index())
        loader.attach(window)
        modules = {'System': SimpleNamespace(Action=lambda fn: fn),
            'Microsoft.Web.WebView2.Core': SimpleNamespace(
                CoreWebView2HostResourceAccessKind=SimpleNamespace(DenyCors='deny'))}
        with patch.dict('sys.modules', modules):
            window.events.loaded.fire()
        self.assertEqual('mapping', loader._state)
        self.assertEqual([], calls)
        self.assertEqual(1, len(queued))
        window.events.closed.fire()
        queued[0]()
        self.assertEqual([], calls)

    def test_navigation_success_requires_correct_document_shell_and_bridge(self):
        for missing in ('app_shell', 'bridge_ready', 'frontend_url'):
            with self.subTest(missing=missing):
                reports, reported = [], threading.Event()
                def report(message):
                    reports.append(message)
                    reported.set()
                loader = WindowsFrontendLoader(self.make_index(), report=report, timeout_seconds=0.03)
                value = dict(frontend_url=loader.url, app_shell=True, bridge_ready=True)
                value[missing] = False if missing != 'frontend_url' else 'https://example.invalid/'
                window = self.fake_window(None)
                window.evaluate_js = lambda _script: value
                loader.attach(window)
                loader._state = 'navigating'
                loader._navigation_starting(None, SimpleNamespace(Uri=loader.url, NavigationId=1))
                loader._navigation_completed(None, SimpleNamespace(IsSuccess=True, NavigationId=1))
                self.assertTrue(reported.wait(1))
                self.assertEqual('failed', loader._state)
                self.assertIn('限定时间', reports[0])

    def test_late_probe_after_close_cannot_mark_loaded(self):
        entered, release = threading.Event(), threading.Event()
        loader = WindowsFrontendLoader(self.make_index())
        window = self.fake_window(None)
        def evaluate(_script):
            entered.set()
            release.wait(1)
            return dict(frontend_url=loader.url, app_shell=True, bridge_ready=True)
        window.evaluate_js = evaluate
        loader.attach(window)
        loader._state = 'navigating'
        loader._navigation_starting(None, SimpleNamespace(Uri=loader.url, NavigationId=1))
        loader._navigation_completed(None, SimpleNamespace(IsSuccess=True, NavigationId=1))
        self.assertTrue(entered.wait(1))
        window.events.closed.fire()
        release.set()
        self.assertEqual('closed', loader._state)

    def test_stale_navigation_id_and_private_status_are_rejected(self):
        reports = []
        loader = WindowsFrontendLoader(self.make_index(), report=reports.append)
        window = self.fake_window(None)
        loader.attach(window)
        loader._state = 'navigating'
        loader._navigation_starting(None, SimpleNamespace(Uri=loader.url, NavigationId=8))
        loader._navigation_completed(None, SimpleNamespace(IsSuccess=False, NavigationId=7, WebErrorStatus='old'))
        self.assertEqual('navigating', loader._state)
        self.assertEqual([], reports)
        loader._navigation_completed(None, SimpleNamespace(IsSuccess=False, NavigationId=8, WebErrorStatus='private/path'))
        self.assertEqual('failed', loader._state)
        self.assertIn('Unknown', reports[0])
        self.assertNotIn('private', reports[0])

    def test_old_completion_before_target_start_cannot_swallow_target_failure(self):
        reports, errors, threads = [], [], []
        html_seen = threading.Event()
        loader = WindowsFrontendLoader(self.make_index(), report=reports.append, error_log=errors.append)
        window = self.fake_window(None)
        window.evaluate_js = Mock(return_value={})
        def load_html(source):
            window.html.append(source)
            html_seen.set()
        window.load_html = load_html
        loader.attach(window, start_timeout=False)
        loader._state = 'navigating'
        original_thread = threading.Thread
        def create_thread(*args, **kwargs):
            thread = original_thread(*args, **kwargs)
            threads.append(thread)
            return thread
        try:
            with patch('sjtu_learning_assistant.frontend_startup.threading.Thread', side_effect=create_thread):
                loader._navigation_completed(SimpleNamespace(Source='about:blank'),
                    SimpleNamespace(IsSuccess=True, NavigationId=1))
                self.assertEqual('navigating', loader._state)
                self.assertIsNone(loader._navigation_id)
                window.evaluate_js.assert_not_called()
                self.assertEqual([], threads)
                self.assertEqual([], reports)
                loader._navigation_starting(None, SimpleNamespace(Uri=loader.url, NavigationId=2))
                loader._navigation_completed(SimpleNamespace(Source=loader.url),
                    SimpleNamespace(IsSuccess=False, NavigationId=2, WebErrorStatus='ConnectionAborted'))
                self.assertEqual('failed', loader._state)
                self.assertTrue(html_seen.wait(1))
                self.assertEqual(1, len(reports))
                self.assertIn('ConnectionAborted', reports[0])
                self.assertEqual(['frontend-startup stage=navigating code=navigation_failure'], errors)
                loader._navigation_completed(None, SimpleNamespace(IsSuccess=False, NavigationId=2))
                loader._timed_out()
                self.assertEqual(1, len(reports))
                self.assertEqual(1, len(errors))
                self.assertEqual(1, len(window.html))
        finally:
            loader._closed()
            for thread in threads:
                thread.join(1)
                self.assertFalse(thread.is_alive())

    def test_error_html_starts_while_native_report_is_still_blocked(self):
        entered, release, html_seen = threading.Event(), threading.Event(), threading.Event()
        reports, errors, threads = [], [], []
        def report(message):
            reports.append(message)
            entered.set()
            release.wait(2)
        loader = WindowsFrontendLoader(self.make_index(), report=report, error_log=errors.append)
        window = self.fake_window(None)
        def load_html(source):
            window.html.append(source)
            html_seen.set()
        window.load_html = load_html
        loader.attach(window, start_timeout=False)
        original_thread = threading.Thread
        def create_thread(*args, **kwargs):
            thread = original_thread(*args, **kwargs)
            threads.append(thread)
            return thread
        with patch('sjtu_learning_assistant.frontend_startup.threading.Thread', side_effect=create_thread):
            failure = original_thread(target=lambda: loader._failed('synthetic', code='timeout'))
            failure.start()
            try:
                self.assertTrue(entered.wait(1))
                self.assertTrue(html_seen.wait(1))
                self.assertTrue(failure.is_alive())
                self.assertEqual('failed', loader._state)
                self.assertTrue(loader._finished.is_set())
                self.assertEqual(1, len(window.html))
                self.assertEqual(1, len(threads))
                self.assertTrue(threads[0].daemon)
                loader._failed('duplicate')
                self.assertEqual(1, len(reports))
                self.assertEqual(1, len(errors))
                self.assertEqual(1, len(threads))
            finally:
                release.set()
                failure.join(1)
            self.assertFalse(failure.is_alive())
        for thread in threads:
            thread.join(1)
            self.assertFalse(thread.is_alive())

    def test_report_is_independent_of_failure_html_native_stall(self):
        reports, entered, release = [], threading.Event(), threading.Event()
        loader = WindowsFrontendLoader(self.make_index(), report=reports.append)
        window = self.fake_window(None)
        def load_html(_source):
            entered.set()
            release.wait(1)
        window.load_html = load_html
        loader.attach(window)
        loader._failed('安全的初始化错误')
        self.assertTrue(reports)
        self.assertTrue(entered.wait(1))
        release.set()

    def test_queued_failure_html_rejects_closed_window(self):
        queued, reports, errors = [], [], []
        loader = WindowsFrontendLoader(self.make_index(), report=reports.append, error_log=errors.append)
        window = self.fake_window(None)
        loader.attach(window, start_timeout=False)
        def create_thread(*, target, daemon):
            self.assertTrue(daemon)
            return SimpleNamespace(start=lambda: queued.append(target))
        with patch('sjtu_learning_assistant.frontend_startup.threading.Thread', side_effect=create_thread):
            loader._failed('synthetic', code='timeout')
            self.assertEqual(1, len(queued))
            loader._closed()
            queued[0]()
            loader._failed('late duplicate')
        self.assertEqual('closed', loader._state)
        self.assertEqual([], window.html)
        self.assertEqual(1, len(reports))
        self.assertEqual(['frontend-startup stage=bootstrap code=timeout'], errors)

    def test_close_before_failure_worker_queue_creates_no_thread(self):
        reports = []
        loader = WindowsFrontendLoader(self.make_index(), report=reports.append)
        window = self.fake_window(None)
        loader.attach(window, start_timeout=False)
        # Closing after failure recording but before scheduling must also
        # reject a new worker, while preserving the first error report.
        loader.error_log = lambda _message: loader._closed()
        with patch('sjtu_learning_assistant.frontend_startup.threading.Thread') as thread:
            loader._failed('synthetic')
            thread.assert_not_called()
            loader._failed('late duplicate')
            thread.assert_not_called()
        self.assertEqual('closed', loader._state)
        self.assertEqual([], window.html)
        self.assertEqual(1, len(reports))

    def test_failure_worker_start_error_keeps_single_report(self):
        reports, errors = [], []
        loader = WindowsFrontendLoader(self.make_index(), report=reports.append, error_log=errors.append)
        window = self.fake_window(None)
        loader.attach(window, start_timeout=False)
        with patch('sjtu_learning_assistant.frontend_startup.threading.Thread') as thread:
            thread.return_value.start.side_effect = RuntimeError('worker-unavailable')
            loader._failed('synthetic', code='timeout')
            loader._failed('duplicate')
            thread.assert_called_once()
            thread.return_value.start.assert_called_once_with()
        self.assertEqual('failed', loader._state)
        self.assertTrue(loader._finished.is_set())
        self.assertEqual([], window.html)
        self.assertEqual(1, len(reports))
        self.assertEqual(['frontend-startup stage=bootstrap code=timeout'], errors)

    def test_invalid_url_is_safe_resource_error(self):
        index = self.make_index()
        for source in ('<base href="https://[invalid/">', '<script src="https://[invalid/"></script>'):
            index.write_text(source)
            with self.assertRaises(FrontendResourceError) as caught:
                validate_frontend(index)
            self.assertNotIn('[invalid', str(caught.exception))

    def test_empty_asset_is_rejected_before_navigation(self):
        index = self.make_index()
        (self.root / 'assets' / 'entry.js').write_bytes(b'')
        with self.assertRaisesRegex(FrontendResourceError, '空的界面资源'):
            validate_frontend(index)

    def test_resource_read_permission_error_is_sanitized(self):
        index = self.make_index()
        original = Path.open
        def open_resource(path, *args, **kwargs):
            if path.name == 'entry.js':
                raise PermissionError('private-profile-path')
            return original(path, *args, **kwargs)
        with patch.object(Path, 'open', open_resource):
            with self.assertRaisesRegex(FrontendResourceError, '无法读取') as caught:
                validate_frontend(index)
        self.assertNotIn('private-profile-path', str(caught.exception))

    def test_logger_and_report_failure_do_not_stop_failure_page(self):
        window = self.fake_window(None)
        entered = threading.Event()
        window.load_html = lambda _source: entered.set()
        def broken(_text):
            raise OSError('log-or-modal-unavailable')
        loader = WindowsFrontendLoader(self.make_index(), log=broken, report=broken)
        loader.attach(window)
        loader._failed('安全的初始化失败')
        self.assertEqual('failed', loader._state)
        self.assertTrue(entered.wait(1))


if __name__ == '__main__': unittest.main()
