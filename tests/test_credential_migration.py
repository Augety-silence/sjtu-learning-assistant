import json
from concurrent.futures import ThreadPoolExecutor
import pytest
from sjtu_learning_assistant.credential_migration import (
    ACCOUNT, SERVICE, APPLICATION_SERVICES, DOCUMENT_KEY, LEGACY_SERVICES,
    MCP_SERVICE, CAMPUS_SESSION_SERVICE, MIGRATION_KEY, MigrationError, NativeCredentialReader,
    migrate_credentials, migration_status,
)
from sjtu_learning_assistant.local_credential_store import LocalCredentialStore
from sjtu_learning_assistant.unified_keychain import UnifiedKeychain, credential_id, decode_document, empty_document


def document(*rows):
    result = empty_document()
    result['legacy_scanned'] = list(LEGACY_SERVICES)
    for service, account, value in rows:
        result['entries'][credential_id(service, account)] = dict(service=service, account=account, value=value)
    return result


def reader_for(source):
    class Reader:
        def read_source(self, **unused):return source
    return Reader


def save(store, value):store.set_password(*DOCUMENT_KEY, json.dumps(value))
def load(store):return decode_document(store.get_password(*DOCUMENT_KEY))


def test_migrate_original_values_and_receipt_in_one_encrypted_write(tmp_path, monkeypatch):
    store = LocalCredentialStore(tmp_path)
    source = document(*[(s, 'account', 'synthetic-sensitive-'+str(i)) for i,s in enumerate(APPLICATION_SERVICES)])
    writes = []
    original = store._write
    def observe(value):
        writes.append(set(value['entries']))
        original(value)
    monkeypatch.setattr(store, '_write', observe)
    report = migrate_credentials(store=store, reader_factory=reader_for(source))
    assert report['ok'] and report['verified_original_values'] and load(store) == source
    assert len(writes) == 1 and len(writes[0]) == 2
    assert b'synthetic-sensitive-' not in store.path.read_bytes()
    assert 'synthetic-sensitive-' not in json.dumps(report)
    assert migration_status(store)['completed']


def test_complete_migration_does_not_construct_native_reader_on_retry(tmp_path):
    store = LocalCredentialStore(tmp_path)
    source = document((MCP_SERVICE, 'one', 'original'))
    assert migrate_credentials(store=store, reader_factory=reader_for(source))['ok']
    def forbidden():raise AssertionError('must not open keychain')
    for check in [False, True]:
        report = migrate_credentials(store=store, reader_factory=forbidden, check_only=check, allow_one_time_read=True)
        assert report['ok'] and report['already_migrated'] and not report['system_keychain_accessed']


def test_check_only_does_not_create_local_files(tmp_path):
    store = LocalCredentialStore(tmp_path)
    report = migrate_credentials(store=store, reader_factory=reader_for(document()), check_only=True)
    assert report['ok'] and report['state'] == 'ready_to_migrate' and not store.directory.exists()


def test_merge_preserves_new_local_scopes(tmp_path):
    store = LocalCredentialStore(tmp_path)
    old = document((MCP_SERVICE, 'old', 'old-value'))
    current = document((MCP_SERVICE, 'new', 'new-value'))
    save(store, current)
    assert migrate_credentials(store=store, reader_factory=reader_for(old))['ok']
    assert len(load(store)['entries']) == 2


def test_conflict_does_not_replace_existing_document(tmp_path):
    store = LocalCredentialStore(tmp_path)
    current = document((MCP_SERVICE, 'same', 'new-value'));save(store, current)
    original = store.get_password(*DOCUMENT_KEY)
    report = migrate_credentials(store=store, reader_factory=reader_for(document((MCP_SERVICE, 'same', 'old-value'))))
    assert not report['ok'] and report['conflict']
    assert store.get_password(*DOCUMENT_KEY) == original
    assert migration_status(store)['state'] == 'conflict'


