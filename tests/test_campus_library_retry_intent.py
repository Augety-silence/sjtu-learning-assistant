"""真实用户重试授权、原目标恢复和流式任务接线；全部使用隔离账户/数据库。"""
from copy import deepcopy
from datetime import datetime
import json
import sqlite3
import threading
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from sjtu_learning_assistant.campus_library import LibraryService
from sjtu_learning_assistant.campus_library_retry_intent import CampusLibraryRetryIntent
from sjtu_learning_assistant.campus_web import CampusWebError
from sjtu_learning_assistant.dashboard_service import DashboardError, DashboardService
from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
from sjtu_learning_assistant.local_settings import SettingsStore
from sjtu_learning_assistant.models import AIChatMessage, AIChatSession, AITask, Base


@pytest.fixture
def case(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "app.sqlite3"}')
    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        db.add_all(AIChatSession(id=scope, title='隔离验收', model='auto', thinking_depth='standard')
                   for scope in ('session-a', 'session-b'))
        db.add(AIChatMessage(session_id='session-a', sequence=1, role='user', content='请预约原座位'))
    target = dict(date='2026-12-25', start_time='08:00', end_time='09:00', seat='SYN-01',
                  seat_id='100', area='合成东区', area_id='35', revision='a' * 24, owner_fingerprint='b' * 64)
    calls, bindings = [], []
    def rpc(site, profile, command, **kwargs):
        calls.append(deepcopy(command))
        assert command['action'] == 'availability', 'helper只能执行只读预检'
        return dict(status='ready', verified=True, items=[dict(target, available=True)])
    web = SimpleNamespace(status=lambda: dict(states=[dict(site='library_seat', profile='default', phase='loaded')]), rpc=rpc)
    library = LibraryService(tmp_path, lambda: web)
    helper = CampusLibraryRetryIntent(tmp_path, engine, library, lambda *args, **kw: bindings.append((args, kw)),
        now_provider=lambda: datetime(2026, 12, 24, 15, tzinfo=ZoneInfo('Asia/Shanghai')))
    result = dict(status='unknown', verified=False, submitted=True, category='timeout')
    def seed(command=None, identity='1' * 32, scope='session-a', flags=None):
        command = dict(target if command is None else command)
        flags = result if flags is None else flags
        with sqlite3.connect(library.path) as db:
            db.execute('INSERT OR REPLACE INTO operations(identity,scope,result,command) VALUES(?,?,?,?)',
                (identity, library._scope('default', 'reserve', command), json.dumps(flags), json.dumps(command)))
        assert helper.record(scope, 'default', dict(command, operation='library_reserve', request_id='9' * 32), flags)
        return command
    seed()
    def message(text='重试预约', scope='session-a', role='user'):
        with Session(engine) as db, db.begin():
            sequence = int(db.scalar(select(func.max(AIChatMessage.sequence)).where(AIChatMessage.session_id == scope)) or 0) + 1
            row = AIChatMessage(session_id=scope, sequence=sequence, role=role, content=text)
            db.add(row); db.flush()
            return row.id
    yield SimpleNamespace(root=tmp_path, engine=engine, helper=helper, library=library, target=target,
                          calls=calls, bindings=bindings, seed=seed, message=message, result=result)
    engine.dispose()


def test_real_user_uses_scope_identity_and_returns_no_private_authority(case):
    identity = case.message()
    result = case.helper.authorize('session-a', identity, '重试预约')
    assert result == dict(registered=True, **{key: case.target[key] for key in
        ('date', 'start_time', 'end_time', 'seat', 'area', 'seat_id', 'area_id')})
    with sqlite3.connect(case.library.path) as db:
        row = db.execute('SELECT original_identity,authorization_ref,nonce FROM retry_authorizations').fetchone()
    assert row[0] == '1' * 32 and row[0] != '9' * 32
    assert row[1].startswith('library-user-retry-')
    assert row[2] not in json.dumps(result) and case.target['owner_fingerprint'] not in json.dumps(result)
    assert [call['action'] for call in case.calls] == ['availability']
    assert case.bindings[0][1] == {'trusted_host': True}


@pytest.mark.parametrize('scope,role', [('session-b', 'user'), ('session-a', 'assistant')])
def test_assistant_or_other_session_cannot_authorize(case, scope, role):
    identity = case.message(scope=scope, role=role)
    with pytest.raises(CampusWebError):
        case.helper.authorize('session-a', identity, '重试预约')
    assert not case.calls and not case.bindings


