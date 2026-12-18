"""Medium CI 实验的拒绝、证据校验及资源结构测试；mock 结果不是原生验收。"""
from copy import deepcopy
import ctypes
from ctypes import wintypes
import json
import struct
from types import SimpleNamespace

import pytest

from scripts import verify_windows_medium_startup as medium


def token_state():
    return dict(elevated=False, integrity_rid=8192, admin_enabled=False)


def security_state():
    return dict(owner_is_user=True, owner_is_admin=False, default_dacl_null=False,
                default_dacl_user_allow=True, default_dacl_user_generic_all=True,
                owner_sha256='a' * 64, default_dacl_sha256='b' * 64)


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
        self.process_security = lambda _process: security_state()
        self.desktop_context = lambda: dict(interactive_winsta0=True, default_desktop=True,
                                            station_sha256='a' * 64, desktop_sha256='b' * 64)
        self.grant_private_directory = lambda _token, _private: self.events.append(('grant-private',))

    def spawn(self, *args):
        info = args[-1]._obj
        info.process, info.thread, info.pid, info.tid = 10, 20, 123, 124
        self.events.append(('spawn',))
        assert args[2].value.startswith('python.exe')
        assert args[-2]._obj.desktop is None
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
    api.security_summary = lambda _token: security_state()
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


class SecurityAPI(medium.WindowsAPI):
    """只模拟 token 信息与 ACL 原生返回，验证修改目标和内存所有权。"""
    user = b'\x01\x01' + b'\x00' * 5 + b'\x05' + struct.pack('<I', 123)
    admin = b'\x01\x02' + b'\x00' * 5 + b'\x05' + struct.pack('<II', 32, 544)

    def __init__(self, *, null=False, failure=None):
        self.failure, self.events, self.allocations = failure, [], []
        self.admin_buffer = ctypes.create_string_buffer(self.admin)
        source = dict(owner=self.admin, dacl=None if null else self.acl([self.ace(self.admin, 0x10000000)]))
        self.tokens = {1: deepcopy(source), 3: deepcopy(source)}
        self.kernel = SimpleNamespace(LocalFree=self.free, GetCurrentProcess=lambda: 999,
                                      CloseHandle=lambda handle: self.events.append(('close', self.value(handle))) or True)
        self.security = SimpleNamespace(IsValidSid=lambda _sid: True, GetLengthSid=self.length,
            EqualSid=lambda one, two: self.sid_data(one) == self.sid_data(two),
            SetTokenInformation=self.set_info, SetEntriesInAclW=self.merge,
            OpenProcessToken=lambda _p, _a, out: setattr(out._obj, 'value', 1) or True,
            GetTokenInformation=lambda _t, _k, out, _s, _r: setattr(out._obj, 'value', None) or False,
            CreateRestrictedToken=lambda *args: setattr(args[-1]._obj, 'value', 3) or True)

    @staticmethod
    def value(handle): return getattr(handle, 'value', handle)

    def sid(self, _text): return ctypes.c_void_p(ctypes.addressof(self.admin_buffer))

    def length(self, sid): return 8 + 4 * ctypes.c_ubyte.from_address(self.value(sid) + 1).value

    def sid_data(self, sid): return ctypes.string_at(self.value(sid), self.length(sid))

    @staticmethod
    def ace(sid, mask): return struct.pack('<BBHI', 0, 0, 8 + len(sid), mask) + sid

    @staticmethod
    def acl(aces): return struct.pack('<BBHHH', 2, 0, 8 + sum(map(len, aces)), len(aces), 0) + b''.join(aces)

    def info(self, token, kind):
        source = self.tokens[self.value(token)]
        data = {1: self.user, 4: source['owner'], 6: source['dacl']}[kind]
        prefix = ctypes.sizeof(medium.SID_POINTER)
        buffer = ctypes.create_string_buffer(prefix + (len(data) if data is not None else 0))
        if data is not None:
            pointer = ctypes.addressof(buffer) + prefix
            ctypes.c_void_p.from_buffer(buffer).value = pointer
            ctypes.memmove(pointer, data, len(data))
        return buffer

    def state(self, token):
        return token_state() if self.value(token) == 3 else dict(elevated=True, integrity_rid=12288, admin_enabled=True)

    def set_info(self, token, kind, value, _size):
        self.events.append(('set', self.value(token), kind))
        if kind == 25: return True
        if (kind, self.failure) in ((4, 'owner'), (6, 'dacl')): return False
        pointer = value._obj.pointer
        if kind == 4: self.tokens[self.value(token)]['owner'] = self.sid_data(pointer)
        if kind == 6:
            self.tokens[self.value(token)]['dacl'] = ctypes.string_at(pointer, medium.ACL_HEADER.from_address(pointer).size)
        return True

    def merge(self, count, entry, original, target):
        self.events.append(('merge',)); value = entry._obj
        assert (count, value.permissions, value.mode, value.inheritance) == (1, 0x10000000, 1, 0)
        assert (value.trustee.form, value.trustee.kind) == (0, 1)
        header = medium.ACL_HEADER.from_address(original)
        body = ctypes.string_at(original + 8, header.size - 8)
        extra = self.ace(self.sid_data(value.trustee.sid), value.permissions)
        data = struct.pack('<BBHHH', 2, 0, header.size + len(extra), header.count + 1, 0) + body + extra
        buffer = ctypes.create_string_buffer(data); self.allocations.append(buffer)
        target._obj.value = ctypes.addressof(buffer)
        return 5 if self.failure == 'merge' else 0

    def free(self, handle):
        pointer = self.value(handle)
        if pointer != ctypes.addressof(self.admin_buffer):
            self.events.append(('free-acl',))
            return pointer if self.failure == 'free' else None
        self.events.append(('free-sid',)); return None


