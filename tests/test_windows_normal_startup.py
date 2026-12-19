"""真实无参 GUI 门禁的隔离、目标绑定、失败关闭及本机协议回归。"""
import base64
from contextlib import closing
import hashlib
import json
import http.server
from pathlib import Path
import socket
import sqlite3
import struct
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest

from scripts import verify_windows_normal_startup as gate


def fixture_bundle(root):
    bundle = root / '中文 应用目录'
    frontend = bundle / '_internal/dashboard-web/dist'
    frontend.mkdir(parents=True)
    (bundle / 'SJTU Learning Assistant.exe').write_bytes(b'synthetic-executable')
    index = frontend / 'index.html'
    index.write_text('<!doctype html><script src="assets/app.js"></script>', encoding='utf-8')
    (frontend / 'assets').mkdir()
    (frontend / 'assets/app.js').write_text('synthetic-resource', encoding='utf-8')
    return bundle, index


def fixture_profile(root):
    line = '.'.join(gate.__version__.split('.')[:2])
    profile = root / 'version-profiles' / line
    (profile / 'data').mkdir(parents=True, exist_ok=True)
    (profile / 'profile.json').write_text(json.dumps(dict(format=1, line=line, version=gate.__version__,
        database_seed='empty', original_profile_preserved=True)), encoding='utf-8')
    (root / 'version-profiles/active.json').write_text(json.dumps(dict(format=1, line=line, version=gate.__version__)), encoding='utf-8')
    with closing(sqlite3.connect(profile / 'data/app.db')) as db, db:
        db.executescript('CREATE TABLE IF NOT EXISTS alembic_version(version_num TEXT);'
                         'CREATE TABLE IF NOT EXISTS courses(id INTEGER);'
                         'CREATE TABLE IF NOT EXISTS assignments(id INTEGER);'
                         'CREATE TABLE IF NOT EXISTS items(id INTEGER);')
        if not db.execute('SELECT COUNT(*) FROM alembic_version').fetchone()[0]:
            db.execute('INSERT INTO alembic_version VALUES (?)', ('0022',))
    return profile


class FakeNative:
    def __init__(self, application, env, cwd):
        self.application, self.env, self.cwd = application, env, cwd
        self.cleanup_called, self.normal_closed = False, False

    def active_count(self):
        return 1

    def window(self):
        return 123

    def owns_listener(self, port):
        return True

    def normal_close(self, hwnd, deadline):
        assert hwnd == 123
        self.normal_closed = True
        fixture_profile(Path(self.env['SJTU_VERSION_ROOT']))

    def cleanup(self):
        self.cleanup_called = True
        return True


class FakeCDP:
    def __init__(self, url, port, deadline):
        self.closed = False
        self.target_url = None

    def call(self, method, params, stage):
        assert method == 'Target.getTargetInfo'
        return {'targetInfo': {'targetId': 'owned-page', 'url': self.target_url, 'type': 'page'}}

    def evaluate(self, expression, stage):
        if stage == 'render':
            return {'frontend_url': self.target_url, 'app_shell': True, 'bridge_ready': True}
        assert "invoke('settings_status', {})" in expression
        assert "invoke('overview', {})" in expression
        return {key: True for key in ('settings_ok', 'overview_ok', 'credentials_absent',
            'archive_isolated', 'ai_disabled', 'recording_disabled', 'local_credentials_ready', 'overview_empty')}

    def close(self):
        self.closed = True


def fake_services(native_type=FakeNative, cdp_type=FakeCDP):
    natives, clients = [], []
    target = {}
    def native_factory(*args):
        native = native_type(*args)
        natives.append(native)
        return native
    def client_factory(*args):
        client = cdp_type(*args)
        client.target_url = target['url']
        clients.append(client)
        return client
    def discover(port, url, deadline):
        target['url'] = url
        return {'id': 'owned-page', 'url': url, 'type': 'page',
                'webSocketDebuggerUrl': f'ws://127.0.0.1:{port}/devtools/page/owned-page'}
    return natives, clients, dict(native_factory=native_factory, cdp_factory=client_factory, discover=discover)


def test_success_requires_dom_real_readback_normal_close_and_profile(tmp_path, monkeypatch):
    monkeypatch.setenv('SJTU_FAKE_SECRET', 'synthetic-private-value')
    monkeypatch.setenv('OPENAI_API_KEY', 'synthetic-provider-secret')
    bundle, index = fixture_bundle(tmp_path)
    natives, clients, services = fake_services()
    root = tmp_path / '全新资料'
    result = gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, root, tmp_path / 'private',
                             time.monotonic() + 3, **services)
    assert result['ok'] and result['normal_gui_invoked'] and result['argv_no_parameters']
    assert result['app_shell'] and result['real_bridge_readback'] and result['normal_closed']
    assert natives[0].normal_closed and natives[0].cleanup_called and clients[0].closed
    assert result['profile']['settings_json_present'] is False
    assert result['profile']['sqlite_revision'] == '0022'
    assert 'SJTU_FAKE_SECRET' not in natives[0].env and 'OPENAI_API_KEY' not in natives[0].env
    assert natives[0].env['SJTU_APP_SUPPORT_DIR'] == str(root)
    assert natives[0].env['SJTU_VERSION_ROOT'] == str(root)
    assert not root.is_relative_to(bundle)


def test_windows_isolation_matches_native_userprofile_appdata_layout(tmp_path, monkeypatch):
    monkeypatch.setattr(gate.sys, 'platform', 'win32')
    monkeypatch.setenv('LOCALAPPDATA', 'foreign-local-data')
    private = tmp_path / '隔离 中文 空格'
    env = gate.isolated_environment(private, private / '资料', 12345)
    home = Path(env['USERPROFILE'])
    assert Path(env['HOME']) == home
    assert Path(env['APPDATA']) == home / 'AppData/Roaming'
    assert Path(env['LOCALAPPDATA']) == home / 'AppData/Local'
    assert Path(env['TEMP']) == Path(env['TMP']) == home / 'AppData/Local/Temp'
    for key in ('HOME', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'TEMP', 'TMP'):
        path = Path(env[key])
        assert path.is_dir() and path.is_relative_to(private)
    assert 'foreign-local-data' not in env.values()