def test_nonexistent_or_modified_user_message_cannot_authorize(case):
    identity = case.message('查询预约')
    for attempt in (identity, 999999, str(identity), True):
        with pytest.raises(CampusWebError):
            case.helper.authorize('session-a', attempt, '重试预约')
    assert not case.calls


@pytest.mark.parametrize('text', ['不要重试预约', '不需要重试预约', '仅查询是否能重试预约',
    '只核验重试预约', '取消预约再重试预约', '为什么重试预约失败', '能否重新预约',
    '可以重试预约吗？', '提示“重试预约”是什么意思', '查看预约', '继续'])
def test_negative_query_cancel_or_description_does_not_register(case, text):
    assert case.helper.authorize('session-a', case.message(text), text) is None
    assert not case.calls and not case.bindings


@pytest.mark.parametrize('text', ['重试预约', '请帮我重试预约', '重新预约',
    '重试预约，明天08:00-09:00', '重试预约，座位SYN-01，区域合成东区',
    '重试预约，12月25日早上8-9'])
def test_explicit_unchanged_retry_is_registered(case, text):
    assert case.helper.authorize('session-a', case.message(text), text)['registered']
    assert len(case.bindings) == 1


@pytest.mark.parametrize('text', ['重试今天的预约', '重试预约，2026-12-26', '重试下午8-9的预约',
    '重试预约，改到08:00-09:00', '重试预约，09:00-10:00', '重试预约，座位SYN-02',
    '重试预约，区域合成西区', '重试预约，seat_id=999', '重试预约，area_id=999',
    '重试预约，SYN-02座位', '重试预约 SYN-02', '重试预约，换一个座位', '重试包玉刚馆预约'])
def test_explicit_changed_date_time_or_location_is_rejected(case, text):
    with pytest.raises(CampusWebError):
        case.helper.authorize('session-a', case.message(text), text)
    assert not case.calls and not case.bindings


def test_ambiguous_targets_require_explicit_matching_seat(case):
    case.seed(dict(case.target, seat='SYN-02', seat_id='101'), identity='2' * 32)
    with pytest.raises(CampusWebError):
        case.helper.authorize('session-a', case.message(), '重试预约')
    assert not case.calls
    text = '重试预约，座位SYN-01'
    assert case.helper.authorize('session-a', case.message(text), text)['seat'] == 'SYN-01'


def test_other_session_has_no_candidates(case):
    with pytest.raises(CampusWebError):
        case.helper.authorize('session-b', case.message(scope='session-b'), '重试预约')
    assert not case.calls


def test_old_message_cannot_authorize_newer_operation(case):
    identity = case.message()
    case.seed()
    with pytest.raises(CampusWebError):
        case.helper.authorize('session-a', identity, '重试预约')
    assert not case.calls


def test_persisted_original_survives_helper_reload_and_same_message_is_idempotent(case):
    identity = case.message()
    assert case.helper.authorize('session-a', identity, '重试预约')['registered']
    reloaded = CampusLibraryRetryIntent(case.root, case.engine, case.library, case.helper.binder)
    assert reloaded.authorize('session-a', identity, '重试预约')['registered']
    with sqlite3.connect(case.library.path) as db:
        assert db.execute('SELECT count(*) FROM retry_authorizations').fetchone()[0] == 1
    assert case.bindings[0][0] == case.bindings[1][0]
    second = case.message()
    assert reloaded.authorize('session-a', second, '重试预约')['registered']
    with sqlite3.connect(case.library.path) as db:
        assert db.execute('SELECT count(*) FROM retry_authorizations').fetchone()[0] == 2


@pytest.mark.parametrize('flags', [dict(status='verified', verified=True, reserved=True),
    dict(status='verified', verified=True, submitted=True, reserved=False, business_status='awaiting_review'),
    dict(status='failed', verified=False, submitted=True)])
def test_confirmed_or_unverified_rejection_ledger_cannot_retry(case, flags):
    with sqlite3.connect(case.library.path) as db:
        db.execute('UPDATE operations SET result=?', (json.dumps(flags),))
    with pytest.raises(CampusWebError):
        case.helper.authorize('session-a', case.message(), '重试预约')
    assert not case.calls


