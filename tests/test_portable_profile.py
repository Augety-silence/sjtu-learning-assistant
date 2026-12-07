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


def test_export_waits_for_import_commit_and_keeps_a_consistent_snapshot(tmp_path, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from sjtu_learning_assistant import portable_profile

    origin, target = tmp_path / 'source', tmp_path / 'target'
    source(origin)
    transfer = tmp_path / 'transfer'
    backup = tmp_path / 'backup'
    export_profile(origin, transfer, 'synthetic-passphrase')
    LocalCredentialStore(target).set_password('existing-service', 'keep', 'existing-target-value')
    staged = threading.Event()
    release_commit = threading.Event()
    snapshot_taken = threading.Event()
    real_commit = portable_profile._commit
    real_document = LocalCredentialStore._document

    def delayed_commit(store, expected, updates):
        staged.set()
        assert release_commit.wait(5)
        return real_commit(store, expected, updates)

    def observed_document(store):
        if store.directory.parent == target and staged.is_set() and not release_commit.is_set():
            snapshot_taken.set()
        return real_document(store)

    monkeypatch.setattr(portable_profile, '_commit', delayed_commit)
    monkeypatch.setattr(LocalCredentialStore, '_document', observed_document)
    with ThreadPoolExecutor(max_workers=2) as workers:
        imported = workers.submit(import_profile, target, transfer, 'synthetic-passphrase')
        assert staged.wait(5)
        exported = workers.submit(export_profile, target, backup, 'synthetic-passphrase')
        try:
            snapshot_taken.wait(0.3)
        finally:
            release_commit.set()
        assert imported.result(timeout=5).get('ok')
        assert exported.result(timeout=5).get('ok')
    restored = tmp_path / 'restored'
    assert import_profile(restored, backup, 'synthetic-passphrase').get('ok')
    assert LocalCredentialStore(restored).get_password('synthetic-app-service', 'account') == 'synthetic-sensitive-value'
    assert LocalCredentialStore(restored).get_password('existing-service', 'keep') == 'existing-target-value'
    assert (restored / 'version-profiles/1.0/profile.json').exists()


def test_export_write_failure_removes_only_its_incomplete_output(tmp_path, monkeypatch):
    from sjtu_learning_assistant import portable_profile

    origin = tmp_path / 'source'
    source(origin)
    output = tmp_path / 'transfer'
    before = LocalCredentialStore(origin).path.read_bytes()

    def failed_fsync(fd):
        raise OSError('synthetic output sync failure')

    monkeypatch.setattr(portable_profile.os, 'fsync', failed_fsync)
    with pytest.raises(PortableProfileError):
        export_profile(origin, output, 'synthetic-passphrase')
    assert not output.exists()
    assert LocalCredentialStore(origin).path.read_bytes() == before
    monkeypatch.undo()
    assert export_profile(origin, output, 'synthetic-passphrase').get('ok')
    assert import_profile(tmp_path / 'restored', output, 'synthetic-passphrase').get('ok')
    assert LocalCredentialStore(tmp_path / 'restored').get_password('synthetic-app-service', 'account') == 'synthetic-sensitive-value'


def test_export_existing_output_is_preserved(tmp_path):
    origin = tmp_path / 'source'
    source(origin)
    output = tmp_path / 'transfer'
    output.write_bytes(b'existing encrypted backup')
    with pytest.raises(PortableProfileError):
        export_profile(origin, output, 'synthetic-passphrase')
    assert output.read_bytes() == b'existing encrypted backup'
