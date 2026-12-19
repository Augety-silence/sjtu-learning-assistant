"""模型到原生导航的完整协议，覆盖任意网址、历史及快照绑定。"""
import io
import json
import threading
import time
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.campus_web import CampusWebError, CampusWebService, address_target
from sjtu_learning_assistant.campus_web_automation import CampusWebBroker
from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.campus_intent import campus_intent, campus_followup


class NavigationSite:
    def __init__(self):self.calls=[];self.snapshot=str(uuid.uuid4());self.status_value='ready'
    def status(self):return {'access_mode':'full','states':[{'site':'web','phase':'loaded'}]}
    def open(self,site,profile):self.calls.append(('open',site));return {'status':'opening','site':site}
    def present(self,site,profile,mode):
        self.calls.append(('present',site,profile,mode))
        return {'status':'dispatched','site':site,'profile':profile,'surface_mode':mode,'placement':'detached'}
    def navigate(self,site,profile,action,url=None,*,wait=False):
        self.calls.append(('navigate',site,profile,action,url,wait))
        return {'status':self.status_value,'site':site,'url':url or 'https://i.sjtu.edu.cn/','navigation':{'can_go_back':False,'can_go_forward':False}}
    def rpc(self,site,profile,args):
        self.calls.append(('rpc',site,args))
        if args['operation']=='read':return {'status':'ready','snapshot_id':self.snapshot,'text':'个人课表查询','items':[{'ref':'e1','label':'个人课表查询','operations':['click']}]}
        if args['operation']=='inspect':return {'status':'ready','label':'个人课表查询','operations':['click']}
        return {'status':'dispatched'}


@pytest.fixture
def broker(tmp_path):
    site=NavigationSite();broker=CampusWebBroker(tmp_path,lambda:site,access_provider=lambda:'full')
    try:yield broker,site
    finally:broker.vault.close()


def dispatch(broker,op,args):return broker.dispatch({'operation':op,'arguments':args,'scope':'navigation-test'})


def test_arbitrary_address_open_and_back_return_fresh_page(broker):
    b,s=broker
    result=dispatch(b,'open',{'site':'web','url':'example.org/path?ticket=hidden'})
    assert s.calls[0]==('navigate','web','default','url','https://example.org/path?ticket=hidden',True)
    assert result['status']=='ready' and result['execution']['page']['snapshot_id']==s.snapshot
    assert 'ticket=hidden' not in json.dumps(result)
    result=dispatch(b,'navigate',{'site':'web','action':'back'})
    assert s.calls[-2][3]=='back' and result['execution']['page']['text']=='个人课表查询'


def test_open_window_uses_same_service_and_keeps_default_open_behavior(broker):
    b,s=broker
    plain=dispatch(b,'open',{'site':'library_seat'})
    assert plain=={'status':'opening','site':'library_seat'} and s.calls==[('open','library_seat')]
    s.calls.clear()
    result=dispatch(b,'open',{'site':'library_seat','profile':'secondary','mode':'window'})
    assert s.calls==[('open','library_seat'),('present','library_seat','secondary','window')]
    assert result['status']=='opening' and result['presentation']['surface_mode']=='window'
    assert result['presentation']['profile']=='secondary'


def test_url_open_window_navigates_then_presents_actual_site_before_read(broker):
    b,s=broker
    result=dispatch(b,'open',{'site':'web','url':'i.sjtu.edu.cn','mode':'window'})
    assert s.calls[0]==('navigate','teaching','default','url','https://i.sjtu.edu.cn',True)
    assert s.calls[1]==('present','teaching','default','window')
    assert s.calls[2][0:2]==('rpc','teaching')
    assert result['status']=='ready' and result['presentation']['site']=='teaching'
    assert result['execution']['page']['snapshot_id']==s.snapshot


def test_window_uses_native_navigation_actual_site_and_preserves_loading_gate(broker):
    b,s=broker
    def navigate(site,profile,action,url,*,wait):
        s.calls.append(('navigate',site,profile,action,url,wait))
        return {'status':'loading','site':'library_seat'}
    s.navigate=navigate
    result=dispatch(b,'open',{'site':'web','url':'i.sjtu.edu.cn','mode':'window'})
    assert s.calls[1]==('present','library_seat','default','window')
    assert result['status']=='loading' and result['site']=='library_seat' and 'execution' not in result
    assert len(s.calls)==2


