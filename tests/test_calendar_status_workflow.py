"""本人日历状态的自然语言读取，不能由指南或历史回执替代。"""
from copy import deepcopy
import json

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.calendar_workflow import (
    calendar_status_requested, calendar_status_workflow_call,
)
from sjtu_learning_assistant.native_calendar import NativeCalendarService


REQUEST = '看下日历有木有真的给权限啊，只查状态，别建别删'
PHRASES = [REQUEST, '看看我的日历连接好了没', '日历连上没', '我给日历授权了没',
           '个人日程现在能用不', '我的日历权限是否已经授予？', '查询本应用当前日历授权状态',
           '日程现在可用吗？', '日历有没完整访问权限啊', '检查日历是否启用了']


class StatusCalendar:
    generation = 0

    def __init__(self, authorization):
        self.permission = authorization
        self.authorization_reads = 0

    def authorization(self):
        self.authorization_reads += 1
        return self.permission

    def default_calendar_id(self):
        return '真实默认日历'

    def request_access(self):
        pytest.fail('状态查询不得重新请求权限')

    def calendars(self):
        pytest.fail('只查状态不得列出私人日历')

    def events(self, *args):
        pytest.fail('只查状态不得读取事件')

    def save(self, *args):
        pytest.fail('只查状态不得写入事件')

    def delete(self, *args):
        pytest.fail('只查状态不得删除事件')


class OldGuideModel:
    def chat_completion(self, *args, **kwargs):
        pytest.fail('不得继续原9次指南的模型序列来猜当前日历权限')


@pytest.mark.parametrize('text', PHRASES)
@pytest.mark.parametrize('platform', ['darwin', 'win32'])
@pytest.mark.parametrize('authorization', ['full_access', 'denied', 'not_determined', 'restricted', 'write_only'])
@pytest.mark.parametrize('enabled', [True, False])
def test_real_loop_reads_actual_status_once_without_model_guide_or_writes(
    tmp_path, text, platform, authorization, enabled,
):
    adapter = StatusCalendar(authorization)
    service = NativeCalendarService(tmp_path/'calendar.sqlite3', adapter=adapter, platform=platform)
    with service._db() as db:
        db.execute('UPDATE config SET enabled=? WHERE id=1', (int(enabled),))
    engine = create_engine('sqlite://')
    messages = [dict(role='assistant', content='旧回复：日历已授权，旧ID错误，请再试。')]
    messages += [dict(role='tool', name='get_app_guide', tool_call_id='old-guide-'+str(i),
                      content='指南不是本轮状态') for i in range(9)]
    messages.append(dict(role='user', content=text))
    before = deepcopy(messages)
    try:
        registry = ReadOnlyToolRegistry(engine, native_calendar=service)
        result = AgentLoop(OldGuideModel(), registry, PresetLoader().get('general')).run(
            messages, user_text=text, max_tokens=400, temperature=0,
        )
        assert result.status == 'completed'
        assert [r['tool_name'] for r in result.tool_runs] == ['native_calendar_status']
        assert result.tool_runs[0]['status'] == 'ok'
        assert adapter.authorization_reads == 1
        assert ('已启用' if enabled else '尚未启用') in result.content
        assert ('读写授权已核实' if authorization == 'full_access' else
                '尚未获得' if platform == 'darwin' else '尚未取得') in result.content
        assert '未申请权限或修改日程' in result.content
        assert messages == before
    finally:
        engine.dispose()


@pytest.mark.parametrize('text', [
    '日历权限是什么意思', '什么是日历完整访问', '如何授权日历', '日历怎么用？',
    '课件里的日历权限状态解释下', '看看日历授权指南', '课程中的日历授权了没',
    'calendar.pptx.md里面日历权限是否授权', '示例：看下日历有木有权限',
    '这句话“我的日历授权了没”怎么翻译',
    '请帮我连接日历', '帮我立即授权日历', '我想给日历授权', '给你日历权限了再试试',
    '我给你日历授权了', '先查日历权限然后创建会议',
    '查下日历权限，删除那个日程', '给你权限了', '再试试', '我授权了没',
    '主馆空间空位看看', 'SQL数据查询.pptx.md里SELECT是啥',
])
def test_guidance_material_write_followup_and_other_business_do_not_trigger(text):
    assert not calendar_status_requested(text)
    assert calendar_status_workflow_call(text, [], []) is None


@pytest.mark.parametrize('payload', [None, {}, {'supported': 'true'},
    {'supported': True, 'enabled': 'true', 'full_access_granted': True},
    {'supported': True, 'enabled': True},
    {'supported': True, 'enabled': True, 'full_access_granted': 'true'},
    {'supported': True, 'enabled': True, 'authorization': 'full_access'},
])
def test_unknown_or_non_boolean_status_is_not_verified(payload):
    runs = [dict(tool_name='native_calendar_status', status='ok', call_id='current')]
    conversation = [dict(role='tool', name='native_calendar_status', tool_call_id='current',
                         content=json.dumps(payload))]
    name, result = calendar_status_workflow_call(REQUEST, runs, conversation)
    assert name == 'calendar_status_failed'
    assert '未核实' in result['content']


def test_failed_provider_and_previous_scope_status_are_not_reused():
    runs = [dict(tool_name='native_calendar_status', status='rejected', call_id='old')]
    conversation = [dict(role='tool', name='native_calendar_status', tool_call_id='old',
                         content=json.dumps(dict(supported=True, enabled=True, full_access_granted=True)))]
    assert calendar_status_workflow_call(REQUEST, runs, conversation)[0] == 'calendar_status_failed'
    assert calendar_status_workflow_call(REQUEST, runs, conversation, read_start=1) == ('native_calendar_status', {})


