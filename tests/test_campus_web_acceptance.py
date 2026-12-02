from types import SimpleNamespace
import json
import pytest
from sjtu_learning_assistant.campus_web import CampusWebError
from sjtu_learning_assistant.campus_web_acceptance import CampusAIAcceptance
from sjtu_learning_assistant.campus_web_automation import CampusWebBroker,schemas

class Bridge:
    def __init__(self):
        self.calls=[];self.state='running';self._service=self
    def _ai_chat_new(self,args):self.calls.append(('new',args));return {'id':'synthetic-session'}
    def _ai_chat_stream_start(self,args):self.calls.append(('start',args));return {'task':{'id':'synthetic-task'}}
    def ai_task_status(self,tid,after_sequence=0):return {'task':{'id':tid,'status':self.state,'result':{'chat_result':{'trace':{'status':'completed'}}}},'next_sequence':501,'events':[{'kind':'tool','sequence':1,'payload':{'tool_name':'campus_web_read','status':'ok','result_summary':{'status':'ready','preview':'synthetic-private-content','token':'synthetic-private-token'}}}]}
    def ai_task_cancel(self,tid):self.state='cancelled';return {'cancelled':True}
    def _settings_keychain_authorize(self,args):self.calls.append(('authorize',args));return {'synthetic-private':'must-not-return'}

@pytest.fixture
def active(tmp_path):
    (tmp_path/'campus-web-local-test.json').write_text(json.dumps({'session_cache':'local_test','web_access':'full'}))
    b=Bridge();return CampusAIAcceptance(tmp_path,b),b

def test_normal_mode_cannot_run_local_acceptance(tmp_path):
    b=Bridge();driver=CampusAIAcceptance(tmp_path,b)
    with pytest.raises(CampusWebError):driver('test_ai_start',{'scenario':'survey_release'},'local-ai-acceptance')
    assert b.calls==[]

def test_acceptance_starts_actual_bridge_with_fixed_test_scenario(active):
    d,b=active
    value=d('test_ai_start',{'scenario':'survey_release'},'local-ai-acceptance')
    assert value['runtime']=='installed_application' and value['task_id']=='synthetic-task'
    prompt=b.calls[-1][1]['content']
    assert value['title'] in prompt and '这是公开测试问卷' in prompt and '历史答卷丢失' in prompt
    assert b.calls[-1][1]['preset_id']=='general'
    with pytest.raises(CampusWebError):d('test_ai_start',{'scenario':'survey_release'},'local-ai-acceptance')
    assert len(b.calls)==2


def test_speech_provider_acceptance_uses_natural_question_without_attachments(active):
    driver, bridge = active
    result = driver('test_ai_start', {'scenario': 'speech_provider'}, 'local-ai-acceptance')
    request = bridge.calls[-1][1]
    assert result['title'] is None
    assert request['content'] == '你看一下，现在我们的语音转写服务用的是交大自己的，还是硅基流动的。'
    assert 'attachment_ids' not in request


@pytest.mark.parametrize('scenario', ['settings_query', 'settings_proposal'])
def test_settings_acceptance_has_fixed_configuration_questions(active, scenario):
    driver, bridge = active
    result = driver('test_ai_start', {'scenario': scenario}, 'local-ai-acceptance')
    request = bridge.calls[-1][1]
    assert 'attachment_ids' not in request and result['title'] is None
    assert '配置' in request['content']
    assert ('synthetic-task' in driver.config_sessions) is (scenario == 'settings_proposal')


def test_configuration_acceptance_rejects_only_owned_expected_proposal(active):
    driver, bridge = active
    driver('test_ai_start', {'scenario': 'settings_proposal'}, 'local-ai-acceptance')
    bridge.ai_task_status=lambda *args: {'events': [{'kind': 'configuration_wait', 'payload': {'proposal_id': 'p'}}]}
    calls=[]
    def change(session, proposal, action):
        calls.append(action)
        return {'target': 'appearance', 'has_credential': False, 'changes': {'ai_reply_language': 'zh'}, 'status': 'rejected' if action=='reject' else 'pending'}
    bridge.ai_config_change=change
    assert driver('test_ai_config_reject', {'task_id': 'synthetic-task'}, 'local-ai-acceptance')['settings_written'] is False
    assert calls == ['get', 'reject']
    with pytest.raises(CampusWebError):driver('test_ai_config_reject', {'task_id': 'other'}, 'local-ai-acceptance')

