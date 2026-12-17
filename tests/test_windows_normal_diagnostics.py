"""被动窗口诊断的隐私、归属、原门禁合同和监管期限回归。"""
import ctypes
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import subprocess
import time

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/diagnose_windows_normal_startup.py'
spec = importlib.util.spec_from_file_location('windows_normal_diagnostic_subject', SCRIPT)
diagnostic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diagnostic)
normal = diagnostic.normal


def bundle_fixture(root):
    bundle = root / 'synthetic bundle'
    frontend = bundle / '_internal/dashboard-web/dist'
    (frontend / 'assets').mkdir(parents=True)
    (bundle / 'SJTU Learning Assistant.exe').write_bytes(b'synthetic-executable')
    (frontend / 'index.html').write_text('<!doctype html><script src="assets/app.js"></script>', encoding='utf-8')
    (frontend / 'assets/app.js').write_text('synthetic-resource', encoding='utf-8')
    return bundle


def profile_fixture(root):
    line = '.'.join(normal.__version__.split('.')[:2])
    profile = root / 'version-profiles' / line
    (profile / 'data').mkdir(parents=True, exist_ok=True)
    (profile / 'profile.json').write_text(json.dumps(dict(format=1, line=line, version=normal.__version__,
        database_seed='empty', original_profile_preserved=True)), encoding='utf-8')
    (root / 'version-profiles/active.json').write_text(json.dumps(dict(format=1, line=line, version=normal.__version__)), encoding='utf-8')
    with sqlite3.connect(profile / 'data/app.db') as db:
        db.executescript('CREATE TABLE IF NOT EXISTS alembic_version(version_num TEXT);'
                        'CREATE TABLE IF NOT EXISTS courses(id INTEGER);'
                        'CREATE TABLE IF NOT EXISTS assignments(id INTEGER);'
                        'CREATE TABLE IF NOT EXISTS items(id INTEGER);')
        if not db.execute('SELECT COUNT(*) FROM alembic_version').fetchone()[0]:
            db.execute('INSERT INTO alembic_version VALUES (?)', (normal.expected_schema_version(),))


def fake_native(monkeypatch, *, fault=None):
    natives, events = [], []
    def init(self, application, env, cwd):
        self.application, self.env, self.cwd = application, env, cwd
        self.closed = False
        self.active = 2
        natives.append(self)
    def window(self):
        if fault == 'window':
            raise normal.GateError('window', 'wrong_target')
        return 123
    def listener(self, port):
        if fault == 'listener':
            raise normal.GateError('page', 'wrong_target')
        return True
    def close(self, hwnd, deadline):
        assert hwnd == 123
        events.append(('normal_close', deadline))
        if fault == 'close':
            raise normal.GateError('close', 'normal_close_failed')
        profile_fixture(Path(self.env['SJTU_VERSION_ROOT']))
        self.closed, self.active = True, 0
    def cleanup(self):
        events.append(('cleanup', self.active))
        self.active = 0
        return fault != 'cleanup'
    monkeypatch.setattr(normal.OwnedWindowsProcess, '__init__', init)
    monkeypatch.setattr(normal.OwnedWindowsProcess, 'active_count', lambda self: self.active)
    monkeypatch.setattr(normal.OwnedWindowsProcess, 'window', window)
    monkeypatch.setattr(normal.OwnedWindowsProcess, 'owns_listener', listener)
    monkeypatch.setattr(normal.OwnedWindowsProcess, 'normal_close', close)
    monkeypatch.setattr(normal.OwnedWindowsProcess, 'cleanup', cleanup)
    monkeypatch.setattr(diagnostic.TracedOwnedWindowsProcess, 'owned_windows',
                        lambda self: [{'visible': True, 'title': 'sjtu', 'class': 'windows_forms'}])
    return natives, events


def fake_launch(monkeypatch, *, fault=None):
    targets, deadlines, calls = {}, [], []
    def discover(port, url, deadline):
        deadlines.append(deadline)
        targets[port] = url
        if fault == 'target':
            raise normal.GateError('page', 'wrong_target')
        return {'id': 'owned-page', 'url': url, 'type': 'page',
                'webSocketDebuggerUrl': f'ws://127.0.0.1:{port}/devtools/page/owned-page'}
    monkeypatch.setattr(normal, 'discover_target', discover)
    class Client:
        def __init__(self, url, port, deadline):
            self.target_url, self.closed = targets[port], False
            deadlines.append(deadline)
        def call(self, method, params, stage):
            calls.append((method, stage))
            return {'targetInfo': {'targetId': 'owned-page', 'url': self.target_url, 'type': 'page'}}
        def evaluate(self, expression, stage):
            calls.append(('evaluate', stage))
            if stage == 'render':
                return {'frontend_url': self.target_url, 'app_shell': True, 'bridge_ready': True}
            assert "invoke('settings_status', {})" in expression
            assert "invoke('overview', {})" in expression
            result = {key: True for key in ('settings_ok', 'overview_ok', 'credentials_absent',
                'archive_isolated', 'ai_disabled', 'recording_disabled', 'local_credentials_ready', 'overview_empty')}
            if fault == 'bridge':
                result['overview_ok'] = False
            return result
        def close(self):
            self.closed = True
    def launch(*args, **kwargs):
        deadlines.append(args[-1])
        return normal.run_launch(*args, **kwargs, cdp_factory=Client)
    return launch, deadlines, calls


