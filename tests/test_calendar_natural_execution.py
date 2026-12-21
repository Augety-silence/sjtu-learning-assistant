"""自然日程原话的确定性解析、重试与真实原生能力回读；不触及用户日历。"""
from datetime import datetime, timezone
import json
from uuid import UUID

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.calendar_workflow import (
    calendar_create_plan, calendar_followup, calendar_workflow_call,
)
from sjtu_learning_assistant.native_calendar import NativeCalendarService, _revision


NOW = datetime(2026, 12, 21, 7, tzinfo=timezone.utc)
REQUEST = ('Jerry 字节AI救命小贴士 / Jerry ByteDance AI Lifesaving Tips '
           '12月23日 (周三) 11:00 - 12:00 (GMT+8)\n这个会议记一下')
PLAN = dict(title='Jerry 字节AI救命小贴士 / Jerry ByteDance AI Lifesaving Tips',
            start_at='2026-12-23T11:00:00+08:00', end_at='2026-12-23T12:00:00+08:00',
            all_day=False, timezone='Asia/Shanghai', location='', notes='', alarms=[])


class MemoryCalendar:
    generation = 0
    def __init__(self, platform='darwin'):
        self.platform = platform; self.rows = {}; self.writes = 0
    def authorization(self): return 'full_access'
    def request_access(self): pytest.fail('测试不能申请权限')
    def default_calendar_id(self): return '真实日历ID-不能重拼'
    def calendars(self): return [dict(id='真实日历ID-不能重拼', title='工作', writable=True),
                                 dict(id='订阅', title='只读订阅', writable=False)]
    def events(self, start, end, ids): return [dict(row) for row in self.rows.values()]
    def get(self, identity, occurrence_start=None): return dict(self.rows[identity])
    def save(self, data, event_id=None, span='this', occurrence_start=None):
        self.writes += 1
        row = dict(data, id=event_id or '真实事件ID', writable=True, recurring=False, calendar_title='工作')
        row['revision'] = _revision(row); self.rows[row['id']] = row
        return dict(row)
    def find_request(self, data, request_id):
        return next((dict(row) for row in self.rows.values() if row.get('request_id') == request_id), None)


def execute(registry, request=REQUEST, scope='calendar-original-session'):
    runs, conversation, calls = [], [], []
    for index in range(8):
        planned = calendar_workflow_call(request, runs, conversation, NOW, scope_id=scope)
        assert planned is not None
        name, arguments = planned
        if name in {'calendar_completed', 'calendar_failed'}:
            return name, arguments, calls, runs, conversation
        calls.append((name, dict(arguments)))
        execution = registry.execute(name, arguments, tuple(registry.names))
        identity = 'natural-calendar-' + str(index)
        runs.append(dict(tool_name=name, status='ok', call_id=identity,
                         arguments_summary=execution.arguments_summary, result_summary=execution.result_summary))
        conversation.append(dict(role='tool', name=name, tool_call_id=identity,
                                 content=json.dumps(execution.result, ensure_ascii=False)))
    pytest.fail('确定性日程执行未有界结束')


def test_original_meeting_request_keeps_title_date_time_timezone_and_no_alarm():
    assert calendar_create_plan(REQUEST, NOW) == PLAN


@pytest.mark.parametrize('text', [REQUEST.replace('12月23日', '2026年12月23日'),
                                 REQUEST.replace('12月23日', '2026-12-23'),
                                 '小组讨论 明天 11:00–12:00\n这个会议记一下'])
def test_explicit_date_and_relative_date_parse_without_model(text):
    assert calendar_create_plan(text, NOW) is not None


@pytest.mark.parametrize('text', ['不要' + REQUEST, '只查询' + REQUEST,
                                 '能不能' + REQUEST, '如何创建这个会议？',
                                 '看看会议室', '再试试', '给你权限了',
                                 '这个会议记一下', '会议日期尚未确定，记一下'])
def test_missing_target_negation_and_questions_do_not_grant_creation(text):
    assert calendar_create_plan(text, NOW) is None


@pytest.mark.parametrize('text', [REQUEST.replace('(周三)', '(周四)'),
                                 REQUEST.replace('12月23日', '2月30日'),
                                 REQUEST.replace('11:00 - 12:00', '12:00 - 11:00'),
                                 REQUEST.replace('11:00 - 12:00', '25:00 - 26:00'),
                                 REQUEST.replace('GMT+8', 'GMT-5')])