@pytest.mark.parametrize('initial_url', ['', 'about:blank'])
def test_initial_target_info_blank_then_expected_url_preserves_protocol_order(tmp_path, initial_url):
    bundle, index = fixture_bundle(tmp_path)
    calls = []
    class Client(FakeCDP):
        def __init__(self, *args):
            super().__init__(*args)
            self.info_calls, self.deadline = 0, args[2]
        def call(self, method, params, stage):
            assert (method, params, stage) == ('Target.getTargetInfo', {}, 'page')
            self.info_calls += 1
            calls.append('info-blank' if self.info_calls == 1 else 'info-expected')
            value = super().call(method, params, stage)
            if self.info_calls == 1:
                value['targetInfo']['url'] = initial_url
            return value
        def evaluate(self, expression, stage):
            calls.append(stage)
            return super().evaluate(expression, stage)
    natives, clients, services = fake_services(cdp_type=Client)
    deadline = time.monotonic() + 3
    result = gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, tmp_path / 'root',
                             tmp_path / 'private', deadline, **services)
    assert calls == ['info-blank', 'info-expected', 'render', 'bridge']
    assert clients[0].deadline == deadline
    assert result['target_info_initial_blank'] is True
    assert result['app_shell'] and result['real_bridge_readback'] and result['normal_closed']
    assert natives[0].cleanup_called and clients[0].closed
    gate.validate_launch_result(result)


def test_target_info_expected_url_requires_one_request_and_no_wait(tmp_path, monkeypatch):
    bundle, index = fixture_bundle(tmp_path)
    sleeps, calls = [], []
    monkeypatch.setattr(gate.time, 'sleep', lambda seconds: sleeps.append(seconds))
    class Client(FakeCDP):
        def call(self, *args):
            calls.append(args)
            return super().call(*args)
    _, _, services = fake_services(cdp_type=Client)
    result = gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, tmp_path / 'root',
                             tmp_path / 'private', time.monotonic() + 3, **services)
    assert calls == [('Target.getTargetInfo', {}, 'page')]
    assert not sleeps
    assert result['target_info_initial_blank'] is False


@pytest.mark.parametrize('initial_url', ['', 'about:blank'])
def test_initial_target_info_blank_forever_uses_shared_deadline_and_cleanup(tmp_path, initial_url):
    bundle, index = fixture_bundle(tmp_path)
    class Client(FakeCDP):
        def __init__(self, *args):
            super().__init__(*args)
            self.info_calls, self.deadline = 0, args[2]
        def call(self, *args):
            self.info_calls += 1
            value = super().call(*args)
            value['targetInfo']['url'] = initial_url
            return value
        def evaluate(self, *_args):
            raise AssertionError('页面身份未核验，不得读取正文或 bridge')
    natives, clients, services = fake_services(cdp_type=Client)
    started = time.monotonic()
    deadline = started + .05
    with pytest.raises(gate.GateError) as caught:
        gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, tmp_path / 'root',
                        tmp_path / 'private', deadline, **services)
    assert (caught.value.stage, caught.value.reason) == ('page', 'timeout')
    assert clients[0].deadline == deadline and time.monotonic() - started < 1
    assert caught.value.evidence['target_info_initial_blank'] is True
    assert caught.value.evidence['target_info_url_kind'] == ('empty' if initial_url == '' else 'about_blank')
    assert not caught.value.evidence['window_and_page_owned']
    assert natives[0].cleanup_called and clients[0].closed and not natives[0].normal_closed


@pytest.mark.parametrize('initial_blank', [False, True])
@pytest.mark.parametrize('mismatch', ['shape', 'identity', 'type', 'url'])
def test_target_info_wrong_identity_type_or_url_is_rejected_without_extra_wait(tmp_path, monkeypatch, initial_blank, mismatch):
    bundle, index = fixture_bundle(tmp_path)
    sleeps = []
    monkeypatch.setattr(gate.time, 'sleep', lambda seconds: sleeps.append(seconds))
    class Client(FakeCDP):
        def __init__(self, *args):
            super().__init__(*args)
            self.info_calls = 0
        def call(self, *args):
            self.info_calls += 1
            value = super().call(*args)
            if initial_blank and self.info_calls == 1:
                value['targetInfo']['url'] = 'about:blank'
            elif mismatch == 'shape':
                value['targetInfo'] = None
            elif mismatch == 'identity':
                value['targetInfo'].update(targetId='private-other-target', url='about:blank')
            elif mismatch == 'type':
                value['targetInfo'].update(type='worker', url='about:blank')
            else:
                value['targetInfo']['url'] = 'https://private-foreign.invalid/'
            return value
        def evaluate(self, *_args):
            raise AssertionError('错误身份不得进入正文或 bridge')
    natives, clients, services = fake_services(cdp_type=Client)
    with pytest.raises(gate.GateError) as caught:
        gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, tmp_path / 'root',
                        tmp_path / 'private', time.monotonic() + 3, **services)
    assert (caught.value.stage, caught.value.reason) == ('page', 'wrong_target')
    assert clients[0].info_calls == (2 if initial_blank else 1)
    assert len(sleeps) == int(initial_blank)
    assert caught.value.evidence['target_info_initial_blank'] is initial_blank
    assert caught.value.evidence['target_info_mismatch'] == mismatch
    assert 'private-' not in json.dumps(caught.value.evidence)
    assert natives[0].cleanup_called and clients[0].closed and not natives[0].normal_closed


