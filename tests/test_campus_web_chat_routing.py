import json
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.campus_intent import campus_intent
from sjtu_learning_assistant.ai_classifier import AIClassificationError, AIToolsUnsupportedError


@pytest.mark.parametrize('text,site,opening', [
    ('把这个登录到问卷平台完成题目设置', 'questionnaire', True),
    ('打开Canvas网页并读取课程要求', 'canvas', True),
    ('内置浏览器能不能读取问卷平台', 'questionnaire', False),
    ('不要打开问卷平台，只解释登录流程', 'questionnaire', False),
    ('在问卷平台里怎么配置题目', 'questionnaire', False),
])
def test_campus_intent_preserves_action_and_help(text,site,opening):
    intent=campus_intent(text)
    assert intent.site==site and intent.open_requested is opening


@pytest.mark.parametrize('text', ['设计一份问卷', '配置交大邮箱IMAP接口', '在线搜索上海交通大学官网', 'Canvas API密钥设置', '怎么修改模型配置'])
def test_non_browser_tasks_keep_existing_routes(text):
    assert campus_intent(text) is None


class WebClient:
    def __init__(self):self.calls=[]
    def call(self,operation,arguments,scope):
        self.calls.append((operation,arguments,scope))
        if operation=='status':return {'supported':True,'states':[{'site':'questionnaire','phase':'loaded'}]}
        if operation=='open':return {'status':'opening','site':arguments['site']}
        if operation=='read':return {'status':'ready','text':'原生页面内容','items':[]}
        raise AssertionError(operation)


def test_read_ignores_only_surplus_snapshot_and_keeps_request_strict():
    from sjtu_learning_assistant.campus_web import CampusWebError
    from sjtu_learning_assistant.agent_runtime.tools import AgentToolError
    class StrictClient:
        def call(self, operation, arguments, scope):
            assert operation == 'read' and 'snapshot_id' not in arguments
            if set(arguments) - {'site', 'profile', 'query'}:
                raise CampusWebError('网页操作未授权。')
            return {'status':'ready', 'snapshot_id':'fresh-current-page', 'items':[]}
    engine = create_engine('sqlite://')
    try:
        registry = ReadOnlyToolRegistry(engine, campus_web=StrictClient(), config_scope='regression')
        args = {'site':'questionnaire', 'snapshot_id':'p999', 'query':'姓名'}
        result = registry.execute('campus_web_read', args, ('campus_web_read',)).result
        assert result['snapshot_id'] == 'p1' and args['snapshot_id'] == 'p999'
        with pytest.raises(AgentToolError):
            registry.execute('campus_web_read', dict(args, script='untrusted'), ('campus_web_read',))
    finally:
        engine.dispose()


def test_campus_partial_timeout_recovers_without_replaying_completed_action():
    class Client(WebClient):
        def call(self, operation, arguments, scope):
            if operation == 'status':return {'access_mode':'full','supported':True,'states':[]}
            return super().call(operation, arguments, scope)
    class Model:
        def __init__(self):self.calls=0
        def chat_completion(self, messages, **kwargs):
            self.calls+=1
            if self.calls == 1:
                error=AIClassificationError('模型响应中断', category='timeout')
                error.partial_response={'content':'未完成片段','tool_calls':[{'function':{'name':'propose_campus_web_action','arguments':'{"operation":"click"'}}]}
                error.emitted_output=True
                raise error
            assert '其中未完成的工具调用没有执行' in messages[-1]['content']
            assert '原任务剩余步骤' in messages[-1]['content']
            assert '填写已有默认空题' not in messages[-1]['content']
            return {'content':'已重新读取核对。','tool_calls':[]}
    engine=create_engine('sqlite://');model=Model();events=[]
    try:
        _,presets=PresetLoader().load()
        registry=ReadOnlyToolRegistry(engine,campus_web=Client(),config_scope='regression')
        question='读取问卷平台当前页面'
        result=AgentLoop(model,registry,presets['general']).run([{'role':'user','content':question}],user_text=question,max_tokens=400,temperature=0,event_callback=lambda kind,payload:events.append((kind,payload)))
        assert result.status=='completed' and model.calls==2
        assert not any(r['tool_name']=='propose_campus_web_action' for r in result.tool_runs)
        assert any(kind=='status' and payload['state']=='recovering' for kind,payload in events)
    finally:engine.dispose()


