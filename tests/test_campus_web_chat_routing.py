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
