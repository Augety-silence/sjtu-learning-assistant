"""用户录屏原话通过真实偏好、普通 AgentLoop 和结构化工具完成预约。"""
from copy import deepcopy
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.facilities_intent import library_reserve_command_requested
from sjtu_learning_assistant.agent_runtime.loop import _library_short_reserve_target
from sjtu_learning_assistant.memory_learning import location_question
from sjtu_learning_assistant.user_memory import UserMemoryStore

REQUEST = '约下午五点-6点图书馆位置'
NOW = datetime(2026, 12, 21, 8, 43, tzinfo=timezone.utc)
TARGET = dict(date='2026-12-21', start_time='17:00', end_time='18:00',
              area='B200-中区（M）', area_id='36', seat='LB2-M-030', seat_id='3523')


def memory(root):
    store = UserMemoryStore(root)
    for index in range(2):
        store.observe('library', 'area', 'B200中区', event_id='verified-area-' + str(index))
        store.observe('library', 'seat', 'LB2-M-030', event_id='verified-seat-' + str(index))
    return store


class NoModel:
    def chat_completion(self, *args, **kwargs):
        pytest.fail('完整用户时段与已保存座位应直接执行结构化能力，不等待模型猜参数')


class Campus:
    def __init__(self, state='applied', covered=False):
        self.state, self.covered, self.calls = state, covered, []
        self.untouched = dict(TARGET, booking_id='existing-other', seat='LB2-M-040',
                              start_time='19:00', end_time='20:00', ended=False, business_status='approved')
    def call(self, operation, arguments, scope):
        self.calls.append((operation, deepcopy(arguments)))
        if operation == 'library_query' and arguments['action'] == 'bookings':
            assert arguments == dict(action='bookings', date=TARGET['date'])
            items = [deepcopy(self.untouched)]
            if self.covered:
                items.append(dict(TARGET, booking_id='5057777', ended=False, business_status='approved'))
            return dict(status='ready', action='bookings', date=TARGET['date'], source='library_platform_api',
                verified=True, auth_verified=True, complete_verified=True, has_more=False,
                coverage=dict(account_verified=True), items=items)
        if operation == 'library_query':
            assert arguments == dict(action='availability', date=TARGET['date'], start_time='17:00',
                                     end_time='18:00', area='B200中区', seat=TARGET['seat'], limit=50)
            return dict(status='ready', action='availability', source='library_platform_api', verified=True,
                auth_verified=True, complete_verified=True, has_more=False, items=[dict(TARGET, available=True)],
                **{key: TARGET[key] for key in ('date', 'start_time', 'end_time', 'area')})
        assert operation == 'library_reserve' and arguments == TARGET
        if self.state == 'pending':
            return dict(status='pending', proposal_id='memory-reserve-pending', target=TARGET['seat'])
        if self.state == 'unknown':
            return dict(status='conflict', proposal_id='memory-reserve-unknown', target=TARGET['seat'],
                        execution=dict(TARGET, status='unknown', verified=False, reserved=False, submitted=True))
        return dict(status='applied', proposal_id='memory-reserve-applied', target=TARGET['seat'],
            execution=dict(TARGET, status='verified', source='library_platform_api',
                           verified=True, reserved=True, submitted=True, booking_id='5057777'))


@pytest.mark.parametrize('text', [REQUEST, '约下午5点-6点图书馆位置', '帮我约下午五点到六点图书馆位置',
                                 '约下午五点-6点图书馆B200中区位置',
                                 '帮我再约老位置，今天17:00-18:00，约好就告诉我'])
def test_explicit_time_request_uses_saved_same_area_seat_and_current_time(tmp_path, text):
    store = memory(tmp_path)
    assert all(row['source'] == 'verified_behavior' for row in store.list()['items'])
    question = location_question(store, text, text)
    assert 'LB2-M-030' in question and question.endswith(text)
    target = _library_short_reserve_target(question, NOW)
    assert target == dict(date='2026-12-21', start_time='17:00', end_time='18:00', area='B200中区', seat='LB2-M-030')


