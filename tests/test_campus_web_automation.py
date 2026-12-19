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
