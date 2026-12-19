"""持久监测与一次性自动预约的行为测试，不访问真实校园账户。"""
import datetime as dt
import threading
import pytest

from sjtu_learning_assistant.facility_monitor import FacilityMonitorService, MonitorError, TZ

NOW = dt.datetime(2026, 12, 19, 8, 0, tzinfo=TZ)


def plan(**values):
    return dict(target='library_seat', mode='notify', date='2026-12-19',
        start_time='09:00', end_time='12:00', duration_minutes=60,
        preferences={'area':'三楼东区'}, **values)


class Adapter:
    def __init__(self):
        self.available = False; self.calls = []; self.writes = []; self.receipt = True
        self.candidate = dict(id='seat-3', name='S3', target='library_seat',
            date='2026-12-19', start_time='09:00', end_time='10:00',
            area='三楼东区', verified=True)

    def find_available(self, task, **kwargs):
        self.calls.append(task['id'])
        return dict(available=self.available, candidate=self.candidate)

    def book(self, task, candidate, request_id):
        self.writes.append(request_id)
        if not self.receipt: raise TimeoutError()
        return dict(status='booked', receipt={'id':'r1', 'verified':True})

    def reconcile(self, task, request_id):
        return dict(status='unknown', message='回读尚未发现该预约。')


def service(tmp_path, adapter=None, clock=None):
    a = adapter or Adapter()
    return FacilityMonitorService(tmp_path, a, a, now=clock or (lambda:NOW)), a


@pytest.mark.parametrize('changes', [
    {'mode':'auto_book'}, {'date':'2026-02-30'}, {'end_time':'08:00'},
    {'duration_minutes':True}, {'refresh_seconds':1}, {'profile':'evil'},
    {'preferences':{'url':'https://example.com'}}, {'grant':'yes'},
])
def test_bad_plans_never_start_queries(tmp_path, changes):
    s,a=service(tmp_path); values=plan(); values.update(changes)
    # grant值仅对auto_book有意义，非bool也必须拒绝，防止错误UI授权。
    with pytest.raises(MonitorError): s.save(values)
    assert not a.calls and not a.writes


def test_empty_to_available_notifies_once_and_persists_ack(tmp_path):
    s,a=service(tmp_path); job=s.save(plan())
    assert s.check(job['id'])['state']=='monitoring'
    a.available=True
    assert s.check(job['id'])['state']=='available'
    s.check(job['id'])
    events=s.list()['events']; assert len(events)==1 and events[0]['kind']=='available'
    s.ack([events[0]['id']])
    resumed,_=service(tmp_path)
    assert resumed.list()['events']==[]
    assert resumed.list()['tasks'][0]['state']=='available'


def test_auto_booking_claim_is_single_use_across_restart(tmp_path):
    s,a=service(tmp_path); a.available=True
    value=plan(); value.update(mode='auto_book',grant=True)
    job=s.save(value)
    assert s.check(job['id'])['state']=='booked'
    s.check(job['id']); restarted,_=service(tmp_path,a); restarted.tick()
    assert len(a.writes)==1
    with pytest.raises(MonitorError): s.control(job['id'],'resume')
    value['id']=job['id']
    with pytest.raises(MonitorError): s.save(value)


def test_uncertain_submission_never_retries_write(tmp_path):
    s,a=service(tmp_path); a.available=True; a.receipt=False
    value=plan(); value.update(mode='auto_book',grant=True)
    job=s.save(value)
    assert s.check(job['id'])['state']=='unknown'
    s.check(job['id']); restarted,_=service(tmp_path,a); restarted.check(job['id'])
    assert len(a.writes)==1
    assert restarted.list()['tasks'][0]['state']=='unknown'


@pytest.mark.parametrize('mutate', [
    lambda c:c.update(verified=False), lambda c:c.update(date='2026-12-20'),
    lambda c:c.update(area='其它区'), lambda c:c.update(end_time='09:30'),
])
def test_candidate_outside_authorization_cannot_book(tmp_path, mutate):
    s,a=service(tmp_path); a.available=True; mutate(a.candidate)
    value=plan(); value.update(mode='auto_book',grant=True)
    job=s.save(value)
    assert s.check(job['id'])['state']=='failed'
    assert a.writes==[]