@pytest.mark.parametrize('initial_bridge_ready', [False, True])
def test_initial_about_blank_shell_false_transitions_to_expected_page_and_real_readback(tmp_path, initial_bridge_ready):
    bundle, index = fixture_bundle(tmp_path)
    class Client(FakeCDP):
        def __init__(self, *args):
            super().__init__(*args)
            self.frames, self.bridge_calls = 0, 0
        def evaluate(self, expression, stage):
            if stage == 'render':
                self.frames += 1
                if self.frames == 1:
                    return {'frontend_url': 'about:blank', 'app_shell': False,
                            'bridge_ready': initial_bridge_ready}
            else:
                self.bridge_calls += 1
            return super().evaluate(expression, stage)
    natives, clients, services = fake_services(cdp_type=Client)
    deadline = time.monotonic() + 3
    result = gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, tmp_path / 'root',
                             tmp_path / 'private', deadline, **services)
    assert result['ok'] and result['app_shell'] and result['bridge_ready'] and result['real_bridge_readback']
    assert result['normal_closed'] and result['owned_children_reaped'] and result['profile']['sqlite_integrity'] == 'ok'
    assert clients[0].frames == 2 and clients[0].bridge_calls == 1 and clients[0].closed
    assert natives[0].normal_closed and natives[0].cleanup_called


def test_initial_about_blank_forever_uses_original_deadline_and_forced_cleanup(tmp_path):
    bundle, index = fixture_bundle(tmp_path)
    class Client(FakeCDP):
        def evaluate(self, expression, stage):
            assert stage == 'render'
            return {'frontend_url': 'about:blank', 'app_shell': False, 'bridge_ready': True}
    natives, clients, services = fake_services(cdp_type=Client)
    started = time.monotonic()
    with pytest.raises(gate.GateError) as caught:
        gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, tmp_path / 'root',
                        tmp_path / 'private', started + .05, **services)
    assert (caught.value.stage, caught.value.reason) == ('render', 'timeout')
    assert time.monotonic() - started < 1
    assert natives[0].cleanup_called and not natives[0].normal_closed and clients[0].closed


def test_expected_page_followed_by_about_blank_is_wrong_target_not_bootstrap(tmp_path):
    bundle, index = fixture_bundle(tmp_path)
    class Client(FakeCDP):
        def __init__(self, *args):
            super().__init__(*args)
            self.frames = 0
        def evaluate(self, expression, stage):
            assert stage == 'render'
            self.frames += 1
            return {'frontend_url': self.target_url if self.frames == 1 else 'about:blank',
                    'app_shell': False, 'bridge_ready': True}
    natives, clients, services = fake_services(cdp_type=Client)
    with pytest.raises(gate.GateError) as caught:
        gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, tmp_path / 'root',
                        tmp_path / 'private', time.monotonic() + 3, **services)
    assert (caught.value.stage, caught.value.reason) == ('render', 'wrong_target')
    assert clients[0].frames == 2 and clients[0].closed
    assert natives[0].cleanup_called and not natives[0].normal_closed


@pytest.mark.parametrize('probe', [
    {'frontend_url': 'https://foreign.invalid/', 'app_shell': False, 'bridge_ready': True},
    {'frontend_url': 'about:blank', 'app_shell': True, 'bridge_ready': True},
    {'frontend_url': 'about:blank', 'app_shell': 0, 'bridge_ready': True},
    {'frontend_url': 'about:blank', 'app_shell': None, 'bridge_ready': True},
    None, 'about:blank', [],
])
def test_foreign_or_invalid_probe_and_blank_with_nonfalse_shell_fail_immediately(tmp_path, monkeypatch, probe):
    bundle, index = fixture_bundle(tmp_path)
    sleeps = []
    monkeypatch.setattr(gate.time, 'sleep', lambda seconds: sleeps.append(seconds))
    class Client(FakeCDP):
        def __init__(self, *args):
            super().__init__(*args)
            self.frames = 0
        def evaluate(self, expression, stage):
            assert stage == 'render'
            self.frames += 1
            return probe
    natives, clients, services = fake_services(cdp_type=Client)
    with pytest.raises(gate.GateError) as caught:
        gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, tmp_path / 'root',
                        tmp_path / 'private', time.monotonic() + 3, **services)
    assert (caught.value.stage, caught.value.reason) == ('render', 'wrong_target')
    assert sleeps == [] and clients[0].frames == 1 and clients[0].closed
    assert natives[0].cleanup_called and not natives[0].normal_closed


@pytest.mark.parametrize('fault,stage,reason', [
    ('window', 'window', 'wrong_target'), ('listener', 'page', 'wrong_target'),
    ('target', 'page', 'wrong_target'), ('render_url', 'render', 'wrong_target'),
    ('bridge', 'bridge', 'bridge_failed'), ('credentials', 'bridge', 'credentials_present'),
    ('close', 'close', 'normal_close_failed'), ('cleanup', 'cleanup', 'cleanup_failed'),
])
def test_failed_proof_never_becomes_success_and_owned_processes_are_cleaned(tmp_path, fault, stage, reason):
    bundle, index = fixture_bundle(tmp_path)
    class Native(FakeNative):
        def window(self):
            if fault == 'window':
                raise gate.GateError('window', 'wrong_target')
            return super().window()
        def owns_listener(self, port):
            if fault == 'listener':
                raise gate.GateError('page', 'wrong_target')
            return True
        def normal_close(self, hwnd, deadline):
            if fault == 'close':
                raise gate.GateError('close', 'normal_close_failed')
            super().normal_close(hwnd, deadline)
        def cleanup(self):
            super().cleanup()
            return fault != 'cleanup'
    class Client(FakeCDP):
        def call(self, *args):
            value = super().call(*args)
            if fault == 'target':
                value['targetInfo']['targetId'] = 'another-instance'
            return value
        def evaluate(self, expression, stage):
            value = super().evaluate(expression, stage)
            if fault == 'render_url' and stage == 'render':
                value['frontend_url'] = 'https://unrelated.invalid/'
            if fault == 'bridge' and stage == 'bridge':
                value['overview_ok'] = False
            if fault == 'credentials' and stage == 'bridge':
                value['credentials_absent'] = False
            return value
    natives, clients, services = fake_services(Native, Client)
    with pytest.raises(gate.GateError) as caught:
        gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, tmp_path / 'root',
                        tmp_path / 'private', time.monotonic() + 3, **services)
    assert (caught.value.stage, caught.value.reason) == (stage, reason)
    assert caught.value.normal_gui_invoked
    assert natives[0].cleanup_called
    assert not clients or clients[0].closed


