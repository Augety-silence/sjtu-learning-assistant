"""被动窗口诊断的隐私、归属、原门禁合同和监管期限回归。"""
import ctypes
from contextlib import contextmanager
import hashlib
import importlib.util
import http.server
import json
from pathlib import Path
from types import SimpleNamespace
import sqlite3
import socket
import struct
import subprocess
import threading
import time

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/diagnose_windows_normal_startup.py'
spec = importlib.util.spec_from_file_location('windows_normal_diagnostic_subject', SCRIPT)
diagnostic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diagnostic)
normal = diagnostic.normal


@contextmanager
def catalog_server(payload, *, status=200, drip=False):
    requests = []
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            self.send_response(status)
            self.end_headers()
            try:
                if drip:
                    for _ in range(100):
                        self.wfile.write(b' ')
                        self.wfile.flush()
                        time.sleep(.005)
                else:
                    self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                pass
        def log_message(self, *args):
            pass
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield server.server_port, requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)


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
    for method in ('__init__', 'call', 'evaluate', 'close'):
        monkeypatch.setattr(normal.CDPClient, method, getattr(Client, method))
    def launch(*args, **kwargs):
        deadlines.append(args[-1])
        return normal.run_launch(*args, **kwargs)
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


def probe_client(monkeypatch, result):
    client = object.__new__(diagnostic.TracedCDPClient)
    client.trace, client.case, client.launch = diagnostic.Trace(), 'clean', 1
    client.expected_url = 'http://127.0.0.1:49123/synthetic-private-expected'
    calls = []
    def call(self, method, params, stage):
        calls.append((method, params, stage))
        return {'result': {'value': result}}
    monkeypatch.setattr(normal.CDPClient, 'call', call)
    return client, calls


@pytest.mark.parametrize('result, kind, url, shell, bridge', [
    (None, 'none', 'missing', None, None),
    ('private response body', 'other', 'missing', None, None),
    ([], 'other', 'missing', None, None),
    ({}, 'dict', 'missing', None, None),
    ({'frontend_url': '', 'app_shell': 1, 'bridge_ready': 'true'}, 'dict', 'missing', None, None),
    ({'frontend_url': None, 'app_shell': False, 'bridge_ready': True}, 'dict', 'missing', False, True),
    ({'frontend_url': 'about:blank', 'app_shell': False, 'bridge_ready': False}, 'dict', 'bootstrap_about_blank', False, False),
    ({'frontend_url': 'https://private.invalid/path?token=secret', 'body': 'private body'}, 'dict', 'other', None, None),
    ({'frontend_url': 'http://127.0.0.1:49123/synthetic-private-expected', 'app_shell': True, 'bridge_ready': True}, 'dict', 'expected', True, True),
])
def test_original_cdp_evaluate_result_is_preserved_and_probe_trace_is_private(monkeypatch, result, kind, url, shell, bridge):
    client, calls = probe_client(monkeypatch, result)
    assert client.evaluate(normal.RENDER_PROBE, 'render') is result
    assert calls == [('Runtime.evaluate', {'expression': normal.RENDER_PROBE, 'awaitPromise': True,
                                         'returnByValue': True}, 'render')]
    event = client.trace.events[0]
    assert {key: event[key] for key in ('result_type', 'frontend_url', 'app_shell', 'bridge_ready')} == {
        'result_type': kind, 'frontend_url': url, 'app_shell': shell, 'bridge_ready': bridge}
    assert diagnostic.valid_event(event)
    text = json.dumps(event)
    assert 'private' not in text and '49123' not in text and 'secret' not in text


@pytest.mark.parametrize('fault', ['missing_result', 'exception_details', 'original_error'])
def test_original_cdp_protocol_error_is_not_reclassified_or_swallowed(monkeypatch, fault):
    client, _ = probe_client(monkeypatch, None)
    failure = normal.GateError('render', 'invalid_response')
    def call(self, *args):
        if fault == 'original_error':
            raise failure
        return {'exceptionDetails': {'text': 'private URL or body'}} if fault == 'exception_details' else {}
    monkeypatch.setattr(normal.CDPClient, 'call', call)
    with pytest.raises(normal.GateError) as caught:
        client.evaluate(normal.RENDER_PROBE, 'render')
    assert (caught.value.stage, caught.value.reason) == ('render', 'invalid_response')
    if fault == 'original_error':
        assert caught.value is failure
    assert list(client.trace.events) == []