def test_new_restricted_token_owner_and_dacl_change_preserves_source_and_native_limits():
    api = SecurityAPI(); original = deepcopy(api.tokens[1])
    handle, method, evidence = api.medium_token()
    assert (handle, method) == (3, 'restricted')
    assert evidence['source_unchanged'] and api.tokens[1] == original
    assert evidence['new_before']['owner_is_admin'] and not evidence['new_before']['owner_is_user']
    assert evidence['new_after']['owner_is_user'] and not evidence['new_after']['owner_is_admin']
    assert evidence['new_after']['default_dacl_user_generic_all']
    assert evidence['new_token_after'] == token_state()
    assert api.tokens[3]['dacl'][8:].startswith(original['dacl'][8:])
    assert [event for event in api.events if event[0] == 'set'] == [('set', 3, 25), ('set', 3, 4), ('set', 3, 6)]
    assert ('free-acl',) in api.events
    assert 'S-1-' not in json.dumps(evidence)


def test_null_default_dacl_remains_null_and_only_new_owner_changes():
    api = SecurityAPI(null=True)
    _, _, evidence = api.medium_token()
    assert evidence['new_before']['default_dacl_null'] and evidence['new_after']['default_dacl_null']
    assert api.tokens[1]['dacl'] is None and api.tokens[3]['dacl'] is None
    assert ('merge',) not in api.events and ('set', 3, 6) not in api.events


@pytest.mark.parametrize('failure,code', [('owner', 'owner_normalization_failed'),
    ('merge', 'default_dacl_merge_failed'), ('dacl', 'default_dacl_normalization_failed'), ('free', 'acl_free_failed')])
def test_security_native_failure_never_passes_and_frees_new_acl_and_token(failure, code):
    api = SecurityAPI(failure=failure); original = deepcopy(api.tokens[1])
    with pytest.raises(medium.MediumError) as caught: api.medium_token()
    assert caught.value.code == code
    assert api.tokens[1] == original and ('close', 1) in api.events and ('close', 3) in api.events
    assert ('free-acl',) in api.events if failure != 'owner' else ('merge',) not in api.events


def test_parent_security_change_fails_and_still_checks_policy(tmp_path, monkeypatch):
    api = FakeAPI(); queries = []
    def security(_process):
        value = security_state(); queries.append(True)
        if len(queries) > 1: value['owner_sha256'] = 'c' * 64
        return value
    api.process_security = security
    api.medium_token = lambda: (_ for _ in ()).throw(medium.MediumError('token', 'restricted_token_failed'))
    snapshots = []
    monkeypatch.setattr(medium, 'WindowsAPI', lambda: api)
    monkeypatch.setattr(medium, 'policy_snapshot', lambda: snapshots.append(True) or {})
    with pytest.raises(medium.MediumError) as caught: medium.controller(tmp_path / 'bundle', tmp_path)
    assert caught.value.code == 'parent_security_changed' and len(snapshots) == 2
    assert caught.value.evidence['parent_security_unchanged'] is False


def test_failed_worker_exit_keeps_safe_token_security_readbacks(tmp_path, monkeypatch):
    api = FakeAPI(); evidence = dict(source_unchanged=True, new_after=security_state())
    api.medium_token = lambda: (3, 'restricted', evidence)
    api.process_state = lambda _process: token_state()
    worker = SimpleNamespace(info=SimpleNamespace(process=10), wait=lambda: 3221225794, close=lambda: None)
    monkeypatch.setattr(medium, 'WindowsAPI', lambda: api)
    monkeypatch.setattr(medium, 'OwnedMediumWorker', lambda *_args: worker)
    monkeypatch.setattr(medium, 'policy_snapshot', lambda: {})
    monkeypatch.setattr(medium.subprocess, 'run', lambda *_args, **_kwargs: None)
    with pytest.raises(medium.MediumError) as caught: medium.controller(tmp_path / 'bundle', tmp_path, bootstrap_only=True)
    assert caught.value.code == 'report_missing_exit_3221225794'
    assert caught.value.evidence['token_security'] == evidence
    assert caught.value.evidence['parent_security_unchanged'] and caught.value.evidence['controller_policy_unchanged']
    assert caught.value.evidence['private_directory_user_modify_granted']


def directory_api(monkeypatch, sid_text='S-1-5-123', *, conversion_ok=True):
    api = SecurityAPI(); freed = []
    def convert(_sid, target):
        if sid_text is not None: target._obj.value = sid_text
        return conversion_ok
    api.security.ConvertSidToStringSidW = convert
    api.kernel.LocalFree = lambda pointer: freed.append(pointer.value) or None
    return api, freed


def test_grant_only_owned_private_directory_and_future_children_preserving_tokens(tmp_path, monkeypatch):
    private = tmp_path / '本次 合成目录'; private.mkdir()
    historical = tmp_path / '保留资料'; historical.mkdir(); marker = historical / '课程.md'; marker.write_bytes(b'original')
    api, freed = directory_api(monkeypatch); original = deepcopy(api.tokens); calls = []
    monkeypatch.setattr(medium.subprocess, 'run', lambda command, **kwargs: calls.append((command, kwargs)))
    api.grant_private_directory(3, private)
    command, kwargs = calls[0]
    assert command == ['icacls.exe', str(private), '/grant', '*S-1-5-123:(OI)(CI)M', '/Q']
    assert kwargs == dict(check=True, timeout=10, stdout=medium.subprocess.DEVNULL, stderr=medium.subprocess.DEVNULL)
    assert '/T' not in command and '/grant:r' not in command and str(historical) not in command
    assert len(freed) == 1 and api.tokens == original and marker.read_bytes() == b'original'
    assert not any(event[0] == 'set' for event in api.events)