def test_real_normal_flow_keeps_all_proofs_hashes_roots_and_110_second_deadline(tmp_path, monkeypatch):
    before_hash = hashlib.sha256(Path(normal.__file__).read_bytes()).hexdigest()
    natives, events = fake_native(monkeypatch)
    launch, deadlines, calls = fake_launch(monkeypatch)
    start = time.monotonic()
    result = diagnostic.run_diagnostic(bundle_fixture(tmp_path), require_windows=False, _run_launch=launch)
    assert result['ok'] and diagnostic.valid_trace(result)
    report = result['normal_report']
    assert set(report['cases']) == {'clean', 'corrupt-cache'}
    assert report['cases']['corrupt-cache']['bootstrap']['ok']
    assert report['cases']['corrupt-cache']['cache_preserved']
    assert len(natives) == 3 and all(native.closed for native in natives)
    assert len(set(deadlines)) == 1 and 109 < deadlines[0] - start <= 110.1
    assert [event[0] for event in events] == ['normal_close', 'cleanup'] * 3
    assert calls.count(('evaluate', 'bridge')) == 3 and calls.count(('evaluate', 'render')) == 3
    snapshots = [event for event in result['trace'] if event['event'] == 'before_cleanup']
    assert len(snapshots) == 3
    assert all(event['first_matching_hwnd'] == 123 and event['owned_listener_seen'] and event['matching_target_seen'] for event in snapshots)
    assert all(all(event['profile'].values()) for event in snapshots)
    assert hashlib.sha256(Path(normal.__file__).read_bytes()).hexdigest() == before_hash == diagnostic.NORMAL_SHA256
    assert str(tmp_path) not in json.dumps(result)


@pytest.mark.parametrize('fault, stage, reason', [
    ('window', 'window', 'wrong_target'), ('listener', 'page', 'wrong_target'),
    ('target', 'page', 'wrong_target'), ('bridge', 'bridge', 'bridge_failed'),
    ('close', 'close', 'normal_close_failed'), ('cleanup', 'cleanup', 'cleanup_failed'),
])
def test_original_failure_judgment_and_cleanup_are_unchanged(tmp_path, monkeypatch, fault, stage, reason):
    natives, events = fake_native(monkeypatch, fault=fault)
    launch, _, _ = fake_launch(monkeypatch, fault=fault)
    result = diagnostic.run_diagnostic(bundle_fixture(tmp_path), require_windows=False, _run_launch=launch)
    assert not result['ok'] and diagnostic.valid_trace(result)
    assert (result['normal_report']['stage'], result['normal_report']['reason']) == (stage, reason)
    assert result['normal_report']['cases']['clean']['normal_gui_invoked']
    snapshot = next(event for event in result['trace'] if event['event'] == 'before_cleanup')
    assert snapshot['active'] == (0 if fault == 'cleanup' else 2)
    assert events[-1][0] == 'cleanup' and natives[0].active == 0


def test_trace_failures_cannot_block_normal_success_or_precleanup_profile_flags(tmp_path, monkeypatch):
    fake_native(monkeypatch)
    launch, _, _ = fake_launch(monkeypatch)
    def fail_windows(self):
        raise RuntimeError('synthetic private path or credential must never be logged')
    monkeypatch.setattr(diagnostic.TracedOwnedWindowsProcess, 'owned_windows', fail_windows)
    result = diagnostic.run_diagnostic(bundle_fixture(tmp_path), require_windows=False, _run_launch=launch)
    assert result['ok'] and diagnostic.valid_trace(result) and result['trace_failures'] > 0
    assert all(all(event['profile'].values()) for event in result['trace'] if event['event'] == 'before_cleanup')
    assert 'private path' not in json.dumps(result)
    monkeypatch.setattr(diagnostic.Trace, 'record', lambda *a, **k: (_ for _ in ()).throw(RuntimeError('secret')))
    result = diagnostic.run_diagnostic(bundle_fixture(tmp_path / 'second'), require_windows=False, _run_launch=launch)
    assert result['ok'] and result['trace'] == [] and result['trace_failures'] > 0