def test_probe_logging_failure_and_nonprobe_expressions_do_not_change_evaluation(monkeypatch):
    result = {'frontend_url': 'about:blank', 'app_shell': False}
    client, calls = probe_client(monkeypatch, result)
    client.trace.record = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('private logging failure'))
    assert client.evaluate(normal.RENDER_PROBE, 'render') is result and client.trace.failures == 1
    assert client.evaluate('private bridge expression', 'bridge') is result and client.trace.failures == 1
    assert calls[-1][1]['expression'] == 'private bridge expression' and list(client.trace.events) == []


@pytest.mark.parametrize('probe, category', [(None, 'missing'), ({}, 'missing'),
    ({'frontend_url': 'about:blank'}, 'bootstrap_about_blank'),
    ({'frontend_url': 'https://private.invalid/?token=secret'}, 'other')])
def test_bad_first_probe_keeps_original_wrong_target_and_cleans_owned_job(tmp_path, monkeypatch, probe, category):
    natives, events = fake_native(monkeypatch)
    launch, _, calls = fake_launch(monkeypatch)
    original_evaluate = normal.CDPClient.evaluate
    def evaluate(self, expression, stage):
        if stage == 'render':
            calls.append(('bad_first_probe', stage))
            return probe
        return original_evaluate(self, expression, stage)
    monkeypatch.setattr(normal.CDPClient, 'evaluate', evaluate)
    result = diagnostic.run_diagnostic(bundle_fixture(tmp_path), require_windows=False, _run_launch=launch)
    assert not result['ok'] and diagnostic.valid_trace(result)
    assert (result['normal_report']['stage'], result['normal_report']['reason']) == ('render', 'wrong_target')
    render = [event for event in result['trace'] if event['event'] == 'render_probe']
    assert len(render) == 1 and render[0]['frontend_url'] == category
    assert calls.count(('Target.getTargetInfo', 'page')) == 1 and ('evaluate', 'bridge') not in calls
    assert events[-1][0] == 'cleanup' and not natives[0].closed and natives[0].active == 0
    assert 'private.invalid' not in json.dumps(result)


def test_initial_expected_page_frame_to_ready_frame_is_a_recorded_transition(tmp_path, monkeypatch):
    fake_native(monkeypatch)
    launch, deadlines, calls = fake_launch(monkeypatch)
    original_evaluate = normal.CDPClient.evaluate
    def evaluate(self, expression, stage):
        result = original_evaluate(self, expression, stage)
        if stage == 'render':
            self.frames = getattr(self, 'frames', 0) + 1
            if self.frames == 1:
                result.update(app_shell=False, bridge_ready=False)
        return result
    monkeypatch.setattr(normal.CDPClient, 'evaluate', evaluate)
    result = diagnostic.run_diagnostic(bundle_fixture(tmp_path), require_windows=False, _run_launch=launch)
    assert result['ok'] and diagnostic.valid_trace(result) and len(set(deadlines)) == 1
    render = [event for event in result['trace'] if event['event'] == 'render_probe']
    assert len(render) == 6
    assert [(event['frontend_url'], event['app_shell'], event['bridge_ready']) for event in render] == [
        ('expected', False, False), ('expected', True, True)] * 3
    assert calls.count(('evaluate', 'render')) == 6 and calls.count(('evaluate', 'bridge')) == 3


@pytest.mark.parametrize('field,value', [('frontend_url', 'http://private.invalid/secret'), ('result_type', 'object'),
    ('app_shell', 1), ('bridge_ready', 'true'), ('params', {'secret': True}), ('port', 49123)])
def test_render_probe_trace_schema_rejects_raw_urls_nonbool_flags_and_extra_fields(field, value):
    trace = diagnostic.Trace()
    trace.record('clean', 1, 'render_probe', diagnostic.probe_flags(None, 'expected'))
    event = dict(trace.events[0])
    assert diagnostic.valid_event(event)
    event[field] = value
    assert not diagnostic.valid_event(event)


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