def test_local_deletion_is_not_resurrected(tmp_path):
    store = LocalCredentialStore(tmp_path)
    identity = credential_id(MCP_SERVICE, 'deleted')
    current = document();current['deleted'] = [identity];save(store, current)
    report = migrate_credentials(store=store, reader_factory=reader_for(document((MCP_SERVICE, 'deleted', 'stale'))))
    assert report['ok'] and report['preserved_local_deletions'] == 1
    assert identity not in load(store)['entries'] and identity in load(store)['deleted']


def test_source_deletion_cannot_erase_new_local_entry(tmp_path):
    store = LocalCredentialStore(tmp_path)
    current = document((MCP_SERVICE, 'same', 'new'));save(store, current)
    source = document();source['deleted'] = [credential_id(MCP_SERVICE, 'same')]
    assert not migrate_credentials(store=store, reader_factory=reader_for(source))['ok']
    assert load(store) == current


def test_concurrent_local_change_stops_migration_without_overwrite(tmp_path):
    store = LocalCredentialStore(tmp_path)
    before = document((MCP_SERVICE, 'local', 'before'));save(store, before)
    after = document((MCP_SERVICE, 'local', 'after'))
    class ConcurrentReader:
        def read_source(self, **unused):
            save(LocalCredentialStore(tmp_path), after)
            return document((MCP_SERVICE, 'old', 'old'))
    report = migrate_credentials(store=store, reader_factory=ConcurrentReader)
    assert not report['ok'] and report['conflict'] and load(store) == after
    assert store.get_password(*MIGRATION_KEY) is None


def test_denied_authorization_is_recorded_without_erasing_local_values(tmp_path):
    store = LocalCredentialStore(tmp_path);current = document((MCP_SERVICE,'one','new'));save(store,current)
    class Denied:
        def read_source(self, **unused):raise MigrationError('authorization_required',-25293)
    report = migrate_credentials(store=store, reader_factory=Denied)
    assert not report['ok'] and report['system_status'] == -25293 and load(store)==current
    assert migration_status(store)['state']=='authorization_required'
    status=UnifiedKeychain(store).initialize()
    assert status['state']=='migration_required' and '一次 macOS' in status['message']


def test_failed_preflight_does_not_persist_pending_record(tmp_path):
    store = LocalCredentialStore(tmp_path)
    class Denied:
        def read_source(self, **unused):raise MigrationError('authorization_required',-25293)
    assert not migrate_credentials(store=store,reader_factory=Denied,check_only=True)['ok']
    assert not store.directory.exists()


def test_underlying_exception_never_leaks_secret_text(tmp_path):
    class Reader:
        def read_source(self, **unused):raise ValueError('synthetic-api-secret-should-never-leak')
    store = LocalCredentialStore(tmp_path)
    report=migrate_credentials(store=store,reader_factory=Reader)
    assert 'synthetic-api-secret' not in json.dumps(report)
    assert b'synthetic-api-secret' not in store.path.read_bytes()


def test_corrupt_local_file_is_preserved_and_native_not_opened(tmp_path):
    store=LocalCredentialStore(tmp_path);save(store,document())
    store.path.write_bytes(b'corrupt')
    def forbidden():raise AssertionError('no native read')
    assert not migrate_credentials(store=store,reader_factory=forbidden)['ok']
    assert store.path.read_bytes()==b'corrupt'


def test_storage_failure_cannot_mark_complete(tmp_path,monkeypatch):
    store=LocalCredentialStore(tmp_path);save(store,document())
    before=store.path.read_bytes()
    def blocked(value):raise OSError('simulated-disk-failure')
    monkeypatch.setattr(store,'_write',blocked)
    assert not migrate_credentials(store=store,reader_factory=reader_for(document((MCP_SERVICE,'one','source'))))['ok']
    assert store.path.read_bytes()==before and store.get_password(*MIGRATION_KEY) is None


@pytest.mark.parametrize('bad_source',[{'bad':True}, document(('unrelated-service','one','value'))])
def test_invalid_source_never_creates_completed_record(tmp_path,bad_source):
    store=LocalCredentialStore(tmp_path)
    assert not migrate_credentials(store=store,reader_factory=reader_for(bad_source))['ok']
    assert migration_status(store)['state']=='invalid_source'


