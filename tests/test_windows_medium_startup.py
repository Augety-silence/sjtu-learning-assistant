"""Medium CI 实验的拒绝、证据校验及资源结构测试；mock 结果不是原生验收。"""
from copy import deepcopy
import ctypes
from ctypes import wintypes
import json
from types import SimpleNamespace

import pytest

from scripts import verify_windows_medium_startup as medium


def token_state():
    return dict(elevated=False, integrity_rid=8192, admin_enabled=False)


def launch_result():
    return dict(ok=True, normal_gui_invoked=True, argv_no_parameters=True, app_shell=True,
                bridge_ready=True, real_bridge_readback=True, window_and_page_owned=True,
                normal_closed=True, owned_children_reaped=True, stage='complete', reason='ok',
                profile=dict(version=medium.normal.__version__,
                             line='.'.join(medium.normal.__version__.split('.')[:2]),
                             database_seed='empty', sqlite_integrity='ok',
                             sqlite_revision=medium.normal.expected_schema_version(),
                             empty_learning_tables=True, settings_json_present=False))


def worker_result():
    proof = dict(schema_version=1, check='windows_normal_startup', ok=True, stage='complete', reason='ok',
                 version=medium.normal.__version__, executable_sha256='a' * 64, frontend_sha256='b' * 64,
                 scope=dict(synthetic_only=True, real_school_accounts_used=False,
                            paid_operations_requested=False, debug_port_ci_only=True,
                            bridge_actions=['settings_status', 'overview']), cases={})
    for name in ('clean', 'corrupt-cache'):
        case = launch_result()
        case.update(synthetic_only=True, executable_sha256=proof['executable_sha256'],
                    frontend_sha256=proof['frontend_sha256'], cache_seed='none')
        if name == 'corrupt-cache':
            case.update(bootstrap=launch_result(), cache_preserved=True, cache_seed='null_after_normal_bootstrap')
        proof['cases'][name] = case
    return dict(ok=True, check='windows_medium_experiment', real_user_account=False,
                policy_unchanged=True, policy_absent=True, original_policy_noop=True,
                worker_token=token_state(), native_proof=proof,
                exe_tokens=[dict(launch=n, role=role, pid=100 + n, token=token_state())
                            for n in range(3) for role in ('initial', 'gui')])


@pytest.mark.parametrize('change', [dict(elevated=True), dict(elevated=0), dict(admin_enabled=True),
    dict(admin_enabled=0), dict(integrity_rid=4096), dict(integrity_rid=12288), dict(integrity_rid=8192.0)])
def test_token_requires_exact_native_medium_non_admin_fields(change):
    state = token_state(); state.update(change)
    with pytest.raises(medium.MediumError, match='not_medium_non_admin'):
        medium.require_medium(state)


@pytest.mark.parametrize('state', [None, {}, True, dict(elevated=False, integrity_rid=8192)])
def test_missing_token_proof_is_rejected(state):
    with pytest.raises(medium.MediumError):
        medium.require_medium(state)


def test_structural_proof_requires_both_cases_and_three_actual_launch_observations():
    value = worker_result()
    assert medium.validate_worker_result(value) is value
    value['exe_tokens'][0]['token']['elevated'] = True
    with pytest.raises(medium.MediumError):
        medium.validate_worker_result(value)


@pytest.mark.parametrize('fault', ['single_flag', 'no_noop', 'missing_gui', 'duplicate', 'invalid_pid',
    'missing_case', 'scope', 'actions', 'hash', 'case_hash', 'bootstrap', 'cache', 'native_flag', 'profile',
    'real_user', 'native_stage'])
def test_fake_flags_cannot_replace_native_proof_structure(fault):
    value = worker_result(); proof = value['native_proof']
    if fault == 'single_flag': value = {'ok': True}
    elif fault == 'no_noop': value['original_policy_noop'] = False
    elif fault == 'missing_gui': value['exe_tokens'].pop()
    elif fault == 'duplicate': value['exe_tokens'][1] = deepcopy(value['exe_tokens'][0])
    elif fault == 'invalid_pid': value['exe_tokens'][0]['pid'] = True
    elif fault == 'missing_case': proof['cases'].pop('corrupt-cache')
    elif fault == 'scope': proof['scope']['real_school_accounts_used'] = True
    elif fault == 'actions': proof['scope']['bridge_actions'].append('trigger_sync')
    elif fault == 'hash': proof['executable_sha256'] = 'z' * 64
    elif fault == 'case_hash': proof['cases']['clean']['frontend_sha256'] = 'a' * 64
    elif fault == 'bootstrap': proof['cases']['corrupt-cache']['bootstrap'] = {'ok': True}
    elif fault == 'cache': proof['cases']['corrupt-cache']['cache_preserved'] = False
    elif fault == 'native_flag': proof['cases']['clean']['real_bridge_readback'] = False
    elif fault == 'profile': proof['cases']['clean']['profile']['sqlite_integrity'] = 'corrupt'
    elif fault == 'real_user': value['real_user_account'] = True
    elif fault == 'native_stage': proof['stage'] = 'environment'
    with pytest.raises((medium.MediumError, medium.normal.GateError)):
        medium.validate_worker_result(value)