@pytest.mark.parametrize('failure', ['refused', 'timeout'])
def test_grant_failure_is_fixed_and_still_releases_sid_text(tmp_path, monkeypatch, failure):
    api, freed = directory_api(monkeypatch)
    def run(command, **_kwargs):
        if failure == 'timeout': raise medium.subprocess.TimeoutExpired(command, 10)
        raise medium.subprocess.CalledProcessError(5, command, output='private secret')
    monkeypatch.setattr(medium.subprocess, 'run', run)
    with pytest.raises(medium.MediumError) as caught: api.grant_private_directory(3, tmp_path)
    assert caught.value.code == 'private_directory_grant_failed' and len(freed) == 1
    assert 'S-1-' not in str(caught.value) and str(tmp_path) not in str(caught.value)


@pytest.mark.parametrize('sid,ok,code', [(None, False, 'user_sid_text_unavailable'),
    ('S-1-5-123', False, 'user_sid_text_unavailable'), ('invalid', True, 'user_sid_text_invalid')])
def test_missing_or_invalid_user_sid_never_runs_icacls(tmp_path, monkeypatch, sid, ok, code):
    api, freed = directory_api(monkeypatch, sid, conversion_ok=ok); calls = []
    monkeypatch.setattr(medium.subprocess, 'run', lambda *_args, **_kwargs: calls.append(True))
    with pytest.raises(medium.MediumError) as caught: api.grant_private_directory(3, tmp_path)
    assert caught.value.code == code and not calls
    assert len(freed) == (0 if sid is None else 1)


def test_private_directory_reparse_point_is_rejected_before_any_acl_change(tmp_path, monkeypatch):
    api, _ = directory_api(monkeypatch); calls = []
    monkeypatch.setattr(type(tmp_path), 'lstat', lambda _path: SimpleNamespace(st_file_attributes=0x400))
    monkeypatch.setattr(medium.subprocess, 'run', lambda *_args, **_kwargs: calls.append(True))
    with pytest.raises(medium.MediumError, match='private_directory_invalid'): api.grant_private_directory(3, tmp_path)
    assert not calls


def test_private_grant_failure_stops_worker_and_still_checks_parent_and_policy(tmp_path, monkeypatch):
    api = FakeAPI(); api.medium_token = lambda: (3, 'restricted', dict(source_unchanged=True))
    api.grant_private_directory = lambda *_args: (_ for _ in ()).throw(
        medium.MediumError('environment', 'private_directory_grant_failed'))
    monkeypatch.setattr(medium, 'WindowsAPI', lambda: api)
    monkeypatch.setattr(medium, 'policy_snapshot', lambda: {})
    def forbidden(*_args, **_kwargs): raise AssertionError('ACL失败不得创建worker或后续目录')
    monkeypatch.setattr(medium, 'OwnedMediumWorker', forbidden)
    monkeypatch.setattr(medium.normal, 'isolated_environment', forbidden)
    with pytest.raises(medium.MediumError) as caught: medium.controller(tmp_path / 'bundle', tmp_path, bootstrap_only=True)
    assert caught.value.code == 'private_directory_grant_failed'
    assert caught.value.evidence['private_directory_user_modify_granted'] is False
    assert caught.value.evidence['parent_security_unchanged'] and caught.value.evidence['controller_policy_unchanged']
    assert ('close', 3) in api.events


def test_failed_native_proof_observations_are_preserved_and_raw_fields_filtered(tmp_path, monkeypatch):
    api = FakeAPI(); api.medium_token = lambda: (3, 'restricted', dict(source_unchanged=True))
    api.process_state = lambda _process: token_state()
    value = worker_result(); value['ok'] = False; value['exe_tokens'] = value['exe_tokens'][:1]
    value['native_proof'].update(ok=False, stage='window', reason='timeout')
    value['native_proof']['cases'] = {'clean': dict(ok=False, stage='window', reason='timeout', normal_gui_invoked=True,
                                                 unexpected_account='private-account-value')}
    value['desktop_context'] = dict(interactive_winsta0=False, default_desktop=True, station_sha256='a' * 64,
                                    unexpected_station_name='private-station-name')
    def worker(_api, _token, command, _env, _cwd):
        from pathlib import Path
        Path(command[command.index('--output') + 1]).write_text(json.dumps(value), encoding='utf-8')
        return SimpleNamespace(info=SimpleNamespace(process=10), wait=lambda: 2, close=lambda: None)
    monkeypatch.setattr(medium, 'WindowsAPI', lambda: api); monkeypatch.setattr(medium, 'OwnedMediumWorker', worker)
    monkeypatch.setattr(medium, 'policy_snapshot', lambda: {})
    monkeypatch.setattr(medium.subprocess, 'run', lambda *_args, **_kwargs: None)
    with pytest.raises(medium.MediumError) as caught: medium.controller(tmp_path / 'bundle', tmp_path)
    assert (caught.value.stage, caught.value.code) == ('window', 'timeout')
    proof = caught.value.evidence['native_proof']
    assert proof['cases']['clean']['normal_gui_invoked'] and proof['reason'] == 'timeout'
    assert caught.value.evidence['exe_tokens'][0]['role'] == 'initial'
    assert caught.value.evidence['desktop_context']['interactive_winsta0'] is False
    assert 'private-account' not in json.dumps(caught.value.evidence) and 'private-station' not in json.dumps(caught.value.evidence)


