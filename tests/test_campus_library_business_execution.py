"""固定用户目标的产品 AI 入口、业务边界和持久去重。"""
import json
from copy import deepcopy

import pytest

from sjtu_learning_assistant.campus_library_business_execution import (
    MARKER, SCOPE, CampusLibraryBusinessExecution, build_prompt, guard, read_target, record_result, register,
)
from sjtu_learning_assistant.campus_web import CampusWebError


TARGET = dict(scenario='library_today_reserve', date='2030-01-02', start='10:00', end='10:30')
ARGS = dict(date=TARGET['date'], start_time='10:00', end_time='10:30', seat='TEST-A-001')


def setup_reads(root, scope):
    record_result(root, scope, 'library_query', dict(action='bookings', date=TARGET['date'], verified=True,
        auth_verified=True, complete_verified=True, items=[dict(booking_id='123', seat='TEST-A-001',
            date=TARGET['date'], start_time='11:00', end_time='22:09', status='审核通过',
            owner_fingerprint='private-owner')]))
    record_result(root, scope, 'library_query', dict(action='availability', verified=True, auth_verified=True,
        items=[dict(ARGS, available=True), dict(ARGS, seat='TEST-A-002', available=True)]))


@pytest.mark.parametrize('changes', [dict(date='2030-02-30'), dict(start='9:00'), dict(end='09:00'),
    dict(scenario='library_cancel'), dict(url='https://example.com'), dict(seat='TEST;delete'), dict(area='x\nclick')])
def test_business_marker_rejects_malformed_or_arbitrary_targets(tmp_path, changes):
    (tmp_path / MARKER).write_text(json.dumps(dict(TARGET, **changes)))
    assert read_target(tmp_path) is None


def test_marker_is_independent_and_exact(tmp_path):
    (tmp_path / 'campus-ai-local-verification.json').write_text(json.dumps(TARGET))
    assert read_target(tmp_path) is None
    (tmp_path / MARKER).write_text(json.dumps(TARGET))
    assert read_target(tmp_path) == TARGET
    assert 'library_seat（libseat.sjtu.edu.cn）' in build_prompt(TARGET)
    assert 'action=bookings' in build_prompt(TARGET) and '不能延长' in build_prompt(TARGET)


@pytest.mark.parametrize('operation,args', [
    ('library_cancel', dict(booking_id='123')),
    ('facilities_query', dict(target='library_space')),
    ('propose', dict(site='library_seat', operation='click')),
    ('library_query', dict(action='bookings', date='2030-01-01')),
    ('library_query', dict(action='bookings', date=TARGET['date'], booking_id='123')),
    ('library_reserve', dict(ARGS, end_time='11:00')),
])
def test_private_business_session_blocks_wrong_routes_dates_and_mutations(tmp_path, operation, args):
    register(tmp_path, 'session', TARGET)
    with pytest.raises(CampusWebError):
        guard(tmp_path, 'session', operation, args)
    # 普通产品会话保持原有能力契约。
    guard(tmp_path, 'ordinary-session', operation, args)


def test_reserve_requires_complete_authenticated_query_and_exact_available_seat(tmp_path):
    register(tmp_path, 'session', TARGET)
    with pytest.raises(CampusWebError):
        guard(tmp_path, 'session', 'library_reserve', ARGS)
    setup_reads(tmp_path, 'session')
    guard(tmp_path, 'session', 'library_reserve', ARGS)
    guard(tmp_path, 'session', 'library_reserve', ARGS)
    with pytest.raises(CampusWebError):
        guard(tmp_path, 'session', 'library_reserve', dict(ARGS, seat='TEST-A-002'))
    # 重开新的会话仍不能绕过同一时段已登记的一次目标。
    register(tmp_path, 'restarted-session', TARGET)
    setup_reads(tmp_path, 'restarted-session')
    with pytest.raises(CampusWebError):
        guard(tmp_path, 'restarted-session', 'library_reserve', dict(ARGS, seat='TEST-A-002'))


def test_read_only_target_never_allows_reserve_even_after_verified_queries(tmp_path):
    register(tmp_path, 'query-session', dict(TARGET, scenario='library_today_query'))
    setup_reads(tmp_path, 'query-session')
    with pytest.raises(CampusWebError):
        guard(tmp_path, 'query-session', 'library_reserve', ARGS)
    assert not (tmp_path / 'library-capabilities' / 'local-authorizations').exists()


