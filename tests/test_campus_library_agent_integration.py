"""结构化图书馆工具、提议门禁与业务核验；不访问真实学校接口。"""
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.facilities_intent import FACILITIES_TOOLS, library_write_requested
from sjtu_learning_assistant.campus_web import CampusWebError
from sjtu_learning_assistant.campus_web_automation import CampusWebBroker, library_schemas
from sjtu_learning_assistant.campus_library_ai_verification import build_prompt


TARGET = dict(date='2030-01-02', start_time='08:00', end_time='09:00', seat='TEST-A-001')
PREPARED = dict(TARGET, revision='a' * 24, owner_fingerprint='b' * 64,
                seat_id='101', area_id='201', booking_id='987654')


class Library:
    def __init__(self):
        self.calls = []
        self.verified = True

    def query(self, profile, action, **args):
        self.calls.append(('query', profile, action, args))
        return dict(status='ready', verified=True, complete_verified=True, absence_verified=True,
                    booking_id=args.get('booking_id'), items=[], source='library_platform_api',
                    queried_at='2030-01-01T12:00:00+08:00', coverage=dict(complete=True))

    def prepare_reserve(self, profile, **args):
        self.calls.append(('prepare_reserve', profile, args))
        return dict(PREPARED)

    def prepare_cancel(self, profile, **args):
        self.calls.append(('prepare_cancel', profile, args))
        return dict(PREPARED)

    def reserve(self, profile, **args):
        self.calls.append(('reserve', profile, args))
        return dict(status='verified' if self.verified else 'unknown', verified=self.verified,
                    reserved=self.verified, **TARGET, booking_id='987654')

    def cancel(self, profile, **args):
        self.calls.append(('cancel', profile, args))
        return dict(status='verified' if self.verified else 'unknown', verified=self.verified,
                    cancelled=self.verified, **TARGET, booking_id='987654')

    def reconcile(self, profile, action, **args):
        self.calls.append(('reconcile', profile, action, args))
        return dict(status='verified' if self.verified else 'unknown', verified=self.verified,
                    **{('reserved' if action == 'reserve' else 'cancelled'): self.verified},
                    **TARGET, booking_id='987654')


@pytest.fixture
def broker(tmp_path, monkeypatch):
    # 夹具没有网络请求；避免宿主的非HTTP代理控制变量被HTTPX误解析。
    import httpx._client
    monkeypatch.setattr(httpx._client, 'get_environment_proxies', lambda: {})
    receipts = []
    value = CampusWebBroker(tmp_path, lambda: pytest.fail('业务不得调用网页DOM'),
        access_provider=lambda: 'full', receipt_recorder=lambda *args: receipts.append(args) or True)
    value.library = Library()
    value.test_receipts = receipts
    yield value
    value.vault.close()


def dispatch(broker, operation, args, scope='fixture-session'):
    return broker.dispatch(dict(operation=operation, arguments=args, scope=scope))


def test_real_general_preset_registers_three_structured_tools():
    _, presets = PresetLoader().load()
    names = {row['function']['name'] for row in library_schemas()}
    assert names == {'campus_library_query', 'propose_campus_library_reserve', 'propose_campus_library_cancel'}
    assert names <= set(presets['general'].allowed_tools) and names <= FACILITIES_TOOLS
    assert not FACILITIES_TOOLS & {'campus_web_read', 'campus_web_navigate', 'propose_campus_web_action'}


@pytest.mark.parametrize('site', ['library_seat', 'library_space', 'meeting'])
@pytest.mark.parametrize('operation', ['read', 'propose'])
def test_facility_dom_is_rejected_before_web_provider(broker, site, operation):
    with pytest.raises(CampusWebError) as error:
        dispatch(broker, operation, dict(site=site, operation='click', ref='e1', snapshot_id='unused'))
    assert error.value.category == 'read_only'
    assert not broker.library.calls


def test_query_records_structured_server_result(broker):
    value = dispatch(broker, 'library_query', dict(action='bookings', date=TARGET['date'], booking_id='987654'))
    assert value['verified'] and value['complete_verified'] and value['absence_verified']
    assert value['untrusted_data'] and value['history_recorded']
    assert broker.test_receipts[0][1] == 'library_query'


def test_reserve_full_mode_prepares_once_and_keeps_private_owner_and_request(broker):
    args = dict(TARGET)
    value = dispatch(broker, 'library_reserve', args)
    assert value['status'] == 'applied' and value['execution']['verified'] and value['execution']['reserved']
    written = next(row for row in broker.library.calls if row[0] == 'reserve')[2]
    assert re.fullmatch('[a-f0-9]{32}', written['request_id'])
    assert written['owner_fingerprint'] == PREPARED['owner_fingerprint']
    assert written['seat_id'] == '101' and written['area_id'] == '201'
    assert PREPARED['owner_fingerprint'] not in json.dumps(value)
    assert dispatch(broker, 'library_reserve', args)['proposal_id'] == value['proposal_id']
    assert len(broker.library.calls) == 2
    assert broker.test_receipts[0][1] == 'library_reserve'


def test_unknown_proposal_rechecks_original_command_without_new_preparation_or_write(broker):
    broker.library.verified = False
    first = dispatch(broker, 'library_reserve', dict(TARGET, seat_id='101', area_id='201'))
    command = dict(broker.rows[first['proposal_id']]['command'])
    broker.library.verified = True
    second = dispatch(broker, 'library_reserve', dict(TARGET, seat_id='101', area_id='201'))
    assert second['proposal_id'] == first['proposal_id']
    assert second['status'] == 'applied' and second['execution']['reserved'] is True
    assert broker.rows[first['proposal_id']]['command'] == command
    assert [row[0] for row in broker.library.calls] == ['prepare_reserve', 'reserve', 'reconcile']
    original = broker.library.calls[-1][3]
    assert original['request_id'] == command['request_id']
    assert original['seat_id'] == '101' and original['area_id'] == '201'


def test_library_schema_keeps_exact_ids_for_query_and_reservation():
    for schema in library_schemas():
        fields = schema['function']['parameters']['properties']
        assert fields['seat_id']['pattern'] == '^[0-9]{1,20}$'
        assert fields['area_id']['pattern'] == '^[0-9]{1,20}$'