@pytest.mark.parametrize('mode', [None,False,1,'embedded','hidden','browser',' window '])
def test_open_rejects_invalid_window_mode_before_navigation(broker,mode):
    b,s=broker
    with pytest.raises(CampusWebError):dispatch(b,'open',{'site':'library_seat','mode':mode})
    assert not s.calls


@pytest.mark.parametrize('operation,arguments', [
    ('navigate',{'site':'library_seat','action':'reload','mode':'window'}),
    ('read',{'site':'library_seat','mode':'window'}),
    ('open',{'site':'web','url':'file:///tmp/private','mode':'window'}),
    ('open',{'site':'library_seat','mode':'window','script':'document.cookie'}),
])
def test_window_option_keeps_existing_parameter_and_url_guards(broker,operation,arguments):
    b,s=broker
    with pytest.raises(CampusWebError):dispatch(b,operation,arguments)
    assert not s.calls


def test_window_requires_existing_scope_and_propagates_present_failure(broker):
    b,s=broker
    with pytest.raises(CampusWebError):
        b.dispatch({'operation':'open','arguments':{'site':'library_seat','mode':'window'},'scope':''})
    assert not s.calls
    def present(*args):raise CampusWebError('当前网页已切换。',category='conflict',retryable=True)
    s.present=present
    with pytest.raises(CampusWebError) as failure:dispatch(b,'open',{'site':'library_seat','mode':'window'})
    assert failure.value.category=='conflict' and s.calls==[('open','library_seat')]


@pytest.mark.parametrize('action',['forward','reload'])
def test_toolbar_navigation_needs_no_dom_control(broker,action):
    b,s=broker
    result=dispatch(b,'navigate',{'site':'web','action':action})
    assert result['status']=='ready' and s.calls[0][3]==action
    assert not any(c[0]=='rpc' and c[2]['operation'] in {'inspect','click'} for c in s.calls)


@pytest.mark.parametrize('url',['file:///etc/passwd','javascript:alert(1)','data:text/html,x','https://user:password@example.org/','https://example.org:0/'])
def test_navigation_rejects_unsafe_address_before_sending(broker,url):
    b,s=broker
    with pytest.raises(CampusWebError):dispatch(b,'navigate',{'site':'web','action':'url','url':url})
    assert not s.calls


def test_no_history_explicit_and_loading_does_not_read_stale_page(broker):
    b,s=broker;s.status_value='no_history'
    result=dispatch(b,'navigate',{'site':'web','action':'back'})
    assert result['status']=='no_history'
    s.calls.clear();s.status_value='loading'
    result=dispatch(b,'navigate',{'site':'web','action':'url','url':'i.sjtu.edu.cn'})
    assert result['site']=='teaching' and 'execution' not in result
    assert len(s.calls)==1


def test_cross_site_navigation_binds_short_snapshot_to_actual_site(broker):
    b,s=broker
    class Client:
        def call(self,op,args,scope):return dispatch(b,op,args)
    engine=create_engine('sqlite://')
    try:
        registry=ReadOnlyToolRegistry(engine,campus_web=Client(),config_scope='navigation-test')
        names=registry.names
        result=registry.execute('campus_web_open',{'site':'web','url':'i.sjtu.edu.cn'},names).result
        page=result['execution']['page']
        assert result['site']=='teaching' and page['snapshot_id']=='p1'
        applied=registry.execute('propose_campus_web_action',{'site':'teaching','snapshot_id':'p1','ref':'e1','operation':'click'},names).result
        assert applied['status']=='applied' and s.calls[-1][1]=='teaching'
    finally:engine.dispose()


