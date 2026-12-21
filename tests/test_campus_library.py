"""结构化图书馆能力的参数、本人预检与未知写持久去重回归。"""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import subprocess
import shutil
import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from sjtu_learning_assistant.campus_library import LibraryService
from sjtu_learning_assistant.campus_web import CampusWebError


def prepared():
    return dict(date='2026-12-25',start_time='08:00',end_time='09:00',seat='SYN-01',seat_id='100',
                area='合成东区',area_id='35',revision='a'*24,owner_fingerprint='b'*64)


def service(tmp_path, output):
    calls=[]
    def rpc(site,profile,command,**kwargs):
        calls.append((site,profile,deepcopy(command)))
        if isinstance(output, Exception):raise output
        return deepcopy(output)
    web=SimpleNamespace(status=lambda:dict(states=[dict(site='library_seat',profile='default',phase='loaded')]),rpc=rpc)
    return LibraryService(tmp_path,lambda:web),calls,web


@pytest.mark.parametrize('args',[
    dict(date='2026-02-30'),dict(page=0),dict(limit=51),dict(booking_id='anything'),dict(script='x'),
    dict(date='2026-12-25',start_time='25:00'),dict(seat='bad\nseat'),dict(page=True),
])
def test_query_validation_precedes_network(tmp_path,args):
    adapter,calls,_=service(tmp_path,{})
    with pytest.raises(CampusWebError):adapter.query(**args)
    assert not calls


def test_query_fixed_channel_and_top_level_credentials_are_removed(tmp_path):
    adapter,calls,_=service(tmp_path,dict(status='ready',verified=True,items=[],complete_verified=True,
        absence_verified=True,token='synthetic',cookie='synthetic',auth_verified=True))
    result=adapter.query(booking_id='1234567',date='2026-12-25')
    assert calls[0][0]=='library_seat' and calls[0][2]['operation']=='library_request'
    assert result['source']=='library_platform_api' and result['queried_at']
    assert result['booking_id']=='1234567' and result['date']=='2026-12-25'
    assert result['absence_verified'] and 'token' not in result and 'cookie' not in result


def test_query_target_cannot_be_replaced_by_raw_response(tmp_path):
    adapter,_,_=service(tmp_path,dict(status='ready',verified=True,items=[],booking_id='9999999',date='2026-01-01'))
    result=adapter.query(booking_id='1234567',date='2026-12-25')
    assert result['booking_id']=='1234567' and result['date']=='2026-12-25'


def test_prepare_cancel_requires_unique_actual_owned_cancellable_target(tmp_path):
    item=dict(prepared(),booking_id='1234567',cancellable=True)
    adapter,calls,_=service(tmp_path,dict(status='ready',verified=True,items=[item]))
    result=adapter.prepare_cancel(booking_id='1234567',seat='SYN-01')
    assert result['revision']=='a'*24 and result['date']=='2026-12-25'
    assert calls[0][2]['action']=='bookings'
    with pytest.raises(CampusWebError):adapter.prepare_cancel(booking_id='1234567',seat='other')


@pytest.mark.parametrize('items',[
    [],[dict(prepared(),booking_id='1234567',cancellable=False)],
    [dict(prepared(),booking_id='1234567',cancellable=True)]*2,
])
def test_cancel_prepare_never_writes_for_missing_ineligible_or_ambiguous_target(tmp_path,items):
    adapter,calls,_=service(tmp_path,dict(status='ready',verified=True,items=items))
    with pytest.raises(CampusWebError):adapter.prepare_cancel(booking_id='1234567')
    assert all(call[2]['action']=='bookings' for call in calls)


def test_prepare_reserve_requires_real_available_exact_seat(tmp_path):
    item=dict(prepared(),available=True)
    adapter,calls,_=service(tmp_path,dict(status='ready',verified=True,items=[item]))
    result=adapter.prepare_reserve(date='2026-12-25',start_time='08:00',end_time='09:00',seat='SYN-01')
    assert result['seat_id']=='100' and calls[0][2]['action']=='availability'
    with pytest.raises(CampusWebError):adapter.prepare_reserve(date='2026-12-25',start_time='08:00',end_time='09:00',seat='SYN-01',revision='c'*24)


@pytest.mark.parametrize('area_id',['36','99'])
def test_prepare_accepts_alias_only_from_verified_unique_official_menu_resolution(tmp_path,area_id):
    item=dict(prepared(),area='B200-中区（M）',area_id=area_id,available=True)
    output=dict(status='ready',verified=True,items=[item],areas=[dict(area=item['area'],area_id=area_id)],
        area_resolution=dict(requested='B200中区',area=item['area'],area_id=area_id,source='official_menu',verified=True,matched_by='normalized_alias'))
    adapter,calls,_=service(tmp_path,output)
    result=adapter.prepare_reserve(date=item['date'],start_time=item['start_time'],end_time=item['end_time'],seat=item['seat'],area='B200中区')
    assert result['area']==item['area'] and result['area_id']==area_id
    assert all(call[2]['action']=='availability' for call in calls)


@pytest.mark.parametrize('change',['source','unverified','requested','missing_menu','duplicate_menu','wrong_area_id','explicit_other_id'])
def test_alias_metadata_cannot_expand_or_replace_the_user_target(tmp_path,change):
    item=dict(prepared(),area='B200-中区（M）',area_id='36',available=True)
    resolution=dict(requested='B200中区',area=item['area'],area_id=item['area_id'],source='official_menu',verified=True)
    output=dict(status='ready',verified=True,items=[item],areas=[dict(area=item['area'],area_id=item['area_id'])],area_resolution=resolution)
    if change=='source':resolution['source']='model_guess'
    if change=='unverified':resolution['verified']=False
    if change=='requested':resolution['requested']='其他中区'
    if change=='missing_menu':output['areas']=[]
    if change=='duplicate_menu':output['areas']*=2
    if change=='wrong_area_id':resolution['area_id']='999'
    arguments=dict(date=item['date'],start_time=item['start_time'],end_time=item['end_time'],seat=item['seat'],area='B200中区')
    if change=='explicit_other_id':arguments['area_id']='35'
    adapter,calls,_=service(tmp_path,output)
    with pytest.raises(CampusWebError):adapter.prepare_reserve(**arguments)
    assert all(call[2]['action']=='availability' for call in calls)


def test_personal_overlap_is_read_diagnostic_and_unknown_official_reason_remains_unknown(tmp_path):
    item=dict(prepared(),available=True)
    check=dict(source='application_precheck',records_verified=True,official_rule_verified=False,decision='informational',state='overlap_detected',
        overlapping_bookings=[dict(booking_id='7654321',date=item['date'],start_time='08:30',end_time='22:14',seat='OTHER-030',token='private-token')],
        token='private-token')
    adapter,calls,web=service(tmp_path,dict(status='ready',verified=True,items=[item],personal_booking_check=check))
    query=adapter.query(action='availability',date=item['date'],start_time=item['start_time'],end_time=item['end_time'])
    assert query['items'][0]['available'] is True and query['personal_booking_check']['state']=='overlap_detected'
    assert query['personal_booking_check']['official_rule_verified'] is False
    assert 'private-token' not in json.dumps(query)
    assert adapter.prepare_reserve(**prepared())['seat']=='SYN-01'
    assert all(call[2]['action']=='availability' for call in calls)
    web.rpc=lambda *args,**kwargs:dict(status='failed',verified=False,submitted=True,rejection_verified=True,official_code=1,
        reason_code='official_reason_unavailable',reason_source='official_response',message='官网明确拒绝本次请求，尚未获得可展示的具体业务原因。')
    result=adapter.reserve(request_id='1'*32,**prepared())
    assert result['reason_code']=='official_reason_unavailable' and result['official_code']==1
    assert result['rejection_verified'] is True and result['submitted'] is True


