"""保留用户原会话顺序复现编号短句断点与重复请求，不删除失败回复规避问题。"""
import json
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.facilities_intent import library_seat_followup_requested, library_write_requested


USER_TEXTS = ['预约晚上七点我喜欢待得图书馆位置', '预约晚上七点我喜欢待得图书馆位置',
              '主图b200，到今晚23点中区', '帮我约一个001', '看看030',
              '刷新缓存看看，我这边看是没有冲突的', '看看030',
              '刷新缓存看看，我这边看是没有冲突的', '帮我约了', '帮我约了']
ASSISTANT_TEXTS = ['你常待的是哪个馆？请告诉我区域。', '请告诉我区域。',
    'LB2-M-001、LB2-M-002、LB2-M-003，2026-12-21 19:00–23:00可约。',
    'LB2-M-001在19:00–23:00不可用。', 'LB2-M-030在19:00–23:00不可用。',
    'LB2-M-030在19:00–23:00仍然不可用。',
    '已实时查询：LB2-M-030，2026-12-21 19:00–23:00可预约。',
    '已实时查询：LB2-M-030，2026-12-21 19:00–23:00可预约。',
    '当前未提供图书馆预约写工具，无法完成预约。']


def original_history(extra_repeats=0):
    messages = []
    for index, text in enumerate(USER_TEXTS):
        messages.append(dict(role='user', content=text))
        if index < len(ASSISTANT_TEXTS):
            messages.append(dict(role='assistant', content=ASSISTANT_TEXTS[index]))
    for _ in range(extra_repeats):
        messages.extend([dict(role='assistant', content='当前未提供图书馆预约写工具，无法完成预约。'),
                         dict(role='user', content='帮我约了')])
    return messages


@pytest.mark.parametrize('repeats', [0, 1, 20, 100])
def test_original_numbered_request_does_not_break_anchor_and_repeated_failures_do_not_exhaust_window(repeats):
    messages = original_history(repeats)
    before = json.dumps(messages, ensure_ascii=False)
    question = AgentLoop._followup_question(messages, '帮我约了')
    assert library_seat_followup_requested('帮我约一个001')
    assert library_write_requested(question) == 'reserve'
    assert '主图b200，到今晚23点中区' in question
    assert '帮我约一个001' in question and '看看030' in question
    assert '本轮用户最新座位选择：看看030' in question
    assert question.endswith('当前指令：帮我约了')
    assert '不可用' not in question and '可预约' not in question and '写工具' not in question
    assert json.dumps(messages, ensure_ascii=False) == before


@pytest.mark.parametrize('repeats', [0, 20])
def test_real_agent_original_session_exposes_write_and_uses_one_registered_reservation(repeats):
    target = dict(date='2026-12-21', start_time='19:00', end_time='23:00',
                  area='B200-中区（M）', seat='LB2-M-030', seat_id='3523', area_id='36')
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
            return dict(status='applied', proposal_id='synthetic-original-session', target='LB2-M-030', execution=dict(
                status='verified', verified=True, reserved=True, source='library_platform_api', booking_id='567890', **target))
    class Model:
        def chat_completion(self, messages, **options):
            names = {item['function']['name'] for item in options.get('tools', [])}
            assert 'propose_campus_library_reserve' in names
            assert 'propose_campus_library_cancel' not in names
            assert not names & {'list_courses', 'browse_knowledge_wiki', 'campus_web_read', 'read_attachment'}
            system = '\n'.join(item.get('content', '') for item in messages if item['role'] == 'system')
            assert '主图b200，到今晚23点中区' in system
            assert '本轮用户最新座位选择：看看030' in system
            assert '当前指令：帮我约了' in system
            assert '预约晚上七点我喜欢待得图书馆位置' in '\n'.join(item.get('content', '') for item in messages)
            return dict(content='', tool_calls=[dict(id='original-session-reserve', type='function',
                function=dict(name='propose_campus_library_reserve', arguments=json.dumps(target)))])
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        campus = Campus()
        result = AgentLoop(Model(), ReadOnlyToolRegistry(engine, campus_web=campus,
            now_provider=lambda: datetime(2026, 12, 21, 11, tzinfo=timezone.utc)), presets['general']).run(
            original_history(repeats), user_text='帮我约了', max_tokens=500, temperature=0)
        assert result.status == 'completed' and [name for name, _ in campus.calls] == ['library_query', 'library_query', 'library_reserve']
        assert campus.calls[-1] == ('library_reserve', target)
        assert [run['tool_name'] for run in result.tool_runs] == ['campus_library_query', 'campus_library_query', 'propose_campus_library_reserve']
        assert 'LB2-M-030' in result.content
    finally:
        engine.dispose()


@pytest.mark.parametrize('switch', ['看看会议室', '解释一下数据结构课程', '图书馆借阅记录', '修改AI模型配置'])
def test_original_history_explicit_new_business_still_breaks_seat_inheritance(switch):
    messages = original_history(20) + [dict(role='user', content=switch), dict(role='user', content='帮我约了')]
    assert AgentLoop._followup_question(messages, '帮我约了') == '帮我约了'


@pytest.mark.parametrize('text', ['帮我约一个001吗', '我约一个001了吗', '不要帮我约一个001', '只是查一下001'])
def test_numbered_questions_negation_and_reads_do_not_gain_write(text):
    messages = original_history() + [dict(role='user', content=text)]
    assert library_write_requested(AgentLoop._followup_question(messages, text)) is None
