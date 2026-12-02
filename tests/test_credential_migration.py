import json
from concurrent.futures import ThreadPoolExecutor
import pytest
from sjtu_learning_assistant.credential_migration import (
    ACCOUNT, SERVICE, APPLICATION_SERVICES, DOCUMENT_KEY, LEGACY_SERVICES,
    MCP_SERVICE, MIGRATION_KEY, MigrationError, NativeCredentialReader,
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
    assert len(result['entries'])==2 and reader.interactive_query_used
    assert sum(allowed for q,allowed in native.queries)==1
    assert all(q.get('ui')=='fail' for q,allowed in native.queries[1:])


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
    (True,'not_started','migration_required',False),
    (True,'authorization_required','ready',True),
])
def test_desktop_startup_and_explicit_migration_use_distinct_authorization_paths(monkeypatch,explicit,pending_state,initialized_state,expected_authorization):
    import ast
    from pathlib import Path
    from types import SimpleNamespace
    import sjtu_learning_assistant.credential_migration as migration
    import sjtu_learning_assistant.unified_keychain as unified
    tree=ast.parse((Path(__file__).parents[1]/'desktop_app.py').read_text())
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
