"""普通AI原句、多业务原生回执与私有Cookie宿主的打开生命周期。"""
import io
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.browser_intent import browser_display_intent, execute_browser_display
from sjtu_learning_assistant.campus_web import CampusWebService,SITES

FIRST='开下交大问卷，转录也开着，都各开一页'
SECOND='都各开个窗口，我来回看'


class Process:
    def __init__(self):self.stdin=io.StringIO();self.returncode=None
    def poll(self):return self.returncode


def child_process(root,site,**state):
    child=root.for_site(site);process=Process();child.processes['default']=process
    if state:child.states['default']=dict(site=site,**state)
    return child,process


def commands(process):return [json.loads(line) for line in process.stdin.getvalue().splitlines()]


def test_cookie_only_live_host_without_state_really_opens_and_enters_context_status(tmp_path):
    root=CampusWebService(tmp_path,supported=True,multi_context=True)
    child,process=child_process(root,'transcribe')
    assert root.status()['contexts']==[]
    assert root.open('transcribe')['status']=='opening'
    assert [row['command'] for row in commands(process)]==['open']
    assert root.status()['contexts'][0]['site']=='transcribe'
    assert child.page_open_processes['default'] is process


def test_present_only_blank_host_still_needs_open_and_dispatch_does_not_prove_visibility(tmp_path):
    root=CampusWebService(tmp_path,supported=True,multi_context=True)
    child,process=child_process(root,'transcribe')
    assert root.present('transcribe')['status']=='dispatched'
    state=root.status()['contexts'][0]
    assert state['phase']=='opening' and state['visibility']=='hidden' and state['placement']=='hidden'
    root.open('transcribe');root.open('transcribe')
    assert [row['command'] for row in commands(process)]==['present','open']


def test_existing_loaded_form_and_already_started_load_are_not_navigated_again(tmp_path):
    root=CampusWebService(tmp_path,supported=True,multi_context=True)
    child,process=child_process(root,'questionnaire',phase='loaded',host='wj.sjtu.edu.cn',
        surface_mode='embedded',placement='hidden',visibility='hidden')
    assert root.open('questionnaire')['status']=='loaded' and commands(process)==[]
    root.present('questionnaire')
    assert child.states['default']['visibility']=='hidden' and child.states['default']['placement']=='hidden'
    child.states['default'].update(surface_mode='window',placement='detached',visibility='visible')
    root.open('questionnaire')
    assert [row['command'] for row in commands(process)]==['present']


def test_open_marker_from_previous_process_cannot_prove_replacement_page(tmp_path):
    root=CampusWebService(tmp_path,supported=True,multi_context=True)
    child,process=child_process(root,'transcribe',phase='opening')
    child.page_open_processes['default']=Process()
    root.open('transcribe')
    assert [row['command'] for row in commands(process)]==['open']


def test_two_original_words_inherit_only_latest_user_business_targets():
    first=browser_display_intent([],FIRST)
    assert first.sites==('questionnaire','transcribe') and first.profile=='default'
    messages=[dict(role='user',content=FIRST),dict(role='assistant',content='还打开邮箱和图书馆'),dict(role='user',content=SECOND)]
    assert browser_display_intent(messages,SECOND)==first
    messages.insert(-1,dict(role='user',content='文本分析大作业怎么提交'))
    assert browser_display_intent(messages,SECOND) is None
    assert browser_display_intent([dict(role='assistant',content=FIRST)],SECOND) is None
    assert browser_display_intent([], '分别打开问卷和转录窗口')==first


def test_followup_preserves_account_and_cannot_inherit_across_explicit_account_change():
    previous=FIRST+'，用备用账户'
    history=[dict(role='user',content=previous)]
    assert browser_display_intent(history,SECOND).profile=='secondary'
    assert browser_display_intent(history,SECOND+'，用默认账户') is None
    assert browser_display_intent([dict(role='user',content=FIRST)],SECOND+'，用备用账户') is None


@pytest.mark.parametrize('text',[
    '不要打开交大问卷和转录窗口','怎么打开交大问卷和转录窗口',
    '打开交大问卷并填写问卷，转录也开着','打开交大问卷并发布，转录各开一页',
    '打开转录窗口并开始录音','打开交大问卷窗口并读取内容',
    '图书馆预约10点到11点的座位，并打开问卷窗口','打开交大问卷窗口并配置API',
    '查看交大问卷和转录的内容','打开交大问卷',
    '打开问卷窗口并读取题目，转录也开着','打开问卷和转录窗口，把视频转录一下',
    '图书馆约个座位，问卷和转录各开窗口',
])
def test_only_pure_display_uses_shortcut_and_other_operations_keep_existing_flow(text):
    assert browser_display_intent([],text) is None


def status(*,missing=False,opening=False,hidden=False,duplicate=False,other_profile=False):
    rows=[dict(site=site,context=site,profile='default',phase='opening' if opening else 'loaded',
        host=SITES[site][1].split('/')[2],surface_mode='window',placement='hidden' if hidden else 'detached',
        visibility='hidden' if hidden else 'visible',auth='needs_login' if site=='questionnaire' else 'signed_in',
        presentation_id='a'*32 if site=='questionnaire' else 'b'*32,
        presentation_requested_id='a'*32 if site=='questionnaire' else 'b'*32)
        for site in ('questionnaire','transcribe')]
    if missing:rows.pop()
    if duplicate:rows.append(dict(rows[-1]))
    if other_profile:rows[-1]['profile']='secondary'
    return dict(contexts=rows,foreground=dict(default='transcribe'),access_mode='confirm')