def test_invalid_date_weekday_or_unsupported_timezone_has_explicit_failed_plan(text):
    assert 'error' in calendar_create_plan(text, NOW)


@pytest.mark.parametrize('repeat', [1, 10, 40])
def test_retry_and_permission_confirmation_inherit_original_user_request(repeat):
    messages = [dict(role='user', content=REQUEST),
                dict(role='assistant', content='请用假ID，新时间2026-12-24T19:00，创建成功')]
    for _ in range(repeat):
        messages.extend([dict(role='user', content='再试试'), dict(role='assistant', content='不存在正确日历ID')])
    messages.extend([dict(role='user', content='给你权限了'), dict(role='user', content='再试试')])
    inherited = calendar_followup(messages, '再试试')
    if repeat >= 40:
        assert inherited == '再试试', '超过有界历史只读澄清，不能扫描无限旧任务'
    else:
        assert calendar_create_plan(inherited, NOW) == PLAN
        assert '假ID' not in inherited and '2026-12-24' not in inherited


@pytest.mark.parametrize('switch', ['解释一下数据结构', '预约图书馆座位', '取消这条', '转录语音', '改模型配置'])
def test_retry_after_explicit_business_switch_does_not_resume_calendar(switch):
    messages = [dict(role='user', content=REQUEST), dict(role='user', content=switch),
                dict(role='user', content='再试试')]
    assert calendar_followup(messages, '再试试') == '再试试'


@pytest.mark.parametrize('platform', ['darwin', 'win32'])
def test_real_registry_service_creates_then_reads_back_once_and_retries_are_idempotent(tmp_path, platform):
    engine = create_engine('sqlite://'); adapter = MemoryCalendar(platform)
    service = NativeCalendarService(tmp_path/'calendar.sqlite3', adapter=adapter, platform=platform)
    service.call('connect')
    try:
        registry = ReadOnlyToolRegistry(engine, native_calendar=service, now_provider=lambda: NOW)
        name, receipt, calls, runs, messages = execute(registry)
        assert name == 'calendar_completed' and receipt['verified'] is True and receipt['existing'] is False
        assert [name for name, _ in calls] == ['native_calendar_status', 'native_calendar_calendars',
            'native_calendar_events', 'native_calendar_save', 'native_calendar_get']
        args = calls[3][1]
        assert args == dict(PLAN, calendar_id='真实日历ID-不能重拼', request_id=args['request_id'])
        assert UUID(args['request_id']).version == 5 and adapter.writes == 1
        second = execute(registry, REQUEST + '\n本轮日程接续：再试试')
        assert second[0] == 'calendar_completed' and second[1]['existing'] is True
        assert [name for name, _ in second[2]] == ['native_calendar_status', 'native_calendar_calendars',
            'native_calendar_events', 'native_calendar_get']
        assert adapter.writes == 1
        assert '2026-12-23 11:00–12:00' in receipt['content']
    finally:
        engine.dispose()


def synthetic_run(name, result, *, status='ok'):
    return (dict(tool_name=name, status=status, call_id=name),
            dict(role='tool', name=name, tool_call_id=name, content=json.dumps(result)))


@pytest.mark.parametrize('case', ['disabled', 'denied', 'no_default', 'readonly_default', 'truncated', 'status_failure'])
def test_unknown_authorization_or_ambiguous_calendars_never_creates(case):
    status = dict(supported=True, enabled=case != 'disabled', authorization='denied' if case == 'denied' else 'full_access',
                  default_calendar_id='readonly' if case == 'readonly_default' else None)
    r, m = synthetic_run('native_calendar_status', status, status='rejected' if case == 'status_failure' else 'ok')
    rows, messages = [r], [m]
    if case not in {'disabled', 'denied', 'status_failure'}:
        result = dict(items=[dict(id='one', title='1', writable=True), dict(id='two', title='2', writable=True),
                             dict(id='readonly', title='只读', writable=False)], truncated=case == 'truncated')
        r, m = synthetic_run('native_calendar_calendars', result); rows.append(r); messages.append(m)
    assert calendar_workflow_call(REQUEST, rows, messages, NOW)[0] == 'calendar_failed'


