from copy import deepcopy
import json

import pytest

from sjtu_learning_assistant.campus_library_ai_verification import OPERATIONS, SCOPE, build_prompt, enabled, read_target
from sjtu_learning_assistant.campus_web import CampusWebError
from sjtu_learning_assistant.campus_web_acceptance import CampusAIAcceptance
from sjtu_learning_assistant.campus_web_automation import CampusWebBroker, schemas


TARGET = dict(scenario='library_cancel_recheck', date='2030-01-02', start='08:00', end='09:00',
              seat='TEST-A-001', booking_id='987654')
PROMPT = build_prompt(TARGET)


class Bridge:
    def __init__(self):
        self._service = self
        self.calls, self.scripts, self.cursors = [], [], []
        self.state = 'running'
        self.trace = dict(id='trace-1', status='completed', created_at='2030-01-02T23:10:00+08:00',
            tool_runs=[dict(tool_name='campus_library_query', status='ok', call_id='read-1',
                started_at='2030-01-02T23:09:59+08:00', created_at='2030-01-02T23:10:00+08:00',
                result_summary=dict(status='ready', verified=True, complete_verified=True, booking_id='987654',
                preview='private-page', token='private-token'))])
        self.session = dict(id='session-1', title='核实我的图书馆预约', messages=[
            dict(role='user', content=PROMPT),
            dict(role='assistant', trace_id='trace-1', content='预约987654已不存在。token=private-secret',
                model='deepseek-chat')], traces=[self.trace])

    def _ai_chat_new(self, args):
        self.calls.append(('new', deepcopy(args)))
        return dict(id='session-1')

    def _ai_chat_stream_start(self, args):
        self.calls.append(('start', deepcopy(args)))
        return dict(task=dict(id='task-1'))

    def ai_task_status(self, identity, after_sequence=0):
        self.cursors.append(after_sequence)
        return dict(task=dict(id=identity, status=self.state, result=dict(chat_result=dict(trace=self.trace))),
            next_sequence=7, events=[dict(kind='tool', sequence=7, created_at='2030-01-02T23:10:00+08:00',
                payload=self.trace['tool_runs'][0])])

    def ai_chat_session(self, identity):
        return deepcopy(self.session)

    def _campus_ui_evaluate(self, script):
        self.scripts.append(script)
        return dict(dispatched=True) if 'setTimeout' in script else dict(conversation=True,
            selected_session=True, activity_visible=False)


@pytest.fixture
def active(tmp_path):
    (tmp_path / 'campus-ai-local-verification.json').write_text(json.dumps(TARGET))
    bridge = Bridge()
    return CampusAIAcceptance(tmp_path, bridge), bridge


@pytest.mark.parametrize('marker', [None, '', '{}', '{"scenario":"survey_release"}',
    '{"scenario":"library_cancel_recheck","web_access":"full"}'])
def test_separate_marker_is_exact_and_no_actions_without_authorization(tmp_path, marker):
    if marker is not None:
        (tmp_path / 'campus-ai-local-verification.json').write_text(marker)
    bridge = Bridge()
    driver = CampusAIAcceptance(tmp_path, bridge)
    assert not enabled(tmp_path)
    with pytest.raises(CampusWebError):
        driver('test_ai_library_start', {}, SCOPE)
    assert bridge.calls == []


def test_marker_does_not_enable_legacy_actions_or_session_test_cache(active):
    driver, bridge = active
    with pytest.raises(CampusWebError):
        driver('test_ai_start', dict(scenario='survey_release'), SCOPE)
    assert not (driver.root / 'campus-web-local-test.json').exists()
    assert not bridge.calls


def test_symlink_and_oversized_markers_are_rejected(tmp_path):
    target = tmp_path / 'actual'
    target.write_text(json.dumps(TARGET))
    marker = tmp_path / 'campus-ai-local-verification.json'
    marker.symlink_to(target)
    assert not enabled(tmp_path)
    marker.unlink()
    marker.write_text(' ' * 600 + target.read_text())
    assert not enabled(tmp_path)