def test_campus_no_output_retry_uses_extended_task_time_limit():
    clock=[0.0];calls=[]
    class Model:
        def chat_completion(self, messages, **kwargs):
            calls.append(True)
            if len(calls)==1:
                clock[0]=350.0
                raise AIClassificationError('首次响应超时',category='timeout')
            return {'content':'已读取核对。','tool_calls':[]}
    engine=create_engine('sqlite://')
    try:
        _,presets=PresetLoader().load()
        registry=ReadOnlyToolRegistry(engine,campus_web=WebClient(),config_scope='regression')
        question='读取问卷平台当前页面'
        result=AgentLoop(Model(),registry,presets['general'],clock=lambda:clock[0],sleeper=lambda _:None).run([{'role':'user','content':question}],user_text=question,max_tokens=400,temperature=0)
        assert result.status=='completed' and len(calls)==2
    finally:engine.dispose()


def test_repeated_reads_in_edit_task_stop_without_false_completion():
    class Model:
        def chat_completion(self, messages, **kwargs):
            return {'content':'再读取不存在的题目','tool_calls':[{'id':str(len(messages)),'type':'function','function':{'name':'campus_web_read','arguments':'{"site":"questionnaire"}'}}]}
    engine=create_engine('sqlite://')
    try:
        _,presets=PresetLoader().load()
        registry=ReadOnlyToolRegistry(engine,campus_web=WebClient(),config_scope='regression')
        question='继续编辑问卷平台并设置题目'
        result=AgentLoop(Model(),registry,presets['general']).run([{'role':'user','content':question}],user_text=question,max_tokens=400,temperature=0)
        assert result.status=='failed' and result.steps==9
        assert '未执行后续编辑' in result.content
    finally:engine.dispose()


def test_read_stall_recovery_preserves_existing_survey_and_identity_rules():
    class Model:
        def __init__(self): self.calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            if self.calls <= 3:
                return {'content':'', 'tool_calls':[{'id':str(self.calls),'type':'function','function':{'name':'campus_web_read','arguments':'{"site":"questionnaire"}'}}]}
            recovery = messages[-1]['content']
            assert '原任务只要求保存、核验或恢复时，不得新增或改题' in recovery
            assert '原有填写权限和已完成步骤' in recovery
            assert '校内登录使用个人信息自动填充、公开问卷使用普通填空' in recovery
            assert '这些题目尚未创建' not in recovery
            assert 'blocking_warning或data_loss停止自动保存' in recovery
            return {'content':'当前仅完成读取，保存核验尚未完成。','tool_calls':[]}
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        registry = ReadOnlyToolRegistry(engine, campus_web=WebClient(), config_scope='regression')
        question = '继续编辑问卷平台，只保存并核验现有题目，不增删题'
        model = Model()
        AgentLoop(model, registry, presets['general']).run([{'role':'user','content':question}], user_text=question,max_tokens=400,temperature=0)
        assert model.calls == 4
    finally: engine.dispose()