def test_completed_receipt_without_document_is_not_accepted(tmp_path):
    store=LocalCredentialStore(tmp_path);store.set_password(*MIGRATION_KEY,json.dumps(dict(version=1,state='complete')))
    assert migration_status(store)['state']=='invalid_local_state'
    def forbidden():raise AssertionError('no native read')
    assert not migrate_credentials(store=store,reader_factory=forbidden)['ok']


def test_conflicting_expected_values_cannot_partially_write_receipt(tmp_path):
    store=LocalCredentialStore(tmp_path);store.set_password('service','one','actual')
    assert not store.compare_and_set_passwords({('service','one'):'stale'},{MIGRATION_KEY:'receipt',('service','one'):'new'})
    assert store.get_password(*MIGRATION_KEY) is None and store.get_password('service','one')=='actual'


def test_only_one_concurrent_writer_can_claim_absent_receipt(tmp_path):
    def attempt(i):return LocalCredentialStore(tmp_path).compare_and_set_passwords({MIGRATION_KEY:None},{MIGRATION_KEY:str(i)})
    with ThreadPoolExecutor(max_workers=6) as pool:results=list(pool.map(attempt,range(12)))
    assert sum(results)==1


class Native:
    kSecClass='class';kSecClassGenericPassword='password';kSecAttrService='service';kSecAttrAccount='account'
    kSecReturnData='data';kSecMatchLimit='limit';kSecMatchLimitOne='one';kSecMatchLimitAll='all'
    kSecUseAuthenticationUI='ui';kSecUseAuthenticationUIFail='fail';kSecReturnAttributes='attributes'
    def __init__(self,raw=None,denied=None,previous=False,legacy=None):
        self.raw,self.denied,self.allowed,self.legacy=raw,denied,previous,legacy or {}
        self.queries=[]
    def SecKeychainGetUserInteractionAllowed(self,out):return 0,self.allowed
    def SecKeychainSetUserInteractionAllowed(self,value):self.allowed=value;return 0
    def SecItemCopyMatching(self,query,out):
        self.queries.append((dict(query),self.allowed))
        if self.denied:return self.denied,None
        if query['service']==SERVICE:return (-25300,None) if self.raw is None else (0,self.raw.encode())
        rows=self.legacy.get(query['service'],{})
        if query.get('attributes'):return (0,[{'account':account} for account in rows]) if rows else (-25300,None)
        value=rows.get(query['account']);return (-25300,None) if value is None else (0,value.encode())


def test_native_read_never_changes_acl_and_preserves_interaction_setting():
    native=Native(raw=json.dumps(document((MCP_SERVICE,'one','old'))),previous=False)
    reader=NativeCredentialReader(native)
    result=reader.read_source()
    assert len(result['entries'])==1 and native.allowed is False
    assert all(q.get('ui')=='fail' and not allowed for q,allowed in native.queries)


@pytest.mark.parametrize('status',[-25293,-25308,-128])
def test_native_denial_stops_at_first_read_without_retry(status):
    native=Native(denied=status,previous=True)
    with pytest.raises(MigrationError) as error:NativeCredentialReader(native).read_source()
    assert error.value.state=='authorization_required' and len(native.queries)==1 and native.allowed is True


def test_explicit_migration_allows_only_one_value_request():
    source=document();source['legacy_scanned']=[]
    native=Native(raw=json.dumps(source),legacy={LEGACY_SERVICES[0]:{'one':'old','two':'old-two'}})
    reader=NativeCredentialReader(native)
    result=reader.read_source(allow_one_time_read=True)
    assert len(result['entries'])==2 and not reader.interactive_query_used
    assert not any(allowed for q,allowed in native.queries)


def test_legacy_services_migrate_when_unified_item_is_absent():
    native=Native(legacy={MCP_SERVICE:{'one':'old'},LEGACY_SERVICES[0]:{'two':'old-two'}})
    result=NativeCredentialReader(native).read_source()
    assert len(result['entries'])==2 and set(result['legacy_scanned'])==set(LEGACY_SERVICES)
    assert all(not allowed for q,allowed in native.queries)