def test_failed_worker_keeps_bootstrap_partial_readback_and_original_close_diagnostics():
    original = dict(native_proof=dict(cases={'corrupt-cache': dict(ok=False, stage='close',
        reason='normal_close_failed', bootstrap=dict(ok=True, normal_closed=True, owned_children_reaped=True,
        real_bridge_readback=True, private_path='/private-account'), app_shell=True, bridge_ready=True,
        real_bridge_readback=True, normal_closed=False, owned_children_reaped=False, client_closed=True,
        close_phase='exit_code', close_message_return=1, close_wait_result=0,
        close_process_exit_available=True, close_process_exit_code=0xE0434352,
        cleanup_stage='cleanup', cleanup_reason='cleanup_failed', cleanup_error_type='OSError',
        cleanup_winerror=5, raw_exception='/private-account')}))
    result = medium.safe_failed_worker_evidence(original)
    failed = result['native_proof']['cases']['corrupt-cache']
    assert failed['bootstrap']['normal_closed'] and failed['bootstrap']['real_bridge_readback']
    assert failed['app_shell'] and failed['bridge_ready'] and failed['real_bridge_readback'] and failed['client_closed']
    assert not failed['normal_closed'] and not failed['owned_children_reaped']
    assert failed['close_phase'] == 'exit_code' and failed['close_process_exit_code'] == 0xE0434352
    assert failed['close_message_return'] == 1 and failed['close_wait_result'] == 0
    assert failed['cleanup_reason'] == 'cleanup_failed' and failed['cleanup_winerror'] == 5
    assert 'private-account' not in json.dumps(result)


def test_desktop_names_are_classified_hashed_and_borrowed_handles_not_closed():
    api = medium.WindowsAPI.__new__(medium.WindowsAPI)
    names = {10: 'private-noninteractive-station', 20: 'Default'}
    def information(handle, _kind, buffer, _size, returned):
        returned._obj.value = (len(names[handle]) + 1) * ctypes.sizeof(ctypes.c_wchar)
        if buffer is None: return False
        buffer.value = names[handle]; return True
    api.kernel = SimpleNamespace(GetCurrentThreadId=lambda: 99)
    api.user = SimpleNamespace(GetProcessWindowStation=lambda: 10, GetThreadDesktop=lambda _tid: 20,
                               GetUserObjectInformationW=information)
    context = api.desktop_context()
    assert not context['interactive_winsta0'] and context['default_desktop']
    assert 'private-noninteractive' not in json.dumps(context) and len(context['station_sha256']) == 64


def test_native_elevation_type_session_logon_metadata_do_not_relax_medium_checks():
    api = medium.WindowsAPI.__new__(medium.WindowsAPI)
    def info(_token, kind):
        if kind in (20, 18, 12):
            return ctypes.create_string_buffer(bytes(wintypes.DWORD({20: 0, 18: 2, 12: 1}[kind])))
        if kind == 10: return ctypes.create_string_buffer(b'abcdefgh' + b'ijklmnop')
        if kind == 25: return ctypes.create_string_buffer(bytes(medium.SID_ATTRIBUTES(1, 0x20)))
        if kind == 2:
            groups = ctypes.create_string_buffer(medium.TOKEN_GROUPS.groups.offset + ctypes.sizeof(medium.SID_ATTRIBUTES))
            wintypes.DWORD.from_buffer(groups).value = 1
            group = medium.SID_ATTRIBUTES.from_buffer(groups, medium.TOKEN_GROUPS.groups.offset)
            group.sid, group.attributes = 1, 0xC0000004
            return groups
        raise AssertionError(kind)
    api.info, api.sid = info, lambda _value: ctypes.c_void_p(2)
    api.kernel = SimpleNamespace(LocalFree=lambda _sid: None)
    api.security = SimpleNamespace(GetSidSubAuthorityCount=lambda _sid: (ctypes.c_ubyte * 1)(1),
        GetSidSubAuthority=lambda _sid, _n: (wintypes.DWORD * 1)(8192), EqualSid=lambda *_args: False)
    state = api.state(1)
    assert state['elevation_type'] == 2 and state['session_id'] == 1 and state['logon_sid_enabled']
    assert len(state['authentication_sha256']) == 64 and medium.require_medium(state) is state
    state['admin_enabled'] = True
    with pytest.raises(medium.MediumError): medium.require_medium(state)


def test_diagnostic_mode_is_distinct_and_cannot_supply_full_gate_proof(tmp_path, monkeypatch):
    monkeypatch.setattr(medium.sys, 'platform', 'linux')
    output = tmp_path / 'diagnostic.json'
    assert medium.main(['--bundle', str(tmp_path / 'bundle'), '--output', str(output),
                        '--diagnostic-only', '--diagnostic-version', '2.1.5']) == 2
    assert json.loads(output.read_text())['check'] == 'windows_medium_window_diagnostic'
    value = dict(ok=True, check='windows_medium_window_diagnostic', real_user_account=False)
    with pytest.raises(medium.MediumError): medium.validate_worker_result(value)
    command = medium.worker_command(tmp_path / 'bundle', output, diagnostic_version='2.1.5')
    assert command[-3:] == ['--diagnostic-only', '--diagnostic-version', '2.1.5']


@pytest.mark.parametrize('flags', [('--worker-desktop', 'interactive'), ('--diagnostic-version', '2.1.5')])
def test_diagnostic_options_cannot_change_full_gate(tmp_path, monkeypatch, flags):
    monkeypatch.setattr(medium.sys, 'platform', 'win32'); monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    output = tmp_path / 'result.json'
    assert medium.main(['--bundle', str(tmp_path / 'bundle'), '--output', str(output), *flags]) == 2
    assert json.loads(output.read_text())['code'] == 'invalid_diagnostic_input'