EXPECTED_URL = 'https://sjtu-desktop-ui.invalid/index.html?build=0123456789abcdef'


@pytest.mark.parametrize('url, expected', [
    (EXPECTED_URL + '#private-secret', ('https', True, True, 'expected', 'expected', True)),
    ('about:blank', ('about', False, False, 'about_blank', 'missing', False)),
    ('https://sjtu-desktop-ui.invalid/index.html?build=fedcba9876543210',
     ('https', True, True, 'expected', 'different_build', False)),
    ('https://private.invalid/index.html?build=0123456789abcdef',
     ('https', False, False, 'expected', 'expected', False)),
    ('https://sjtu-desktop-ui.invalid:444/index.html?token=private-secret',
     ('https', True, False, 'expected', 'other', False)),
    ('file:///private-account/index.html', ('file', False, False, 'index', 'missing', False)),
    ('http://[invalid', ('invalid', False, False, 'invalid', 'invalid', False)),
    (None, ('missing', False, False, 'missing', 'missing', False)),
])
def test_target_info_observer_preserves_original_result_call_and_deadline_without_raw_identity(monkeypatch, url, expected):
    result = {'targetInfo': {'targetId': 'private-id', 'type': 'page', 'url': url,
                             'title': 'private-secret', 'private-body': 'secret'}}
    client, calls = probe_client(monkeypatch, None)
    client.expected_url, client.deadline = EXPECTED_URL, time.monotonic() + 1
    deadline = client.deadline
    def call(self, method, params, stage):
        calls.append((method, params, stage, self.deadline))
        return result
    monkeypatch.setattr(normal.CDPClient, 'call', call)
    assert client.call('Target.getTargetInfo', {}, 'page') is result
    assert calls == [('Target.getTargetInfo', {}, 'page', deadline)] and client.deadline == deadline
    event = client.trace.events[0]
    assert event['event'] == 'target_info' and diagnostic.valid_event(event)
    assert event['result_type'] == 'dict' and event['target_info_type'] == 'dict' and event['type'] == 'page'
    assert tuple(event[key] for key in ('scheme', 'same_host', 'same_origin', 'path_identity',
                                       'query_identity', 'exact_expected')) == expected
    assert all(value not in json.dumps(event) for value in ('private', 'secret', '0123456789abcdef', '444'))


@pytest.mark.parametrize('result, result_type, info_type', [
    (None, 'none', 'missing'), ('private-secret', 'other', 'missing'),
    ({}, 'dict', 'missing'), ({'targetInfo': None}, 'dict', 'missing'),
    ({'targetInfo': 'private-secret'}, 'dict', 'other'), ({'targetInfo': {}}, 'dict', 'dict'),
])
def test_target_info_shape_is_sanitized_and_original_response_is_preserved(monkeypatch, result, result_type, info_type):
    client, _ = probe_client(monkeypatch, None)
    monkeypatch.setattr(normal.CDPClient, 'call', lambda *_args: result)
    assert client.call('Target.getTargetInfo', {}, 'page') is result
    event = client.trace.events[0]
    assert (event['result_type'], event['target_info_type']) == (result_type, info_type)
    assert diagnostic.valid_event(event) and 'private' not in json.dumps(event)


@pytest.mark.parametrize('fault', ['classification', 'record', 'original_error', 'other_method'])
def test_target_info_observation_failure_does_not_change_original_response_or_exception(monkeypatch, fault):
    result, failure = {'targetInfo': {'url': EXPECTED_URL, 'type': 'page'}}, normal.GateError('page', 'timeout')
    client, calls = probe_client(monkeypatch, None)
    def call(self, method, params, stage):
        calls.append((method, params, stage))
        if fault == 'original_error':
            raise failure
        return result
    def fail(*_args, **_kwargs):
        raise RuntimeError('private-secret')
    monkeypatch.setattr(normal.CDPClient, 'call', call)
    if fault == 'classification':
        monkeypatch.setattr(diagnostic, 'target_info_flags', fail)
    elif fault == 'record':
        client.trace.record = fail
    method = 'Runtime.evaluate' if fault == 'other_method' else 'Target.getTargetInfo'
    if fault == 'original_error':
        with pytest.raises(normal.GateError) as caught:
            client.call(method, {}, 'page')
        assert caught.value is failure
    else:
        assert client.call(method, {}, 'page') is result
    assert calls == [(method, {}, 'page')] and not client.trace.events
    assert client.trace.failures == (1 if fault in ('classification', 'record') else 0)


