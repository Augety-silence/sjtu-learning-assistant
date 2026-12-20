"""固定用户目标的产品 AI 入口、业务边界和持久去重。"""
import json
import sqlite3
from copy import deepcopy
from types import SimpleNamespace

import pytest

from sjtu_learning_assistant.campus_library_business_execution import (
    MARKER, SCOPE, CampusLibraryBusinessExecution, build_prompt, guard, is_existing_booking_scope,
    read_target, record_result, register,
)
from sjtu_learning_assistant.campus_web import CampusWebError


TARGET = dict(scenario='library_today_reserve', date='2030-01-02', start='10:00', end='10:30')
ARGS = dict(date=TARGET['date'], start_time='10:00', end_time='10:30', seat='TEST-A-001')
EXACT = dict(ARGS, area='TEST-A', seat_id='101', area_id='201')
RETRY = dict(TARGET, seat=EXACT['seat'], area=EXACT['area'], seat_id='101', area_id='201',
             original_request_id='c' * 32, authorization_ref='library-user-retry-20261220-1719')
NONCE = 'd' * 32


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
    assert '2030-01-02 10:00–10:30' in build_prompt(TARGET)
    assert 'campus_library_query' not in build_prompt(TARGET)


@pytest.mark.parametrize('change', [dict(original_request_id='bad'), dict(authorization_ref='bad'),
    dict(scenario='library_today_query'), dict(seat_id='bad'), dict(area_id=''), dict(booking_id='123')])
def test_retry_marker_rejects_incomplete_or_wrong_scenario(tmp_path, change):
    (tmp_path / MARKER).write_text(json.dumps(dict(RETRY, **change)))
    assert read_target(tmp_path) is None
    incomplete = dict(RETRY)
    incomplete.pop('authorization_ref')
    (tmp_path / MARKER).write_text(json.dumps(incomplete))
    assert read_target(tmp_path) is None


