import os
import json
import stat
import uuid
import pytest
from sqlalchemy import create_engine
from sjtu_learning_assistant.campus_web import CampusWebError
from sjtu_learning_assistant.campus_web_automation import CampusWebBroker,CampusWebClient,TOOL_NAMES,schemas
from sjtu_learning_assistant.campus_web_exports import CampusExports
from sjtu_learning_assistant.agent_runtime.tools import ReadOnlyToolRegistry,AgentToolError


def test_json_utf8_capacity_counts_newline_and_round_trips_at_exact_boundary(monkeypatch):
    import io
    from sjtu_learning_assistant import campus_web_automation as automation
    value = dict(result="中文结果")
    encoded = automation._json(value)
    monkeypatch.setattr(automation, "MAX_MESSAGE", len(encoded))
    assert automation._receive(io.BytesIO(automation._json(value))) == value
    monkeypatch.setattr(automation, "MAX_MESSAGE", len(encoded) - 1)
    with pytest.raises(CampusWebError) as error:
        automation._json(value)
    assert error.value.category == "response_too_large"


def test_nonserializable_result_returns_bounded_protocol_error():
    import io
    from sjtu_learning_assistant import campus_web_automation as automation
    result = automation._receive(io.BytesIO(automation._response_json(dict(result={1}))))
    assert result["category"] == "protocol" and result["retryable"] is False
class Site:
    def __init__(self): self.calls=[];self.stale=False
    def status(self):return {'supported':True}
    def open(self,site,profile):return {'status':'opening','site':site,'profile':profile}
    def rpc(self,site,profile,args):
        self.calls.append((site,profile,args))
        if self.stale: raise CampusWebError('页面已经变化，请重新读取。')
        if args['operation']=='read':return {'status':'ready','snapshot_id':str(uuid.uuid4()),'text':'token=synthetic-secret-123','items':[]}
        if args['operation']=='inspect':return {'status':'ready','label':'问卷标题','before':'旧标题'}
        return {'status':'filled' if args['operation']=='fill' else 'dispatched'}

@pytest.fixture
def bridge(tmp_path):
    import os
    if os.name != "posix": pytest.skip("Unix socket仅用于当前macOS实验")
    site=Site(); broker=CampusWebBroker(tmp_path,lambda:site).start();client=CampusWebClient(tmp_path)
    try:yield broker,client,site
    finally:broker.close()

def proposal(client):
    return client.call('propose',{'site':'questionnaire','operation':'fill','ref':'e1','snapshot_id':str(uuid.uuid4()),'value':'新问卷标题'},'session-one')

def test_socket_private_and_no_script_or_apply(bridge):
    broker,client,site=bridge
    assert stat.S_IMODE(broker.path.stat().st_mode)==0o600
    assert stat.S_IMODE(broker.path.parent.stat().st_mode)==0o700
    assert {d['function']['name'] for d in schemas()}==set(TOOL_NAMES)
    assert not any('script' in d['function']['parameters']['properties'] or 'confirmed' in d['function']['parameters']['properties'] for d in schemas())
    for op,args in [('read',{'site':'questionnaire','script':'document.cookie'}),('apply',{}),('read',{'site':'file:///tmp'})]:
        with pytest.raises(CampusWebError):client.call(op,args,'session-one')


def test_open_schema_has_optional_app_window_mode_without_expanding_other_tools():
    definitions={row['function']['name']:row['function']['parameters'] for row in schemas()}
    opened=definitions['campus_web_open']
    assert opened['properties']['mode']=={'type':'string','enum':['window']}
    assert opened['required']==['site'] and opened['additionalProperties'] is False
    assert all('mode' not in definitions[name]['properties'] for name in
               ('campus_web_navigate','campus_web_read','propose_campus_web_action'))

def test_read_masks_secrets(bridge):
    _,client,_=bridge
    text=json.dumps(client.call('read',{'site':'questionnaire'},'session-one'))
    assert 'synthetic-secret-123' not in text and 'masked_config_' in text

def test_confirmation_idempotent_and_scoped(bridge):
    _,client,site=bridge
    row=proposal(client);identity=row['proposal_id']
    assert row['status']=='pending' and site.calls[-1][2]['operation']=='inspect'
    assert client.act(identity,'session-one','apply')['status']=='applied'
    assert site.calls[-1][2]['value']=='新问卷标题'
    count=len(site.calls);client.act(identity,'session-one','apply');assert len(site.calls)==count
    with pytest.raises(CampusWebError):client.act(identity,'different-session','apply')

