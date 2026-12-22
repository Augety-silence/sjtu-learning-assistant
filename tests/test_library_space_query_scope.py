"""普通口语空间查询必须真实读取，不能用指南、旧会话或座位偏好替代。"""
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
import json

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.library_space_scope import (
    library_space_query_requested, library_space_workflow_call,
)


REQUEST = '查下图书馆空间那个页面，主馆空位看看，只查不预约'
NOW = datetime(2026, 12, 22, 1, tzinfo=timezone.utc)
DAY = '2026-12-22'
BASE = dict(action='spaces', date=DAY, limit=50, page=1)
CAMPUSES = [dict(id='official-main-3', name='闵行主馆', kinds=[dict(id='official-kind-9', name='研讨室')]),
            dict(id='official-pao-5', name='包玉刚图书馆', kinds=[dict(id='official-kind-9', name='研讨室')]),
            dict(id='official-lee-8', name='李政道图书馆', kinds=[dict(id='official-kind-9', name='研讨室')])]
PHRASES = [REQUEST, '看下图书馆空间，主图有木有空位，只读别预约',
           '主馆研讨空间查询下，不需要预约', '图书馆空间页面主馆看看，别取消',
           '查询主馆的图书馆空间', '图书馆研讨空间主馆有哪些',
           '主图空间有没空闲啊', 'libspace.sjtu.edu.cn主馆空间看下',
           '查下包玉刚馆研讨空间', '图书馆空间李政道看看']


def menu():
    return dict(status='ok', site='library_space', date=DAY, campuses=deepcopy(CAMPUSES),
                items=[], total=0, message='请选择馆舍后查询空间。')


def listing(campus=CAMPUSES[0], *, empty=False, partial=False):
    items = [] if empty else [dict(id='official-room-101', name='研讨室101',
        campus_id=campus['id'], campus_name=campus['name'], reservations=[], capacity=6)]
    return dict(status='ok', site='library_space', date=DAY, page=1, campuses=deepcopy(CAMPUSES),
                selected_campus=deepcopy(campus), items=items, total=len(items),
                has_more=partial, truncated=False)


def append(runs, conversation, arguments, result, *, call_id=None, status='ok'):
    call_id = call_id or 'space-call-' + str(len(runs))
    runs.append(dict(tool_name='campus_facilities_query', call_id=call_id, status=status,
                     arguments_summary=dict(action=arguments.get('action')), result_summary={'status': 'ok'}))
    conversation += [dict(role='assistant', tool_calls=[dict(id=call_id, type='function',
                          function=dict(name='campus_facilities_query', arguments=json.dumps(arguments)))]),
                     dict(role='tool', name='campus_facilities_query', tool_call_id=call_id,
                          content=json.dumps(result, ensure_ascii=False))]


def workflow(runs=(), conversation=(), text=REQUEST, now=NOW, read_start=0):
    return library_space_workflow_call(text, list(runs), list(conversation), now, read_start)


@pytest.mark.parametrize('text', PHRASES)
def test_rough_natural_queries_request_real_official_menu(text):
    assert library_space_query_requested(text)
    assert workflow(text=text) == ('campus_facilities_query', BASE)


@pytest.mark.parametrize('text', [
    '图书馆空间是什么', '如何查询图书馆空间', '图书馆空间怎么用',
    '看看图书馆空间指南', '课件里讲的图书馆空间有哪些',
    '例句：查下图书馆空间，主馆空位看看', '这句话图书馆空间主馆空位看看怎么翻译',
    'library_space.pptx.md里面空间啥意思', '查询图书馆主馆座位空位',
    '图书馆空间主馆B200中区空位看看', '图书馆空间主馆LB2-M-001空位看看',
    '查下图书馆空间，给我预约一个', '查下图书馆空间，取消那条',
    '图书馆空间主馆提交一下', '查图书馆空间顺便授权',
    '图书馆空间登录了吗', '帮我启用图书馆空间',
    '查下图书馆空间的馆藏', '查询主馆空间借阅信息',
    '图书馆空间会议室看看', '主馆空间我的预约记录查下',
    '查主馆空间三楼', '主馆空间101室看看', '查下主馆空间12:00–13:00',
    '主馆空位看看', '看看日历权限', '查下图书馆空间预约号12345',
    '再试试', '确认', None,
])
def test_other_business_guidance_writes_and_unsupported_filters_do_not_trigger(text):
    assert not library_space_query_requested(text)
    assert workflow(text=text) is None