@pytest.mark.parametrize('fault,phase,reason', [
    ('identity', 'identity', 'wrong_target'), ('message', 'message', 'normal_close_failed'),
    ('wait_timeout', 'exit_wait', 'normal_close_failed'), ('wait_failed', 'exit_wait', 'normal_close_failed'),
    ('exit_read', 'exit_code', 'normal_close_failed'), ('nonzero', 'exit_code', 'normal_close_failed'),
    ('drain_timeout', 'drain', 'timeout'), ('success', None, None),
])
def test_native_close_records_original_api_results_without_relaxing_gate(monkeypatch, fault, phase, reason):
    native = object.__new__(gate.OwnedWindowsProcess)
    native.info, native.closed = SimpleNamespace(process=10), False
    native.window = lambda: 456 if fault == 'identity' else 123
    native.active_count = lambda: 1 if fault == 'drain_timeout' else 0
    calls, elapsed = [], [0.0]
    monkeypatch.setattr(gate.time, 'monotonic', lambda: elapsed[0])
    monkeypatch.setattr(gate.time, 'sleep', lambda duration: elapsed.__setitem__(0, elapsed[0] + duration))
    # 首次 Winerror 后立刻变化，确保诊断未在后续回读后再取旧首因。
    last_errors = iter((5, 999))
    monkeypatch.setattr(gate.ctypes, 'get_last_error', lambda: next(last_errors), raising=False)
    def send(hwnd, message, _wparam, _lparam, flags, timeout, _result):
        calls.append(('message', timeout))
        assert (hwnd, message, flags) == (123, 0x10, 0x3) and timeout == 2000
        return 0 if fault == 'message' else 1
    def wait(handle, timeout):
        calls.append(('wait', timeout))
        assert handle == 10 and timeout == 0
        return 258 if fault == 'wait_timeout' else 0xFFFFFFFF if fault == 'wait_failed' else 0
    def exit_code(handle, output):
        calls.append(('exit', handle))
        output._obj.value = 0xE0434352 if fault == 'nonzero' else 0
        return fault != 'exit_read'
    native.user = SimpleNamespace(SendMessageTimeoutW=send)
    native.kernel = SimpleNamespace(WaitForSingleObject=wait, GetExitCodeProcess=exit_code)
    if fault == 'success':
        native.normal_close(123, 110)
        assert native.closed and calls == [('message', 2000), ('wait', 0), ('exit', 10)]
        return
    with pytest.raises(gate.GateError) as caught:
        native.normal_close(123, 110)
    evidence = caught.value.evidence
    assert (caught.value.stage, caught.value.reason, evidence['close_phase']) == ('close', reason, phase)
    assert not native.closed
    if fault == 'identity':
        assert calls == []
    else:
        assert evidence['close_message_return'] == int(fault != 'message')
        assert evidence['close_remaining_ms'] == 110000
    if fault == 'message':
        assert evidence['close_message_winerror'] == 5 and calls == [('message', 2000)]
    if fault.startswith('wait_'):
        assert evidence['close_wait_result'] == (258 if fault == 'wait_timeout' else 0xFFFFFFFF)
        assert calls == [('message', 2000), ('wait', 0)]
        assert evidence.get('close_wait_winerror') == (5 if fault == 'wait_failed' else None)
    if fault == 'exit_read':
        assert evidence['close_process_exit_available'] is False and evidence['close_process_exit_winerror'] == 5
        assert 'close_process_exit_code' not in evidence
    if fault == 'nonzero':
        assert evidence['close_process_exit_available'] is True and evidence['close_process_exit_code'] == 0xE0434352
    if fault == 'drain_timeout':
        assert evidence['close_active_processes'] == 1 and 8 <= elapsed[0] < 8.2
        assert calls == [('message', 2000)]


@pytest.mark.parametrize('cleanup', ['ok', 'false', 'raises'])
def test_close_first_failure_and_partial_readback_survive_cleanup(tmp_path, cleanup):
    bundle, index = fixture_bundle(tmp_path)
    class Native(FakeNative):
        def normal_close(self, *_args):
            error = gate.GateError('close', 'normal_close_failed')
            error.evidence = dict(close_phase='exit_code', close_process_exit_code=0xE0434352,
                                  raw_path='/synthetic-private-account', close_message_return='private-text')
            raise error
        def cleanup(self):
            super().cleanup()
            if cleanup == 'raises':
                raise RuntimeError('/synthetic-private-account')
            return cleanup == 'ok'
    natives, clients, services = fake_services(Native)
    with pytest.raises(gate.GateError) as caught:
        gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, tmp_path / 'root',
                        tmp_path / 'private', time.monotonic() + 3, **services)
    error = caught.value
    assert (error.stage, error.reason) == ('close', 'normal_close_failed')
    assert error.evidence['app_shell'] and error.evidence['bridge_ready'] and error.evidence['real_bridge_readback']
    assert error.evidence['window_and_page_owned'] and error.evidence['client_closed']
    assert error.evidence['normal_closed'] is False
    assert error.evidence['owned_children_reaped'] == (cleanup == 'ok')
    assert error.evidence['close_phase'] == 'exit_code' and error.evidence['close_process_exit_code'] == 0xE0434352
    if cleanup != 'ok':
        assert error.evidence['cleanup_reason'] == 'cleanup_failed'
    assert natives[0].cleanup_called and clients[0].closed
    assert 'private' not in json.dumps(error.evidence) and 'close_message_return' not in error.evidence


def test_failed_bridge_never_claims_complete_readback_despite_successful_cleanup(tmp_path):
    bundle, index = fixture_bundle(tmp_path)
    class Client(FakeCDP):
        def evaluate(self, expression, stage):
            result = super().evaluate(expression, stage)
            if stage == 'bridge':
                result['overview_ok'] = False
            return result
    _, _, services = fake_services(cdp_type=Client)
    with pytest.raises(gate.GateError) as caught:
        gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, tmp_path / 'root',
                        tmp_path / 'private', time.monotonic() + 3, **services)
    assert caught.value.evidence['app_shell'] and caught.value.evidence['bridge_ready']
    assert caught.value.evidence['real_bridge_readback'] is False
    assert caught.value.evidence['normal_closed'] is False and caught.value.evidence['owned_children_reaped']


