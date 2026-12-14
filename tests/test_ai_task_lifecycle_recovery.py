"""Synthetic execution owners and confirmation deadlines; no model or user data."""
import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from sjtu_learning_assistant.ai_tasks import AITaskLedger
from sjtu_learning_assistant.chat_steering import create_chat_task
from sjtu_learning_assistant.chat_task_state import active_session_task
from sjtu_learning_assistant.dashboard_service import DashboardService, DashboardError
from sjtu_learning_assistant.models import Base, AIChatSession


@pytest.fixture
def store():
    engine = create_engine('sqlite+pysqlite:///:memory:')
    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        db.add(AIChatSession(id='synthetic-session', title='synthetic', model='auto', thinking_depth='standard'))
    ledger = AITaskLedger(engine)
    yield ledger
    engine.dispose()


def task(store):
    snapshot, _ = create_chat_task(store, {'page_id': 'ai-chat'}, 'synthetic-session',
                                   'synthetic input', 'synthetic-model', [])
    identity = snapshot['task']['id']
    store.start(identity)
    return identity


def test_dead_owner_recovery_unlocks_session_without_restarting_model(store):
    identity = task(store)
    store.append_event(identity, 'runtime_owner', {'pid': 999999, 'process_start': 'old', 'execution_id': 'old'})
    with patch('sjtu_learning_assistant.ai_tasks._process_alive', return_value=False):
        assert store.recover_interrupted() == 1
    value = store.get(identity)
    assert value['task']['status'] == 'failed'
    assert value['task']['result']['failure']['category'] == 'interrupted'
    with Session(store.engine) as db:
        assert active_session_task(db, 'synthetic-session') is None
    create_chat_task(store, {'page_id': 'ai-chat'}, 'synthetic-session', 'new input', 'synthetic-model', [])
    assert value['task']['usage']['model_calls'] == 0


def test_live_foreign_process_owner_survives_recovery(store):
    identity = task(store)
    store.append_event(identity, 'runtime_owner', {'pid': 999999, 'process_start': 'live', 'execution_id': 'foreign'})
    with patch('sjtu_learning_assistant.ai_tasks._process_alive', return_value=True), \
            patch('sjtu_learning_assistant.ai_tasks._process_start_marker', return_value='live'):
        assert store.recover_interrupted() == 0
    assert store.get(identity)['task']['status'] == 'running'


def test_live_same_process_owner_survives_another_ledger(store):
    identity = task(store)
    store.claim_execution(identity)
    try:
        other = AITaskLedger(store.engine)
        assert other.recover_interrupted() == 0
        assert other.get(identity)['task']['status'] == 'running'
    finally:
        store.release_execution(identity)


def test_released_execution_is_recovered_and_late_result_preserves_terminal(store):
    identity = task(store)
    store.claim_execution(identity)
    store.release_execution(identity)
    assert store.recover_interrupted() == 1
    store.complete(identity, {'chat_result': {'trace': {'status': 'completed'}}})
    assert store.get(identity)['task']['status'] == 'failed'


def test_dead_cancelled_owner_becomes_cancelled(store):
    identity = task(store)
    store.append_event(identity, 'runtime_owner', {'pid': 999999, 'process_start': 'old', 'execution_id': 'old'})
    store.cancel(identity)
    with patch('sjtu_learning_assistant.ai_tasks._process_alive', return_value=False):
        store.recover_interrupted()
    assert store.get(identity)['task']['status'] == 'cancelled'


def test_confirmation_has_independent_timeout_and_rejects_pending_proposal():
    events, actions = [], []
    ledger = SimpleNamespace(append_event=lambda task_id, kind, payload: events.append((kind, payload)),
                             is_cancel_requested=lambda task_id: False)
    proposal = SimpleNamespace(get=lambda *args: {'status': 'pending'},
                               act=lambda *args: actions.append(args) or {'status': 'rejected'})
    service = SimpleNamespace(_ai_task_lock=threading.Lock(), ai_tasks=ledger,
                              _proposal_service=lambda identity: proposal)
    ticks = iter((0.0, 301.0))
    with patch('sjtu_learning_assistant.dashboard_service.time.monotonic', side_effect=lambda: next(ticks)), \
            patch('sjtu_learning_assistant.dashboard_service.threading.Event', return_value=SimpleNamespace(wait=lambda delay: (_ for _ in ()).throw(AssertionError('confirmation wait ignored its deadline')))):
        with pytest.raises(DashboardError, match='确认.*超时') as error:
            DashboardService._await_config_confirmation(service, {'proposal_id': 'synthetic'},
                                                        'session', 'task', lambda *args: None)
    assert error.value.category == 'timeout'
    assert actions == [('synthetic', 'session', 'reject')]
    assert any(kind == 'configuration_wait_timeout' for kind, _ in events)
    assert service._config_confirmation_waits == {}


def test_confirmation_resolution_remains_supported():
    events = []
    ledger = SimpleNamespace(append_event=lambda task_id, kind, payload: events.append(kind),
                             is_cancel_requested=lambda task_id: False)
    proposal = SimpleNamespace(get=lambda *args: {'status': 'applied'})
    service = SimpleNamespace(_ai_task_lock=threading.Lock(), ai_tasks=ledger,
                              _proposal_service=lambda identity: proposal)
    result = DashboardService._await_config_confirmation(service, {'proposal_id': 'synthetic'},
                                                         'session', 'task', lambda *args: None)
    assert result['status'] == 'applied'
    assert events == ['configuration_wait', 'configuration_resolved']


def test_legacy_unknown_owner_is_preserved_until_explicit_cancel(store):
    identity = task(store)
    assert store.recover_interrupted() == 0
    service = SimpleNamespace(ai_tasks=store, _ai_task_lock=threading.Lock(),
                              _chat_steering_controls={}, _ai_task_threads={})
    snapshot = DashboardService.ai_task_status(service, identity)
    assert snapshot['task']['status'] == 'running'
    assert snapshot['task']['execution_state'] == 'unknown'
    snapshot = DashboardService.ai_task_cancel(service, identity)
    assert snapshot['task']['status'] == 'cancelled'


def test_recovery_preserves_existing_partial_result_and_paid_events(store):
    from sjtu_learning_assistant.models import AITask
    identity = task(store)
    with Session(store.engine) as db, db.begin():
        db.get(AITask, identity).result = {'partial': 'synthetic saved evidence'}
    store.append_event(identity, 'paid_response', {'response': {'content': 'synthetic paid fragment'}})
    store.append_event(identity, 'runtime_owner', {'pid': 999999, 'process_start': 'old', 'execution_id': 'old'})
    with patch('sjtu_learning_assistant.ai_tasks._process_alive', return_value=False):
        store.recover_interrupted()
    value = store.get(identity)
    assert value['task']['result']['partial'] == 'synthetic saved evidence'
    assert any(event['kind'] == 'paid_response' for event in value['events'])
