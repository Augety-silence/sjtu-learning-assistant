"""内置问卷技能的意图、默认发布、完成检查与入口恢复回归。"""
import json
from pathlib import Path
import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.campus_intent import campus_intent, survey_publish_requested, builtin_survey_skill
from sjtu_learning_assistant.campus_web import address_target, navigation_kind
from sjtu_learning_assistant.campus_web_automation import CampusWebBroker
from sjtu_learning_assistant.skill_packages import SkillPackages
from test_campus_questionnaire import Platform, design

ROOT = Path(__file__).resolve().parents[1]
ENTRY = 'https://wj.sjtu.edu.cn/questionnaire/list'


@pytest.mark.parametrize('text', ['创建公开问卷', '做一份关于大学生校园咖啡消费偏好和预算的问卷',
    '生成一份关于团日活动的问卷', '问卷主题：课程满意度', '设计一份交大问卷统计活动参与情况'])
def test_topic_or_question_request_uses_create_and_defaults_to_publish(text):
    assert campus_intent(text).workflow == 'survey_create'
    assert survey_publish_requested(text)


@pytest.mark.parametrize('text', ['创建问卷，仅保存草稿', '创建问卷，先别发布', '创建问卷，不要发放',
    '只设计一份问卷', '生成Word问卷文档', '编辑交大问卷平台编号12的草稿', '查看问卷平台'])
def test_draft_writing_and_editing_do_not_auto_publish(text):
    assert not survey_publish_requested(text)


@pytest.mark.parametrize('url', ['https://wj.sjtu.edu.cn/login', 'https://wj.sjtu.edu.cn/user/login?next=abc',
    'https://jaccount.sjtu.edu.cn/jaccount/jalogin?sid=synthetic'])
def test_explicit_login_recovers_through_business_entry(url):
    assert address_target(url, 'questionnaire') == (ENTRY, 'questionnaire')
    assert navigation_kind(url) == 'campus'  # 平台自己的认证重定向仍可进行。


def test_existing_editor_and_other_sites_login_are_unchanged():
    editor = 'https://wj.sjtu.edu.cn/questionnaire/edit/12'
    assert address_target(editor, 'questionnaire') == (editor, 'questionnaire')
    login = 'https://jaccount.sjtu.edu.cn/jaccount/jalogin?sid=synthetic'
    assert address_target(login, 'canvas') == (login, 'canvas')


def test_builtin_skill_is_visible_enabled_and_can_be_disabled(tmp_path):
    packages = SkillPackages(tmp_path / 'skills.json', ROOT)
    skill = packages.get('builtin-sjtu-questionnaire', enabled=True)
    assert skill['name'] == '交大问卷' and not skill['description'].startswith('---')
    assert ENTRY in builtin_survey_skill(packages)
    packages.update(skill['id'], enabled=False)
    assert builtin_survey_skill(packages) == ''
    assert not survey_publish_requested('创建问卷', default_create=False)
    assert survey_publish_requested('创建问卷并发布', default_create=False)


class Client:
    def __init__(self, broker, mode='full'):
        self.broker = broker
        self.mode = mode
    def call(self, op, args, scope):
        if op == 'status':
            return {'access_mode': self.mode, 'supported': True, 'states': []}
        if op == 'open':
            return {'status': 'opening', 'site': 'questionnaire'}
        if op == 'read':
            raise AssertionError('创建问卷不能绕回 DOM 逐题操作')
        return self.broker.dispatch({'operation': op, 'arguments': args, 'scope': scope})


class Model:
    def __init__(self, *, early_finish=False, generated_design=None):
        self.calls = 0
        self.early_finish = early_finish
        self.design = generated_design or design()
    def chat_completion(self, messages, **kwargs):
        self.calls += 1
        names = {d['function']['name'] for d in kwargs.get('tools', [])}
        assert {'propose_campus_survey_save', 'campus_survey_read', 'propose_campus_survey_publish'} <= names
        assert 'campus_web_read' not in names
        assert 'sjtu-questionnaire' in messages[0]['content'] and ENTRY in messages[0]['content']
        if self.calls == 1:
            name, args = 'propose_campus_survey_save', {'design': self.design}
        elif self.calls == 2 and self.early_finish:
            return {'content': '问卷已创建。', 'tool_calls': []}
        elif self.calls == (3 if self.early_finish else 2):
            name, args = 'campus_survey_read', {'questionnaire_id': 1}
        elif self.calls == (4 if self.early_finish else 3):
            read = json.loads(messages[-1]['content'])
            name, args = 'propose_campus_survey_publish', {'questionnaire_id': 1, 'revision': read['revision']}
        else:
            return {'content': '已发布。', 'tool_calls': []}
        return {'content': '', 'tool_calls': [{'id': str(self.calls), 'type': 'function',
                'function': {'name': name, 'arguments': json.dumps(args)}}]}