def test_unknown_write_reopen_and_new_request_revision_only_reconcile_same_target(tmp_path):
    adapter,calls,web=service(tmp_path,CampusWebError('lost',category='timeout'))
    first=adapter.reserve(request_id='1'*32,**prepared())
    assert first['status']=='unknown'
    output=dict(status='unknown',verified=False,action='reconcile')
    web.rpc=lambda site,profile,command,**kwargs:calls.append((site,profile,deepcopy(command))) or output
    reopened=LibraryService(tmp_path,lambda:web)
    changed=dict(prepared(),revision='d'*24)
    second=reopened.reserve(request_id='2'*32,**changed)
    assert second['status']=='unknown'
    assert [row[2]['action'] for row in calls]==['reserve','reconcile','reconcile']
    assert calls[-1][2]['revision']=='a'*24  # Restart uses the persisted original command.


def test_lost_write_recovers_verified_awaiting_review_without_replaying_write(tmp_path):
    adapter,calls,web=service(tmp_path,CampusWebError('response lost after creation',category='timeout'))
    assert adapter.reserve(request_id='1'*32,**prepared())['status']=='unknown'
    recovered=dict(status='verified',verified=True,submitted=True,reserved=False,
                   business_status='awaiting_review',booking_id='1234567',complete_verified=True,**prepared())
    def read_only(site,profile,command,**kwargs):
        calls.append((site,profile,deepcopy(command)))
        assert command['action']=='reconcile' and command['write_action']=='reserve'
        return deepcopy(recovered)
    web.rpc=read_only
    reopened=LibraryService(tmp_path,lambda:web)
    result=reopened.reserve(request_id='2'*32,**prepared())
    assert result['action']=='reserve' and result['status']=='verified' and result['verified']
    assert result['submitted'] and not result['reserved'] and result['business_status']=='awaiting_review'
    assert result['booking_id']=='1234567' and result['complete_verified']
    assert reopened.reserve(request_id='3'*32,**prepared())['business_status']=='awaiting_review'
    assert [row[2]['action'] for row in calls]==['reserve','reconcile','reconcile','reconcile']


def test_verified_success_is_persisted_and_not_replayed(tmp_path):
    adapter,calls,web=service(tmp_path,dict(status='verified',verified=True,reserved=True,booking_id='1234567'))
    first=adapter.reserve(request_id='1'*32,**prepared())
    reopened=LibraryService(tmp_path,lambda:web)
    assert reopened.reserve(request_id='2'*32,**prepared())['reserved'] is True
    assert [row[2]['action'] for row in calls]==['reserve','reconcile']
    with pytest.raises(CampusWebError):reopened.reserve(request_id='1'*32,**dict(prepared(),seat='other'))


def test_proven_preflight_failure_releases_claim_and_verified_receipt_is_rechecked(tmp_path):
    adapter,calls,web=service(tmp_path,dict(status='failed',verified=False,submitted=False,category='rate_limited'))
    assert adapter.reserve(request_id='1'*32,**prepared())['submitted'] is False
    web.rpc=lambda site,profile,command,**kwargs:calls.append((site,profile,deepcopy(command))) or dict(status='verified',verified=True,reserved=True)
    assert adapter.reserve(request_id='2'*32,**prepared())['reserved'] is True
    web.rpc=lambda site,profile,command,**kwargs:calls.append((site,profile,deepcopy(command))) or dict(status='unknown',verified=False,reserved=False)
    assert adapter.reserve(request_id='3'*32,**prepared())['reserved'] is False
    assert [row[2]['action'] for row in calls]==['reserve','reserve','reconcile']


def test_unverified_business_success_is_downgraded(tmp_path):
    adapter,_,_=service(tmp_path,dict(status='applied',verified=False,reserved=True,booking_id='1234567'))
    result=adapter.reserve(request_id='1'*32,**prepared())
    assert result['status']=='unknown' and not result['reserved']


def test_no_write_without_prepared_freshness_and_owner(tmp_path):
    adapter,calls,_=service(tmp_path,{})
    raw=prepared();raw.pop('owner_fingerprint')
    with pytest.raises(CampusWebError):adapter.reserve(request_id='1'*32,**raw)
    assert not calls


def test_prepare_keeps_exact_ids_and_area_in_second_availability_query(tmp_path):
    item=dict(prepared(),seat='LB2-M-001',seat_id='3494',area_id='36',area='合成西区',available=True)
    adapter,calls,_=service(tmp_path,dict(status='ready',verified=True,items=[item]))
    result=adapter.prepare_reserve(date=item['date'],start_time='08:00',end_time='09:00',
                                   seat=item['seat'],seat_id='3494',area_id='36')
    assert calls[0][2]['seat_id']=='3494' and calls[0][2]['area_id']=='36'
    assert result['area']=='合成西区' and result['seat_id']=='3494' and result['area_id']=='36'


def test_same_named_seats_are_resolved_only_by_exact_ids(tmp_path):
    item=dict(prepared(),available=True)
    other=dict(item,seat_id='101',area_id='36',area='合成西区')
    adapter,_,_=service(tmp_path,dict(status='ready',verified=True,items=[item,other]))
    result=adapter.prepare_reserve(date=item['date'],start_time='08:00',end_time='09:00',
                                   seat=item['seat'],seat_id='101',area_id='36')
    assert result['seat_id']=='101' and result['area_id']=='36'
    with pytest.raises(CampusWebError):
        adapter.prepare_reserve(date=item['date'],start_time='08:00',end_time='09:00',
                                seat=item['seat'],seat_id='101',area_id='35')


@pytest.mark.parametrize('available',(False,0,1,'true','false',None))
def test_prepare_rejects_non_boolean_or_unavailable_state_without_writing(tmp_path,available):
    item=dict(prepared(),available=available,availability_reasons=['所选时间与已有占用冲突'])
    adapter,calls,_=service(tmp_path,dict(status='ready',verified=True,items=[item]))
    with pytest.raises(CampusWebError,match='所选时间与已有占用冲突'):
        adapter.prepare_reserve(date=item['date'],start_time='08:00',end_time='09:00',seat=item['seat'])
    assert [call[2]['action'] for call in calls]==['availability']


