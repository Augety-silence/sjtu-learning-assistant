"""短座位与附图刷新必须查询本轮官网；历史只补齐候选，不提供可约事实。"""
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.facilities_intent import (
    library_availability_followup, library_availability_query_plan, library_write_requested)
from sjtu_learning_assistant.campus_web import CampusWebError


START = '主图b200，到今晚23点中区'
TARGET = dict(date='2026-12-21', start_time='19:00', end_time='23:00', area='B200-中区（M）')
NOW = datetime(2026, 12, 21, 11, tzinfo=timezone.utc)


def history(refresh=False, official=False):
    messages = [dict(role='user', content='图书馆'), dict(role='user', content=START),
        dict(role='assistant', content='2026-12-21 19:00–23:00，LB2-M-001、LB2-M-002、LB2-M-003可约。'),
        dict(role='user', content='帮我约一个001'),
        dict(role='assistant', content='2026-12-21 19:00–23:00，LB2-M-001当前冲突。')]
    if refresh:
        messages += [dict(role='user', content='看看030'),
            dict(role='assistant', content='2026-12-21 19:00–23:00，LB2-M-030当前冲突。')]
    if official:
        import json
        messages += [dict(role='tool', name='campus_library_query', content=json.dumps(dict(
            action='availability', verified=True, source='library_platform_api', **TARGET,
            items=[dict(seat='LB2-M-030', available=False, **TARGET)])))]
    return messages


@pytest.mark.parametrize('text', ['看看030', '看下030', '查询030', '030座位看看'])
def test_short_seat_keeps_original_user_area_day_and_slot(text):
    messages = history() + [dict(role='user', content=text)]
    question = AgentLoop._followup_question(messages, text)
    plan = library_availability_query_plan(question, NOW.astimezone(), messages=messages)
    assert START in question and library_write_requested(question) is None
    assert plan == dict(action='availability', date='2026-12-21', start_time='19:00',
                        end_time='23:00', area='B200中区', limit=50, _seat_suffix='30')


@pytest.mark.parametrize('available', [True, False])
@pytest.mark.parametrize('refresh', [False, True])
@pytest.mark.parametrize('official', [False, True])
def test_real_agent_uses_one_fresh_query_and_current_official_result(available, refresh, official):
    text = '刷新缓存看看，我这边看是没有冲突的' if refresh else '看看030'
    messages = history(refresh, official) + [dict(role='user', content=text)]
    class Campus:
        def __init__(self): self.calls = []
        def call(self, operation, arguments, scope):
            self.calls.append((operation, dict(arguments)))
            assert operation == 'library_query'
            assert arguments['action'] == 'availability' and arguments['area'] == 'B200中区'
            assert all(arguments[key] == TARGET[key] for key in ('date', 'start_time', 'end_time'))
            assert arguments.get('seat') in (None, 'LB2-M-030')
            items = [dict(seat='LB2-M-030', available=available,
                          availability_reasons=[] if available else ['所选时间与已有占用冲突'], **TARGET)]
            if not arguments.get('seat'):
                items.insert(0, dict(seat='LB2-M-001', available=False, **TARGET))
            return dict(status='ready', action='availability', verified=True, auth_verified=True,
                        source='library_platform_api', complete_verified=True, has_more=False,
                        items=items, **TARGET)
    class Model:
        def chat_completion(self, *args, **kwargs):
            pytest.fail('精确只读续接不得用旧模型答复替代本轮官网查询')
    engine = create_engine('sqlite://')
    try:
        campus = Campus()
        _, presets = PresetLoader().load()
        registry = ReadOnlyToolRegistry(engine, campus_web=campus, now_provider=lambda: NOW)
        events = []
        result = AgentLoop(Model(), registry, presets['general']).run(messages, user_text=text,
            attachment_ids=('synthetic-screenshot',) if refresh else (), max_tokens=500, temperature=0,
            event_callback=lambda name, value: events.append((name, value)))
        assert result.status == 'completed' and len(campus.calls) == 1
        assert 'LB2-M-030' in result.content and '19:00–23:00' in result.content
        assert ('可预约' in result.content) if available else ('不可预约' in result.content)
        assert 'LB2-M-001' not in result.content
        assert [run['tool_name'] for run in result.tool_runs] == ['campus_library_query']
        assert result.tool_runs[0]['call_id'] and result.tool_runs[0]['started_at']
        assert any(name == 'tool' for name, _ in events)
    finally:
        engine.dispose()