def test_cancel_and_stale_ref(bridge):
    _,client,site=bridge
    row=proposal(client);count=len(site.calls)
    assert client.act(row['proposal_id'],'session-one','reject')['status']=='rejected'
    client.act(row['proposal_id'],'session-one','apply');assert len(site.calls)==count
    row=proposal(client);site.stale=True
    assert client.act(row['proposal_id'],'session-one','apply')['status']=='conflict'

def test_sensitive_fill_blocked(bridge):
    _,client,_=bridge
    args={'site':'questionnaire','operation':'fill','ref':'e1','snapshot_id':str(uuid.uuid4()),'value':'api_key=synthetic-secret-123'}
    with pytest.raises(CampusWebError):client.call('propose',args,'session-one')
    with pytest.raises(CampusWebError):client.call('propose',{**args,'url':'file:///tmp'},'session-one')

def test_registry_cannot_apply(bridge):
    _,client,_=bridge; engine=create_engine('sqlite://')
    try:
        registry=ReadOnlyToolRegistry(engine,campus_web=client,config_scope='session-one')
        assert registry.execute('campus_web_read',{'site':'canvas'},TOOL_NAMES).result['status']=='ready'
        with pytest.raises(AgentToolError):registry.execute('proposal_apply',{},TOOL_NAMES)
        with pytest.raises(AgentToolError):registry.execute('campus_web_read',{'site':'canvas'},())
    finally:engine.dispose()

def test_csv_statistics_refs_and_paging(tmp_path):
    path=tmp_path/'演示问卷.csv';path.write_text('分数,评价\n1,满意\n3,满意\n,一般\n',encoding='utf-8')
    exports=CampusExports();exports.completed(path);items=exports.list()
    assert str(tmp_path) not in json.dumps(items)
    result=exports.read(items[0]['export_ref']);assert result['total_rows']==3
    assert result['statistics'][0]['numeric']['mean']==2 and result['statistics'][0]['missing']==1
    assert result['statistics'][1]['top_values'][0]==('满意',2)
    assert exports.read(items[0]['export_ref'],2)['rows']==[['','一般']]
    with pytest.raises(CampusWebError):exports.read(str(path))

@pytest.mark.parametrize('decision,status',[('apply','applied'),('reject','rejected'),('natural','applied')])
def test_web_confirmation_pauses_and_resumes_same_chat(bridge,tmp_path,monkeypatch,decision,status):
    import time
    from sjtu_learning_assistant.dashboard_service import DashboardService
    from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
    from sjtu_learning_assistant.local_settings import SettingsStore
    _,client,site=bridge;requests=[]
    monkeypatch.setattr(DashboardService,'_campus_web_client',lambda self:client)
    class Model:
        def __init__(self,**kwargs):pass
        def close(self):pass
        def chat_completion(self,messages,**kwargs):
            requests.append(json.loads(json.dumps(messages)))
            if len(requests)==1:
                return {'content':'','tool_calls':[{'id':'read-1','type':'function','function':{'name':'campus_web_read','arguments':json.dumps({'site':'questionnaire'})}}]}
            if len(requests)==2:
                page=next(json.loads(m['content']) for m in reversed(messages) if m.get('name')=='campus_web_read')
                args={'site':'questionnaire','operation':'fill','ref':'e1','snapshot_id':page['snapshot_id'],'value':'新问卷标题'}
                return {'content':'','tool_calls':[{'id':'web-1','type':'function','function':{'name':'propose_campus_web_action','arguments':json.dumps(args)}}]}
            return {'content':'已收到本机实际操作结果，继续核对。','tool_calls':[]}
    engine=create_engine(f'sqlite:///{tmp_path / "chat.db"}');bootstrap_sqlite(engine)
    settings=SettingsStore(tmp_path/'settings.json');settings.update({'ai_key_saved':True})
    service=DashboardService(engine,archive_root=tmp_path/'archive',settings_store=settings,ai_key_loader=lambda:'synthetic-only',ai_client_factory=Model)
    def wait(predicate):
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            result=service.ai_task_status(tid)
            if predicate(result):return result
            time.sleep(.02)
        raise AssertionError('合成会话未达到预期状态')
    try:
        sid=service.ai_chat_new('deepseek-chat','standard','general')['id']
        tid=service.ai_chat_stream_start(sid,'将演示问卷标题改为新问卷标题','deepseek-chat','standard','general')['task']['id']
        result=wait(lambda v:any(e['kind']=='status' and e['payload'].get('state')=='waiting_confirmation' for e in v['events']))
        identity=next(e['payload']['proposal_id'] for e in result['events'] if e['kind']=='configuration_wait')
        assert len(requests)==2 and site.calls[-1][2]['operation']=='inspect'
        assert service.ai_task_status(tid)['task']['status']=='running'
        if decision=='natural':service.ai_chat_steer(sid,tid,'确认','synthetic-confirm')
        else:assert service.ai_config_change(sid,identity,decision)['status']==status
        result=wait(lambda v:v['task']['status'] in {'completed','failed','cancelled'})
        assert result['task']['status']=='completed',result['task'].get('error')
        actual=next(json.loads(m['content']) for m in requests[-1] if m.get('name')=='propose_campus_web_action')
        assert len(requests)==3 and actual['status']==status
        assert service.ai_chat_sessions()['items'][0]['task_state']=='completed'
    finally:service.close();engine.dispose()