def test_fresh_install_records_empty_migration_only_after_all_services_checked(tmp_path):
    native=Native();store=LocalCredentialStore(tmp_path)
    report=migrate_credentials(store=store,reader_factory=lambda:NativeCredentialReader(native))
    assert report['ok'] and report['source_entry_count']==0
    assert len(native.queries)==1+len(APPLICATION_SERVICES)
    assert migration_status(store)['completed']


@pytest.mark.parametrize('explicit,pending_state,initialized_state,expected_authorization',[
    (False,'authorization_required','migration_required',None),
    (False,'complete','ready',None),
    (False,'not_started','ready',False),
    (True,'not_started','migration_required',True),
    (True,'authorization_required','ready',True),
])
def test_desktop_startup_and_explicit_migration_use_distinct_authorization_paths(monkeypatch,explicit,pending_state,initialized_state,expected_authorization):
    import ast
    from pathlib import Path
    from types import SimpleNamespace
    import sjtu_learning_assistant.credential_migration as migration
    import sjtu_learning_assistant.unified_keychain as unified
    tree=ast.parse((Path(__file__).parents[1]/'desktop_app.py').read_text(encoding="utf-8"))
    node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_initialize_keychain')
    calls=[];initializations=[];external=[]
    local=object()
    backend=SimpleNamespace(native=local,initialize=lambda **kw:initializations.append(kw) or {'state':initialized_state})
    monkeypatch.setattr(unified,'enabled',lambda:True)
    monkeypatch.setattr(unified,'unified_backend',lambda:backend)
    monkeypatch.setattr(migration,'migration_status',lambda store:{'state':pending_state})
    monkeypatch.setattr(migration,'migrate_credentials',lambda **kw:calls.append(kw))
    service=SimpleNamespace(_external_mcp=lambda:SimpleNamespace(migrate_credentials=lambda:external.append(True)))
    namespace={'LOGGER':SimpleNamespace(warning=lambda *args:None)}
    exec(compile(ast.Module(body=[node],type_ignores=[]),'desktop-migration-integration','exec'),namespace)
    namespace['_initialize_keychain'](service,retry=explicit,migrate_interactively=explicit)
    assert initializations==[{'retry':explicit,'migrate_interactively':False,'interactive':False}]
    assert calls==([] if expected_authorization is None else [{'store':local,'allow_one_time_read':expected_authorization}])
    assert external==([True] if initialized_state=='ready' else [])


def test_migration_commit_serializes_with_normal_unified_writer(tmp_path):
    import threading
    store=LocalCredentialStore(tmp_path);save(store,document())
    writer_has_snapshot=threading.Event();release_writer=threading.Event()
    source_prepared=threading.Event();migration_done=threading.Event()
    class PausingStore(LocalCredentialStore):
        def get_password(self,service,account):
            value=super().get_password(service,account)
            if getattr(self,'pause',False) and (service,account)==DOCUMENT_KEY:
                self.pause=False
                writer_has_snapshot.set()
                if not release_writer.wait(3):raise RuntimeError('writer release timeout')
            return value
    native=PausingStore(tmp_path)
    writer=UnifiedKeychain(native,lock_path=tmp_path/'unified-credentials.lock')
    writer.initialize();native.pause=True
    class Reader:
        def read_source(self,**unused):
            source_prepared.set()
            return document((MCP_SERVICE,'legacy','legacy-value'))
    result=[]
    def migrate():
        try:result.append(migrate_credentials(store=store,reader_factory=Reader))
        finally:migration_done.set()
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending_writer=pool.submit(writer.set_password,MCP_SERVICE,'new','new-value')
        assert writer_has_snapshot.wait(2)
        pending_migration=pool.submit(migrate)
        try:
            assert source_prepared.wait(2)
            committed_before_writer=migration_done.wait(.15)
        finally:release_writer.set()
        pending_writer.result(timeout=3);pending_migration.result(timeout=3)
    assert not committed_before_writer
    assert not result[0]['ok'] and result[0]['conflict']
    assert credential_id(MCP_SERVICE,'new') in load(store)['entries']
    assert migration_status(store)['state']!='complete'


