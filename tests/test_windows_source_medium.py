"""独立源码 Medium 实验的契约测试；模拟结果不是 Windows 原生验收。"""
import hashlib
import json
from pathlib import Path
import sys
import subprocess
from types import SimpleNamespace

import pytest

from scripts import verify_windows_source_medium as diagnostic


def token():
    return dict(elevated=False, integrity_rid=8192, admin_enabled=False)


def source_result(passed=True):
    return dict(schema_version=2, result='passed' if passed else 'failed',
        reason='ok' if passed else 'timeout', renderer='edgechromium', synthetic_only=True,
        checks={name: passed for name in diagnostic.source.CHECK_NAMES},
        diagnostics=dict(stage='complete' if passed else 'cleanup', failure_stage='none' if passed else 'host_core',
                         error_type='none' if passed else 'TimeoutError', worker_entered=True,
                         host_resolved=True, ui_requested=399, ui_completed=399))


def attestation(final=False):
    value = diagnostic.base_report()
    value.update(worker_token=token(), policy_absent=True, stage='worker', code='worker_failed')
    if final:
        value.update(ok=True, stage='complete', code='ok', worker_token_after=token(),
                     policy_unchanged=True, source_returncode=0)
    return value


@pytest.mark.parametrize('fault', ['high', 'admin', 'bool_integrity', 'missing_check', 'wrong_bool',
    'unknown_check', 'unknown_report', 'unknown_diagnostics', 'bad_reason', 'false_shutdown', 'false_stage'])
def test_strict_native_and_source_contracts_reject_unproven_success(fault):
    value = source_result()
    if fault in ('high', 'admin', 'bool_integrity'):
        state = token()
        state.update({'elevated': True} if fault == 'high' else {'admin_enabled': True} if fault == 'admin'
                     else {'integrity_rid': True})
        with pytest.raises(diagnostic.medium.MediumError):
            diagnostic.validate_token(state)
        return
    if fault == 'missing_check': value['checks'].pop('shutdown_completed')
    elif fault == 'wrong_bool': value['checks']['shutdown_completed'] = 1
    elif fault == 'unknown_check': value['checks']['unexpected'] = True
    elif fault == 'unknown_report': value['private_path'] = '/private-account'
    elif fault == 'unknown_diagnostics': value['diagnostics']['exception'] = '/private-account'
    elif fault == 'bad_reason': value['reason'] = '/private-account'
    elif fault == 'false_shutdown': value['checks']['shutdown_completed'] = False
    elif fault == 'false_stage': value['diagnostics']['stage'] = 'cleanup'
    with pytest.raises(diagnostic.medium.MediumError):
        diagnostic.validate_source(value)


@pytest.mark.parametrize('fault', ['unknown', 'high', 'missing_after', 'bad_exit_type', 'policy', 'wrong_token'])
def test_worker_receipt_cannot_claim_success_without_complete_attestation(fault):
    value = attestation(final=True)
    if fault == 'unknown': value['exception'] = '/private-account'
    elif fault == 'high': value['worker_token']['elevated'] = True
    elif fault == 'missing_after': value.pop('worker_token_after')
    elif fault == 'bad_exit_type': value['source_returncode'] = False
    elif fault == 'policy': value['policy_unchanged'] = False
    elif fault == 'wrong_token': value['worker_token_after']['session_id'] = 3
    with pytest.raises(diagnostic.medium.MediumError):
        diagnostic.validate_attestation(value, final=True)


@pytest.mark.parametrize('fault', ['symlink', 'large', 'empty', 'bad_utf8', 'duplicate', 'outside'])
def test_private_report_rejects_links_size_bytes_and_wrong_location(tmp_path, fault):
    private = tmp_path / 'private'; private.mkdir()
    path = private / 'report.json'
    if fault == 'symlink':
        target = tmp_path / 'foreign.json'; target.write_text('{}'); path.symlink_to(target)
    elif fault == 'large': path.write_bytes(b' ' * (diagnostic.MAX_REPORT + 1))
    elif fault == 'empty': path.touch()
    elif fault == 'bad_utf8': path.write_bytes(b'\xff')
    elif fault == 'duplicate': path.write_bytes(b'{"ok":false,"ok":true}')
    elif fault == 'outside': path = tmp_path / 'outside.json'; path.write_bytes(b'{}')
    with pytest.raises(diagnostic.medium.MediumError):
        diagnostic.read_private_json(path, private)