def test_confirmation_transport_only_allows_exact_owned_reserve_card(tmp_path):
    register(tmp_path, 'session', TARGET)
    setup_reads(tmp_path, 'session')
    row = dict(scope='session', site='library_seat', command=dict(ARGS, operation='library_reserve'))
    provider = lambda identity: row if identity == 'web-exact' else None
    guard(tmp_path, 'session', 'proposal_get', dict(proposal_id='web-exact'), proposal_provider=provider)
    guard(tmp_path, 'session', 'proposal_apply', dict(proposal_id='web-exact'), proposal_provider=provider)
    row['command']['operation'] = 'library_cancel'
    with pytest.raises(CampusWebError):
        guard(tmp_path, 'session', 'proposal_apply', dict(proposal_id='web-exact'), proposal_provider=provider)
    row['command']['operation'] = 'library_reserve'
    row['scope'] = 'another-session'
    with pytest.raises(CampusWebError):
        guard(tmp_path, 'session', 'proposal_apply', dict(proposal_id='web-exact'), proposal_provider=provider)


def test_exact_marker_completes_request_targets_without_filtering_my_bookings(tmp_path):
    target = dict(TARGET, area='B200-中区（M）', seat='TEST-A-001')
    register(tmp_path, 'session', target)
    bookings = dict(action='bookings', date=TARGET['date'], page=1, limit=50)
    guard(tmp_path, 'session', 'library_query', bookings)
    assert 'area' not in bookings and 'seat' not in bookings
    availability = dict(action='availability', date=TARGET['date'], start_time='10:00', end_time='10:30')
    guard(tmp_path, 'session', 'library_query', availability)
    assert availability['area'] == target['area'] and availability['seat'] == target['seat']
    setup_reads(tmp_path, 'session')
    reserve = dict(date=TARGET['date'], start_time='10:00', end_time='10:30')
    guard(tmp_path, 'session', 'library_reserve', reserve)
    assert reserve['area'] == target['area'] and reserve['seat'] == target['seat']
    prompt = build_prompt(target)
    assert 'area=B200-中区（M）' in prompt and 'seat=TEST-A-001' in prompt
    assert '分页只遍历同一区域' in prompt and '不再询问是否继续查询' in prompt


@pytest.mark.parametrize('changes', [dict(area='C200-东区（E）'), dict(seat='TEST-A-002')])
def test_exact_marker_rejects_an_explicit_different_area_or_seat(tmp_path, changes):
    target = dict(TARGET, area='B200-中区（M）', seat='TEST-A-001')
    register(tmp_path, 'session', target)
    args = dict(ARGS, area=target['area'], action='availability')
    args.update(changes)
    with pytest.raises(CampusWebError):
        guard(tmp_path, 'session', 'library_query', args)


class Bridge:
    def __init__(self):
        self._service = self
        self.calls = []
        self.count = 0
        self.state = 'running'
        self._config_confirmation_waits = {}
        self.proposal = dict(target='campus_web', status='pending', changes=dict(
            操作='预约座位', 日期=TARGET['date'], 开始时间='10:00', 结束时间='10:30', 座位='TEST-A-001'))

    def _ai_chat_new(self, options):
        self.count += 1
        return dict(id=f'session-{self.count}')

    def _ai_chat_stream_start(self, arguments):
        self.calls.append(deepcopy(arguments))
        return dict(task=dict(id=f'task-{self.count}'))

    def ai_task_status(self, identity, after_sequence=0):
        return dict(task=dict(status=self.state), events=[], next_sequence=0)

    def ai_chat_session(self, identity):
        return dict(id=identity, messages=[], traces=[], operation_receipts=[])

    def ai_config_change(self, session, proposal, action):
        assert action == 'get'
        return deepcopy(self.proposal)

    def _ai_chat_steer(self, arguments):
        self.calls.append(deepcopy(arguments))
        return dict(user_message=dict(id='confirmation-message'))


def driver(tmp_path, target=TARGET):
    (tmp_path / MARKER).write_text(json.dumps(target))
    bridge = Bridge()
    value = CampusLibraryBusinessExecution(tmp_path, bridge)
    return value, bridge


def test_product_ai_query_then_reserve_uses_separate_sessions_without_restart(tmp_path):
    value, bridge = driver(tmp_path, dict(TARGET, scenario='library_today_query'))
    query = value('test_ai_library_business_start', {}, SCOPE)
    with pytest.raises(CampusWebError):
        value('test_ai_library_business_start', {}, SCOPE)
    setup_reads(tmp_path, query['session_id'])
    status = value('test_ai_library_business_status', dict(task_id=query['task_id']), SCOPE)
    assert status['query_results'][0]['items'][0]['seat'] == 'TEST-A-001'
    assert 'private-owner' not in json.dumps(status)
    assert bridge.calls[0]['preset_id'] == 'general' and bridge.calls[0]['model'] == 'auto'
    bridge.state = 'completed'
    (tmp_path / MARKER).write_text(json.dumps(TARGET))
    reserve = value('test_ai_library_business_start', {}, SCOPE)
    assert query['session_id'] != reserve['session_id']
    assert value.targets[query['task_id']]['scenario'] == 'library_today_query'
    assert value.targets[reserve['task_id']]['scenario'] == 'library_today_reserve'