@pytest.mark.parametrize('url, query, host', [
    ('https://sjtu-desktop-ui.invalid/index.html?build=fedcba9876543210', 'different_build', True),
    ('https://private.invalid/index.html?token=private-secret', 'other', False),
    ('file:///private-account/index.html', 'missing', False),
])
def test_target_info_url_mismatch_keeps_original_rejection_and_cleanup_before_render(tmp_path, monkeypatch, url, query, host):
    natives, events = fake_native(monkeypatch)
    launch, deadlines, calls = fake_launch(monkeypatch)
    def call(self, method, params, stage):
        calls.append((method, stage))
        return {'targetInfo': {'targetId': 'owned-page', 'type': 'page', 'url': url}}
    monkeypatch.setattr(normal.CDPClient, 'call', call)
    result = diagnostic.run_diagnostic(bundle_fixture(tmp_path), require_windows=False, _run_launch=launch)
    assert not result['ok'] and diagnostic.valid_trace(result)
    report = result['normal_report']
    assert (report['stage'], report['reason']) == ('page', 'wrong_target')
    assert report['cases']['clean']['target_info_mismatch'] == 'url'
    assert report['cases']['clean']['target_info_initial_blank'] is False
    assert calls == [('Target.getTargetInfo', 'page')] and len(set(deadlines)) == 1
    event = next(event for event in result['trace'] if event['event'] == 'target_info')
    assert event['query_identity'] == query and event['same_host'] is host and not event['exact_expected']
    assert events[-1][0] == 'cleanup' and natives[0].active == 0 and not natives[0].closed
    assert all(value not in json.dumps(result) for value in ('private', 'secret', 'fedcba9876543210'))


@pytest.mark.parametrize('field, value', [
    ('scheme', 'https://private.invalid'), ('type', 'private-secret'), ('type', []),
    ('path_identity', '/private/secret'), ('query_identity', 'token=private-secret'),
    ('same_origin', 1), ('same_host', 'true'), ('exact_expected', 1),
    ('result_type', 'private-secret'), ('target_info_type', {}), ('url', EXPECTED_URL), ('id', 'private-id'),
])
def test_target_info_schema_rejects_raw_identity_and_nonboolean_flags(monkeypatch, field, value):
    client, _ = probe_client(monkeypatch, None)
    monkeypatch.setattr(normal.CDPClient, 'call', lambda *_args: {'targetInfo': {}})
    client.call('Target.getTargetInfo', {}, 'page')
    event = dict(client.trace.events[0])
    assert diagnostic.valid_event(event)
    event[field] = value
    assert not diagnostic.valid_event(event)


def test_callback_evidence_is_collected_by_pid_before_original_cleanup_removes_profile(tmp_path, monkeypatch):
    record = dict(schema_version=1, check='windows_python_callback_diagnostic', release_proof=False,
                  instrumented=True, pid=42, sequence=1, callback='winforms.on_close', event='enter')
    profile = tmp_path / 'profile'
    profile.mkdir()
    path = profile / diagnostic.CALLBACK_FILE
    path.write_bytes(json.dumps(record).encode() + b'\n')
    native = diagnostic.TracedOwnedWindowsProcess.__new__(diagnostic.TracedOwnedWindowsProcess)
    native.trace, native.case, native.launch, native.root = diagnostic.Trace(tmp_path / 'internal'), 'clean', 1, profile
    native.info = SimpleNamespace(pid=42)
    native.listener_snapshot = lambda **_kwargs: None
    native.snapshot = lambda *_args: None
    def cleanup(_self):
        assert native.trace.events[0]['records'] == [record]
        evidence = json.loads((tmp_path / 'internal/windows-python-callback-evidence-clean-1.json').read_bytes())
        assert diagnostic.valid_callback_evidence(evidence, 'clean', 1) and evidence['data']['records'] == [record]
        path.unlink()
        return True
    monkeypatch.setattr(normal.OwnedWindowsProcess, 'cleanup', cleanup)
    assert native.cleanup() is True and not path.exists()
    assert diagnostic.valid_event(native.trace.events[0])