def test_startup_event_extraction_keeps_only_fixed_stage_code(tmp_path):
    directory = tmp_path / 'logs'; directory.mkdir()
    (directory / 'desktop.log').write_text('private-account ERROR frontend-startup stage=bootstrap code=timeout\n'
        'frontend-startup stage=bootstrap code=native_failure private-secret\n', encoding='utf-8')
    assert medium.startup_events(tmp_path) == [dict(stage='bootstrap', code='timeout')]


def test_diagnostic_rejects_wrong_binary_version_before_any_launch(tmp_path, monkeypatch):
    (tmp_path / medium.APPLICATION).write_bytes(b'synthetic executable')
    monkeypatch.setattr(medium, 'binary_version', lambda _application: '2.1.6')
    with pytest.raises(medium.MediumError, match='diagnostic_binary_version_mismatch'):
        medium.run_window_diagnostic(FakeAPI(), tmp_path, '2.1.5')


def test_worker_allows_only_controller_exact_typed_policy_fingerprint():
    fingerprint = medium.expected_debug_policy(3030)
    medium.check_worker_policy({'machine:' + medium.APPLICATION: fingerprint}, enabled=True, port=3030, fingerprint=fingerprint)
    for snapshot, port, expected in (({'machine:' + medium.APPLICATION: fingerprint}, 3030, 'a' * 64),
        ({'machine:' + medium.APPLICATION: fingerprint, 'machine:*': fingerprint}, 3030, fingerprint),
        ({'user:' + medium.APPLICATION: fingerprint}, 3030, fingerprint),
        ({'machine:' + medium.APPLICATION: fingerprint}, 3031, fingerprint)):
        with pytest.raises(medium.MediumError, match='unexpected_controller_policy'):
            medium.check_worker_policy(snapshot, enabled=True, port=port, fingerprint=expected)
    with pytest.raises(medium.MediumError, match='existing_debug_policy'):
        medium.check_worker_policy({'machine:' + medium.APPLICATION: fingerprint})
    with pytest.raises(medium.MediumError, match='invalid_diagnostic_input'):
        medium.run_medium_worker(None, diagnostic_ci_policy=True)