@pytest.mark.parametrize('large_context',[False,True])
def test_actual_chat_definitions_and_live_preflight_with_old_history(large_context):
    engine=create_engine('sqlite://');web=WebClient();requests=[]
    attachments=SimpleNamespace(search=lambda *args,**kwargs:{'items':[{'id':7,'name':'问卷.docx','summary':'演示题目'}]})
    knowledge=SimpleNamespace(wiki=lambda **kwargs:(_ for _ in ()).throw(AssertionError('网页任务不得读取课程Wiki')))
    registry=ReadOnlyToolRegistry(engine,campus_web=web,config_scope='test-session',ai_file_service=attachments,attachment_ids=[7],compiled_knowledge=knowledge)
    _,presets=PresetLoader().load()
    class Model:
        def chat_completion(self,messages,**kwargs):
            requests.append((messages,kwargs))
            if len(requests)==1:
                return {'content':'','tool_calls':[{'id':'read-web','type':'function','function':{'name':'campus_web_read','arguments':json.dumps({'site':'questionnaire'})}}]}
            assert any(m.get('name')=='campus_web_read' and '原生页面内容' in m['content'] for m in messages)
            return {'content':'已读取当前问卷页面，题目尚未设置。','tool_calls':[]}
    question='把这个登录到问卷平台完成题目设置'
    messages=[{'role':'assistant','content':'旧版本说明：内置浏览器的正文不会提供给AI，无法填写。'}, {'role':'user','content':question}]
    if large_context:messages.insert(0,{'role':'system','content':'附件摘要'*3000})
    try:
        result=AgentLoop(Model(),registry,presets['general']).run(messages,user_text=question,max_tokens=700,temperature=0,attachment_ids=[7])
        assert result.status=='completed'
        names={d['function']['name'] for d in requests[0][1]['tools']}
        assert {'campus_web_read','propose_campus_web_action','read_ai_attachment_text'}<=names
        assert 'browse_knowledge_wiki' not in names and 'get_deadlines' not in names
        system=requests[0][0][0]['content']
        assert '无须用户添加MCP' in system and 'campus_web_status' in system and 'supported' in system
        assert '问卷个人信息题型约束' in system
        assert '要求校内用户登录的问卷' in system and '左侧“个人信息”分组' in system
        assert '公开问卷需要收集此类信息时使用普通“填空”题' in system
        assert '创建者当前已登录不代表填写者必须登录' in system
        assert '回读题目与自动填充/身份绑定设置' in system
        assert len(system)<=13500
        assert [run['tool_name'] for run in result.tool_runs]==['campus_web_status','campus_web_open','search_ai_attachments','campus_web_read']
        assert all(run['status']=='ok' for run in result.tool_runs)
        assert [c[0] for c in web.calls]==['status','open','read']
    finally:engine.dispose()


def test_unsupported_model_does_not_silently_drop_browser_tools():
    engine=create_engine('sqlite://');web=WebClient();calls=[]
    registry=ReadOnlyToolRegistry(engine,campus_web=web,config_scope='test-session')
    _,presets=PresetLoader().load()
    class Model:
        def chat_completion(self,*args,**kwargs):
            calls.append(kwargs)
            raise AIToolsUnsupportedError('unsupported')
    try:
        with pytest.raises(AIClassificationError,match='无需配置额外MCP') as error:
            AgentLoop(Model(),registry,presets['general']).run([{'role':'user','content':'打开问卷平台'}],user_text='打开问卷平台',max_tokens=500,temperature=0)
        assert error.value.category=='unsupported_tools' and len(calls)==1
    finally:engine.dispose()


@pytest.mark.parametrize('text', ['确认', '请读取', '都可以的，操作', '全部完成，对的', '创建问卷', '再试试'])
def test_campus_short_followups_keep_user_task(text):
    messages=[{'role':'user','content':'打开交大问卷平台，按已上传的Word设置题目，标题你安排'},
              {'role':'assistant','content':'错误旧回答：未连接'}, {'role':'user','content':'再试试'},
              {'role':'user','content':text}]
    question=AgentLoop._followup_question(messages,text)
    assert '标题你安排' in question and campus_intent(question).site=='questionnaire'
    assert campus_intent(question).open_requested is False
    assert '错误旧回答' not in question


def test_short_followup_does_not_cross_new_task_or_inherit_assistant():
    assert AgentLoop._followup_question([{'role':'assistant','content':'打开交大问卷平台'},{'role':'user','content':'确认'}], '确认')=='确认'
    history=[{'role':'user','content':'打开交大问卷平台'}, {'role':'user','content':'帮我配置AI模型'}, {'role':'user','content':'确认'}]
    assert AgentLoop._followup_question(history,'确认')=='确认'


