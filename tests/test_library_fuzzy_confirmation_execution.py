"""保留原失败历史，用用户原话验证旧位置、新时段及明确确认的真实执行链。"""
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.facilities_intent import library_write_requested
from sjtu_learning_assistant.user_memory import UserMemoryStore
from test_library_original_session_followup import original_history


NOW = datetime(2026, 12, 21, 6, 33, tzinfo=timezone.utc)
REQUEST = '约一下下午16-17的老位置'
CONFIRM = '我确认预约，你用工作执行'
TARGET = dict(date='2026-12-21', start_time='16:00', end_time='17:00',
              area='B200-中区（M）', seat='LB2-M-030', seat_id='3523', area_id='36')


def failed_history(confirm=False):
    messages = original_history(2)
    messages.append(dict(role='user', content=REQUEST))
    if confirm:
        messages.extend([
            dict(role='assistant', content='只有只读工具，无法预约。请到官网手动提交。'
                 '座位 LB2-M-099，日期2026-12-22，19:00–23:00。'),
            dict(role='user', content=CONFIRM),
        ])
    return messages


class NoModel:
    def chat_completion(self, *args, **kwargs):
        pytest.fail('唯一目标应由应用完成，不应等待模型猜工具或再次请求授权')


class Campus:
    def __init__(self, covered):
        self.covered = covered
        self.calls = []

    def call(self, operation, arguments, scope):
        self.calls.append((operation, dict(arguments)))
        assert operation != 'library_cancel', '不能取消其他预约'
        if operation == 'library_query' and arguments['action'] == 'bookings':
            assert arguments == dict(action='bookings', date='2026-12-21')
            items = [dict(TARGET, booking_id='5050637', start_time='10:45', end_time='18:30',
                          business_status='active', ended=False, cancellable=False)] if self.covered else []
            # 同座位晚间记录既不覆盖16–17，也不能当作禁止新的不重叠时段依据。
            items.append(dict(TARGET, booking_id='5051227', start_time='18:30', end_time='23:30',
                              business_status='approved', ended=False, cancellable=True))
            return dict(status='ready', action='bookings', date='2026-12-21',
                        source='library_platform_api', verified=True, auth_verified=True,
                        complete_verified=True, has_more=False, coverage=dict(account_verified=True), items=items)
        if operation == 'library_query':
            # 用户历史只有“030”时先列区域；记忆给出完整编号时精确查。
            assert {key: value for key, value in arguments.items() if key != 'seat'} == dict(
                action='availability', date='2026-12-21', start_time='16:00',
                end_time='17:00', area='B200中区', limit=50)
            assert arguments.get('seat', 'LB2-M-030') == 'LB2-M-030'
            return dict(status='ready', action='availability', source='library_platform_api',
                        verified=True, auth_verified=True, complete_verified=True, has_more=False,
                        items=[dict(TARGET, available=True),
                               dict(TARGET, seat='LB2-M-001', seat_id='3494', available=True)],
                        **{key: TARGET[key] for key in ('date', 'start_time', 'end_time', 'area')})
        assert operation == 'library_reserve' and arguments == TARGET
        return dict(status='applied', proposal_id='synthetic-fuzzy-confirmed', target='LB2-M-030',
                    execution=dict(TARGET, status='verified', verified=True, reserved=True,
                                   submitted=True, source='library_platform_api', booking_id='5052999'))


def make_loop(engine, campus, store=None, model=None):
    _, presets = PresetLoader().load()
    return AgentLoop(model or NoModel(), ReadOnlyToolRegistry(engine, campus_web=campus,
                     user_memory=store, now_provider=lambda: NOW), presets['general'])


@pytest.mark.parametrize('confirm', [False, True])
@pytest.mark.parametrize('covered', [False, True])
@pytest.mark.parametrize('user_request', [REQUEST, '约一下16-17的老位置'])
def test_original_fuzzy_request_and_confirmation_execute_current_slot_without_course_tools(confirm, covered, user_request):
    engine = create_engine('sqlite://')
    try:
        campus = Campus(covered)
        text = CONFIRM if confirm else user_request
        messages = failed_history(confirm)
        for message in messages:
            if message['role'] == 'user' and message['content'] == REQUEST:
                message['content'] = user_request
        result = make_loop(engine, campus).run(messages, user_text=text,
                                              max_tokens=500, temperature=0)
        assert result.status == 'completed'
        expected = ['library_query'] if covered else ['library_query', 'library_query', 'library_reserve']
        assert [name for name, _ in campus.calls] == expected
        assert {row['tool_name'] for row in result.tool_runs} <= {
            'campus_library_query', 'propose_campus_library_reserve'}
        assert 'LB2-M-030' in result.content and '请确认' not in result.content
        assert ('5050637' if covered else '5052999') in result.content
        assert '16:00–17:00' in result.content
        assert 'LB2-M-099' not in result.content and '5051227' not in result.content
    finally:
        engine.dispose()