def test_menu_is_a_selection_step_not_zero_vacancies():
    runs, messages = [], []
    append(runs, messages, BASE, menu())
    assert workflow(runs, messages) == ('campus_facilities_query', dict(BASE, campus='official-main-3'))


@pytest.mark.parametrize('text,index', [('主图空间有木有空位', 0),
    ('包玉刚图书馆空间看看', 1), ('查下李政道馆研讨空间', 2)])
def test_only_official_menu_identifier_is_used(text, index):
    runs, messages = [], []
    append(runs, messages, BASE, menu())
    assert workflow(runs, messages, text=text) == ('campus_facilities_query', dict(BASE, campus=CAMPUSES[index]['id']))


@pytest.mark.parametrize('change', [
    lambda r: r.update(campuses=[]),
    lambda r: r.update(campuses=r['campuses'] + [deepcopy(r['campuses'][0])]),
    lambda r: r.update(campuses=[dict(id='x', name='主馆', kinds=[])]),
    lambda r: r.update(campuses=[dict(id=3, name='主馆', kinds=[dict(id='k', name='研讨室')])]),
    lambda r: r.update(campuses=[dict(id='x', name='主馆', kinds=[dict(id='k', name='研讨室')]*30)]),
    lambda r: r.update(campuses=[dict(id=str(i), name='馆'+str(i), kinds=[dict(id='k', name='研讨室')]) for i in range(30)]),
    lambda r: r.update(truncated=True), lambda r: r.update(has_more=True),
    lambda r: r.update(truncated='false'), lambda r: r.update(has_more='false'),
    lambda r: r.update(status='error'), lambda r: r.update(site='library_seat'),
    lambda r: r.update(date='2026-12-21'), lambda r: r.update(total=True),
    lambda r: r.update(error='not ready'), lambda r: r.update(category='not_ready'),
    lambda r: r.update(selected_campus=CAMPUSES[0]),
])
def test_incomplete_or_wrong_menu_never_selects_first_campus(change):
    runs, messages = [], []
    result = menu(); change(result)
    append(runs, messages, BASE, result)
    assert workflow(runs, messages)[0] == 'library_space_failed'


@pytest.mark.parametrize('text', ['查下图书馆空间紫霞馆空位',
    '查下图书馆空间主馆和李政道馆空位', '查下图书馆空间主馆、紫霞馆空位',
    '查下图书馆空间有没有空位'])
def test_unknown_multiple_or_missing_target_does_not_guess(text):
    runs, messages = [], []
    append(runs, messages, BASE, menu())
    name, result = workflow(runs, messages, text=text)
    assert name == 'library_space_failed' and '唯一馆舍' in result['content']


def test_two_official_main_campuses_are_ambiguous():
    runs, messages = [], []
    result = menu()
    result['campuses'].append(dict(id='second-main', name='另一主馆', kinds=deepcopy(CAMPUSES[0]['kinds'])))
    append(runs, messages, BASE, result)
    assert workflow(runs, messages)[0] == 'library_space_failed'


@pytest.mark.parametrize('empty,partial', [(False, False), (True, False), (False, True)])
def test_real_list_reports_only_verified_spaces_without_seat_availability(empty, partial):
    runs, messages = [], []
    append(runs, messages, BASE, menu())
    append(runs, messages, dict(BASE, campus=CAMPUSES[0]['id']), listing(empty=empty, partial=partial))
    name, result = workflow(runs, messages)
    assert name == 'library_space_completed'
    assert ('列表为空' if empty else '1 个空间：研讨室101') in result['content']
    assert '没有明确的空闲座位数量' in result['content'] and '未核实指定时段是否可约' in result['content']
    assert ('尚未核实全部分页' in result['content']) == partial
    assert '可预约' not in result['content']