def test_json_uses_explicit_bytes_and_hashes_actual_report(tmp_path):
    path = tmp_path / 'report.json'
    diagnostic.write_json(path, source_result())
    raw = path.read_bytes()
    assert raw.endswith(b'\n') and not raw.endswith(b'\r\n')
    value, digest = diagnostic.read_private_json(path, tmp_path)
    assert diagnostic.validate_source(value) == source_result() and digest == hashlib.sha256(raw).hexdigest()


class FakeAPI:
    def __init__(self):
        self.events = []
        self.process_state = lambda _handle: token()
        self.process_security = lambda _handle: dict(owner_sha256='a' * 64, default_dacl_sha256='b' * 64)
        self.kernel = SimpleNamespace(GetCurrentProcess=lambda: 999, QueryInformationJobObject=self.query)
        self.medium_token = lambda: (777, 'restricted', dict(source_unchanged=True, normalization_applied=True,
            new_after=dict(owner_is_user=True, default_dacl_null=False, default_dacl_user_generic_all=True)))
        self.active = 0
    def query(self, _job, _kind, output, _size, _extra):
        output._obj.active = self.active
        return True
    def grant_private_directory(self, handle, private):
        self.events.append(('grant', handle, private))
    def close(self, handle):
        self.events.append(('close-token', handle))


def setup_controller(monkeypatch, tmp_path, *, fault=None):
    api, workers, calls = FakeAPI(), [], []
    monkeypatch.setattr(diagnostic.medium, 'WindowsAPI', lambda: api)
    monkeypatch.setattr(diagnostic.medium, 'policy_snapshot', lambda: {})
    def native_command(command, **kwargs):
        calls.append(command)
        assert command == ['icacls.exe', str(tmp_path), '/setintegritylevel', '(OI)(CI)M', '/Q']
        assert kwargs['check'] and kwargs['timeout'] == 10
    monkeypatch.setattr(diagnostic.subprocess, 'run', native_command)
    class Worker:
        def __init__(self, _api, handle, command, env, cwd):
            assert handle == 777 and cwd == tmp_path
            assert 'WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS' not in env
            assert env['PYTHON_KEYRING_BACKEND'] == 'keyring.backends.fail.Keyring'
            assert '--worker' in command and Path(command[command.index('--output') + 1]) == cwd / diagnostic.WORKER_FILE
            self.info, self.job, self.closed = SimpleNamespace(process=10), 30, False
            workers.append(self)
            early, final, original = attestation(), attestation(final=True), source_result(fault != 'source')
            if fault == 'unknown': final['exception'] = '/private-account'
            if fault == 'mismatch': early['worker_token']['session_id'] = 3
            if fault == 'watchdog': final = None; original = source_result(False)
            if fault == 'bootstrap':
                early, original = None, None
                final = diagnostic.base_report()
                final.update(stage='bootstrap', code='bootstrap_failed', error_type='ModuleNotFoundError')
            if fault == 'source': final.update(ok=False, stage='host_core', code='timeout', source_returncode=1)
            if early is not None: diagnostic.write_json(cwd / diagnostic.TOKEN_FILE, early)
            if final is not None: diagnostic.write_json(cwd / diagnostic.WORKER_FILE, final)
            if original is not None: diagnostic.write_json(cwd / diagnostic.SOURCE_FILE, original)
        def wait(self):
            if fault == 'wait': raise diagnostic.medium.MediumError('worker', 'deadline_or_wait_failure')
            return 2 if fault in ('source', 'watchdog', 'exit', 'bootstrap') else 0
        def close(self):
            self.closed = True
            if fault == 'cleanup': raise RuntimeError('/private-account')
    monkeypatch.setattr(diagnostic.medium, 'OwnedMediumWorker', Worker)
    if fault == 'high': api.process_state = lambda _handle: dict(token(), elevated=True)
    if fault == 'children': api.active = 1
    return api, workers, calls


def test_controller_requires_full_source_shutdown_native_tokens_and_reaped_job(tmp_path, monkeypatch):
    api, workers, calls = setup_controller(monkeypatch, tmp_path)
    result = diagnostic.controller(tmp_path)
    assert result['ok'] and result['check'] == diagnostic.CHECK
    assert result['release_proof'] is False and result['real_user_account'] is False
    assert result['controller_worker_token'] == result['worker_token'] == result['worker_token_after'] == token()
    assert all(result[key] for key in ('owned_worker_tree_reaped', 'children_exited_before_cleanup',
        'token_handle_closed', 'parent_security_unchanged', 'controller_policy_unchanged', 'policy_absent',
        'source_security_unchanged', 'default_dacl_normalized', 'private_directory_user_modify_granted',
        'private_integrity_medium_set'))
    assert result['source_result']['checks']['shutdown_completed'] and workers[0].closed
    assert ('close-token', 777) in api.events and len(calls) == 1


