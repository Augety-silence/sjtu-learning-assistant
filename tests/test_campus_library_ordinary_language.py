"""库业务原句、当轮事实与写授权；无网络、点击或真实预约。"""
from datetime import datetime, timezone
import json

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.facilities_intent import (
    facilities_workflow_requested, library_requested_booking_ids,
    library_seat_context_requested, library_write_requested,
)
from sjtu_learning_assistant.agent_runtime.loop import (
    _library_cancel_workflow_call, _library_reserve_workflow_call,
)


ORIGINAL = '今天7点半到8点半 B200中区001能约吗'
DAY = '2026-12-21'
NEW = '5049999'
PROTECTED = '5049101'
NOW = datetime(2026, 12, 21, 1, tzinfo=timezone.utc)
EXACT = dict(date=DAY, start_time='07:30', end_time='08:30', seat='LB2-M-001',
             seat_id='3494', area_id='36', area='B200-中区（M）')


def invoke(history, current, model, campus):
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        registry = ReadOnlyToolRegistry(engine, campus_web=campus,
            config_scope='ordinary-library-fixture', now_provider=lambda: NOW)
        return AgentLoop(model, registry, presets['general']).run(history,
            user_text=current, max_tokens=500, temperature=0)
    finally:
        engine.dispose()


def call(name, arguments, identity='ordinary-call'):
    return dict(content='', tool_calls=[dict(id=identity, type='function',
        function=dict(name=name, arguments=json.dumps(arguments, ensure_ascii=False)))])


def official_records(arguments):
    return dict(status='ready', action='bookings', date=DAY, source='library_platform_api',
        verified=True, auth_verified=True, complete_verified=True, has_more=False,
        items=[dict(EXACT, booking_id=NEW, cancellable=True),
               dict(EXACT, booking_id=PROTECTED, cancellable=True)])


def conversation_result(name, arguments, result):
    identity = 'current-query'
    run = dict(tool_name=name, call_id=identity, status='ok',
               arguments_summary=arguments, result_summary=dict(action=arguments['action'], verified=True))
    messages = [dict(role='assistant', **call(name, arguments, identity)),
        dict(role='tool', tool_call_id=identity, name=name, content=json.dumps(result))]
    return [run], messages


@pytest.mark.parametrize('query_now', [False, True])
def test_original_short_point_anchors_realtime_read_and_rejects_zero_tool_history(query_now):
    assert library_seat_context_requested(ORIGINAL)
    assert library_write_requested(ORIGINAL) is None
    historical = '之前已经查过，有60个座位，选LB2-M-099就好。'
    history = [dict(role='user', content='昨天图书馆座位有空吗'),
               dict(role='assistant', content=historical), dict(role='user', content=ORIGINAL)]
    class Campus:
        calls = []
        def call(self, operation, arguments, scope):
            assert operation == 'library_query' and scope == 'ordinary-library-fixture'
            assert arguments == dict(action='availability', date=DAY,
                                    start_time='07:30', end_time='08:30', area='B200中区')
            self.calls.append(dict(arguments))
            return dict(status='ready', action='availability', date=DAY, source='library_platform_api',
                        verified=True, auth_verified=True, items=[dict(EXACT, available=True)])
    class Model:
        calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            names = {row['function']['name'] for row in kwargs['tools']}
            assert 'campus_library_query' in names
            assert not names & {'list_courses', 'browse_knowledge_wiki', 'campus_facilities_query',
                                'propose_campus_library_reserve', 'propose_campus_library_cancel'}
            if self.calls == 1:
                assert any(row.get('content') == ORIGINAL for row in messages)
                return dict(content=historical, tool_calls=[])
            if self.calls == 2:
                assert '本轮尚未实时查询图书馆座位空位' in messages[-1]['content']
                if not query_now:
                    return dict(content=historical, tool_calls=[])
                return call('campus_library_query', dict(action='availability', date=DAY,
                    start_time='07:30', end_time='08:30', area='36'))
            return dict(content='本轮已查询，LB2-M-001可约。', tool_calls=[])
    campus, model = Campus(), Model()
    result = invoke(history, ORIGINAL, model, campus)
    assert historical not in result.content and '60' not in result.content
    assert len(campus.calls) == int(query_now)
    assert result.status == ('completed' if query_now else 'failed')
    if not query_now:
        assert not result.tool_runs and '查询未完成' in result.content


@pytest.mark.parametrize('current', [
    f'你能取消{NEW}吗', f'{NEW}能取消吗', f'帮我看看可不可以取消{NEW}',
    f'为什么要取消{NEW}', f'怎么取消{NEW}', f'请告诉我是否能取消{NEW}',
    f'不要取消{NEW}', f'别取消{NEW}', f'先别取消{NEW}',
    f'不取消{NEW}', f'没打算取消{NEW}', f'只查询取消{NEW}的能力',
    f'预约{NEW}已取消', f'取消{NEW}？', f'能取消{NEW}',
])
def test_raw_id_ability_question_or_negation_never_grants_cancel(current):
    inherited = f'查看今天图书馆座位预约，预约号{PROTECTED}\n当前指令：' + current
    assert library_write_requested(inherited) is None