def test_unknown_write_immediately_reconciles_and_persists_verified_result(tmp_path):
    adapter,calls,web=service(tmp_path,{})
    def rpc(site,profile,command,**kwargs):
        calls.append((site,profile,deepcopy(command)))
        if command['action']=='reserve':
            raise CampusWebError('synthetic response lost',category='timeout')
        assert command['action']=='reconcile'
        return dict(status='verified',verified=True,reserved=True,booking_id='1234567',**prepared())
    web.rpc=rpc
    result=adapter.reserve(request_id='1'*32,**prepared())
    assert result['status']=='verified' and result['reserved'] and result['action']=='reserve'
    with sqlite3.connect(adapter.path) as db:
        saved=json.loads(db.execute('SELECT result FROM operations').fetchone()[0])
    assert saved['reserved'] is True
    reopened=LibraryService(tmp_path,lambda:web)
    assert reopened.reserve(request_id='2'*32,**prepared())['reserved']
    assert [call[2]['action'] for call in calls]==['reserve','reconcile','reconcile']


def test_unknown_write_empty_or_failed_get_never_releases_durable_claim(tmp_path):
    adapter,calls,web=service(tmp_path,{})
    def rpc(site,profile,command,**kwargs):
        calls.append((site,profile,deepcopy(command)))
        if command['action']=='reserve':
            return dict(status='unknown',verified=False,category='timeout')
        return dict(status='failed',verified=False,submitted=False,complete_verified=True,items=[])
    web.rpc=rpc
    assert adapter.reserve(request_id='1'*32,**prepared())['status']=='unknown'
    reopened=LibraryService(tmp_path,lambda:web)
    assert reopened.reconcile(action='reserve',request_id='1'*32,**prepared())['status']=='unknown'
    assert reopened.reserve(request_id='2'*32,**prepared())['status']=='unknown'
    with sqlite3.connect(adapter.path) as db:
        assert db.execute('SELECT COUNT(*) FROM operations').fetchone()[0]==1
    assert [call[2]['action'] for call in calls]==['reserve','reconcile','reconcile','reconcile']


def test_explicit_reconcile_only_reads_and_does_not_register_new_write(tmp_path):
    adapter,calls,_=service(tmp_path,dict(status='unknown',verified=False,complete_verified=True,items=[]))
    assert adapter.reconcile(action='reserve',**prepared())['status']=='unknown'
    with sqlite3.connect(adapter.path) as db:
        assert db.execute('SELECT COUNT(*) FROM operations').fetchone()[0]==0
    assert [call[2]['action'] for call in calls]==['reconcile']


def test_legacy_unknown_row_is_preserved_by_read_only_recovery(tmp_path):
    directory=tmp_path/'library-capabilities'
    directory.mkdir()
    target=prepared()
    with sqlite3.connect(directory/'operations.sqlite3') as db:
        db.execute('CREATE TABLE operations(identity TEXT PRIMARY KEY,scope TEXT NOT NULL,result TEXT NOT NULL)')
        db.execute('INSERT INTO operations VALUES(?,?,?)',('1'*32,LibraryService._scope('default','reserve',target),
                   json.dumps(dict(status='unknown',verified=False,category='rejected'))))
    adapter,calls,_=service(tmp_path,dict(status='unknown',verified=False,items=[],complete_verified=True))
    result=adapter.reconcile(action='reserve',request_id='1'*32,**target)
    assert result['status']=='unknown' and result['category']=='verification'
    assert '软件尚未确认' in result['message']
    adapter.reserve(request_id='2'*32,**target)
    assert [call[2]['action'] for call in calls]==['reconcile','reconcile']
    with sqlite3.connect(adapter.path) as db:
        assert db.execute('SELECT COUNT(*) FROM operations').fetchone()[0]==1
        original=json.loads(db.execute('SELECT result FROM operations').fetchone()[0])
        assert original['category']=='rejected' and original['status']=='unknown'


def test_explicit_server_rejection_is_retained_and_not_replayed(tmp_path):
    adapter,calls,web=service(tmp_path,dict(status='failed',verified=False,submitted=True,
        rejection_verified=True,official_code=77,category='rejected',message='官网拒绝：已达到预约次数或数量上限。'))
    first=adapter.reserve(request_id='1'*32,**prepared())
    assert first['status']=='failed' and first['rejection_verified'] and first['official_code']==77
    web.rpc=lambda site,profile,command,**kwargs:calls.append((site,profile,deepcopy(command))) or dict(status='unknown',verified=False)
    reopened=LibraryService(tmp_path,lambda:web)
    assert reopened.reserve(request_id='2'*32,**prepared())['status']=='unknown'
    assert [call[2]['action'] for call in calls]==['reserve','reconcile']


@pytest.fixture
def retry_adapter(tmp_path):
    adapter,calls,web=service(tmp_path,{})
    target=prepared()
    original=dict(status='unknown',verified=False,category='rejected',message='synthetic retained original unknown')
    with sqlite3.connect(adapter.path) as db:
        db.execute('INSERT INTO operations(identity,scope,result,command) VALUES(?,?,?,?)',
            ('1'*32,adapter._scope('default','reserve',target),json.dumps(original),json.dumps(target)))
    state=dict(posts=0,after='verified',available=True,read_overrides={},items=[],barrier=None,initial_reads=0)
    guard=threading.Lock()
    def empty():
        return dict(dict(status='unknown',verified=False,auth_verified=True,complete_verified=True,has_more=False,
                         coverage=dict(account_verified=True,begin_date=target['date'],end_date=target['date']),
                         items=deepcopy(state['items'])), **state['read_overrides'])
    def rpc(site,profile,command,**kwargs):
        calls.append((site,profile,deepcopy(command)))
        if command['action']=='availability':
            return dict(status='ready',verified=True,items=[dict(target,available=state['available'])])
        if command['action']=='reserve':
            with guard:
                state['posts']+=1
            if state['after']=='crash':
                raise SystemExit('synthetic crash after durable reservation')
            if state['after'] in {'unknown','recovered'}:
                raise CampusWebError('synthetic lost write',category='timeout')
            if state['after']=='rejected':
                return dict(status='failed',verified=False,submitted=True,rejection_verified=True,category='rejected')
            return dict(status='verified',verified=True,reserved=True,booking_id='1234567',**target)
        assert command['action']=='reconcile'
        with guard:
            initial=state['posts']==0
            state['initial_reads']+=int(initial)
            read_index=state['initial_reads']
        if initial:
            result=empty()
            if state['barrier'] is not None and read_index<=2:
                state['barrier'].wait(timeout=5)
            return result
        if state['after'] in {'verified','recovered'}:
            return dict(status='verified',verified=True,reserved=True,booking_id='1234567',**target)
        return empty()
    web.rpc=rpc
    def authorize(ref='library-user-retry-synthetic-20261220',**changes):
        return adapter.register_reserve_retry_authorization(authorization_ref=ref,original_request_id='1'*32,
                                                           trusted_host=True,**dict(target,**changes))
    return SimpleNamespace(adapter=adapter,calls=calls,web=web,target=target,state=state,authorize=authorize,original=original,root=tmp_path)


