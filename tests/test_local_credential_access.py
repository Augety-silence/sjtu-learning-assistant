import os
"""合成 Security 框架验证本应用范围、跨签名读取及 ACL 可回退。"""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from sjtu_learning_assistant.local_credential_access import (
    LocalCredentialAccessError, access_for_new_item, application_services,
    configure_item_access, ensure_application_access, restore_access, snapshot_access,
)


class Security:
    kSecClass = 'class'
    kSecClassGenericPassword = 'password'
    kSecAttrService = 'service'
    kSecAttrAccount = 'account'
    kSecReturnRef = 'reference'
    kSecReturnData = 'value'
    kSecMatchLimit = 'limit'
    kSecMatchLimitOne = 'one'
    kSecUseAuthenticationUI = 'ui'
    kSecUseAuthenticationUIFail = 'fail'
    kSecACLAuthorizationDecrypt = 'decrypt'
    kSecValueData = 'secret'
    kSecAttrAccess = 'access'

    def __init__(self):
        self.items = {}
        self.queries = []
        self.access_writes = 0
        self.access_failure = 0

    @staticmethod
    def restricted():
        return [dict(auth=['decrypt'], apps=[b'old-app-signature'], description='owned item', selector=1),
                dict(auth=['sign'], apps=[b'keep-other-permission'], description='unchanged', selector=1)]

    def SecItemCopyMatching(self, query, unused):
        self.queries.append(query)
        item = self.items.get((query['service'], query['account']))
        if not item:
            return -25300, None
        assert 'value' not in query, 'ACL 迁移不得请求秘密'
        return 0, item

    def SecKeychainItemCopyAccess(self, item, unused):
        return 0, deepcopy(item['acl'])

    def SecAccessCopyACLList(self, access, unused):
        return 0, access

    def SecACLCopyAuthorizations(self, acl):
        return acl['auth']

    def SecACLCopyContents(self, acl, *unused):
        return 0, acl['apps'], acl['description'], acl['selector']

    def SecTrustedApplicationCopyData(self, application, unused):
        return 0, getattr(application, 'value', application)

    def SecACLSetContents(self, acl, applications, description, selector):
        acl.update(apps=applications, description=description, selector=selector)
        return 0

    def SecKeychainItemSetAccess(self, item, access):
        if self.access_failure:
            return self.access_failure
        self.access_writes += 1
        item['acl'] = deepcopy(access)
        return 0

    def SecAccessCreate(self, description, trusted, unused):
        return 0, self.restricted()

    def SecTrustedApplicationCreateFromPath(self, path, unused):
        return 0, SimpleNamespace(value=b'current-app-signature')

    def SecTrustedApplicationSetData(self, application, data):
        application.value = data
        return 0


def test_application_only_policy_changes_decrypt_acl_without_reading_secret():
    native = Security()
    service = application_services()[0]
    owned = dict(acl=native.restricted(), secret='synthetic-owned')
    other = dict(acl=native.restricted(), secret='synthetic-unrelated')
    native.items[(service, 'account')] = owned
    native.items[('Unrelated App', 'account')] = other
    before_other = deepcopy(other)
    before_sign = deepcopy(owned['acl'][1])
    assert ensure_application_access(native, service, 'account')
    assert owned['acl'][0]['apps'][0] == b'old-app-signature'
    assert owned['acl'][0]['apps'][1].value == b'current-app-signature'
    assert owned['acl'][0]['selector'] == 1
    assert owned['acl'][1] == before_sign
    assert owned['secret'] == 'synthetic-owned'
    assert not ensure_application_access(native, 'Unrelated App', 'account')
    assert other == before_other
    assert all(query['ui'] == 'fail' and 'value' not in query for query in native.queries)


def test_current_application_policy_is_idempotent_across_backend_instances():
    native = Security()
    service = application_services()[0]
    native.items[(service, 'account')] = dict(acl=native.restricted())
    assert ensure_application_access(native, service, 'account')
    assert ensure_application_access(native, service, 'account')
    assert native.access_writes == 1
    assert len(native.items[(service, 'account')]['acl'][0]['apps']) == 2


def test_new_owned_item_starts_with_no_repeated_authorization_acl():
    native = Security()
    access = access_for_new_item(native, application_services()[0])
    assert access[0]['apps'][0] == b'old-app-signature'
    assert access[0]['apps'][1].value == b'current-app-signature'
    assert access[0]['selector'] == 1
    assert access[1] == native.restricted()[1]
    assert access_for_new_item(native, 'Unrelated App') is None


