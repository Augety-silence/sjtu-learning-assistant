import json
import re
import time
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from sjtu_learning_assistant.dashboard_service import DashboardService, DashboardError
from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
from sjtu_learning_assistant.local_settings import SettingsStore, LocalSettings, SettingsError
from sjtu_learning_assistant.sensitive_config import SensitiveConfigVault, SensitiveConfigError, MaskedAIClient, is_system_config_change
from sjtu_learning_assistant.system_config_changes import SystemConfigChanges
from sjtu_learning_assistant.agent_runtime.tools import ReadOnlyToolRegistry, AgentToolError
from sjtu_learning_assistant.models import AIChatMessage


@pytest.mark.parametrize('text,expected', [
    ('模型配置在哪', False),
    ('如何配置模型', False),
    ('API 密钥设置入口在哪里', False),
    ('把模型换成 deepseek-chat', True),
    ('帮我配置 AI 模型', True),
])
def test_configuration_actions_and_navigation_are_distinct(text, expected):
    assert is_system_config_change(text) is expected


def test_masked_configuration_value_takes_priority_over_navigation_words():
    vault = SensitiveConfigVault()
    text = vault.safe('a', '怎么配置模型，Key: sk-unit-test-not-a-real-secret', trusted=True)
    assert is_system_config_change(text)


@pytest.mark.parametrize('message',[
    '请配置 API Key: sk-unit-test-not-a-real-secret',
    '{"url":"https://example.com/v1","key":"arbitrary-%25-password","model":"deepseek-chat"}',
    '密码是 "中文 空格 password"',
    '把 AI 接口换成 https://example.com/v1，密钥 改成 natural-conversation-secret',
    'API Key\nnatural-newline-secret',
    'Authorization: Bearer example-secret-value',
    'https://example.com?token=example-secret-value&limit=2',
    'https://account:example-secret-value@example.com/v1',
])
def test_input_mask_roundtrip_and_no_plaintext_in_vault(message):
    vault=SensitiveConfigVault()
    masked=vault.safe('a',message,trusted=True)
    refs=re.findall(r'\[masked_config_[a-f0-9]{32}\]',masked)
    assert refs and masked!=message
    for ref in refs:
        value=vault.resolve('a',ref,'ai')
        assert value not in masked
        assert isinstance(vault.entries[ref]['sealed'],bytes)
        assert value.encode() not in vault.entries[ref]['sealed']
    assert vault.safe('a',masked,trusted=True)==masked


def test_scope_expiry_revoke_and_untrusted_refs():
    now=[0]
    vault=SensitiveConfigVault(clock=lambda:now[0],ttl=10)
    ref=vault.seal('a','arbitrary-password')
    with pytest.raises(SensitiveConfigError):vault.resolve('b',ref,'ai')
    vault.bind('a',ref,'ai')
    with pytest.raises(SensitiveConfigError):vault.resolve('a',ref,'mail')
    vault.forget(ref)
    with pytest.raises(SensitiveConfigError):vault.resolve('a',ref,'ai')

    assert 'arbitrary-password' not in vault.safe('a','arbitrary-password')
    raw=vault.safe('a',{'key':'secret-from-untrusted-tool'})['key']
    with pytest.raises(SensitiveConfigError):vault.resolve('a',raw,'ai')
    ref=vault.seal('a','expire-me');now[0]=11
    with pytest.raises(SensitiveConfigError):vault.resolve('a',ref,'ai')


def test_short_password_and_reference_like_value_do_not_corrupt_tool_schemas():
    vault=SensitiveConfigVault()
    short=vault.seal('a','key')
    strange=vault.seal('a','masked_config')
    assert vault.safe('a',{'name':'get_system_config','credential_ref':strange})['credential_ref']==strange
    assert vault.safe('a',{'name':'key_helper'})['name']=='key_helper'
    vault.forget(short)
    assert vault.seal('a','key')!=short