def test_retry_authorization_requires_trusted_host_and_registered_exact_target(retry_adapter):
    f=retry_adapter
    with pytest.raises(CampusWebError):
        f.adapter.register_reserve_retry_authorization(authorization_ref='synthetic-authority',original_request_id='1'*32,**f.target)
    with pytest.raises(CampusWebError):
        f.authorize(seat_id='101')
    with pytest.raises(CampusWebError):
        f.adapter.retry_reserve(authorization_nonce='a'*32,request_id='2'*32,**f.target)
    assert not f.calls


def test_stable_authorization_ref_returns_same_nonce_and_never_changes_target(retry_adapter):
    f=retry_adapter
    first=f.authorize()
    assert f.authorize()['authorization_nonce']==first['authorization_nonce']
    with pytest.raises(CampusWebError):
        f.authorize(start_time='09:00',end_time='10:00')
    with sqlite3.connect(f.adapter.path) as db:
        assert db.execute('SELECT COUNT(*) FROM retry_authorizations').fetchone()[0]==1
    assert not f.calls


@pytest.mark.parametrize('override',[
    dict(complete_verified=False),dict(auth_verified=False),dict(has_more=True),dict(status='failed'),
    dict(coverage={'account_verified':True,'begin_date':'2026-12-24','end_date':'2026-12-25'}),
])
def test_retry_requires_complete_authenticated_same_day_absence(retry_adapter,override):
    f=retry_adapter
    nonce=f.authorize()['authorization_nonce']
    f.state['read_overrides']=override
    with pytest.raises(CampusWebError,match='完整本人查询'):
        f.adapter.retry_reserve(authorization_nonce=nonce,request_id='2'*32,**f.target)
    assert f.state['posts']==0 and [call[2]['action'] for call in f.calls]==['reconcile']
    assert f.authorize()['status']=='authorized'


@pytest.mark.parametrize('change',({},dict(seat='RENAMED-SEAT'),dict(owner_fingerprint='c'*64),dict(seat_id=None)))
def test_retry_does_not_write_when_target_exists_or_owned_list_is_unverifiable(retry_adapter,change):
    f=retry_adapter
    nonce=f.authorize()['authorization_nonce']
    f.state['items']=[dict(f.target,**change)]
    with pytest.raises(CampusWebError):
        f.adapter.retry_reserve(authorization_nonce=nonce,request_id='2'*32,**f.target)
    assert f.state['posts']==0


def test_retry_rechecks_fresh_exact_ids_before_consuming_authorization(retry_adapter):
    f=retry_adapter
    nonce=f.authorize()['authorization_nonce']
    f.state['available']=False
    with pytest.raises(CampusWebError):
        f.adapter.retry_reserve(authorization_nonce=nonce,request_id='2'*32,**f.target)
    assert f.state['posts']==0 and f.authorize()['status']=='authorized'
    assert f.calls[-1][2]['seat_id']=='100' and f.calls[-1][2]['area_id']=='35'


def test_explicit_retry_writes_once_keeps_old_record_and_snapshot_and_replays_only_get(retry_adapter):
    f=retry_adapter
    nonce=f.authorize()['authorization_nonce']
    result=f.adapter.retry_reserve(authorization_nonce=nonce,request_id='2'*32,**f.target)
    assert result['reserved'] is True and result['attempt_id']=='2'*32
    with sqlite3.connect(f.adapter.path) as db:
        assert json.loads(db.execute('SELECT result FROM operations').fetchone()[0])==f.original
        assert json.loads(db.execute('SELECT original_result FROM retry_authorizations').fetchone()[0])==f.original
        assert db.execute('SELECT state FROM retry_authorizations').fetchone()[0]=='consumed'
        assert db.execute('SELECT COUNT(*) FROM reserve_retry_attempts').fetchone()[0]==1
    reopened=LibraryService(f.root,lambda:f.web)
    replay=reopened.retry_reserve(authorization_nonce=nonce,request_id='3'*32,**f.target)
    assert replay['reserved'] and replay['attempt_id']=='2'*32 and f.state['posts']==1
    assert f.authorize()['authorization_nonce']==nonce and f.authorize()['status']=='consumed'
    assert [call[2]['action'] for call in f.calls]==['reconcile','availability','reserve','reconcile']


def test_retry_lost_write_automatically_gets_verified_result_once(retry_adapter):
    f=retry_adapter
    f.state['after']='recovered'
    nonce=f.authorize()['authorization_nonce']
    result=f.adapter.retry_reserve(authorization_nonce=nonce,request_id='2'*32,**f.target)
    assert result['status']=='verified' and result['reserved'] and f.state['posts']==1
    assert [call[2]['action'] for call in f.calls]==['reconcile','availability','reserve','reconcile']


def test_retry_unknown_empty_get_remains_consumed_after_restart_and_normal_reserve(retry_adapter):
    f=retry_adapter
    f.state['after']='unknown'
    nonce=f.authorize()['authorization_nonce']
    assert f.adapter.retry_reserve(authorization_nonce=nonce,request_id='2'*32,**f.target)['status']=='unknown'
    reopened=LibraryService(f.root,lambda:f.web)
    assert reopened.retry_reserve(authorization_nonce=nonce,request_id='3'*32,**f.target)['status']=='unknown'
    assert reopened.reserve(request_id='4'*32,**f.target)['status']=='unknown'
    assert f.state['posts']==1 and f.authorize()['status']=='consumed'
    assert sum(call[2]['action']=='reserve' for call in f.calls)==1


def test_retry_crash_after_reservation_never_reposts_on_restart(retry_adapter):
    f=retry_adapter
    f.state['after']='crash'
    nonce=f.authorize()['authorization_nonce']
    with pytest.raises(SystemExit):
        f.adapter.retry_reserve(authorization_nonce=nonce,request_id='2'*32,**f.target)
    with sqlite3.connect(f.adapter.path) as db:
        assert db.execute('SELECT state FROM reserve_retry_attempts').fetchone()[0]=='sending'
    reopened=LibraryService(f.root,lambda:f.web)
    assert reopened.retry_reserve(authorization_nonce=nonce,request_id='3'*32,**f.target)['status']=='unknown'
    assert f.state['posts']==1 and f.authorize()['status']=='consumed'


def test_retry_explicit_rejection_keeps_consumed_nonce_and_history(retry_adapter):
    f=retry_adapter
    f.state['after']='rejected'
    nonce=f.authorize()['authorization_nonce']
    result=f.adapter.retry_reserve(authorization_nonce=nonce,request_id='2'*32,**f.target)
    assert result['status']=='failed' and result['rejection_verified']
    assert f.adapter.retry_reserve(authorization_nonce=nonce,request_id='3'*32,**f.target)['status']=='unknown'
    assert f.state['posts']==1
    with sqlite3.connect(f.adapter.path) as db:
        assert db.execute('SELECT COUNT(*) FROM reserve_retry_attempts').fetchone()[0]==1


