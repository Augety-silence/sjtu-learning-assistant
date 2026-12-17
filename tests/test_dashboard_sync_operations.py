"""同步通知只使用本轮进程和本轮落库的终态。"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import threading
import time

import pytest
from sqlalchemy.orm import Session
from sjtu_learning_assistant.database import create_database_engine, default_sqlite_url
from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.local_settings import SettingsStore
from sjtu_learning_assistant.models import SyncRun


@pytest.mark.parametrize('receipt,exit_code,outcome', [('success', 0, 'success'),
    ('partial', 0, 'partial'), ('failed', 1, 'failed'), (None, 0, 'unknown'),
    ('running', 0, 'unknown')])
def test_sync_operations_distinguish_current_receipt_and_old_failure(tmp_path, receipt, exit_code, outcome):
    engine = create_database_engine(default_sqlite_url(tmp_path / 'app.db'))
    bootstrap_sqlite(engine)
    now = datetime.now(timezone.utc)
    with Session(engine) as session, session.begin():
        session.add(SyncRun(source='sync', resource='run', started_at=now-timedelta(days=1),
            finished_at=now-timedelta(days=1), status='failed'))
    release = threading.Event()
    def wait(timeout=None):
        assert release.wait(3)
        return exit_code
    store = SettingsStore(tmp_path / 'settings.json')
    service = DashboardService(engine, settings_store=store, now_provider=lambda: now,
        process_launcher=lambda *_, **__: SimpleNamespace(wait=wait, poll=lambda: exit_code))
    service._notify_course_markdown_sync = lambda: None
    try:
        accepted = service.trigger_sync()
        identity = accepted['operation_id']
        running = service.sync_status()
        assert running['operation_id'] == identity
        assert running['operation_status'] == 'running'
        assert running['last_run_status'] == 'failed'
        assert service.trigger_sync()['operation_id'] == identity
        if receipt:
            with Session(engine) as session, session.begin():
                session.add(SyncRun(source='sync', resource='run', started_at=now,
                    finished_at=now if receipt != 'running' else None, status=receipt))
        release.set()
        deadline = time.monotonic() + 3
        while service._sync_lock.locked() and time.monotonic() < deadline:
            time.sleep(.005)
        status = service.sync_status()
        assert status['status'] == 'idle'
        assert status['operation_id'] == identity
        assert status['operation_status'] == outcome
        assert status['last_run_id'] is not None
    finally:
        release.set()
        service.close()
        engine.dispose()


@pytest.mark.parametrize('attempts,outcome,sources', [
    ([([('canvas', 'courses', 'success'), ('email', 'inbox', 'success')], 0)],
        'success', {'canvas': 'success', 'email': 'success'}),
    ([([('canvas', 'courses', 'success'), ('email', 'run', 'failed')], 1)] * 3,
        'partial', {'canvas': 'success', 'email': 'failed'}),
    ([([('canvas', 'run', 'failed'), ('email', 'inbox', 'success')], 1)] * 3,
        'partial', {'canvas': 'failed', 'email': 'success'}),
    ([([('canvas', 'run', 'failed')], 1)] * 3,
        'failed', {'canvas': 'failed'}),
    ([([], 0)], 'unknown', {}),
    ([([], 1)] * 3, 'failed', {}),
    ([([('canvas', 'run', 'failed'), ('email', 'inbox', 'success')], 1),
      ([('canvas', 'courses', 'success'), ('email', 'inbox', 'success')], 0)],
        'success', {'canvas': 'success', 'email': 'success'}),
    ([([('canvas', 'courses', 'success'), ('email', 'inbox', 'running')], 0)],
        'partial', {'canvas': 'success', 'email': 'unknown'}),
])
def test_real_sync_runner_aggregates_only_this_operation(tmp_path, monkeypatch, attempts, outcome, sources):
    from sync_runner import SyncRunner
    engine = create_database_engine(default_sqlite_url(tmp_path / 'app.db'))
    bootstrap_sqlite(engine)
    now = datetime.now(timezone.utc)
    with Session(engine) as session, session.begin():
        # Old success must not turn a later all-failed/empty operation partial.
        session.add(SyncRun(source='canvas', resource='courses', started_at=now-timedelta(days=1),
            finished_at=now-timedelta(days=1), status='success'))
        session.add(SyncRun(source='email', resource='run', started_at=now-timedelta(days=1),
            finished_at=now-timedelta(days=1), status='failed'))
    log = tmp_path / 'logs' / 'sync.jsonl'
    monkeypatch.setattr('sjtu_learning_assistant.dashboard_service.DEFAULT_JSONL_PATH', log)
    pending = list(attempts)
    def popen(_command):
        records, code = pending.pop(0)
        def wait():
            with Session(engine) as session, session.begin():
                for source, resource, status in records:
                    session.add(SyncRun(source=source, resource=resource, started_at=now,
                        finished_at=now if status != 'running' else None, status=status))
            return code
        return SimpleNamespace(wait=wait, poll=lambda: code)
    def launch(command, **kwargs):
        runner = SyncRunner(command, lock_path=tmp_path / 'run' / 'sync.lock', log_path=log,
            operation_id=kwargs['env']['SJTU_SYNC_OPERATION_ID'], popen_factory=popen,
            sleeper=lambda _: None)
        return SimpleNamespace(wait=lambda timeout=None: runner.run(), poll=lambda: 0)
    service = DashboardService(engine, settings_store=SettingsStore(tmp_path / 'settings.json'),
        process_launcher=launch, now_provider=lambda: now)
    service._notify_course_markdown_sync = lambda: None
    try:
        accepted = service.trigger_sync()
        deadline = time.monotonic() + 3
        while service._sync_lock.locked() and time.monotonic() < deadline:
            time.sleep(.005)
        result = service.sync_status()
        assert result['operation_id'] == accepted['operation_id']
        assert result['operation_status'] == outcome
        assert result['last_run_status'] == outcome
        assert result['operation_sources'] == sources
        assert not pending
        import json
        events = [json.loads(line) for line in log.read_bytes().splitlines()]
        assert all(row['run_id'] == accepted['operation_id'] for row in events)
        assert events[-1]['event'] == 'run_finished'
    finally:
        service.close()
        engine.dispose()


def test_runner_skip_locked_never_borrows_external_sync_success(tmp_path, monkeypatch):
    from sync_runner import SyncRunner
    engine = create_database_engine(default_sqlite_url(tmp_path / 'app.db'))
    bootstrap_sqlite(engine)
    now = datetime.now(timezone.utc)
    log = tmp_path / 'logs' / 'sync.jsonl'
    monkeypatch.setattr('sjtu_learning_assistant.dashboard_service.DEFAULT_JSONL_PATH', log)
    monkeypatch.setattr(SyncRunner, '_acquire_lock', lambda _: None)
    def launch(command, **kwargs):
        runner = SyncRunner(command, log_path=log, operation_id=kwargs['env']['SJTU_SYNC_OPERATION_ID'])
        def wait(timeout=None):
            # Another already-running process commits after this launch baseline.
            with Session(engine) as session, session.begin():
                session.add(SyncRun(source='canvas', resource='courses', started_at=now,
                    finished_at=now, status='success'))
            return runner.run()
        return SimpleNamespace(wait=wait, poll=lambda: 0)
    service = DashboardService(engine, settings_store=SettingsStore(tmp_path / 'settings.json'),
        process_launcher=launch, now_provider=lambda: now)
    service._notify_course_markdown_sync = lambda: None
    try:
        service.trigger_sync()
        deadline = time.monotonic() + 3
        while service._sync_lock.locked() and time.monotonic() < deadline:
            time.sleep(.005)
        result = service.sync_status()
        assert result['operation_status'] == 'unknown'
        assert result['operation_sources'] == {}
    finally:
        service.close()
        engine.dispose()