def test_business_error_is_not_mislabeled_as_disconnection(bridge):
    _, client, site = bridge
    def fail(*args): raise CampusWebError('页面已经变化，请重新读取。', category='conflict', retryable=True)
    site.rpc = fail
    with pytest.raises(CampusWebError) as error: proposal(client)
    assert '页面已经变化' in str(error.value) and '未连接' not in str(error.value)
    assert error.value.category == 'conflict' and error.value.retryable is True
    assert client.call('status')['execution_connection']['status'] == 'connected'
    engine = create_engine('sqlite://')
    try:
        registry = ReadOnlyToolRegistry(engine, campus_web=client, config_scope='session-one')
        with pytest.raises(AgentToolError) as failure:
            registry.execute('campus_web_read', {'site':'questionnaire'}, TOOL_NAMES)
        assert failure.value.category == 'conflict'
        assert failure.value.recovery['tool'] == 'campus_web_read'
    finally: engine.dispose()


def test_inspect_needs_login_cannot_make_confirmation_card(bridge):
    _, client, site = bridge
    site.rpc = lambda *args: {'status':'needs_login','instruction':'请手动登录'}
    with pytest.raises(CampusWebError, match='目标尚不可操作') as error: proposal(client)
    assert error.value.category == 'conflict'


def test_apply_needs_login_is_not_success(bridge):
    _, client, site = bridge
    row = proposal(client)
    site.rpc = lambda *args: {'status':'needs_login','instruction':'请手动登录'}
    result = client.act(row['proposal_id'], 'session-one', 'apply')
    assert result['status'] == 'conflict' and '请手动登录' in result['error']


def test_missing_socket_is_connection_error(tmp_path):
    with pytest.raises(CampusWebError) as error: CampusWebClient(tmp_path).call('status')
    assert error.value.category == 'connection' and '未连接' in str(error.value)

def test_full_web_access_executes_without_pending_confirmation(bridge):
    broker,client,site=bridge
    broker.access_provider=lambda:'full'
    row=proposal(client)
    assert row['status']=='applied'
    assert any(c[2]['operation']=='fill' for c in site.calls)
    assert row['execution']['page']['status']=='ready'
    assert client.call('status')['access_mode']=='full'
    # 权限来自桌面策略，模型不能通过参数自行授予。
    with pytest.raises(CampusWebError):
        client.call('propose',{'site':'questionnaire','operation':'click','ref':'e1','snapshot_id':str(uuid.uuid4()),'full':True},'session-one')


def test_confirm_web_access_keeps_card_and_scope(bridge):
    broker,client,site=bridge;broker.access_provider=lambda:'confirm'
    row=proposal(client)
    assert row['status']=='pending' and site.calls[-1][2]['operation']=='inspect'
    broker.access_provider=lambda:'full'
    assert client.act(row['proposal_id'],'session-one','reject')['status']=='rejected'