@pytest.mark.parametrize('same_authorization',(True,False))
def test_concurrent_retry_instances_allow_only_one_post(retry_adapter,same_authorization):
    f=retry_adapter
    first=f.authorize()['authorization_nonce']
    second=first if same_authorization else f.authorize(ref='another-explicit-user-confirmation')['authorization_nonce']
    f.state['barrier']=threading.Barrier(2)
    other=LibraryService(f.root,lambda:f.web)
    def run(worker,nonce,request_id):
        try:
            return worker.retry_reserve(authorization_nonce=nonce,request_id=request_id,**f.target)
        except CampusWebError:
            return dict(status='blocked')
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending=[pool.submit(run,f.adapter,first,'2'*32),pool.submit(run,other,second,'3'*32)]
        results=[future.result(timeout=10) for future in pending]
    assert f.state['posts']==1 and any(result.get('reserved') for result in results)
    if not same_authorization:
        assert any(result['status']=='blocked' for result in results)
    with sqlite3.connect(f.adapter.path) as db:
        assert db.execute('SELECT COUNT(*) FROM reserve_retry_attempts').fetchone()[0]==1


def test_retry_cancellation_and_reused_old_attempt_id_send_no_post(retry_adapter):
    f=retry_adapter
    nonce=f.authorize()['authorization_nonce']
    with pytest.raises(CampusWebError):
        f.adapter.retry_reserve(authorization_nonce=nonce,request_id='1'*32,**f.target)
    with pytest.raises(CampusWebError):
        f.adapter.retry_reserve(authorization_nonce=nonce,request_id='2'*32,cancel_check=lambda:True,**f.target)
    assert f.state['posts']==0 and f.authorize()['status']=='authorized'


@pytest.fixture
def rebook_adapter(retry_adapter):
    f=retry_adapter
    success=dict(status='verified',verified=True,reserved=True,booking_id='1234567',**f.target)
    with sqlite3.connect(f.adapter.path) as db:
        db.execute('INSERT INTO reserve_retry_attempts VALUES(?,?,?,?,?,?,?,?,?)',
            ('2'*32,'d'*32,f.adapter._scope('default','reserve',f.target),'1'*32,
             json.dumps(f.target),json.dumps(success),'verified',1,1))
    state=dict(posts=0,after='verified',barrier=None,absence={},cancelled=True)
    def rpc(site,profile,command,**kwargs):
        f.calls.append((site,profile,deepcopy(command)))
        action=command['action']
        if action=='cancel':
            return dict(status='verified',verified=True,cancelled=True,booking_id=command['booking_id'],**f.target)
        if action=='availability':
            return dict(status='ready',verified=True,items=[dict(f.target,available=True)])
        if action=='reserve':
            state['posts']+=1
            if state['after']=='crash':raise SystemExit('synthetic rebook crash')
            if state['after']=='unknown':return dict(status='unknown',verified=False,submitted=True)
            return dict(status='verified',verified=True,reserved=True,booking_id='7654321',**f.target)
        assert action=='reconcile'
        if state['posts'] and state['after']=='verified':
            return dict(status='verified',verified=True,reserved=True,booking_id='7654321',**f.target)
        result=dict(status='unknown',verified=False,auth_verified=True,complete_verified=True,has_more=False,
            coverage=dict(account_verified=True,begin_date=f.target['date'],end_date=f.target['date']),items=[])
        result.update(state['absence'])
        if state['barrier'] is not None and not state['posts']:
            state['barrier'].wait(timeout=5)
        return result
    f.web.rpc=rpc
    assert f.adapter.cancel(request_id='c'*32,**dict(f.target,booking_id='1234567'))['cancelled']
    f.calls.clear()
    f.rebook_state=state
    return f


def test_normal_reserve_after_verified_retry_cancel_writes_once_and_keeps_original_history(rebook_adapter):
    f=rebook_adapter
    result=f.adapter.reserve(request_id='3'*32,**f.target)
    assert result['verified'] and result['reserved'] and result['booking_id']=='7654321'
    assert [call[2]['action'] for call in f.calls]==['reconcile','availability','reserve']
    with sqlite3.connect(f.adapter.path) as db:
        assert json.loads(db.execute("SELECT result FROM operations WHERE identity=?",('1'*32,)).fetchone()[0])==f.original
        assert db.execute("SELECT predecessor_identity,kind,state FROM reserve_rebook_attempts").fetchone()==('2'*32,'write','verified')
    reopened=LibraryService(f.root,lambda:f.web)
    assert reopened.reserve(request_id='3'*32,**f.target)['reserved']
    assert f.rebook_state['posts']==1 and f.calls[-1][2]['action']=='reconcile'
    assert reopened.reserve(request_id='1'*32,**f.target)['reserved']
    with sqlite3.connect(f.adapter.path) as db:
        assert json.loads(db.execute('SELECT result FROM operations WHERE identity=?',('1'*32,)).fetchone()[0])==f.original


@pytest.mark.parametrize('change',[dict(verified=False),dict(cancelled=False),dict(booking_id='9999999')])
def test_normal_rebook_requires_matching_verified_cancel_proof(rebook_adapter,change):
    f=rebook_adapter
    with sqlite3.connect(f.adapter.path) as db:
        for table in ('operations','verified_cancel_receipts'):
            row=db.execute('SELECT result FROM '+table+' WHERE identity=?',('c'*32,)).fetchone()
            value=json.loads(row[0]);value.update(change)
            db.execute('UPDATE '+table+' SET result=? WHERE identity=?',(json.dumps(value),'c'*32))
    assert f.adapter.reserve(request_id='3'*32,**f.target)['status']=='unknown'
    assert f.rebook_state['posts']==0 and [call[2]['action'] for call in f.calls]==['reconcile']


@pytest.mark.parametrize('fingerprint',('e'*64,None))
def test_rebook_new_fingerprint_must_match_cancel_record(rebook_adapter,fingerprint):
    f=rebook_adapter
    with sqlite3.connect(f.adapter.path) as db:
        row=db.execute('SELECT result FROM reserve_retry_attempts').fetchone()
        value=json.loads(row[0]);value['booking_fingerprint']='d'*64
        db.execute('UPDATE reserve_retry_attempts SET result=?',(json.dumps(value),))
        if fingerprint:
            for table in ('operations','verified_cancel_receipts'):
                row=db.execute('SELECT command FROM '+table+' WHERE identity=?',('c'*32,)).fetchone()
                command=json.loads(row[0]);command['booking_fingerprint']=fingerprint
                db.execute('UPDATE '+table+' SET command=? WHERE identity=?',(json.dumps(command),'c'*32))
    assert f.adapter.reserve(request_id='3'*32,**f.target)['status']=='unknown'
    assert f.rebook_state['posts']==0


def _rebook_fingerprints(fixture, original='missing', command='missing', receipt='missing', unknown=False):
    with sqlite3.connect(fixture.adapter.path) as db:
        row=db.execute('SELECT result FROM reserve_retry_attempts').fetchone()
        result=json.loads(row[0])
        if original!='missing':result['booking_fingerprint']=original
        if unknown:result.update(status='unknown',verified=False,reserved=False)
        db.execute('UPDATE reserve_retry_attempts SET result=?',(json.dumps(result),))
        for table in ('operations','verified_cancel_receipts'):
            row=db.execute('SELECT command,result FROM '+table+' WHERE identity=?',('c'*32,)).fetchone()
            target,proof=json.loads(row[0]),json.loads(row[1])
            if command!='missing':target['booking_fingerprint']=command
            if receipt!='missing':proof['booking_fingerprint']=receipt
            db.execute('UPDATE '+table+' SET command=?,result=? WHERE identity=?',
                (json.dumps(target),json.dumps(proof),'c'*32))


