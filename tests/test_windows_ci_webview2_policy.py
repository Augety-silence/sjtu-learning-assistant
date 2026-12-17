"""CI 注册表策略租约的平台限制、精确写入、恢复和资源回收回归。"""
import ctypes
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/windows_ci_webview2_policy.py'
spec = importlib.util.spec_from_file_location('windows_ci_webview2_policy_subject', SCRIPT)
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)
APP = r'C:\synthetic\SJTU Learning Assistant.exe'
ENV = {'WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS': '--remote-debugging-port=49123'}


class Registry:
    HKEY_LOCAL_MACHINE = 900
    KEY_QUERY_VALUE, KEY_SET_VALUE, KEY_WOW64_64KEY, REG_SZ = 1, 2, 256, 1

    def __init__(self, previous=None, *, fault=None):
        self.values = {'another-application.exe': ('synthetic-untouched', 3)}
        if previous is not None:
            self.values[policy.APPLICATION_NAME] = previous
        self.fault, self.calls, self.key, self.queries, self.writes = fault, [], object(), 0, 0

    def CreateKeyEx(self, hive, path, reserved, access):
        self.calls.append(('create', hive, path, reserved, access))
        if self.fault == 'create':
            raise PermissionError('synthetic-private-registry-detail')
        return self.key

    def QueryValueEx(self, key, name):
        assert key is self.key and name == policy.APPLICATION_NAME
        self.queries += 1
        self.calls.append(('query',))
        if self.fault == 'query' and self.queries == 1:
            raise PermissionError('synthetic-private-query-detail')
        if self.fault == 'verify' and self.queries == 2:
            return 'synthetic-mismatch-secret', 7
        if name not in self.values:
            raise FileNotFoundError()
        return self.values[name]

    def SetValueEx(self, key, name, reserved, kind, value):
        assert key is self.key and name == policy.APPLICATION_NAME and reserved == 0
        self.writes += 1
        self.calls.append(('set', kind, value))
        if self.fault == 'restore' and self.writes > 1:
            raise PermissionError('synthetic-private-restore-detail')
        self.values[name] = (value, kind)
        if self.fault == 'partial_write' and self.writes == 1:
            raise OSError('synthetic-private-write-detail')

    def DeleteValue(self, key, name):
        assert key is self.key and name == policy.APPLICATION_NAME
        self.calls.append(('delete',))
        if self.fault == 'delete':
            raise PermissionError('synthetic-private-delete-detail')
        if name not in self.values:
            raise FileNotFoundError()
        del self.values[name]

    def CloseKey(self, key):
        assert key is self.key
        self.calls.append(('close',))
        if self.fault == 'close':
            raise OSError('synthetic-private-close-detail')


@pytest.fixture
def ci(monkeypatch):
    monkeypatch.setattr(policy.sys, 'platform', 'win32')
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')


@pytest.mark.parametrize('platform, parent_ci', [('linux', 'true'), ('darwin', 'true'), ('win32', None), ('win32', 'false'), ('win32', 'True')])
def test_guard_uses_parent_environment_and_never_checks_token_or_registry(monkeypatch, platform, parent_ci):
    monkeypatch.setattr(policy.sys, 'platform', platform)
    if parent_ci is None:
        monkeypatch.delenv('GITHUB_ACTIONS', raising=False)
    else:
        monkeypatch.setenv('GITHUB_ACTIONS', parent_ci)
    registry = Registry()
    def forbidden():
        raise AssertionError('不应读取令牌')
    lease = policy.install_ci_policy(APP, {**ENV, 'GITHUB_ACTIONS': 'true'}, winreg=registry, elevation_provider=forbidden)
    lease.close()
    lease.close()
    assert registry.calls == []


def test_non_elevated_ci_is_noop_and_does_not_write_registry(ci):
    registry = Registry()
    lease = policy.install_ci_policy(APP, ENV, winreg=registry, elevation_provider=lambda: False)
    lease.close()
    lease.close()
    assert registry.calls == []


@pytest.mark.parametrize('application', [r'C:\synthetic\other.exe', '*', 'sjtu learning assistant.exe', 'SJTU Learning Assistant.exe.extra'])
def test_only_exact_application_basename_is_accepted(ci, application):
    registry = Registry()
    with pytest.raises(policy.PolicyError, match='ci_webview2_policy_invalid_input'):
        policy.install_ci_policy(application, ENV, winreg=registry, elevation_provider=lambda: True)
    assert registry.calls == []


@pytest.mark.parametrize('arguments', [None, '', '--remote-debugging-port=0', '--remote-debugging-port=65536',
    '--remote-debugging-port=001', '--remote-debugging-port=-1', '--remote-debugging-port=1 --no-sandbox',
    '--remote-debugging-port=1\n', '--remote-debugging-port=1 ', '--remote-debugging-port=１', 49123])
def test_only_canonical_single_port_argument_is_accepted(ci, arguments):
    registry = Registry()
    with pytest.raises(policy.PolicyError, match='ci_webview2_policy_invalid_input'):
        policy.install_ci_policy(APP, {'WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS': arguments}, winreg=registry, elevation_provider=lambda: True)
    assert registry.calls == []