def test_state_transitions_capacity_and_final_snapshot_are_bounded():
    trace = diagnostic.Trace()
    trace.record('clean', 1, 'window', {'state': 'pending'})
    trace.record('clean', 1, 'window', {'state': 'pending'})
    trace.record('clean', 1, 'window', {'state': 'matched'})
    assert [event['state'] for event in trace.events] == ['pending', 'matched']
    for active in range(200):
        trace.record('clean', 1, 'job', {'active': active})
    assert len(trace.events) == 128 and trace.dropped == 74
    trace.record('clean', 1, 'job', {'active': 0}, force=True)
    assert len(trace.events) == 128 and trace.events[-1]['active'] == 0


@pytest.mark.parametrize('text, modules, imported, bootloader', [
    ("Traceback:\nModuleNotFoundError: No module named 'pythonnet'\n", ['pythonnet'], False, False),
    ('ModuleNotFoundError: No module named "clr.loader"', ['clr.loader'], False, False),
    ("ModuleNotFoundError: No module named '/Users/private/token'", [], False, False),
    ("ModuleNotFoundError: No module named 'module;password'", [], False, False),
    ("ModuleNotFoundError: No module named 'module' secret", [], False, False),
    ('ImportError: cannot load private C:\\account\\secret.dll', [], True, False),
    ('Failed to execute script with private exception', [], False, True),
    ('arbitrary private text', [], False, False),
])
def test_only_strict_missing_module_import_type_or_bootloader_flag_can_escape(text, modules, imported, bootloader):
    assert diagnostic.dialog_flags(text) == {'missing_modules': modules, 'import_error': imported,
                                           'bootloader_failed_script': bootloader}


class Function:
    def __init__(self, function):
        self.function = function
    def __call__(self, *args):
        return self.function(*args)


def test_windows_are_filtered_to_owned_application_before_reading_titles_or_dialogs(monkeypatch, tmp_path):
    monkeypatch.setattr(ctypes, 'WINFUNCTYPE', lambda *args: lambda callback: callback, raising=False)
    trace = diagnostic.Trace()
    native = object.__new__(diagnostic.TracedOwnedWindowsProcess)
    native.trace, native.application, native.job = trace, tmp_path / 'application.exe', 900
    closed, read_titles, dialog_parents = [], [], []
    class Kernel:
        OpenProcess = Function(lambda access, inherit, pid: pid)
        IsProcessInJob = Function(lambda handle, job, member: setattr(member._obj, 'value', handle != 3) or 1)
        QueryFullProcessImageNameW = Function(lambda handle, flags, text, size: setattr(text, 'value', str(native.application if handle != 4 else tmp_path / 'other.exe')) or 1)
        CloseHandle = Function(lambda handle: closed.append(handle) or 1)
    class User:
        def title(self, hwnd, text, length):
            read_titles.append(hwnd)
            text.value = {1: 'SJTU 学习助手', 2: 'private credential window',
                          11: "C:\\private\\file.py\nModuleNotFoundError: No module named 'clr'",
                          12: 'ImportError: private secret\nFailed to execute script'}.get(hwnd, 'secret')
            return len(text.value)
        def children(self, hwnd, callback, data):
            dialog_parents.append(hwnd)
            for child in (11, 12, 3, 4):
                if not callback(child, data):
                    break
            return 1
        def control(self, hwnd, message, size, address, flags, timeout, result):
            assert message == 0xD and flags == 0x3 and 0 < timeout <= 25
            text = {11: "C:\\private\\file.py\nModuleNotFoundError: No module named 'clr'",
                    12: 'ImportError: private secret\nFailed to execute script'}[hwnd]
            buffer = ctypes.create_unicode_buffer(text)
            ctypes.memmove(address, buffer, ctypes.sizeof(buffer))
            result._obj.value = len(text)
            return 1
    user = User()
    user.EnumWindows = Function(lambda callback, data: all(callback(hwnd, data) for hwnd in (1, 2, 3, 4)))
    user.GetWindowThreadProcessId = Function(lambda hwnd, pid: setattr(pid._obj, 'value', hwnd) or 1)
    user.GetWindowTextW = Function(user.title)
    user.GetClassNameW = Function(lambda hwnd, text, length: setattr(text, 'value', '#32770' if hwnd == 2 else 'WindowsForms.synthetic') or 1)
    user.IsWindowVisible = Function(lambda hwnd: hwnd != 2)
    user.EnumChildWindows = Function(user.children)
    user.SendMessageTimeoutW = Function(user.control)
    native.kernel, native.user = Kernel(), user
    windows = native.owned_windows()
    assert len(windows) == 2 and dialog_parents == [2]
    assert not {3, 4} & set(read_titles)
    assert closed == [1, 2, 11, 12, 3, 4, 3, 4]
    assert windows[1] == {'visible': False, 'title': 'other', 'class': 'dialog',
                          'error': {'missing_modules': ['clr'], 'import_error': True, 'bootloader_failed_script': True}}
    serialized = json.dumps(windows)
    assert 'secret' not in serialized and 'private' not in serialized and str(tmp_path) not in serialized