class SelectivelyProtectedNative(Native):
    def __init__(self, *, protected=(), permit=False, **kwargs):
        super().__init__(**kwargs)
        self.protected = set(protected)
        self.permit = permit

    def SecItemCopyMatching(self, query, out):
        if query.get('data') and (query['service'], query['account']) in self.protected:
            if not self.allowed or not self.permit:
                self.queries.append((dict(query), self.allowed))
                return -25293, None
        return super().SecItemCopyMatching(query, out)


def test_partial_migration_commits_available_values_and_retry_reads_only_pending(tmp_path):
    store = LocalCredentialStore(tmp_path)
    service = LEGACY_SERVICES[0]
    rows = {service: {'blocked': 'sensitive-old', 'available': 'available-value'},
            LEGACY_SERVICES[1]: {'mail': 'mail-value'}}
    native = SelectivelyProtectedNative(legacy=rows, protected={(service, 'blocked')})
    report = migrate_credentials(store=store, reader_factory=lambda: NativeCredentialReader(native))
    assert not report['ok'] and report['partial_migration'] and report['pending_entry_count'] == 1
    assert len(load(store)['entries']) == 2
    assert service not in load(store)['legacy_scanned']
    assert LEGACY_SERVICES[1] in load(store)['legacy_scanned']
    assert migration_status(store)['stored_entry_count'] == 2
    assert 'sensitive-old' not in json.dumps(report) and not any(allowed for _, allowed in native.queries)
    retry = SelectivelyProtectedNative(legacy=rows, protected={(service, 'blocked')}, permit=True)
    report = migrate_credentials(store=store, reader_factory=lambda: NativeCredentialReader(retry), allow_one_time_read=True)
    assert report['ok'] and len(load(store)['entries']) == 3
    assert sum(allowed for _, allowed in retry.queries) == 1
    assert all(q['service'] != SERVICE for q, _ in retry.queries)
    assert all(q.get('account') != 'available' for q, _ in retry.queries)
    assert all(q['service'] != LEGACY_SERVICES[1] for q, _ in retry.queries)


def test_one_denied_prompt_does_not_stop_later_available_credentials(tmp_path):
    service = LEGACY_SERVICES[0]
    native = SelectivelyProtectedNative(
        legacy={service: {'first': 'one', 'second': 'two', 'last': 'three'}},
        protected={(service, 'first'), (service, 'second')})
    store = LocalCredentialStore(tmp_path)
    report = migrate_credentials(store=store, reader_factory=lambda: NativeCredentialReader(native), allow_one_time_read=True)
    assert not report['ok'] and report['pending_entry_count'] == 2
    assert len(load(store)['entries']) == 1
    assert sum(allowed for _, allowed in native.queries) == 1
    assert native.allowed is False


def test_partial_check_never_writes_and_successful_unified_read_does_not_spend_prompt(tmp_path):
    source = empty_document()
    source['entries'][credential_id(MCP_SERVICE, 'existing')] = dict(service=MCP_SERVICE, account='existing', value='value')
    service = LEGACY_SERVICES[0]
    native = SelectivelyProtectedNative(raw=json.dumps(source), legacy={service: {'blocked': 'old'}},
                                       protected={(service, 'blocked')}, permit=True)
    store = LocalCredentialStore(tmp_path)
    report = migrate_credentials(store=store, reader_factory=lambda: NativeCredentialReader(native),
                                 check_only=True, allow_one_time_read=True)
    assert report['ok'] and report['stored_entry_count'] == 2 and not store.directory.exists()
    prompts = [q for q, allowed in native.queries if allowed]
    assert len(prompts) == 1 and prompts[0]['account'] == 'blocked'


def test_unreadable_unified_document_does_not_resurrect_unknown_tombstones(tmp_path):
    native = Native(denied=-25293, legacy={LEGACY_SERVICES[0]: {'deleted': 'stale'}})
    store = LocalCredentialStore(tmp_path)
    report = migrate_credentials(store=store, reader_factory=lambda: NativeCredentialReader(native))
    assert not report['ok'] and store.get_password(*DOCUMENT_KEY) is None
    assert len(native.queries) == 1