def test_guide_and_tool_content_never_trigger_current_question():
    assert calendar_status_workflow_call('解释SELECT', [], [dict(role='tool', content=REQUEST)]) is None


def test_missing_allowed_status_tool_fails_without_model_or_guide():
    from dataclasses import replace
    engine = create_engine('sqlite://')
    preset = replace(PresetLoader().get('general'), allowed_tools=('get_app_guide',))
    try:
        result = AgentLoop(OldGuideModel(), ReadOnlyToolRegistry(engine), preset).run(
            [dict(role='user', content=REQUEST)], user_text=REQUEST, max_tokens=400, temperature=0,
        )
        assert result.status == 'failed'
        assert not result.tool_runs
    finally:
        engine.dispose()


@pytest.mark.parametrize('authorization', ['unknown', None, '', 'true', True, 3])
@pytest.mark.parametrize('platform', ['darwin', 'win32'])
def test_real_registry_unknown_provider_is_not_false_authorization(tmp_path, authorization, platform):
    from sjtu_learning_assistant.sensitive_config import SensitiveConfigVault
    adapter = StatusCalendar(authorization)
    service = NativeCalendarService(tmp_path/'calendar.sqlite3', adapter=adapter, platform=platform)
    with service._db() as db:
        db.execute('UPDATE config SET enabled=1 WHERE id=1')
    vault = SensitiveConfigVault()
    engine = create_engine('sqlite://')
    try:
        registry = ReadOnlyToolRegistry(engine, native_calendar=service, config_vault=vault,
            sanitizer=lambda value: vault.safe('calendar-status-test', value, trusted=True))
        status = registry.execute('native_calendar_status', {}, ('native_calendar_status',)).result
        assert status['full_access_granted'] is None
        result = AgentLoop(OldGuideModel(), registry, PresetLoader().get('general')).run(
            [dict(role='user', content=REQUEST)], user_text=REQUEST, max_tokens=400, temperature=0,
        )
        assert result.status == 'failed' and '未核实' in result.content
        assert [r['tool_name'] for r in result.tool_runs] == ['native_calendar_status']
    finally:
        engine.dispose()


@pytest.mark.parametrize('text', ['确认下日历权限', '确认下权限', '只查状态，别建别删',
                                '只查状态不能创建', '确认下权限，不得创建', REQUEST])
def test_current_status_does_not_resume_pending_original_creation(tmp_path, text):
    from test_calendar_natural_execution import REQUEST as CREATE_REQUEST
    adapter = StatusCalendar('full_access')
    service = NativeCalendarService(tmp_path/'calendar.sqlite3', adapter=adapter, platform='darwin')
    engine = create_engine('sqlite://')
    try:
        messages = [dict(role='user', content=CREATE_REQUEST),
                    dict(role='assistant', content='等待你给权限确认，随后创建。'),
                    dict(role='user', content=text)]
        result = AgentLoop(OldGuideModel(), ReadOnlyToolRegistry(engine, native_calendar=service),
            PresetLoader().get('general')).run(messages, user_text=text, max_tokens=400, temperature=0)
        assert result.status == 'completed'
        assert [row['tool_name'] for row in result.tool_runs] == ['native_calendar_status']
    finally:
        engine.dispose()


@pytest.mark.parametrize('switch', ['解释数据结构', '预约图书馆座位', '取消这条', '转录语音', '改模型配置'])
def test_generic_status_followup_does_not_cross_business_switch(switch):
    from test_calendar_natural_execution import REQUEST as CREATE_REQUEST
    from sjtu_learning_assistant.agent_runtime.calendar_workflow import calendar_followup
    messages = [dict(role='user', content=CREATE_REQUEST), dict(role='user', content=switch)]
    assert calendar_followup(messages, '确认下权限') == '确认下权限'


@pytest.mark.parametrize('role', ['assistant', 'tool'])
def test_generic_status_does_not_inherit_calendar_from_non_user_messages(role):
    from test_calendar_natural_execution import REQUEST as CREATE_REQUEST
    from sjtu_learning_assistant.agent_runtime.calendar_workflow import calendar_followup
    assert calendar_followup([dict(role=role, content=CREATE_REQUEST)], '确认下权限') == '确认下权限'


def test_explicit_permission_retry_preserves_original_calendar_creation(tmp_path):
    from test_calendar_natural_execution import REQUEST as CREATE_REQUEST, MemoryCalendar
    adapter = MemoryCalendar()
    service = NativeCalendarService(tmp_path/'calendar.sqlite3', adapter=adapter, platform='darwin')
    service.call('connect')
    engine = create_engine('sqlite://')
    text = '权限给了再试试那个会议'
    try:
        messages = [dict(role='user', content=CREATE_REQUEST),
                    dict(role='assistant', content='旧错误回复：用猜测的日历ID再试。'),
                    dict(role='user', content=text)]
        registry = ReadOnlyToolRegistry(engine, native_calendar=service,
            now_provider=lambda: __import__('datetime').datetime(2026, 12, 21, 7, tzinfo=__import__('datetime').timezone.utc))
        result = AgentLoop(OldGuideModel(), registry, PresetLoader().get('general')).run(
            messages, user_text=text, max_tokens=400, temperature=0)
        assert result.status == 'completed'
        assert [row['tool_name'] for row in result.tool_runs] == ['native_calendar_status',
            'native_calendar_calendars', 'native_calendar_events', 'native_calendar_save', 'native_calendar_get']
        assert adapter.writes == 1
    finally:
        engine.dispose()