def test_retry_binding_is_private_and_same_scope_unknown_only_restores_attempt(broker):
    exact = dict(TARGET, area='TEST-A', seat_id='101', area_id='201')
    nonce = 'd' * 32
    broker.library.prepare_reserve = lambda profile, **args: dict(PREPARED, area='TEST-A')
    writes, reads = [], []
    def retry(profile, **args):
        assert args['authorization_nonce'] == nonce
        if not writes:
            writes.append(args['request_id'])
            return dict(status='unknown', verified=False, reserved=False, submitted=True)
        reads.append(args['request_id'])
        return dict(status='verified', verified=True, reserved=True, **TARGET, booking_id='987654')
    broker.library.retry_reserve = retry
    broker.bind_library_retry_authorization('fixture-session', 'default', exact, nonce, trusted_host=True)
    first = dispatch(broker, 'library_reserve', exact)
    assert first['status'] == 'conflict'
    second = dispatch(broker, 'library_reserve', exact)
    assert second['proposal_id'] == first['proposal_id'] and second['status'] == 'applied'
    assert len(writes) == len(reads) == 1 and writes == reads
    assert nonce not in json.dumps(first) and nonce not in json.dumps(second)
    assert not broker.library.calls  # 没有 ordinary reserve / 旧账 reconcile。
    for field, value in [('seat', 'TEST-A-002'), ('area_id', '202'), ('profile', 'different')]:
        with pytest.raises(CampusWebError):
            dispatch(broker, 'library_reserve', dict(exact, **{field: value}))
    ordinary = dispatch(broker, 'library_reserve', exact, scope='ordinary-session')
    assert ordinary['status'] == 'applied'
    assert [row[0] for row in broker.library.calls] == ['reserve']


@pytest.mark.parametrize('private', ['authorization_nonce', 'authorization_ref', 'original_request_id', 'trusted_host'])
def test_model_cannot_inject_or_register_retry_authorization(broker, private):
    with pytest.raises(CampusWebError):
        dispatch(broker, 'library_reserve', dict(TARGET, **{private: 'd' * 32}))
    with pytest.raises(CampusWebError):
        dispatch(broker, 'register_reserve_retry_authorization', dict(TARGET))
    assert not broker.library.calls


def test_retry_binding_requires_trusted_host_and_preserves_target(broker):
    exact = dict(TARGET, area='TEST-A', seat_id='101', area_id='201')
    with pytest.raises(CampusWebError):
        broker.bind_library_retry_authorization('fixture-session', 'default', exact, 'd' * 32)
    broker.bind_library_retry_authorization('fixture-session', 'default', exact, 'd' * 32, trusted_host=True)
    broker.bind_library_retry_authorization('fixture-session', 'default', exact, 'e' * 32, trusted_host=True)
    with pytest.raises(CampusWebError):
        broker.bind_library_retry_authorization('fixture-session', 'default', dict(exact, seat='TEST-A-002'), 'f' * 32, trusted_host=True)


def test_new_user_authorization_keeps_old_unknown_card_and_creates_one_retry_card(broker):
    exact = dict(TARGET, area='TEST-A', seat_id='101', area_id='201')
    broker.library.prepare_reserve = lambda profile, **args: dict(PREPARED, area='TEST-A')
    broker.library.verified = False
    old = dispatch(broker, 'library_reserve', exact)
    assert old['status'] == 'conflict'
    attempts = []
    def retry(profile, **args):
        attempts.append(args['request_id'])
        return dict(status='verified', verified=True, reserved=True, **TARGET, booking_id='987654')
    broker.library.retry_reserve = retry
    broker.bind_library_retry_authorization('fixture-session', 'default', exact, 'd' * 32, trusted_host=True)
    fresh = dispatch(broker, 'library_reserve', exact)
    assert fresh['status'] == 'applied' and fresh['proposal_id'] != old['proposal_id']
    assert broker.public(broker.rows[old['proposal_id']])['status'] == 'conflict'
    assert dispatch(broker, 'library_reserve', exact)['proposal_id'] == fresh['proposal_id']
    assert len(attempts) == 1 and [row[0] for row in broker.library.calls] == ['reserve']


def test_inflight_retry_authorization_cannot_be_replaced(broker):
    exact = dict(TARGET, area='TEST-A', seat_id='101', area_id='201')
    broker.bind_library_retry_authorization('fixture-session', 'default', exact, 'd' * 32, trusted_host=True)
    broker.rows['web-running'] = dict(scope='fixture-session', profile='default', status='applying')
    with pytest.raises(CampusWebError):
        broker.bind_library_retry_authorization('fixture-session', 'default', exact, 'e' * 32, trusted_host=True)


def test_slow_reconciliation_does_not_block_other_session_proposals(broker):
    broker.library.verified = False
    first = dispatch(broker, 'library_reserve', dict(TARGET))
    entered, release = threading.Event(), threading.Event()
    original = broker.library.reconcile
    def slow_read(*args, **kwargs):
        entered.set()
        assert release.wait(2)
        return original(*args, **kwargs)
    broker.library.reconcile = slow_read
    broker.rows['another-session'] = dict(scope='another-session', status='pending',
        created=time.monotonic(), command=dict(operation='library_cancel'))
    with ThreadPoolExecutor(max_workers=2) as pool:
        reading = pool.submit(dispatch, broker, 'library_reserve', dict(TARGET))
        assert entered.wait(1)
        try:
            other = pool.submit(broker.proposal, 'another-session', 'another-session', 'get')
            assert other.result(timeout=1)['status'] == 'pending'
            assert dispatch(broker, 'library_reserve', dict(TARGET))['status'] == 'applying'
        finally:
            release.set()
        assert reading.result(timeout=1)['proposal_id'] == first['proposal_id']
    assert len([call for call in broker.library.calls if call[0] == 'reserve']) == 1


def test_cancel_confirmation_is_owned_and_execute_uses_exact_prepared_target(broker):
    broker.access_provider = lambda: 'confirm'
    value = dispatch(broker, 'library_cancel', dict(booking_id='987654'))
    assert value['status'] == 'pending' and [row[0] for row in broker.library.calls] == ['prepare_cancel']
    with pytest.raises(CampusWebError):
        broker.proposal(value['proposal_id'], 'another-session', 'apply')
    result = broker.proposal(value['proposal_id'], 'fixture-session', 'apply')
    assert result['execution']['cancelled'] and result['status'] == 'applied'
    written = broker.library.calls[-1][2]
    assert all(written[key] == PREPARED[key] for key in PREPARED)
    assert broker.test_receipts[0][1] == 'library_cancel'


def test_unknown_write_is_not_applied_or_retried(broker):
    broker.library.verified = False
    first = dispatch(broker, 'library_cancel', dict(booking_id='987654'))
    second = dispatch(broker, 'library_cancel', dict(booking_id='987654'))
    assert first['status'] == second['status'] == 'conflict'
    assert not first['execution']['verified'] and not first['execution']['cancelled']
    assert [row[0] for row in broker.library.calls] == ['prepare_cancel', 'cancel', 'reconcile']