def test_pause_while_query_pending_prevents_booking(tmp_path):
    entered=threading.Event(); release=threading.Event()
    class Slow(Adapter):
        def find_available(self,*args,**kwargs):
            entered.set(); release.wait(3)
            return super().find_available(*args,**kwargs)
    a=Slow(); a.available=True; s,_=service(tmp_path,a)
    value=plan(); value.update(mode='auto_book',grant=True)
    job=s.save(value)
    t=threading.Thread(target=lambda:s.check(job['id'])); t.start()
    assert entered.wait(1); s.control(job['id'],'pause'); release.set(); t.join(3)
    assert not t.is_alive() and a.writes==[]
    assert s.list()['tasks'][0]['state']=='paused'


def test_expiry_and_network_failure_are_real_states(tmp_path):
    now=[NOW]; s,a=service(tmp_path,clock=lambda:now[0]); job=s.save(plan())
    now[0]=NOW.replace(hour=13)
    assert s.check(job['id'])['state']=='expired' and not a.calls
    assert s.list()['events'][0]['kind']=='expired'


def test_unverified_success_remains_unknown(tmp_path):
    class Unverified(Adapter):
        def book(self,task,candidate,request_id):
            self.writes.append(request_id)
            return dict(status='booked',receipt={'id':'r1'})
    a=Unverified(); a.available=True; s,_=service(tmp_path,a)
    value=plan(); value.update(mode='auto_book',grant=True)
    job=s.save(value)
    assert s.check(job['id'])['state']=='unknown'


def test_background_scheduler_restores_task_and_stops(tmp_path):
    s,a=service(tmp_path); s.save(plan()); s.start()
    for _ in range(100):
        if a.calls: break
        threading.Event().wait(.01)
    s.close()
    assert a.calls and not s.thread.is_alive()


def test_save_retry_same_grant_reuses_persistent_task(tmp_path):
    s,a=service(tmp_path)
    value=plan(); value.update(mode='auto_book',grant=True)
    first=s.save(value)
    second=s.save(value)
    restarted,_=service(tmp_path,a)
    third=restarted.save(value)
    assert first['id']==second['id']==third['id']
    assert len(restarted.list()['tasks'])==1


def test_definite_preflight_rejection_can_be_edited(tmp_path):
    class MissingFields(Adapter):
        def book(self,*args):
            return {'status':'needs_input','submitted':False,'message':'请补充参会人。'}
    a=MissingFields(); a.available=True; s,_=service(tmp_path,a)
    value=plan(); value.update(mode='auto_book',grant=True)
    job=s.save(value)
    assert s.check(job['id'])['state']=='needs_input'
    value.update(id=job['id'],booking_details={'topic':'小组学习'})
    edited=s.save(value)
    assert edited['state']=='monitoring'
    assert not a.writes


def test_clearing_account_revokes_unused_auto_grant(tmp_path):
    s,a=service(tmp_path); a.available=True
    value=plan(); value.update(mode='auto_book',grant=True)
    job=s.save(value); s.suspend_profile('default')
    assert s.list()['tasks'][0]['state']=='paused'
    assert s.list()['tasks'][0]['grant'] is False
    s.control(job['id'],'resume'); s.check(job['id'])
    assert a.writes==[]


def test_rate_limit_survives_new_task_force_restart_and_then_recovers(tmp_path):
    now=[NOW]
    class Limited(Adapter):
        limited=True
        def find_available(self,task,**kwargs):
            self.calls.append(task['id'])
            if self.limited:return dict(status='failed',category='rate_limited',retryable=True,message='请求频繁,请稍后再试')
            return dict(status='monitoring',available=False,has_more=True,scan_cursor=1,scanned_areas=1,total_areas=3)
    a=Limited();s,_=service(tmp_path,a,clock=lambda:now[0]);first=s.save(plan())
    result=s.check(first['id'])
    assert result['state']=='failed' and result['error_category']=='rate_limited' and result['retry_after_seconds']==60
    assert s.list()['events']==[] and not a.writes
    value=plan();value['duration_minutes']=30;second=s.save(value)
    s.check(first['id']);s.check(second['id']);s.control(second['id'],'resume');s.check(second['id'])
    assert len(a.calls)==1
    restarted,_=service(tmp_path,a,clock=lambda:now[0]);restarted.check(second['id'])
    assert len(a.calls)==1
    now[0]+=dt.timedelta(seconds=60);a.limited=False
    recovered=restarted.check(first['id'])
    assert len(a.calls)==2 and recovered['state']=='monitoring' and recovered['error_category'] is None
    assert recovered['scan_cursor']==1 and recovered['has_more'] and not restarted.list()['events']