def test_confirmation_is_exact_owned_card_and_persists_via_product_ai_steering(tmp_path):
    value, bridge = driver(tmp_path)
    task = value('test_ai_library_business_start', {}, SCOPE)
    bridge._config_confirmation_waits[task['task_id']] = (task['session_id'], 'web-exact')
    bridge.proposal['changes']['结束时间'] = '11:00'
    with pytest.raises(CampusWebError):
        value('test_ai_library_business_confirm', dict(task_id=task['task_id']), SCOPE)
    assert len(bridge.calls) == 1
    bridge.proposal['changes']['结束时间'] = '10:30'
    confirmed = value('test_ai_library_business_confirm', dict(task_id=task['task_id']), SCOPE)
    assert confirmed['confirmation_recorded'] and confirmed['user_message_id'] == 'confirmation-message'
    assert bridge.calls[-1]['content'] == '确认' and bridge.calls[-1]['task_id'] == task['task_id']
    assert bridge.calls[-1]['session_id'] == task['session_id']


def test_query_scenario_and_unowned_task_cannot_confirm(tmp_path):
    value, bridge = driver(tmp_path, dict(TARGET, scenario='library_today_query'))
    task = value('test_ai_library_business_start', {}, SCOPE)
    bridge._config_confirmation_waits[task['task_id']] = (task['session_id'], 'web-exact')
    for identity in (task['task_id'], 'another-task'):
        with pytest.raises(CampusWebError):
            value('test_ai_library_business_confirm', dict(task_id=identity), SCOPE)
    assert len(bridge.calls) == 1


def test_status_keeps_real_write_receipt_flags_and_hides_private_fields(tmp_path):
    value, _ = driver(tmp_path)
    task = value('test_ai_library_business_start', {}, SCOPE)
    record_result(tmp_path, task['session_id'], 'library_reserve', dict(status='verified', verified=True,
        reserved=True, submitted=True, cancelled=False, booking_id='456', **ARGS,
        business_status='approved', token='private-token', owner_fingerprint='private-owner'))
    status = value('test_ai_library_business_status', dict(task_id=task['task_id']), SCOPE)
    receipt = status['execution_results'][0]
    assert receipt['reserved'] and receipt['submitted'] and receipt['verified']
    assert receipt['booking_id'] == '456' and receipt['seat'] == ARGS['seat']
    assert receipt['date'] == TARGET['date'] and receipt['start_time'] == '10:00'
    assert not receipt['cancelled'] and receipt['business_status'] == 'approved'
    assert 'private-owner' not in json.dumps(status) and 'private-token' not in json.dumps(status)


def test_status_preserves_official_availability_constraints_without_private_fields(tmp_path):
    value, _ = driver(tmp_path)
    task = value('test_ai_library_business_start', {}, SCOPE)
    item = dict(ARGS, available=False, availability_reasons=['预约时长不足', 'token=private-token'],
        min_reservation_minutes=60, max_reservation_minutes=None, only_view='0',
        open_windows=[dict(start_time='08:00:00', end_time='22:30:00', open_limit=1,
                           account='private-account', token='window-test-token')],
        owner_fingerprint='private-owner', logonName='private-account')
    record_result(tmp_path, task['session_id'], 'library_query', dict(action='availability', items=[item]))
    result = value('test_ai_library_business_status', dict(task_id=task['task_id']), SCOPE)
    safe = result['query_results'][0]['items'][0]
    assert safe['min_reservation_minutes'] == 60 and safe['max_reservation_minutes'] is None
    assert safe['only_view'] == '0' and safe['availability_reasons'][0] == '预约时长不足'
    assert safe['open_windows'] == [dict(start_time='08:00:00', end_time='22:30:00', open_limit=1)]
    assert all(secret not in json.dumps(result) for secret in (
        'private-token', 'window-test-token', 'private-owner', 'private-account'))


@pytest.mark.parametrize('scenario', ['library_today_query', 'library_today_reserve'])
def test_product_prompt_keeps_exact_business_scope_and_concise_final_response(tmp_path, scenario):
    target = dict(TARGET, scenario=scenario, area='B200-中区（M）', seat='TEST-A-001')
    value, bridge = driver(tmp_path, target)
    value('test_ai_library_business_start', {}, SCOPE)
    prompt = bridge.calls[0]['content']
    assert 'date=2030-01-02' in prompt and 'action=bookings' in prompt
    assert '最终只用2–3句回答' in prompt and '业务状态和预约编号' in prompt
    assert '不展示verified、auth_verified、JSON' in prompt
    assert '不得提议更换或延长时段，不询问是否继续' in prompt
    if scenario == 'library_today_reserve':
        assert '10:00–10:30' in prompt and 'area=B200-中区（M）' in prompt and 'seat=TEST-A-001' in prompt
        assert '具体不可约规则' in prompt and '是否提交、是否改变已有预约' in prompt
    else:
        assert '本轮只查询，不创建或修改任何预约' in prompt