def test_named_platform_creation_has_browser_intent():
    assert campus_intent('创建交大问卷').site=='questionnaire'

@pytest.mark.parametrize('text', ['做一个问卷，统计团日活动参与', '制作一份团日活动问卷', '新建问卷'])
def test_natural_survey_creation_opens_web_task(text):
    intent=campus_intent(text)
    assert intent.site=='questionnaire' and intent.open_requested

def test_compound_confirmation_inherits_natural_survey_task():
    text='OK确认的，都用你说的'
    history=[{'role':'user','content':'做一个问卷，统计团日活动参与'},{'role':'assistant','content':'标题和内容你确认一下'},{'role':'user','content':text}]
    inherited=AgentLoop._followup_question(history,text)
    assert '团日活动参与' in inherited and campus_intent(inherited).site=='questionnaire'

def test_page_handles_bind_to_local_snapshot_and_do_not_cross_sites():
    import uuid
    from sjtu_learning_assistant.agent_runtime.tools import AgentToolError
    identity=str(uuid.uuid4())
    class Client:
        def call(self,operation,arguments,scope):
            if operation=='read':return dict(status='ready',snapshot_id=identity,text='页面正文',items=[{'ref':'e1','label':'创建问卷'}])
            assert arguments['snapshot_id']==identity
            return dict(status='applied',proposal_id='web-test',target='campus_web')
    engine=create_engine('sqlite://')
    registry=ReadOnlyToolRegistry(engine,campus_web=Client(),config_scope='test-session')
    allowed=('campus_web_read','propose_campus_web_action')
    page=registry.execute('campus_web_read',{'site':'questionnaire'},allowed).result
    assert page['snapshot_id']=='p1'
    action=dict(site='questionnaire',snapshot_id='p1',ref='e1',operation='click')
    result=registry.execute('propose_campus_web_action',action,allowed)
    assert result.result_summary['approval']=='applied'
    with pytest.raises(AgentToolError) as error:
        registry.execute('propose_campus_web_action',dict(action,site='drive'),allowed)
    assert error.value.retryable and error.value.category=='conflict'
    engine.dispose()

def test_full_access_repairs_confirmation_and_bad_page_reference():
    import uuid
    class Client:
        def __init__(self):self.actions=[]
        def call(self,operation,args,scope):
            if operation=='status':return {'supported':True,'access_mode':'full','states':[]}
            if operation=='open':return {'status':'opening'}
            if operation=='read':return {'status':'ready','snapshot_id':str(uuid.uuid4()),'items':[{'ref':'e1','label':'创建问卷'}],'text':'我创建的问卷'}
            self.actions.append(args)
            return {'proposal_id':'web-test','target':'campus_web','status':'applied'}
    class Model:
        def __init__(self):self.round=0
        def chat_completion(self,messages,**kwargs):
            self.round+=1
            if self.round==1:return {'content':'请确认问卷标题。','tool_calls':[]}
            if self.round in {2,5}:
                name='campus_web_read';args={'site':'questionnaire','query':'创建问卷'}
            elif self.round in {3,6}:
                page=next(json.loads(m['content']) for m in reversed(messages) if m.get('name')=='campus_web_read')
                name='propose_campus_web_action';args={'site':'questionnaire','ref':'e1','snapshot_id':'p999' if self.round==3 else page['snapshot_id'],'operation':'click'}
            elif self.round==4:return {'content':'现在点击创建问卷。','tool_calls':[]}
            else:return {'content':'实际点击已发出，尚未发布。','tool_calls':[]}
            return {'content':'','tool_calls':[{'id':'call-'+str(self.round),'type':'function','function':{'name':name,'arguments':json.dumps(args)}}]}
    engine=create_engine('sqlite://');client=Client();model=Model()
    registry=ReadOnlyToolRegistry(engine,campus_web=client,config_scope='regression')
    _,presets=PresetLoader().load();events=[]
    question='点击问卷平台当前页面的创建入口'
    result=AgentLoop(model,registry,presets['general']).run([{'role':'user','content':question}],user_text=question,max_tokens=500,temperature=0,event_callback=lambda name,payload:events.append(name))
    assert result.status=='completed' and len(client.actions)==1 and model.round==7
    assert events.count('response_reset')==2
    assert any(r['status']=='rejected' for r in result.tool_runs)
    engine.dispose()