@pytest.mark.parametrize('original',('missing','d'*64))
def test_legacy_fingerprint_verified_success_and_matching_cancel_can_rebook_once(rebook_adapter,original):
    f=rebook_adapter
    _rebook_fingerprints(f,original=original,command='d'*64,receipt='d'*64)
    result=f.adapter.reserve(request_id='3'*32,**f.target)
    assert result['verified'] and result['reserved'] and f.rebook_state['posts']==1
    assert [call[2]['action'] for call in f.calls]==['reconcile','availability','reserve']
    reopened=LibraryService(f.root,lambda:f.web)
    assert reopened.reserve(request_id='3'*32,**f.target)['reserved'] and f.rebook_state['posts']==1


@pytest.mark.parametrize('original,command,receipt',[
    ('missing','d'*64,'e'*64),('missing','d'*64,'missing'),('missing','missing','d'*64),
    ('missing',None,None),('missing','invalid','invalid'),
    (None,'d'*64,'d'*64),('','d'*64,'d'*64),('invalid','d'*64,'d'*64),
    ('d'*64,'missing','missing'),('d'*64,'d'*64,'missing'),('d'*64,'missing','d'*64),
    ('d'*64,'e'*64,'e'*64),('d'*64,'d'*64,'e'*64)])
def test_legacy_fingerprint_missing_malformed_or_mismatched_proof_sends_no_post(rebook_adapter,original,command,receipt):
    f=rebook_adapter
    _rebook_fingerprints(f,original=original,command=command,receipt=receipt)
    assert f.adapter.reserve(request_id='3'*32,**f.target)['status']=='unknown'
    assert f.rebook_state['posts']==0 and [call[2]['action'] for call in f.calls]==['reconcile']


def test_legacy_fingerprint_unknown_original_cannot_use_new_matching_cancel_proof(rebook_adapter):
    f=rebook_adapter
    _rebook_fingerprints(f,command='d'*64,receipt='d'*64,unknown=True)
    assert f.adapter.reserve(request_id='3'*32,**f.target)['status']=='unknown'
    assert f.rebook_state['posts']==0 and [call[2]['action'] for call in f.calls]==['reconcile']


def test_legacy_fingerprint_all_three_historical_fields_missing_keep_compatibility(rebook_adapter):
    f=rebook_adapter
    _rebook_fingerprints(f)
    assert f.adapter.reserve(request_id='3'*32,**f.target)['reserved'] and f.rebook_state['posts']==1


def test_readonly_new_request_remains_readonly_after_later_verified_cancellation(rebook_adapter):
    f=rebook_adapter
    with sqlite3.connect(f.adapter.path) as db:
        db.execute('DELETE FROM verified_cancel_receipts');db.execute('DELETE FROM operations WHERE identity=?',('c'*32,))
    assert f.adapter.reserve(request_id='3'*32,**f.target)['status']=='unknown'
    assert f.adapter.cancel(request_id='c'*32,**dict(f.target,booking_id='1234567'))['cancelled']
    assert f.adapter.reserve(request_id='3'*32,**f.target)['status']=='unknown'
    assert f.rebook_state['posts']==0
    assert f.adapter.reserve(request_id='4'*32,**f.target)['reserved']
    assert f.rebook_state['posts']==1


def test_original_request_id_never_reposts_even_after_cancellation(rebook_adapter):
    f=rebook_adapter
    assert f.adapter.reserve(request_id='1'*32,**f.target)['status']=='unknown'
    assert f.rebook_state['posts']==0


@pytest.mark.parametrize('after',('unknown','crash'))
def test_normal_rebook_unknown_or_crash_recovers_only_get_after_restart(rebook_adapter,after):
    f=rebook_adapter;f.rebook_state['after']=after
    if after=='crash':
        with pytest.raises(SystemExit):f.adapter.reserve(request_id='3'*32,**f.target)
    else:assert f.adapter.reserve(request_id='3'*32,**f.target)['status']=='unknown'
    reopened=LibraryService(f.root,lambda:f.web)
    assert reopened.reserve(request_id='3'*32,**f.target)['status']=='unknown'
    assert reopened.reserve(request_id='4'*32,**f.target)['status']=='unknown'
    assert f.rebook_state['posts']==1


@pytest.mark.parametrize('table',('reserve_retry_attempts','reserve_rebook_attempts'))
def test_readonly_attempt_recovery_does_not_release_another_sending_request(rebook_adapter,table):
    f=rebook_adapter
    if table=='reserve_rebook_attempts':
        f.rebook_state['after']='crash'
        with pytest.raises(SystemExit):f.adapter.reserve(request_id='3'*32,**f.target)
        identity='3'*32
    else:
        identity='2'*32
        with sqlite3.connect(f.adapter.path) as db:
            db.execute("UPDATE reserve_retry_attempts SET state='sending'")
    f.rebook_state['after']='unknown'
    assert f.adapter.reserve(request_id=identity,**f.target)['status']=='unknown'
    with sqlite3.connect(f.adapter.path) as db:
        assert db.execute('SELECT state FROM '+table+' WHERE identity=?',(identity,)).fetchone()[0]=='sending'


@pytest.mark.parametrize('absence', [dict(auth_verified=False),dict(complete_verified=False),dict(has_more=True),
    dict(coverage={'account_verified':False,'begin_date':'2026-12-25','end_date':'2026-12-25'})])
def test_normal_rebook_requires_complete_account_verified_absence(rebook_adapter,absence):
    f=rebook_adapter;f.rebook_state['absence']=absence
    with pytest.raises(CampusWebError):f.adapter.reserve(request_id='3'*32,**f.target)
    assert f.rebook_state['posts']==0


def test_concurrent_normal_rebook_instances_submit_only_one_request(rebook_adapter):
    f=rebook_adapter;f.rebook_state['barrier']=threading.Barrier(2)
    other=LibraryService(f.root,lambda:f.web)
    def run(adapter,identity):
        try:return adapter.reserve(request_id=identity,**f.target)
        except CampusWebError:return dict(status='blocked')
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs=[pool.submit(run,f.adapter,'3'*32),pool.submit(run,other,'4'*32)]
        results=[job.result(timeout=10) for job in jobs]
    assert f.rebook_state['posts']==1 and any(row.get('reserved') for row in results)
    assert any(row['status']=='blocked' for row in results)


def test_prepare_cancel_accepts_verified_endable_and_persists_booking_fingerprint(tmp_path):
    item=dict(prepared(),booking_id='1234567',cancellable=False,endable=True,cancellation_mode='end_early',booking_fingerprint='d'*64)
    adapter,calls,_=service(tmp_path,dict(status='ready',verified=True,items=[item]))
    result=adapter.prepare_cancel(booking_id='1234567')
    assert result['endable'] and result['cancellation_mode']=='end_early' and result['booking_fingerprint']=='d'*64
    assert [call[2]['action'] for call in calls]==['bookings']