@pytest.mark.parametrize('args,scope',[({'scenario':'delete_files'},'local-ai-acceptance'),({'scenario':'survey_release','content':'arbitrary'},'local-ai-acceptance'),({'scenario':'survey_release'},'model-scope')])
def test_arbitrary_request_is_rejected(active,args,scope):
    d,b=active
    with pytest.raises(CampusWebError):d('test_ai_start',args,scope)
    assert b.calls==[]

def test_status_is_owned_and_excludes_page_and_credentials(active):
    d,b=active;d('test_ai_start',{'scenario':'survey_release'},'local-ai-acceptance')
    with pytest.raises(CampusWebError):d('test_ai_status',{'task_id':'other-task'},'local-ai-acceptance')
    state=d('test_ai_status',{'task_id':'synthetic-task'},'local-ai-acceptance')
    assert state['tools'][0]['name']=='campus_web_read' and 'synthetic-private' not in json.dumps(state)
    assert d('test_ai_cancel',{'task_id':'synthetic-task'},'local-ai-acceptance')['cancelled']

def test_explicit_authorization_is_single_and_returns_only_state(active,monkeypatch):
    d,b=active
    calls=[]
    monkeypatch.setattr('sjtu_learning_assistant.unified_keychain.unified_backend',lambda:SimpleNamespace(initialize=lambda **kwargs:calls.append(kwargs) or {'state':'ready'}))
    for _ in range(2):assert d('test_ai_authorize',{},'local-ai-acceptance')=={'authorized':True,'state':'ready'}
    assert calls==[{'retry':True,'interactive':True,'migrate_interactively':False}]
    assert b.calls==[]

def test_broker_checks_actual_support_root_and_never_exposes_model_tool(tmp_path):
    calls=[];broker=CampusWebBroker(tmp_path,lambda:None,acceptance_provider=lambda *args:calls.append(args) or {'started':True})
    request={'operation':'test_ai_start','arguments':{'scenario':'survey_release'},'scope':'local-ai-acceptance'}
    with pytest.raises(CampusWebError):broker.dispatch(request)
    (tmp_path/'campus-web-local-test.json').write_text(json.dumps({'session_cache':'local_test','web_access':'full'}))
    assert broker.dispatch(request)=={'started':True}
    assert not any('test_ai' in item['function']['name'] for item in schemas())
    broker.vault.close()

def test_status_cursor_is_forwarded(active):
    d,b=active;d('test_ai_start',{'scenario':'survey_release'},'local-ai-acceptance')
    calls=[]
    original=b.ai_task_status
    b.ai_task_status=lambda tid,after_sequence=0:calls.append(after_sequence) or original(tid,after_sequence)
    state=d('test_ai_status',{'task_id':'synthetic-task','after_sequence':500},'local-ai-acceptance')
    assert calls==[500] and state['next_sequence']==501
    with pytest.raises(CampusWebError):d('test_ai_status',{'task_id':'synthetic-task','after_sequence':-1},'local-ai-acceptance')


def test_resume_is_fixed_and_owned(active,monkeypatch):
    d,b=active
    monkeypatch.setattr(d,'_resume_target',lambda session,qid:'【自动化验收】团日活动参与统计 2.1.0 1201-195217')
    value=d('test_ai_resume',{'session_id':'synthetic-session','questionnaire_id':160336},'local-ai-acceptance')
    assert value['questionnaire_id']==160336 and value['task_id'] in d.tasks
    prompt=b.calls[-1][1]['content']
    assert '不要创建第二份问卷' in prompt and 'propose_campus_survey_save' in prompt
    with pytest.raises(CampusWebError):d('test_ai_resume',{'session_id':'synthetic-session','questionnaire_id':160336,'content':'arbitrary'},'local-ai-acceptance')


def test_attachment_acceptance_uses_only_natural_user_prompt(active,monkeypatch):
    d,b=active
    monkeypatch.setattr(d,'_attachment_target',lambda:None)
    value=d('test_ai_start',{'scenario':'public_attachment_create'},'local-ai-acceptance')
    assert value['title'] is None
    args=b.calls[-1][1]
    assert args['content']=='创建公开问卷' and args['attachment_ids']==[9]
    assert 'campus_' not in args['content']


@pytest.mark.parametrize('arguments',[{'action':'arbitrary'},{'action':'open','script':'secret'},{}])
def test_browser_ui_acceptance_rejects_arbitrary_actions(active,arguments):
    d,b=active
    with pytest.raises(CampusWebError):d('test_ai_browser_ui',arguments,'local-ai-acceptance')
    assert not b.calls

