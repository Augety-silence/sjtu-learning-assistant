"""结构化图书馆能力的参数、本人预检与未知写持久去重回归。"""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import subprocess
import shutil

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
    assert [row[2]['action'] for row in calls]==['reserve','reconcile']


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
    assert [row[2]['action'] for row in calls]==['reserve','reconcile','reconcile']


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
