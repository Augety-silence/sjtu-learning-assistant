"""设置问答不得因指南路由丢失已授权工具，配置提议仍需确认。"""
import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.local_settings import SettingsStore
from sjtu_learning_assistant.sensitive_config import SensitiveConfigVault, SensitiveConfigError, is_system_config_change, is_system_config_query
from sjtu_learning_assistant.system_config_changes import SystemConfigChanges


@pytest.fixture
def runtime(tmp_path):
    engine = create_engine('sqlite://')
    store = SettingsStore(tmp_path / 'settings.json')
    store.update({'asr_provider': 'sjtu'})
    config = SystemConfigChanges(tmp_path / 'proposals', SensitiveConfigVault(), store.load,
                                 lambda target, changes, key: store.update(changes))
    registry = ReadOnlyToolRegistry(engine, system_config=config, config_scope='session')
    preset = PresetLoader().get('general')
    yield registry, preset, config, store
    engine.dispose()


class Client:
    def __init__(self, replies=None):
        self.requests = []
        self.replies = iter(replies or [{'content': '根据当前配置回答。', 'tool_calls': []}])

    def chat_completion(self, messages, **kwargs):
        self.requests.append((messages, kwargs))
        return next(self.replies)


@pytest.mark.parametrize('question', [
    '语音输入怎么配置？现在使用交大还是硅基流动？',
    '当前语音来源是什么？',
    '请查看当前主题、字号和自动下载设置',
    '根据应用指南，如何查询当前模型接口配置？',
])
def test_current_setting_questions_prefetch_actual_config(runtime, question):
    registry, preset, config, _ = runtime
    client = Client()
    result = AgentLoop(client, registry, preset).run([{'role': 'user', 'content': question}], user_text=question, max_tokens=500, temperature=0)
    assert result.status == 'completed'
    assert result.tool_runs[0]['tool_name'] == 'get_system_config'
    assert result.tool_runs[0]['status'] == 'ok'
    messages, request = client.requests[0]
    assert 'translate.sjtu.edu.cn' in messages[0]['content']
    names = {item['function']['name'] for item in request['tools']}
    assert {'get_system_config', 'propose_system_config'} <= names
    assert not any(name.startswith('campus_') for name in names)
    assert not any(run['tool_name'] in ('browse_knowledge_wiki', 'search_messages', 'search_ai_attachments') for run in result.tool_runs)


def test_guide_route_can_query_config_without_losing_permissions(runtime):
    registry, preset, _, _ = runtime
    client = Client([{'content': '', 'tool_calls': [{'id': 'read-config', 'type': 'function', 'function': {'name': 'get_system_config', 'arguments': '{}'}}]}, {'content': '交大转录已选中。', 'tool_calls': []}])
    question = '语音输入怎么配置？'
    result = AgentLoop(client, registry, preset).run([{'role': 'user', 'content': question}], user_text=question, max_tokens=500, temperature=0)
    assert result.status == 'completed'
    assert any(run['tool_name'] == 'get_system_config' and run['status'] == 'ok' for run in result.tool_runs)
    assert {item['function']['name'] for item in client.requests[0][1]['tools']} == {'get_app_guide', 'get_system_config', 'propose_system_config'}


@pytest.mark.parametrize('corrected', ['已放弃本次配置，修改未保存。', '请确认配置卡片，确认后才会保存。'])
def test_resolved_configuration_cannot_be_reported_as_pending(runtime, corrected):
    registry, preset, _, store = runtime
    client = Client([
        {'content': '', 'tool_calls': [{'id': 'proposal', 'type': 'function', 'function': {'name': 'propose_system_config', 'arguments': '{"target":"appearance","changes":{"ai_reply_language":"zh"}}'}}]},
        {'content': '请确认配置卡片，确认后才会保存。', 'tool_calls': []},
        {'content': corrected, 'tool_calls': []},
    ])
    question = '将 AI 回复语言改为中文，等我确认后保存。'
    result = AgentLoop(client, registry, preset).run([{'role': 'user', 'content': question}], user_text=question, max_tokens=500, temperature=0,
        configuration_wait=lambda row: {**row, 'status': 'rejected'})
    assert result.status == 'completed'
    assert '已放弃' in result.content and '未保存' in result.content
    assert '请确认' not in result.content
    assert store.load().ai_reply_language == 'auto'
    assert len(client.requests) == 3


def test_readonly_preset_does_not_gain_ungranted_config_access(runtime):
    registry, _, _, _ = runtime
    client = Client()
    preset = PresetLoader().get('knowledge')
    question = '语音输入怎么配置？'
    AgentLoop(client, registry, preset).run([{'role': 'user', 'content': question}], user_text=question, max_tokens=500, temperature=0)
    assert {item['function']['name'] for item in client.requests[0][1]['tools']} == {'get_app_guide'}


@pytest.mark.parametrize('target,changes', [
    ('asr', {'asr_provider': 'sjtu'}),
    ('appearance', {'ai_reply_language': 'zh', 'ai_attachment_context_budget': 'deep', 'ai_code_line_numbers': True}),
    ('sync', {'auto_download_current_term': False, 'organize_by_category': False}),
    ('browser', {'campus_web_access_mode': 'confirm'}),
    ('canvas', {'canvas_skipped_course_ids': ['123', '456']}),
])
def test_additional_settings_prepare_then_apply_after_confirmation(runtime, target, changes):
    _, _, config, store = runtime
    before = store.load().to_dict()
    row = config.propose('session', {'target': target, 'changes': changes})
    assert row['status'] == 'pending'
    assert store.load().to_dict() == before
    assert config.act(row['proposal_id'], 'session', 'apply')['status'] == 'applied'
    for key, value in changes.items():
        current = store.load().to_dict()[key]
        assert list(current) == value if isinstance(value, list) else current == value


@pytest.mark.parametrize('target', ['sync', 'browser', 'appearance'])
def test_preference_targets_cannot_accept_credentials(runtime, target):
    _, _, config, _ = runtime
    ref = config.vault.seal('session', 'synthetic-secret')
    with pytest.raises(SensitiveConfigError):
        config.propose('session', {'target': target, 'changes': {}, 'credential_ref': ref})


@pytest.mark.parametrize('text', ['把语音输入来源切到交大转录', '关闭本学期自动下载', '把浏览器访问权限改为完全访问', '将对话字号改为标准', '把主题改成深色'])
def test_config_actions_have_dedicated_routing(text):
    assert is_system_config_change(text)


@pytest.mark.parametrize('text', ['创建问卷并设置题目主题', '在线搜索当前语音模型排名', '查询问卷当前接口状态', '将转写文字改成中文'])
def test_course_survey_content_and_external_research_are_not_config_queries(text):
    assert not is_system_config_query(text)
    assert not is_system_config_change(text)
