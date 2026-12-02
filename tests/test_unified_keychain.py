"""合成凭据验证单次读取、拒绝不循环、迁移、并发保存与权限边界。"""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import json
import pytest

from sjtu_learning_assistant.unified_keychain import (
    ACCOUNT, SERVICE, LEGACY_SERVICES, MCP_SERVICE, SCHOOL_MODEL_SERVICE, UnifiedKeychain,
    UnifiedKeychainError, credential_id, empty_document,
)


class FakeNative:
    def __init__(self):
        self.values = {}
        self.gets = []
        self.scans = []
        self.allow_interaction = True
        self.failure = None
        self.write_failure = None
        self.denied_services = set()
        names = ('kSecClass', 'kSecClassGenericPassword', 'kSecAttrService', 'kSecAttrAccount',
                 'kSecReturnData', 'kSecReturnAttributes', 'kSecMatchLimit', 'kSecMatchLimitAll',
                 'kSecUseAuthenticationUI', 'kSecUseAuthenticationUIFail', 'kSecValueData')
        self.security = SimpleNamespace(**{name: name for name in names}, SecItemCopyMatching=self.scan)

    def get_password(self, service, account):
        self.gets.append((service, account, self.allow_interaction))
        if self.failure and service == SERVICE:
            raise self.failure
        if service in self.denied_services:
            raise RuntimeError('denied')
        return self.values.get((service, account))

    def set_password(self, service, account, value):
        if self.write_failure:
            raise self.write_failure
        self.values[(service, account)] = value

    def scan(self, query, unused):
        self.scans.append(query)
        if query.get('kSecReturnData'):
            return -50, None
        service = query['kSecAttrService']
        if service in self.denied_services:
            return -128, None
        rows = [{'kSecAttrAccount': account, 'kSecValueData': value.encode()}
                for (identity, account), value in self.values.items() if identity == service]
        return (0, rows) if rows else (-25300, None)


def populated():
    native = FakeNative()
    doc = empty_document()
    for index, service in enumerate(LEGACY_SERVICES):
        account = f'account-{index}'
        doc['entries'][credential_id(service, account)] = dict(service=service, account=account, value=f'synthetic-{index}')
    native.values[(SERVICE, ACCOUNT)] = json.dumps(doc)
    return native


def test_all_connections_share_one_read_in_concurrent_session():
    native = populated()
    store = UnifiedKeychain(native)
    def read(index):
        return store.get_password(LEGACY_SERVICES[index % 6], f'account-{index % 6}')
    with ThreadPoolExecutor(max_workers=12) as pool:
        assert all(value.startswith('synthetic-') for value in pool.map(read, range(60)))
    assert native.gets == [(SERVICE, ACCOUNT, False)]


def test_cancel_is_cached_and_status_never_prompts_until_explicit_retry():
    native = populated();store = UnifiedKeychain(native)
    native.failure = RuntimeError('secret-that-must-not-leak')
    for unused in range(10):
        with pytest.raises(UnifiedKeychainError) as error:
            store.get_password(LEGACY_SERVICES[0], 'account-0')
        assert 'secret-that-must-not-leak' not in str(error.value)
        assert store.exists(LEGACY_SERVICES[0], 'account-0') is None
    assert len(native.gets) == 1 and store.status()['state'] == 'locked'
    native.failure = None
    assert store.initialize(retry=True)['state'] == 'ready'


def test_migration_is_allowlisted_noninteractive_preserves_originals_and_multiple_accounts():
    native = FakeNative()
    originals = {(LEGACY_SERVICES[1], 'first'): 'synthetic-a', (LEGACY_SERVICES[1], 'second'): 'synthetic-b',
                 ('Unrelated App', 'private'): 'unrelated'}
    native.values.update(originals)
    store = UnifiedKeychain(native)
    assert store.initialize()['state'] == 'ready'
    assert all(query['kSecUseAuthenticationUI'] == 'kSecUseAuthenticationUIFail' for query in native.scans)
    assert set(query['kSecAttrService'] for query in native.scans) == set(LEGACY_SERVICES)
    assert store.get_password(LEGACY_SERVICES[1], 'first') == 'synthetic-a'
    assert store.get_password(LEGACY_SERVICES[1], 'second') == 'synthetic-b'
    assert all(native.values[location] == value for location, value in originals.items())
    next_session = UnifiedKeychain(native)
    scans = len(native.scans)
    assert next_session.initialize()['state'] == 'ready' and len(native.scans) == scans