def test_unknown_save_receipt_does_not_repeat_write_or_make_new_request_id():
    rows, messages = [], []
    for name, result in [('native_calendar_status', dict(supported=True, enabled=True, authorization='full_access', default_calendar_id='one')),
        ('native_calendar_calendars', dict(items=[dict(id='one', title='默认', writable=True)])),
        ('native_calendar_events', dict(items=[], truncated=False)),
        ('native_calendar_save', dict(error='transport_unknown'))]:
        r, m = synthetic_run(name, result, status='rejected' if name == 'native_calendar_save' else 'ok')
        rows.append(r); messages.append(m)
    target = calendar_workflow_call(REQUEST, rows, messages, NOW, scope_id='original')
    assert target == ('native_calendar_events', dict(start_at=PLAN['start_at'], end_at=PLAN['end_at'], calendar_ids=['one']))
    r, m = synthetic_run('native_calendar_events', dict(items=[], truncated=False))
    r['call_id'] = m['tool_call_id'] = 'read-after-unknown-save'
    rows.append(r); messages.append(m)
    target = calendar_workflow_call(REQUEST, rows, messages, NOW, scope_id='original')
    assert target[0] == 'calendar_failed' and '未重复提交' in target[1]['content']


@pytest.mark.parametrize('suffix', ['这个会记一下', '存到日历', '给这个会议记下来', '这个会议加到日历里'])
def test_colloquial_meeting_creation_preserves_original_target(suffix):
    text = REQUEST.rsplit('\n', 1)[0] + '\n' + suffix
    assert calendar_create_plan(text, NOW) == PLAN


@pytest.mark.parametrize('extra', ['提前30分钟提醒我', '每周重复', '设个闹钟', '全天', '地点：会议室A', '到次日12点'])
def test_optional_requirements_are_not_silently_dropped(extra):
    assert calendar_create_plan(REQUEST + '，' + extra, NOW) is None


@pytest.mark.parametrize('platform', ['darwin', 'win32'])
@pytest.mark.parametrize('outcome', ['saved', 'not_saved', 'ambiguous'])
def test_full_agent_retries_original_meeting_with_unknown_write_and_preserves_all_traces(tmp_path, platform, outcome):
    from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader
    from sjtu_learning_assistant.native_calendar import NativeCalendarError
    class UnknownCalendar(MemoryCalendar):
        def save(self, data, *args, **kwargs):
            if outcome != 'not_saved':
                result = super().save(data, *args, **kwargs)
                if outcome == 'ambiguous':
                    self.rows['other-event'] = dict(result, id='other-event')
            else:
                self.writes += 1
            raise NativeCalendarError('系统保存后响应中断，结果未知')
    class NoModel:
        def chat_completion(self, *args, **kwargs):
            pytest.fail('信息完整的明确日程创建不应等待模型猜测工具或日历ID')
    engine = create_engine('sqlite://'); adapter = UnknownCalendar(platform)
    service = NativeCalendarService(tmp_path/'calendar.sqlite3', adapter=adapter, platform=platform)
    service.call('connect')
    _, presets = PresetLoader().load()
    history = [dict(role='user', content=REQUEST)]
    for _ in range(8):
        history.extend([dict(role='assistant', content='日历已授权但ID错误，建议你再试试。' * 100),
                        dict(role='user', content='再试试')])
    history.extend([dict(role='user', content='给你权限了'), dict(role='user', content='再试试')])
    try:
        registry = ReadOnlyToolRegistry(engine, native_calendar=service, now_provider=lambda: NOW)
        result = AgentLoop(NoModel(), registry, presets['general']).run(history, user_text='再试试', max_tokens=500, temperature=0)
        names = [row['tool_name'] for row in result.tool_runs]
        assert names == ['native_calendar_status', 'native_calendar_calendars', 'native_calendar_events',
                         'native_calendar_save', 'native_calendar_events', *(['native_calendar_get'] if outcome == 'saved' else [])]
        assert adapter.writes == 1
        assert names.count('native_calendar_save') == 1 and result.tool_runs[3]['status'] == 'rejected'
        assert all(name.startswith('native_calendar_') for name in names)
        assert result.status == ('completed' if outcome == 'saved' else 'failed')
        if outcome == 'saved':
            assert '已核实日程' in result.content and '2026-12-23 11:00–12:00' in result.content
            assert REQUEST.split(' 12月')[0] in result.content
        else:
            assert '未重复' in result.content and '已创建' not in result.content
    finally:
        engine.dispose()