@pytest.mark.parametrize('url, kind, expected', [
    (EXPECTED_URL + '#private-secret', 'page', ('https', True, 'expected', 'expected', True)),
    ('about:blank', 'page', ('about', False, 'about_blank', 'missing', False)),
    ('https://sjtu-desktop-ui.invalid/index.html?build=fedcba9876543210', 'page', ('https', True, 'expected', 'different_build', False)),
    ('https://sjtu-desktop-ui.invalid:443/index.html?build=0123456789abcdef', 'page', ('https', True, 'expected', 'expected', False)),
    ('https://private.invalid/index.html?token=private-secret', 'webview', ('https', False, 'expected', 'other', False)),
    ('file:///private-account/index.html', 'iframe', ('file', False, 'index', 'missing', False)),
    ('https://sjtu-desktop-ui.invalid/private-account?token=secret', [], ('https', True, 'other', 'other', False)),
    ('http://[invalid', 'page', ('invalid', False, 'invalid', 'invalid', False)),
    (None, None, ('missing', False, 'missing', 'missing', False)),
])
def test_target_catalog_records_identity_categories_without_raw_urls_ids_or_body(url, kind, expected):
    row = diagnostic.catalog_row_flags(dict(url=url, type=kind, title='private-secret', id='private-id',
        webSocketDebuggerUrl='ws://private.invalid/private-secret'), EXPECTED_URL)
    assert tuple(row[key] for key in ('scheme', 'same_origin', 'path_identity', 'query_identity', 'exact_expected')) == expected
    assert row['type'] == (kind if type(kind) is str else 'missing' if kind is None else 'other')
    assert all(value not in json.dumps(row) for value in ('private', 'secret', '0123456789abcdef', '443'))
    trace = diagnostic.Trace()
    trace.record('clean', 1, 'target_catalog', diagnostic.catalog_flags(json.dumps([dict(url=url, type=kind)]).encode(), 200, EXPECTED_URL))
    assert diagnostic.valid_event(trace.events[0])


def test_observer_reuses_one_original_http_response_and_keeps_exact_target_result():
    rows = [dict(type='page', url='about:blank', id='bootstrap-private', title='private title'),
        dict(type='page', url=EXPECTED_URL + '#private-fragment', id='owned-page',
             webSocketDebuggerUrl='ws://127.0.0.1:1234/devtools/page/private-id')]
    trace, original_http = diagnostic.Trace(), normal.http
    with catalog_server(json.dumps(rows).encode()) as (port, requests):
        result = diagnostic.discover_with_catalog(port, EXPECTED_URL, time.monotonic() + 1,
                                                 trace=trace, case='clean', launch=1)
        assert result == rows[1] and requests == ['/json/list']
    assert normal.http is original_http and trace.failures == 0
    event = trace.events[0]
    assert event['entry_count'] == 2 and event['exact_expected_count'] == 1 and diagnostic.valid_event(event)
    assert event['entries'][0]['path_identity'] == 'about_blank'
    assert all(value not in json.dumps(event) for value in ('private', '1234', EXPECTED_URL, 'owned-page'))


@pytest.mark.parametrize('failure', ['parser', 'record', 'response_wrapper'])
def test_passive_catalog_failures_do_not_change_original_target_or_request_count(monkeypatch, failure):
    row = dict(type='page', url=EXPECTED_URL, id='owned-page', webSocketDebuggerUrl='ws://127.0.0.1:1234/devtools/page/owned-page')
    trace, original_http = diagnostic.Trace(), normal.http
    def fail(*_args, **_kwargs):
        raise RuntimeError('private-observer-secret')
    if failure == 'parser':
        monkeypatch.setattr(diagnostic, 'catalog_flags', fail)
    elif failure == 'record':
        trace.record = fail
    else:
        monkeypatch.setattr(diagnostic, '_ObservedResponse', fail)
    with catalog_server(json.dumps([row]).encode()) as (port, requests):
        assert diagnostic.discover_with_catalog(port, EXPECTED_URL, time.monotonic() + 1,
                                               trace=trace, case='clean', launch=1) == row
        assert requests == ['/json/list']
    assert normal.http is original_http and trace.failures == 1 and list(trace.events) == []