def test_standalone_explicit_no_submit_query_bypasses_model_and_old_history():
    text='不要提交预约，只查询图书馆B200中区LB2-M-030，今天19:44-20:44空位。'
    calls=[]
    class Campus:
        def call(self, operation, arguments, scope):
            calls.append((operation,arguments))
            assert operation=='library_query'
            assert arguments==dict(action='availability',date='2026-12-21',start_time='19:44',
                end_time='20:44',area='B200中区',limit=50,seat='LB2-M-030')
            target=dict(date='2026-12-21',start_time='19:44',end_time='20:44',area='B200-中区（M）')
            return dict(status='ready',action='availability',verified=True,auth_verified=True,
                source='library_platform_api',complete_verified=True,has_more=False,
                items=[dict(target,seat='LB2-M-030',available=True)],**target)
    class Model:
        def chat_completion(self,*args,**kwargs):pytest.fail('完整只读目标不应等待模型流式调用')
    engine=create_engine('sqlite://')
    try:
        _,presets=PresetLoader().load()
        result=AgentLoop(Model(),ReadOnlyToolRegistry(engine,campus_web=Campus(),now_provider=lambda:NOW),
            presets['general']).run(history(True)+[dict(role='user',content=text)],user_text=text,
            max_tokens=500,temperature=0)
        assert result.status=='completed' and '19:44–20:44' in result.content
        assert 'LB2-M-030' in result.content and len(calls)==1
        assert [run['tool_name'] for run in result.tool_runs]==['campus_library_query']
    finally:engine.dispose()


@pytest.mark.parametrize('bad', ['network', 'old_day', 'wrong_slot', 'wrong_seat', 'wrong_area',
                                'auth_unknown', 'unverified', 'no_result', 'duplicate_seat', 'bad_count'])
def test_old_conflict_or_green_picture_cannot_replace_failed_or_wrong_fresh_receipt(bad):
    text = '刷新缓存看看，我这边看是没有冲突的'
    class Campus:
        def call(self, operation, arguments, scope):
            assert operation == 'library_query'
            if bad == 'network': raise CampusWebError('本轮网络读取失败')
            item = dict(seat='LB2-M-030', available=True, **TARGET)
            result = dict(status='ready', verified=True, auth_verified=True,
                          source='library_platform_api', items=[item], **TARGET)
            if bad == 'old_day': item['date'] = '2026-12-20'
            if bad == 'wrong_slot': item['end_time'] = '23:30'
            if bad == 'wrong_seat': item['seat'] = 'LB2-M-001'
            if bad == 'wrong_area': item['area'] = 'C200-东区（E）'
            if bad == 'auth_unknown': result['auth_verified'] = False
            if bad == 'unverified': result['verified'] = False
            if bad == 'no_result': result['items'] = []
            if bad == 'duplicate_seat': result['items'] *= 2
            if bad == 'bad_count': result['count'] = 0
            return result
    class Model:
        def chat_completion(self, *args, **kwargs): pytest.fail('不得退回旧回答')
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        result = AgentLoop(Model(), ReadOnlyToolRegistry(engine, campus_web=Campus(), now_provider=lambda: NOW),
                           presets['general']).run(history(True) + [dict(role='user', content=text)],
                                                  user_text=text, max_tokens=500, temperature=0)
        assert result.status == 'failed' and '未完成' in result.content
        assert '可预约' not in result.content and '当前冲突' not in result.content
        assert len(result.tool_runs) == 1
    finally:
        engine.dispose()


@pytest.mark.parametrize('switch', ['看看会议室', '打开交大问卷', '介绍一下数据结构课程',
                                   '图书馆借阅记录', '修改AI模型配置', '看看教学信息服务网', '看看天气'])
def test_explicit_new_business_breaks_library_inheritance(switch):
    text = '刷新缓存看看'
    messages = history(True) + [dict(role='user', content=switch), dict(role='user', content=text)]
    assert library_availability_followup(messages, text) == text
    assert AgentLoop._followup_question(messages, switch) == switch


def test_current_full_slot_overrides_old_candidate_without_extending_it():
    text = '看看030明天20:00–21:00'
    messages = history(True) + [dict(role='user', content=text)]
    plan = library_availability_query_plan(library_availability_followup(messages, text),
                                            NOW.astimezone(), messages=messages)
    assert plan['date'] == '2026-12-22' and plan['start_time'] == '20:00' and plan['end_time'] == '21:00'


def test_refresh_without_user_facility_anchor_or_complete_slot_has_no_guessed_plan():
    text = '刷新缓存看看'
    messages = [dict(role='assistant', content='LB2-M-030 2026-12-21 19:00–23:00可以预约'),
                dict(role='user', content=text)]
    assert library_availability_followup(messages, text) == text
    assert library_availability_query_plan(text, NOW, messages=messages) is None
    assert library_availability_query_plan('图书馆\n当前指令：看看030', NOW) is None


@pytest.mark.parametrize('text', ['不要刷新缓存', '不要查看030', '看看03025:00–26:00',
                                '看看03023:00–19:00', '看看0302026-02-30'])
def test_negated_query_or_invalid_current_time_does_not_use_old_slot(text):
    messages = history(True) + [dict(role='user', content=text)]
    question = library_availability_followup(messages, text)
    assert library_availability_query_plan(question, NOW, messages=messages) is None


def test_partial_user_end_time_overrides_old_assistant_candidate():
    text = '刷新缓存看看'
    messages = [dict(role='user', content=START),
                dict(role='assistant', content='2026-12-21 19:00–23:30 LB2-M-030'),
                dict(role='user', content=text)]
    plan = library_availability_query_plan(library_availability_followup(messages, text), NOW, messages=messages)
    assert plan['end_time'] == '23:00'