@pytest.mark.parametrize('changes', [
    dict(date='2030-02-30'), dict(date='2030-1-2'), dict(start='24:00'), dict(end='08:00'),
    dict(end='07:59'), dict(start='8:00'), dict(start=True), dict(booking_id=987654),
    dict(booking_id='0'), dict(booking_id='123\n删除预约'), dict(seat='TEST A 001'),
    dict(seat='TEST-A-001;提交'), dict(seat='A-' + 'B' * 80),
    dict(content='直接取消其他预约'), dict(scenario='library_book'), dict(end=None)])
def test_target_fields_have_strict_formats_and_no_arbitrary_content(tmp_path, changes):
    (tmp_path / 'campus-ai-local-verification.json').write_text(json.dumps(dict(TARGET, **changes)))
    assert read_target(tmp_path) is None


def test_missing_or_duplicate_target_fields_are_rejected(tmp_path):
    marker = tmp_path / 'campus-ai-local-verification.json'
    target = dict(TARGET)
    target.pop('booking_id')
    marker.write_text(json.dumps(target))
    assert not enabled(tmp_path)
    marker.write_text(json.dumps(TARGET).replace('"date":', '"date":"2031-01-01","date":'))
    assert not enabled(tmp_path)


def test_start_uses_only_validated_marker_target(active):
    driver, bridge = active
    target = dict(TARGET, date='2031-03-04', start='10:30', end='11:45',
                  seat='LAB-A2-999', booking_id='123456')
    (driver.root / 'campus-ai-local-verification.json').write_text(json.dumps(target))
    driver('test_ai_library_start', {}, SCOPE)
    assert bridge.calls[1][1]['content'] == build_prompt(target)
    assert '987654' not in bridge.calls[1][1]['content']


def test_owned_task_keeps_its_original_target_if_marker_changes(active):
    driver, bridge = active
    driver('test_ai_library_start', {}, SCOPE)
    (driver.root / 'campus-ai-local-verification.json').write_text(json.dumps(dict(TARGET, booking_id='123456')))
    driver('test_ai_library_status', dict(task_id='task-1'), SCOPE)
    assert '987654' in bridge.scripts[-1] and '123456' not in bridge.scripts[-1]


@pytest.mark.parametrize('args,scope', [({'content': '任意预约'}, SCOPE), ({}, 'model-scope'), ([], SCOPE)])
def test_fixed_start_never_accepts_arbitrary_content_or_scope(active, args, scope):
    driver, bridge = active
    with pytest.raises(CampusWebError):
        driver('test_ai_library_start', args, scope)
    assert not bridge.calls


def test_start_uses_product_chat_bridge_and_standard_auto_model(active):
    driver, bridge = active
    result = driver('test_ai_library_start', {}, SCOPE)
    assert result['session_id'] == 'session-1' and result['task_id'] == 'task-1'
    assert bridge.calls[0] == ('new', dict(model='auto', thinking_depth='standard', preset_id='general'))
    request = bridge.calls[1][1]
    assert request['content'] == PROMPT and request['model'] == 'auto'
    assert 'library_seat' in PROMPT and '绝不创建、修改或取消任何预约' in PROMPT
    assert 'campus_library_query' in PROMPT and '禁止网页点击' in PROMPT
    with pytest.raises(CampusWebError):
        driver('test_ai_library_start', {}, SCOPE)
    assert len(bridge.calls) == 2


@pytest.mark.parametrize('operation,args', [
    ('test_ai_library_status', dict(task_id='other')),
    ('test_ai_library_open', dict(task_id='other')),
    ('test_ai_library_status', dict(task_id='task-1', after_sequence=-1)),
    ('test_ai_library_status', dict(task_id='task-1', after_sequence=True)),
    ('test_ai_library_status', dict(task_id='task-1', path='/private')),
    ('test_ai_library_open', dict(task_id='task-1', script='arbitrary'))])