@pytest.mark.parametrize('change', [
    lambda r: r.update(status='error'), lambda r: r.update(site='meeting'),
    lambda r: r.update(selected_campus=CAMPUSES[1]), lambda r: r.update(date='2026-12-21'),
    lambda r: r.update(items=[dict(id='1', name='fake', campus_id=CAMPUSES[1]['id'], campus_name=CAMPUSES[1]['name'])]),
    lambda r: r.update(items=[dict(id='1', name='fake')]), lambda r: r.update(items=None),
    lambda r: r.update(page=2), lambda r: r.update(page=True), lambda r: r.update(total='1'), lambda r: r.update(total=False),
    lambda r: r.update(has_more='false'), lambda r: r.update(truncated='false'),
    lambda r: r.update(error='query failed'), lambda r: r.update(category='authentication'),
    lambda r: r.update(items=r['items']*2, total=2),
    lambda r: r.update(items=[], has_more=True),
])
def test_wrong_unverified_or_empty_partial_list_never_completes(change):
    runs, messages = [], []
    append(runs, messages, BASE, menu())
    result = listing(); change(result)
    append(runs, messages, dict(BASE, campus=CAMPUSES[0]['id']), result)
    assert workflow(runs, messages)[0] == 'library_space_failed'


@pytest.mark.parametrize('phase', [0, 1])
def test_needs_login_is_actual_site_response_not_a_guessed_authentication(phase):
    runs, messages = [], []
    if phase:
        append(runs, messages, BASE, menu())
    append(runs, messages, BASE if not phase else dict(BASE, campus=CAMPUSES[0]['id']),
           dict(status='needs_login', site='library_space', items=[]))
    name, result = workflow(runs, messages)
    assert name == 'library_space_failed' and '官网本轮返回需要登录' in result['content']


@pytest.mark.parametrize('change', [
    lambda runs, messages: runs[0].update(status='rejected'),
    lambda runs, messages: runs[0].update(call_id='old'),
    lambda runs, messages: messages[1].update(name='get_app_guide'),
    lambda runs, messages: messages[1].update(content='not-json'),
    lambda runs, messages: messages[0].update(role='tool'),
    lambda runs, messages: messages[0]['tool_calls'][0]['function'].update(name='get_app_guide'),
    lambda runs, messages: messages[0]['tool_calls'][0]['function'].update(arguments=json.dumps(dict(BASE, campus='guessed'))),
    lambda runs, messages: messages[0]['tool_calls'][0]['function'].update(arguments='invalid'),
])
def test_exact_call_receipt_pairing_and_arguments_are_required(change):
    runs, messages = [], []
    append(runs, messages, BASE, menu())
    change(runs, messages)
    assert workflow(runs, messages)[0] == 'library_space_failed'


def test_previous_scope_results_and_guide_are_not_evidence():
    runs, messages = [], [dict(role='tool', name='get_app_guide', tool_call_id='guide', content=json.dumps(menu()))]
    append(runs, messages, BASE, menu())
    assert workflow(runs, messages, read_start=1) == ('campus_facilities_query', BASE)
    assert workflow([], messages) == ('campus_facilities_query', BASE)
    assert workflow([], messages, text='解释SQL') is None


@pytest.mark.parametrize('suffix', ['2026-12-22和2026-12-23', '2026-02-30',
    '12月23日', '周三', '今天明天', '2026-12-22明天', '2026/12/23',
    '12-23', '2026-12-22和12月23日', '2027年', '2026-12-22周三'])
def test_invalid_ambiguous_or_incomplete_dates_fail_without_query(suffix):
    assert workflow(text=REQUEST+suffix)[0] == 'library_space_failed'


def test_local_date_is_shanghai_even_for_utc_or_naive_clock():
    boundary = datetime(2026, 12, 21, 17, tzinfo=timezone.utc)
    assert workflow(now=boundary) == ('campus_facilities_query', BASE)
    assert workflow(now=NOW.replace(tzinfo=None)) == ('campus_facilities_query', BASE)
    assert workflow(now=None)[0] == 'library_space_failed'
    assert workflow(text=REQUEST+'明天') == ('campus_facilities_query', dict(BASE, date='2026-12-23'))


class NoModel:
    def chat_completion(self, *args, **kwargs):
        pytest.fail('空间查询必须固定真实读取，不调用模型选择指南或推测空位')