def test_delete_tombstone_prevents_legacy_secret_resurrection_after_restart():
    native = FakeNative();service = LEGACY_SERVICES[0]
    native.values[(service, 'legacy')] = 'synthetic'
    store = UnifiedKeychain(native);store.initialize()
    store.delete_password(service, 'legacy')
    again = UnifiedKeychain(native);again.initialize(migrate_interactively=True)
    assert again.get_password(service, 'legacy') is None
    assert native.values[(service, 'legacy')] == 'synthetic'


def test_multiple_process_stores_merge_latest_write_and_failure_preserves_good_value(tmp_path):
    pytest.importorskip('fcntl', reason='统一钥匙串文件锁仅用于 macOS；Windows 使用系统凭据后端')
    native = FakeNative()
    first = UnifiedKeychain(native, tmp_path/'lock');second = UnifiedKeychain(native, tmp_path/'lock')
    first.get_password(MCP_SERVICE, 'a');second.get_password(MCP_SERVICE, 'b')
    first.set_password(MCP_SERVICE, 'a', 'synthetic-a')
    second.set_password(MCP_SERVICE, 'b', 'synthetic-b')
    fresh = UnifiedKeychain(native)
    assert fresh.get_password(MCP_SERVICE, 'a') == 'synthetic-a'
    assert fresh.get_password(MCP_SERVICE, 'b') == 'synthetic-b'
    native.write_failure = RuntimeError('unsafe-provider-detail')
    with pytest.raises(UnifiedKeychainError) as error:
        first.set_password(MCP_SERVICE, 'a', 'replacement')
    assert 'unsafe-provider-detail' not in str(error.value)
    native.write_failure = None
    assert UnifiedKeychain(native).get_password(MCP_SERVICE, 'a') == 'synthetic-a'


def test_windows_uses_system_store_without_constructing_mac_keychain(monkeypatch):
    from sjtu_learning_assistant import unified_keychain
    monkeypatch.setattr(unified_keychain.sys, 'platform', 'win32')
    def forbid_mac_backend():
        raise AssertionError('Windows 不应访问 macOS 钥匙串')
    monkeypatch.setattr(unified_keychain, 'unified_backend', forbid_mac_backend)
    fallback = object()
    assert unified_keychain.platform_keyring(fallback) is fallback
    assert unified_keychain.unified_status()['state'] == 'platform_store'


def test_explicit_migration_stops_at_first_denial_instead_of_stacking_dialogs():
    native = FakeNative();native.denied_services.add(LEGACY_SERVICES[0])
    store = UnifiedKeychain(native)
    assert store.initialize(migrate_interactively=True)['state'] == 'migration_required'
    assert len(native.scans) == 1 and 'kSecUseAuthenticationUI' not in native.scans[0]


def test_corrupt_vault_not_overwritten_and_no_secret_in_status():
    native = FakeNative();native.values[(SERVICE, ACCOUNT)] = 'secret-invalid-json'
    store = UnifiedKeychain(native)
    assert store.initialize()['state'] == 'locked'
    assert native.values[(SERVICE, ACCOUNT)] == 'secret-invalid-json'
    assert 'secret-invalid-json' not in json.dumps(store.status())


def test_mcp_config_keeps_tools_and_permissions_hides_credentials_and_restores_for_call(tmp_path, monkeypatch):
    from sjtu_learning_assistant import unified_keychain
    from sjtu_learning_assistant.external_mcp import ExternalMCP
    native = FakeNative();store = UnifiedKeychain(native)
    monkeypatch.setattr(unified_keychain, 'enabled', lambda: True)
    monkeypatch.setattr(unified_keychain, 'unified_backend', lambda: store)
    path = tmp_path/'mcp.json'
    row = {'config': {'type': 'stdio', 'command': 'npx', 'args': ['tavily-mcp'],
                      'env': {'TAVILY_API_KEY': 'synthetic-tavily'}, 'headers': {'Authorization': 'synthetic-header'}},
           'enabled': True, 'permission': 'all', 'tools': [{'name': 'tavily_search', 'enabled': True}]}
    path.write_text(json.dumps({'tavily': row}))
    manager = ExternalMCP(path);manager.migrate_credentials()
    assert 'synthetic-tavily' not in path.read_text() and 'synthetic-header' not in path.read_text()
    loaded = manager.load()['tavily']
    assert loaded['enabled'] and loaded['tools'] == row['tools'] and loaded['permission'] == 'all'
    restored = manager._request_config(loaded['config'])
    assert restored['env']['TAVILY_API_KEY'] == 'synthetic-tavily'
    assert restored['headers']['Authorization'] == 'synthetic-header'
    assert 'synthetic' not in json.dumps(manager.list())