def test_browser_ui_acceptance_uses_only_fixed_app_actions(active):
    d,b=active
    b._campus_ui_evaluate=lambda script:b.calls.append(('ui',script)) or {'panel':True}
    assert d('test_ai_browser_ui',{'action':'open'},'local-ai-acceptance')['dispatched']
    assert 'sjtu-open-ai-browser' in b.calls[-1][1]
    assert d('test_ai_browser_ui',{'action':'status'},'local-ai-acceptance')['ui']['panel']
    with pytest.raises(CampusWebError):d('test_ai_browser_ui',{'action':'open'},'model-scope')


def test_plain_paste_acceptance_matches_exact_user_text_and_rejects_attachments(active):
    d,b=active
    scripts=[]
    b._campus_ui_evaluate=lambda script:scripts.append(script) or True
    assert d('test_ai_browser_ui',{'action':'paste_fixture_new'},'local-ai-acceptance')['dispatched']
    assert 'ai-chat-new-session' in scripts[-1]
    assert d('test_ai_browser_ui',{'action':'paste_fixture_check'},'local-ai-acceptance')['verified']
    assert '做一个有问卷选择影响逻辑的测试，做一个问卷' in scripts[-1]
    assert 'ai-attachment-chip' in scripts[-1]
    assert d('test_ai_browser_ui',{'action':'paste_fixture_send'},'local-ai-acceptance')['dispatched']
    assert 'b.disabled' in scripts[-1]
    with pytest.raises(CampusWebError):
        d('test_ai_browser_ui',{'action':'paste_fixture_send','content':'arbitrary'},'local-ai-acceptance')


def test_saved_school_verification_requires_explicit_initialization_and_hides_key(active, monkeypatch):
    from sjtu_learning_assistant import school_model_api
    d,b=active
    b._campus_ui_evaluate=lambda script:True
    with pytest.raises(CampusWebError):
        d('test_ai_browser_ui',{'action':'school_verify_saved'},'local-ai-acceptance')
    key='synthetic-school-private'
    d.authorization={'authorized':True,'state':'ready'}
    monkeypatch.setattr(school_model_api,'load_keyring_module',lambda:SimpleNamespace(get_password=lambda service,account:key))
    monkeypatch.setattr(school_model_api,'probe_model',lambda secret,model:{'model':model,'models':[model],'text_verified':True})
    b.school_model_configuration=lambda:{'model':'deepseek-chat','base_url':school_model_api.MODEL_BASE}
    b.ai_key_loader=lambda:key
    result=d('test_ai_browser_ui',{'action':'school_verify_saved'},'local-ai-acceptance')
    assert result['connection']['active'] and result['connection']['saved'] and result['connection']['text_verified']
    assert key not in json.dumps(result)
    b.ai_key_loader=lambda:'different-connection'
    assert not d('test_ai_browser_ui',{'action':'school_verify_saved'},'local-ai-acceptance')['connection']['active']


@pytest.mark.parametrize('arguments,scope',[({'action':'upload','path':'/private/sample.m4a'},'local-ai-acceptance'),({'action':'fixture'},'model-scope'),({'action':'fixture','content':'arbitrary'},'local-ai-acceptance')])
def test_speech_acceptance_rejects_arbitrary_inputs(active,arguments,scope):
    d,b=active
    with pytest.raises(CampusWebError):d('test_ai_speech',arguments,scope)
    assert not b.calls


def test_language_acceptance_reuses_only_its_fixed_conversation(active):
    driver, bridge = active
    first = driver('test_ai_start', {'scenario': 'reply_language'}, 'local-ai-acceptance')
    assert bridge.calls[-1][1]['content'] == '看一下我们现在的对话是否正常进行。'
    assert 'attachment_ids' not in bridge.calls[-1][1]
    bridge.state = 'completed'
    second = driver('test_ai_start', {'scenario': 'reply_language'}, 'local-ai-acceptance')
    assert second['session_id'] == first['session_id']
    assert bridge.calls[-1][1]['content'] == '再用一句话说明我们现在的对话是否正常。'
    assert sum(name == 'new' for name, args in bridge.calls) == 1
    with pytest.raises(CampusWebError):
        driver('test_ai_start', {'scenario': 'reply_language', 'session_id': 'other'}, 'local-ai-acceptance')
