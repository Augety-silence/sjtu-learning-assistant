"""本人预约口语查询必须使用本轮能力回执，不访问学校或本机应用。"""
import json
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.facilities_intent import library_booking_lookup_requested
from sjtu_learning_assistant.campus_web import CampusWebError


QUESTION = '我今早图书馆那单还有没，查一下'
OLD = '有，今早那单还在：OLD-SEAT-001，2026-12-20 08:00–09:00，预约号111111。'
NEW = dict(date='2026-12-21', start_time='10:00', end_time='11:00', seat='NEW-SEAT-002',
           area='新馆中区', booking_id='222222', business_status='not_started')


@pytest.mark.parametrize('text', [QUESTION, '图书馆这单还在吗，帮我看看', '看下我的图书馆座位预约',
                                '核实图书馆预约编号222222'])
def test_personal_booking_lookup_accepts_order_language(text):
    assert library_booking_lookup_requested(text)


@pytest.mark.parametrize('text', ['图书馆在哪里', '图书馆那单词怎么翻译', '会议室这单还在吗',
    '查看我的图书馆位置', '查看我的图书馆借阅记录',
    '图书馆研讨室那单还有没', '图书馆座位怎么预约', '只解释图书馆预约规则',
    '修改图书馆AI模型设置', '请取消图书馆座位预约号222222'])
def test_personal_booking_lookup_does_not_expand_other_business_or_write_authority(text):
    assert not library_booking_lookup_requested(text)


@pytest.mark.parametrize('outcome', ['positive', 'rejected', 'error_result', 'missing_verified',
    'false_verified', 'unauthenticated', 'wrong_date', 'wrong_result_date', 'missing_fields',
    'wrong_source', 'contradictory_count'])
@pytest.mark.parametrize('windows', [False, True])
def test_current_lookup_after_windows_and_old_history_never_reuses_old_booking(outcome, windows):
    class Campus:
        def __init__(self): self.calls = []
        def call(self, operation, arguments, scope):
            self.calls.append((operation, dict(arguments)))
            assert operation == 'library_query'
            assert arguments == dict(action='bookings', date='2026-12-21')
            if outcome == 'rejected':
                raise CampusWebError('自动登录衔接尚未完成')
            result = dict(status='ready', action='bookings', date='2026-12-21', verified=True,
                auth_verified=True, complete_verified=True, has_more=False, count=1,
                source='library_platform_api', items=[dict(NEW)])
            if outcome == 'error_result': result.update(status='error', error='本轮查询失败', verified=False)
            if outcome == 'missing_verified': result.pop('verified')
            if outcome == 'false_verified': result['verified'] = False
            if outcome == 'unauthenticated': result['auth_verified'] = False
            if outcome == 'wrong_date': result['items'][0]['date'] = '2026-12-20'
            if outcome == 'wrong_result_date': result['date'] = '2026-12-20'
            if outcome == 'missing_fields': result['items'][0].pop('booking_id')
            if outcome == 'wrong_source': result['source'] = 'history_cache'
            if outcome == 'contradictory_count': result['count'] = 0
            return result
    class Model:
        def __init__(self): self.calls = 0
        def chat_completion(self, messages, **options):
            self.calls += 1
            return dict(content=OLD, tool_calls=[])
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        history = [dict(role='user', content='看下我的图书馆座位预约'), dict(role='assistant', content=OLD)]
        if windows:
            history += [dict(role='user', content='打开教学信息服务网页'), dict(role='assistant', content='已打开第一个窗口。'),
                        dict(role='user', content='再打开临时问卷页面'), dict(role='assistant', content='已打开第二个窗口。')]
        history.append(dict(role='user', content=QUESTION))
        campus, model = Campus(), Model()
        result = AgentLoop(model, ReadOnlyToolRegistry(engine, campus_web=campus,
            now_provider=lambda: datetime(2026, 12, 21, 1, tzinfo=timezone.utc)), presets['general']).run(
            history, user_text=QUESTION, max_tokens=500, temperature=0)
        assert campus.calls == [('library_query', dict(action='bookings', date='2026-12-21'))]
        assert model.calls == 2 and len(result.tool_runs) == 1
        assert all(value not in result.content for value in ('OLD-SEAT-001', '111111', '08:00–09:00', '2026-12-20'))
        assert not any(row['tool_name'].startswith('propose_') for row in result.tool_runs)
        if outcome == 'positive':
            assert result.status == 'completed'
            assert all(value in result.content for value in ('NEW-SEAT-002', '222222', '2026-12-21', '10:00–11:00', '待生效'))
        else:
            assert result.status == 'failed' and '未完成' in result.content or (
                result.status == 'failed' and '尚不能核实' in result.content)
            assert '有，今早那单还在' not in result.content
    finally:
        engine.dispose()


def test_query_error_still_blocks_old_answer_when_question_has_no_seat_keyword():
    class Campus:
        def call(self, operation, arguments, scope):
            assert operation == 'library_query'
            raise CampusWebError('自动登录衔接尚未完成')
    class Model:
        def __init__(self): self.calls = 0
        def chat_completion(self, messages, **options):
            self.calls += 1
            if self.calls == 1:
                return dict(content='', tool_calls=[dict(id='ordinary-library-read', type='function', function=dict(
                    name='campus_library_query', arguments=json.dumps(dict(action='bookings', date='2026-12-21'))))])
            return dict(content=OLD, tool_calls=[])
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        question = '看看图书馆业务情况'
        result = AgentLoop(Model(), ReadOnlyToolRegistry(engine, campus_web=Campus()), presets['general']).run(
            [dict(role='assistant', content=OLD), dict(role='user', content=question)], user_text=question,
            max_tokens=500, temperature=0)
        assert result.status == 'failed' and '自动登录衔接尚未完成' in result.content
        assert 'OLD-SEAT-001' not in result.content
    finally:
        engine.dispose()


@pytest.mark.parametrize('question', ['图书馆位置在哪', '会议室开放时间是什么'])
def test_general_facility_question_is_not_forced_to_personal_seat_api(question):
    class Campus:
        def call(self, operation, arguments, scope):
            raise AssertionError('普通设施信息不能强制查询本人座位')
    class Model:
        def chat_completion(self, messages, **options):
            return dict(content='本轮说明一般设施信息。', tool_calls=[])
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        result = AgentLoop(Model(), ReadOnlyToolRegistry(engine, campus_web=Campus()), presets['general']).run(
            [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
        assert result.status == 'completed' and not result.tool_runs
    finally:
        engine.dispose()