def test_client_cleanup_failure_still_reaps_native_and_preserves_first_failure(tmp_path):
    bundle, index = fixture_bundle(tmp_path)
    class Client(FakeCDP):
        def evaluate(self, expression, stage):
            return dict(frontend_url='https://unrelated.invalid/')
        def close(self):
            error = OSError('/synthetic-private-account')
            error.winerror = 32
            raise error
    natives, _, services = fake_services(cdp_type=Client)
    with pytest.raises(gate.GateError) as caught:
        gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, tmp_path / 'root',
                        tmp_path / 'private', time.monotonic() + 3, **services)
    assert (caught.value.stage, caught.value.reason) == ('render', 'wrong_target')
    evidence = caught.value.evidence
    assert natives[0].cleanup_called and evidence['owned_children_reaped']
    assert not evidence['client_closed'] and not evidence['normal_closed'] and not evidence['real_bridge_readback']
    assert evidence['cleanup_error_type'] == 'OSError' and evidence['cleanup_winerror'] == 32
    assert evidence['cleanup_reason'] == 'cleanup_failed' and 'private-account' not in json.dumps(evidence)


@pytest.mark.parametrize('phase', ['window', 'render'])
def test_timeout_is_bounded_and_forced_cleanup_does_not_count_as_normal_close(tmp_path, phase):
    bundle, index = fixture_bundle(tmp_path)
    class Native(FakeNative):
        def window(self):
            return None if phase == 'window' else 123
    class Client(FakeCDP):
        def evaluate(self, expression, stage):
            value = super().evaluate(expression, stage)
            value['app_shell'] = False
            return value
    natives, clients, services = fake_services(Native, Client)
    start = time.monotonic()
    with pytest.raises(gate.GateError) as caught:
        gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, tmp_path / 'root',
                        tmp_path / 'private', start + .05, **services)
    assert caught.value.reason == 'timeout'
    assert time.monotonic() - start < 1
    assert natives[0].cleanup_called and not natives[0].normal_closed
    assert not clients or clients[0].closed


def test_initialization_failure_has_no_successful_gui_claim(tmp_path):
    bundle, index = fixture_bundle(tmp_path)
    def fail(*args):
        raise gate.GateError('spawn', 'native_failure')
    with pytest.raises(gate.GateError) as caught:
        gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, tmp_path / 'root',
                        tmp_path / 'private', time.monotonic() + 1, native_factory=fail)
    assert caught.value.stage == 'spawn' and not caught.value.normal_gui_invoked


@pytest.mark.parametrize('fault', ['metadata', 'revision', 'data', 'database_missing'])
def test_profile_readback_rejects_foreign_revision_or_nonempty_learning_data(tmp_path, fault):
    profile = fixture_profile(tmp_path)
    if fault == 'metadata':
        (profile / 'profile.json').write_text('{}', encoding='utf-8')
    elif fault == 'database_missing':
        (profile / 'data/app.db').unlink()
        assert not (profile / 'data/app.db').exists()
    else:
        with closing(sqlite3.connect(profile / 'data/app.db')) as db, db:
            db.execute('UPDATE alembic_version SET version_num=?', ('0001',)) if fault == 'revision' else db.execute('INSERT INTO courses VALUES (1)')
    with pytest.raises(gate.GateError) as caught:
        gate.verify_profile(tmp_path)
    assert caught.value.stage in ('profile', 'sqlite')
    if fault == 'database_missing':
        assert not (profile / 'data/app.db').exists()


def test_both_cases_have_independent_roots_and_corrupt_cache_is_seeded_after_normal_bootstrap(tmp_path):
    bundle, _ = fixture_bundle(tmp_path)
    natives, _, services = fake_services()
    roots, deadlines, cache_seen = [], [], []
    def launch(application, index, root, private, deadline):
        roots.append(root)
        deadlines.append(deadline)
        cache = root / 'version-profiles' / '.'.join(gate.__version__.split('.')[:2]) / 'updates/status.json'
        cache_seen.append(cache.read_text(encoding='utf-8') if cache.exists() else None)
        return gate.run_launch(application, index, root, private, deadline, **services)
    result = gate.run_gate(bundle, launcher=launch, require_windows=False)
    assert result['ok'] and set(result['cases']) == {'clean', 'corrupt-cache'}
    assert (result['stage'], result['reason']) == ('complete', 'ok')
    assert roots[0] != roots[1] and roots[1] == roots[2]
    assert len(set(deadlines)) == 1
    assert cache_seen == [None, None, 'null']
    assert len(natives) == 3 and all(native.cleanup_called and native.normal_closed for native in natives)
    assert result['cases']['corrupt-cache']['bootstrap']['normal_gui_invoked']
    assert result['cases']['corrupt-cache']['cache_seed'] == 'null_after_normal_bootstrap'
    assert result['cases']['corrupt-cache']['cache_preserved']


def test_third_launch_failure_retains_verified_bootstrap_and_original_close_evidence(tmp_path):
    bundle, _ = fixture_bundle(tmp_path)
    class Native(FakeNative):
        def normal_close(self, hwnd, deadline):
            if len(natives) == 3:
                error = gate.GateError('close', 'normal_close_failed')
                error.evidence = dict(close_phase='message', close_message_return=0, close_message_winerror=5,
                                      raw_path='/synthetic-private-account')
                raise error
            return super().normal_close(hwnd, deadline)
    natives, _, services = fake_services(Native)
    deadlines = []
    def launch(application, index, root, private, deadline):
        deadlines.append(deadline)
        return gate.run_launch(application, index, root, private, deadline, **services)
    report = gate.run_gate(bundle, launcher=launch, require_windows=False)
    assert not report['ok'] and (report['stage'], report['reason']) == ('close', 'normal_close_failed')
    failed = report['cases']['corrupt-cache']
    assert len(natives) == 3 and len(set(deadlines)) == 1
    assert report['cases']['clean']['ok'] and failed['bootstrap']['ok']
    gate.validate_launch_result(failed['bootstrap'])
    assert failed['app_shell'] and failed['bridge_ready'] and failed['real_bridge_readback']
    assert failed['owned_children_reaped'] and not failed['normal_closed']
    assert (failed['close_phase'], failed['close_message_return'], failed['close_message_winerror']) == ('message', 0, 5)
    assert 'cache_preserved' not in failed and 'private-account' not in json.dumps(report)


