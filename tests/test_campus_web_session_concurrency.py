"""多个独立native store共享单账户加密缓存，清除不会被迟到回调撤销。"""
import multiprocessing
from concurrent.futures import ThreadPoolExecutor
import threading

from cryptography.fernet import Fernet

from sjtu_learning_assistant.campus_web_session import CampusSessionCache


def cookie(site, name='SESSION', **changes):
    return dict(name=name,domain=site+'.sjtu.edu.cn',path='/',value='synthetic-'+site,
        secure=True,http_only=True,expires=None) | changes


def writer(root,key,barrier,site,results):
    cache=CampusSessionCache(root,'default',key_provider=lambda _:key)
    cache.load();barrier.wait(timeout=5)
    results.put(cache.save([cookie(site)]))


def test_independent_instances_merge_thread_checkpoints_without_lost_sites(tmp_path):
    key=Fernet.generate_key();barrier=threading.Barrier(2,timeout=3)
    caches=[CampusSessionCache(tmp_path,'default',key_provider=lambda _:key) for _ in range(2)]
    def save(index):
        caches[index].load();barrier.wait()
        return caches[index].save([cookie(('libspace','translate')[index])])
    with ThreadPoolExecutor(max_workers=2) as pool: assert all(pool.map(save,range(2)))
    assert {r['domain'] for r in caches[0].load()}=={'libspace.sjtu.edu.cn','translate.sjtu.edu.cn'}
    assert b'synthetic' not in caches[0].path.read_bytes()


def test_separate_processes_use_disk_lock_and_keep_both_sites(tmp_path):
    ctx=multiprocessing.get_context('spawn');barrier=ctx.Barrier(2);results=ctx.Queue();key=Fernet.generate_key()
    children=[ctx.Process(target=writer,args=(str(tmp_path),key,barrier,site,results)) for site in ('libspace','translate')]
    for child in children:child.start()
    for child in children:
        child.join(timeout=10)
        if child.is_alive():child.terminate();child.join(timeout=2)
        assert child.exitcode==0
    assert results.get(timeout=2) is True and results.get(timeout=2) is True
    cache=CampusSessionCache(tmp_path,'default',key_provider=lambda _:key)
    assert {r['domain'] for r in cache.load()}=={'libspace.sjtu.edu.cn','translate.sjtu.edu.cn'}


def test_clear_epoch_blocks_preexisting_other_instance_and_load_rearms_generation(tmp_path):
    key=Fernet.generate_key();a=CampusSessionCache(tmp_path,'default',key_provider=lambda _:key)
    assert a.save([cookie('libspace')])
    b=CampusSessionCache(tmp_path,'default',key_provider=lambda _:key);b.load();generation=b.generation
    a.clear()
    assert a.account_epoch()==b.account_epoch()==1
    assert not b.save([cookie('translate')],generation=generation)
    assert not a.path.exists()
    assert b.load()==[] and b.generation>generation
    assert not b.save([cookie('translate')],generation=generation)
    assert b.save([cookie('translate')],generation=b.generation)
    assert [r['domain'] for r in a.load()]==['translate.sjtu.edu.cn']


def test_cached_cookie_age_is_not_extended_by_another_context_checkpoint(tmp_path):
    key=Fernet.generate_key();clock=[10000.0]
    a=CampusSessionCache(tmp_path,'default',key_provider=lambda _:key,clock=lambda:clock[0])
    assert a.save([cookie('libspace')])
    clock[0]+=86000
    b=CampusSessionCache(tmp_path,'default',key_provider=lambda _:key,clock=lambda:clock[0])
    assert b.save([cookie('libspace'),cookie('translate')])
    assert next(r for r in b.rows if r['domain'].startswith('libspace'))['captured_at']==10000
    clock[0]+=500
    assert b.save([cookie('translate')])
    assert [r['domain'] for r in b.load()]==['translate.sjtu.edu.cn']


def test_explicit_expired_cookie_removes_only_its_key_and_latest_value_wins(tmp_path):
    key=Fernet.generate_key();a=CampusSessionCache(tmp_path,'default',key_provider=lambda _:key,clock=lambda:10000)
    b=CampusSessionCache(tmp_path,'default',key_provider=lambda _:key,clock=lambda:10000)
    assert a.save([cookie('libspace'),cookie('translate')])
    assert b.save([cookie('libspace',value='synthetic-new')])
    assert a.save([cookie('libspace')])
    assert next(r for r in a.load() if r['domain'].startswith('libspace'))['value']=='synthetic-libspace'
    assert b.save([cookie('libspace',expires=9999)])
    assert [r['domain'] for r in b.load()]==['translate.sjtu.edu.cn']


def test_same_path_instances_share_process_disk_lock(tmp_path):
    from sjtu_learning_assistant.campus_web_session import _session_disk_lock
    assert _session_disk_lock(tmp_path / 'state.lock') is _session_disk_lock(tmp_path / 'state.lock')


def test_clear_uses_no_key_and_profile_epoch_is_isolated(tmp_path):
    def denied(_):raise AssertionError('clear must not acquire encryption credential')
    a=CampusSessionCache(tmp_path,'default',key_provider=denied)
    b=CampusSessionCache(tmp_path,'secondary',key_provider=denied)
    a.clear();a.clear()
    assert a.account_epoch()==2 and b.account_epoch()==0