def test_partial_receipt_without_its_document_cannot_skip_original_source(tmp_path):
    store = LocalCredentialStore(tmp_path)
    store.set_password(*MIGRATION_KEY, json.dumps(dict(version=1, state='authorization_required', unified_source_checked=True)))
    assert migration_status(store)['state'] == 'invalid_local_state'
    def forbidden():
        raise AssertionError('cannot resume lost document')
    report = migrate_credentials(store=store, reader_factory=forbidden)
    assert not report['ok'] and report['state'] == 'invalid_local_state'


class BridgedAccount(str):
    """模拟 Security.framework 返回的字符串子类。"""


@pytest.mark.parametrize('account', [BridgedAccount('synthetic-account'),
                                    BridgedAccount('迁移验证 用户'), BridgedAccount('')])
def test_native_string_subclass_is_normalized_before_persistence(tmp_path, account):
    native = Native(legacy={LEGACY_SERVICES[0]: {account: 'synthetic-old-value'}})
    reader = NativeCredentialReader(native)
    source = reader.read_source()
    entry = source['entries'][credential_id(LEGACY_SERVICES[0], str(account))]
    assert type(entry['account']) is str and entry['account'] == account
    store = LocalCredentialStore(tmp_path)
    report = migrate_credentials(store=store, reader_factory=lambda: NativeCredentialReader(native))
    assert report['ok'] and migration_status(store)['completed']
    assert load(store)['entries'][credential_id(LEGACY_SERVICES[0], account)]['value'] == 'synthetic-old-value'
    assert 'synthetic-old-value' not in json.dumps(report)


def test_invalid_source_receipt_can_retry_four_bridged_accounts_and_keep_two_local_sessions(tmp_path):
    store = LocalCredentialStore(tmp_path)
    current = empty_document()
    for account in ('synthetic-mail-session', 'synthetic-drive-session'):
        current['entries'][credential_id(CAMPUS_SESSION_SERVICE, account)] = dict(
            service=CAMPUS_SESSION_SERVICE, account=account, value='synthetic-local-session')
    save(store, current)
    store.set_password(*MIGRATION_KEY, json.dumps(dict(version=1, state='invalid_source', pending_entry_count=0)))
    legacy = {service: {BridgedAccount('synthetic-' + str(i)): 'synthetic-original-' + str(i)}
              for i, service in enumerate((LEGACY_SERVICES[0], LEGACY_SERVICES[1], LEGACY_SERVICES[2], LEGACY_SERVICES[4]))}
    native = Native(legacy=legacy)
    report = migrate_credentials(store=store, reader_factory=lambda: NativeCredentialReader(native))
    assert report['ok'] and report['source_entry_count'] == 4 and report['stored_entry_count'] == 6
    assert migration_status(store)['completed']
    assert all(load(store)['entries'][key] == row for key, row in current['entries'].items())
    assert native.legacy == legacy and not any(allowed for _, allowed in native.queries)
    assert all(type(row['account']) is str for row in load(store)['entries'].values())
    def forbidden():
        raise AssertionError('完成迁移后不应再次读取系统凭据')
    assert migrate_credentials(store=store, reader_factory=forbidden)['already_migrated']


@pytest.mark.parametrize('account', [None, 123, True, b'not-a-string', object()])
def test_non_string_native_account_is_not_coerced_and_local_values_are_preserved(tmp_path, account):
    store = LocalCredentialStore(tmp_path)
    current = document((MCP_SERVICE, 'synthetic-local', 'synthetic-local-value'))
    save(store, current)
    before = store.get_password(*DOCUMENT_KEY)
    native = Native(legacy={LEGACY_SERVICES[0]: {account: 'synthetic-invalid'}})
    report = migrate_credentials(store=store, reader_factory=lambda: NativeCredentialReader(native))
    assert not report['ok'] and report['state'] == 'invalid_source'
    assert store.get_password(*DOCUMENT_KEY) == before and not migration_status(store)['completed']