def test_verified_rejection_is_eligible_for_fresh_absence_check_by_core(case):
    flags = dict(status='failed', verified=False, submitted=True, rejection_verified=True, category='rejected')
    case.seed(flags=flags)
    assert case.helper.authorize('session-a', case.message(), '重试预约')['registered']
    assert [call['action'] for call in case.calls] == ['availability']


@pytest.mark.parametrize('changes', [dict(owner_fingerprint='c' * 64), dict(area='另一地区'),
    dict(seat='SYN-02'), dict(seat_id='101'), dict(area_id='36'), dict(date='2026-12-26')])
def test_fresh_prepare_cannot_change_original_owner_or_target(case, changes):
    case.library.prepare_reserve = lambda *args, **kw: dict(case.target, **changes)
    with pytest.raises(CampusWebError, match='账户或原预约目标'):
        case.helper.authorize('session-a', case.message(), '重试预约')
    assert not case.bindings
    with sqlite3.connect(case.library.path) as db:
        assert db.execute('SELECT count(*) FROM retry_authorizations').fetchone()[0] == 0


def test_prepare_wait_holds_no_sqlite_transaction(case):
    def fresh(*args, **kw):
        for path in (case.helper.path, case.library.path):
            with sqlite3.connect(path, timeout=.1) as db:
                db.execute('BEGIN IMMEDIATE')
        return dict(case.target)
    case.library.prepare_reserve = fresh
    assert case.helper.authorize('session-a', case.message(), '重试预约')['registered']


@pytest.mark.parametrize('state,result', [('sending', dict(status='unknown', verified=False)),
    ('finished', dict(status='verified', verified=True, reserved=True))])
def test_existing_retry_in_flight_or_success_prevents_new_authority(case, state, result):
    with sqlite3.connect(case.library.path) as db:
        db.execute('INSERT INTO reserve_retry_attempts VALUES(?,?,?,?,?,?,?,?,?)',
            ('2' * 32, 'a' * 32, case.library._scope('default', 'reserve', case.target), '1' * 32,
             json.dumps(case.target), json.dumps(result), state, 1, 1))
    with pytest.raises(CampusWebError):
        case.helper.authorize('session-a', case.message(), '重试预约')
    assert not case.calls


def test_record_only_accepts_exact_private_broker_command_and_existing_session(case):
    assert not case.helper.record('missing', 'default', dict(case.target, operation='library_reserve'), case.result)
    assert not case.helper.record('session-a', 'default', dict(case.target, operation='library_cancel'), case.result)
    assert not case.helper.record('session-a', 'default', dict(case.target, operation='library_reserve', seat_id='999'), case.result)
    assert not case.helper.record('session-a', 'default', dict(case.target, operation='library_reserve', topic='other'), case.result)
    assert not case.calls


@pytest.fixture
def dashboard(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "dashboard.sqlite3"}')
    bootstrap_sqlite(engine)
    settings = SettingsStore(tmp_path / 'settings.json')
    settings.update(dict(ai_key_saved=True))
    service = DashboardService(engine, archive_root=tmp_path / 'archive', settings_store=settings,
                               ai_key_loader=lambda: 'fake', ai_client_factory=lambda **kw: None)
    original_start = threading.Thread.start
    def start_infrastructure_thread(thread):
        # 仅阻止此夹具的 AI worker；Windows subprocess 的管道读取线程必须真实启动。
        if getattr(thread, '_target', None) == service._run_ai_chat_task:
            return None
        return original_start(thread)
    with patch('sjtu_learning_assistant.dashboard_service.threading.Thread.start',
               autospec=True, side_effect=start_infrastructure_thread):
        yield service
    service.close(); engine.dispose()


def test_stream_hook_observes_committed_user_before_task_thread(dashboard):
    scope = dashboard.ai_chat_new('auto', 'standard')['id']
    observed = []
    def authorize(session_id, message_id, text):
        with Session(dashboard.engine) as db:
            row = db.get(AIChatMessage, message_id)
            assert (row.session_id, row.role, row.content) == (scope, 'user', '重试预约')
        assert not dashboard._ai_task_threads
        observed.append(message_id)
    dashboard._library_retry_authorizer = authorize
    task = dashboard.ai_chat_stream_start(scope, '重试预约')['task']['id']
    assert observed == [dashboard._chat_steering_controls[task].initial_message_id]