class Campus:
    def __init__(self, *, issue=None, empty=False, partial=False):
        self.calls = []
        self.issue, self.empty, self.partial = issue, empty, partial

    def call(self, operation, args, scope):
        self.calls.append((operation, dict(args)))
        assert operation == 'facilities_query'
        assert args['action'] == 'spaces'
        assert set(args) == set(BASE) | ({'campus'} if len(self.calls) == 2 else set())
        if self.issue == 'offline':
            from sjtu_learning_assistant.campus_web import CampusWebError
            raise CampusWebError('官网页面尚未就绪', category='not_ready', retryable=False)
        if self.issue == 'login':
            return dict(status='needs_login', site='library_space', items=[])
        result = menu()
        if self.issue == 'ambiguous':
            result['campuses'].append(dict(id='other-main', name='另一主馆', kinds=deepcopy(CAMPUSES[0]['kinds'])))
        if self.issue == 'truncated':
            result['truncated'] = True
        if len(self.calls) == 1:
            return result
        campus = next(row for row in CAMPUSES if row['id'] == args['campus'])
        return listing(campus, empty=self.empty, partial=self.partial)


def real_loop(text, campus, *, allowed_tools=None, memory=None, messages=None):
    engine = create_engine('sqlite://')
    preset = PresetLoader().get('general')
    if allowed_tools is not None:
        preset = replace(preset, allowed_tools=allowed_tools)
    try:
        registry = ReadOnlyToolRegistry(engine, campus_web=campus, user_memory=memory, now_provider=lambda: NOW)
        return AgentLoop(NoModel(), registry, preset).run(
            messages or [dict(role='user', content=text)], user_text=text, max_tokens=600, temperature=0,
        )
    finally:
        engine.dispose()


@pytest.mark.parametrize('text', PHRASES)
def test_real_chat_entry_uses_exact_two_read_operations_without_model_or_course_prefetch(text):
    campus = Campus()
    result = real_loop(text, campus)
    assert result.status == 'completed'
    assert [r['tool_name'] for r in result.tool_runs] == ['campus_facilities_query']*2
    assert [op for op, _ in campus.calls] == ['facilities_query']*2
    assert campus.calls[0][1] == BASE
    index = 1 if '包玉刚' in text else 2 if '李政道' in text else 0
    assert campus.calls[1][1] == dict(BASE, campus=CAMPUSES[index]['id'])
    assert CAMPUSES[index]['name'] in result.content
    assert '没有明确的空闲座位数量' in result.content


@pytest.mark.parametrize('issue', ['offline', 'login', 'ambiguous', 'truncated'])
def test_real_chat_failure_stops_after_one_read_without_login_inference_or_write(issue):
    campus = Campus(issue=issue)
    result = real_loop(REQUEST, campus)
    assert result.status == 'failed'
    assert len(campus.calls) == 1
    assert [r['tool_name'] for r in result.tool_runs] == ['campus_facilities_query']
    if issue != 'login':
        assert '需要登录' not in result.content


def test_real_chat_missing_preset_tool_never_falls_back_to_guide():
    campus = Campus()
    result = real_loop(REQUEST, campus, allowed_tools=('get_app_guide',))
    assert result.status == 'failed'
    assert result.tool_runs == () and not campus.calls


def test_current_space_request_overrides_historical_seat_booking_and_guides():
    campus = Campus()
    messages = [dict(role='user', content='主图b200中区030给我约下今天晚上'),
                dict(role='assistant', content='等待确认座位预约。')]
    messages += [dict(role='tool', name='get_app_guide', tool_call_id='old-guide-'+str(i),
                      content='图书馆空间使用指南') for i in range(9)]
    messages.append(dict(role='user', content=REQUEST))
    before = deepcopy(messages)
    result = real_loop(REQUEST, campus, messages=messages)
    assert result.status == 'completed'
    assert [r['tool_name'] for r in result.tool_runs] == ['campus_facilities_query']*2
    assert messages == before


def test_seat_memory_cannot_change_current_space_scope(tmp_path, monkeypatch):
    from sjtu_learning_assistant.user_memory import UserMemoryStore
    memory = UserMemoryStore(tmp_path/'memory')
    # Even an over-eager preference expansion cannot retarget the original spaces request.
    monkeypatch.setattr('sjtu_learning_assistant.memory_learning.location_question',
        lambda store, question, original: question + '\n图书馆座位偏好：B200中区 LB2-M-030')
    result = real_loop(REQUEST, Campus(), memory=memory)
    assert result.status == 'completed'
    assert [r['tool_name'] for r in result.tool_runs] == ['campus_facilities_query']*2
    assert 'LB2-M-030' not in result.content