def test_repeated_limit_backs_off_and_notify_mode_never_requests_booking_details(tmp_path):
    now=[NOW]
    class Legacy(Adapter):
        def find_available(self,task,**kwargs):
            self.calls.append(task['id']);return dict(status='needs_input',message='请求频繁,请稍后再试')
    a=Legacy();s,_=service(tmp_path,a,clock=lambda:now[0]);job=s.save(plan())
    assert s.check(job['id'])['retry_after_seconds']==60
    now[0]+=dt.timedelta(seconds=60)
    result=s.check(job['id'])
    assert result['state']=='failed' and result['retry_after_seconds']==120
    assert not s.list()['events'] and not a.writes


def test_same_service_tasks_cannot_query_concurrently(tmp_path):
    entered=threading.Event();release=threading.Event()
    class Slow(Adapter):
        def find_available(self,task,**kwargs):
            self.calls.append(task['id']);entered.set();release.wait(2)
            return dict(available=False)
    a=Slow();s,_=service(tmp_path,a);first=s.save(plan());value=plan();value['duration_minutes']=30;second=s.save(value)
    thread=threading.Thread(target=lambda:s.check(first['id']));thread.start()
    try:
        assert entered.wait(1);assert s.check(second['id'])['state']=='monitoring' and len(a.calls)==1
    finally:release.set();thread.join(2)
    assert not thread.is_alive()


def test_startup_migrates_only_legacy_limit_and_acks_its_old_events(tmp_path):
    s,a=service(tmp_path);job=s.save(plan());value=plan();value['duration_minutes']=30;paused=s.save(value)
    value=plan();value['duration_minutes']=45;claimed=s.save(value)
    with s._db() as db:
        old=s._get(db,job['id']);old.update(state='needs_input',message='请求频繁,请稍后再试');s._put(db,old)
        stopped=s._get(db,paused['id']);stopped.update(state='paused',message='请求频繁,请稍后再试');s._put(db,stopped)
        unknown=s._get(db,claimed['id']);unknown.update(state='unknown',request_id='a'*32,message='请求频繁,请稍后再试');s._put(db,unknown)
        s._event(db,old,'needs_input','请求频繁,请稍后再试')
        deleted=dict(old,id='f'*32);s._event(db,deleted,'needs_input','请求频繁,请稍后再试')
        s._event(db,old,'needs_input','请补充参会人。');s._event(db,old,'available','发现空位。')
    restarted,_=service(tmp_path,a);tasks={x['id']:x for x in restarted.list()['tasks']}
    assert tasks[job['id']]['state']=='failed' and tasks[job['id']]['error_category']=='rate_limited'
    assert tasks[paused['id']]['state']=='paused' and tasks[claimed['id']]['state']=='unknown'
    with restarted._db() as db:assert restarted._get(db,claimed['id'])['request_id']=='a'*32
    assert [x['message'] for x in restarted.list()['events']]==['请补充参会人。','发现空位。']
    assert not a.calls and not a.writes


def test_short_conflict_waits_without_error_notification(tmp_path):
    class Busy(Adapter):
        def find_available(self,*args,**kwargs):return dict(status='failed',category='conflict',retryable=True,retry_after_seconds=5)
    s,a=service(tmp_path,Busy());job=s.save(plan());result=s.check(job['id'])
    assert result['state']=='monitoring' and result['error_category']=='conflict' and '稍后' in result['message']
    assert not s.list()['events']