class FakeAPI:
    """仅模拟原生 API 的返回及句柄，用于核验资源分支。"""
    def __init__(self, *, assigned=True, close_failure=None, terminate=True, active=0):
        self.events = []; self.assigned = assigned; self.close_failure = close_failure
        self.terminate = terminate; self.active = active
        self.kernel = SimpleNamespace(CreateJobObjectW=lambda *_: 30,
            SetInformationJobObject=lambda *_: True, AssignProcessToJobObject=lambda *_: assigned,
            ResumeThread=lambda *_: 1, QueryInformationJobObject=self.query,
            TerminateJobObject=self.terminate_job, TerminateProcess=self.terminate_process,
            WaitForSingleObject=self.wait, GetCurrentProcess=lambda: 999)
        self.security = SimpleNamespace(CreateProcessAsUserW=self.spawn)

    def spawn(self, *args):
        info = args[-1]._obj
        info.process, info.thread, info.pid, info.tid = 10, 20, 123, 124
        self.events.append(('spawn',))
        assert args[2].value.startswith('python.exe')
        assert args[-2]._obj.desktop == 'winsta0\\default'
        return True

    def query(self, *args):
        self.events.append(('query',)); args[2]._obj.active = self.active
        return True

    def terminate_job(self, *args):
        self.events.append(('terminate-job',)); self.active = 0
        return self.terminate

    def terminate_process(self, *args):
        self.events.append(('terminate-process',)); return self.terminate

    def wait(self, *args):
        self.events.append(('wait', args[1])); return 0

    def close(self, handle):
        value = getattr(handle, 'value', handle)
        if value:
            self.events.append(('close', value))
            if value == self.close_failure:
                raise medium.MediumError('cleanup', 'handle_close_failed')


def owned(api):
    return medium.OwnedMediumWorker(api, 777, ['python.exe', 'script.py'], {'TEMP': 'owned'}, 'owned')


def test_owned_worker_releases_each_handle_and_is_idempotent():
    api = FakeAPI(active=2); worker = owned(api)
    worker.close(); events = api.events.copy(); worker.close()
    assert api.events == events
    assert [e for e in events if e[0] == 'close'] == [('close', 20), ('close', 10), ('close', 30)]
    assert ('terminate-job',) in events
    assert worker.info.process is None and worker.job is None


def test_close_failure_still_closes_remaining_handles_and_stays_failed():
    api = FakeAPI(close_failure=10); worker = owned(api)
    with pytest.raises(medium.MediumError, match='handle_close_failed'): worker.close()
    events = api.events.copy()
    with pytest.raises(medium.MediumError, match='handle_close_failed'): worker.close()
    assert api.events == events
    assert ('close', 30) in api.events


def test_job_termination_failure_still_releases_all_handles():
    api = FakeAPI(active=1, terminate=False); worker = owned(api)
    with pytest.raises(medium.MediumError, match='job_terminate_failed'): worker.close()
    assert ('close', 10) in api.events and ('close', 30) in api.events


@pytest.mark.parametrize('terminate', [True, False])
def test_unassigned_suspended_worker_is_terminated_before_handles_close(terminate):
    api = FakeAPI(assigned=False, terminate=terminate)
    with pytest.raises(medium.MediumError) as caught: owned(api)
    assert caught.value.code == ('job_assignment_failed' if terminate else 'unassigned_worker_terminate_failed')
    assert api.events.index(('terminate-process',)) < api.events.index(('close', 10))
    assert [e for e in api.events if e[0] == 'close'] == [('close', 20), ('close', 10), ('close', 30)]


