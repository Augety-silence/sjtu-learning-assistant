"""原12轮失败历史仍走普通AgentLoop；软件补齐完整结构化预约业务，不靠模型猜参数。"""
import json
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.loop import _library_short_reserve_target, _library_short_reserve_workflow_call
from test_library_original_session_followup import original_history


NOW = datetime(2026, 12, 21, 11, tzinfo=timezone.utc)
TARGET = dict(date='2026-12-21', start_time='19:00', end_time='23:00', seat='LB2-M-030',
              seat_id='3523', area='B200-中区（M）', area_id='36')


def own_result(covered=False):
    items = []
    if covered:
        items = [dict(TARGET, booking_id='5051227', start_time='18:30', end_time='23:30',
                      business_status='approved', ended=False, status='审核通过，待生效', cancellable=True),
                 dict(TARGET, booking_id='5050637', start_time='10:45', end_time='18:30',
                      business_status='active', ended=False),
                 dict(TARGET, booking_id='5050023', business_status='ended', ended=True)]
    return dict(status='ready', action='bookings', date=TARGET['date'], source='library_platform_api',
                verified=True, auth_verified=True, complete_verified=True, has_more=False,
                coverage=dict(account_verified=True), items=items)


def available_result():
    return dict(status='ready', action='availability', source='library_platform_api', verified=True,
                auth_verified=True, complete_verified=True, has_more=False,
                items=[dict(TARGET, available=True)], **{key: TARGET[key] for key in ('date', 'start_time', 'end_time', 'area')})


def test_target_uses_original_12_user_messages_and_latest030_not_assistant_claim():
    messages = original_history(2)
    assert len([row for row in messages if row['role'] == 'user']) == 12
    question = AgentLoop._followup_question(messages, '帮我约了')
    assert '预约晚上七点我喜欢待得图书馆位置' in question
    assert _library_short_reserve_target(question, NOW) == dict(date='2026-12-21', start_time='19:00',
                                                               end_time='23:00', area='B200中区', _seat_suffix='30')


@pytest.mark.parametrize('short', ['帮我约了', '再约一下', '在预约一下'])
def test_latest_complete_user_slot_does_not_merge_old_cancelled_slot(short):
    messages = [dict(role='user', content='帮我约一下图书馆B200中区LB2-M-030，今天19:20-20:20'),
                dict(role='assistant', content='已预约旧时段'),
                dict(role='user', content='取消这条'),
                dict(role='assistant', content='已取消旧时段'),
                dict(role='user', content='帮我约一下图书馆B200中区LB2-M-030，今天19:35-20:35'),
                dict(role='assistant', content='已预约新时段'),
                dict(role='user', content='取消这条'),
                dict(role='assistant', content='已取消新时段'),
                dict(role='user', content=short)]
    question = AgentLoop._followup_question(messages, short)
    assert '19:20' not in question
    if short == '帮我约了':
        assert _library_short_reserve_target(question, NOW) == dict(date='2026-12-21',
            start_time='19:35', end_time='20:35', area='B200中区', seat='LB2-M-030')


def test_confirmation_after_explicit_full_command_uses_deterministic_short_pipeline():
    command='帮我约一下图书馆B200中区LB2-M-030，今天19:44-20:44'
    confirm='我确认预约，你用工作执行'
    question=AgentLoop._followup_question([dict(role='user',content=command),
        dict(role='assistant',content='已预约'),dict(role='user',content=confirm)],confirm)
    assert _library_short_reserve_target(question,NOW)==dict(date='2026-12-21',
        start_time='19:44',end_time='20:44',seat='LB2-M-030',area='B200中区')


def test_rejected_preflight_does_not_block_later_fresh_verified_existing_booking():
    question = AgentLoop._followup_question(original_history(2), '帮我约了')
    runs = [dict(tool_name='propose_campus_library_reserve', status='rejected', arguments_summary={},
                 result_summary=dict(error='尚未核验唯一可约座位，请指定区域和准确座位后查询。', category='conflict')),
            dict(tool_name='campus_library_query', call_id='fresh-own', status='ok',
                 result_summary=dict(action='bookings', verified=True))]
    conversation = [dict(role='tool', name='campus_library_query', tool_call_id='fresh-own',
                         content=json.dumps(own_result(True)))]
    name, result = _library_short_reserve_workflow_call(question, runs, conversation, NOW)
    assert name == 'library_short_reserve_covered' and '5051227' in result['content']


@pytest.mark.parametrize('text', ['图书馆 B200中区\n当前指令：帮我约了',
    '图书馆 B200中区，今天19-23\n当前指令：帮我约了',
    '图书馆 B200中区，看看030\n当前指令：帮我约了',
    '图书馆 B200中区，今天25-26，看看030\n当前指令：帮我约了',
    '图书馆 B200中区，今天19-23，看看030\n当前指令：帮我约了？'])
def test_incomplete_or_question_target_never_uses_assistant_availability_as_parameters(text):
    assert _library_short_reserve_target(text, NOW) is None