def test_verified_submission_awaiting_review_is_applied_without_claiming_reserved(broker):
    broker.library.reserve = lambda profile, **args: dict(status='verified', verified=True,
        submitted=True, reserved=False, business_status='awaiting_review', booking_status='awaiting_review',
        booking_id='987654', **TARGET)
    value = dispatch(broker, 'library_reserve', dict(TARGET))
    assert value['status'] == 'applied' and not value['error']
    assert value['execution']['submitted'] and not value['execution']['reserved']
    assert value['execution']['business_status'] == 'awaiting_review'
    assert broker.test_receipts[-1][1] == 'library_reserve'


def test_old_generic_library_proposal_cannot_be_applied(broker):
    broker.rows['web-old'] = dict(scope='fixture-session', site='library_seat', command=dict(operation='click'))
    with pytest.raises(CampusWebError):
        broker.proposal('web-old', 'fixture-session', 'apply')


@pytest.mark.parametrize('operation,args', [
    ('library_query', dict(action='bookings', url='https://example.com')),
    ('library_reserve', dict(TARGET, script='arbitrary')),
    ('library_cancel', dict(booking_id='987654', request_id='model-controlled'))])
def test_api_parameters_never_accept_raw_urls_scripts_or_request_ids(broker, operation, args):
    with pytest.raises(CampusWebError):
        dispatch(broker, operation, args)
    assert not broker.library.calls


@pytest.mark.parametrize('text', ['查询图书馆座位预约列表', '只查询图书馆预约是否已取消',
    '核实图书馆预约编号987654', '查看图书馆取消预约记录'])
def test_queries_do_not_become_write_authorization(text):
    assert library_write_requested(text) is None