def test_click_button_name_value_is_ignored_but_invalid_values_still_blocked(bridge):
    broker,client,site=bridge;broker.access_provider=lambda:'full'
    args=dict(site='questionnaire',operation='click',ref='e1',snapshot_id=str(uuid.uuid4()),value='填空')
    result=client.call('propose',args,'regression')
    assert result['status']=='applied'
    assert next(c[2] for c in site.calls if c[2]['operation']=='click')['value']==''
    for value in (False,'x'*5001,'\x00'):
        with pytest.raises(CampusWebError):client.call('propose',dict(args,value=value),'regression')
    with pytest.raises(CampusWebError,match='缺少value'):
        client.call('propose',{k:v for k,v in dict(args,operation='fill').items() if k!='value'},'regression')


@pytest.mark.parametrize('mode',['confirm','full'])
def test_library_existing_reserve_is_scoped_readonly_receipt_and_idempotent(tmp_path,mode):
    from types import SimpleNamespace
    receipts=[];calls=[]
    broker=CampusWebBroker(tmp_path,lambda:pytest.fail('no DOM'),access_provider=lambda:mode,
        receipt_recorder=lambda *args:receipts.append(args) or True)
    target=dict(date='2030-01-02',start_time='08:00',end_time='09:00',seat='TEST-01',area='东区')
    def inspect(profile,**args):
        calls.append((profile,args))
        return dict(target,status='verified',verified=True,reserved=True,submitted=False,existing_booking=True,
                    booking_id='1234567',owner_fingerprint='b'*64,seat_id='100',area_id='35',
                    message='已核实已有预约，不重复提交')
    broker.library=SimpleNamespace(inspect_existing_reserve=inspect,
        prepare_reserve=lambda *a,**k:pytest.fail('no prepare'),reserve=lambda *a,**k:pytest.fail('no POST'))
    broker._library_retry_nonce=lambda *a,**k:pytest.fail('no nonce')
    try:
        first=broker.library_dispatch('library_reserve',target,'session-one')
        assert first['status']=='applied' and first['execution']['existing_booking']
        assert first['execution']['submitted'] is False and first['execution']['history_recorded']
        assert first['execution']['booking_id']=='1234567' and len(receipts)==1
        assert receipts[0][1]=='library_reserve' and receipts[0][2]['booking_id']=='1234567'
        assert 'request_id' not in broker.rows[first['proposal_id']]['command']
        assert broker.library_dispatch('library_reserve',target,'session-one')['proposal_id']==first['proposal_id']
        assert len(calls)==2 and len(receipts)==2
        other=broker.library_dispatch('library_reserve',target,'session-two')
        assert other['proposal_id']!=first['proposal_id'] and len(calls)==3
    finally:broker.vault.close()


@pytest.mark.parametrize('supports_inspect',[True,False])
def test_library_missing_existing_reserve_or_old_callback_keeps_prepare_flow(tmp_path,supports_inspect):
    from types import SimpleNamespace
    calls=[];target=dict(date='2030-01-02',start_time='08:00',end_time='09:00',seat='TEST-01',area='东区')
    broker=CampusWebBroker(tmp_path,lambda:pytest.fail('no DOM'))
    def prepare(profile,**args):
        calls.append('prepare');return dict(target,revision='a'*24,owner_fingerprint='b'*64,seat_id='100',area_id='35')
    broker.library=SimpleNamespace(prepare_reserve=prepare)
    if supports_inspect:broker.library.inspect_existing_reserve=lambda *a,**k:calls.append('inspect')
    try:
        result=broker.library_dispatch('library_reserve',target,'session-one')
        assert result['status']=='pending' and 'execution' not in result
        assert calls==(['inspect','prepare'] if supports_inspect else ['prepare'])
    finally:broker.vault.close()


@pytest.mark.parametrize('change',[dict(status='unknown'),dict(verified=False),dict(reserved=False),dict(submitted=True),dict(existing_booking=False)])
def test_library_inspection_without_verified_readonly_proof_cannot_acknowledge(tmp_path,change):
    from types import SimpleNamespace
    target=dict(date='2030-01-02',start_time='08:00',end_time='09:00',seat='TEST-01',area='东区')
    read=dict(target,status='verified',verified=True,reserved=True,submitted=False,existing_booking=True)
    read.update(change)
    broker=CampusWebBroker(tmp_path,lambda:pytest.fail('no DOM'))
    broker.library=SimpleNamespace(inspect_existing_reserve=lambda *a,**k:read,
        prepare_reserve=lambda *a,**k:dict(target,revision='a'*24,owner_fingerprint='b'*64,seat_id='100',area_id='35'))
    try:
        result=broker.library_dispatch('library_reserve',target,'session-one')
        assert result['status']=='pending' and 'execution' not in result
    finally:broker.vault.close()