@pytest.mark.parametrize('covered', [False, True])
@pytest.mark.parametrize('model_behavior', ['no_tools', 'empty_proposal', 'wrong_availability'])
def test_real_agent_ignores_pessimistic_model_and_empty_or_wrong_calls_but_executes_registered_pipeline(covered, model_behavior):
    class Campus:
        def __init__(self): self.calls = []
        def call(self, operation, arguments, scope):
            self.calls.append((operation, dict(arguments)))
            if operation == 'library_query' and arguments['action'] == 'bookings':
                assert arguments == dict(action='bookings', date=TARGET['date'])
                return own_result(covered)
            if operation == 'library_query':
                assert arguments == dict(action='availability', date=TARGET['date'], start_time='19:00',
                                         end_time='23:00', area='B200中区', limit=50)
                return available_result()
            assert operation == 'library_reserve' and arguments == TARGET
            return dict(status='applied', proposal_id='synthetic-short-reserve', target='LB2-M-030',
                        execution=dict(TARGET, status='verified', verified=True, reserved=True, submitted=True,
                                       source='library_platform_api', booking_id='5051999'))
    class Model:
        def __init__(self): self.calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            if model_behavior == 'no_tools':
                return dict(content='本轮没有预约工具，请再次确认。', tool_calls=[])
            name = 'propose_campus_library_reserve' if model_behavior == 'empty_proposal' else 'campus_library_query'
            args = {} if model_behavior == 'empty_proposal' else dict(action='availability', date='2026-12-20',
                                                                     start_time='08:00', end_time='09:00', seat='LB2-M-001')
            return dict(content='', tool_calls=[dict(id='bad-model-call', type='function',
                        function=dict(name=name, arguments=json.dumps(args)))])
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load(); campus = Campus(); model = Model()
        result = AgentLoop(model, ReadOnlyToolRegistry(engine, campus_web=campus, now_provider=lambda: NOW),
                           presets['general']).run(original_history(2), user_text='帮我约了', max_tokens=500, temperature=0)
        assert result.status == 'completed'
        assert model.calls == 0, '唯一自然语言目标的业务步骤应由应用直接完成，不等待模型猜工具参数'
        expected = ['library_query'] if covered else ['library_query', 'library_query', 'library_reserve']
        assert [name for name, _ in campus.calls] == expected
        assert all(row['phase'] == 'workflow' and row['reason'] == 'authorized_library_reserve' for row in result.tool_runs)
        assert 'LB2-M-030' in result.content and '请确认' not in result.content
        if covered:
            assert '5051227' in result.content and '18:30–23:30' in result.content and '覆盖你要的19:00–23:00' in result.content
            assert '5050637' not in result.content and '5051999' not in result.content and '已预约' not in result.content
        else:
            assert '5051999' in result.content and '已预约' in result.content
    finally:
        engine.dispose()


@pytest.mark.parametrize('bad', ['auth', 'complete', 'account', 'more', 'date', 'source', 'ambiguous', 'unavailable', 'missing_id'])
def test_bad_personal_or_availability_verification_never_creates_reservation(bad):
    calls = []
    class Campus:
        def call(self, operation, arguments, scope):
            calls.append(operation)
            assert operation == 'library_query', '不得提交未核实目标'
            if arguments['action'] == 'bookings':
                result = own_result(False)
                if bad == 'auth': result['auth_verified'] = False
                if bad == 'complete': result['complete_verified'] = False
                if bad == 'account': result['coverage']['account_verified'] = False
                if bad == 'more': result['has_more'] = True
                if bad == 'date': result['date'] = '2026-12-20'
                if bad == 'source': result['source'] = 'assistant_history'
                return result
            result = available_result()
            if bad == 'ambiguous': result['items'] *= 2
            if bad == 'unavailable': result['items'][0]['available'] = False
            if bad == 'missing_id': result['items'][0].pop('seat_id')
            return result
    class Model:
        def chat_completion(self, *args, **kwargs): return dict(content='直接再约一次就好', tool_calls=[])
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        result = AgentLoop(Model(), ReadOnlyToolRegistry(engine, campus_web=Campus(), now_provider=lambda: NOW),
            presets['general']).run(original_history(2), user_text='帮我约了', max_tokens=500, temperature=0)
        assert result.status == 'failed' and '已预约' not in result.content
        assert len(calls) <= 2
    finally:
        engine.dispose()


@pytest.mark.parametrize('state', ['unknown', 'submitted', 'pending'])
def test_short_pipeline_never_replays_an_already_sent_or_pending_proposal(state):
    calls = []
    class Campus:
        def call(self, operation, arguments, scope):
            calls.append(operation)
            if operation == 'library_query': return own_result() if arguments['action'] == 'bookings' else available_result()
            if state == 'pending': return dict(status='pending', proposal_id='existing-proposal', target='LB2-M-030')
            return dict(status='conflict', proposal_id='existing-proposal', target='LB2-M-030',
                        execution=dict(status='unknown', verified=False, reserved=False, submitted=state == 'submitted'))
    class Model:
        def chat_completion(self, *args, **kwargs): return dict(content='没成功，再提交一次。', tool_calls=[])
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        result = AgentLoop(Model(), ReadOnlyToolRegistry(engine, campus_web=Campus(), now_provider=lambda: NOW),
            presets['general']).run(original_history(2), user_text='帮我约了', max_tokens=500, temperature=0)
        assert calls.count('library_reserve') == 1
        assert result.status != 'completed' and '已预约' not in result.content
    finally:
        engine.dispose()