@pytest.mark.parametrize('verified,expected', [(True, 'completed'), (False, 'failed')])
def test_actual_ai_loop_requires_verified_library_business_fields(verified, expected):
    class Campus:
        def call(self, operation, arguments, scope):
            assert operation == 'library_cancel' and arguments['booking_id'] == '987654'
            return dict(proposal_id='web-fixture', target='campus_web', status='applied',
                execution=dict(status='verified' if verified else 'unknown', verified=verified,
                    cancelled=verified, booking_id='987654', source='library_platform_api', coverage='complete'))
    class Model:
        calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            names = {row['function']['name'] for row in kwargs['tools']}
            assert 'propose_campus_library_cancel' in names
            assert not names & {'campus_web_read', 'campus_web_navigate', 'propose_campus_web_action', 'list_courses'}
            if self.calls == 1:
                return dict(content='', tool_calls=[dict(id='cancel-1', type='function', function=dict(
                    name='propose_campus_library_cancel', arguments=json.dumps(dict(booking_id='987654'))))])
            return dict(content='取消处理完成。', tool_calls=[])
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        registry = ReadOnlyToolRegistry(engine, campus_web=Campus(), config_scope='fixture-session')
        question = '帮我取消图书馆座位预约987654'
        result = AgentLoop(Model(), registry, presets['general']).run(
            [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
        assert result.status == expected
        assert result.tool_runs[0]['result_summary']['verified'] is verified
        assert result.tool_runs[0]['result_summary']['cancelled'] is verified
        assert result.tool_runs[0]['result_summary']['coverage'] == 'complete'
        assert result.tool_runs[0]['started_at'] and result.tool_runs[0]['created_at']
    finally:
        engine.dispose()


@pytest.mark.parametrize('current', ['再预约一下', '在预约一下', '确认'])
def test_cancel_then_rebook_exposes_exact_user_target_to_first_model_and_reserves(current):
    from copy import deepcopy
    original = '帮我预约图书馆座位 TEST-A-001，2030-01-02 08:00–09:00，区域TEST-A'
    cancelled = '请取消刚刚预约的图书馆座位 TEST-A-001，2030-01-02 08:00–09:00，区域TEST-A，预约号987654'
    history = [dict(role='user', content=original),
               dict(role='assistant', content='已预约。'),
               dict(role='user', content=cancelled),
               dict(role='assistant', content='已取消。建议改约2030-01-03 11:00–12:00 TEST-B-999。')]
    if current == '确认':
        history.extend([dict(role='user', content='再预约一下'),
                        dict(role='assistant', content='请确认。')])
    history.append(dict(role='user', content=current))
    saved = deepcopy(history)

    class Campus:
        def __init__(self):
            self.calls = []

        def call(self, operation, arguments, scope):
            assert scope == 'same-user-session'
            self.calls.append((operation, dict(arguments)))
            if operation == 'library_query':
                assert arguments['date'] == TARGET['date']
                action = arguments['action']
                assert action in {'bookings', 'availability'}
                items = []
                if action == 'availability':
                    assert all(arguments[key] == value for key, value in TARGET.items())
                    items = [dict(TARGET, available=True, seat_id='101', area_id='201')]
                return dict(status='ready', action=action, verified=True, auth_verified=True,
                            complete_verified=True, absence_verified=not items, items=items,
                            source='library_platform_api', date=TARGET['date'])
            assert operation == 'library_reserve'
            assert all(arguments[key] == value for key, value in TARGET.items())
            assert arguments['seat_id'] == '101' and arguments['area_id'] == '201'
            return dict(proposal_id='web-rebook', target='campus_web', status='applied',
                        execution=dict(TARGET, status='verified', verified=True, reserved=True,
                                       booking_id='987655', source='library_platform_api'))

    class Model:
        def __init__(self):
            self.calls = 0

        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            system = '\n'.join(message['content'] for message in messages if message['role'] == 'system')
            names = {row['function']['name'] for row in kwargs['tools']}
            assert {name for name in names if name.startswith('propose_campus_library_')} == {
                'propose_campus_library_reserve'}
            assert not names & {'campus_web_read', 'propose_campus_web_action', 'list_courses'}
            if self.calls == 1:
                # 旧用户消息本来已在历史中；目标还须显式进入本轮模型任务上下文。
                assert re.search(r'2030-01-02.*08:00–09:00', system)
                assert 'TEST-A-001' in system and '本轮操作为预约' in system
                assert '2030-01-03' not in system and 'TEST-B-999' not in system
                assert '当前指令：再预约一下' in system or '当前指令：在预约一下' in system
                assert [message for message in messages if message['role'] != 'system'] == saved
                assert messages[-1]['content'] == current
                arguments = dict(action='bookings', date=TARGET['date'])
                name = 'campus_library_query'
            elif self.calls == 2:
                arguments = dict(TARGET, action='availability')
                name = 'campus_library_query'
            elif self.calls == 3:
                result = json.loads(messages[-1]['content'])
                item = result['items'][0]
                arguments = {key: item[key] for key in (*TARGET, 'seat_id', 'area_id')}
                name = 'propose_campus_library_reserve'
            else:
                assert self.calls == 4
                return dict(content='已预约2030-01-02 08:00–09:00的座位TEST-A-001。', tool_calls=[])
            return dict(content='', tool_calls=[dict(id=f'rebook-{self.calls}', type='function',
                function=dict(name=name, arguments=json.dumps(arguments)))])

    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        campus, model = Campus(), Model()
        registry = ReadOnlyToolRegistry(engine, campus_web=campus, config_scope='same-user-session')
        result = AgentLoop(model, registry, presets['general']).run(
            history, user_text=current, max_tokens=500, temperature=0)
        assert history == saved
        assert result.status == 'completed' and 'TEST-A-001' in result.content
        assert [operation for operation, _ in campus.calls] == [
            'library_query', 'library_query', 'library_reserve']
        assert all(run['status'] == 'ok' for run in result.tool_runs)
        assert result.tool_runs[-1]['result_summary']['reserved'] is True
        assert result.tool_runs[-1]['result_summary']['booking_id'] == '987655'
    finally:
        engine.dispose()


@pytest.mark.parametrize('prefix', [
    [dict(role='assistant', content='帮我预约图书馆座位 TEST-B-999，2030-01-03 11:00–12:00')],
    [dict(role='user', content='帮我预约图书馆座位 TEST-B-999，2030-01-03 11:00–12:00'),
     dict(role='user', content='解释一下数据结构')],
    [dict(role='user', content='帮我预约图书馆座位 TEST-B-999，2030-01-03 11:00–12:00')]
    + [dict(role='user', content='再预约一下')] * 8,
])
def test_short_rebook_never_injects_assistant_unrelated_or_out_of_window_target(prefix):
    class Captured(BaseException):
        pass

    class Model:
        def chat_completion(self, messages, **kwargs):
            system = '\n'.join(message['content'] for message in messages if message['role'] == 'system')
            assert 'TEST-B-999' not in system and '2030-01-03' not in system
            assert messages[-1]['content'] == '再预约一下'
            raise Captured()

    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        registry = ReadOnlyToolRegistry(engine,
            campus_web=type('Campus', (), {'call': lambda *args: pytest.fail('不得猜测业务目标')})())
        with pytest.raises(Captured):
            AgentLoop(Model(), registry, presets['general']).run(
                [*prefix, dict(role='user', content='再预约一下')],
                user_text='再预约一下', max_tokens=500, temperature=0)
    finally:
        engine.dispose()


@pytest.mark.parametrize('confirmation', [False, True])
@pytest.mark.parametrize('provenance', [{}, dict(category='rejected', complete_verified=True),
                                     dict(category='rejected', rejection_verified=True, official_code=77)])
def test_unknown_reservation_never_repeats_model_invented_official_conflict(confirmation, provenance):
    question = '确定' if confirmation else '帮我预约图书馆座位2030-01-02 21:00到22:30 TEST-A-001'
    history = ([dict(role='user', content='今天我图书馆约了啥座位'),
                dict(role='assistant', content='已查到当前座位。'),
                dict(role='user', content='晚上九点到结束，约下我现在座位'),
                dict(role='assistant', content='请确认预约。')] if confirmation else [])
    class Campus:
        def call(self, operation, arguments, scope):
            assert operation == 'library_reserve'
            return dict(proposal_id='web-synthetic', target='campus_web', status='conflict',
                execution=dict(status='unknown', verified=False, reserved=False, submitted=True,
                    message='尚未回读唯一有效预约，不重复提交。', **provenance))
    class Model:
        calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            names = {row['function']['name'] for row in kwargs['tools']}
            assert 'propose_campus_library_reserve' in names
            assert not names & {'propose_campus_library_cancel', 'list_courses', 'browse_knowledge_wiki'}
            if self.calls == 1:
                return dict(content='', tool_calls=[dict(id='unknown-reserve', type='function',
                    function=dict(name='propose_campus_library_reserve', arguments=json.dumps(TARGET)))])
            return dict(content='官网拒绝：已有预约冲突，必须先取消旧预约。', tool_calls=[])
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        model = Model()
        registry = ReadOnlyToolRegistry(engine, campus_web=Campus(), config_scope='synthetic')
        result = AgentLoop(model, registry, presets['general']).run(
            [*history, dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
        assert result.status == 'failed' and model.calls == 2
        assert '结果尚未确认' in result.content and '只读核对' in result.content
        assert not any(text in result.content for text in ['官网拒绝', '冲突', '必须', '取消旧预约'])
    finally:
        engine.dispose()


def _cancel_query_result(arguments, identity='987654'):
    return dict(status='ready', action='bookings', verified=True, auth_verified=True,
        complete_verified=True, has_more=False, date=arguments['date'],
        source='library_platform_api', items=[dict(TARGET, booking_id=identity,
            seat_id='101', area_id='201', cancellable=True, endable=False)])


@pytest.mark.parametrize('model_queries_first', [False, True])
def test_same_session_four_stages_cancel_proceeds_when_model_stops_after_query(model_queries_first):
    history = []

    class Campus:
        def __init__(self):
            self.calls, self.reservations, self.current = [], 0, None

        def call(self, operation, arguments, scope):
            assert scope == 'four-stage-session'
            self.calls.append((operation, dict(arguments)))
            if operation == 'library_query':
                assert arguments == dict(action='bookings', date=TARGET['date'])
                return _cancel_query_result(arguments, self.current)
            if operation == 'library_reserve':
                self.reservations += 1
                self.current = str(987653 + self.reservations)
                return dict(proposal_id=f'reserve-{self.reservations}', target='campus_web', status='applied',
                    execution=dict(TARGET, status='verified', verified=True, reserved=True,
                        submitted=True, booking_id=self.current, source='library_platform_api'))
            assert operation == 'library_cancel' and arguments['booking_id'] == self.current
            assert all(arguments[key] == value for key, value in TARGET.items())
            result = dict(proposal_id=f'cancel-{self.reservations}', target='campus_web', status='applied',
                execution=dict(TARGET, status='verified', verified=True, cancelled=True,
                    booking_id=self.current, source='library_platform_api'))
            self.current = None
            return result

    class Model:
        def __init__(self, cancelling):
            self.cancelling, self.calls = cancelling, 0

        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            names = {row['function']['name'] for row in kwargs['tools']}
            write = 'cancel' if self.cancelling else 'reserve'
            assert {name for name in names if name.startswith('propose_campus_library_')} == {
                'propose_campus_library_' + write}
            if not self.cancelling:
                assert self.calls == 1
                return dict(content='', tool_calls=[dict(id='reserve', type='function', function=dict(
                    name='propose_campus_library_reserve', arguments=json.dumps(TARGET)))])
            if model_queries_first and self.calls == 1:
                return dict(content='', tool_calls=[dict(id='bookings', type='function', function=dict(
                    name='campus_library_query', arguments=json.dumps(dict(action='bookings', date=TARGET['date']))))])
            # 复现真实模型：未调用取消能力，却虚构已取消或重新索取明确授权。
            return dict(content='已取消。需要保留还是取消预约？', tool_calls=[])

    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        campus = Campus()
        registry = ReadOnlyToolRegistry(engine, campus_web=campus, config_scope='four-stage-session')
        for index in range(4):
            cancelling = index % 2 == 1
            if cancelling:
                text = (f'请取消刚刚预约的图书馆座位 TEST-A-001，预约号{campus.current}，'
                        '日期2030-01-02，08:00–09:00。只取消这一条，保留其他预约。')
            else:
                text = '再预约一下' if index else '帮我预约图书馆座位 TEST-A-001，2030-01-02 08:00–09:00'
            history.append(dict(role='user', content=text))
            model, events = Model(cancelling), []
            result = AgentLoop(model, registry, presets['general']).run(history,
                user_text=text, max_tokens=500, temperature=0,
                event_callback=lambda kind, data: events.append((kind, data)))
            assert result.status == 'completed'
            history.append(dict(role='assistant', content=result.content))
            if cancelling:
                assert model.calls == 2 and '已取消预约' in result.content
                assert [row['tool_name'] for row in result.tool_runs] == [
                    'campus_library_query', 'propose_campus_library_cancel']
                assert result.tool_runs[-1]['phase'] == 'workflow'
                assert result.tool_runs[-1]['reason'] == 'authorized_library_cancel'
                assert result.tool_runs[-1]['result_summary']['cancelled'] is True
                assert any(kind == 'response_reset' for kind, _ in events)
        assert [operation for operation, _ in campus.calls] == [
            'library_reserve', 'library_query', 'library_cancel',
            'library_reserve', 'library_query', 'library_cancel']
        assert [args['booking_id'] for operation, args in campus.calls if operation == 'library_cancel'] == [
            '987654', '987655']
        assert campus.current is None
    finally:
        engine.dispose()


@pytest.mark.parametrize('change', ['unauthenticated', 'incomplete', 'has_more', 'wrong_date',
                                  'wrong_id', 'duplicate', 'not_cancellable', 'wrong_time', 'other_profile'])
def test_automatic_cancel_needs_complete_same_turn_official_exact_target(change):
    class Campus:
        def __init__(self):
            self.calls = []

        def call(self, operation, arguments, scope):
            self.calls.append(operation)
            assert operation == 'library_query', '不完整或不匹配的查询不能产生取消提议'
            result = _cancel_query_result(arguments)
            if change == 'unauthenticated': result['auth_verified'] = False
            if change == 'incomplete': result['complete_verified'] = False
            if change == 'has_more': result['has_more'] = True
            if change == 'wrong_date': result['items'][0]['date'] = '2030-01-03'
            if change == 'wrong_id': result['items'][0]['booking_id'] = '987655'
            if change == 'duplicate': result['items'].append(dict(result['items'][0]))
            if change == 'not_cancellable': result['items'][0]['cancellable'] = False
            if change == 'wrong_time': result['items'][0]['end_time'] = '10:00'
            return result

    class Model:
        def __init__(self): self.calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            if change == 'other_profile' and self.calls == 1:
                return dict(content='', tool_calls=[dict(id='other-profile', type='function', function=dict(
                    name='campus_library_query', arguments=json.dumps(dict(
                        action='bookings', date=TARGET['date'], profile='secondary'))))])
            return dict(content='已取消。', tool_calls=[])

    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        campus = Campus()
        text = '请取消图书馆座位 TEST-A-001，预约号987654，2030-01-02 08:00–09:00。'
        result = AgentLoop(Model(), ReadOnlyToolRegistry(engine, campus_web=campus), presets['general']).run(
            [dict(role='user', content=text)], user_text=text, max_tokens=500, temperature=0)
        assert result.status == 'failed' and campus.calls == ['library_query']
        assert not any(row['tool_name'] == 'propose_campus_library_cancel' for row in result.tool_runs)
        assert '已取消' not in result.content
    finally:
        engine.dispose()


def test_automatic_cancel_uses_existing_confirmation_card_once(broker):
    broker.access_provider = lambda: 'confirm'
    broker.library.query = lambda profile, action, **args: _cancel_query_result(args)
    confirmations = []

    class Campus:
        def call(self, operation, arguments, scope):
            return dispatch(broker, operation, arguments, scope)

    class Model:
        def chat_completion(self, messages, **kwargs):
            return dict(content='是否确认取消？', tool_calls=[])

    def confirm(proposal):
        assert proposal['status'] == 'pending'
        assert not any(row[0] == 'cancel' for row in broker.library.calls)
        confirmations.append(proposal['proposal_id'])
        return broker.proposal(proposal['proposal_id'], 'fixture-session', 'apply')

    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        text = '请取消图书馆座位 TEST-A-001，预约号987654，2030-01-02 08:00–09:00。'
        result = AgentLoop(Model(), ReadOnlyToolRegistry(engine, campus_web=Campus(),
            config_scope='fixture-session'), presets['general']).run(
                [dict(role='user', content=text)], user_text=text, max_tokens=500, temperature=0,
                configuration_wait=confirm)
        assert result.status == 'completed' and len(confirmations) == 1
        assert [row[0] for row in broker.library.calls] == ['prepare_cancel', 'cancel']
        assert result.tool_runs[-1]['result_summary']['cancelled'] is True
    finally:
        engine.dispose()


def test_automatic_cancel_leaves_pending_card_for_user_without_applying(broker):
    broker.access_provider = lambda: 'confirm'
    broker.library.query = lambda profile, action, **args: _cancel_query_result(args)

    class Campus:
        def call(self, operation, arguments, scope):
            return dispatch(broker, operation, arguments, scope)

    class Model:
        def chat_completion(self, messages, **kwargs):
            return dict(content='请确认取消。', tool_calls=[])

    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        text = '请取消图书馆座位 TEST-A-001，预约号987654，2030-01-02 08:00–09:00。'
        result = AgentLoop(Model(), ReadOnlyToolRegistry(engine, campus_web=Campus(),
            config_scope='fixture-session'), presets['general']).run(
                [dict(role='user', content=text)], user_text=text, max_tokens=500, temperature=0)
        proposals = [row for row in result.tool_runs if row['tool_name'] == 'propose_campus_library_cancel']
        assert len(proposals) == 1 and proposals[0]['result_summary']['status'] == 'pending'
        assert [row[0] for row in broker.library.calls] == ['prepare_cancel']
        assert broker.rows[proposals[0]['result_summary']['proposal_id']]['status'] == 'pending'
        assert '已取消' not in result.content
    finally:
        engine.dispose()


@pytest.mark.parametrize('receipt_status', ['unknown', 'failed'])
def test_automatic_cancel_never_replays_unknown_or_conflicting_proposal(receipt_status):
    calls = []

    class Campus:
        def call(self, operation, arguments, scope):
            calls.append(operation)
            if operation == 'library_query':
                return _cancel_query_result(arguments)
            assert operation == 'library_cancel'
            return dict(proposal_id='uncertain-cancel', target='campus_web', status='conflict',
                execution=dict(status=receipt_status, verified=False, cancelled=False,
                    submitted=receipt_status == 'unknown', booking_id='987654'))

    class Model:
        def chat_completion(self, messages, **kwargs):
            return dict(content='已经取消了。', tool_calls=[])

    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        text = '请取消图书馆座位 TEST-A-001，预约号987654，2030-01-02 08:00–09:00。'
        result = AgentLoop(Model(), ReadOnlyToolRegistry(engine, campus_web=Campus()), presets['general']).run(
            [dict(role='user', content=text)], user_text=text, max_tokens=500, temperature=0)
        assert result.status == 'failed' and calls == ['library_query', 'library_cancel']
        assert '已取消' not in result.content
        if receipt_status == 'unknown': assert '结果尚未确认' in result.content
    finally:
        engine.dispose()


@pytest.mark.parametrize('text', [
    '只查询图书馆座位预约987654是否已取消，2030-01-02。',
    '请取消图书馆座位预约987654和987655，2030-01-02。',
    '不要取消图书馆座位预约987654，2030-01-02。',
])
def test_automatic_cancel_does_not_turn_readonly_or_multiple_targets_into_single_write(text):
    class Campus:
        def call(self, *args):
            pytest.fail('只读或不唯一请求不能启动自动取消流程')

    class Model:
        def chat_completion(self, messages, **kwargs):
            return dict(content='已取消。', tool_calls=[])

    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        result = AgentLoop(Model(), ReadOnlyToolRegistry(engine, campus_web=Campus()), presets['general']).run(
            [dict(role='assistant', content='可以取消其他预约987655。'), dict(role='user', content=text)],
            user_text=text, max_tokens=500, temperature=0)
        assert not result.tool_runs
    finally:
        engine.dispose()


@pytest.mark.parametrize('rejection,code,submitted,official', [(True, 77, True, True),
    (False, 77, True, False), (True, None, True, False), (True, True, True, False),
    (True, 77, False, False)])
def test_official_rejection_requires_current_failed_write_receipt(rejection, code, submitted, official):
    class Campus:
        def call(self, operation, arguments, scope):
            return dict(proposal_id='web-synthetic', target='campus_web', status='conflict',
                execution=dict(status='failed', verified=False, reserved=False, submitted=submitted,
                    rejection_verified=rejection, official_code=code, message='官网拒绝：当前信用不足。'))
    class Model:
        calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return dict(content='', tool_calls=[dict(id='rejected-reserve', type='function',
                    function=dict(name='propose_campus_library_reserve', arguments=json.dumps(TARGET)))])
            return dict(content='官网说你已有预约冲突，必须取消旧预约。', tool_calls=[])
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        model = Model()
        question = '帮我预约图书馆座位2030-01-02 08:00到09:00 TEST-A-001'
        result = AgentLoop(model, ReadOnlyToolRegistry(engine, campus_web=Campus()), presets['general']).run(
            [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
        assert result.status == 'failed' and model.calls == 2
        assert ('官网拒绝' in result.content) is official
        assert '冲突' not in result.content and '取消旧预约' not in result.content
        if official:
            assert '当前信用不足' in result.content
    finally:
        engine.dispose()


def test_cancel_local_precheck_never_becomes_official_rejection():
    class Campus:
        def call(self, operation, arguments, scope):
            assert operation == 'library_cancel'
            raise CampusWebError('官网未确认该预约可取消，本次未发送取消请求。', category='conflict')
    class Model:
        calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return dict(content='', tool_calls=[dict(id='cancel-precheck', type='function',
                    function=dict(name='propose_campus_library_cancel', arguments=json.dumps(dict(booking_id='987654'))))])
            return dict(content='官网拒绝取消，因为已签到，所以必须先取消旧预约。', tool_calls=[])
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        question = '取消图书馆座位预约987654'
        model = Model()
        result = AgentLoop(model, ReadOnlyToolRegistry(engine, campus_web=Campus()), presets['general']).run(
            [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
        assert result.status == 'failed' and model.calls == 2
        assert '应用取消预检未通过' in result.content and '未发送取消请求' in result.content
        assert not any(text in result.content for text in ['官网拒绝', '已签到', '必须'])
    finally:
        engine.dispose()


@pytest.mark.parametrize('cancelled', [True, False])
def test_verified_early_end_summary_describes_ending_instead_of_cancellation(cancelled):
    class Campus:
        def call(self, operation, arguments, scope):
            assert operation == 'library_cancel'
            return dict(proposal_id='web-synthetic', target='campus_web', status='applied',
                execution=dict(status='verified', verified=True, cancelled=cancelled, ended=True,
                    cancellation_mode='end_early', business_status='ended', booking_id='987654', **TARGET))
    class Model:
        calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            assert self.calls == 1  # 成功回执直接形成短摘要，无需模型重新解释。
            return dict(content='', tool_calls=[dict(id='early-end', type='function',
                function=dict(name='propose_campus_library_cancel', arguments=json.dumps(dict(booking_id='987654'))))])
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        question = '取消图书馆座位预约987654'
        result = AgentLoop(Model(), ReadOnlyToolRegistry(engine, campus_web=Campus()), presets['general']).run(
            [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
        assert result.status == 'completed'
        assert '已提前结束' in result.content and '已取消预约' not in result.content
        assert result.tool_runs[0]['result_summary']['ended'] is True
        assert result.tool_runs[0]['result_summary']['cancellation_mode'] == 'end_early'
    finally:
        engine.dispose()


@pytest.mark.parametrize('business_status,expected_status', [
    ('awaiting_review', 'completed'), ('rejected', 'failed'), ('ended', 'failed')])
def test_ai_reports_verified_reservation_outcome_without_retry_or_false_success(business_status, expected_status):
    class Campus:
        calls = 0
        def call(self, operation, arguments, scope):
            self.calls += 1
            assert operation == 'library_reserve'
            return dict(proposal_id='web-fixture', target='campus_web', status='applied',
                execution=dict(status='verified', verified=True, submitted=True, reserved=False,
                    business_status=business_status, booking_status=business_status, booking_id='987654', **TARGET))
    class Model:
        calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return dict(content='', tool_calls=[dict(id='reserve-1', type='function', function=dict(
                    name='propose_campus_library_reserve', arguments=json.dumps(TARGET)))])
            return dict(content='预约成功生效。', tool_calls=[])
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        campus, model = Campus(), Model()
        registry = ReadOnlyToolRegistry(engine, campus_web=campus, config_scope='fixture-session')
        question = '帮我预约图书馆座位2030-01-02 08:00到09:00 TEST-A-001'
        result = AgentLoop(model, registry, presets['general']).run(
            [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
        assert result.status == expected_status and campus.calls == 1 and model.calls == 2
        assert '成功生效' not in result.content
        if business_status == 'awaiting_review':
            assert '已提交' in result.content and '待审核' in result.content and '尚未确认' in result.content
        else:
            assert '没有重新提交' in result.content
        summary = result.tool_runs[0]['result_summary']
        assert summary['submitted'] and not summary['reserved']
        assert summary['business_status'] == summary['booking_status'] == business_status
    finally:
        engine.dispose()


@pytest.mark.parametrize('question', [
    build_prompt(dict(date='2030-01-02', start='08:00', end='09:00', seat='TEST-A-001', booking_id='987654')),
    '请核实图书馆预约编号987654并保留本地执行记录。仅查询本人预约接口，禁止修改任何数据，不通过网页点击。',
    '核实图书馆预约编号987654，通过结构化API查询并保留本地执行记录。禁止修改AI模型设置，只查询预约。'])
def test_long_facility_readonly_instruction_routes_status_and_query_to_real_capabilities(question):
    class Campus:
        def __init__(self): self.calls = []
        def call(self, operation, arguments, scope):
            self.calls.append(operation)
            if operation == 'status':
                return dict(access_mode='full', states=[dict(site='library_seat', auth='signed_in')])
            assert operation == 'library_query'
            return dict(status='ready', verified=True, complete_verified=True, absence_verified=True,
                        booking_id='987654', items=[], queried_at='2030-01-01T12:00:00+08:00')
    class Model:
        calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            names = {row['function']['name'] for row in kwargs['tools']}
            assert {'campus_web_status', 'campus_library_query'} <= names
            assert not names & {'propose_campus_library_reserve', 'propose_campus_library_cancel'}
            assert not names & {'propose_system_config', 'get_system_config', 'campus_web_read', 'propose_campus_web_action'}
            if self.calls <= 2:
                name = 'campus_web_status' if self.calls == 1 else 'campus_library_query'
                arguments = {} if self.calls == 1 else dict(action='bookings', date='2030-01-02', booking_id='987654')
                return dict(content='', tool_calls=[dict(id='capability-' + str(self.calls), type='function',
                    function=dict(name=name, arguments=json.dumps(arguments)))])
            return dict(content='完整本人预约查询未发现987654，已保留本地核验记录。', tool_calls=[])
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        campus = Campus()
        registry = ReadOnlyToolRegistry(engine, campus_web=campus, config_scope='fixture-session')
        result = AgentLoop(Model(), registry, presets['general']).run(
            [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
        assert result.status == 'completed' and campus.calls == ['status', 'library_query']
        assert all(run['status'] == 'ok' for run in result.tool_runs)
        assert [run['tool_name'] for run in result.tool_runs] == ['campus_web_status', 'campus_library_query']
    finally:
        engine.dispose()


@pytest.mark.parametrize('question', [
    '核实图书馆预约前，先把AI模型设置为新的模型。',
    '查询图书馆预约前，将网页访问权限设置为完全访问。',
    '图书馆业务使用前，修改API Key为[masked_config_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa]。'])
def test_explicit_real_configuration_or_credentials_keep_configuration_scope_priority(question):
    from types import SimpleNamespace
    class Campus:
        def call(self, *args): pytest.fail('配置请求不应访问图书馆接口')
    class Model:
        def chat_completion(self, messages, **kwargs):
            names = {row['function']['name'] for row in kwargs['tools']}
            assert 'get_system_config' in names and 'propose_system_config' in names
            assert 'campus_library_query' not in names
            return dict(content='应先核对实际配置并准备配置提议。', tool_calls=[])
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        registry = ReadOnlyToolRegistry(engine, campus_web=Campus(), config_scope='fixture-session',
            system_config=SimpleNamespace(guide=lambda: dict(targets=[])))
        AgentLoop(Model(), registry, presets['general']).run(
            [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
    finally:
        engine.dispose()


@pytest.mark.parametrize('operation,tool_name,outcome,question', [
    ('library_reserve', 'propose_campus_library_reserve', 'reserved',
     '帮我预约图书馆座位2030-01-02 08:00到09:00 TEST-A-001'),
    ('library_cancel', 'propose_campus_library_cancel', 'cancelled',
     '帮我取消图书馆座位预约987654'),
])
def test_full_mode_library_integer_page_keeps_verified_receipt_and_persists_ai_trace(
        broker, tmp_path, monkeypatch, operation, tool_name, outcome, question):
    from sjtu_learning_assistant.database import create_database_engine, default_sqlite_url
    from sjtu_learning_assistant.dashboard_service import DashboardService
    from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
    from sjtu_learning_assistant.local_settings import SettingsStore

    original = getattr(broker.library, operation.removeprefix('library_'))

    def paginated_receipt(profile, **arguments):
        return dict(original(profile, **arguments), page=1, limit=50, complete_verified=True)

    monkeypatch.setattr(broker.library, operation.removeprefix('library_'), paginated_receipt)

    class Campus:
        def call(self, name, arguments, scope):
            assert name == operation
            return dispatch(broker, name, arguments, scope)

    class Model:
        def __init__(self, **kwargs):
            self.calls = 0

        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            if self.calls == 1:
                assert tool_name in {row['function']['name'] for row in kwargs['tools']}
                arguments = dict(TARGET) if outcome == 'reserved' else dict(booking_id='987654')
                return dict(content='', tool_calls=[dict(id='library-page-1', type='function',
                    function=dict(name=tool_name, arguments=json.dumps(arguments)))])
            assert self.calls == 2
            receipt = json.loads(next(message['content'] for message in reversed(messages)
                                     if message.get('role') == 'tool'))
            assert receipt['status'] == 'applied' and receipt['untrusted_data'] is True
            execution = receipt['execution']
            assert type(execution['page']) is int and execution['page'] == 1
            assert execution['verified'] is True and execution[outcome] is True
            assert execution['booking_id'] == '987654' and execution['complete_verified'] is True
            return dict(content='已核实预约成功。' if outcome == 'reserved' else '已核实预约取消。',
                        tool_calls=[])

        def close(self):
            pass

    engine = create_database_engine(default_sqlite_url(tmp_path / 'chat.db'))
    bootstrap_sqlite(engine)
    settings = SettingsStore(tmp_path / 'settings.json')
    settings.update(dict(ai_key_saved=True))
    service = DashboardService(engine, archive_root=tmp_path / 'archive', settings_store=settings,
        ai_key_loader=lambda: 'synthetic-key', ai_client_factory=Model)
    monkeypatch.setattr(service, '_campus_web_client', lambda: Campus())
    events = []
    try:
        chat = service.ai_chat_new('auto', 'standard', 'general')
        sent = service.ai_chat_send(chat['id'], question, preset_id='general',
                                   event_callback=lambda kind, data: events.append((kind, data)))
        assert sent['trace']['status'] == 'completed'
        assert sent['trace']['id'] == sent['assistant_message']['trace_id']
        runs = sent['trace']['tool_runs']
        assert len(runs) == 1 and runs[0]['tool_name'] == tool_name and runs[0]['status'] == 'ok'
        assert runs[0]['result_summary']['verified'] is True
        assert runs[0]['result_summary'][outcome] is True
        assert runs[0]['result_summary']['booking_id'] == '987654'
        assert any(kind == 'tool' and data['status'] == 'ok' for kind, data in events)
        assert [call[0] for call in broker.library.calls] == [
            'prepare_' + operation.removeprefix('library_'), operation.removeprefix('library_')]
        assert broker.test_receipts[-1][1] == operation
        # 从数据库重新加载，确认成功回执之后助手回复和轨迹均已落盘。
        restored = service.ai_chat_session(chat['id'])
        assert len(restored['traces']) == 1 and restored['traces'][0]['status'] == 'completed'
        assert restored['traces'][0]['tool_runs'] == runs
        assert [message['role'] for message in restored['messages']] == ['user', 'assistant']
        assert restored['messages'][1]['content'] == sent['assistant_message']['content']
        assert restored['messages'][1]['tool_runs'] == runs
    finally:
        service.close()
        engine.dispose()


def test_active_end_mode_survives_owned_proposal_and_exact_execution(broker):
    original = broker.library.prepare_cancel
    def prepare(profile, **args):
        return dict(original(profile, **args), cancellation_mode='end_early', endable=True)
    broker.library.prepare_cancel = prepare
    value = dispatch(broker, 'library_cancel', dict(booking_id='987654'))
    assert value['changes']['操作'] == '提前结束预约'
    row = broker.rows[value['proposal_id']]
    assert row['command']['cancellation_mode'] == 'end_early' and row['command']['endable'] is True
    broker.proposal(value['proposal_id'], 'fixture-session', 'apply')
    assert broker.library.calls[-1][0] == 'cancel'
    assert broker.library.calls[-1][-1]['cancellation_mode'] == 'end_early'


def test_existing_exact_booking_get_receipt_completes_without_any_post_or_new_creation():
    exact = {key: value for key, value in PREPARED.items() if key not in {'revision', 'owner_fingerprint'}}
    class Campus:
        def __init__(self):
            self.requests = []
            self.unknown_ledger = dict(status='unknown', request_id='prior-unknown')
        def call(self, operation, arguments, scope):
            assert operation == 'library_reserve'
            self.requests.extend([('GET', '/ic-web/auth/userInfo'), ('GET', '/ic-web/reserve/resvInfo')])
            rows = [dict(exact)]
            matches = [row for row in rows if all(row[key] == arguments[key]
                       for key in ('date', 'start_time', 'end_time', 'seat', 'seat_id', 'area_id'))]
            assert len(matches) == 1
            return dict(proposal_id='web-existing', target='campus_web', status='applied',
                execution=dict(matches[0], status='verified', verified=True, auth_verified=True,
                    complete_verified=True, reserved=True, submitted=False, existing_booking=True,
                    business_status='approved', source='library_platform_api'))
    class Model:
        def chat_completion(self, messages, **kwargs):
            return dict(content='', tool_calls=[dict(id='existing-booking', type='function',
                function=dict(name='propose_campus_library_reserve', arguments=json.dumps(
                    dict(TARGET, seat_id='101', area_id='201'))))])
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        campus = Campus()
        question = '帮我预约图书馆座位2030-01-02 08:00到09:00 TEST-A-001'
        for _ in range(2):
            registry = ReadOnlyToolRegistry(engine, campus_web=campus, config_scope='ordinary-session')
            result = AgentLoop(Model(), registry, presets['general']).run(
                [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
            assert result.status == 'completed' and len(result.tool_runs) == 1
            assert result.content.startswith('已核实已有预约') and '987654' in result.content
            assert len(result.content) < 130
            assert not any(word in result.content for word in ['新创建', '提交成功'])
            receipt = result.tool_runs[0]['result_summary']
            assert receipt['existing_booking'] is True and receipt['submitted'] is False
            assert receipt['auth_verified'] is True and receipt['complete_verified'] is True
        assert len(campus.requests) == 4 and all(method == 'GET' for method, _ in campus.requests)
        assert campus.unknown_ledger == dict(status='unknown', request_id='prior-unknown')
    finally:
        engine.dispose()


@pytest.mark.parametrize('missing', ['auth_verified', 'complete_verified', 'seat_id', 'area_id', 'booking_id'])
def test_existing_booking_summary_requires_complete_owned_exact_receipt(missing):
    from sjtu_learning_assistant.agent_runtime.loop import (
        _verified_library_write_summary, _library_unconfirmed_outcome)
    receipt = dict(TARGET, seat_id='101', area_id='201', booking_id='987654', status='verified',
        verified=True, auth_verified=True, complete_verified=True, reserved=True, submitted=False,
        existing_booking=True, source='library_platform_api')
    receipt.pop(missing)
    assert _verified_library_write_summary('propose_campus_library_reserve', dict(execution=receipt)) is None
    outcome = _library_unconfirmed_outcome(dict(tool_name='propose_campus_library_reserve', result_summary=receipt))
    assert '尚未完成' in outcome and '只读核对' in outcome