def test_manual_credential_replacement_invalidates_old_proposal(tmp_path):
    revision=[0];vault=SensitiveConfigVault();ref=vault.seal('a','old-test-key');calls=[]
    changes=SystemConfigChanges(tmp_path,vault,LocalSettings,lambda *args:calls.append(args),lambda target:revision[0])
    row=changes.propose('a',dict(target='ai',changes={},credential_ref=ref))
    revision[0]=1
    assert changes.act(row['proposal_id'],'a','apply')['status']=='conflict'
    assert not calls


def test_arbitrary_key_is_exact_and_provider_request_keeps_auth_separate():
    vault=SensitiveConfigVault()
    ref=vault.safe('a','{"key":"%25\\\"escaped password"}',trusted=True)
    ref=json.loads(ref)['key']
    assert vault.resolve('a',ref,'ai')=='%25"escaped password'
    class Client:
        model='deepseek-chat'
        auth='existing-http-credential'
        def chat_completion(self,messages,**kwargs):
            assert 'private-api-key' not in json.dumps([messages,kwargs])
            assert self.auth=='existing-http-credential'
            return {'content':'完成', 'tool_calls':[]}
    MaskedAIClient(Client(),vault,'a').chat_completion([{'role':'tool','content':'{"api_key":"private-api-key"}'}])


def test_propose_confirm_idempotence_conflict_and_plaintext_not_on_disk(tmp_path):
    vault=SensitiveConfigVault();ref=vault.seal('a','my-private-key')
    settings=[LocalSettings()];calls=[]
    svc=SystemConfigChanges(tmp_path,vault,lambda:settings[0],lambda *args:calls.append(args))
    raw=dict(target='ai',changes={'ai_base_url':'https://api.example.com/v1'},credential_ref=ref)
    row=svc.propose('a',raw)
    assert not calls
    assert svc.propose('a',raw)['proposal_id']==row['proposal_id']
    assert 'my-private-key' not in ''.join(p.read_text(encoding="utf-8") for p in tmp_path.iterdir())
    with pytest.raises(SensitiveConfigError):svc.get(row['proposal_id'],'b')
    result=svc.act(row['proposal_id'],'a','apply')
    assert result['status']=='applied' and len(calls)==1 and calls[0][2]=='my-private-key'
    svc.act(row['proposal_id'],'a','apply');assert len(calls)==1
    ref2=vault.seal('a','another-key')
    pending=svc.propose('a',dict(target='ai',changes={},credential_ref=ref2))
    settings[0]=LocalSettings(ai_model='deepseek-reasoner')
    assert svc.act(pending['proposal_id'],'a','apply')['status']=='conflict'
    assert len(calls)==1


def test_reject_failed_apply_and_restart_do_not_repeat_writes(tmp_path):
    vault=SensitiveConfigVault();calls=[]
    svc=SystemConfigChanges(tmp_path,vault,LocalSettings,lambda *args:calls.append(args))
    ref=vault.seal('a','private-password')
    row=svc.propose('a',dict(target='asr',changes={},credential_ref=ref))
    svc.act(row['proposal_id'],'a','reject')
    svc.act(row['proposal_id'],'a','apply');assert not calls
    ref=vault.seal('a','new-private-password')
    row=svc.propose('a',dict(target='asr',changes={},credential_ref=ref))
    restarted=SystemConfigChanges(tmp_path,SensitiveConfigVault(),LocalSettings,lambda *args:calls.append(args))
    assert restarted.act(row['proposal_id'],'a','apply')['status']=='expired'
    assert not calls


@pytest.mark.parametrize('raw',[
    dict(target='ai',changes={'ai_enabled':True}),
    dict(target='ai',changes={'archive_root':'/tmp'}),
    dict(target='ai',changes={},key='plaintext'),
    dict(target='ai',changes={},credential_ref='plaintext'),
    dict(target='ai',changes={'ai_base_url':'https://api.example.com?key=secret'}),
    dict(target='asr',changes={'recording_asr_enabled':True}),
])
def test_configuration_whitelist(raw,tmp_path):
    svc=SystemConfigChanges(tmp_path,SensitiveConfigVault(),LocalSettings,lambda *args:pytest.fail('unexpected write'))
    with pytest.raises((SensitiveConfigError,SettingsError)):svc.propose('a',raw)