def test_cancel_and_reconcile_keep_verified_actual_early_end_fields(tmp_path):
    output=dict(status='verified',verified=True,cancelled=True,ended=True,cancellation_mode='end_early',
        actual_end_time='08:30',actual_end_date='2026-12-25',booking_fingerprint='d'*64,booking_id='1234567')
    adapter,calls,_=service(tmp_path,output)
    target=dict(prepared(),booking_id='1234567',cancellation_mode='end_early',endable=True,booking_fingerprint='d'*64)
    result=adapter.cancel(request_id='1'*32,**target)
    assert result['ended'] and result['actual_end_time']=='08:30' and result['actual_end_date']=='2026-12-25'
    replay=adapter.reconcile(action='cancel',request_id='1'*32,**target)
    assert replay['ended'] and replay['booking_fingerprint']=='d'*64
    assert calls[-1][2]['cancellation_mode']=='end_early' and calls[-1][2]['booking_fingerprint']=='d'*64


def test_early_end_complete_absence_is_not_converted_to_verified_ended(tmp_path):
    adapter,_,_=service(tmp_path,dict(status='unknown',verified=False,complete_verified=True,absence_verified=True,items=[]))
    result=adapter.reconcile(action='cancel',request_id='1'*32,
        **dict(prepared(),booking_id='1234567',cancellation_mode='end_early',booking_fingerprint='d'*64))
    assert not result['verified'] and not result['cancelled'] and result.get('ended') is not True


def test_library_protocol_javascript():
    node=shutil.which('node')
    if not node:pytest.skip('Node unavailable')
    completed=subprocess.run([node,str(Path(__file__).with_name('campus_library_transport_test.mjs'))],
        capture_output=True,text=True,timeout=30)
    assert completed.returncode==0,completed.stdout+completed.stderr
    assert 'library API protocol' in completed.stdout


def test_both_native_hosts_use_fixed_library_channel():
    root=Path(__file__).resolve().parents[1]/'sjtu_learning_assistant'
    for name in ('campus_web_macos.py','campus_web_windows.py'):
        text=(root/name).read_text()
        assert 'library_request' in text and 'campus_library_transport.js' in text
    text=(root/'campus_library_transport.js').read_text()
    assert '.click(' not in text and 'dispatchEvent' not in text and 'querySelector' not in text


def existing_reserve_read():
    row=dict(prepared(),booking_id='1234567',business_status='approved')
    return dict(row,status='verified',verified=True,reserved=True,auth_verified=True,
                complete_verified=True,has_more=False,items=[row],
                coverage=dict(account_verified=True,begin_date=row['date'],end_date=row['date']))


@pytest.mark.parametrize('business_status',['approved','active','scheduled'])
def test_inspect_existing_reserve_reads_exact_valid_target_without_ledger_write(tmp_path,business_status):
    read=existing_reserve_read();read['business_status']=business_status;read['items'][0]['business_status']=business_status
    adapter,calls,_=service(tmp_path,read)
    with adapter._db() as db:
        db.execute('INSERT INTO operations(identity,scope,result,command) VALUES(?,?,?,?)',
            ('1'*32,adapter._scope('default','reserve',prepared()),json.dumps({'status':'unknown'}),json.dumps(prepared())))
        before=db.execute('SELECT * FROM operations').fetchall()
    result=adapter.inspect_existing_reserve(**prepared())
    assert result['verified'] and result['reserved'] and result['existing_booking'] and result['submitted'] is False
    assert result['booking_id']=='1234567' and result['message']=='已核实已有预约，不重复提交'
    assert len(calls)==1 and calls[0][2]['action']=='reconcile' and calls[0][2]['write_action']=='reserve'
    with adapter._db() as db:assert db.execute('SELECT * FROM operations').fetchall()==before


@pytest.mark.parametrize('change',[
    dict(status='unknown'),dict(verified=False),dict(reserved=False),dict(auth_verified=False),
    dict(complete_verified=False),dict(has_more=True),dict(coverage={}),dict(items=[]),
    dict(business_status='awaiting_review'),dict(business_status='ended'),dict(owner_fingerprint='c'*64),
    dict(booking_id='9999999'),dict(area='另一馆'),dict(date='2026-12-26'),
])
def test_inspect_existing_reserve_requires_complete_real_same_target(tmp_path,change):
    read=existing_reserve_read();read.update(change)
    adapter,calls,_=service(tmp_path,read)
    assert adapter.inspect_existing_reserve(**prepared()) is None
    assert all(call[2]['action']=='reconcile' for call in calls)


@pytest.mark.parametrize('change',[
    dict(date='2026-12-26'),dict(start_time='09:00'),dict(end_time='10:00'),dict(seat='OTHER'),
    dict(area='另一馆'),dict(seat_id='101'),dict(area_id='36'),dict(owner_fingerprint='c'*64),
    dict(business_status='ended'),dict(business_status='awaiting_review'),dict(ended=True),
])
def test_inspect_existing_reserve_rejects_other_or_inactive_row(tmp_path,change):
    read=existing_reserve_read();read['items'][0].update(change)
    adapter,_,_=service(tmp_path,read)
    assert adapter.inspect_existing_reserve(**prepared()) is None


def test_inspect_existing_reserve_rejects_ambiguous_target_and_validates_before_io(tmp_path):
    read=existing_reserve_read();read['items']*=2
    adapter,calls,_=service(tmp_path,read)
    assert adapter.inspect_existing_reserve(**prepared()) is None
    with pytest.raises(CampusWebError):adapter.inspect_existing_reserve(**dict(prepared(),date='2026-02-30'))
    assert len(calls)==1
    no_area={key:value for key,value in prepared().items() if key not in {'area','area_id'}}
    assert adapter.inspect_existing_reserve(**no_area) is None and len(calls)==1

def test_inspect_existing_reserve_keeps_ended_history_but_accepts_unique_current_booking(tmp_path):
    read=existing_reserve_read()
    current=deepcopy(read['items'][0])
    old=dict(current,booking_id='7654321',business_status='ended',ended=True,
             status_code=1217,actual_end_date=current['date'],actual_end_time='07:55')
    read['items']=[old,current,dict(old,booking_id='7654322')]
    adapter,calls,_=service(tmp_path,read)
    result=adapter.inspect_existing_reserve(**prepared())
    assert result['verified'] and result['reserved'] and result['existing_booking']
    assert result['booking_id']==current['booking_id'] and result['submitted'] is False
    assert result['items']==read['items'] and len(result['items'])==3
    assert len(calls)==1 and calls[0][2]['action']=='reconcile'

