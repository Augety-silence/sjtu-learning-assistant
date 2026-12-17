"""冻结包实际 SharedLocalKeyring 入口，使用临时文件和合成凭据。"""
import keyring
import pytest
import desktop_app

from sjtu_learning_assistant import ai_keychain, school_model_api, unified_keychain
from sjtu_learning_assistant.local_credential_store import LocalCredentialStore
from sjtu_learning_assistant.version_bridge import SharedLocalKeyring


@pytest.fixture
def frozen_store(tmp_path, monkeypatch):
    local = LocalCredentialStore(tmp_path)
    backend = unified_keychain.UnifiedKeychain(local, tmp_path / 'unified.lock')
    previous = keyring.get_keyring()
    keyring.set_keyring(SharedLocalKeyring(backend))
    monkeypatch.setattr(unified_keychain.sys, 'platform', 'win32')
    ai_keychain.clear_ai_credential_cache()
    yield local, backend
    keyring.set_keyring(previous)
    ai_keychain.clear_ai_credential_cache()


def test_frozen_windows_exposes_actual_store_and_retry(frozen_store):
    local, backend = frozen_store
    assert unified_keychain.platform_keyring(keyring).backend is backend
    assert unified_keychain.unified_status()['supported'] is True
    assert unified_keychain.unified_status()['state'] == 'not_initialized'


@pytest.mark.parametrize('save', (ai_keychain.save_ai_api_key, school_model_api.save_school_key))
def test_explicit_save_recovers_failed_initial_read_and_preserves_other_entries(frozen_store, monkeypatch, save):
    local, backend = frozen_store
    backend.set_password(unified_keychain.MCP_SERVICE, 'existing', 'synthetic-existing')
    original_read = local.get_password
    def denied(*args):
        raise PermissionError('synthetic-private-error')
    monkeypatch.setattr(local, 'get_password', denied)
    assert backend.initialize(retry=True)['state'] == 'locked'
    monkeypatch.setattr(local, 'get_password', original_read)
    save('synthetic-school-or-manual-key')
    fresh = unified_keychain.UnifiedKeychain(LocalCredentialStore(local.directory.parent))
    assert fresh.get_password(unified_keychain.MCP_SERVICE, 'existing') == 'synthetic-existing'
    service, account = ((ai_keychain.AI_KEYCHAIN_SERVICE, ai_keychain.AI_KEYCHAIN_ACCOUNT)
                       if save is ai_keychain.save_ai_api_key else (school_model_api.KEY_SERVICE, school_model_api.KEY_ACCOUNT))
    assert fresh.get_password(service, account) == 'synthetic-school-or-manual-key'


def test_windows_explicit_settings_retry_reaches_shared_file_backend(frozen_store, monkeypatch):
    local, backend = frozen_store
    original_read = local.get_password
    monkeypatch.setattr(local, 'get_password', lambda *a: (_ for _ in ()).throw(PermissionError()))
    assert backend.initialize()['state'] == 'locked'
    monkeypatch.setattr(local, 'get_password', original_read)
    desktop_app._initialize_keychain(object(), retry=True)
    assert backend.status()['state'] == 'ready'


@pytest.mark.parametrize('damage', ('missing_key', 'corrupt'))
def test_retry_never_overwrites_unreadable_original(frozen_store, damage):
    local, backend = frozen_store
    backend.set_password(unified_keychain.MCP_SERVICE, 'existing', 'synthetic-existing')
    if damage == 'missing_key':
        local.key_path.unlink()
    else:
        local.path.write_bytes(b'synthetic-corrupt-ciphertext')
    original = local.path.read_bytes()
    assert backend.initialize(retry=True)['state'] == 'locked'
    with pytest.raises(school_model_api.SchoolModelError) as error:
        school_model_api.save_school_key('synthetic-new')
    assert ('加密密钥文件缺失' if damage == 'missing_key' else '无法解密或校验') in str(error.value)
    assert 'synthetic' not in str(error.value)
    assert local.path.read_bytes() == original
    if damage == 'missing_key':
        assert not local.key_path.exists()


def test_diagnostic_reads_existing_files_without_exposing_or_modifying_credentials(tmp_path):
    import json
    from sjtu_learning_assistant.credential_diagnostic import credential_storage_report
    local = LocalCredentialStore(tmp_path)
    backend = unified_keychain.UnifiedKeychain(local)
    backend.set_password(unified_keychain.MCP_SERVICE, 'synthetic-private-account', 'synthetic-private-value')
    before = {p.name: p.read_bytes() for p in local.directory.iterdir()}
    report = credential_storage_report(tmp_path)
    assert report['production']['state'] == 'ready'
    assert all(report['isolated_self_test'].values())
    assert report['production_read_only'] is True and report['system_keychain_accessed'] is False
    assert 'synthetic' not in json.dumps(report)
    assert {p.name: p.read_bytes() for p in local.directory.iterdir()} == before


def test_diagnostic_missing_key_is_distinct_and_preserves_file(tmp_path):
    from sjtu_learning_assistant.credential_diagnostic import credential_storage_report
    local = LocalCredentialStore(tmp_path)
    local.set_password('synthetic', 'account', 'synthetic-value')
    before = local.path.read_bytes()
    local.key_path.unlink()
    report = credential_storage_report(tmp_path)
    assert report['production']['error_code'] == 'missing_key'
    assert local.path.read_bytes() == before and not local.key_path.exists()


def test_unified_write_lock_failure_has_safe_reason_and_preserves_existing_data(frozen_store, monkeypatch):
    from contextlib import contextmanager
    from sjtu_learning_assistant import local_file_lock
    local, backend = frozen_store
    backend.set_password(unified_keychain.MCP_SERVICE, 'existing', 'synthetic-existing')
    before = local.path.read_bytes()
    @contextmanager
    def occupied(fd, *, timeout=None):
        assert timeout == 5
        raise TimeoutError('synthetic-private-path')
        yield
    with monkeypatch.context() as patch:
        patch.setattr(local_file_lock, 'exclusive_file_lock', occupied)
        with pytest.raises(school_model_api.SchoolModelError) as error:
            school_model_api.save_school_key('synthetic-school-key')
        assert '被占用' in str(error.value) and 'synthetic' not in str(error.value)
        assert backend.status()['error_code'] == 'file_busy'
        assert local.path.read_bytes() == before
    school_model_api.save_school_key('synthetic-school-key')
    assert backend.get_password(unified_keychain.MCP_SERVICE, 'existing') == 'synthetic-existing'