@pytest.mark.parametrize('operation,args', [
    ('library_cancel', dict(booking_id='123')),
    ('facilities_query', dict(target='library_space')),
    ('propose', dict(site='library_seat', operation='click')),
    ('library_query', dict(action='bookings', date='2030-01-01')),
    ('library_query', dict(action='bookings', date=TARGET['date'], booking_id='123')),
    ('library_query', dict(action='bookings', date=TARGET['date'], profile='different')),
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
    assert 'B200-中区（M）' in prompt and 'TEST-A-001' in prompt
    assert 'area=' not in prompt and 'seat=' not in prompt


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


def test_retry_is_registered_by_host_before_real_ai_and_kept_private(tmp_path):
    value, bridge = driver(tmp_path, RETRY)
    calls = []
    prepared = dict(EXACT, revision='a' * 24, owner_fingerprint='b' * 64)
    def prepare(profile, **args):
        calls.append(('prepare', profile, args))
        return prepared
    def authorize(profile, **args):
        calls.append(('authorize', profile, args))
        assert not bridge.calls
        return dict(authorization_nonce=NONCE, status='authorized')
    def bind(*args, **kwargs):
        calls.append(('bind', args, kwargs))
        assert not bridge.calls
    value.bind_broker(SimpleNamespace(library=SimpleNamespace(prepare_reserve=prepare,
        register_reserve_retry_authorization=authorize), bind_library_retry_authorization=bind))
    task = value('test_ai_library_business_start', {}, SCOPE)
    assert [row[0] for row in calls] == ['prepare', 'authorize', 'bind']
    assert calls[1][2]['trusted_host'] is True
    assert calls[1][2]['original_request_id'] == RETRY['original_request_id']
    assert calls[2][1] == (task['session_id'], 'default', EXACT, NONCE)
    status = value('test_ai_library_business_status', dict(task_id=task['task_id']), SCOPE)
    public = json.dumps(dict(task=task, status=status, prompt=bridge.calls))
    assert NONCE not in public and RETRY['authorization_ref'] not in public
    assert RETRY['original_request_id'] not in public
    assert '帮我预约' in bridge.calls[0]['content']
    assert 'propose_campus_library_reserve' not in bridge.calls[0]['content']


def test_retry_without_trusted_broker_never_starts_ai(tmp_path):
    value, bridge = driver(tmp_path, RETRY)
    with pytest.raises(CampusWebError):
        value('test_ai_library_business_start', {}, SCOPE)
    assert not bridge.calls and not value.tasks


def test_real_application_acceptance_business_receives_its_broker(tmp_path, monkeypatch):
    import httpx._client
    from sjtu_learning_assistant.campus_web_acceptance import CampusAIAcceptance
    from sjtu_learning_assistant.campus_web_automation import CampusWebBroker
    monkeypatch.setattr(httpx._client, 'get_environment_proxies', lambda: {})
    acceptance = CampusAIAcceptance(tmp_path, Bridge())
    broker = CampusWebBroker(tmp_path, lambda: pytest.fail('不访问网页'), acceptance_provider=acceptance)
    try:
        assert acceptance.library_verification.business.broker is broker
    finally:
        broker.vault.close()


def test_cancel_requires_persisted_success_for_exact_test_booking_and_owner(tmp_path):
    target = dict(TARGET, scenario='library_today_cancel', booking_id='987654',
                  **{k: EXACT[k] for k in ('seat', 'area', 'seat_id', 'area_id')})
    value, bridge = driver(tmp_path, target)
    prepared = dict(EXACT, booking_id=target['booking_id'], owner_fingerprint='b' * 64)
    library = SimpleNamespace(prepare_cancel=lambda *args, **kw: prepared,
                              _scope=lambda *args: 'fixture-scope')
    value.bind_broker(SimpleNamespace(library=library))
    directory = tmp_path / 'library-capabilities'
    directory.mkdir()
    with sqlite3.connect(directory / 'operations.sqlite3') as db:
        db.execute('CREATE TABLE operations(scope TEXT,command TEXT,result TEXT)')
        db.execute('CREATE TABLE reserve_retry_attempts(scope TEXT,command TEXT,result TEXT)')
        result = dict(status='verified', verified=True, reserved=True, booking_id='987654')
        # 原来的其他时段即使成功，也不能授予取消权限。
        db.execute('INSERT INTO operations VALUES(?,?,?)', ('fixture-scope',
            json.dumps(dict(prepared, start_time='11:00')), json.dumps(result)))
    with pytest.raises(CampusWebError):
        value('test_ai_library_business_start', {}, SCOPE)
    assert not bridge.calls
    with sqlite3.connect(directory / 'operations.sqlite3') as db:
        db.execute('INSERT INTO reserve_retry_attempts VALUES(?,?,?)',
            ('fixture-scope', json.dumps(prepared), json.dumps(result)))
    task = value('test_ai_library_business_start', {}, SCOPE)
    assert '取消刚刚预约' in bridge.calls[0]['content']
    assert target['booking_id'] in bridge.calls[0]['content']
    assert 'propose_campus_library_cancel' not in bridge.calls[0]['content']
    assert '预约号 987654' in bridge.calls[0]['content']
    register(tmp_path, 'cancel-exact', target)
    with pytest.raises(CampusWebError):
        guard(tmp_path, 'cancel-exact', 'library_cancel', prepared)
    setup_reads(tmp_path, 'cancel-exact')
    guard(tmp_path, 'cancel-exact', 'library_cancel', prepared)
    with pytest.raises(CampusWebError):
        guard(tmp_path, 'cancel-exact', 'library_cancel', dict(prepared, booking_id='123'))
    with pytest.raises(CampusWebError):
        guard(tmp_path, 'cancel-exact', 'library_reserve', prepared)
    assert task['started']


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
    assert '2030-01-02' in prompt and '图书馆座位' in prompt
    assert not any(value in prompt for value in ('campus_library_', 'verified', 'action=', 'seat_id', 'area_id'))
    if scenario == 'library_today_reserve':
        assert '10:00–10:30' in prompt and 'B200-中区（M）' in prompt and 'TEST-A-001' in prompt
        assert '已授权这次预约' in prompt and '保留原有预约' in prompt
    else:
        assert '查看' in prompt and '帮我预约' not in prompt


def test_user_authorized_existing_end_preserves_exact_target_without_retry_or_creation(tmp_path):
    target = dict(TARGET, scenario='library_today_end', booking_id='987654',
                  **{k: EXACT[k] for k in ('seat', 'area', 'seat_id', 'area_id')})
    value, bridge = driver(tmp_path, target)
    prepared = dict(EXACT, booking_id='987654', cancellation_mode='end_early', endable=True)
    value.bind_broker(SimpleNamespace(library=SimpleNamespace(prepare_cancel=lambda *a, **kw: prepared)))
    task = value('test_ai_library_business_start', {}, SCOPE)
    assert read_target(tmp_path) == target
    assert '提前结束' in bridge.calls[0]['content'] and '保留其他预约' in bridge.calls[0]['content']
    register(tmp_path, 'end-owned', target)
    setup_reads(tmp_path, 'end-owned')
    guard(tmp_path, 'end-owned', 'library_cancel', dict(EXACT, booking_id='987654'))
    with pytest.raises(CampusWebError):
        guard(tmp_path, 'end-owned', 'library_cancel', dict(EXACT, booking_id='123'))
    with pytest.raises(CampusWebError):
        guard(tmp_path, 'end-owned', 'library_reserve', dict(EXACT))
    assert task['started'] and not (tmp_path / 'library-capabilities').exists()


@pytest.mark.parametrize('change', [dict(endable=False), dict(cancellation_mode='cancel'), dict(seat='TEST-A-002')])
def test_existing_end_never_starts_ai_when_official_target_or_end_permission_differs(tmp_path, change):
    target = dict(TARGET, scenario='library_today_end', booking_id='987654',
                  **{k: EXACT[k] for k in ('seat', 'area', 'seat_id', 'area_id')})
    value, bridge = driver(tmp_path, target)
    prepared = dict(EXACT, booking_id='987654', endable=True, cancellation_mode='end_early')
    prepared.update(change)
    value.bind_broker(SimpleNamespace(library=SimpleNamespace(prepare_cancel=lambda *a, **kw: prepared)))
    with pytest.raises(CampusWebError):
        value('test_ai_library_business_start', {}, SCOPE)
    assert not bridge.calls


EXISTING = dict(TARGET, scenario='library_today_existing', booking_id='987654',
                **{key: EXACT[key] for key in ('seat', 'area', 'seat_id', 'area_id')})


def existing_bookings():
    return dict(action='bookings', status='ready', date=TARGET['date'], verified=True,
                auth_verified=True, complete_verified=True, source='library_platform_api', has_more=False,
                items=[dict(EXACT, booking_id='987654', business_status='approved', ended=False)])


@pytest.mark.parametrize('scenario', ['library_today_reserve', 'library_today_existing'])
@pytest.mark.parametrize('with_availability', [False, True])
def test_unique_existing_reservation_needs_no_availability_or_new_authorization(tmp_path, scenario, with_availability):
    target = dict(EXISTING, scenario=scenario)
    if scenario == 'library_today_reserve':
        target.pop('booking_id')
    register(tmp_path, 'existing', target)
    record_result(tmp_path, 'existing', 'library_query', existing_bookings())
    if with_availability:
        record_result(tmp_path, 'existing', 'library_query', dict(action='availability',
                      verified=True, auth_verified=True, items=[dict(EXACT, available=False)]))
    guard(tmp_path, 'existing', 'library_reserve', dict(EXACT))
    assert not (tmp_path / 'library-capabilities').exists()


@pytest.mark.parametrize('changes', [dict(status='unknown'), dict(verified=False), dict(auth_verified=False),
    dict(complete_verified=False), dict(source='web_click'), dict(has_more=True), dict(has_more=None),
    dict(date='2030-01-03')])
def test_existing_target_requires_latest_complete_authenticated_official_read(tmp_path, changes):
    register(tmp_path, 'existing', EXISTING)
    record_result(tmp_path, 'existing', 'library_query', existing_bookings())
    record_result(tmp_path, 'existing', 'library_query', dict(existing_bookings(), **changes))
    with pytest.raises(CampusWebError):
        guard(tmp_path, 'existing', 'library_reserve', dict(EXACT))
    assert not (tmp_path / 'library-capabilities').exists()


@pytest.mark.parametrize('changes', [dict(booking_id='123'), dict(booking_id='0'), dict(date='2030-01-03'),
    dict(start_time='11:00'), dict(end_time='11:30'), dict(seat='TEST-A-002'), dict(seat_id='102'),
    dict(area_id='202'), dict(business_status='ended'), dict(business_status='rejected'), dict(ended=True)])
def test_existing_target_rejects_inexact_or_invalid_booking(tmp_path, changes):
    register(tmp_path, 'existing', EXISTING)
    records = existing_bookings()
    records['items'][0].update(changes)
    record_result(tmp_path, 'existing', 'library_query', records)
    with pytest.raises(CampusWebError):
        guard(tmp_path, 'existing', 'library_reserve', dict(EXACT))
    assert not (tmp_path / 'library-capabilities').exists()


@pytest.mark.parametrize('duplicate_changes', [{}, dict(booking_id='123', business_status='rejected')])
def test_existing_target_does_not_filter_duplicates_into_unique_success(tmp_path, duplicate_changes):
    register(tmp_path, 'existing', EXISTING)
    records = existing_bookings()
    records['items'].append(dict(records['items'][0], **duplicate_changes))
    record_result(tmp_path, 'existing', 'library_query', records)
    with pytest.raises(CampusWebError):
        guard(tmp_path, 'existing', 'library_reserve', dict(EXACT))


@pytest.mark.parametrize('operation,args', [('library_query', dict(EXACT, action='availability')),
    ('library_cancel', dict(EXACT, booking_id='987654')),
    ('library_reserve', dict(EXACT, authorization_nonce='a' * 32)),
    ('library_reserve', dict(EXACT, original_request_id='a' * 32))])
def test_existing_scope_never_accepts_new_write_retry_or_cancel(tmp_path, operation, args):
    register(tmp_path, 'existing', EXISTING)
    record_result(tmp_path, 'existing', 'library_query', existing_bookings())
    with pytest.raises(CampusWebError):
        guard(tmp_path, 'existing', operation, args)
    assert not (tmp_path / 'library-capabilities').exists()


@pytest.mark.parametrize('missing', ['booking_id', 'seat', 'area', 'seat_id', 'area_id'])
def test_existing_marker_requires_all_fixed_target_fields(tmp_path, missing):
    target = dict(EXISTING)
    target.pop(missing)
    (tmp_path / MARKER).write_text(json.dumps(target))
    assert read_target(tmp_path) is None


def test_existing_host_scope_is_private_and_uses_normal_product_ai(tmp_path):
    value, bridge = driver(tmp_path, EXISTING)
    assert read_target(tmp_path) == EXISTING
    assert not is_existing_booking_scope(tmp_path, 'unknown')
    task = value('test_ai_library_business_start', {}, SCOPE)
    assert is_existing_booking_scope(tmp_path, task['session_id'])
    assert not is_existing_booking_scope(tmp_path, SCOPE)
    prompt = bridge.calls[0]['content']
    assert '帮我预约' in prompt and '本人已有预约号 987654' in prompt
    assert '不取消、不重复提交' in prompt
    assert not any(token in prompt for token in ('propose_campus', 'library_today_existing', 'authorization_nonce'))
    record_result(tmp_path, task['session_id'], 'library_reserve', dict(EXACT, status='verified',
        existing_booking=True, reserved=True, submitted=False, verified=True, auth_verified=True,
        complete_verified=True, business_status='approved', booking_id='987654', source='library_platform_api',
        token='private-token', uuid='private-uuid', owner_fingerprint='private-owner'))
    result = value('test_ai_library_business_status', dict(task_id=task['task_id']), SCOPE)
    row = result['execution_results'][0]
    assert row['existing_booking'] and row['auth_verified'] and row['complete_verified']
    assert row['submitted'] is False and row['seat_id'] == '101' and row['area_id'] == '201'
    assert 'private-' not in json.dumps(result)
    with pytest.raises(CampusWebError):
        value('test_ai_library_business_confirm', dict(task_id=task['task_id']), SCOPE)
    assert len(bridge.calls) == 1 and not (tmp_path / 'library-capabilities').exists()


def test_existing_marker_cannot_install_retry_authorization(tmp_path):
    (tmp_path / MARKER).write_text(json.dumps(dict(EXISTING, original_request_id='a' * 32,
                                                authorization_ref='host-retry-fixture')))
    assert read_target(tmp_path) is None


class FollowupBridge(Bridge):
    def __init__(self):
        super().__init__();self.task_states={};self.task_count=0
    def _ai_chat_stream_start(self, arguments):
        self.calls.append(deepcopy(arguments));self.task_count+=1
        identity='task-'+str(self.task_count);self.task_states[identity]='running'
        return dict(task=dict(id=identity))
    def ai_task_status(self, identity, after_sequence=0):
        return dict(task=dict(status=self.task_states[identity]),events=[],next_sequence=0)


def followup_driver(tmp_path, target=TARGET):
    (tmp_path / MARKER).write_text(json.dumps(target))
    bridge=FollowupBridge();value=CampusLibraryBusinessExecution(tmp_path,bridge)
    value._prepare_host_authorization=lambda *args:None
    return value,bridge


@pytest.mark.parametrize('terminal',['completed','failed','cancelled'])
@pytest.mark.parametrize('scenario',['library_today_end','library_today_existing'])
def test_terminal_task_releases_private_guard_and_keeps_original_results_after_cleanup(tmp_path,terminal,scenario):
    target=dict(TARGET,scenario=scenario,booking_id='987654',**{key:EXACT[key] for key in ('seat','area','seat_id','area_id')})
    value,bridge=followup_driver(tmp_path,target)
    task=value('test_ai_library_business_start',{},SCOPE);scope=task['session_id']
    record_result(tmp_path,scope,'library_query',dict(action='bookings',date=TARGET['date'],status='ready',verified=True,items=[]))
    with pytest.raises(CampusWebError):guard(tmp_path,scope,'library_query',dict(EXACT,action='availability'))
    bridge.task_states[task['task_id']]=terminal
    # 无需主动读取验收状态，普通下一轮工具请求就会使原 guard 退役。
    guard(tmp_path,scope,'library_query',dict(EXACT,action='availability'))
    guard(tmp_path,scope,'library_reserve',dict(EXACT))
    assert not is_existing_booking_scope(tmp_path,scope)
    record_result(tmp_path,scope,'library_reserve',dict(status='unknown',verified=False))
    (tmp_path / MARKER).unlink()
    result=value('test_ai_library_business_status',dict(task_id=task['task_id']),SCOPE)
    assert result['status']==terminal and len(result['query_results'])==1
    assert result['query_results'][0]['operation']=='library_query'


def test_unknown_task_status_keeps_running_private_guard_closed(tmp_path):
    target=dict(TARGET,scenario='library_today_existing',booking_id='987654',**{key:EXACT[key] for key in ('seat','area','seat_id','area_id')})
    value,bridge=followup_driver(tmp_path,target)
    def unavailable(*args,**kwargs):raise RuntimeError('status unavailable')
    bridge.ai_task_status=unavailable
    task=value('test_ai_library_business_start',{},SCOPE)
    assert is_existing_booking_scope(tmp_path,task['session_id'])
    with pytest.raises(CampusWebError):guard(tmp_path,task['session_id'],'library_query',dict(EXACT,action='availability'))


def test_start_failure_releases_private_scope_without_erasing_recorded_input(tmp_path):
    target=dict(TARGET,scenario='library_today_existing',booking_id='987654',**{key:EXACT[key] for key in ('seat','area','seat_id','area_id')})
    value,bridge=followup_driver(tmp_path,target)
    def fail(args):bridge.calls.append(deepcopy(args));raise CampusWebError('input persisted, start failed')
    bridge._ai_chat_stream_start=fail
    with pytest.raises(CampusWebError):value('test_ai_library_business_start',{},SCOPE)
    assert bridge.calls[0]['content']==build_prompt(target) and not value.tasks
    assert not is_existing_booking_scope(tmp_path,'session-1')
    guard(tmp_path,'session-1','library_query',dict(EXACT,action='availability'))


def test_followup_reuses_same_session_retires_guard_and_separates_task_results(tmp_path):
    target=dict(TARGET,scenario='library_today_end',booking_id='987654',**{key:EXACT[key] for key in ('seat','area','seat_id','area_id')})
    value,bridge=followup_driver(tmp_path,target)
    first=value('test_ai_library_business_start',{},SCOPE);scope=first['session_id']
    record_result(tmp_path,scope,'library_cancel',dict(EXACT,status='verified',verified=True,cancelled=True,booking_id='987654'))
    bridge.task_states[first['task_id']]='completed'
    (tmp_path / MARKER).unlink()
    second=value('test_ai_library_business_followup',dict(task_id=first['task_id'],stage='rebook'),SCOPE)
    assert second['session_id']==scope and bridge.count==1 and bridge.calls[-1]['content']=='再预约一下'
    guard(tmp_path,scope,'library_query',dict(EXACT,action='availability'))
    guard(tmp_path,scope,'library_reserve',dict(EXACT))
    record_result(tmp_path,scope,'library_reserve',dict(EXACT,status='verified',verified=True,reserved=True,submitted=True,
                  booking_id='987655',source='library_platform_api'))
    bridge.task_states[second['task_id']]='completed'
    original=value('test_ai_library_business_status',dict(task_id=first['task_id']),SCOPE)
    later=value('test_ai_library_business_status',dict(task_id=second['task_id']),SCOPE)
    assert [row['operation'] for row in original['execution_results']]==['library_cancel']
    assert [row['operation'] for row in later['execution_results']]==['library_reserve']
    third=value('test_ai_library_business_followup',dict(task_id=second['task_id'],stage='cancel'),SCOPE)
    assert third['session_id']==scope and bridge.count==1
    assert '987655' in bridge.calls[-1]['content'] and '987654' not in bridge.calls[-1]['content']
    assert value.targets[second['task_id']]['scenario']=='library_today_reserve'
    assert value.targets[third['task_id']]['scenario']=='library_today_cancel'
    assert value.targets[third['task_id']]['booking_id']=='987655'
    record_result(tmp_path,scope,'library_cancel',dict(EXACT,status='verified',verified=True,cancelled=True,booking_id='987655'))
    bridge.task_states[third['task_id']]='completed'
    fourth=value('test_ai_library_business_followup',dict(task_id=third['task_id'],stage='knowledge'),SCOPE)
    assert fourth['session_id']==scope and bridge.count==1 and bridge.calls[-1]['content']=='数据结构 双端队列考嘛'
    assert not is_existing_booking_scope(tmp_path,scope)
    for key in ('task_id','stage'):
        args=dict(task_id=fourth['task_id'],stage='knowledge');args[key]=[]
        with pytest.raises(CampusWebError):value('test_ai_library_business_followup',args,SCOPE)


@pytest.mark.parametrize('change',[dict(status='unknown'),dict(verified=False),dict(reserved=False),dict(source='web_click'),dict(seat_id='999'),dict(submitted=False),dict(existing_booking=True)])
def test_followup_cancel_requires_real_exact_reserved_receipt(tmp_path,change):
    value,bridge=followup_driver(tmp_path,dict(TARGET,**{key:EXACT[key] for key in ('seat','area','seat_id','area_id')}))
    task=value('test_ai_library_business_start',{},SCOPE)
    result=dict(EXACT,status='verified',verified=True,reserved=True,submitted=True,booking_id='987655',source='library_platform_api');result.update(change)
    record_result(tmp_path,task['session_id'],'library_reserve',result)
    bridge.task_states[task['task_id']]='completed'
    with pytest.raises(CampusWebError):value('test_ai_library_business_followup',dict(task_id=task['task_id'],stage='cancel'),SCOPE)
    assert len(bridge.calls)==1


def test_followup_running_task_cannot_start_another_worker(tmp_path):
    value,bridge=followup_driver(tmp_path)
    task=value('test_ai_library_business_start',{},SCOPE)
    with pytest.raises(CampusWebError):value('test_ai_library_business_followup',dict(task_id=task['task_id'],stage='rebook'),SCOPE)
    assert len(bridge.calls)==1 and bridge.count==1


def resume_driver(tmp_path, date_offset=0):
    from sjtu_learning_assistant import campus_library_business_execution as module
    today=(module.datetime.now(module.timezone(module.timedelta(hours=8))).date()+module.timedelta(days=date_offset)).isoformat()
    target=dict(TARGET,date=today,scenario='library_today_cancel',booking_id='987654',
                **{key:EXACT[key] for key in ('seat','area','seat_id','area_id')})
    (tmp_path / MARKER).write_text(json.dumps(target))
    scope='persisted-session';identity='persisted-task'
    exact=dict(EXACT,date=today)
    receipt=dict(exact,booking_id='987654',action='library_cancel',status='verified',verified=True,
                 source='campus_native',result_source='library_platform_api',business_status='ended',ended=True,cancellation_mode='end_early')
    snapshot=dict(task=dict(id=identity,status='completed'),events=[
        dict(kind='chat_binding',payload=dict(session_id=scope,user_message_id=42)),
        dict(kind='campus_action_receipt',payload=dict(session_id=scope,receipt=receipt))],next_sequence=0)
    session=dict(id=scope,active_task=None,messages=[dict(id='42',role='user',content=build_prompt(target))],traces=[],operation_receipts=[receipt])
    class PersistedBridge(FollowupBridge):
        def ai_task_status(self, key, after_sequence=0):
            if key==identity:return snapshot
            return super().ai_task_status(key,after_sequence)
        def ai_chat_session(self, key):return session if key==scope else super().ai_chat_session(key)
    bridge=PersistedBridge();value=CampusLibraryBusinessExecution(tmp_path,bridge)
    return value,bridge,snapshot,session,target


def test_followup_restores_persisted_cancel_task_after_restart_without_new_guard(tmp_path):
    value,bridge,snapshot,session,target=resume_driver(tmp_path)
    task=value('test_ai_library_business_followup',dict(task_id='persisted-task',stage='rebook'),SCOPE)
    assert task['session_id']=='persisted-session' and bridge.count==0
    assert bridge.calls[-1]['content']=='再预约一下'
    guard(tmp_path,task['session_id'],'library_query',dict(EXACT,date=target['date'],action='availability'))
    assert not is_existing_booking_scope(tmp_path,task['session_id'])
    previous=value('test_ai_library_business_status',dict(task_id='persisted-task'),SCOPE)
    assert previous['execution_results'][0]['booking_id']=='987654' and previous['execution_results'][0]['cancelled']


def persisted_reserve_driver(tmp_path):
    value, bridge, snapshot, session, target = resume_driver(tmp_path, date_offset=1)
    target = dict(target, scenario='library_today_reserve')
    target.pop('booking_id')
    (tmp_path / MARKER).write_text(json.dumps(target))
    receipt = snapshot['events'][1]['payload']['receipt']
    receipt.update(id='web-reserve', action='library_reserve', business_status='approved', ended=False)
    session['messages'][0]['content'] = build_prompt(target)
    proof = dict(receipt, status='applied', source='library_platform_api', proposal_id='web-reserve',
                 submitted=True, reserved=True)
    snapshot['events'].append(dict(kind='tool', payload=dict(
        tool_name='propose_campus_library_reserve', result_summary=proof)))
    return value, bridge, snapshot, proof


def test_restart_cancel_followup_preserves_proven_new_reservation(tmp_path):
    value, bridge, snapshot, proof = persisted_reserve_driver(tmp_path)
    task = value('test_ai_library_business_followup', dict(task_id='persisted-task', stage='cancel'), SCOPE)
    assert task['session_id'] == 'persisted-session'
    assert '987654' in bridge.calls[-1]['content'] and '只取消这一条' in bridge.calls[-1]['content']
    restored = value('test_ai_library_business_status', dict(task_id='persisted-task'), SCOPE)
    assert restored['execution_results'][0]['submitted'] is True


@pytest.mark.parametrize('change', ['missing_tool', 'tool_name', 'status', 'unverified', 'not_submitted',
    'existing', 'source', 'proposal', 'booking', 'date', 'start_time', 'end_time', 'seat', 'seat_id', 'area_id'])
def test_restart_cancel_followup_rejects_missing_or_unrelated_submission(tmp_path, change):
    value, bridge, snapshot, proof = persisted_reserve_driver(tmp_path)
    if change == 'missing_tool': snapshot['events'].pop()
    elif change == 'tool_name': snapshot['events'][-1]['payload']['tool_name'] = 'campus_library_query'
    elif change == 'status': proof['status'] = 'unknown'
    elif change == 'unverified': proof['verified'] = False
    elif change == 'not_submitted': proof['submitted'] = False
    elif change == 'existing': proof['existing_booking'] = True
    elif change == 'source': proof['source'] = 'web_click'
    elif change == 'proposal': proof['proposal_id'] = 'web-other'
    elif change == 'booking': proof['booking_id'] = '123'
    else: proof[change] = 'wrong'
    with pytest.raises(CampusWebError):
        value('test_ai_library_business_followup', dict(task_id='persisted-task', stage='cancel'), SCOPE)
    assert not bridge.calls


@pytest.mark.parametrize('offset',[0,1])
def test_resume_cancel_missing_ids_requires_same_session_original_reserve_receipt(tmp_path,offset):
    value,bridge,snapshot,session,target=resume_driver(tmp_path,date_offset=offset)
    receipt=snapshot['events'][1]['payload']['receipt']
    prior=dict(receipt,action='library_reserve',business_status='approved')
    session['operation_receipts']=[prior]
    receipt.pop('seat_id');receipt.pop('area_id')
    task=value('test_ai_library_business_followup',dict(task_id='persisted-task',stage='rebook'),SCOPE)
    assert task['session_id']=='persisted-session' and bridge.count==0
    assert bridge.calls[-1]['content']=='再预约一下'
    restored=value('test_ai_library_business_status',dict(task_id='persisted-task'),SCOPE)['execution_results'][0]
    assert restored['seat_id']==EXACT['seat_id'] and restored['area_id']==EXACT['area_id']


@pytest.mark.parametrize('change',['missing_prior','booking','seat_id','area_id','date','start_time','seat','source','unverified','wrong_user_time','wrong_receipt_time','partial_wrong_id','after_tomorrow'])
def test_resume_never_fills_cancel_ids_from_unrelated_receipts_or_marker(tmp_path,change):
    value,bridge,snapshot,session,target=resume_driver(tmp_path,date_offset=2 if change=='after_tomorrow' else 1)
    receipt=snapshot['events'][1]['payload']['receipt'];prior=dict(receipt,action='library_reserve',business_status='approved')
    session['operation_receipts']=[prior];receipt.pop('seat_id');receipt.pop('area_id')
    if change=='missing_prior':session['operation_receipts']=[]
    if change=='booking':prior['booking_id']='123'
    if change in {'seat_id','area_id','date','start_time','seat'}:prior[change]='wrong'
    if change=='source':prior['result_source']='web_click'
    if change=='unverified':prior['verified']=False
    if change=='wrong_user_time':session['messages'][0]['content']=session['messages'][0]['content'].replace(target['end'],'23:59')
    if change=='wrong_receipt_time':receipt['end_time']='23:59'
    if change=='partial_wrong_id':receipt['seat_id']='999'
    with pytest.raises(CampusWebError):value('test_ai_library_business_followup',dict(task_id='persisted-task',stage='rebook'),SCOPE)
    assert not bridge.calls and not value.tasks


def failed_rebook_snapshot():
    return dict(events_complete=True,task=dict(id='failed-rebook',status='failed',finished_at='2030-01-02T12:00:00Z',result={}),
                events=[dict(sequence=1,kind='chat_binding',payload=dict(session_id='same-session',user_message_id=12)),
                        dict(sequence=2,kind='failed',payload=dict(error='connection_failed'))],
                user=dict(role='user',content='再预约一下'))


def test_resume_helper_accepts_complete_failed_short_rebook_without_write_tools():
    from scripts.verify_library_same_session_macos import verify_failed_rebook
    verify_failed_rebook(failed_rebook_snapshot(),dict(task_id='failed-rebook',session_id='same-session'))


def failed_cancel_snapshot():
    snapshot = failed_rebook_snapshot()
    snapshot['user']['content'] = '请取消 TEST-A-001，预约号 987654，2030-01-02 10:00–10:30。'
    snapshot['events'].insert(1, dict(sequence=2, kind='campus_action_receipt', payload=dict(
        session_id='same-session', receipt=dict(action='library_query', verified=True))))
    snapshot['events'][-1]['sequence'] = 3
    return snapshot


def test_cancel_resume_accepts_complete_readonly_failed_task():
    from scripts.verify_library_cancel_resume_macos import verify_no_cancel_write
    verify_no_cancel_write(failed_cancel_snapshot(), dict(task_id='failed-rebook', session_id='same-session'),
                           dict(TARGET, seat=EXACT['seat'], booking_id='987654'))


@pytest.mark.parametrize('change', ['running', 'gap', 'unfinished', 'wrong_session', 'wrong_booking',
    'proposal', 'cancel_receipt', 'submitted', 'cancelled', 'reserved'])
def test_cancel_resume_never_replays_unproven_or_written_task(change):
    from scripts.verify_library_cancel_resume_macos import verify_no_cancel_write
    snapshot = failed_cancel_snapshot()
    if change == 'running': snapshot['task']['status'] = 'running'
    elif change == 'gap': snapshot['events'][1]['sequence'] = 20
    elif change == 'unfinished': snapshot['task']['finished_at'] = None
    elif change == 'wrong_session': snapshot['events'][0]['payload']['session_id'] = 'another-session'
    elif change == 'wrong_booking': snapshot['user']['content'] = snapshot['user']['content'].replace('987654', '123')
    elif change == 'proposal': snapshot['events'][1]['payload']['tool_name'] = 'propose_campus_library_cancel'
    elif change == 'cancel_receipt': snapshot['events'][1]['payload']['receipt']['action'] = 'library_cancel'
    else: snapshot['task']['result'][change] = True
    with pytest.raises(RuntimeError):
        verify_no_cancel_write(snapshot, dict(task_id='failed-rebook', session_id='same-session'),
                               dict(TARGET, seat=EXACT['seat'], booking_id='987654'))


@pytest.mark.parametrize('change',['unknown','running','completed','unfinished','truncated','gap','wrong_task','wrong_session','assistant','other_text','propose','write_receipt','submitted','reserved','missing_failed_event'])
def test_resume_helper_refuses_unknown_inflight_or_any_write_evidence(change):
    from scripts.verify_library_same_session_macos import verify_failed_rebook
    snapshot=failed_rebook_snapshot()
    if change in {'unknown','running','completed'}:snapshot['task']['status']=change
    if change=='unfinished':snapshot['task']['finished_at']=None
    if change=='truncated':snapshot['events_complete']=False
    if change=='gap':snapshot['events'][1]['sequence']=3
    if change=='wrong_task':snapshot['task']['id']='other-task'
    if change=='wrong_session':snapshot['events'][0]['payload']['session_id']='other-session'
    if change=='assistant':snapshot['user']['role']='assistant'
    if change=='other_text':snapshot['user']['content']='确认'
    if change=='propose':snapshot['events'][1]['payload']['tool_name']='propose_campus_library_reserve'
    if change=='write_receipt':snapshot['events'][1]['kind']='campus_action_receipt'
    if change=='submitted':snapshot['task']['result']={'chat_result':{'submitted':True}}
    if change=='reserved':snapshot['events'][1]['payload']['reserved']=True
    if change=='missing_failed_event':snapshot['events'][1]['kind']='delta'
    with pytest.raises(RuntimeError):verify_failed_rebook(snapshot,dict(task_id='failed-rebook',session_id='same-session'))


def test_resume_helper_reads_all_persisted_events_without_database_changes(tmp_path):
    from scripts.verify_library_same_session_macos import read_persisted_task,verify_failed_rebook
    path=tmp_path/'data/app.db';path.parent.mkdir()
    snapshot=failed_rebook_snapshot()
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE ai_tasks(id,status,finished_at,result)')
        db.execute('CREATE TABLE ai_task_events(task_id,sequence,kind,payload)')
        db.execute('CREATE TABLE ai_chat_messages(id,session_id,role,content)')
        db.execute('INSERT INTO ai_tasks VALUES(?,?,?,?)',('failed-rebook','failed','2030-01-02', '{}'))
        db.execute('INSERT INTO ai_chat_messages VALUES(?,?,?,?)',(12,'same-session','user','再预约一下'))
        events=snapshot['events'][:1]+[dict(sequence=number,kind='delta',payload={}) for number in range(2,602)]+[
            dict(sequence=602,kind='failed',payload={})]
        db.executemany('INSERT INTO ai_task_events VALUES(?,?,?,?)',[
            ('failed-rebook',row['sequence'],row['kind'],json.dumps(row['payload'])) for row in events])
    before=path.read_bytes();result=read_persisted_task(tmp_path,'failed-rebook')
    assert len(result['events'])==602 and path.read_bytes()==before
    verify_failed_rebook(result,dict(task_id='failed-rebook',session_id='same-session'))


def test_resume_helper_preserves_attempt_history_and_blocks_unconfirmed_attempt(tmp_path):
    from scripts.verify_library_same_session_macos import latest_rebook,save
    save(tmp_path,'rebook-start.json',dict(task_id='first-failed'))
    assert latest_rebook(tmp_path)==(tmp_path,0)
    attempt=tmp_path/'rebook-attempt-1';save(attempt,'rebook-intent.json',dict(parent_task_id='original-cancel'),exclusive=True)
    with pytest.raises(RuntimeError):latest_rebook(tmp_path)
    save(attempt,'rebook-start.json',dict(task_id='second-failed'),exclusive=True)
    assert latest_rebook(tmp_path)==(attempt,1)
    assert json.loads((tmp_path/'rebook-start.json').read_text())['task_id']=='first-failed'


@pytest.mark.parametrize('change',['marker_missing','wrong_day','wrong_scope','missing_user','assistant_only','wrong_target','invalid_receipt','nonterminal','active_session','invalid_stage'])
def test_persisted_resume_rejects_unverified_session_marker_or_receipt(tmp_path,change):
    value,bridge,snapshot,session,target=resume_driver(tmp_path)
    if change=='marker_missing':(tmp_path / MARKER).unlink()
    if change=='wrong_day':(tmp_path / MARKER).write_text(json.dumps(dict(target,date='2000-01-01')))
    if change=='wrong_scope':snapshot['events'][1]['payload']['session_id']='another-session'
    if change=='missing_user':session['messages']=[]
    if change=='assistant_only':session['messages'][0]['role']='assistant'
    if change=='wrong_target':snapshot['events'][1]['payload']['receipt']['seat_id']='999'
    if change=='invalid_receipt':snapshot['events'][1]['payload']['receipt']['verified']=False
    if change=='nonterminal':snapshot['task']['status']='running'
    if change=='active_session':session['active_task']='running-other-task'
    with pytest.raises(CampusWebError):value('test_ai_library_business_followup',
        dict(task_id='persisted-task',stage=[] if change=='invalid_stage' else 'rebook'),SCOPE)
    assert not bridge.calls and not value.tasks


@pytest.mark.parametrize('sending',[True,False])
def test_retired_guard_keeps_unknown_and_sending_business_ledger_readonly(tmp_path,sending,monkeypatch):
    from sjtu_learning_assistant.campus_web_automation import CampusWebBroker
    # 本用例仅经过已绑定的图书馆 RPC，不创建无关的外部设施 HTTP 客户端。
    monkeypatch.setattr('sjtu_learning_assistant.campus_facilities.CampusFacilitiesService',
                        lambda *args, **kwargs: SimpleNamespace())
    value,bridge=followup_driver(tmp_path,dict(TARGET,scenario='library_today_existing',booking_id='987654',
        **{key:EXACT[key] for key in ('seat','area','seat_id','area_id')}))
    task=value('test_ai_library_business_start',{},SCOPE);bridge.task_states[task['task_id']]='failed'
    target=dict(EXACT,revision='a'*24,owner_fingerprint='b'*64)
    calls=[]
    def rpc(site,profile,command,**kwargs):
        calls.append(command['action'])
        assert command['action']!='reserve','unknown/sending must never send POST'
        if command['action']=='availability':return dict(status='ready',verified=True,items=[dict(target,available=True)])
        return dict(status='unknown',verified=False,auth_verified=True,complete_verified=True,has_more=False,
                    coverage=dict(account_verified=True,begin_date=TARGET['date'],end_date=TARGET['date']),items=[])
    web=SimpleNamespace(status=lambda:dict(states=[dict(site='library_seat',profile='default',phase='loaded')]),rpc=rpc)
    broker=CampusWebBroker(tmp_path,lambda:web,access_provider=lambda:'full')
    try:
        original=dict(status='unknown',verified=False,submitted=True)
        with broker.library._db() as db:
            scope=broker.library._scope('default','reserve',target)
            db.execute('INSERT INTO operations(identity,scope,result,command) VALUES(?,?,?,?)',('1'*32,scope,json.dumps(original),json.dumps(target)))
            if sending:
                db.execute('INSERT INTO reserve_rebook_attempts VALUES(?,?,?,?,?,?,?,?,?,?)',
                    ('9'*32,scope,'1'*32,json.dumps(target),json.dumps(original),'write','sending',0,1,1))
        result=broker.dispatch(dict(operation='library_reserve',arguments=EXACT,scope=task['session_id']))
        assert result['status']=='conflict' and result['execution']['status']=='unknown' and 'reserve' not in calls
        assert not is_existing_booking_scope(tmp_path,task['session_id'])
        with broker.library._db() as db:
            assert json.loads(db.execute('SELECT result FROM operations WHERE identity=?',('1'*32,)).fetchone()[0])==original
            if sending:assert db.execute('SELECT state FROM reserve_rebook_attempts WHERE identity=?',('9'*32,)).fetchone()[0]=='sending'
    finally:broker.vault.close()