@pytest.mark.parametrize('current', [f'刚约的{NEW}给我取消下', f'给我取消{NEW}',
                                  f'把{NEW}退掉', f'取消预约{NEW}'])
def test_raw_new_id_command_is_current_and_inherited_old_id_is_not_requested(current):
    inherited = f'查看今天图书馆座位预约，预约号{PROTECTED}\n当前指令：' + current
    assert library_write_requested(inherited) == 'cancel'
    assert library_requested_booking_ids(inherited) == {NEW}
    assert facilities_workflow_requested(inherited)
    runs, messages = conversation_result('campus_library_query', dict(action='bookings', date=DAY),
                                        official_records({}))
    planned = _library_cancel_workflow_call(inherited, runs, messages, NOW)
    assert planned == ('propose_campus_library_cancel', dict(EXACT, booking_id=NEW))


@pytest.mark.parametrize('change', ['two_ids', 'wrong_filter', 'wrong_date', 'duplicate',
                                  'incomplete', 'old_read', 'unverified'])
def test_cancel_workflow_requires_unique_current_id_and_matching_current_official_read(change):
    text = f'查看今天图书馆座位预约{PROTECTED}\n当前指令：刚约的{NEW}给我取消下'
    arguments = dict(action='bookings', date=DAY)
    result = official_records(arguments)
    if change == 'two_ids': text += ' 还有' + PROTECTED
    if change == 'wrong_filter': arguments['booking_id'] = PROTECTED
    if change == 'wrong_date': arguments['date'] = '2026-12-20'
    if change == 'duplicate': result['items'].append(dict(result['items'][0]))
    if change == 'incomplete': result['complete_verified'] = False
    if change == 'unverified': result['auth_verified'] = False
    runs, messages = conversation_result('campus_library_query', arguments, result)
    planned = _library_cancel_workflow_call(text, runs, messages, NOW, read_start=int(change == 'old_read'))
    assert planned == (('campus_library_query', dict(action='bookings', date=DAY)) if change == 'old_read' else None)


def test_wrong_cancel_tool_id_is_rejected_before_request_and_current_id_finishes_once():
    history = [dict(role='user', content=f'查看今天图书馆座位预约号{PROTECTED}'),
        dict(role='assistant', content='保留原单。'),
        dict(role='user', content=f'刚约的{NEW}给我取消下')]
    class Campus:
        calls = []
        def call(self, operation, arguments, scope):
            assert operation == 'library_cancel' and arguments['booking_id'] == NEW
            self.calls.append((operation, dict(arguments)))
            return dict(proposal_id='new-cancel', status='applied', target='campus_web',
                execution=dict(EXACT, booking_id=NEW, status='verified', source='library_platform_api',
                               verified=True, cancelled=True))
    class Model:
        calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            names = {row['function']['name'] for row in kwargs['tools']}
            assert 'propose_campus_library_cancel' in names and 'propose_campus_library_reserve' not in names
            if self.calls == 1:
                return call('propose_campus_library_cancel', dict(booking_id=PROTECTED), 'wrong-id')
            assert self.calls == 2
            assert '唯一预约编号一致' in messages[-1]['content']
            return call('propose_campus_library_cancel', dict(booking_id=NEW), 'right-id')
    campus, model = Campus(), Model()
    result = invoke(history, history[-1]['content'], model, campus)
    assert result.status == 'completed' and model.calls == 2 and len(campus.calls) == 1
    assert result.tool_runs[0]['status'] == 'rejected'
    assert result.tool_runs[0]['result_summary']['category'] == 'workflow_route'
    assert NEW in result.content and PROTECTED not in result.content


@pytest.mark.parametrize('current', ['约下', '帮我约下', '再约一下', '就这个吧', '确认'])
def test_short_command_or_confirmation_inherits_only_user_exact_target(current):
    target = '看下图书馆座位 LB2-M-001，今天07:30–08:30有没有空位'
    history = [dict(role='user', content=target), dict(role='assistant', content='换LB2-M-099，09:00–10:00吧')]
    if current == '确认':
        history += [dict(role='user', content='帮我约下'), dict(role='assistant', content='请确认')]
    history.append(dict(role='user', content=current))
    inherited = AgentLoop._followup_question(history, current)
    assert library_write_requested(inherited) == 'reserve'
    assert target in inherited and 'LB2-M-099' not in inherited and '09:00' not in inherited
    arguments = dict(action='availability', date=DAY, start_time='07:30', end_time='08:30', seat=EXACT['seat'])
    result = dict(status='ready', action='availability', source='library_platform_api', verified=True,
                  auth_verified=True, items=[dict(EXACT, available=True)])
    runs, messages = conversation_result('campus_library_query', arguments, result)
    assert _library_reserve_workflow_call(inherited, runs, messages, NOW) == ('propose_campus_library_reserve', EXACT)