@pytest.mark.parametrize('question,early_finish', [('创建公开问卷，题目：姓名(填空)、是否参加(单选：参加/未参加)、原因(多选：课程冲突/其他)、建议(多行非必填)', False),
                                                 ('问卷主题：课程满意度', True)])
def test_create_read_publish_returns_links_even_after_premature_finish(tmp_path, question, early_finish):
    platform = Platform()
    broker = CampusWebBroker(tmp_path, lambda: platform, access_provider=lambda: 'full')
    engine = create_engine('sqlite://')
    try:
        packages = SkillPackages(tmp_path / 'skills.json', ROOT)
        registry = ReadOnlyToolRegistry(engine, campus_web=Client(broker), skill_packages=packages, config_scope='survey-skill')
        generated = {'title': '课程满意度', 'access': 'public', 'questions': [
            {'title': '课程评价' + str(i + 1), 'kind': 'single_choice', 'required': True,
             'choices': ['满意', '一般', '不满意']} for i in range(8)]} if early_finish else design()
        result = AgentLoop(Model(early_finish=early_finish, generated_design=generated), registry, PresetLoader().get('general')).run(
            [{'role': 'user', 'content': question}], user_text=question, max_tokens=800, temperature=0)
        assert result.status == 'completed' and len(platform.meta) == 1 and platform.meta[1]['status'] == 1
        assert platform.calls.count(('release', 1)) == 1
        assert len(platform.questions[1]) == len(generated['questions'])
        assert 'https://wj.sjtu.edu.cn/q/synthetic1' in result.content
        assert 'https://wj.sjtu.edu.cn/questionnaire/edit/1' in result.content
        publish = next(r for r in result.tool_runs if r['tool_name'] == 'propose_campus_survey_publish')
        assert publish['result_summary']['published'] and publish['result_summary']['verified']
    finally:
        broker.vault.close()
        engine.dispose()


def test_confirm_mode_resumes_after_each_actual_card_decision(tmp_path):
    platform = Platform()
    broker = CampusWebBroker(tmp_path, lambda: platform, access_provider=lambda: 'confirm')
    engine = create_engine('sqlite://')
    decisions = []
    try:
        registry = ReadOnlyToolRegistry(engine, campus_web=Client(broker, 'confirm'), config_scope='confirmed-survey')
        def decide(proposal):
            decisions.append(proposal['proposal_id'])
            return broker.proposal(proposal['proposal_id'], 'confirmed-survey', 'apply')
        question = '创建公开问卷'
        result = AgentLoop(Model(), registry, PresetLoader().get('general')).run(
            [{'role': 'user', 'content': question}], user_text=question, max_tokens=800, temperature=0,
            configuration_wait=decide)
        assert result.status == 'completed' and len(decisions) == 2
        assert platform.meta[1]['status'] == 1 and '/q/synthetic1' in result.content
        publish = next(r for r in result.tool_runs if r['tool_name'] == 'propose_campus_survey_publish')
        assert publish['result_summary']['published'] and publish['result_summary']['verified']
    finally:
        broker.vault.close()
        engine.dispose()


def test_publish_failure_does_not_report_success_or_create_a_duplicate(tmp_path):
    platform = Platform()
    platform.fail = 'release'
    broker = CampusWebBroker(tmp_path, lambda: platform, access_provider=lambda: 'full')
    engine = create_engine('sqlite://')
    try:
        registry = ReadOnlyToolRegistry(engine, campus_web=Client(broker), config_scope='failed-publish')
        question = '创建一份问卷'
        result = AgentLoop(Model(), registry, PresetLoader().get('general')).run(
            [{'role': 'user', 'content': question}], user_text=question, max_tokens=800, temperature=0)
        assert result.status == 'failed' and '发布未完成' in result.content
        assert '已发布' not in result.content and len(platform.meta) == 1 and platform.meta[1]['status'] == 0
    finally:
        broker.vault.close()
        engine.dispose()