@pytest.mark.parametrize('port', [1, 49123, 65535])
@pytest.mark.parametrize('previous', [None, ('synthetic-original-string', 1), (b'\0synthetic-original-binary', 3)])
def test_exact_hklm_value_and_type_are_restored_and_close_is_idempotent(ci, port, previous, capsys):
    registry = Registry(previous)
    initial = registry.values.copy()
    argument = f'--remote-debugging-port={port}'
    lease = policy.install_ci_policy(APP, {'WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS': argument}, winreg=registry, elevation_provider=lambda: True)
    assert registry.calls[0] == ('create', registry.HKEY_LOCAL_MACHINE, policy.POLICY_KEY, 0,
                                 registry.KEY_QUERY_VALUE | registry.KEY_SET_VALUE | registry.KEY_WOW64_64KEY)
    assert registry.values[policy.APPLICATION_NAME] == (argument, registry.REG_SZ)
    assert ('close',) not in registry.calls
    assert argument not in repr(lease) and 'original' not in repr(lease)
    lease.close()
    calls = registry.calls.copy()
    lease.close()
    assert registry.calls == calls and registry.values == initial
    assert registry.calls.count(('close',)) == 1
    assert capsys.readouterr().out == '' and capsys.readouterr().err == ''


@pytest.mark.parametrize('fault', ['create', 'query', 'partial_write', 'verify'])
@pytest.mark.parametrize('previous', [None, ('synthetic-original-private', 7)])
def test_install_failure_rolls_back_partial_write_and_closes_all_acquired_handles(ci, fault, previous):
    registry = Registry(previous, fault=fault)
    initial = registry.values.copy()
    with pytest.raises(policy.PolicyError) as caught:
        policy.install_ci_policy(APP, ENV, winreg=registry, elevation_provider=lambda: True)
    assert str(caught.value) == 'ci_webview2_policy_install_failed'
    assert registry.values == initial
    assert registry.calls.count(('close',)) == (0 if fault == 'create' else 1)
    assert 'private' not in str(caught.value)


@pytest.mark.parametrize('fault,previous,reason', [
    ('restore', ('synthetic-original-private', 7), 'ci_webview2_policy_restore_failed'),
    ('delete', None, 'ci_webview2_policy_restore_failed'),
    ('close', None, 'ci_webview2_policy_close_failed'),
])
def test_restore_or_close_failure_is_closed_once_and_remains_fail_closed(ci, fault, previous, reason):
    registry = Registry(previous, fault=fault)
    lease = policy.install_ci_policy(APP, ENV, winreg=registry, elevation_provider=lambda: True)
    with pytest.raises(policy.PolicyError, match=reason):
        lease.close()
    calls = registry.calls.copy()
    with pytest.raises(policy.PolicyError, match=reason):
        lease.close()
    assert registry.calls == calls and registry.calls.count(('close',)) == 1


def test_rollback_failure_still_closes_handle_and_never_returns_lease(ci):
    registry = Registry(('synthetic-original-private', 7), fault='partial_write')
    original_set = registry.SetValueEx
    def fail_restore(*args):
        if registry.writes:
            raise PermissionError('synthetic-private-rollback-detail')
        original_set(*args)
    registry.SetValueEx = fail_restore
    with pytest.raises(policy.PolicyError, match='ci_webview2_policy_rollback_failed'):
        policy.install_ci_policy(APP, ENV, winreg=registry, elevation_provider=lambda: True)
    assert registry.calls.count(('close',)) == 1


@pytest.mark.parametrize('result', [None, 1, 'true'])
def test_unconfirmed_elevation_never_writes(ci, result):
    registry = Registry()
    with pytest.raises(policy.PolicyError, match='ci_webview2_elevation_unconfirmed'):
        policy.install_ci_policy(APP, ENV, winreg=registry, elevation_provider=lambda: result)
    assert registry.calls == []


def test_elevation_exception_does_not_disclose_token_or_path(ci):
    registry = Registry()
    def fail():
        raise OSError('synthetic-private-token-and-path')
    with pytest.raises(policy.PolicyError) as caught:
        policy.install_ci_policy(APP, ENV, winreg=registry, elevation_provider=fail)
    assert str(caught.value) == 'ci_webview2_elevation_unconfirmed' and registry.calls == []


class Function:
    def __init__(self, function):
        self.function = function
    def __call__(self, *args):
        return self.function(*args)


@pytest.mark.parametrize('fault', [None, 'not_elevated', 'open', 'query', 'length', 'value', 'close'])
def test_token_elevation_queries_actual_information_class_and_closes_token(fault):
    calls, closed = [], []
    class Kernel:
        GetCurrentProcess = Function(lambda: 100)
        CloseHandle = Function(lambda token: closed.append(token.value) or fault != 'close')
    class Advapi:
        def open(self, process, access, token):
            calls.append(('open', process, access))
            if fault == 'open':
                return False
            token._obj.value = 23451
            return True
        def query(self, token, information_class, result, size, returned):
            calls.append(('query', token.value, information_class, size))
            result._obj.value = 0 if fault == 'not_elevated' else 2 if fault == 'value' else 1
            returned._obj.value = size + 1 if fault == 'length' else size
            return fault != 'query'
    advapi = Advapi()
    advapi.OpenProcessToken = Function(advapi.open)
    advapi.GetTokenInformation = Function(advapi.query)
    if fault in (None, 'not_elevated'):
        assert policy.token_elevated(kernel=Kernel(), advapi=advapi) is (fault is None)
    else:
        with pytest.raises(policy.PolicyError) as caught:
            policy.token_elevated(kernel=Kernel(), advapi=advapi)
        assert str(caught.value) in ('ci_webview2_elevation_unconfirmed', 'ci_webview2_token_close_failed')
    assert calls[0] == ('open', 100, 0x8)
    if fault != 'open':
        assert calls[1][2:] == (20, ctypes.sizeof(policy.wintypes.DWORD)) and closed == [23451]
    else:
        assert closed == []
