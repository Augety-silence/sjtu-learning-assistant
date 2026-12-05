"""普通创建请求必须使用结构化接口，不能靠验收指令教模型工具名。"""
import json
import pytest
from sqlalchemy import create_engine
from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.campus_intent import campus_intent
from test_campus_questionnaire import Platform, design
from sjtu_learning_assistant.campus_web_automation import CampusWebBroker

@pytest.mark.parametrize('text', ['创建公开问卷', '根据问卷(1).docx创建公开问卷', '创建公开问卷\n问卷(1).docx', '做一个问卷统计团日活动参与', '创建一份公开问卷。第一题是否参加活动？仅保存草稿，不发布。', '请帮我创建问卷，包含是否参加题，不要打开浏览器。'])
def test_create_with_attachment_is_api_workflow(text):
    assert campus_intent(text).workflow == 'survey_create'

@pytest.mark.parametrize('text', ['只设计一份问卷', '生成Word问卷文档', '创建一个Word问卷文档', '读取问卷平台当前页面', '在哪里创建问卷？'])
def test_writing_and_page_read_do_not_use_create_api(text):
    intent=campus_intent(text)
    assert intent is None or intent.workflow is None

def test_natural_create_rejects_dom_and_saves_new_survey(tmp_path):
    p=Platform();broker=CampusWebBroker(tmp_path,lambda:p,access_provider=lambda:'full')
    calls=[]
    class Client:
        def call(self,op,args,scope):
            calls.append(op)
            if op=='status':return {'access_mode':'full','supported':True,'states':[]}
            if op=='open':return {'status':'opening','site':'questionnaire'}
            if op=='read':raise AssertionError('DOM read must never execute')
            return broker.dispatch({'operation':op,'arguments':args,'scope':scope})
    class Model:
        def __init__(self):self.calls=0
        def chat_completion(self,messages,**kwargs):
            self.calls+=1
            names={d['function']['name'] for d in kwargs.get('tools',[])}
            assert 'propose_campus_survey_save' in names and 'campus_web_read' not in names
            assert 'propose_campus_survey_publish' not in names
            if self.calls==1:
                name='campus_web_read';args={'site':'questionnaire'}
            elif self.calls==2:
                assert 'API' in messages[-1]['content']
                name='propose_campus_survey_save';args={'design':design()}
            else:return {'content':'已创建并保存公开问卷草稿。','tool_calls':[]}
            return {'content':'','tool_calls':[{'id':str(self.calls),'type':'function','function':{'name':name,'arguments':json.dumps(args)}}]}
    engine=create_engine('sqlite://')
    try:
        registry=ReadOnlyToolRegistry(engine,campus_web=Client(),config_scope='natural-create')
        result=AgentLoop(Model(),registry,PresetLoader().get('general')).run([{'role':'user','content':'创建公开问卷，仅保存草稿'}],user_text='创建公开问卷，仅保存草稿',max_tokens=800,temperature=0)
        assert result.status=='completed' and len(p.meta)==1 and p.meta[1]['status']==0
        assert 'read' not in calls and ('release',1) not in p.calls
        assert result.tool_runs[2]['result_summary']['category']=='workflow_route'
    finally:broker.vault.close();engine.dispose()

def test_false_success_without_api_write_is_not_completed(tmp_path):
    class Client:
        def call(self,op,args,scope):return {'access_mode':'full','supported':True,'states':[]}
    class Model:
        def chat_completion(self,messages,**kwargs):return {'content':'创建完成了。','tool_calls':[]}
    engine=create_engine('sqlite://')
    try:
        registry=ReadOnlyToolRegistry(engine,campus_web=Client(),config_scope='no-write')
        result=AgentLoop(Model(),registry,PresetLoader().get('general')).run([{'role':'user','content':'创建公开问卷'}],user_text='创建公开问卷',max_tokens=800,temperature=0)
        assert result.status=='failed' and '尚未完成' in result.content
    finally:engine.dispose()


def test_system_configuration_never_exposes_browser_tools():
    class Client:
        def call(self,*args):raise AssertionError('configuration must not open browser')
    class Config:
        def guide(self):return {'targets':[]}
    class Model:
        def chat_completion(self,messages,**kwargs):
            names={d['function']['name'] for d in kwargs.get('tools',[])}
            assert 'propose_system_config' in names and not any(n.startswith('campus_') or n.startswith('propose_campus_') for n in names)
            return {'content':'已核对可配置项。','tool_calls':[]}
    engine=create_engine('sqlite://')
    try:
        registry=ReadOnlyToolRegistry(engine,campus_web=Client(),config_scope='config-only',system_config=Config())
        question='把AI模型换成deepseek-chat'
        result=AgentLoop(Model(),registry,PresetLoader().get('general')).run([{'role':'user','content':question}],user_text=question,max_tokens=800,temperature=0)
        assert result.status=='completed'
    finally:engine.dispose()


def test_existing_survey_edit_uses_api_and_keeps_existing_identifiers():
    from sjtu_learning_assistant.agent_runtime.campus_intent import survey_workflow_prompt
    text='编辑交大问卷平台编号160364的既有公开草稿，通过API保存，不发布。'
    assert campus_intent(text).workflow=='survey_edit'
    prompt=survey_workflow_prompt(text)
    assert '必须带同一questionnaire_id和最新revision' in prompt
    assert '新建必须省略questionnaire_id' not in prompt


def test_explicit_api_edit_exposes_only_survey_tools_and_keeps_the_draft(tmp_path):
    platform=Platform();broker=CampusWebBroker(tmp_path,lambda:platform,access_provider=lambda:'full')
    seed=broker.dispatch({'operation':'survey_save','arguments':{'design':design()},'scope':'seed'})
    qid=seed['execution']['questionnaire_id'];before=broker.dispatch({'operation':'survey_read','arguments':{'questionnaire_id':qid},'scope':'seed'})
    class Client:
        def call(self,operation,arguments,scope):
            if operation=='status':return {'access_mode':'full','supported':True,'states':[]}
            if operation=='open':return {'status':'opening','site':'questionnaire'}
            return broker.dispatch({'operation':operation,'arguments':arguments,'scope':scope})
    class Model:
        calls=0
        def chat_completion(self,messages,**kwargs):
            self.calls+=1
            names={x['function']['name'] for x in kwargs.get('tools',[])}
            assert 'propose_campus_survey_save' in names and 'campus_web_read' not in names
            if self.calls==1:
                args={'questionnaire_id':qid,'revision':before['revision'],'design':design()}
                return {'content':'','tool_calls':[{'id':'save','type':'function','function':{'name':'propose_campus_survey_save','arguments':json.dumps(args)}}]}
            return {'content':'已保存并核对同一份草稿。','tool_calls':[]}
    engine=create_engine('sqlite://')
    try:
        text=f'编辑交大问卷平台编号{qid}的既有草稿，通过API保存，不发布。'
        result=AgentLoop(Model(),ReadOnlyToolRegistry(engine,campus_web=Client(),config_scope='edit'),PresetLoader().get('general')).run([{'role':'user','content':text}],user_text=text,max_tokens=800,temperature=0)
        assert result.status=='completed' and len(platform.meta)==1 and platform.meta[qid]['status']==0
        after=broker.dispatch({'operation':'survey_read','arguments':{'questionnaire_id':qid},'scope':'seed'})
        assert [q['question_id'] for q in after['questions']]==[q['question_id'] for q in before['questions']]
    finally:broker.vault.close();engine.dispose()