@pytest.mark.parametrize('payload', [b'private-invalid-json', b'{}',
    b'[' + b' ' * normal.MAX_MESSAGE + b']'])
def test_invalid_catalog_preserves_original_invalid_response_and_releases_module_reference(payload):
    trace, original_http = diagnostic.Trace(), normal.http
    with catalog_server(payload) as (port, requests):
        with pytest.raises((normal.GateError, ValueError)) as caught:
            diagnostic.discover_with_catalog(port, EXPECTED_URL, time.monotonic() + 1,
                                              trace=trace, case='clean', launch=1)
        assert requests == ['/json/list']
    if isinstance(caught.value, normal.GateError):
        assert (caught.value.stage, caught.value.reason) == ('page', 'invalid_response')
    assert normal.http is original_http and trace.failures == 1 and list(trace.events) == []


def test_target_catalog_is_bounded_and_keeps_exact_match_count_outside_output_rows():
    rows = [dict(url='https://private.invalid/secret', type='page')] * 31 + [dict(url=EXPECTED_URL, type='page')]
    result = diagnostic.catalog_flags(json.dumps(rows).encode(), 200, EXPECTED_URL)
    assert result['entry_count'] == 32 and result['exact_expected_count'] == 1
    assert (result['scanned_count'], result['dropped_count'], result['omitted_count']) == (32, 0, 24)
    assert result['truncated'] and len(result['entries']) == diagnostic.MAX_CATALOG_ROWS
    assert not any(row['exact_expected'] for row in result['entries'])
    trace = diagnostic.Trace()
    for case in range(diagnostic.TRACE_LIMIT):
        trace.record('clean', 1, 'target_catalog', result, force=True)
    value = diagnostic.diagnostic_report(normal.failure_report('page', 'timeout'), trace)
    assert diagnostic.valid_trace(value) and len(json.dumps(value).encode()) < diagnostic.MAX_DIAGNOSTIC_BYTES
    assert 'private' not in json.dumps(value)


def test_over_limit_catalog_preserves_original_rejection_and_reports_unscanned_match_count_as_unknown():
    trace, original_http = diagnostic.Trace(), normal.http
    with catalog_server(json.dumps([dict(type='page', url=EXPECTED_URL)] * 33).encode()) as (port, requests):
        with pytest.raises(normal.GateError) as caught:
            diagnostic.discover_with_catalog(port, EXPECTED_URL, time.monotonic() + 1,
                                              trace=trace, case='clean', launch=1)
        assert (caught.value.stage, caught.value.reason) == ('page', 'invalid_response')
        assert requests == ['/json/list']
    assert normal.http is original_http and trace.failures == 1
    event = trace.events[0]
    assert (event['entry_count'], event['scanned_count'], event['dropped_count'], event['omitted_count']) == (33, 0, 33, 33)
    assert event['exact_expected_count'] is None and event['entries'] == [] and diagnostic.valid_event(event)
    event['exact_expected_count'] = 0
    assert not diagnostic.valid_event(event)


def test_catalog_observer_cannot_extend_shared_http_deadline():
    trace, original_http = diagnostic.Trace(), normal.http
    with catalog_server(b'', drip=True) as (port, requests):
        start = time.monotonic()
        with pytest.raises(normal.GateError) as caught:
            diagnostic.discover_with_catalog(port, EXPECTED_URL, start + .04, trace=trace, case='clean', launch=1)
        assert (caught.value.stage, caught.value.reason) == ('page', 'timeout')
        assert time.monotonic() - start < .3 and requests == ['/json/list']
    assert normal.http is original_http and not trace.events


@pytest.mark.parametrize('field,value', [('scheme', 'https://private.invalid'), ('type', 'secret'), ('type', []),
    ('path_identity', '/private/secret'), ('query_identity', 'token=private-secret'), ('same_origin', 1),
    ('exact_expected', 'true'), ('url', EXPECTED_URL), ('id', 'private-id')])