@pytest.mark.parametrize('covered', [False, True])
@pytest.mark.parametrize('user_request', [REQUEST, '约一下16-17的老位置'])
def test_new_session_reloads_saved_old_location_and_executes_only_current_time(tmp_path, covered, user_request):
    store = UserMemoryStore(tmp_path)
    store.update('library', 'area', 'B200中区')
    store.update('library', 'seat', 'LB2-M-030')
    engine = create_engine('sqlite://')
    try:
        campus = Campus(covered)
        result = make_loop(engine, campus, UserMemoryStore(tmp_path)).run(
            [dict(role='user', content=user_request)], user_text=user_request, max_tokens=500, temperature=0)
        assert result.status == 'completed'
        assert [name for name, _ in campus.calls] == (
            ['library_query'] if covered else ['library_query', 'library_query', 'library_reserve'])
        assert 'LB2-M-030' in result.content and '16:00–17:00' in result.content
        assert not any(row['tool_name'] in {'list_courses', 'browse_knowledge_wiki'} for row in result.tool_runs)
    finally:
        engine.dispose()


@pytest.mark.parametrize('text', ['能不能约一下下午16-17的老位置？', '不要约一下下午16-17的老位置',
                                 '约一下下午16-17的老位置了吗？', '只查老位置下午16-17有没有空'])
def test_fuzzy_question_negation_and_read_do_not_inherit_prior_write_authorization(text):
    question = AgentLoop._followup_question(original_history(2) + [dict(role='user', content=text)], text)
    assert library_write_requested(question) is None


@pytest.mark.parametrize('switch', ['解释一下数据结构双端队列', '看看会议室', '帮我转录语音'])
def test_confirmation_after_business_switch_does_not_resurrect_library_target(switch):
    messages = failed_history() + [dict(role='user', content=switch), dict(role='user', content=CONFIRM)]
    question = AgentLoop._followup_question(messages, CONFIRM)
    assert library_write_requested(question) is None
    assert 'LB2-M-030' not in question


@pytest.mark.parametrize('text,switch', [
    ('能不能约一下下午16-17的老位置？', None),
    ('不要约一下下午16-17的老位置', None),
    ('约一下下午16-17的老位置了吗？', None),
    ('只查老位置下午16-17有没有空', None),
    ('预约今天16-17的网球场', None),
    ('预约明天16-17的医生', None),
    ('约一下下午16-17的餐厅老位置', None),
    ('约一下下午16-17的老位置，别约', None),
    ('约一下下午16-17的老位置，先不预约', None),
    ('约一下下午16-17的老位置，暂时不提交', None),
    ('约一下下午16-17的老位置,不用预约', None),
    (CONFIRM, '解释一下数据结构双端队列'),
    (CONFIRM, '看看会议室'),
    (CONFIRM, '帮我转录语音'),
])
def test_real_agent_negative_or_unanchored_confirmation_never_writes(text, switch):
    class ReadOnlyCampus:
        def __init__(self): self.calls = []
        def call(self, operation, arguments, scope):
            self.calls.append((operation, dict(arguments)))
            assert operation not in {'library_reserve', 'library_cancel'}
            return dict(status='ready', action=arguments.get('action'), verified=True,
                        auth_verified=True, complete_verified=True, has_more=False,
                        coverage=dict(account_verified=True), source='library_platform_api',
                        items=[], date=arguments.get('date'))

    class ReadOnlyModel:
        def chat_completion(self, *args, **kwargs):
            return dict(content='本次未提交预约。', tool_calls=[])

    messages = failed_history()
    if switch:
        messages.append(dict(role='user', content=switch))
    messages.append(dict(role='user', content=text))
    engine = create_engine('sqlite://')
    try:
        campus = ReadOnlyCampus()
        result = make_loop(engine, campus, model=ReadOnlyModel()).run(
            messages, user_text=text, max_tokens=500, temperature=0)
        assert not any(name in {'library_reserve', 'library_cancel'} for name, _ in campus.calls)
        assert not any(row['tool_name'] in {'propose_campus_library_reserve', 'propose_campus_library_cancel'}
                       for row in result.tool_runs)
    finally:
        engine.dispose()