class LibraryLifecycleSite:
    """官方协议的合成回读，保留真实 LibraryService 持久账与 broker 路径。"""
    target=dict(date='2030-01-02',start_time='08:00',end_time='09:00',seat='TEST-01',area='东区',
                seat_id='100',area_id='35',revision='a'*24,owner_fingerprint='b'*64)
    def __init__(self):
        self.items=[];self.posts=0;self.cancels=0;self.calls=[];self.unknown=False;self.cancelled=False
    def status(self):return dict(states=[dict(site='library_seat',profile='default',phase='loaded')])
    def summary(self,**values):
        return dict(auth_verified=True,complete_verified=not self.unknown,has_more=False,
                    coverage=dict(account_verified=True,begin_date=self.target['date'],end_date=self.target['date']),
                    items=[dict(row) for row in self.items],**values)
    def rpc(self,site,profile,command,**kwargs):
        self.calls.append(dict(command));action=command['action']
        if action=='availability':return dict(status='ready',verified=True,items=[dict(self.target,available=True)])
        if action=='bookings':return self.summary(status='ready',verified=True)
        if action=='reserve':
            self.posts+=1;self.cancelled=False
            self.items=[dict(self.target,booking_id=str(7000000+self.posts),booking_fingerprint='d'*64,
                             business_status='approved',cancellable=True,cancellation_mode='cancel')]
            return dict(self.items[0],status='verified',verified=True,reserved=True,submitted=True)
        if action=='cancel':
            self.cancels+=1;self.items=[];self.cancelled=True
            return self.summary(status='verified',verified=True,cancelled=True,absence_verified=True,
                **{key:value for key,value in command.items() if key in self.target or key in {'booking_id','booking_fingerprint'}})
        assert action=='reconcile'
        if self.unknown:return self.summary(status='unknown',verified=False,reserved=False)
        if command['write_action']=='cancel':
            return self.summary(status='verified' if self.cancelled else 'unknown',verified=self.cancelled,
                cancelled=self.cancelled,absence_verified=self.cancelled,
                **{key:value for key,value in command.items() if key in self.target or key in {'booking_id','booking_fingerprint'}})
        if self.items:return self.summary(status='verified',verified=True,reserved=True,**self.items[0])
        return self.summary(status='unknown',verified=False,reserved=False)


@pytest.mark.parametrize('existing',[True,False])
def test_library_same_scope_verified_cancel_allows_new_reserve_and_preserves_history(tmp_path,existing):
    from copy import deepcopy
    site=LibraryLifecycleSite();receipts=[]
    broker=CampusWebBroker(tmp_path,lambda:site,access_provider=lambda:'full',
        receipt_recorder=lambda *args:receipts.append(args) or True)
    target={key:value for key,value in site.target.items() if key not in {'revision','owner_fingerprint'}}
    if existing:
        site.items=[dict(site.target,booking_id='6999999',booking_fingerprint='d'*64,
                         business_status='approved',cancellable=True,cancellation_mode='cancel')]
    try:
        first=broker.library_dispatch('library_reserve',target,'session-one')
        assert first['status']=='applied'
        previous=deepcopy(broker.rows[first['proposal_id']])
        with broker.library._db() as db:
            old_reserve=db.execute('SELECT identity,result FROM operations WHERE scope=?',
                (broker.library._scope('default','reserve',site.target),)).fetchall()
        cancelled=broker.library_dispatch('library_cancel',dict(target,booking_id=first['execution']['booking_id']),'session-one')
        assert cancelled['execution']['cancelled'] and cancelled['status']=='applied'
        second=broker.library_dispatch('library_reserve',target,'session-one')
        assert second['status']=='applied' and second['execution']['reserved']
        assert second['proposal_id']!=first['proposal_id'] and second['execution']['booking_id']!=first['execution']['booking_id']
        assert site.posts==(1 if existing else 2) and site.cancels==1
        assert broker.rows[first['proposal_id']]==previous
        with broker.library._db() as db:
            for identity,result in old_reserve:
                assert db.execute('SELECT result FROM operations WHERE identity=?',(identity,)).fetchone()[0]==result
        posts=site.posts
        refreshed=broker.library_dispatch('library_reserve',target,'session-one')
        assert refreshed['proposal_id']==second['proposal_id'] and refreshed['execution']['existing_booking']
        assert site.posts==posts
    finally:broker.vault.close()