@pytest.mark.parametrize('state', ['applied', 'pending', 'unknown'])
@pytest.mark.parametrize('confirmation', [False, True])
@pytest.mark.parametrize('text', [REQUEST, '帮我再约老位置，今天17:00-18:00，约好就告诉我'])
def test_original_recording_request_preserves_other_booking_and_never_replays_write(tmp_path, state, confirmation, text):
    store = memory(tmp_path); campus = Campus(state)
    before = deepcopy(campus.untouched)
    engine = create_engine('sqlite://')
    _, presets = PresetLoader().load()
    def confirm(proposal):
        assert proposal['status'] == 'pending' and proposal['proposal_id'] == 'memory-reserve-pending'
        return dict(proposal, status='applied', execution=dict(TARGET, status='verified', verified=True,
            reserved=True, submitted=True, source='library_platform_api', booking_id='5057777'))
    try:
        registry = ReadOnlyToolRegistry(engine, user_memory=store, campus_web=campus, now_provider=lambda: NOW)
        result = AgentLoop(NoModel(), registry, presets['general']).run(
            [dict(role='user', content=text)], user_text=text, max_tokens=500, temperature=0,
            configuration_wait=confirm if confirmation else None)
        assert [name for name, _ in campus.calls] == ['library_query', 'library_query', 'library_reserve']
        assert campus.untouched == before
        assert campus.calls[-1][1] == TARGET
        assert [row['tool_name'] for row in result.tool_runs] == ['campus_library_query', 'campus_library_query', 'propose_campus_library_reserve']
        if state == 'applied' or state == 'pending' and confirmation:
            assert result.status == 'completed' and '5057777' in result.content and '17:00–18:00' in result.content
        else:
            assert result.status != 'completed' and '已预约' not in result.content
    finally:
        engine.dispose()


def test_existing_target_is_read_without_creating_or_cancelling(tmp_path):
    store = memory(tmp_path); campus = Campus(covered=True)
    engine = create_engine('sqlite://'); _, presets = PresetLoader().load()
    try:
        result = AgentLoop(NoModel(), ReadOnlyToolRegistry(engine, user_memory=store, campus_web=campus,
            now_provider=lambda: NOW), presets['general']).run([dict(role='user', content=REQUEST)],
            user_text=REQUEST, max_tokens=500, temperature=0)
        assert result.status == 'completed' and len(campus.calls) == 1
        assert '5057777' in result.content and campus.calls[0][0] == 'library_query'
    finally:
        engine.dispose()


@pytest.mark.parametrize('text', ['只查询下午五点-6点图书馆位置', '约下午五点-6点图书馆位置吗？',
    '不要约下午五点-6点图书馆位置', '约下午五点-6点图书馆位置，不要老位置',
    '约下午五点-6点图书馆位置，换一个座位', '约下午五点-6点图书馆位置，别用老位置',
    '约下午五点-6点图书馆位置，其他位置',
    '约下午五点-6点B200西区座位', '约下午五点-6点图书馆座位LB2-M-040',
    '约下午五点-6点包玉刚图书馆座位', '约下午五点-6点图书馆位置和取消之前的预约'])
def test_memory_does_not_supply_old_seat_for_readonly_questions_exclusions_or_explicit_changes(tmp_path, text):
    store = memory(tmp_path)
    question = location_question(store, text, text)
    assert 'LB2-M-030' not in question


@pytest.mark.parametrize('domain', [None, 'library'])
def test_disabled_memory_does_not_supply_area_or_seat(tmp_path, domain):
    store = memory(tmp_path); store.set_enabled(False, domain=domain)
    assert location_question(store, REQUEST, REQUEST) == REQUEST
    assert _library_short_reserve_target(REQUEST, NOW) is None


@pytest.mark.parametrize('text', ['我约了', '约了吗', '不要约', '约', '约朋友吃饭', '约下午五点图书馆位置吗',
                                 '约下午五点图书馆位置和取消刚才的预约',
                                 '帮我再约老位置吗', '不要再约老位置', '我再约老位置',
                                 '帮我再约老位置，然后取消之前的预约', '帮我再约老位置，会议室17:00-18:00'])
def test_bare_reserve_command_still_rejects_history_questions_negation_and_other_business(text):
    assert library_reserve_command_requested(text) is False