@pytest.mark.parametrize('fault', ['high', 'unknown', 'mismatch', 'source', 'watchdog', 'wait', 'exit', 'children', 'cleanup'])
def test_failure_keeps_safe_source_and_tokens_and_always_closes_owned_resources(tmp_path, monkeypatch, fault):
    api, workers, calls = setup_controller(monkeypatch, tmp_path, fault=fault)
    result = diagnostic.controller(tmp_path)
    assert result['ok'] is False and result['release_proof'] is False and result['real_user_account'] is False
    assert result['source_result'] == source_result(fault not in ('source', 'watchdog'))
    assert workers[0].closed and ('close-token', 777) in api.events
    assert result['parent_security_unchanged'] and result['controller_policy_unchanged'] and result['policy_absent']
    assert len(calls) == 1 and 'private-account' not in json.dumps(result)
    if fault == 'watchdog': assert result['worker_token'] == result['controller_worker_token'] == token()
    if fault == 'exit': assert result['code'] == 'worker_failed' and result['worker_exit_code'] == 2
    if fault == 'children': assert not result['children_exited_before_cleanup'] and result['owned_worker_tree_reaped']
    if fault == 'cleanup': assert not result['owned_worker_tree_reaped'] and result['cleanup_failed']


def test_existing_policy_rejected_without_launch_or_policy_writes(tmp_path, monkeypatch):
    api, workers, calls = setup_controller(monkeypatch, tmp_path)
    monkeypatch.setattr(diagnostic.medium, 'policy_snapshot', lambda: {'machine:exact-app': 'a' * 64})
    result = diagnostic.controller(tmp_path)
    assert not result['ok'] and result['code'] == 'existing_debug_policy'
    assert result['controller_policy_unchanged'] and result['parent_security_unchanged']
    assert not workers and not calls and not api.events


@pytest.mark.parametrize('quiet', [False, True])
def test_bootstrap_writes_fixed_failure_for_import_or_quiet_exit(tmp_path, quiet):
    script, output = tmp_path / 'script.py', tmp_path / diagnostic.WORKER_FILE
    script.write_text("raise SystemExit(2)" if quiet else "raise ModuleNotFoundError('/private-account-secret')")
    command = diagnostic.worker_command(output)
    assert command[1] == '-c'
    command[3] = str(script)
    process = subprocess.run(command, capture_output=True, timeout=5)
    value = json.loads(output.read_bytes())
    assert process.returncode == 2 and process.stdout == process.stderr == b''
    assert value['error_type'] == ('SystemExit' if quiet else 'ModuleNotFoundError')
    assert value['code'] == ('early_exit_without_report' if quiet else 'bootstrap_failed')
    assert not value['ok'] and not value['release_proof'] and 'private-account' not in json.dumps(value)


def test_missing_early_receipt_keeps_explicit_final_bootstrap_failure(tmp_path, monkeypatch):
    api, workers, _ = setup_controller(monkeypatch, tmp_path, fault='bootstrap')
    value = diagnostic.controller(tmp_path)
    assert not value['ok'] and (value['stage'], value['code']) == ('bootstrap', 'bootstrap_failed')
    assert value['worker_failure']['error_type'] == 'ModuleNotFoundError'
    assert workers[0].closed and ('close-token', 777) in api.events
    assert 'worker_token' not in value


def test_worker_accepts_same_real_directory_alias_and_uses_canonical_output(tmp_path, monkeypatch):
    private, alias = tmp_path / 'canonical directory', tmp_path / 'short-alias'
    private.mkdir(); alias.symlink_to(private, target_is_directory=True)
    assert diagnostic.same_directory(alias, private)
    other = tmp_path / 'other'; other.mkdir()
    assert not diagnostic.same_directory(other, private)
    monkeypatch.chdir(private)
    monkeypatch.setattr(diagnostic.sys, 'platform', 'win32')
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    calls = []
    monkeypatch.setattr(diagnostic, 'run_worker', lambda output: calls.append(output) or 0)
    assert diagnostic.main(['--worker', '--output', str(alias / diagnostic.WORKER_FILE)]) == 0
    assert calls == [private.resolve() / diagnostic.WORKER_FILE]