def test_system_denial_is_bounded_and_keeps_existing_access():
    native = Security()
    item = dict(acl=native.restricted(), secret='synthetic')
    before = deepcopy(item)
    native.access_failure = -25293
    with pytest.raises(LocalCredentialAccessError) as error:
        configure_item_access(native, item)
    assert error.value.status == -25293
    assert 'synthetic' not in str(error.value)
    assert item == before


def test_snapshot_and_restore_preserve_original_signing_identity():
    native = Security()
    item = dict(acl=native.restricted())
    before = deepcopy(item['acl'])
    rows = snapshot_access(native, item)
    configure_item_access(native, item)
    restore_access(native, item, rows)
    assert item['acl'][0]['apps'][0].value == before[0]['apps'][0]
    assert item['acl'][0]['selector'] == before[0]['selector']
    assert item['acl'][1] == before[1]


def test_absent_application_item_is_not_created_by_acl_probe():
    native = Security()
    assert not ensure_application_access(native, application_services()[0], 'missing')
    assert native.items == {}


def test_migration_journal_precedes_acl_write_so_interruption_is_recoverable(tmp_path, monkeypatch):
    import json
    from scripts import configure_local_credential_access as script
    native = Security()
    native.kSecValueRef = 'item'
    native.SecKeychainSetUserInteractionAllowed = lambda allowed: None
    item = dict(acl=native.restricted())
    service = application_services()[0]
    metadata = {native.kSecAttrAccount: 'synthetic-account', native.kSecValueRef: item}
    monkeypatch.setattr(script, 'metadata_items', lambda security, selected: [metadata] if selected == service else [])
    backup = tmp_path / 'acl-backup.json'
    def interrupted(security, selected):
        data = json.loads(backup.read_text())
        assert data['items'][0]['applied']
        assert data['items'][0]['acl'][0]['applications']
        raise LocalCredentialAccessError(-25293)
    monkeypatch.setattr(script, 'configure_item_access', interrupted)
    result = script.run('apply', native, backup)
    assert not result['ok'] and result['status'] == -25293
    assert item['acl'] == native.restricted()
    assert json.loads(backup.read_text())['items'][0]['applied']


def test_interrupted_backup_update_keeps_complete_previous_file(tmp_path, monkeypatch):
    from scripts import configure_local_credential_access as script
    backup = tmp_path / 'acl-backup.json'
    script.write_backup(backup, dict(version=1, items=[]), initial=True)
    original = backup.read_bytes()
    def interrupted(data, output, **kwargs):
        output.write('{"incomplete":')
        raise OSError('synthetic interrupted write')
    monkeypatch.setattr(script.json, 'dump', interrupted)
    with pytest.raises(OSError):
        script.write_backup(backup, dict(version=1, items=[dict(applied=True)]))
    assert backup.read_bytes() == original
    assert list(tmp_path.iterdir()) == [backup]


def test_atomic_backup_update_preserves_private_mode(tmp_path):
    import json
    import stat
    from scripts import configure_local_credential_access as script
    backup = tmp_path / 'acl-backup.json'
    script.write_backup(backup, dict(version=1, items=[]), initial=True)
    script.write_backup(backup, dict(version=1, items=[dict(applied=True)]))
    assert json.loads(backup.read_text())['items'][0]['applied']
    if os.name == 'posix': assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    assert list(tmp_path.iterdir()) == [backup]


def test_backup_symlink_never_changes_target(tmp_path):
    from scripts import configure_local_credential_access as script
    target = tmp_path / 'preserve.json'
    target.write_text('keep original')
    backup = tmp_path / 'acl-backup.json'
    backup.symlink_to(target)
    with pytest.raises((OSError, LocalCredentialAccessError)):
        script.write_backup(backup, dict(items=[]))
    with pytest.raises(OSError):
        script.write_backup(backup, dict(items=[]), initial=True)
    assert target.read_text() == 'keep original'


def test_initial_backup_never_overwrites_existing_evidence(tmp_path):
    from scripts import configure_local_credential_access as script
    backup = tmp_path / 'acl-backup.json'
    backup.write_text('previous evidence')
    with pytest.raises(FileExistsError):
        script.write_backup(backup, dict(items=[]), initial=True)
    assert backup.read_text() == 'previous evidence'

def test_previously_unrestricted_decrypt_acl_is_limited_to_current_application():
    native = Security()
    item = dict(acl=native.restricted())
    item['acl'][0].update(apps=None, selector=1)
    assert configure_item_access(native, item)
    assert [app.value for app in item['acl'][0]['apps']] == [b'current-app-signature']
    assert item['acl'][0]['selector'] == 1
    assert item['acl'][1] == native.restricted()[1]