def test_bridged_account_retains_partial_migration_and_one_authorization_limit(tmp_path):
    store = LocalCredentialStore(tmp_path)
    service = LEGACY_SERVICES[0]
    legacy = {service: {BridgedAccount('blocked'): 'synthetic-blocked',
                        BridgedAccount('available'): 'synthetic-available'}}
    native = SelectivelyProtectedNative(legacy=legacy, protected={(service, 'blocked')})
    report = migrate_credentials(store=store, reader_factory=lambda: NativeCredentialReader(native))
    assert report['partial_migration'] and report['pending_entry_count'] == 1
    assert len(load(store)['entries']) == 1
    retry = SelectivelyProtectedNative(legacy=legacy, protected={(service, 'blocked')}, permit=True)
    report = migrate_credentials(store=store, reader_factory=lambda: NativeCredentialReader(retry), allow_one_time_read=True)
    assert report['ok'] and len(load(store)['entries']) == 2
    assert sum(allowed for _, allowed in retry.queries) == 1


def test_real_pyobjc_nsstring_account_can_migrate_on_macos(tmp_path):
    import sys
    if sys.platform != 'darwin':
        pytest.skip('需要原生 macOS PyObjC')
    foundation = pytest.importorskip('Foundation')
    account = foundation.NSString.stringWithString_('synthetic-pyobjc-account')
    assert isinstance(account, str)
    native = Native(legacy={LEGACY_SERVICES[0]: {account: 'synthetic-pyobjc-value'}})
    store = LocalCredentialStore(tmp_path)
    report = migrate_credentials(store=store, reader_factory=lambda: NativeCredentialReader(native))
    assert report['ok'] and migration_status(store)['completed']
    assert load(store)['entries'][credential_id(LEGACY_SERVICES[0], str(account))]['account'] == str(account)


def test_cli_report_preserves_chinese_error_with_non_utf8_default_locale(tmp_path, monkeypatch):
    import os
    import sys
    from sjtu_learning_assistant import credential_migration
    real_fdopen = os.fdopen
    def non_utf8_default(fd, mode='r', *args, **kwargs):
        if 'b' not in mode and 'encoding' not in kwargs:
            kwargs['encoding'] = 'cp1252'
        return real_fdopen(fd, mode, *args, **kwargs)
    monkeypatch.setattr(os, 'fdopen', non_utf8_default)
    report = dict(ok=False, state='source_unavailable', error='合成迁移失败；原配置保留。')
    monkeypatch.setattr(credential_migration, 'migrate_credentials', lambda **kwargs: report.copy())
    monkeypatch.setattr(sys, 'stdout', None)
    output = tmp_path / 'migration-report.json'
    assert credential_migration.main(('--output', str(output))) == 1
    assert json.loads(output.read_text(encoding='utf-8')) == report


def test_service_enumeration_failure_reports_unknown_accounts_and_survives_receipt_roundtrip(tmp_path):
    service = LEGACY_SERVICES[0]
    class EnumerationDenied(Native):
        def SecItemCopyMatching(self, query, out):
            if query.get('attributes') and query.get('service') == service:
                self.queries.append((dict(query), self.allowed))
                return -25293, None
            return super().SecItemCopyMatching(query, out)
    native = EnumerationDenied(legacy={service: {'one': 'one', 'two': 'two', 'three': 'three'}})
    store = LocalCredentialStore(tmp_path)
    report = migrate_credentials(store=store, reader_factory=lambda: NativeCredentialReader(native))
    assert not report['ok'] and report['partial_migration']
    assert report['pending_entry_count'] is None
    assert report['known_pending_entry_count'] == 0
    assert report['pending_service_count'] == 1
    assert report['pending_entry_count_known'] is False
    status = migration_status(store)
    assert status['pending_entry_count'] is None
    assert status['pending_service_count'] == 1
    assert status['pending_entry_count_known'] is False
    assert service not in load(store)['legacy_scanned']


def test_legacy_migration_receipt_with_integer_pending_count_is_still_readable(tmp_path):
    store = LocalCredentialStore(tmp_path)
    save(store, document())
    store.set_password(*MIGRATION_KEY, json.dumps(dict(version=1, state='authorization_required', pending_entry_count=3)))
    status = migration_status(store)
    assert status['state'] == 'authorization_required' and status['pending_entry_count'] == 3
    assert status['pending_entry_count_known'] is False
