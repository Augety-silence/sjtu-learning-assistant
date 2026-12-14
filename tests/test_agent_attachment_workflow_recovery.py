"""Office sources are not Office output requests; attachment retries stay bounded."""
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from sjtu_learning_assistant.agent_runtime.loop import AgentLoop
from sjtu_learning_assistant.agent_runtime.presets import AgentPreset


class Tools:
    names = frozenset(('campus_web_status', 'campus_web_open', 'campus_survey_read',
                       'propose_campus_survey_save', 'propose_campus_survey_publish',
                       'search_ai_attachments', 'read_ai_attachment_text', 'propose_office_document'))
    now_provider = staticmethod(lambda: datetime(2026, 12, 14, tzinfo=timezone.utc))
    web_tool_names = ()

    def __init__(self):
        self.executions = []

    def definitions(self, allowed):
        return [{'type': 'function', 'function': {'name': name, 'description': 'synthetic',
                'parameters': {'type': 'object', 'properties': {}}}} for name in allowed]

    def execute(self, name, args, allowed):
        self.executions.append((name, args))
        result = {'text': 'synthetic source', 'truncated': False, 'next_offset': None}
        return SimpleNamespace(name=name, arguments_summary=args,
                               result_summary={'status': 'ready'}, result=result)


class Client:
    def __init__(self, args=None):
        self.requests = []
        self.args = args or [{'attachment_id': 1}] * 8

    def chat_completion(self, messages, **kwargs):
        self.requests.append((messages, kwargs))
        index = len(self.requests) - 1
        if index < len(self.args) and kwargs.get('tools'):
            return {'content': '读取附件', 'tool_calls': [{'id': 'synthetic-' + str(index),
                    'type': 'function', 'function': {'name': 'read_ai_attachment_text',
                    'arguments': json.dumps(self.args[index])}}]}
        return {'content': '已经读取附件。', 'tool_calls': []}


def run(question, client=None):
    tools, client = Tools(), client or Client()
    preset = AgentPreset('general', 'synthetic', 'synthetic', tuple(Tools.names), 'synthetic')
    loop = AgentLoop(client, tools, preset, agent_prompt_path=Path(__file__).parents[1] / 'AGENT.md')
    with patch.object(loop, '_prefetch', return_value=([], [])), patch.object(loop, '_time_hint', return_value=''):
        result = loop.run([{'role': 'user', 'content': question}], user_text=question,
                          max_tokens=500, temperature=0)
    return result, tools, client


@pytest.mark.parametrize('question', ('根据 Word 附件创建交大问卷', '创建一份基于 Word 附件的交大问卷', '创建问卷，参考 Word 附件'))
def test_word_attachment_for_survey_does_not_require_office_output(question):
    result, _, client = run(question)
    assert 'Office 文件' not in result.content
    assert all('propose_office_document' not in {item['function']['name'] for item in kwargs.get('tools', [])}
               for _, kwargs in client.requests)


def test_repeated_attachment_read_executes_once_and_reuses_evidence():
    _, tools, _ = run('根据附件创建交大问卷')
    assert len(tools.executions) == 1


def test_different_read_sizes_and_separate_turns_read_fresh_content():
    args = [{'attachment_id': 1, 'max_chars': 4000}, {'attachment_id': 1, 'max_chars': 8000}]
    for _ in range(2):
        _, tools, _ = run('读取附件', Client(args))
        assert len(tools.executions) == 2


def test_explicit_word_output_still_requires_generation_receipt():
    result, _, _ = run('生成 Word 问卷文档')
    assert result.status == 'max_steps'
    assert 'Office 文件' in result.content


def test_survey_without_save_receipt_cannot_finish_completed():
    result, _, _ = run('根据 Word 附件创建交大问卷')
    assert result.status in {'failed', 'max_steps'}
    assert '未完成' in result.content or '尚未完成' in result.content or '上限' in result.content


def test_pending_attachment_content_is_read_again_when_ready():
    original = Tools.execute
    def execute(tools, name, args, allowed):
        value = original(tools, name, args, allowed)
        value.result['text_status'] = 'pending' if len(tools.executions) == 1 else 'ready'
        return value
    with patch.object(Tools, 'execute', execute):
        _, tools, _ = run('根据附件创建交大问卷')
    assert len(tools.executions) == 2


class PrematureSurveyClient(Client):
    def chat_completion(self, messages, **kwargs):
        self.requests.append((messages, kwargs))
        return {'content': '已经完整读取 Word，现在开始保存问卷。', 'tool_calls': []}


@pytest.mark.parametrize('followup', ('直接做', '直接执行', '再试一下', '继续', '继续执行'))
def test_survey_followup_keeps_word_refinement_and_requires_save_receipt(followup):
    history = [
        {'role': 'user', 'content': '制作问卷，公开的，按照附件的完整题目去做'},
        {'role': 'user', 'content': '按照这个'},
        {'role': 'user', 'content': '按照我的Word去做！！！，是咖啡消费的'},
        {'role': 'user', 'content': '直接做'},
        {'role': 'user', 'content': '继续'},
        {'role': 'user', 'content': followup},
    ]
    tools, client = Tools(), PrematureSurveyClient()
    preset = AgentPreset('general', 'synthetic', 'synthetic', tuple(Tools.names), 'synthetic')
    loop = AgentLoop(client, tools, preset, agent_prompt_path=Path(__file__).parents[1] / 'AGENT.md')
    with patch.object(loop, '_prefetch', return_value=([], [])), patch.object(loop, '_time_hint', return_value=''):
        result = loop.run(history, user_text=followup, max_tokens=500, temperature=0)
    assert result.status == 'failed'
    assert '尚未完成' in result.content
    assert len(client.requests) == 3
    system = client.requests[0][0][0]['content']
    assert '本轮继续执行原问卷任务' in system
    from sjtu_learning_assistant.agent_runtime.campus_intent import campus_followup
    resolved = campus_followup(history, followup)
    assert '咖啡消费' in resolved and '按照我的Word' in resolved
    assert 'propose_campus_survey_save' in system
    assert all('propose_office_document' not in {item['function']['name'] for item in kwargs.get('tools', [])}
               for _, kwargs in client.requests)
    assert not tools.executions


def test_survey_source_followup_does_not_cross_unrelated_request():
    from sjtu_learning_assistant.agent_runtime.campus_intent import campus_followup
    history = [{'role': 'user', 'content': '制作一份公开问卷'},
               {'role': 'user', 'content': '阅读昨天的邮件'},
               {'role': 'user', 'content': '直接做'}]
    assert campus_followup(history, '继续执行') == '继续执行'


def test_survey_source_followup_does_not_change_word_into_website_request():
    from sjtu_learning_assistant.agent_runtime.campus_intent import campus_followup
    history = [{'role': 'user', 'content': '制作一份公开问卷'},
               {'role': 'user', 'content': '按照我的Word去做网站'},
               {'role': 'user', 'content': '直接做'}]
    assert campus_followup(history, '继续执行') == '继续执行'


def test_survey_continuation_prompt_requires_reusing_confirmed_questionnaire():
    from sjtu_learning_assistant.agent_runtime.campus_intent import campus_followup, survey_workflow_prompt
    query = campus_followup([{'role': 'user', 'content': '创建公开问卷'}], '继续执行')
    prompt = survey_workflow_prompt(query)
    assert '同一任务已确认' in prompt
    assert '不能再次新建' in prompt
