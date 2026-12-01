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