def test_failed_stream_authorization_preserves_user_and_fails_task(dashboard):
    scope = dashboard.ai_chat_new('auto', 'standard')['id']
    def reject(*args):
        raise CampusWebError('没有唯一原目标', category='conflict', retryable=False)
    dashboard._library_retry_authorizer = reject
    with pytest.raises(DashboardError, match='没有唯一原目标'):
        dashboard.ai_chat_stream_start(scope, '重试预约')
    with Session(dashboard.engine) as db:
        assert db.scalar(select(AITask)).status == 'failed'
        assert db.scalar(select(AIChatMessage)).content == '重试预约'
    assert not dashboard._ai_task_threads


def test_steering_hook_is_after_commit_before_queue_and_duplicate_rpc_is_idempotent(dashboard):
    scope = dashboard.ai_chat_new('auto', 'standard')['id']
    task = dashboard.ai_chat_stream_start(scope, '查询原预约')['task']['id']
    control = dashboard._chat_steering_controls[task]
    observed = []
    def authorize(session_id, message_id, text):
        with Session(dashboard.engine) as db:
            row = db.get(AIChatMessage, message_id)
            assert (row.session_id, row.role, row.content) == (scope, 'user', text)
        observed.append(('authorize', message_id))
    dashboard._library_retry_authorizer = authorize
    original_queue = control.queue_persisted
    def queue(payload):
        observed.append(('queue', payload['message_id'])); original_queue(payload)
    control.queue_persisted = queue
    first = dashboard.ai_chat_steer(scope, task, '重试预约', 'retry-request')
    assert dashboard.ai_chat_steer(scope, task, '重试预约', 'retry-request') == first
    assert observed == [('authorize', int(first['user_message']['id'])), ('queue', int(first['user_message']['id']))]


def test_failed_steering_authorization_keeps_input_and_never_queues(dashboard):
    scope = dashboard.ai_chat_new('auto', 'standard')['id']
    task = dashboard.ai_chat_stream_start(scope, '查询原预约')['task']['id']
    control = dashboard._chat_steering_controls[task]
    def reject(*args):
        raise CampusWebError('原目标已改变', category='conflict', retryable=False)
    dashboard._library_retry_authorizer = reject
    with patch.object(control, 'queue_persisted') as queue:
        with pytest.raises(DashboardError, match='原目标已改变'):
            dashboard.ai_chat_steer(scope, task, '重试预约', 'retry-request')
        queue.assert_not_called()
    assert dashboard.ai_chat_session(scope)['messages'][-1]['content'] == '重试预约'


def test_dashboard_hook_fixture_keeps_infrastructure_threads_running(dashboard):
    completed = threading.Event()
    reader = threading.Thread(target=completed.set)
    reader.start()
    reader.join(timeout=2)
    assert completed.is_set() and not reader.is_alive()


@pytest.mark.parametrize('text',['再预约一下','再预约','请再预约一下','在预约一下','确认'])
def test_short_rebook_continuation_never_authorizes_unknown_write_retry(case,text):
    assert case.helper.authorize('session-a',case.message(text),text) is None
    assert not case.calls and not case.bindings
    with sqlite3.connect(case.library.path) as db:
        assert db.execute('SELECT COUNT(*) FROM retry_authorizations').fetchone()[0]==0
        assert json.loads(db.execute('SELECT result FROM operations').fetchone()[0])==case.result


def test_short_rebook_without_retry_target_starts_same_real_session_task(dashboard,tmp_path):
    library=LibraryService(tmp_path,lambda:pytest.fail('ordinary continuation cannot pre-authorize unknown retry'))
    helper=CampusLibraryRetryIntent(tmp_path,dashboard.engine,library,lambda *a,**k:pytest.fail('no retry nonce'))
    dashboard._library_retry_authorizer=helper.authorize
    scope=dashboard.ai_chat_new('auto','standard')['id']
    task=dashboard.ai_chat_stream_start(scope,'再预约一下')['task']['id']
    assert dashboard._chat_steering_controls[task].session_id==scope
    with Session(dashboard.engine) as db:
        assert db.scalar(select(AIChatMessage).where(AIChatMessage.session_id==scope)).content=='再预约一下'
    with sqlite3.connect(library.path) as db:assert db.execute('SELECT COUNT(*) FROM retry_authorizations').fetchone()[0]==0