@pytest.fixture
def dashboard(tmp_path):
    engine=create_engine(f'sqlite:///{tmp_path / "app.db"}')
    bootstrap_sqlite(engine)
    settings=SettingsStore(tmp_path/'config'/'settings.json');settings.update({'ai_key_saved':True})
    class Client:
        requests=[]
        def __init__(self,model,**kwargs):self.model=model
        def chat_completion(self,messages,**kwargs):
            self.requests.append([messages,kwargs]);return dict(content='测试回答',tool_calls=[])
        def close(self):pass
    service=DashboardService(engine,archive_root=tmp_path/'archive',settings_store=settings,ai_key_loader=lambda:'existing-test-key',ai_client_factory=Client)
    yield service,Client
    service.close();engine.dispose()


def test_sync_and_stream_messages_masked_before_sqlite_and_task_events(dashboard):
    service,client=dashboard
    chat=service.ai_chat_new('deepseek-chat','standard','general')
    synthetic_value='sk-local-fixture-not-a-real-key'
    result=service.ai_chat_send(chat['id'],'配置 API Key: '+synthetic_value,'deepseek-chat','standard','general')
    assert synthetic_value not in json.dumps(result,ensure_ascii=False)
    assert synthetic_value not in json.dumps(client.requests,ensure_ascii=False)
    task=service.ai_chat_stream_start(chat['id'],'新 Key: '+synthetic_value,'deepseek-chat','standard','general')
    task_id=task['task']['id']
    for _ in range(150):
        status=service.ai_task_status(task_id)
        if status['task']['status'] in ('succeeded','completed','failed','cancelled'):break
        time.sleep(.02)
    with Session(service.engine) as session:
        assert all(synthetic_value not in row.content for row in session.query(AIChatMessage).all())
    assert synthetic_value not in json.dumps(status,ensure_ascii=False)


def test_private_input_endpoint_and_model_only_proposal(dashboard):
    service,_=dashboard
    chat=service.ai_chat_new('deepseek-chat','standard','general')
    prepared=service.ai_mask_config_input(chat['id'],target='ai',credential='any-format-密钥%25',api_url='https://api.example.com/v1')
    ref=re.search(r'\[masked_config_[a-f0-9]{32}\]',prepared['text'])[0]
    assert 'any-format-密钥%25' not in prepared['text']
    registry=ReadOnlyToolRegistry(service.engine,system_config=service._system_config_changes(),config_scope=chat['id'],sanitizer=lambda value:service._config_vault().safe(chat['id'],value))
    allowed=('get_system_config','propose_system_config')
    tool=registry.execute('propose_system_config',dict(target='ai',changes={},credential_ref=ref),allowed)
    assert tool.result_summary['approval']=='pending_user'
    assert 'any-format-密钥%25' not in json.dumps(tool.result)
    with pytest.raises(AgentToolError):registry.execute('ai_config_change_apply',{},allowed)
    with patch.object(service,'save_credential') as save:
        row=service.ai_config_change(chat['id'],tool.result['proposal_id'],'apply')
        assert row['status']=='applied'
        assert save.call_args.args[1]=='any-format-密钥%25'


def test_config_attachments_blocked_before_task_is_created(dashboard):
    service,_=dashboard
    chat=service.ai_chat_new('deepseek-chat','standard','general')
    with pytest.raises(DashboardError,match='配置消息'):
        service._mask_chat_input(chat['id'],'请配置 API Key: my-test-secret',[1])