@pytest.mark.parametrize('text', ['查看Canvas课程要求', '查看交大云盘文件', '查看交大邮箱邮件'])
def test_platform_data_queries_do_not_silently_open_web(text):
    assert campus_intent(text) is None


def test_campus_workflow_can_continue_beyond_six_model_rounds():
    engine=create_engine('sqlite://');web=WebClient()
    registry=ReadOnlyToolRegistry(engine,campus_web=web,config_scope='test-session')
    _,presets=PresetLoader().load();calls=[]
    class Model:
        def chat_completion(self,messages,**kwargs):
            calls.append(True)
            if len(calls)<=7:
                return {'content':'','tool_calls':[{'id':'step-'+str(len(calls)),'type':'function','function':{'name':'campus_web_read','arguments':json.dumps({'site':'questionnaire'})}}]}
            return {'content':'回读完成。','tool_calls':[]}
    try:
        question='读取问卷平台当前网页'
        result=AgentLoop(Model(),registry,presets['general']).run([{'role':'user','content':question}],user_text=question,max_tokens=400,temperature=0)
        assert result.status=='completed' and len(calls)==8
    finally:engine.dispose()


def test_post_action_page_has_local_short_handle():
    import uuid
    identity=str(uuid.uuid4())
    class Client:
        def call(self,operation,args,scope):
            if operation=='read':return dict(status='ready',snapshot_id=identity,items=[],text='')
            assert args['snapshot_id']==identity
            return dict(status='applied',proposal_id='web-test',target='campus_web',execution={'page':dict(status='ready',snapshot_id=identity,items=[],text='')})
    engine=create_engine('sqlite://')
    try:
        registry=ReadOnlyToolRegistry(engine,campus_web=Client(),config_scope='regression')
        allowed=('campus_web_read','propose_campus_web_action')
        p=registry.execute('campus_web_read',{'site':'questionnaire'},allowed).result
        action=registry.execute('propose_campus_web_action',dict(site='questionnaire',snapshot_id=p['snapshot_id'],ref='e1',operation='click'),allowed).result
        assert action['execution']['page']['snapshot_id']=='p2'
        registry.execute('propose_campus_web_action',dict(site='questionnaire',snapshot_id='p2',ref='e2',operation='fill',value='下一题'),allowed)
    finally:engine.dispose()


def test_final_budget_summary_of_unfinished_web_task_is_failed():
    class Client:
        def call(self,operation,args,scope):
            if operation=='status':return {'supported':True,'access_mode':'full','states':[]}
            if operation=='open':return {'status':'opening'}
            return {'status':'ready','items':[],'text':'空白编辑页'}
    class Model:
        def __init__(self):self.calls=0
        def chat_completion(self,messages,**kwargs):
            self.calls+=1
            if self.calls==1:return {'content':'','tool_calls':[{'id':'read','type':'function','function':{'name':'campus_web_read','arguments':'{"site":"questionnaire"}'}}]}
            return {'content':'题目尚未添加，任务未完成。','tool_calls':[]}
    engine=create_engine('sqlite://')
    try:
        registry=ReadOnlyToolRegistry(engine,campus_web=Client(),config_scope='regression')
        _,presets=PresetLoader().load();question='继续编辑交大问卷平台，完成七题'
        result=AgentLoop(Model(),registry,presets['general'],max_steps=2).run([{'role':'user','content':question}],user_text=question,max_tokens=300,temperature=0)
        assert result.status=='failed' and result.steps==2
    finally:engine.dispose()