def test_target_catalog_schema_rejects_raw_identity_and_nonboolean_flags(field, value):
    trace = diagnostic.Trace()
    trace.record('clean', 1, 'target_catalog', diagnostic.catalog_flags(b'[{}]', 200, EXPECTED_URL))
    event = json.loads(json.dumps(trace.events[0]))
    assert diagnostic.valid_event(event)
    event['entries'][0][field] = value
    assert not diagnostic.valid_event(event)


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


def tcp_flags(**changes):
    value = dict.fromkeys(diagnostic.LISTENER_FIELDS, 0)
    value.update(table_available=True, complete=True)
    value.update(changes)
    return value


def tcp_api(raw, *, first_status=122, second_status=0, reported_size=None):
    calls = []
    def api(table, size, ordered, family, table_class, reserved):
        calls.append((table is None, family, table_class, reserved))
        assert ordered is False and table_class == 3 and reserved == 0
        if table is None:
            size._obj.value = len(raw) if reported_size is None else reported_size
            return first_status
        ctypes.memmove(table, raw, min(len(table), len(raw)))
        return second_status
    return api, calls


@pytest.mark.parametrize('family', [socket.AF_INET, socket.AF_INET6])
def test_ipv4_ipv6_expected_port_counts_and_private_job_webview_identity(family, tmp_path):
    port, pids = 49123, [23451, 23452, 23453, 23454, 23455]
    loopback = b'\x7f\0\0\1' if family == socket.AF_INET else b'\0' * 15 + b'\1'
    wildcard = b'\0' * len(loopback)
    other = b'\x0a\x02\x03\x04' if family == socket.AF_INET else b'\x20\x01' + b'\0' * 14
    rows = []
    for address, expected_port, pid in [(loopback, port, pids[0]), (wildcard, port, pids[1]),
            (loopback, port + 1, pids[2]), (other, port, pids[3]), (wildcard, port, pids[4])]:
        if family == socket.AF_INET:
            rows.append(struct.pack('<6I', 2, int.from_bytes(address, 'little'), socket.htons(expected_port), 0, 0, pid))
        else:
            rows.append(struct.pack('<16sII16sIIII', address, 0, socket.htons(expected_port), b'\0' * 16, 0, 0, 2, pid))
    raw = struct.pack('<I', len(rows)) + b''.join(rows)
    api, calls = tcp_api(raw)
    native = object.__new__(diagnostic.TracedOwnedWindowsProcess)
    native.job = 900
    closed = []
    class Kernel:
        OpenProcess = Function(lambda access, inherit, pid: pid)
        IsProcessInJob = Function(lambda handle, job, member: setattr(member._obj, 'value', handle != pids[1]) or 1)
        QueryFullProcessImageNameW = Function(lambda handle, flags, text, size: setattr(text, 'value', str(tmp_path / ('application.exe' if handle == pids[3] else 'msedgewebview2.exe'))) or 1)
        CloseHandle = Function(lambda handle: closed.append(handle) or 1)
    native.kernel = Kernel()
    flags = native.listener_flags(family, port, time.monotonic() + 1, table_api=api)
    assert flags == tcp_flags(listeners_on_port=4, owned_webview_listeners=2,
                             loopback_listeners=1, wildcard_listeners=2, owned_webview_loopback_listeners=1)
    assert calls == [(True, family, 3, 0), (False, family, 3, 0)]
    assert closed == [pids[0], pids[1], pids[3], pids[4]]
    serialized = json.dumps(flags)
    assert str(tmp_path) not in serialized and '127.' not in serialized and '::' not in serialized
    assert all(str(pid) not in serialized for pid in pids)


@pytest.mark.parametrize('fault', ['unsupported', 'first_status', 'too_small', 'too_large', 'bad_count', 'read_failed'])
def test_unavailable_or_malformed_tcp_table_is_explicit_without_private_details(fault):
    raw = struct.pack('<I', 99 if fault == 'bad_count' else 0)
    api, calls = tcp_api(raw, first_status=50 if fault == 'unsupported' else 0 if fault == 'first_status' else 122,
                        second_status=5 if fault == 'read_failed' else 0,
                        reported_size=3 if fault == 'too_small' else 4 * 1024 * 1024 + 1 if fault == 'too_large' else None)
    native = object.__new__(diagnostic.TracedOwnedWindowsProcess)
    flags = native.listener_flags(socket.AF_INET6, 49123, time.monotonic() + 1, table_api=api)
    assert flags == tcp_flags(table_available=False, complete=False)
    assert len(calls) <= 2