def test_launch_evidence_filters_types_unknown_fields_and_exception_text():
    evidence = gate.safe_launch_evidence(dict(close_phase='private-account', close_message_return='private-account',
        close_process_exit_available=1, close_process_exit_code=True, raw_path='/private-account',
        cleanup_error_type='private-account', cleanup_reason='private-account',
        app_shell=True, normal_closed=False, close_wait_result=258, cleanup_stage='cleanup',
        target_info_initial_blank=1, target_info_mismatch='https://private.invalid/',
        target_info_url_kind='https://private.invalid/'))
    assert evidence == dict(app_shell=True, normal_closed=False, close_wait_result=258, cleanup_stage='cleanup')


@pytest.mark.parametrize('url,kind', [
    ('', 'empty'), ('about:blank#private-fragment', 'about_blank'),
    ('https://sjtu-desktop-ui.invalid/index.html?build=0123456789abcdef#private-fragment', 'expected'),
    ('https://sjtu-desktop-ui.invalid/index.html?build=fedcba9876543210', 'same_origin_other'),
    ('https://private.invalid/index.html?token=private-value', 'foreign_origin'),
    ('file:///private-account/index.html', 'other_scheme'),
    ('https://[private.invalid/', 'invalid'), (None, 'missing'), ({}, 'invalid'),
])
def test_target_info_url_evidence_is_fixed_category_without_raw_identity(url, kind):
    expected = 'https://sjtu-desktop-ui.invalid/index.html?build=0123456789abcdef'
    actual = gate.target_info_url_kind(url, expected)
    assert actual == kind
    cleaned = gate.safe_launch_evidence(dict(target_info_url_kind=actual, raw_url=url))
    assert cleaned == {'target_info_url_kind': kind}
    assert 'private' not in json.dumps(cleaned) and '0123456789abcdef' not in json.dumps(cleaned)


def test_launch_result_rejects_nonboolean_initial_blank_metadata(tmp_path):
    bundle, index = fixture_bundle(tmp_path)
    _, _, services = fake_services()
    value = gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, tmp_path / 'root',
                            tmp_path / 'private', time.monotonic() + 3, **services)
    gate.validate_launch_result(value)
    value['target_info_initial_blank'] = 1
    with pytest.raises(gate.GateError, match='invalid_response'):
        gate.validate_launch_result(value)


def test_failed_launch_preserves_native_executable_pid_for_event_correlation(tmp_path):
    bundle, _ = fixture_bundle(tmp_path)
    class Native(FakeNative):
        def __init__(self, *args):
            super().__init__(*args)
            self.info = SimpleNamespace(pid=42)
        def normal_close(self, *_args):
            raise gate.GateError('close', 'normal_close_failed')
    _, _, services = fake_services(Native)
    def launch(*args): return gate.run_launch(*args, **services)
    value = gate.run_gate(bundle, launcher=launch, require_windows=False)
    assert not value['ok'] and value['cases']['clean']['executable_pid'] == 42


def test_process_liveness_or_single_ok_flag_is_not_a_gate_proof(tmp_path):
    bundle, _ = fixture_bundle(tmp_path)
    result = gate.run_gate(bundle, launcher=lambda *args: {'ok': True}, require_windows=False)
    assert not result['ok']
    assert result['cases']['clean']['reason'] == 'invalid_response'


def test_frontend_mutation_is_rejected_and_failure_report_does_not_disclose_exception(tmp_path):
    bundle, index = fixture_bundle(tmp_path)
    _, _, services = fake_services()
    def launch(application, index, root, private, deadline):
        result = gate.run_launch(application, index, root, private, deadline, **services)
        index.write_text('changed-resource', encoding='utf-8')
        return result
    result = gate.run_gate(bundle, launcher=launch, require_windows=False)
    assert not result['ok'] and result['cases']['clean']['reason'] == 'resources_changed'
    def secret_failure(*args):
        raise RuntimeError('synthetic-secret-user-value')
    result = gate.run_gate(bundle, launcher=secret_failure, require_windows=False)
    assert 'synthetic-secret-user-value' not in json.dumps(result)
    assert result['cases']['clean']['reason'] == 'unexpected_failure'


def test_non_windows_cli_emits_safe_failure_and_nonzero_exit(tmp_path):
    if gate.sys.platform == 'win32':
        pytest.skip('此项验证非 Windows 拒绝入口')
    bundle, _ = fixture_bundle(tmp_path)
    output = tmp_path / 'result.json'
    assert gate.main(['--bundle', str(bundle), '--output', str(output)]) == 2
    result = json.loads(output.read_text(encoding='utf-8'))
    assert not result['ok'] and result['reason'] == 'unsupported_environment'


def read_exact(sock, count):
    result = b''
    while len(result) < count:
        block = sock.recv(count - len(result))
        if not block:
            raise EOFError()
        result += block
    return result


