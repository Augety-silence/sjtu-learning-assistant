"""本人座位查询不访问研讨空间，上海日期与真实空结果约束模型答复。"""
import json
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry


def run_booking_question(question, model, campus):
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        registry = ReadOnlyToolRegistry(engine, campus_web=campus, config_scope='booking-read-fixture',
            now_provider=lambda: datetime(2026, 12, 19, 17, 30, tzinfo=timezone.utc))
        return AgentLoop(model, registry, presets['general']).run(
            [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
    finally:
        engine.dispose()


class Campus:
    def __init__(self, complete=True):
        self.calls = []
        self.complete = complete

    def call(self, operation, arguments, scope):
        assert operation == 'library_query', '本人座位查询不能访问library_space'
        self.calls.append(dict(arguments))
        return dict(status='ready', verified=True, complete_verified=self.complete,
            action='bookings', date=arguments['date'], items=[], source='library_platform_api',
            queried_at='2026-12-20T01:30:00+08:00')


def tool_call(name, arguments):
    return dict(content='', tool_calls=[dict(id='fixture-call', type='function',
        function=dict(name=name, arguments=json.dumps(arguments)))])


def test_wrong_space_tool_is_rejected_and_empty_seat_result_cannot_imply_expired_login():
    class Model:
        calls = 0

        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            names = {row['function']['name'] for row in kwargs['tools']}
            assert 'campus_library_query' in names
            assert not names & {'campus_facilities_query', 'sjtu_discover_tools',
                'campus_web_read', 'propose_campus_library_reserve', 'propose_campus_library_cancel'}
            assert '本轮本人座位查询日期为2026-12-20' in messages[0]['content']
            if self.calls == 1:
                return tool_call('campus_facilities_query', dict(action='library_bookings'))
            if self.calls == 2:
                return tool_call('campus_library_query', dict(action='bookings', date='2026-12-19'))
            return dict(content='没有预约，可能是登录已过期，请重新扫码登录。', tool_calls=[])
    campus = Campus()
    result = run_booking_question('查看我上午的图书馆座位预约', Model(), campus)
    assert result.status == 'completed'
    assert len(campus.calls) == 1 and campus.calls[0]['date'] == '2026-12-20'
    assert result.tool_runs[0]['status'] == 'rejected'
    assert result.tool_runs[0]['result_summary']['category'] == 'workflow_route'
    assert result.tool_runs[1]['arguments_summary']['date'] == '2026-12-20'
    assert '2026-12-20' in result.content and '未返回记录' in result.content
    assert not any(word in result.content for word in ('登录', '扫码', '过期'))


@pytest.mark.parametrize('question,expected_day', [
    ('查看我今天的图书馆座位预约', '2026-12-20'),
    ('查看我明天的图书馆座位预约', '2026-12-21'),
    ('查看我2026-12-22的图书馆座位预约', '2026-12-22'),
])
def test_booking_dates_follow_user_day_in_shanghai_without_discovery(question, expected_day):
    class Model:
        calls = 0

        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return tool_call('campus_library_query', dict(action='bookings', date='2026-12-19'))
            return dict(content='本次本人预约查询为空。', tool_calls=[])
    campus = Campus()
    result = run_booking_question(question, Model(), campus)
    assert result.status == 'completed' and campus.calls[0]['date'] == expected_day


def test_incomplete_empty_page_cannot_be_reported_as_complete_absence_or_login_failure():
    class Model:
        calls = 0

        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return tool_call('campus_library_query', dict(action='bookings'))
            return dict(content='没有任何预约，说明登录已失效。', tool_calls=[])
    result = run_booking_question('查看我上午的图书馆座位预约', Model(), Campus(complete=False))
    assert result.status == 'completed' and '分页尚未完整' in result.content
    assert '登录' not in result.content and '没有任何预约' not in result.content


def test_unqueried_booking_answer_executes_low_cost_query_before_answering():
    class Model:
        def chat_completion(self, *args, **kwargs):
            return dict(content='已经查过，你没有预约。', tool_calls=[])
    campus = Campus()
    result = run_booking_question('查看我上午的图书馆座位预约', Model(), campus)
    assert result.status == 'completed' and len(campus.calls) == 1
    assert campus.calls[0] == dict(action='bookings', date='2026-12-20')
    assert '未返回记录' in result.content and '已经查过' not in result.content


def test_reserve_repairs_unqueried_target_area_without_extra_confirmation():
    target = dict(date='2026-12-20', start_time='10:00', end_time='10:30')

    class Campus:
        def __init__(self):
            self.calls = []

        def call(self, operation, arguments, scope):
            self.calls.append((operation, dict(arguments)))
            if operation == 'library_query':
                assert arguments['action'] == 'availability'
                middle = arguments.get('area') == 'B200-中区（M）'
                return dict(status='ready', action='availability', verified=True,
                    complete_verified=middle, count=int(middle),
                    items=[dict(seat='LB2-M001', available=True)] if middle else [],
                    area=arguments.get('area'), **target)
            assert operation == 'library_reserve'
            assert arguments['area'] == 'B200-中区（M）' and arguments['seat'] == 'LB2-M001'
            assert self.calls[-2][1]['area'] == 'B200-中区（M）'
            return dict(proposal_id='fixture-reserve', target='campus_web', status='applied',
                execution=dict(status='verified', verified=True, reserved=True,
                    booking_id='5040001', **target))

    class Model:
        calls = 0

        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            if self.calls == 1:
                assert 'page只在当前区域内分页' in messages[0]['content']
                return tool_call('campus_library_query', dict(action='availability',
                    area='C200-东区（E）', page=1, **target))
            if self.calls == 2:
                return dict(content='东区无空位，要继续翻页查中区吗？', tool_calls=[])
            if self.calls == 3:
                repair = messages[-1]['content']
                assert 'page只在当前区域分页，不能切换区域' in repair
                assert '不询问是否继续' in repair
                return tool_call('campus_library_query', dict(action='availability',
                    area='B200-中区（M）', page=1, **target))
            if self.calls == 4:
                return tool_call('propose_campus_library_reserve', dict(
                    area='B200-中区（M）', seat='LB2-M001', **target))
            return dict(content='预约已通过官方接口核验。', tool_calls=[])

    campus = Campus()
    question = '帮我预约图书馆座位2026-12-20 10:00到10:30，区域B200-中区（M）'
    result = run_booking_question(question, Model(), campus)
    assert result.status == 'completed'
    assert [operation for operation, _ in campus.calls] == ['library_query', 'library_query', 'library_reserve']
    assert '要继续' not in result.content


def test_brief_business_reply_keeps_original_slot_and_technical_evidence_in_trace():
    class Campus:
        def __init__(self):
            self.calls = []

        def call(self, operation, arguments, scope):
            assert operation == 'library_query', '只读核实不应提交预约或取消'
            self.calls.append(dict(arguments))
            if arguments['action'] == 'bookings':
                return dict(status='ready', action='bookings', verified=True, auth_verified=True,
                    complete_verified=True, count=1, date='2026-12-20', items=[dict(
                        booking_id='7654321', seat='LB2-M001', start_time='11:00', end_time='22:09',
                        business_status='approved')])
            assert arguments['start_time'] == '10:00' and arguments['end_time'] == '10:30'
            return dict(status='ready', action='availability', verified=True, auth_verified=True,
                complete_verified=True, count=0, items=[], seat='LB2-M001', min_resv_time=60,
                message='官网最短预约时长60分钟，所选时长不足', date='2026-12-20',
                start_time='10:00', end_time='10:30')

    class Model:
        calls = 0

        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            guidance = messages[0]['content']
            assert '最终答复最多2–3句' in guidance
            assert '技术核验字段保留在本地trace' in guidance
            assert '不主动替换或延长' in guidance and '不再询问是否继续已授权的只读查询' in guidance
            assert '真实写入仍遵循full/confirm' in guidance
            if self.calls == 1:
                return tool_call('campus_library_query', dict(action='bookings', date='2026-12-20'))
            if self.calls == 2:
                return tool_call('campus_library_query', dict(action='availability', date='2026-12-20',
                    start_time='10:00', end_time='10:30', seat='LB2-M001'))
            assert any('auth_verified' in row.get('content', '') for row in messages if row['role'] == 'tool')
            return dict(content='2026-12-20，LB2-M001的11:00–22:09预约已审核通过，编号7654321。'
                '10:00–10:30低于官网最短60分钟要求，本次没有提交预约或取消。', tool_calls=[])

    campus = Campus()
    question = '只查询我今天的图书馆座位预约，并核实LB2-M001在10:00到10:30是否可约，禁止写入'
    result = run_booking_question(question, Model(), campus)
    assert result.status == 'completed' and len(campus.calls) == 2
    assert result.content.count('。') == 2 and '7654321' in result.content
    assert all(word not in result.content for word in ('verified', 'coverage', '10:00–11:00', '是否继续', '|'))
    assert all(row['result_summary']['verified'] is True for row in result.tool_runs)
    assert result.tool_runs[-1]['result_summary']['message'] == '官网最短预约时长60分钟，所选时长不足'