@pytest.mark.parametrize('existing',[True,False])
def test_library_cached_applied_unknown_refresh_never_releases_or_posts(tmp_path,existing):
    from copy import deepcopy
    site=LibraryLifecycleSite();broker=CampusWebBroker(tmp_path,lambda:site,access_provider=lambda:'full')
    target={key:value for key,value in site.target.items() if key not in {'revision','owner_fingerprint'}}
    if existing:site.items=[dict(site.target,booking_id='6999999',booking_fingerprint='d'*64,business_status='approved')]
    try:
        first=broker.library_dispatch('library_reserve',target,'session-one');previous=deepcopy(broker.rows[first['proposal_id']])
        site.items=[];site.cancelled=True;site.unknown=True;posts=site.posts
        for _ in range(2):
            fresh=broker.library_dispatch('library_reserve',target,'session-one')
            assert fresh['status']=='conflict' and fresh['execution']['status']=='unknown'
            assert fresh['proposal_id']==first['proposal_id'] and site.posts==posts
        assert broker.rows[first['proposal_id']]==previous
        assert first['proposal_id'] in broker.library_proposals.values()
    finally:broker.vault.close()


def test_library_sending_proposal_remains_claimed_without_new_request(tmp_path):
    site=LibraryLifecycleSite();broker=CampusWebBroker(tmp_path,lambda:site)
    target={key:value for key,value in site.target.items() if key not in {'revision','owner_fingerprint'}}
    try:
        first=broker.library_dispatch('library_reserve',target,'session-one')
        row=broker.rows[first['proposal_id']];row['status']='applying';command=dict(row['command']);calls=len(site.calls)
        again=broker.library_dispatch('library_reserve',target,'session-one')
        assert again['proposal_id']==first['proposal_id'] and again['status']=='applying'
        assert row['command']==command and len(site.calls)==calls and site.posts==0
        assert first['proposal_id'] in broker.library_proposals.values()
    finally:broker.vault.close()


@pytest.mark.parametrize('found',[True,False])
def test_private_existing_only_scope_cannot_fall_back_to_write(tmp_path,monkeypatch,found):
    from sjtu_learning_assistant import campus_library_business_execution as business
    results=[];site=LibraryLifecycleSite();broker=CampusWebBroker(tmp_path,lambda:site,access_provider=lambda:'full')
    target={key:value for key,value in site.target.items() if key not in {'revision','owner_fingerprint'}}
    monkeypatch.setattr(business,'is_existing_booking_scope',lambda root,scope:scope=='private-scope',raising=False)
    monkeypatch.setattr(business,'record_result',lambda *args:results.append(args))
    if found:site.items=[dict(site.target,booking_id='6999999',business_status='approved')]
    broker._library_retry_nonce=lambda *a,**k:pytest.fail('no nonce')
    broker.library.prepare_reserve=lambda *a,**k:pytest.fail('no prepare')
    broker.library.reserve=lambda *a,**k:pytest.fail('no POST')
    try:
        if found:
            first=broker.library_dispatch('library_reserve',target,'private-scope')
            assert first['status']=='applied' and first['execution']['existing_booking']
            assert results[-1][1:3]==('private-scope','library_reserve')
            site.items=[];site.cancelled=True
        with pytest.raises(CampusWebError) as error:broker.library_dispatch('library_reserve',target,'private-scope')
        assert error.value.category=='verification' and site.posts==0
    finally:broker.vault.close()