def test_linked_token_cleanup_failure_cannot_leak_untransferred_token():
    api = medium.WindowsAPI.__new__(medium.WindowsAPI); closed = []
    def fill_source(_process, _access, target): target._obj.value = 1; return True
    def linked(_source, _kind, target, _size, _returned): target._obj.value = 2; return True
    def duplicate(*args): args[-1]._obj.value = 3; return True
    def close(handle):
        value = getattr(handle, 'value', handle)
        if value: closed.append(value)
        if value == 2: raise medium.MediumError('cleanup', 'handle_close_failed')
    api.kernel = SimpleNamespace(GetCurrentProcess=lambda: 999)
    api.security = SimpleNamespace(OpenProcessToken=fill_source, GetTokenInformation=linked, DuplicateTokenEx=duplicate)
    api.close, api.state = close, lambda _token: token_state()
    with pytest.raises(medium.MediumError, match='handle_close_failed'): api.medium_token()
    assert closed == [2, 1, 3]


@pytest.mark.parametrize('changed', [False, True])
def test_controller_failure_always_checks_policy_even_if_token_close_fails(tmp_path, monkeypatch, changed):
    api = FakeAPI()
    api.medium_token = lambda: (_ for _ in ()).throw(medium.MediumError('token', 'restricted_token_failed'))
    api.close = lambda _handle: (_ for _ in ()).throw(medium.MediumError('cleanup', 'handle_close_failed'))
    snapshots = []
    def snapshot():
        snapshots.append(True); return {'changed': 'hash'} if changed and len(snapshots) == 2 else {}
    monkeypatch.setattr(medium, 'WindowsAPI', lambda: api)
    monkeypatch.setattr(medium, 'policy_snapshot', snapshot)
    with pytest.raises(medium.MediumError) as caught: medium.controller(tmp_path / 'bundle', tmp_path)
    assert len(snapshots) == 2
    assert caught.value.code == ('policy_changed' if changed else 'handle_close_failed')


@pytest.mark.parametrize('platform,ci', [('linux', 'true'), ('win32', 'false')])
def test_non_windows_or_non_ci_cli_writes_safe_failure(tmp_path, monkeypatch, platform, ci):
    monkeypatch.setattr(medium.sys, 'platform', platform); monkeypatch.setenv('GITHUB_ACTIONS', ci)
    output = tmp_path / 'result.json'
    assert medium.main(['--bundle', str(tmp_path / 'bundle'), '--output', str(output)]) == 2
    report = json.loads(output.read_text(encoding='utf-8'))
    assert report == dict(ok=False, stage='environment', code='unsupported_environment',
                          check='windows_medium_experiment', real_user_account=False)


def test_existing_output_is_preserved(tmp_path):
    output = tmp_path / 'result.json'; output.write_bytes(b'original')
    assert medium.main(['--bundle', str(tmp_path / 'bundle'), '--output', str(output)]) == 2
    assert output.read_bytes() == b'original'


def test_bootstrap_proof_cannot_be_used_as_full_exe_proof():
    value = dict(ok=True, check='windows_medium_bootstrap', real_user_account=False,
                 worker_token=token_state(), policy_absent=True, policy_unchanged=True)
    medium.validate_bootstrap_result(value)
    with pytest.raises(medium.MediumError):
        medium.validate_worker_result(value)
    value['worker_token']['admin_enabled'] = True
    with pytest.raises(medium.MediumError):
        medium.validate_bootstrap_result(value)


def test_worker_wrapper_preserves_safe_import_failure(tmp_path):
    import subprocess
    script = tmp_path / 'bad-import.py'
    script.write_text("raise ModuleNotFoundError('private path and secret')", encoding='utf-8')
    output = tmp_path / 'result.json'
    command = medium.worker_command(tmp_path / 'unused', output, bootstrap_only=True)
    command[3] = str(script)
    result = subprocess.run(command, capture_output=True, timeout=10)
    assert result.returncode == 2
    assert result.stdout == b'' and result.stderr == b''
    assert json.loads(output.read_text(encoding='utf-8')) == dict(
        ok=False, stage='bootstrap', code='ModuleNotFoundError')


def test_bootstrap_cli_reports_separate_check_name(tmp_path, monkeypatch):
    monkeypatch.setattr(medium.sys, 'platform', 'linux')
    output = tmp_path / 'result.json'
    assert medium.main(['--bootstrap-only', '--bundle', str(tmp_path / 'unused'),
                        '--output', str(output)]) == 2
    assert json.loads(output.read_text(encoding='utf-8'))['check'] == 'windows_medium_bootstrap'
