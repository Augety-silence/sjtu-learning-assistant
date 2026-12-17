from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import pytest
from sjtu_learning_assistant.local_credential_store import LocalCredentialStore, LocalCredentialError
from sjtu_learning_assistant.unified_keychain import UnifiedKeychain, SERVICE, ACCOUNT, empty_document, credential_id, MCP_SERVICE

def test_fresh_process_reads_encrypted_values_without_keychain(tmp_path):
    store=LocalCredentialStore(tmp_path)
    store.set_password('service','account','synthetic-secret')
    assert b'synthetic-secret' not in store.path.read_bytes()
    script="from sjtu_learning_assistant.local_credential_store import LocalCredentialStore;import sys;assert LocalCredentialStore(sys.argv[1]).get_password('service','account')=='synthetic-secret';print('ok')"
    result=subprocess.run([sys.executable,'-c',script,str(tmp_path)],capture_output=True,text=True,check=True)
    assert result.stdout.strip()=='ok'
    assert LocalCredentialStore(tmp_path).get_password('service','account')=='synthetic-secret'

def test_concurrent_connections_merge_and_update(tmp_path):
    def save(i):LocalCredentialStore(tmp_path).set_password('service',str(i),'synthetic-'+str(i))
    with ThreadPoolExecutor(max_workers=8) as pool:list(pool.map(save,range(20)))
    store=LocalCredentialStore(tmp_path)
    assert all(store.get_password('service',str(i))=='synthetic-'+str(i) for i in range(20))
    store.set_password('service','0','updated')
    store.delete_password('service','1')
    assert store.get_password('service','0')=='updated' and store.get_password('service','1') is None

def test_corrupt_ciphertext_does_not_overwrite_credentials(tmp_path):
    store=LocalCredentialStore(tmp_path);store.set_password(MCP_SERVICE,'a','original')
    corrupt=b'corrupted';store.path.write_bytes(corrupt)
    with pytest.raises(LocalCredentialError):store.set_password(MCP_SERVICE,'a','replacement')
    assert store.path.read_bytes()==corrupt


