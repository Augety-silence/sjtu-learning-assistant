"""应用负责 UUID 与唯一可写日历，使用隔离适配器，不触及个人日历。"""
import json
from uuid import UUID

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, AgentPreset, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.calendar_workflow import calendar_write_arguments, calendar_workflow_call
from sjtu_learning_assistant.native_calendar import NativeCalendarService
from test_calendar_natural_execution import MemoryCalendar, NOW, REQUEST, PLAN, synthetic_run


@pytest.mark.parametrize('request_id', [None, '', 'test-calendar-event', 'not-a-uuid', 7])
@pytest.mark.parametrize('name', ['native_calendar_save', 'native_calendar_delete'])
def test_application_generates_stable_uuid_without_changing_command(request_id, name):
    arguments = dict(PLAN, calendar_id='真实日历', request_id=request_id)
    first = calendar_write_arguments(name, arguments, 'current-user')
    second = calendar_write_arguments(name, dict(arguments, request_id='another-invalid-id'), 'current-user')
    assert UUID(first['request_id']).version == 5
    assert first == second
    assert {key: value for key, value in first.items() if key != 'request_id'} == {
        key: value for key, value in arguments.items() if key != 'request_id'}
    assert first != calendar_write_arguments(name, dict(arguments, title='不同会议'), 'current-user')
    assert first != calendar_write_arguments(name, arguments, 'another-user')
    assert arguments['request_id'] == request_id


def test_valid_uuid_is_preserved_and_non_calendar_arguments_unchanged():
    arguments = dict(request_id='50470ebe-d4cc-43f5-a718-f4b15a7aa0ee')
    assert calendar_write_arguments('native_calendar_save', arguments) == arguments
    assert calendar_write_arguments('list_courses', arguments) is arguments


@pytest.mark.parametrize('default_id', ['readonly', 'removed', None])
def test_unique_current_writable_calendar_survives_readonly_or_removed_default(default_id):
    rows, messages = [], []
    for name, result in [
        ('native_calendar_status', dict(supported=True, enabled=True, authorization='full_access',
                                       default_calendar_id=default_id)),
        ('native_calendar_calendars', dict(items=[dict(id='readonly', title='订阅', writable=False),
            dict(id='personal', title='个人', writable=True)])),
    ]:
        row, message = synthetic_run(name, result)
        rows.append(row); messages.append(message)
    assert calendar_workflow_call(REQUEST, rows, messages, NOW) == (
        'native_calendar_events', dict(start_at=PLAN['start_at'], end_at=PLAN['end_at'], calendar_ids=['personal']))


@pytest.mark.parametrize('platform', ['darwin', 'win32'])
def test_model_optional_meeting_gets_application_uuid_and_is_written_once(tmp_path, platform):
    adapter = MemoryCalendar(platform)
    service = NativeCalendarService(tmp_path/'calendar.sqlite3', adapter=adapter, platform=platform)
    service.call('connect')
    engine = create_engine('sqlite://')
    registry = ReadOnlyToolRegistry(engine, native_calendar=service, now_provider=lambda: NOW)
    selected = ('native_calendar_calendars', 'native_calendar_save', 'native_calendar_get')

    class Client:
        calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            if self.calls == 1:
                name, arguments = 'native_calendar_calendars', {}
            elif self.calls == 2:
                name, arguments = 'native_calendar_save', dict(PLAN,
                    location='教学楼', calendar_id=adapter.default_calendar_id(), request_id='calendar-test-invalid')
            elif self.calls == 3:
                name, arguments = 'native_calendar_get', dict(id='真实事件ID')
            else:
                return dict(content='已保存并回读测试日程。')
            return dict(tool_calls=[dict(id=f'calendar-{self.calls}', type='function',
                function=dict(name=name, arguments=json.dumps(arguments, ensure_ascii=False)))])

    try:
        client = Client()
        question = REQUEST + '\n地点：教学楼'
        result = AgentLoop(client, registry, AgentPreset('test', '测试', '', selected, '')).run(
            [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
        assert result.status == 'completed' and adapter.writes == 1
        assert [row['tool_name'] for row in result.tool_runs] == list(selected)
        assert all(row['status'] == 'ok' for row in result.tool_runs)
        assert UUID(adapter.rows['真实事件ID']['request_id']).version == 5
        assert adapter.rows['真实事件ID']['calendar_id'] == adapter.default_calendar_id()
        assert adapter.rows['真实事件ID']['location'] == '教学楼'
    finally:
        engine.dispose()
