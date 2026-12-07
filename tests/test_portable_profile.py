import json
import pytest

from sjtu_learning_assistant.local_credential_store import LocalCredentialStore
from sjtu_learning_assistant.portable_profile import export_profile, import_profile, PortableProfileError
from sjtu_learning_assistant.version_profiles import prepare_profile


def source(root):
    store = LocalCredentialStore(root)
    store.set_password('synthetic-app-service', 'account', 'synthetic-sensitive-value')
    profile = root / 'version-profiles/1.0'
    profile.mkdir(parents=True)
    (profile / 'profile.json').write_text(json.dumps(dict(format=1, line='1.0', version='1.0.0')))
    (profile / 'settings.json').write_text(json.dumps(dict(ai_reply_language='en', archive_root='/source-machine-only')))
    (profile / 'private-learning-file.txt').write_text('never export learning files')
    return store


def test_cross_device_import_is_encrypted_and_retains_language_without_machine_path(tmp_path):
    origin, target = tmp_path / 'source', tmp_path / 'target'
    source(origin)
    output = tmp_path / 'transfer.sjtu-config'
    assert export_profile(origin, output, 'synthetic-passphrase')['ok']
    assert 'synthetic-sensitive-value' not in output.read_text()
    assert import_profile(target, output, 'synthetic-passphrase')['ok']
    assert LocalCredentialStore(target).get_password('synthetic-app-service', 'account') == 'synthetic-sensitive-value'
    assert not (target / 'version-profiles/1.0/private-learning-file.txt').exists()
    assert 'archive_root' not in json.loads((target / 'version-profiles/1.0/settings.json').read_text())
    result = prepare_profile(target, '1.0.0', supported_revisions={'0016'},
                             settings_projector=lambda values: dict(archive_root='/target-machine', **values))
    settings = json.loads((result['profile'] / 'settings.json').read_text())
    assert settings == dict(archive_root='/target-machine', ai_reply_language='en')


def test_wrong_password_does_not_create_target_files(tmp_path):
    source(tmp_path / 'source')
    output = tmp_path / 'transfer'
    export_profile(tmp_path / 'source', output, 'synthetic-passphrase')
    with pytest.raises(PortableProfileError):
        import_profile(tmp_path / 'target', output, 'different-passphrase')
    assert not (tmp_path / 'target').exists()


def test_conflicting_local_value_is_preserved_and_profiles_are_not_imported(tmp_path):
    source(tmp_path / 'source')
    output = tmp_path / 'transfer'
    export_profile(tmp_path / 'source', output, 'synthetic-passphrase')
    local = LocalCredentialStore(tmp_path / 'target')
    local.set_password('synthetic-app-service', 'account', 'existing-target-value')
    before = local.path.read_bytes()
    with pytest.raises(PortableProfileError):
        import_profile(tmp_path / 'target', output, 'synthetic-passphrase')
    assert local.path.read_bytes() == before
    assert not (tmp_path / 'target/version-profiles').exists()


def test_tampered_transfer_is_rejected_before_local_changes(tmp_path):
    source(tmp_path / 'source')
    output = tmp_path / 'transfer'
    export_profile(tmp_path / 'source', output, 'synthetic-passphrase')
    value = json.loads(output.read_text())
    value['encrypted'] = 'AAAA' + value['encrypted'][4:]
    output.write_text(json.dumps(value))
    with pytest.raises(PortableProfileError):
        import_profile(tmp_path / 'target', output, 'synthetic-passphrase')
    assert not (tmp_path / 'target').exists()


@pytest.mark.parametrize('failed_name', ('profile.json', 'settings.json'))
def test_profile_write_failure_preserves_credentials_and_removes_partial_profiles(tmp_path, monkeypatch, failed_name):
    from sjtu_learning_assistant import portable_profile
    origin, target = tmp_path / 'source', tmp_path / 'target'
    source(origin)
    output = tmp_path / 'transfer'
    export_profile(origin, output, 'synthetic-passphrase')
    store = LocalCredentialStore(target)
    store.set_password('existing-service', 'keep', 'existing-target-value')
    before = store.path.read_bytes()
    real_write = portable_profile.write_json
    def failing_write(path, value):
        if path.name == failed_name:
            raise OSError('synthetic disk write failure')
        real_write(path, value)
    monkeypatch.setattr(portable_profile, 'write_json', failing_write)
    with pytest.raises(PortableProfileError):
        import_profile(target, output, 'synthetic-passphrase')
    assert store.path.read_bytes() == before
    assert store.get_password('synthetic-app-service', 'account') is None
    assert store.get_password('existing-service', 'keep') == 'existing-target-value'
    assert not (target / 'version-profiles/1.0').exists()


def test_late_credential_conflict_removes_only_new_profiles(tmp_path, monkeypatch):
    from sjtu_learning_assistant import portable_profile
    origin, target = tmp_path / 'source', tmp_path / 'target'
    source(origin)
    output = tmp_path / 'transfer'
    export_profile(origin, output, 'synthetic-passphrase')
    existing = target / 'version-profiles/2.0'
    existing.mkdir(parents=True)
    (existing / 'profile.json').write_text('existing target profile')
    monkeypatch.setattr(portable_profile, '_commit', lambda *args: False)
    with pytest.raises(PortableProfileError):
        import_profile(target, output, 'synthetic-passphrase')
    assert not (target / 'version-profiles/1.0').exists()
    assert (existing / 'profile.json').read_text() == 'existing target profile'