@pytest.mark.parametrize('prior', [False, True])
@pytest.mark.parametrize('worker_failure', [False, True])
def test_controller_policy_lease_shared_port_restores_original_after_worker_tree(tmp_path, monkeypatch, prior, worker_failure):
    from scripts import windows_ci_webview2_policy as policy
    api = FakeAPI(); api.medium_token = lambda: (3, 'restricted', dict(source_unchanged=True))
    api.process_state = lambda _process: token_state()
    original = {'machine:' + medium.APPLICATION: medium.expected_debug_policy(9000)} if prior else {}
    registry_state, events = original.copy(), []
    class Registry:
        def DeleteValue(self, _key, name):
            assert name == medium.APPLICATION; registry_state.clear(); events.append('restore')
        def SetValueEx(self, _key, name, _zero, kind, data):
            assert name == medium.APPLICATION and kind == 1 and data == '--remote-debugging-port=9000'
            registry_state.clear(); registry_state.update(original); events.append('restore')
        def CloseKey(self, _key): events.append('close-key')
    def install(application, env):
        assert application == tmp_path / 'bundle' / medium.APPLICATION
        assert env['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] == '--remote-debugging-port=3030'
        registry_state.clear(); registry_state['machine:' + medium.APPLICATION] = medium.expected_debug_policy(3030)
        return policy._PolicyLease(Registry(), 1, ('--remote-debugging-port=9000', 1) if prior else policy._MISSING)
    def worker(_api, _token, command, _env, _cwd):
        from pathlib import Path
        assert '--diagnostic-ci-policy' in command and command[command.index('--diagnostic-port') + 1] == '3030'
        assert command[command.index('--expected-policy-sha256') + 1] == medium.expected_debug_policy(3030)
        value = worker_result()
        value.update(check='windows_medium_policy_diagnostic', version='2.1.5', binary_version_matches=True,
            strict_window_seen=True, listener_owned=True, render_ready=True, normal_closed=True,
            owned_children_reaped=True, policy_absent=False, controller_policy_expected=True, exe_tokens=value['exe_tokens'][:2])
        if worker_failure: value.update(ok=False, stage='page', code='timeout')
        Path(command[command.index('--output') + 1]).write_text(json.dumps(value), encoding='utf-8')
        return SimpleNamespace(info=SimpleNamespace(process=10), wait=lambda: 2 if worker_failure else 0,
                               close=lambda: events.append('reap-worker'))
    monkeypatch.setattr(medium, 'WindowsAPI', lambda: api); monkeypatch.setattr(medium, 'OwnedMediumWorker', worker)
    monkeypatch.setattr(medium, 'policy_snapshot', lambda: registry_state.copy())
    monkeypatch.setattr(policy, 'install_ci_policy', install)
    monkeypatch.setattr(medium.normal, 'reserve_port', lambda: 3030)
    monkeypatch.setattr(medium.subprocess, 'run', lambda *_args, **_kwargs: None)
    if worker_failure:
        with pytest.raises(medium.MediumError, match='timeout') as caught:
            medium.controller(tmp_path / 'bundle', tmp_path, diagnostic_version='2.1.5', diagnostic_ci_policy=True)
        report = caught.value.evidence
    else:
        report = medium.controller(tmp_path / 'bundle', tmp_path, diagnostic_version='2.1.5', diagnostic_ci_policy=True)
    assert registry_state == original and events.index('reap-worker') < events.index('restore') < events.index('close-key')
    assert report['controller_policy_lease_restored'] and report['controller_policy_unchanged']
    assert report['leased_policy_unchanged'] and report['parent_security_unchanged'] and report['original_policy_noop']


def test_diagnostic_policy_option_never_changes_full_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(medium.sys, 'platform', 'win32'); monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    output = tmp_path / 'result.json'
    assert medium.main(['--bundle', str(tmp_path / 'bundle'), '--output', str(output), '--diagnostic-ci-policy']) == 2
    assert json.loads(output.read_text())['code'] == 'invalid_diagnostic_input'


def test_page_timeout_survives_temporary_cleanup_failure_with_fixed_winerror(tmp_path, monkeypatch):
    from scripts import windows_ci_webview2_policy as policy
    from pathlib import Path
    api = FakeAPI(); api.process_state = lambda _process: token_state()
    api.kernel.OpenProcess = lambda *_args: 10
    bundle = tmp_path / 'bundle'; bundle.mkdir(); (bundle / medium.APPLICATION).write_bytes(b'synthetic executable')
    index = bundle / 'index.html'; index.write_bytes(b'synthetic frontend')
    private = tmp_path / 'temporary'; private.mkdir(); closes = []
    class Temporary:
        def __init__(self, **_kwargs): pass
        def __enter__(self): return str(private)
        def __exit__(self, *_args):
            error = PermissionError('private path must stay hidden'); error.winerror = 32; raise error
    class Native:
        def __init__(self, *_args):
            self.info = SimpleNamespace(process=10, pid=100); self.ci_policy = policy._NoopLease()
            self.user = SimpleNamespace(GetWindowThreadProcessId=lambda _hwnd, target: setattr(target._obj, 'value', 100))
        def active_count(self): return 1
        def window(self): return 123
        def owns_listener(self, _port): return False
        def normal_close(self, _hwnd, deadline):
            import time
            assert deadline > time.monotonic(); closes.append(True)
        def cleanup(self): return True
    def remaining(_deadline, stage):
        if stage == 'page': raise medium.normal.GateError('page', 'timeout')
        return .01
    monkeypatch.setattr(medium, 'binary_version', lambda _application: '2.1.5')
    monkeypatch.setattr(medium.normal, 'frontend_snapshot', lambda _bundle: (index, {}))
    monkeypatch.setattr(medium.normal, 'OwnedWindowsProcess', Native)
    monkeypatch.setattr(medium, 'owned_window_snapshot', lambda _native: dict(owned=1, visible=1, winforms=1))
    monkeypatch.setattr(medium.normal, 'remaining', remaining)
    monkeypatch.setattr(medium.tempfile, 'TemporaryDirectory', Temporary)
    report = medium.run_window_diagnostic(api, bundle, '2.1.5', diagnostic_port=3030)
    assert (report['stage'], report['code']) == ('page', 'timeout')
    assert report['error_type'] == 'GateError' and report['cleanup_error_type'] == 'PermissionError' and report['cleanup_winerror'] == 32
    assert report['normal_closed'] and report['owned_children_reaped'] and closes and not report['temporary_directory_cleaned']
    assert 'private path' not in json.dumps(report)


def test_unknown_exception_names_and_messages_are_not_reported():
    class PrivateSecretException(Exception): pass
    error = PrivateSecretException('private account secret path'); error.winerror = 5
    assert medium.safe_error_info(error) == dict(error_type='Exception', winerror=5)


@pytest.mark.parametrize('mismatch', ['shape', 'identity', 'type', 'url'])
def test_failed_worker_preserves_only_fixed_target_info_states(mismatch):
    state = dict(target_info_initial_blank=True, target_info_mismatch=mismatch,
                 target_url='https://private.invalid/', target_id='private-target')
    value = dict(**state, native_proof=dict(cases={'corrupt-cache': state}))
    result = medium.safe_failed_worker_evidence(value)
    expected = dict(target_info_initial_blank=True, target_info_mismatch=mismatch)
    assert result == dict(**expected, native_proof=dict(cases={'corrupt-cache': expected}))
    assert 'private' not in json.dumps(result)


@pytest.mark.parametrize('blank,mismatch', [(1, 'https://private.invalid/'), ('true', True),
    (None, {'url': 'private'}), ([], 'private-target')])
def test_failed_worker_rejects_target_info_wrong_types_or_arbitrary_values(blank, mismatch):
    state = dict(target_info_initial_blank=blank, target_info_mismatch=mismatch)
    value = dict(**state, native_proof=dict(cases={'corrupt-cache': state}))
    assert medium.safe_failed_worker_evidence(value) == dict(native_proof=dict(cases={'corrupt-cache': {}}))


def test_control_words_report_only_fixed_booleans():
    assert medium.fixed_control_flags('正在检查本地界面，界面启动失败；private-user-path') == dict(loading_text=True, failure_text=True)
    assert 'private-user' not in json.dumps(medium.fixed_control_flags('private-user-path'))


def test_strict_main_window_broker_children_are_counted_without_reading_unowned_text(monkeypatch):
    import time
    monkeypatch.setattr(medium.ctypes, 'WINFUNCTYPE', lambda *_args: lambda function: function, raising=False)
    def enumerate_children(_hwnd, callback, _data): return callback(123, 0)
    def kind(_hwnd, buffer, _size): buffer.value = 'Chrome_RenderWidgetHostHWND'; return 1
    def forbidden(*_args): raise AssertionError('Job外子控件正文不应读取')
    native = SimpleNamespace(_process_identity=lambda _pid: None,
        user=SimpleNamespace(EnumChildWindows=enumerate_children, GetClassNameW=kind,
            GetWindowThreadProcessId=lambda _hwnd, output: setattr(output._obj, 'value', 456), SendMessageTimeoutW=forbidden))
    result = medium.control_snapshot(native, 99, time.monotonic() + 1)
    assert result['children'] == result['unowned_children'] == result['chrome_children'] == 1
    assert result['text_observed'] == 0 and result['complete']


@pytest.mark.parametrize('port,failed', [(3030, False), (30301, False), (3030, True)])
def test_job_browser_command_line_reports_only_exact_flag_and_closes_handle(monkeypatch, port, failed):
    from pathlib import Path
    closed = []
    def job(_job, _kind, buffer, _size, _unused):
        ctypes.c_uint32.from_buffer(buffer).value = 1
        ctypes.c_uint32.from_buffer(buffer, 4).value = 1
        ctypes.c_size_t.from_buffer(buffer, 8).value = 123
        return True
    def member(_process, _job, target): target._obj.value = True; return True
    native = SimpleNamespace(job=9, _process_identity=lambda _pid: Path('msedgewebview2.exe'),
        kernel=SimpleNamespace(QueryInformationJobObject=job, OpenProcess=lambda *_args: 10,
                               IsProcessInJob=member, CloseHandle=lambda handle: closed.append(handle) or True))
    class UnicodeString(ctypes.Structure):
        _fields_ = [('length', ctypes.c_uint16), ('maximum', ctypes.c_uint16), ('buffer', ctypes.c_void_p)]
    command = ('msedgewebview2.exe --remote-debugging-port=' + str(port) + ' private-user-path').encode('utf-16-le')
    class Query:
        def __call__(self, _handle, kind, buffer, _size, length):
            assert kind == 60
            length._obj.value = ctypes.sizeof(UnicodeString) + len(command)
            if buffer is None: return -1073741820
            if failed: return -1073741790
            address = ctypes.addressof(buffer) + ctypes.sizeof(UnicodeString)
            value = UnicodeString(len(command), len(command), address)
            ctypes.memmove(buffer, ctypes.byref(value), ctypes.sizeof(value))
            ctypes.memmove(address, command, len(command)); return 0
    monkeypatch.setattr(medium.ctypes, 'WinDLL', lambda *_args, **_kwargs: SimpleNamespace(NtQueryInformationProcess=Query()), raising=False)
    import time
    result = medium.browser_process_snapshot(native, 3030, time.monotonic() + 2)
    assert result['available'] and result['browser_processes'] == 1 and closed == [10]
    assert result['command_lines_readable'] == (0 if failed else 1)
    assert result['debug_flag_processes'] == int(port == 3030 and not failed)
    assert result['query_failures'] == int(failed) and 'private-user' not in json.dumps(result)


@pytest.mark.parametrize('profile,path,local,roaming,under', [
    (r'C:\隔离 用户\home', r'c:\隔离 用户\HOME\AppData\Local', True, False, True),
    (r'C:\隔离 用户\home', r'C:\隔离 用户\home\AppData\Roaming' + '\\', False, True, True),
    (r'C:\隔离 用户\home', r'C:\隔离 用户\home\AppData\Local\Temp', False, False, True),
    (r'C:\隔离 用户\home', r'C:\隔离 用户\home', False, False, True),
    (r'C:\隔离 用户\home', r'C:\隔离 用户\home-other\AppData\Local', False, False, False),
    (r'C:\隔离 用户\home', r'D:\隔离 用户\home\AppData\Local', False, False, False),
    (r'C:\隔离 用户\home', r'C:\隔离 用户\home\..\outside', False, False, False),
    (r'C:\隔离 用户\home', r'\\?\C:\隔离 用户\home\AppData\Local', True, False, True),
    (r'\\?\UNC\server\share\home', r'\\server\share\home\AppData\Roaming', False, True, True),
    (r'\\server\share\home', r'\\server\other\home\AppData\Local', False, False, False),
    (None, r'C:\home\AppData\Local', False, False, False),
    ('', r'C:\home\AppData\Local', False, False, False),
    (r'\home', r'C:\home\AppData\Local', False, False, False),
    (r'C:home', r'C:\home\AppData\Local', False, False, False),
    (r'C:\home', r'\home\AppData\Local', False, False, False),
])
def test_known_folder_path_flags_use_windows_lexical_boundaries(monkeypatch, profile, path, local, roaming, under):
    if profile is None:
        monkeypatch.delenv('USERPROFILE', raising=False)
    else:
        monkeypatch.setenv('USERPROFILE', profile)
    assert medium.known_folder_path_flags(path) == dict(equals_userprofile_local=local,
        equals_userprofile_roaming=roaming, under_isolated_userprofile=under)


def test_native_known_folders_only_probe_open_existing_and_free_paths(monkeypatch):
    freed, closed, calls = [], [], []
    monkeypatch.setenv('USERPROFILE', r'C:\隔离 用户\home')
    def folder(_guid, flags, token, output):
        assert flags == 0x4000 and token is None
        output._obj.value = r'C:\隔离 用户\home\AppData\Local'; return 0
    def create(path, rights, share, _security, disposition, flags, _template):
        calls.append((rights, share, disposition, flags))
        return 10 if rights == 1 else ctypes.c_void_p(-1).value
    shell = SimpleNamespace(SHGetKnownFolderPath=folder)
    ole = SimpleNamespace(CoTaskMemFree=lambda pointer: freed.append(pointer.value))
    kernel = SimpleNamespace(CreateFileW=create, CloseHandle=lambda handle: closed.append(handle) or True)
    monkeypatch.setattr(medium.ctypes, 'WinDLL', lambda name, **_kwargs: {'shell32': shell, 'ole32': ole, 'kernel32': kernel}[name], raising=False)
    monkeypatch.setattr(medium.ctypes, 'get_last_error', lambda: 5, raising=False)
    result = medium.native_known_folder_probes()
    assert len(freed) == 2 and closed == [10, 10]
    assert calls == [(1, 7, 3, 0x02000000), (2, 7, 3, 0x02000000)] * 2
    assert all(item['resolved'] and item['list_directory_ok'] and not item['add_file_access_ok'] for item in result.values())
    assert all(item['add_file_access_ok_winerror'] == 5 for item in result.values())
    assert all(item['equals_userprofile_local'] and item['under_isolated_userprofile']
               and not item['equals_userprofile_roaming'] for item in result.values())
    assert '隔离 用户' not in json.dumps(result, ensure_ascii=False)


def test_native_known_folders_resolution_failure_keeps_false_path_flags_and_frees(monkeypatch):
    freed = []
    shell = SimpleNamespace(SHGetKnownFolderPath=lambda *_args: -2147024893)
    ole = SimpleNamespace(CoTaskMemFree=lambda pointer: freed.append(pointer.value))
    kernel = SimpleNamespace(CreateFileW=lambda *_args: pytest.fail('解析失败不得打开目录'),
                             CloseHandle=lambda *_args: pytest.fail('解析失败没有目录句柄'))
    monkeypatch.setattr(medium.ctypes, 'WinDLL', lambda name, **_kwargs:
        {'shell32': shell, 'ole32': ole, 'kernel32': kernel}[name], raising=False)
    result = medium.native_known_folder_probes()
    assert freed == []
    assert all(not item['resolved'] and item['resolve_hresult'] == -2147024893
               and not item['equals_userprofile_local'] and not item['equals_userprofile_roaming']
               and not item['under_isolated_userprofile'] for item in result.values())


def test_runtime_evidence_preserves_counts_and_filters_original_text():
    value = dict(runtime_snapshots=[dict(elapsed_ms=100, browser=dict(available=True, browser_processes=0,
        command_line='private-account-command'), controls=dict(chrome_children=0, loading_text=True,
        raw_text='private-account-control'), ipv6=dict(table_available=True, owned_webview_listeners=1))],
        native_known_folder_probes=dict(profile=dict(resolved=True, add_file_access_ok=False, add_file_access_ok_winerror=5,
                                                   equals_userprofile_local=True, equals_userprofile_roaming=False,
                                                   under_isolated_userprofile=True,
                                                   original_path='/private-account')))
    result = medium.safe_failed_worker_evidence(value)
    assert result['runtime_snapshots'][0]['ipv6']['owned_webview_listeners'] == 1
    assert result['native_known_folder_probes']['profile']['add_file_access_ok_winerror'] == 5
    assert result['native_known_folder_probes']['profile']['equals_userprofile_local'] is True
    assert result['native_known_folder_probes']['profile']['equals_userprofile_roaming'] is False
    assert result['native_known_folder_probes']['profile']['under_isolated_userprofile'] is True
    assert 'private-account' not in json.dumps(result)


def test_original_close_message_failure_observed_without_overwriting_page_timeout(tmp_path, monkeypatch):
    from scripts import windows_ci_webview2_policy as policy
    api = FakeAPI(); api.process_state = lambda _process: token_state(); api.kernel.OpenProcess = lambda *_args: 10
    bundle = tmp_path / 'bundle'; bundle.mkdir(); (bundle / medium.APPLICATION).write_bytes(b'synthetic executable')
    index = bundle / 'index.html'; index.write_bytes(b'synthetic frontend')
    class Native(medium.normal.OwnedWindowsProcess):
        def __init__(self, *_args):
            self.info = SimpleNamespace(process=10, pid=100); self.ci_policy = policy._NoopLease()
            self.user = SimpleNamespace(GetWindowThreadProcessId=lambda _hwnd, target: setattr(target._obj, 'value', 100),
                SendMessageTimeoutW=lambda *_args: False)
            self.kernel = SimpleNamespace(GetExitCodeProcess=lambda _handle, value: setattr(value._obj, 'value', 259) or True)
        def active_count(self): return 1
        def window(self): return 123
        def cleanup(self): return True
    def remaining(_deadline, stage, _cap=3):
        if stage == 'page': raise medium.normal.GateError('page', 'timeout')
        return 2
    monkeypatch.setattr(medium, 'native_known_folder_probes', lambda: {})
    monkeypatch.setattr(medium, 'binary_version', lambda _application: '2.1.5')
    monkeypatch.setattr(medium.normal, 'frontend_snapshot', lambda _bundle: (index, {}))
    monkeypatch.setattr(medium.normal, 'OwnedWindowsProcess', Native)
    monkeypatch.setattr(medium, 'owned_window_snapshot', lambda _native: dict(owned=1, visible=1, winforms=1))
    monkeypatch.setattr(medium.normal, 'remaining', remaining)
    monkeypatch.setattr(medium.ctypes, 'get_last_error', lambda: 1460, raising=False)
    report = medium.run_window_diagnostic(api, bundle, '2.1.5', diagnostic_port=3030)
    assert (report['stage'], report['code']) == ('page', 'timeout')
    assert report['close_stage'] == 'close' and report['close_code'] == 'normal_close_failed'
    assert report['close_message_observed'] and report['close_message_sent'] is False
    assert report['close_message_winerror'] == 1460 and report['close_remaining_ms'] > 0
    assert report['close_process_exit_code'] == 259 and report['owned_children_reaped']