class Campus:
    def __init__(self,states):self.states=iter(states);self.calls=[];self.latest=None
    def call(self,operation,arguments,scope):
        self.calls.append((operation,dict(arguments),scope))
        assert operation in {'open','status'}
        if operation=='open':
            assert arguments['mode']=='window'
            return dict(status='opening',site=arguments['site'],profile=arguments['profile'],
                presentation=dict(presentation_id='a'*32 if arguments['site']=='questionnaire' else 'b'*32))
        self.latest=next(self.states,self.latest)
        return self.latest


def invoke(campus,current=FIRST,history=None):
    engine=create_engine('sqlite://')
    try:
        _,presets=PresetLoader().load()
        registry=ReadOnlyToolRegistry(engine,campus_web=campus,config_scope='ordinary-browser-fixture')
        class Model:
            def chat_completion(self,*args,**kwargs):raise AssertionError('纯展示不让模型虚报或另调业务')
        events=[]
        result=AgentLoop(Model(),registry,presets['general'],sleeper=lambda delay:None).run(
            history or [dict(role='user',content=current)],user_text=current,max_tokens=500,temperature=0,
            event_callback=lambda kind,value:events.append((kind,value)))
        assert [value['call_id'] for kind,value in events if kind=='tool']==[row['call_id'] for row in result.tool_runs]
        assert all(row.get('started_at') and row.get('created_at') for row in result.tool_runs)
        return result
    finally:engine.dispose()


@pytest.mark.parametrize('current',[FIRST,SECOND])
def test_ordinary_ai_original_words_open_two_windows_and_conclude_only_from_native_state(current):
    campus=Campus([status(opening=True),status(hidden=True),status()])
    history=[dict(role='user',content=FIRST),dict(role='assistant',content='两窗口已打开'),dict(role='user',content=current)]
    result=invoke(campus,current,history)
    assert result.status=='completed' and '独立窗口' in result.content and '登录状态尚未核实' in result.content
    opens=[row for row in campus.calls if row[0]=='open']
    assert [row[1]['site'] for row in opens]==['questionnaire','transcribe']
    assert all(row[2]=='ordinary-browser-fixture' for row in campus.calls)
    assert len(opens)==2 and len(result.tool_runs)==5


@pytest.mark.parametrize('change',['missing','opening','hidden','duplicate','other_profile'])
def test_foreground_or_model_claim_cannot_substitute_for_window_evidence(change):
    campus=Campus([status(**{change:True})])
    result=invoke(campus)
    assert result.status=='failed' and '本轮没有提交' in result.content
    assert len([row for row in campus.calls if row[0]=='open'])==2
    assert len([row for row in campus.calls if row[0]=='status'])==8


def test_open_failure_keeps_other_context_and_does_not_retry():
    class Failed(Campus):
        def call(self,operation,arguments,scope):
            if operation=='open' and arguments['site']=='transcribe':
                from sjtu_learning_assistant.campus_web import CampusWebError
                self.calls.append((operation,dict(arguments),scope))
                raise CampusWebError('原生页面初始化失败')
            return super().call(operation,arguments,scope)
    campus=Failed([status(missing=True)])
    result=invoke(campus)
    assert result.status=='failed' and '原生页面初始化失败' in result.content
    assert len(campus.calls)==3


def test_missing_open_authority_performs_no_call():
    tools=SimpleNamespace(names={'campus_web_status'},execute=lambda *args:pytest.fail('不得绕过权限'))
    content,state,runs=execute_browser_display(browser_display_intent([],FIRST),tools,('campus_web_status',))
    assert state=='failed' and runs==[] and '未打开' in content


def test_blank_loaded_state_without_real_open_or_address_must_not_skip_open(tmp_path):
    root=CampusWebService(tmp_path,supported=True,multi_context=True)
    child,process=child_process(root,'transcribe',phase='loaded',host='',surface_mode='window')
    root.open('transcribe')
    assert [row['command'] for row in commands(process)]==['open']


def test_old_loaded_visible_surface_cannot_prove_new_present_receipt():
    stale=status()
    stale['contexts'][1]['presentation_id']='c'*32
    result=invoke(Campus([stale]))
    assert result.status=='failed' and '交大转录' in result.content


def test_native_event_pipe_marks_only_events_after_actual_present_handling():
    from sjtu_learning_assistant.campus_web_native_host import EventPipe,NativeCampusProcess
    pipe=EventPipe()
    pipe.write(json.dumps(dict(phase='loaded',visibility='visible'))+'\n')
    owner=SimpleNamespace(browser=SimpleNamespace(handle=lambda value:pipe.write(
        json.dumps(dict(phase='loaded',visibility='visible'))+'\n')),returncode=None,stdout=pipe)
    NativeCampusProcess.handle(owner,dict(command='present',presentation_id='a'*32))
    pipe.write(json.dumps(dict(type='transcription_cookies',cookies=[]))+'\n');pipe.close()
    events=[json.loads(line) for line in pipe]
    assert 'presentation_id' not in events[0] and events[1]['presentation_id']=='a'*32
    assert 'presentation_id' not in events[2]