@pytest.mark.parametrize('current', ['能帮我约下吗', '不要约下', '别约下', '约下？', '能约下'])
def test_short_reserve_ability_or_negation_never_synthesizes_write(current):
    text = '图书馆座位 LB2-M-001，今天07:30–08:30\n当前指令：' + current
    assert library_write_requested(text) is None
    assert _library_reserve_workflow_call(text, [], [], NOW) is None


@pytest.mark.parametrize('current', ['确认', '就这个吧', '约下'])
def test_short_words_do_not_cross_user_topic_switch_or_inherit_assistant_target(current):
    for history in (
        [dict(role='user', content='查看今天图书馆座位预约'),
         dict(role='user', content='文本分析的大作业怎么交')],
        [dict(role='user', content='文本分析的大作业怎么交'),
         dict(role='assistant', content='可帮你预约LB2-M-001，今天07:30–08:30')],
    ):
        history.append(dict(role='user', content=current))
        inherited = AgentLoop._followup_question(history, current)
        assert inherited == current and library_write_requested(inherited) is None


def test_knowledge_topic_switch_rejects_model_attempt_to_cancel_old_library_order():
    current = '文本分析大作业咋交'
    history = [dict(role='user', content=f'图书馆预约号{PROTECTED}'),
               dict(role='assistant', content='原预约保留'), dict(role='user', content=current)]
    class Campus:
        def call(self, *arguments):
            pytest.fail('换知识题不能执行旧图书馆操作')
    class Model:
        calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return call('propose_campus_library_cancel', dict(booking_id=PROTECTED))
            return dict(content='需要查询课程正文才能确认提交方式。', tool_calls=[])
    result = invoke(history, current, Model(), Campus())
    cancelled = [row for row in result.tool_runs if row['tool_name'] == 'propose_campus_library_cancel']
    assert len(cancelled) == 1 and cancelled[0]['status'] == 'rejected'
    assert cancelled[0]['result_summary']['category'] == 'workflow_route'


def test_colloquial_reserve_fallback_queries_current_target_and_proposes_only_once():
    current = '帮我约下图书馆座位 LB2-M-001，今天07:30–08:30'
    class Campus:
        calls = []
        def call(self, operation, arguments, scope):
            self.calls.append((operation, dict(arguments)))
            if operation == 'library_query':
                assert arguments == dict(action='availability', date=DAY, start_time='07:30',
                                         end_time='08:30', seat=EXACT['seat'])
                return dict(status='ready', action='availability', date=DAY, source='library_platform_api',
                            verified=True, auth_verified=True, items=[dict(EXACT, available=True)])
            assert operation == 'library_reserve' and arguments == EXACT
            return dict(proposal_id='ordinary-reserve', status='applied', target='campus_web',
                execution=dict(EXACT, booking_id=NEW, status='verified', source='library_platform_api',
                               verified=True, reserved=True, submitted=True))
    class Model:
        calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            names = {row['function']['name'] for row in kwargs['tools']}
            assert 'propose_campus_library_reserve' in names and 'propose_campus_library_cancel' not in names
            return dict(content='是否先取消5049101？', tool_calls=[])
    campus, model = Campus(), Model()
    result = invoke([dict(role='user', content=current)], current, model, campus)
    assert result.status == 'completed' and model.calls == 2
    assert [name for name, _ in campus.calls] == ['library_query', 'library_reserve']
    assert all(run['phase'] == 'workflow' for run in result.tool_runs)
    assert NEW in result.content and PROTECTED not in result.content


def test_cancel_receipt_for_old_id_cannot_finish_current_new_id_request():
    current = f'刚约的{NEW}给我取消下'
    history = [dict(role='user', content=f'查看今天图书馆座位预约号{PROTECTED}'),
               dict(role='user', content=current)]
    class Campus:
        calls = []
        def call(self, operation, arguments, scope):
            self.calls.append((operation, dict(arguments)))
            assert operation == 'library_cancel' and arguments['booking_id'] == NEW
            return dict(proposal_id='inexact-receipt', status='applied', target='campus_web',
                execution=dict(EXACT, booking_id=PROTECTED, status='verified', source='library_platform_api',
                               verified=True, cancelled=True))
    class Model:
        calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return call('propose_campus_library_cancel', dict(booking_id=NEW))
            return dict(content=f'已取消{NEW}。', tool_calls=[])
    campus = Campus()
    result = invoke(history, current, Model(), campus)
    assert result.status == 'failed' and len(campus.calls) == 1
    assert '已取消' not in result.content and NEW not in result.content