def test_cancelled_old_booking_with_unknown_replacement_keeps_scope_claim(tmp_path):
    site=LibraryLifecycleSite();broker=CampusWebBroker(tmp_path,lambda:site,access_provider=lambda:'full')
    target={key:value for key,value in site.target.items() if key not in {'revision','owner_fingerprint'}}
    try:
        first=broker.library_dispatch('library_reserve',target,'session-one')
        site.cancelled=True
        site.items=[dict(site.target,booking_id='8888888',booking_fingerprint='e'*64,business_status='unknown')]
        native_rpc=site.rpc
        def rpc(site_name,profile,command,**kwargs):
            if command['action']=='reconcile' and command['write_action']=='cancel':
                result=native_rpc(site_name,profile,command,**kwargs);result['items']=[];return result
            if command['action']=='reconcile' and command['write_action']=='reserve':
                return site.summary(status='unknown',verified=False,reserved=False)
            return native_rpc(site_name,profile,command,**kwargs)
        site.rpc=rpc;posts=site.posts
        again=broker.library_dispatch('library_reserve',target,'session-one')
        assert again['status']=='conflict' and again['proposal_id']==first['proposal_id']
        assert site.posts==posts and first['proposal_id'] in broker.library_proposals.values()
    finally:broker.vault.close()


class EndedHistoryLifecycleSite(LibraryLifecycleSite):
    target=dict(date='2026-12-20',start_time='21:00',end_time='22:30',seat='LB2-M-001',area='B200-中区（M）',
                seat_id='3494',area_id='36',revision='a'*24,owner_fingerprint='b'*64)
    def rpc(self,site,profile,command,**kwargs):
        action=command['action']
        if action=='cancel':
            self.calls.append(dict(command));self.cancels+=1;self.cancelled=True
            self.items[0].update(status_code=1217,ended=True,business_status='ended',
                actual_end_date='2026-12-20',actual_end_time='20:31',cancellation_mode='end_early')
            return self.summary(status='verified',verified=True,cancelled=True,**self.items[0])
        if action=='reconcile' and self.cancelled:
            self.calls.append(dict(command))
            return self.summary(status='verified',verified=True,reserved=False,
                **({'cancelled':True} if command['write_action']=='cancel' else {}),**self.items[0])
        return super().rpc(site,profile,command,**kwargs)


@pytest.mark.parametrize('existing',[True,False])
def test_same_scope_rebook_with_official_ended_history_keeps_old_proposal_and_ledger(tmp_path,existing):
    from copy import deepcopy
    site=EndedHistoryLifecycleSite();broker=CampusWebBroker(tmp_path,lambda:site,access_provider=lambda:'full')
    target={key:value for key,value in site.target.items() if key not in {'revision','owner_fingerprint'}}
    if existing:site.items=[dict(site.target,booking_id='5048345',booking_fingerprint='d'*64,business_status='approved',cancellable=True)]
    try:
        first=broker.library_dispatch('library_reserve',target,'session-one')
        old=deepcopy(broker.rows[first['proposal_id']])
        with broker.library._db() as db:ledger=db.execute('SELECT identity,result FROM operations').fetchall()
        cancelled=broker.library_dispatch('library_cancel',dict(target,booking_id=first['execution']['booking_id']),'session-one')
        assert cancelled['execution']['cancelled'] and cancelled['execution']['ended']
        assert site.items[0]['status_code']==1217
        second=broker.library_dispatch('library_reserve',target,'session-one')
        assert second['status']=='applied' and second['execution']['reserved']
        assert second['proposal_id']!=first['proposal_id'] and site.posts==(1 if existing else 2)
        assert broker.rows[first['proposal_id']]==old
        with broker.library._db() as db:
            for identity,result in ledger:assert db.execute('SELECT result FROM operations WHERE identity=?',(identity,)).fetchone()[0]==result
    finally:broker.vault.close()


@pytest.mark.parametrize('change',[dict(business_status='unknown'),dict(business_status='awaiting_review'),dict(ended=False),dict(status_code=1089),dict(status_code='1217')])
def test_same_scope_unknown_history_never_releases_as_ended(tmp_path,change):
    site=EndedHistoryLifecycleSite();broker=CampusWebBroker(tmp_path,lambda:site,access_provider=lambda:'full')
    target={key:value for key,value in site.target.items() if key not in {'revision','owner_fingerprint'}}
    try:
        first=broker.library_dispatch('library_reserve',target,'session-one')
        broker.library_dispatch('library_cancel',dict(target,booking_id=first['execution']['booking_id']),'session-one')
        site.items[0].update(change);posts=site.posts
        again=broker.library_dispatch('library_reserve',target,'session-one')
        assert again['status']=='conflict' and again['proposal_id']==first['proposal_id'] and site.posts==posts
        assert first['proposal_id'] in broker.library_proposals.values()
    finally:broker.vault.close()