@pytest.mark.parametrize('initial_url', ['', 'about:blank'])
def test_real_local_cdp_target_info_transition_precedes_dom_and_bridge(tmp_path, monkeypatch, initial_url):
    bundle, index = fixture_bundle(tmp_path)
    expected_url = gate.frontend_url(gate.file_hash(index)[:16])
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    listener.listen(1)
    listener.settimeout(2)
    port = listener.getsockname()[1]
    requests, errors = [], []

    def send_response(connection, request, value):
        payload = json.dumps({'id': request['id'], 'result': value}).encode('utf-8')
        header = bytes((0x81, len(payload))) if len(payload) < 126 else bytes((0x81, 126)) + struct.pack('!H', len(payload))
        connection.sendall(header + payload)

    def server():
        try:
            connection, _ = listener.accept()
            with connection:
                connection.settimeout(2)
                headers = b''
                while b'\r\n\r\n' not in headers:
                    block = connection.recv(4096)
                    assert block
                    headers += block
                key = next(line.split(b':', 1)[1].strip() for line in headers.split(b'\r\n') if line.startswith(b'Sec-WebSocket-Key:'))
                accept = base64.b64encode(hashlib.sha1(key + b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
                connection.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ' + accept + b'\r\n\r\n')
                for sequence in range(4):
                    first, second = read_exact(connection, 2)
                    assert first == 0x81 and second & 0x80
                    size = second & 127
                    if size == 126:
                        size = struct.unpack('!H', read_exact(connection, 2))[0]
                    elif size == 127:
                        size = struct.unpack('!Q', read_exact(connection, 8))[0]
                    assert size <= gate.MAX_MESSAGE
                    mask, payload = read_exact(connection, 4), read_exact(connection, size)
                    request = json.loads(bytes(byte ^ mask[offset % 4] for offset, byte in enumerate(payload)))
                    requests.append(request)
                    if sequence < 2:
                        assert request['method'] == 'Target.getTargetInfo' and request['params'] == {}
                        value = {'targetInfo': {'targetId': 'owned-page', 'type': 'page',
                                 'url': initial_url if sequence == 0 else expected_url}}
                    else:
                        assert request['method'] == 'Runtime.evaluate'
                        assert request['params']['returnByValue'] and request['params']['awaitPromise']
                        if sequence == 2:
                            assert request['params']['expression'] == gate.RENDER_PROBE
                            result = {'frontend_url': expected_url, 'app_shell': True, 'bridge_ready': True}
                        else:
                            assert "invoke('settings_status', {})" in request['params']['expression']
                            assert "invoke('overview', {})" in request['params']['expression']
                            result = {key: True for key in ('settings_ok', 'overview_ok', 'credentials_absent',
                                'archive_isolated', 'ai_disabled', 'recording_disabled', 'local_credentials_ready', 'overview_empty')}
                        value = {'result': {'value': result}}
                    send_response(connection, request, value)
                assert connection.recv(1) == b''
        except Exception as error:
            errors.append(error)
        finally:
            listener.close()

    thread = threading.Thread(target=server, name='test-local-cdp-target-info')
    thread.start()
    natives, _, services = fake_services()
    services['cdp_factory'] = gate.CDPClient
    monkeypatch.setattr(gate, 'reserve_port', lambda: port)
    try:
        result = gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, tmp_path / 'root',
                                 tmp_path / 'private', time.monotonic() + 3, **services)
        assert result['target_info_initial_blank'] and result['app_shell'] and result['real_bridge_readback']
        assert result['normal_closed'] and result['owned_children_reaped']
    finally:
        listener.close()
        thread.join(3)
    assert not errors and not thread.is_alive()
    assert [request['method'] for request in requests] == ['Target.getTargetInfo', 'Target.getTargetInfo', 'Runtime.evaluate', 'Runtime.evaluate']
    assert natives[0].normal_closed and natives[0].cleanup_called


def test_local_cdp_client_handles_handshake_masked_request_events_ping_and_fragments():
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    listener.listen(1)
    listener.settimeout(2)
    port = listener.getsockname()[1]
    errors, requests, pongs, graceful_closes = [], [], [], []
    def frame(payload, opcode=1, final=True):
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode('utf-8')
        return bytes(((0x80 if final else 0) | opcode, len(data))) + data
    def server():
        try:
            connection, _ = listener.accept()
            with connection:
                connection.settimeout(2)
                headers = b''
                while b'\r\n\r\n' not in headers:
                    block = connection.recv(4096)
                    assert block, 'client disconnected during handshake'
                    headers += block
                key = next(line.split(b':', 1)[1].strip() for line in headers.split(b'\r\n') if line.startswith(b'Sec-WebSocket-Key:'))
                accept = base64.b64encode(hashlib.sha1(key + b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
                connection.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ' + accept + b'\r\n\r\n')
                first, second = read_exact(connection, 2)
                assert first == 0x81 and second & 0x80
                size = second & 127
                if size == 126:
                    size = struct.unpack('!H', read_exact(connection, 2))[0]
                mask, payload = read_exact(connection, 4), read_exact(connection, size)
                request = json.loads(bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload)))
                requests.append(request)
                response = json.dumps({'id': request['id'], 'result': {'result': {'value': {'app_shell': True}}}}).encode('utf-8')
                middle = len(response) // 2
                connection.sendall(frame({'method': 'Runtime.consoleAPICalled'}) + frame(b'ping', 9) +
                                   frame(response[:middle], final=False) + frame(response[middle:], opcode=0))
                # 消费真实 client 的 masked Pong，再等其正常 EOF，避免未读数据
                # 在 Windows close 时转成 TCP reset；不放宽 client 的错误处理。
                first, second = read_exact(connection, 2)
                assert first == 0x8a and second == 0x84
                mask, payload = read_exact(connection, 4), read_exact(connection, 4)
                pong = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
                assert pong == b'ping'
                pongs.append(pong)
                assert connection.recv(1) == b''
                graceful_closes.append(True)
        except Exception as error:
            errors.append(error)
        finally:
            listener.close()
    thread = threading.Thread(target=server)
    thread.start()
    client = None
    try:
        client = gate.CDPClient(f'ws://127.0.0.1:{port}/devtools/page/owned', port, time.monotonic() + 3)
        assert client.evaluate('({app_shell:true})', 'render') == {'app_shell': True}
    finally:
        if client is not None:
            client.close()
        thread.join(3)
    assert not errors and not thread.is_alive()
    assert pongs == [b'ping'] and graceful_closes == [True]
    assert requests[0]['params']['returnByValue'] and requests[0]['params']['awaitPromise']


@pytest.mark.parametrize('url', ['ws://remote.invalid:1234/devtools/page/a',
                                'ws://127.0.0.1:1235/devtools/page/a',
                                'http://127.0.0.1:1234/devtools/page/a',
                                'ws://127.0.0.1:1234/unrelated'])
def test_cdp_client_refuses_unowned_or_remote_endpoints(url):
    with pytest.raises(gate.GateError) as caught:
        gate.CDPClient(url, 1234, time.monotonic() + 1)
    assert caught.value.reason == 'wrong_target'


@pytest.mark.parametrize('terminated,final_state,expected', [(True, 0, True), (False, 258, False), (True, 258, False)])
def test_unassigned_suspended_process_requires_independent_termination_and_reap(terminated, final_state, expected):
    calls = []
    class Kernel:
        def WaitForSingleObject(self, handle, timeout):
            calls.append(('wait', handle, timeout))
            return 258 if timeout == 0 else final_state
        def TerminateProcess(self, handle, code):
            calls.append(('terminate', handle, code))
            return terminated
        def CloseHandle(self, handle):
            calls.append(('close', handle))
    native = gate.OwnedWindowsProcess.__new__(gate.OwnedWindowsProcess)
    native.kernel, native.job, native.assigned = Kernel(), 22, False
    native.info = gate.PROCESSINFO()
    native.info.process, native.info.thread = 11, 12
    native.active_count = lambda: 0
    assert native.cleanup() is expected
    assert ('terminate', 11, 2) in calls and ('wait', 11, 3000) in calls
    assert ('close', 11) in calls and ('close', 22) in calls


def test_http_continuous_drip_cannot_extend_the_shared_deadline():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            try:
                for _ in range(100):
                    self.wfile.write(b' ')
                    self.wfile.flush()
                    time.sleep(.005)
            except (BrokenPipeError, ConnectionResetError):
                pass
        def log_message(self, *args):
            pass
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    start = time.monotonic()
    try:
        with pytest.raises(gate.GateError) as caught:
            gate.discover_target(server.server_port, 'https://unrelated.invalid', start + .04)
        assert caught.value.reason == 'timeout' and time.monotonic() - start < .3
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)