def test_packaged_probe_still_executes_checks_with_python_optimization(tmp_path):
    import os
    import subprocess
    import sys
    report = tmp_path/'optimized-smoke.json'
    script = '''
import sys, json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
class Native:
 def __init__(self,allow_interaction=True):self.values={};self.allow_interaction=allow_interaction
 def get_password(self,s,a):return self.values.get((s,a))
 def set_password(self,s,a,v):self.values[(s,a)]=v
 def delete_password(self,s,a):self.values.pop((s,a),None)
sys.modules['Security']=SimpleNamespace(SecKeychainSetUserInteractionAllowed=lambda value:None)
with patch('sjtu_learning_assistant.native_asr_keychain.NativeASRKeychain',Native):
 from sjtu_learning_assistant.unified_keychain_self_test import run
 result=run(Path(sys.argv[1]))
 if result:raise RuntimeError('optimized smoke failed')
'''
    environment = {**os.environ, 'PYTHON_KEYRING_BACKEND': 'keyring.backends.fail.Keyring'}
    subprocess.run([sys.executable, '-O', '-c', script, str(report)], env=environment, check=True, capture_output=True)
    result = json.loads(report.read_text())
    assert result['ok'] and result['native_reads_for_60_accesses'] == 1


def test_local_web_prototype_defers_system_queries_until_explicit_authorization(tmp_path):
    (tmp_path/'campus-web-local-test.json').write_text(json.dumps({'session_cache':'local_test','web_access':'full'}))
    native=populated();store=UnifiedKeychain(native,lock_path=tmp_path/'unified-credentials.lock')
    with pytest.raises(UnifiedKeychainError):store.get_password(LEGACY_SERVICES[0],'account-0')
    assert native.gets==[] and native.scans==[]
    assert store.initialize(retry=True,interactive=True)['state']=='ready'
    assert store.get_password(LEGACY_SERVICES[0],'account-0') is not None
    assert len([row for row in native.gets if row[0]==SERVICE and row[2] is True])==1


def test_school_key_survives_restart_without_changing_legacy_connections(tmp_path):
    from sjtu_learning_assistant.school_model_api import KEY_ACCOUNT
    native = populated()
    original = dict(native.values)
    store = UnifiedKeychain(native, tmp_path/'lock')
    store.initialize()
    store.set_password(SCHOOL_MODEL_SERVICE, KEY_ACCOUNT, 'synthetic-school')
    fresh = UnifiedKeychain(native, tmp_path/'lock')
    assert fresh.get_password(SCHOOL_MODEL_SERVICE, KEY_ACCOUNT) == 'synthetic-school'
    for index, service in enumerate(LEGACY_SERVICES):
        assert fresh.get_password(service, f'account-{index}') == f'synthetic-{index}'
    assert SCHOOL_MODEL_SERVICE not in LEGACY_SERVICES
    assert SCHOOL_MODEL_SERVICE not in {query['kSecAttrService'] for query in native.scans}
    assert all(native.values[k] == v for k, v in original.items() if k != (SERVICE, ACCOUNT))


def test_school_import_initializes_once_in_local_prototype_and_does_not_repeat(tmp_path, monkeypatch):
    from sjtu_learning_assistant import school_model_api
    (tmp_path/'campus-web-local-test.json').write_text(json.dumps({'session_cache':'local_test','web_access':'full'}))
    native = populated()
    store = UnifiedKeychain(native, tmp_path/'unified-credentials.lock')
    monkeypatch.setattr(school_model_api, 'load_keyring_module', lambda: store)
    school_model_api.save_school_key('synthetic-school')
    school_model_api.save_school_key('synthetic-school-rotated')
    assert store.get_password(SCHOOL_MODEL_SERVICE, school_model_api.KEY_ACCOUNT) == 'synthetic-school-rotated'
    assert len([row for row in native.gets if row[0] == SERVICE and row[2] is True]) == 1


def test_school_import_denial_preserves_existing_vault_and_hides_provider_error(tmp_path, monkeypatch):
    from sjtu_learning_assistant import school_model_api
    native = populated()
    original = dict(native.values)
    native.failure = RuntimeError('synthetic-private-provider-detail')
    store = UnifiedKeychain(native, tmp_path/'lock')
    monkeypatch.setattr(school_model_api, 'load_keyring_module', lambda: store)
    with pytest.raises(school_model_api.SchoolModelError) as error:
        school_model_api.save_school_key('synthetic-school')
    assert 'synthetic' not in str(error.value)
    assert native.values == original
