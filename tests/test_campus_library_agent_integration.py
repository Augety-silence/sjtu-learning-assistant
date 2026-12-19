"""结构化图书馆工具、提议门禁与业务核验；不访问真实学校接口。"""
import json
import re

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
    assert len(broker.library.calls) == 2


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