def test_teaching_and_explicit_foreign_urls_route_without_canvas_or_example():
    teaching=campus_intent('登录教学信息服务网查询我的课程信息')
    assert teaching.site=='teaching' and teaching.open_requested
    external=campus_intent('打开https://example.org/private并查看网页')
    assert external.site=='web' and external.url=='https://example.org/private'
    assert address_target('https://i.sjtu.edu.cn/','web')[1]=='teaching'
    continued=campus_intent(campus_followup([{'role':'user','content':'登录教学信息服务网查询我的课程信息'}],'继续'))
    assert continued.site=='teaching' and not continued.open_requested
    assert not campus_intent('浏览器后退到上一页').open_requested


def test_agent_can_recover_with_native_back_then_click_personal_timetable(broker):
    b,s=broker
    class Client:
        def call(self,op,args,scope):return dispatch(b,op,args)
    class Model:
        def __init__(self):self.turn=0
        def chat_completion(self,messages,**kwargs):
            self.turn+=1
            names={v['function']['name'] for v in kwargs['tools']}
            assert 'campus_web_navigate' in names and 'list_courses' not in names
            if self.turn==1:
                assert '个人课表查询' in messages[0]['content']
                name='campus_web_navigate';args={'site':'teaching','action':'back'}
            elif self.turn==2:
                page=json.loads(messages[-1]['content'])['execution']['page']
                name='propose_campus_web_action';args={'site':'teaching','operation':'click','ref':'e1','snapshot_id':page['snapshot_id']}
            else:return {'content':'已进入个人课表查询。','tool_calls':[]}
            return {'content':'','tool_calls':[{'id':str(self.turn),'type':'function','function':{'name':name,'arguments':json.dumps(args)}}]}
    engine=create_engine('sqlite://')
    try:
        _,presets=PresetLoader().load();registry=ReadOnlyToolRegistry(engine,campus_web=Client(),config_scope='navigation-test')
        question='登录教学信息服务网查询我的课程信息'
        result=AgentLoop(Model(),registry,presets['general']).run([{'role':'user','content':question}],user_text=question,max_tokens=500,temperature=0)
        assert result.status=='completed'
        assert [c[3] for c in s.calls if c[0]=='navigate']==['back']
        assert any(c[0]=='rpc' and c[2]['operation']=='click' for c in s.calls)
    finally:engine.dispose()


def test_service_waits_for_native_completion_and_marks_loading():
    class Process:
        stdin=io.StringIO();stdout=io.StringIO()
        def poll(self):return None
    p=Process();service=CampusWebService(Path('/tmp/navigation-fixture'),supported=True)
    service.processes['default']=p
    def send(profile,command,site,payload):
        assert service.states[profile]['phase']=='opening'
        def complete():
            time.sleep(.03)
            with service.lock:
                pending=service.pending[payload['request_id']]
                pending[2].update(result={'status':'ready','site':'teaching'})
                service.states[profile]={'phase':'loaded','site':'teaching','host':'i.sjtu.edu.cn'}
                pending[1].set()
        threading.Thread(target=complete).start()
    service._send=send
    result=service.navigate('web','default','url','i.sjtu.edu.cn',wait=True)
    assert result['status']=='ready' and result['site']=='teaching' and not service.pending


def test_repeated_valid_table_headers_do_not_abort_course_reply_stream():
    from sjtu_learning_assistant.agent_runtime.output_guard import has_output_loop
    blocks=['### 星期'+str(day)+'\n| 节次 | 课程 | 时间/地点 | 教师 | 考核方式 | 学分 |\n|------|------|-----------|------|----------|------|\n| '+str(day)+' | 课程'+str(day)+' | 教室'+str(day)+' | 教师'+str(day)+' | 笔试 | 2 |' for day in range(1,6)]
    text='\n\n'.join(blocks)
    for end in range(1,len(text)+1):assert not has_output_loop(text[:end])
    # 整个表格和数据原样重复仍应被拦截。
    assert has_output_loop('\n\n'.join([blocks[0]]*4))


def test_repeated_prose_remains_blocked():
    from sjtu_learning_assistant.agent_runtime.output_guard import has_output_loop
    paragraph='当前页面一直没有变化，我需要反复读取页面才能继续操作，请您再次确认是否继续。'
    assert has_output_loop('\n'.join([paragraph]*4))
