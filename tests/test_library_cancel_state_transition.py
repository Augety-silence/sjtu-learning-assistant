"""可取消到生效的官网状态竞争：同一目标一次持久化切换，未知结果禁止再写。"""
import json
import pytest
from test_campus_library import prepared, service
from sjtu_learning_assistant.campus_library import LibraryService

TARGET=dict(prepared(),booking_id='1234567',booking_fingerprint='c'*64,cancellation_mode='cancel')
REJECTED=dict(status='failed',verified=False,submitted=True,category='rejected',rejection_verified=True,official_code=1)

def setup(tmp_path,bad=None,unknown=False):
    adapter,calls,web=service(tmp_path,{})
    active=dict(TARGET,cancellation_mode='end_early',endable=True,cancellable=False,ended=False,revision='d'*24)
    if bad=='owner':active['owner_fingerprint']='e'*64
    if bad=='fingerprint':active['booking_fingerprint']='f'*64
    if bad=='target':active['seat_id']='999'
    if bad=='unchanged':active.update(cancellable=True,cancellation_mode='cancel')
    if bad=='revision':active.pop('revision')
    def rpc(site,profile,command,**kwargs):
        calls.append(command.copy())
        action=command['action']
        if action=='bookings':
            return dict(status='ready',verified=True,auth_verified=bad!='auth',complete_verified=bad!='partial',
                has_more=bad=='partial',items=[active]*(2 if bad=='ambiguous' else 1))
        if action=='reconcile':
            return dict(status='unknown',verified=False)
        assert action=='cancel'
        if command['cancellation_mode']=='cancel':
            return dict(REJECTED,**({'rejection_verified':False} if bad=='unproven' else {}),
                **({'status':'unknown'} if bad=='unknown_first' else {}))
        assert command['cancellation_mode']=='end_early' and command['booking_id']==TARGET['booking_id']
        with adapter._db() as db:
            result,original=db.execute('SELECT result,command FROM operations').fetchone()
            assert json.loads(original)['cancellation_mode']=='end_early'
            assert json.loads(result)['status']=='unknown', '第二次写前必须持久化未知断点'
        return dict(status='unknown',verified=False) if unknown else dict(status='verified',verified=True,cancelled=True,
            ended=True,cancellation_mode='end_early',booking_id=TARGET['booking_id'])
    web.rpc=rpc
    return adapter,calls,web,active

def test_explicit_delete_rejection_refreshes_same_target_then_ends_once(tmp_path):
    adapter,calls,_,_=setup(tmp_path)
    result=adapter.cancel(request_id='1'*32,**TARGET)
    assert result['verified'] is True and result['cancellation_mode']=='end_early'
    assert [x['action'] for x in calls]==['cancel','bookings','cancel']
    assert [x['booking_id'] for x in calls]==[TARGET['booking_id']]*3

@pytest.mark.parametrize('bad',['owner','fingerprint','target','unchanged','revision','auth','partial','ambiguous','unproven','unknown_first'])
def test_no_transition_for_changed_target_or_unproven_rejection(tmp_path,bad):
    adapter,calls,_,_=setup(tmp_path,bad)
    result=adapter.cancel(request_id='1'*32,**TARGET)
    assert result.get('verified') is not True
    assert sum(x['action']=='cancel' for x in calls)==1

def test_transition_unknown_and_restart_only_reconcile_original_end_mode(tmp_path):
    adapter,calls,web,active=setup(tmp_path,unknown=True)
    assert adapter.cancel(request_id='1'*32,**TARGET)['status']=='unknown'
    calls.clear()
    reopened=LibraryService(tmp_path,lambda:web)
    assert reopened.cancel(request_id='2'*32,**{k:v for k,v in active.items() if k not in {'cancellable','ended'}})['status']=='unknown'
    assert [x['action'] for x in calls]==['reconcile']
    assert calls[0]['cancellation_mode']=='end_early'

def test_previously_rejected_delete_resumes_after_restart_when_state_changed(tmp_path):
    adapter,calls,web,active=setup(tmp_path,'unchanged')
    assert adapter.cancel(request_id='1'*32,**TARGET)['status']=='failed'
    active.update(cancellable=False,cancellation_mode='end_early')
    calls.clear()
    reopened=LibraryService(tmp_path,lambda:web)
    result=reopened.cancel(request_id='2'*32,**{k:v for k,v in active.items() if k not in {'cancellable','ended'}})
    assert result.get('cancelled') is True
    assert [x['action'] for x in calls]==['bookings','cancel']