def test_worker_timeout_kills_only_its_spawn_and_ignores_stale_success(tmp_path):
    output = tmp_path / 'stale-success.json'
    output.write_text('{"ok":true}', encoding='utf-8')
    spawned = []
    def popen(command, **kwargs):
        process = subprocess.Popen(command, **kwargs)
        spawned.append(process)
        return process
    command = [gate.sys.executable, '-c', 'import time;time.sleep(10)']
    start = time.monotonic()
    result = gate.supervise_worker(command, output, timeout=.2, popen=popen)
    assert output.exists() and not result['ok'] and result['reason'] == 'timeout'
    assert spawned[0].poll() is not None and time.monotonic() - start < 4.5


def test_worker_cleanup_failure_cannot_accept_an_existing_success(tmp_path):
    output = tmp_path / 'stale.json'
    output.write_text('{"ok":true}', encoding='utf-8')
    class Process:
        def wait(self, timeout):
            raise subprocess.TimeoutExpired('owned-verifier', timeout)
        def kill(self):
            pass
    with pytest.raises(gate.GateError) as caught:
        gate.supervise_worker(['owned-verifier'], output, timeout=.01, popen=lambda *args, **kwargs: Process())
    assert caught.value.stage == 'cleanup' and caught.value.reason == 'cleanup_failed'


def test_verifier_worker_rejects_liveness_without_complete_case_evidence(tmp_path):
    output = tmp_path / 'incomplete.json'
    output.write_text(json.dumps(dict(schema_version=1, check='windows_normal_startup', ok=True,
        cases={'clean': {'ok': True}, 'corrupt-cache': {'ok': True}})), encoding='utf-8')
    class Process:
        def wait(self, timeout):
            return 0
    with pytest.raises(gate.GateError) as caught:
        gate.supervise_worker(['owned-verifier'], output, popen=lambda *args, **kwargs: Process())
    assert caught.value.reason == 'invalid_response'


def test_verifier_worker_accepts_only_complete_two_case_readback_contract(tmp_path):
    bundle, _ = fixture_bundle(tmp_path)
    _, _, services = fake_services()
    def launch(application, index, root, private, deadline):
        return gate.run_launch(application, index, root, private, deadline, **services)
    report = gate.run_gate(bundle, launcher=launch, require_windows=False)
    output = tmp_path / 'complete.json'
    output.write_text(json.dumps(report), encoding='utf-8')
    class Process:
        def wait(self, timeout):
            return 0
    assert gate.supervise_worker(['owned-verifier'], output, popen=lambda *args, **kwargs: Process()) == report


def test_first_render_context_transition_is_bounded_and_keeps_same_target(tmp_path):
    bundle, index = fixture_bundle(tmp_path)
    class Client(FakeCDP):
        attempts = 0
        def evaluate(self, expression, stage):
            if stage == 'render':
                self.attempts += 1
                if self.attempts == 1:
                    raise gate.InitialContextPending(stage, 'invalid_response')
            return super().evaluate(expression, stage)
    natives, clients, services = fake_services(cdp_type=Client)
    result = gate.run_launch(bundle / 'SJTU Learning Assistant.exe', index, tmp_path / 'root',
                             tmp_path / 'private', time.monotonic() + 2, **services)
    assert result['ok'] and len(natives) == 1 and clients[0].attempts == 2


@pytest.mark.parametrize('stage,message,pending', [
    ('render', 'Cannot find default execution context', True),
    ('render', 'Cannot find context with specified id', True),
    ('bridge', 'Cannot find default execution context', False),
    ('render', 'Unknown backend error', False),
])
def test_cdp_initial_context_whitelist_and_fixed_diagnostics(stage, message, pending):
    client = gate.CDPClient.__new__(gate.CDPClient)
    client.sequence = 0
    client.deadline = time.monotonic() + 1
    client.sock = SimpleNamespace(settimeout=lambda _: None)
    client._send = lambda _: None
    client._message = lambda _: {'id': 1, 'error': {'code': -32000, 'message': message}}
    with pytest.raises(gate.GateError) as caught:
        client.call('Runtime.evaluate', {}, stage)
    assert isinstance(caught.value, gate.InitialContextPending) is pending
    assert caught.value.evidence['cdp_error_code'] == -32000
    assert message not in json.dumps(caught.value.evidence)