@pytest.mark.parametrize('fault', ['parent', 'policy', 'token_close'])
def test_parent_security_policy_and_handle_failures_cannot_pass(tmp_path, monkeypatch, fault):
    api, workers, _ = setup_controller(monkeypatch, tmp_path)
    if fault == 'parent':
        snapshots = iter((dict(owner_sha256='a' * 64), dict(owner_sha256='b' * 64)))
        api.process_security = lambda _handle: next(snapshots)
    elif fault == 'policy':
        snapshots = iter(({}, {'machine:exact-app': 'a' * 64}))
        monkeypatch.setattr(diagnostic.medium, 'policy_snapshot', lambda: next(snapshots))
    else:
        def close(_handle): raise RuntimeError('/private-account')
        api.close = close
    result = diagnostic.controller(tmp_path)
    assert not result['ok'] and workers[0].closed and result['owned_worker_tree_reaped']
    if fault == 'parent': assert not result['parent_security_unchanged'] and result['code'] == 'parent_security_changed'
    elif fault == 'policy': assert not result['controller_policy_unchanged'] and result['code'] == 'policy_changed'
    else: assert not result['token_handle_closed'] and result['cleanup_failed']
    assert 'private-account' not in json.dumps(result)


@pytest.mark.parametrize('high', [False, True])
def test_worker_executes_same_source_contract_only_after_native_medium_check(tmp_path, monkeypatch, high):
    api = FakeAPI()
    if high: api.process_state = lambda _handle: dict(token(), elevated=True)
    monkeypatch.setattr(diagnostic.medium, 'policy_snapshot', lambda: {})
    called = []
    def run(output):
        called.append(output)
        diagnostic.write_json(output, source_result())
        return 0
    code = diagnostic.run_worker(tmp_path / diagnostic.WORKER_FILE, api=api, source_runner=run)
    result = json.loads((tmp_path / diagnostic.WORKER_FILE).read_bytes())
    if high:
        assert code == 2 and not called and not result['ok']
    else:
        assert code == 0 and called == [tmp_path / diagnostic.SOURCE_FILE]
        assert diagnostic.validate_attestation(result, final=True)['ok']
        assert (tmp_path / diagnostic.TOKEN_FILE).is_file()


def test_worker_does_not_forward_native_exception_text(tmp_path, monkeypatch, capsys):
    api = FakeAPI()
    monkeypatch.setattr(diagnostic.medium, 'policy_snapshot', lambda: {})
    def run(output):
        print('/private-account exception text')
        print('/private-account exception text', file=sys.stderr)
        diagnostic.write_json(output, source_result(False))
        return 1
    assert diagnostic.run_worker(tmp_path / diagnostic.WORKER_FILE, api=api, source_runner=run) == 2
    captured = capsys.readouterr()
    assert captured.out == captured.err == ''
    assert 'private-account' not in (tmp_path / diagnostic.WORKER_FILE).read_text()


def test_nonwindows_cli_reports_safe_scope_and_preserves_existing_output(tmp_path):
    if diagnostic.sys.platform == 'win32': pytest.skip('验证非 Windows 入口')
    output = tmp_path / 'result.json'
    assert diagnostic.main(['--output', str(output)]) == 2
    value = json.loads(output.read_bytes())
    assert value['check'] == diagnostic.CHECK and not value['release_proof'] and not value['real_user_account']
    assert value['code'] == 'unsupported_environment'
    original = output.read_bytes()
    assert diagnostic.main(['--output', str(output)]) == 2 and output.read_bytes() == original


def test_smoke_preserves_original_high_privilege_step_and_always_uploads_medium_report():
    workflow = Path(__file__).resolve().parents[1] / '.github/workflows/windows-campus-smoke.yml'
    text = workflow.read_text()
    medium_at = text.index('- name: Diagnose the same source-host checks under a native Medium token')
    original_at = text.index('- name: Run the real Windows host and campus navigation')
    assert medium_at < original_at
    assert 'if: ${{ !cancelled() }}' in text[original_at:text.index('- name: Preserve', original_at)]
    assert 'if: always()' in text[text.index('- name: Preserve'):]
    assert 'build/windows-source-medium.json' in text[text.index('- name: Preserve'):]
    assert diagnostic.medium.MAX_WAIT_MS == 125000