def test_hung_dialog_controls_have_25ms_reads_and_250ms_total_budget(monkeypatch):
    monkeypatch.setattr(ctypes, 'WINFUNCTYPE', lambda *args: lambda callback: callback, raising=False)
    clock, timeouts = [0.0], []
    monkeypatch.setattr(diagnostic.time, 'monotonic', lambda: clock[0])
    native = object.__new__(diagnostic.TracedOwnedWindowsProcess)
    native.trace = diagnostic.Trace()
    native.application = Path('/synthetic/application.exe')
    native._process_identity = lambda pid: native.application
    class User:
        def controls(self, hwnd, callback, data):
            for child in range(100):
                if not callback(child, data):
                    break
            return 1
        def read(self, hwnd, message, size, address, flags, timeout, result):
            timeouts.append(timeout)
            clock[0] += timeout / 1000
            return 0
    user = User()
    user.EnumChildWindows = Function(user.controls)
    user.SendMessageTimeoutW = Function(user.read)
    user.GetWindowThreadProcessId = Function(lambda hwnd, pid: setattr(pid._obj, 'value', 1) or 1)
    native.user = user
    flags = native.dialog(2, diagnostic.SNAPSHOT_BUDGET_SECONDS)
    assert flags == {'missing_modules': [], 'import_error': False, 'bootloader_failed_script': False}
    assert timeouts and all(0 < timeout <= 25 for timeout in timeouts)
    assert len(timeouts) <= diagnostic.MAX_CHILDREN and clock[0] <= .251


def test_supervision_reuses_original_115_second_wait_and_4_second_reaping(tmp_path):
    processes = []
    class Process:
        def __init__(self, command, **kwargs):
            self.command, self.kwargs, self.waits, self.killed = command, kwargs, [], False
            processes.append(self)
        def wait(self, timeout):
            self.waits.append(timeout)
            if len(self.waits) == 1:
                raise subprocess.TimeoutExpired(self.command, timeout)
            return -9
        def kill(self):
            self.killed = True
    def supervisor(command, path):
        return normal.supervise_worker(command, path, popen=Process)
    result = diagnostic.supervise(tmp_path / 'bundle', supervisor=supervisor)
    assert not result['ok'] and result['normal_report']['reason'] == 'timeout'
    assert result['trace'] == [] and diagnostic.valid_trace(result)
    assert processes[0].waits == [115, 4] and processes[0].killed
    assert all(processes[0].kwargs[key] == subprocess.DEVNULL for key in ('stdin', 'stdout', 'stderr'))


def test_supervision_accepts_only_trace_for_the_original_validated_report(tmp_path, monkeypatch):
    fake_native(monkeypatch)
    launch, _, _ = fake_launch(monkeypatch)
    report = diagnostic.run_diagnostic(bundle_fixture(tmp_path), require_windows=False, _run_launch=launch)
    waits = []
    class Process:
        def __init__(self, command, **kwargs):
            output = Path(command[command.index('--output') + 1])
            normal_output = Path(command[command.index('--normal-output') + 1])
            diagnostic.write_json(output, report)
            diagnostic.write_json(normal_output, report['normal_report'])
        def wait(self, timeout):
            waits.append(timeout)
            return 0
    result = diagnostic.supervise(tmp_path / 'bundle', supervisor=lambda command, path: normal.supervise_worker(command, path, popen=Process))
    assert result == report and waits == [115]
    report['trace'][0]['credential'] = 'synthetic-private-value'
    result = diagnostic.supervise(tmp_path / 'bundle', supervisor=lambda command, path: normal.supervise_worker(command, path, popen=Process))
    assert result['ok'] and result['trace'] == []
    assert 'private-value' not in json.dumps(result)


def test_safe_stdout_summary_contains_no_trace_path_or_dialog_text(tmp_path, monkeypatch, capsys):
    report = diagnostic.diagnostic_report(normal.failure_report('window', 'timeout'), diagnostic.Trace())
    monkeypatch.setattr(diagnostic.sys, 'platform', 'win32')
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    monkeypatch.setattr(diagnostic, 'supervise', lambda bundle: report)
    output = tmp_path / 'private-path' / 'diagnostic.json'
    assert diagnostic.main(['--bundle', str(tmp_path / 'bundle'), '--output', str(output)]) == 2
    summary = json.loads(capsys.readouterr().out)
    assert set(summary) == {'ok', 'check', 'stage', 'reason', 'trace_count'}
    assert str(tmp_path) not in json.dumps(summary)
    assert json.loads(output.read_text()) == report