def test_tcp_scan_respects_existing_budget_and_marks_partial_observation(monkeypatch):
    clock, identities = [0.0], []
    monkeypatch.setattr(diagnostic.time, 'monotonic', lambda: clock[0])
    port = 49123
    row = struct.pack('<6I', 2, 0, socket.htons(port), 0, 0, 23451)
    api, calls = tcp_api(struct.pack('<I', 100) + row * 100)
    native = object.__new__(diagnostic.TracedOwnedWindowsProcess)
    def identity(pid):
        identities.append(pid)
        clock[0] += .025
        return Path('/synthetic/msedgewebview2.exe')
    native._process_identity = identity
    flags = native.listener_flags(socket.AF_INET, port, .1, table_api=api)
    assert flags['table_available'] and not flags['complete']
    assert flags['listeners_on_port'] == len(identities) == 4 and clock[0] == .1
    expired = native.listener_flags(socket.AF_INET6, port, .1, table_api=api)
    assert not expired['table_available'] and len(calls) == 2


@pytest.mark.parametrize('original', [False, True])
def test_passive_ipv6_match_or_read_failure_never_changes_original_listener_result(monkeypatch, original):
    native = object.__new__(diagnostic.TracedOwnedWindowsProcess)
    native.trace, native.case, native.launch = diagnostic.Trace(), 'clean', 1
    native.listener_seen, native.expected_port = False, None
    native.last_listener_snapshot = float('-inf')
    monkeypatch.setattr(normal.OwnedWindowsProcess, 'owns_listener', lambda self, port: original)
    observations = []
    def flags(family, port, deadline):
        observations.append((family, port, deadline))
        return tcp_flags(listeners_on_port=1, owned_webview_listeners=1, loopback_listeners=1,
                         owned_webview_loopback_listeners=1) if family == socket.AF_INET6 else tcp_flags()
    native.listener_flags = flags
    started = time.monotonic()
    assert native.owns_listener(49123) is original
    assert [item[0] for item in observations] == [socket.AF_INET, socket.AF_INET6]
    assert observations[0][2] == observations[1][2] and observations[0][2] - started <= .101
    assert native.listener_seen is original
    event = next(event for event in native.trace.events if event['event'] == 'tcp_listeners')
    assert event['ipv6']['owned_webview_listeners'] == 1 and diagnostic.valid_event(event)
    assert native.owns_listener(49123) is original and len(observations) == 2
    native.listener_flags = lambda *args: (_ for _ in ()).throw(RuntimeError('private path / credential'))
    native.listener_snapshot(force=True)
    assert native.trace.failures == 2
    event = native.trace.events[-1]
    assert not event['ipv4']['table_available'] and not event['ipv6']['table_available']
    assert diagnostic.valid_event(event) and 'credential' not in json.dumps(event)


@pytest.mark.parametrize('field,value', [('pid', 23451), ('address', '127.0.0.1'), ('command', 'private command')])
def test_tcp_trace_schema_rejects_pid_address_or_command_fields(field, value):
    trace = diagnostic.Trace()
    trace.record('clean', 1, 'tcp_listeners', {'ipv4': tcp_flags(), 'ipv6': tcp_flags()})
    event = dict(trace.events[0])
    assert diagnostic.valid_event(event)
    event['ipv6'] = {**event['ipv6'], field: value}
    assert not diagnostic.valid_event(event)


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
    monkeypatch.setattr(diagnostic, 'supervise', lambda bundle, **_kwargs: report)
    output = tmp_path / 'private-path' / 'diagnostic.json'
    assert diagnostic.main(['--bundle', str(tmp_path / 'bundle'), '--output', str(output)]) == 2
    summary = json.loads(capsys.readouterr().out)
    assert set(summary) == {'ok', 'check', 'stage', 'reason', 'trace_count'}
    assert str(tmp_path) not in json.dumps(summary)
    assert json.loads(output.read_text()) == report
