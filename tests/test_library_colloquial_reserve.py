"""明确短句约座承接用户选择；历史描述、疑问和只读指令不授予写权限。"""
import json
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.facilities_intent import library_reserve_short_requested, library_write_requested


def history(current):
    return [dict(role='user', content='主图b200，今天19:00–23:00中区'),
            dict(role='assistant', content='LB2-M-001当前冲突。'),
            dict(role='user', content='看看030'),
            dict(role='assistant', content='已实时查询：LB2-M-030，2026-12-21 19:00–23:00可预约。'),
            dict(role='user', content='刷新缓存看看，我这边看是没有冲突的'),
            dict(role='assistant', content='已实时查询：LB2-M-030，2026-12-21 19:00–23:00可预约。'),
            dict(role='user', content=current)]


@pytest.mark.parametrize('text', ['帮我约了', '帮我约了吧', '帮我约', '请你约了', '替我约一下', '给我预约了吧'])
def test_explicit_short_reserve_keeps_user_region_slot_and_selected_030(text):
    question = AgentLoop._followup_question(history(text), text)
    assert library_reserve_short_requested(text)
    assert library_write_requested(question) == 'reserve'
    assert '19:00–23:00' in question and 'b200' in question and '看看030' in question
    assert '001' not in question and '可预约' not in question
    assert question.endswith('当前指令：' + text)


@pytest.mark.parametrize('text', ['我约了', '我帮你约了', '帮我约了吗', '帮我约了？', '不要帮我约了',
                                '能帮我约了吗', '只是查一下', '刷新缓存看看'])
def test_historical_questions_and_read_requests_do_not_become_write(text):
    assert not library_reserve_short_requested(text)
    assert library_write_requested(AgentLoop._followup_question(history(text), text)) is None


def test_bare_short_command_has_no_facility_target_or_write_permission():
    text = '帮我约了'
    assert library_write_requested(AgentLoop._followup_question([dict(role='user', content=text)], text)) is None


@pytest.mark.parametrize('text', ['帮我约了', '帮我约了吧'])
def test_real_agent_exposes_only_reserve_and_uses_registered_business_tool(text):
    target = dict(date='2026-12-21', start_time='19:00', end_time='23:00', seat='LB2-M-030', area='B200-中区（M）',
                  seat_id='3523', area_id='36')
    class Campus:
        def __init__(self): self.calls = []
        def call(self, operation, arguments, scope):
            self.calls.append((operation, dict(arguments)))
            if operation == 'library_query':
                return dict(status='ready', action=arguments['action'], date=target['date'],
                    verified=True, auth_verified=True, complete_verified=True, has_more=False,
                    coverage=dict(account_verified=True), source='library_platform_api',
                    items=[] if arguments['action'] == 'bookings' else [dict(target, available=True)])
            assert operation == 'library_reserve' and arguments == target
            return dict(status='applied', proposal_id='p-fixture-030', target='LB2-M-030', execution=dict(status='verified', verified=True, reserved=True,
                        source='library_platform_api', booking_id='123456', **target))
    class Model:
        def chat_completion(self, messages, **options):
            names = {x['function']['name'] for x in options.get('tools', [])}
            assert 'propose_campus_library_reserve' in names
            assert 'propose_campus_library_cancel' not in names
            assert not names & {'list_courses', 'browse_knowledge_wiki', 'campus_web_read'}
            system = '\n'.join(x.get('content', '') for x in messages if x['role'] == 'system')
            assert '看看030' in system and '19:00–23:00' in system and '当前指令：' + text in system
            return dict(content='', tool_calls=[dict(id='reserve-030', type='function',
                function=dict(name='propose_campus_library_reserve', arguments=json.dumps(target)))])
    engine = create_engine('sqlite://')
    try:
        campus = Campus(); _, presets = PresetLoader().load()
        registry = ReadOnlyToolRegistry(engine, campus_web=campus, config_scope='same-user-session',
            now_provider=lambda: datetime(2026, 12, 21, 4, tzinfo=timezone.utc))
        result = AgentLoop(Model(), registry, presets['general']).run(history(text), user_text=text, max_tokens=500, temperature=0)
        assert result.status == 'completed' and len(campus.calls) == 3
        assert [x['tool_name'] for x in result.tool_runs] == ['campus_library_query', 'campus_library_query', 'propose_campus_library_reserve']
        assert 'LB2-M-030' in result.content
    finally:
        engine.dispose()