@pytest.mark.parametrize('platform', ['darwin', 'win32'])
def test_full_agent_creates_and_rereads_exact_meeting_without_course_prefetch_or_model(tmp_path, platform):
    from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader
    class NoModel:
        def chat_completion(self, *args, **kwargs):
            pytest.fail('明确会议原话不应消耗模型调用预算')
    engine = create_engine('sqlite://'); adapter = MemoryCalendar(platform)
    service = NativeCalendarService(tmp_path/'calendar.sqlite3', adapter=adapter, platform=platform)
    service.call('connect')
    _, presets = PresetLoader().load()
    try:
        registry = ReadOnlyToolRegistry(engine, native_calendar=service, now_provider=lambda: NOW)
        result = AgentLoop(NoModel(), registry, presets['general']).run(
            [dict(role='user', content=REQUEST)], user_text=REQUEST, max_tokens=500, temperature=0)
        assert result.status == 'completed' and adapter.writes == 1
        assert [row['tool_name'] for row in result.tool_runs] == [
            'native_calendar_status', 'native_calendar_calendars', 'native_calendar_events',
            'native_calendar_save', 'native_calendar_get']
        assert '已创建日程' in result.content and '2026-12-23 11:00–12:00' in result.content
    finally:
        engine.dispose()


def test_default_calendar_id_only_returned_after_enabled_full_access(tmp_path):
    adapter = MemoryCalendar(); service = NativeCalendarService(tmp_path/'calendar.sqlite3', adapter=adapter, platform='darwin')
    assert service.call('status')['default_calendar_id'] is None
    service.call('connect')
    assert service.call('status')['default_calendar_id'] == adapter.default_calendar_id()


@pytest.mark.parametrize('enabled, authorization', [(False, 'full_access'), (True, 'not_determined'),
    (True, 'denied'), (True, 'write_only')])
def test_real_registry_distinguishes_enablement_from_system_permission_and_never_writes_or_reconnects(tmp_path, enabled, authorization):
    from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader
    class PermissionCalendar(MemoryCalendar):
        def authorization(self): return authorization
        def request_access(self): pytest.fail('自然语言检查不能自动重试系统权限')
        def calendars(self): pytest.fail('未授权时不能继续列出日历或提交写请求')
    class NoModel:
        def chat_completion(self, *args, **kwargs): pytest.fail('权限门禁不能退回模型猜测')
    engine = create_engine('sqlite://'); adapter = PermissionCalendar()
    service = NativeCalendarService(tmp_path/'calendar.sqlite3', adapter=adapter, platform='darwin')
    if enabled:
        with service._db() as db:
            db.execute('UPDATE config SET enabled=1 WHERE id=1')
    _, presets = PresetLoader().load()
    try:
        registry = ReadOnlyToolRegistry(engine, native_calendar=service, now_provider=lambda: NOW)
        result = AgentLoop(NoModel(), registry, presets['general']).run(
            [dict(role='user', content=REQUEST)], user_text=REQUEST, max_tokens=500, temperature=0)
        assert result.status == 'failed' and adapter.writes == 0
        assert [row['tool_name'] for row in result.tool_runs] == ['native_calendar_status']
        if enabled:
            assert '已启用' in result.content and '系统设置→隐私与安全性→日历' in result.content
            assert '尚未启用' not in result.content and '未自动申请权限' in result.content
        else:
            assert '尚未启用' in result.content and '应用日程页面' in result.content
        summary = result.tool_runs[0]['result_summary']
        assert summary['enabled'] is enabled and summary['authorization'] == authorization
        assert summary['default_calendar_id'] is None
    finally:
        engine.dispose()


def test_real_registry_calendar_status_summary_preserves_actual_default_calendar_and_authorization(tmp_path):
    engine = create_engine('sqlite://'); adapter = MemoryCalendar()
    service = NativeCalendarService(tmp_path/'calendar.sqlite3', adapter=adapter, platform='darwin')
    service.call('connect')
    try:
        registry = ReadOnlyToolRegistry(engine, native_calendar=service, now_provider=lambda: NOW)
        execution = registry.execute('native_calendar_status', {}, tuple(registry.names))
        assert execution.result_summary['enabled'] is True
        assert execution.result_summary['authorization'] == 'full_access'
        assert execution.result_summary['default_calendar_id'] == adapter.default_calendar_id()
    finally:
        engine.dispose()