def test_natural_configuration_prefetch_does_not_read_mail_or_course_data(dashboard):
    from sjtu_learning_assistant.agent_runtime.loop import AgentLoop
    from sjtu_learning_assistant.agent_runtime.presets import PresetLoader
    service, client = dashboard
    chat = service.ai_chat_new('deepseek-chat', 'standard', 'general')
    registry = ReadOnlyToolRegistry(service.engine, system_config=service._system_config_changes(), config_scope=chat['id'])
    from dataclasses import replace
    preset = replace(PresetLoader().get('general'), allowed_tools=('get_system_config', 'propose_system_config'))
    loop = AgentLoop(client('deepseek-chat'), registry, preset)
    _, runs = loop._prefetch('把邮箱密码改成 [masked_config_'+'a'*32+']')
    assert [run['tool_name'] for run in runs] == ['get_system_config']
    text = '把 AI 模型配置的 API 地址改成 https://example.com/v1，Key: [masked_config_'+'a'*32+']'
    loop.run([{'role': 'user', 'content': text}], user_text=text, max_tokens=600, temperature=0)
    definitions = client.requests[-1][1]['tools']
    assert 'propose_system_config' in [tool['function']['name'] for tool in definitions]

def test_raw_tool_readback_cannot_reuse_trusted_scope_reference():
    vault = SensitiveConfigVault()
    ref = vault.seal('chat-a', 'synthetic-readback-secret')
    other = vault.safe('chat-b', 'synthetic-readback-secret')
    readback = vault.safe('chat-a', 'synthetic-readback-secret')
    assert other != ref and readback != ref
    assert 'synthetic-readback-secret' not in other + readback
    assert not vault.available('chat-a', readback, 'ai')
    assert not vault.available('chat-b', other, 'ai')


def test_reference_sealing_checks_scope_expiry_and_revocation():
    now = [0]
    vault = SensitiveConfigVault(clock=lambda: now[0], ttl=10)
    ref = vault.seal('a', 'synthetic-reference-secret')
    assert vault.seal('a', ref) == ref
    with pytest.raises(SensitiveConfigError):
        vault.seal('b', ref)
    vault.forget(ref)
    with pytest.raises(SensitiveConfigError):
        vault.seal('a', ref)
    expired = vault.seal('a', 'synthetic-expiring-secret')
    now[0] = 11
    with pytest.raises(SensitiveConfigError):
        vault.seal('a', expired)
    assert vault.safe('b', {'key': ref}) == {'key': ref}


def test_reentered_bound_secret_can_be_used_for_a_different_target():
    vault = SensitiveConfigVault()
    first = vault.seal('a', 'synthetic-shared-secret')
    vault.bind('a', first, 'ai')
    second = vault.seal('a', 'synthetic-shared-secret')
    assert second != first
    assert vault.resolve('a', second, 'asr') == 'synthetic-shared-secret'
    assert vault.available('a', first, 'ai')


def test_rejecting_one_proposal_keeps_another_pending_shared_reference(tmp_path):
    vault = SensitiveConfigVault()
    ref = vault.seal('a', 'synthetic-shared-proposal-secret')
    calls = []
    service = SystemConfigChanges(tmp_path, vault, LocalSettings, lambda *args: calls.append(args))
    first = service.propose('a', dict(target='ai', changes={'ai_model': 'deepseek-chat'}, credential_ref=ref))
    second = service.propose('a', dict(target='ai', changes={'ai_model': 'deepseek-reasoner'}, credential_ref=ref))
    assert service.act(first['proposal_id'], 'a', 'reject')['status'] == 'rejected'
    assert service.get(second['proposal_id'], 'a')['status'] == 'pending'
    assert service.act(second['proposal_id'], 'a', 'apply')['status'] == 'applied'
    assert calls == [('ai', {'ai_model': 'deepseek-reasoner'}, 'synthetic-shared-proposal-secret')]


def test_rejecting_last_pending_proposal_revokes_its_reference(tmp_path):
    vault = SensitiveConfigVault()
    ref = vault.seal('a', 'synthetic-last-proposal-secret')
    service = SystemConfigChanges(tmp_path, vault, LocalSettings, lambda *args: None)
    rows = [service.propose('a', dict(target='ai', changes={'ai_model': model}, credential_ref=ref))
            for model in ('deepseek-chat', 'deepseek-reasoner')]
    service.act(rows[0]['proposal_id'], 'a', 'reject')
    assert vault.available('a', ref, 'ai')
    service.act(rows[1]['proposal_id'], 'a', 'reject')
    assert not vault.available('a', ref, 'ai')