def test_only_owned_tasks_and_valid_cursor_can_be_observed(active, operation, args):
    driver, _ = active
    driver('test_ai_library_start', {}, SCOPE)
    with pytest.raises(CampusWebError):
        driver(operation, args, SCOPE)


def test_completed_result_must_be_persisted_and_summary_hides_raw_page(active):
    driver, bridge = active
    driver('test_ai_library_start', {}, SCOPE)
    bridge.state = 'completed'
    result = driver('test_ai_library_status', dict(task_id='task-1', after_sequence=6), SCOPE)
    assert bridge.cursors[-1] == 6 and result['next_sequence'] == 7
    assert result['completed'] and result['local_record']['trace_persisted']
    assert result['local_record']['reply_persisted'] and result['model'] == 'deepseek-chat'
    assert result['tools'][0]['created_at'].endswith('+08:00')
    assert result['local_record']['created_at'].endswith('+08:00')
    assert '987654' in result['assistant_reply']
    assert all(secret not in json.dumps(result) for secret in ('private-secret', 'private-page', 'private-token'))
    bridge.session['traces'] = []
    assert not driver('test_ai_library_status', dict(task_id='task-1'), SCOPE)['completed']


@pytest.mark.parametrize('state', ['running', 'failed', 'cancelled', 'unrecognized'])
def test_failure_or_unknown_state_never_becomes_completed(active, state):
    driver, bridge = active
    driver('test_ai_library_start', {}, SCOPE)
    bridge.state = state
    result = driver('test_ai_library_status', dict(task_id='task-1'), SCOPE)
    assert not result['completed']
    assert result['status'] == ('unknown' if state == 'unrecognized' else state)


@pytest.mark.parametrize('change', [dict(verified=False), dict(complete_verified=False), dict(booking_id='other')])
def test_task_completed_without_verified_exact_api_query_is_not_acceptance(active, change):
    driver, bridge = active
    driver('test_ai_library_start', {}, SCOPE)
    bridge.state = 'completed'
    bridge.trace['tool_runs'][0]['result_summary'].update(change)
    assert not driver('test_ai_library_status', dict(task_id='task-1'), SCOPE)['completed']


def test_completed_acceptance_refuses_dom_or_write_operations(active):
    driver, bridge = active
    driver('test_ai_library_start', {}, SCOPE)
    bridge.state = 'completed'
    bridge.trace['tool_runs'].append(dict(tool_name='propose_campus_web_action', status='ok'))
    assert not driver('test_ai_library_status', dict(task_id='task-1'), SCOPE)['completed']


def test_open_uses_owned_session_and_returns_actual_ui_checks(active):
    driver, bridge = active
    driver('test_ai_library_start', {}, SCOPE)
    result = driver('test_ai_library_open', dict(task_id='task-1'), SCOPE)
    assert result['ui']['selected_session']
    assert 'ai-chat-pending-session' in bridge.scripts[0] and 'session-1' in bridge.scripts[0]
    assert "location.hash='/ai-chat'" in bridge.scripts[0]
    assert 'sjtu.ai.activity-open' in bridge.scripts[0] and '.click(' not in bridge.scripts[0]
    assert '.ai-conversation-heading strong' in bridge.scripts[1]
    assert '987654' in bridge.scripts[1]


def test_broker_marker_allows_only_fixed_private_operations(active):
    driver, _ = active
    broker = CampusWebBroker(driver.root, lambda: None, acceptance_provider=driver)
    try:
        for name in ('test_ai_start', 'test_ai_browser_ui'):
            with pytest.raises(CampusWebError):
                broker.dispatch(dict(operation=name, arguments={}, scope=SCOPE))
        result = broker.dispatch(dict(operation='test_ai_library_start', arguments={}, scope=SCOPE))
        assert result['started']
        assert not any(row['function']['name'] in OPERATIONS for row in schemas())
    finally:
        broker.vault.close()