def test_failed_stream_creation_closes_descriptor_and_preserves_old_file(tmp_path, monkeypatch):
    store = LocalCredentialStore(tmp_path)
    store.set_password('service', 'account', 'synthetic-original')
    original = store.path.read_bytes()
    fdopen = os.fdopen
    descriptors = []
    def fail_write(fd, mode, **kwargs):
        if mode == 'wb':
            descriptors.append(fd)
            raise OSError('synthetic-private-detail')
        return fdopen(fd, mode, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(os, 'fdopen', fail_write)
        with pytest.raises(LocalCredentialError):
            store.set_password('service', 'account', 'synthetic-new')
    assert len(descriptors) == 1
    with pytest.raises(OSError):
        os.fstat(descriptors[0])
    assert store.path.read_bytes() == original
    assert list(store.directory.glob('.credentials-*')) == []
    store.set_password('service', 'account', 'synthetic-after-retry')
    assert store.get_password('service', 'account') == 'synthetic-after-retry'


@pytest.mark.parametrize('winerror', (32, 33, 5))
def test_windows_sharing_violation_has_bounded_retry_but_denial_is_immediate(tmp_path, monkeypatch, winerror):
    store = LocalCredentialStore(tmp_path)
    store.set_password('service', 'account', 'synthetic-original')
    original = store.path.read_bytes()
    replace = os.replace
    attempts = []
    def occupied(source, destination):
        attempts.append(1)
        if len(attempts) < 3 or winerror == 5:
            error = PermissionError('synthetic-private-error')
            error.winerror = winerror
            raise error
        return replace(source, destination)
    monkeypatch.setattr(os, 'replace', occupied)
    if winerror == 5:
        with pytest.raises(LocalCredentialError) as error:
            store.set_password('service', 'account', 'synthetic-new')
        assert error.value.reason == 'permission_denied'
        assert attempts == [1]
        assert store.path.read_bytes() == original
    else:
        store.set_password('service', 'account', 'synthetic-new')
        assert len(attempts) == 3
        assert store.get_password('service', 'account') == 'synthetic-new'


def test_real_external_lock_times_out_and_is_released(tmp_path):
    from sjtu_learning_assistant.local_file_lock import exclusive_file_lock
    path = tmp_path / 'synthetic.lock'
    script = "import os,sys;from sjtu_learning_assistant.local_file_lock import exclusive_file_lock;fd=os.open(sys.argv[1],os.O_CREAT|os.O_RDWR,0o600)\nwith exclusive_file_lock(fd):\n print('ready',flush=True);sys.stdin.readline()\nos.close(fd)"
    child = subprocess.Popen([sys.executable, '-c', script, str(path)], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    fd = None
    try:
        assert child.stdout.readline().strip() == 'ready'
        fd = os.open(path, os.O_RDWR)
        with pytest.raises(TimeoutError):
            with exclusive_file_lock(fd, timeout=0.1):
                pytest.fail('occupied lock was acquired')
        child.communicate('\n', timeout=10)
        assert child.returncode == 0
        with exclusive_file_lock(fd, timeout=0.1):
            pass
    finally:
        if fd is not None:
            os.close(fd)
        if child.poll() is None:
            child.kill()
        child.communicate(timeout=10)

def test_missing_or_changed_key_preserves_encrypted_file(tmp_path):
    store=LocalCredentialStore(tmp_path);store.set_password(MCP_SERVICE,'a','original');before=store.path.read_bytes()
    store.key_path.unlink()
    with pytest.raises(LocalCredentialError):store.get_password(MCP_SERVICE,'a')
    with pytest.raises(LocalCredentialError):store.set_password(MCP_SERVICE,'a','new')
    assert store.path.read_bytes()==before and not store.key_path.exists()

@pytest.mark.skipif(os.name!='posix',reason='POSIX metadata')
def test_symlink_and_open_permissions_are_rejected(tmp_path):
    store=LocalCredentialStore(tmp_path);store.set_password(MCP_SERVICE,'a','original')
    assert store.directory.stat().st_mode&0o777==0o700
    assert store.key_path.stat().st_mode&0o777==0o600
    assert store.path.stat().st_mode&0o777==0o600
    store.key_path.chmod(0o644)
    with pytest.raises(LocalCredentialError):store.get_password(MCP_SERVICE,'a')
    store.key_path.chmod(0o600)
    outside=tmp_path/'outside';store.key_path.rename(outside);store.key_path.symlink_to(outside)
    with pytest.raises(LocalCredentialError):store.get_password(MCP_SERVICE,'a')
    with pytest.raises(LocalCredentialError):store.set_password(MCP_SERVICE,'a','new')

def test_unified_store_start_and_retry_do_not_scan_native_keychain(tmp_path):
    local=LocalCredentialStore(tmp_path)
    doc=empty_document();doc['entries'][credential_id(MCP_SERVICE,'a')]=dict(service=MCP_SERVICE,account='a',value='synthetic')
    local.set_password(SERVICE,ACCOUNT,json.dumps(doc))
    unified=UnifiedKeychain(local,lock_path=tmp_path/'unified.lock')
    assert unified.initialize(retry=True,interactive=True,migrate_interactively=True)['state']=='ready'
    assert unified.get_password(MCP_SERVICE,'a')=='synthetic'
    unified.set_password(MCP_SERVICE,'a','updated')
    fresh=UnifiedKeychain(LocalCredentialStore(tmp_path))
    assert fresh.get_password(MCP_SERVICE,'a')=='updated'

def test_default_backend_uses_local_file_when_os_keychain_is_unavailable(tmp_path,monkeypatch):
    import sjtu_learning_assistant.database as database
    import sjtu_learning_assistant.native_asr_keychain as native
    monkeypatch.setattr(database,'APP_SUPPORT_DIR',tmp_path)
    def blocked(*a,**kw):raise AssertionError('system keychain must not be opened')
    monkeypatch.setattr(native.NativeASRKeychain,'__init__',blocked)
    unified=UnifiedKeychain()
    assert unified.initialize()['state']=='ready' and unified.native.uses_local_store
    unified.set_password(MCP_SERVICE,'a','synthetic')
    assert UnifiedKeychain().get_password(MCP_SERVICE,'a')=='synthetic'


def test_independent_process_writers_preserve_all_entries(tmp_path):
    script = "from sjtu_learning_assistant.local_credential_store import LocalCredentialStore;import sys;LocalCredentialStore(sys.argv[1]).set_password('process',sys.argv[2],'synthetic-value')"
    processes = [subprocess.Popen([sys.executable, '-c', script, str(tmp_path), str(i)],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE) for i in range(8)]
    for process in processes:
        _, error = process.communicate(timeout=60)
        assert process.returncode == 0, error.decode(errors='replace')
    store = LocalCredentialStore(tmp_path)
    assert all(store.get_password('process', str(i)) == 'synthetic-value' for i in range(8))


@pytest.mark.parametrize('operation', ('set', 'compare_and_set'))
def test_entry_limit_rejects_new_credentials_without_losing_existing_values(tmp_path, operation):
    store = LocalCredentialStore(tmp_path)
    # 使用现有加密格式准备支持容量上限的合成数据。
    entries = {}
    for index in range(1024):
        account = str(index)
        entries[store._id('synthetic-service', account)] = dict(
            service='synthetic-service', account=account, value='synthetic-value')
    with store.lock, store._locked():
        store._write(dict(version=1, entries=entries))
    before = store.path.read_bytes()
    with pytest.raises(LocalCredentialError):
        if operation == 'set':
            store.set_password('synthetic-service', 'overflow', 'synthetic-new-value')
        else:
            store.compare_and_set_passwords(
                {('synthetic-service', '0'): 'synthetic-value'},
                {('synthetic-service', '0'): 'synthetic-updated-value',
                 ('synthetic-service', 'overflow'): 'synthetic-new-value'})
    assert store.path.read_bytes() == before
    fresh = LocalCredentialStore(tmp_path)
    assert fresh.get_password('synthetic-service', '0') == 'synthetic-value'
    assert fresh.get_password('synthetic-service', '1023') == 'synthetic-value'
    assert fresh.get_password('synthetic-service', 'overflow') is None
    store.set_password('synthetic-service', '0', 'synthetic-updated-value')
    assert fresh.get_password('synthetic-service', '0') == 'synthetic-updated-value'


def test_linked_ancestor_cannot_redirect_local_credentials(tmp_path):
    outside = tmp_path / 'outside'
    outside.mkdir()
    linked = tmp_path / 'linked-parent'
    linked.symlink_to(outside, target_is_directory=True)
    with pytest.raises(LocalCredentialError):
        LocalCredentialStore(linked / 'app-root').set_password('synthetic', 'account', 'synthetic-value')
    assert not (outside / 'app-root').exists()


def test_ancestor_replaced_after_store_creation_is_not_followed(tmp_path):
    parent = tmp_path / 'parent'
    parent.mkdir()
    store = LocalCredentialStore(parent / 'app-root')
    outside = tmp_path / 'outside'
    outside.mkdir()
    parent.rmdir()
    parent.symlink_to(outside, target_is_directory=True)
    with pytest.raises(LocalCredentialError):
        store.set_password('synthetic', 'account', 'synthetic-value')
    assert not (outside / 'app-root').exists()


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS system aliases')
def test_macos_tmp_system_alias_is_normalized_and_remains_usable(tmp_path):
    import tempfile
    with tempfile.TemporaryDirectory(dir='/tmp') as temporary:
        store = LocalCredentialStore(Path(temporary) / 'app-root')
        store.set_password('synthetic', 'account', 'synthetic-value')
        assert store.get_password('synthetic', 'account') == 'synthetic-value'
        assert store.directory == (Path(temporary).resolve() / 'app-root/local-config')