@pytest.mark.parametrize('business',['approved','unknown'])
def test_ended_history_cannot_hide_multiple_unended_target_records(tmp_path,business):
    read=existing_reserve_read();current=deepcopy(read['items'][0])
    read['items']=[dict(current,booking_id='7654321',business_status='ended',ended=True),
                   current,dict(current,booking_id='7654322',business_status=business,ended=False)]
    adapter,calls,_=service(tmp_path,read)
    assert adapter.inspect_existing_reserve(**prepared()) is None
    assert len(calls)==1 and calls[0][2]['action']=='reconcile'


@pytest.fixture
def ended_history_adapter(tmp_path):
    target=dict(date='2026-12-20',start_time='21:00',end_time='22:30',seat='LB2-M-001',area='B200-中区（M）',
                seat_id='3494',area_id='36',revision='a'*24,owner_fingerprint='b'*64)
    ended=dict(target,booking_id='5048345',booking_fingerprint='e'*64,status_code=1217,
               ended=True,business_status='ended',actual_end_date='2026-12-20',actual_end_time='20:31')
    rows=[ended,dict(ended,booking_id='5047155',start_time='08:00',end_time='09:00'),
          dict(ended,booking_id='5046000',seat='LB2-M-002',seat_id='3495')]
    state=dict(posts=0,rows=rows,available=True)
    calls=[]
    def rpc(site,profile,command,**kwargs):
        calls.append(dict(command))
        if command['action']=='availability':return dict(status='ready',verified=True,items=[dict(target,available=state['available'])])
        if command['action']=='reserve':
            state['posts']+=1
            return dict(target,status='verified',verified=True,reserved=True,booking_id='5049000',booking_fingerprint='f'*64)
        assert command['action']=='reconcile'
        return dict(ended,status='verified',verified=True,reserved=False,auth_verified=True,complete_verified=True,
            has_more=False,absence_verified=False,items=state['rows'],
            coverage=dict(account_verified=True,begin_date=target['date'],end_date=target['date']))
    web=SimpleNamespace(status=lambda:dict(states=[dict(site='library_seat',profile='default',phase='loaded')]),rpc=rpc)
    adapter=LibraryService(tmp_path,lambda:web)
    original=dict(target,status='verified',verified=True,reserved=True,booking_id='5048345',booking_fingerprint='e'*64)
    cancellation=dict(ended,status='verified',verified=True,cancelled=True)
    cancel_target=dict(target,booking_id='5048345',booking_fingerprint='e'*64,cancellation_mode='end_early')
    with adapter._db() as db:
        db.execute('INSERT INTO operations(identity,scope,result,command) VALUES(?,?,?,?)',
            ('1'*32,adapter._scope('default','reserve',target),json.dumps(original),json.dumps(target)))
        db.execute('INSERT INTO operations(identity,scope,result,command) VALUES(?,?,?,?)',
            ('c'*32,adapter._scope('default','cancel',cancel_target),json.dumps(cancellation),json.dumps(cancel_target)))
    return SimpleNamespace(adapter=adapter,target=target,state=state,calls=calls,original=original,ended=ended)


def test_known_cancelled_normal_rebook_accepts_official_1217_ended_history(ended_history_adapter):
    f=ended_history_adapter
    result=f.adapter.reserve(request_id='3'*32,**f.target)
    assert result['reserved'] and result['verified'] and result['booking_id']=='5049000' and f.state['posts']==1
    assert [call['action'] for call in f.calls]==['reconcile','availability','reserve']
    with f.adapter._db() as db:
        assert json.loads(db.execute('SELECT result FROM operations WHERE identity=?',('1'*32,)).fetchone()[0])==f.original
        assert db.execute('SELECT kind,state FROM reserve_rebook_attempts').fetchone()==('write','verified')


@pytest.mark.parametrize('change',[
    dict(business_status='unknown'),dict(business_status='awaiting_review'),dict(business_status='active'),
    dict(ended=False),dict(ended='true'),dict(status_code=1089),dict(status_code='1217'),dict(status_code=True),
    dict(booking_fingerprint=None),dict(booking_id=None),dict(owner_fingerprint='c'*64),
])
def test_normal_rebook_does_not_guess_unknown_or_active_records_are_ended(ended_history_adapter,change):
    f=ended_history_adapter;f.state['rows'][0]=dict(f.ended,**change)
    with pytest.raises(CampusWebError):f.adapter.reserve(request_id='3'*32,**f.target)
    assert f.state['posts']==0


@pytest.mark.parametrize('guard',['unknown_original','unverified_cancel','unavailable','sending'])
def test_ended_history_does_not_relax_original_cancel_availability_or_sending_guards(ended_history_adapter,guard):
    f=ended_history_adapter
    with f.adapter._db() as db:
        if guard=='unknown_original':
            original=dict(f.original,status='unknown',verified=False,reserved=False)
            db.execute('UPDATE operations SET result=? WHERE identity=?',(json.dumps(original),'1'*32))
        if guard=='unverified_cancel':
            db.execute('UPDATE operations SET result=? WHERE identity=?',(json.dumps(dict(status='unknown',verified=False,cancelled=False)),'c'*32))
        if guard=='sending':
            db.execute('INSERT INTO reserve_rebook_attempts VALUES(?,?,?,?,?,?,?,?,?,?)',
                ('9'*32,f.adapter._scope('default','reserve',f.target),'1'*32,json.dumps(f.target),
                 json.dumps(dict(status='unknown',verified=False)),'write','sending',0,1,1))
    if guard=='unavailable':f.state['available']=False
    try:result=f.adapter.reserve(request_id='3'*32,**f.target)
    except CampusWebError:pass
    else:assert result.get('reserved') is not True
    assert f.state['posts']==0
    if guard=='sending':
        with f.adapter._db() as db:assert db.execute('SELECT state FROM reserve_rebook_attempts WHERE identity=?',('9'*32,)).fetchone()[0]=='sending'


def test_unknown_retry_authorization_still_rejects_ended_target_history(retry_adapter):
    f=retry_adapter;nonce=f.authorize()['authorization_nonce']
    row=dict(f.target,booking_id='5048345',booking_fingerprint='e'*64,status_code=1217,ended=True,business_status='ended')
    f.state['read_overrides']=dict(items=[row])
    with pytest.raises(CampusWebError):f.adapter.retry_reserve(authorization_nonce=nonce,request_id='2'*32,**f.target)
    assert f.state['posts']==0


def test_inspect_rebook_target_returns_complete_ended_history_without_changing_ledger(ended_history_adapter):
    f=ended_history_adapter
    with f.adapter._db() as db:before=db.execute('SELECT * FROM operations').fetchall()
    result=f.adapter.inspect_reserve_target(**f.target)
    assert result['complete_verified'] and result['auth_verified'] and result['status']=='verified'
    assert result['reserved'] is False and result['items'][0]['status_code']==1217
    with f.adapter._db() as db:assert db.execute('SELECT * FROM operations').fetchall()==before
    assert len(f.calls)==1 and f.calls[0]['action']=='reconcile' and f.calls[0]['write_action']=='reserve'
    with pytest.raises(CampusWebError):f.adapter.inspect_reserve_target(**dict(f.target,date='2026-02-30'))
    assert len(f.calls)==1 and f.state['posts']==0
