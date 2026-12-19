"""问题清单01/02：合成凭据轮换、换号保护和同步终态，不读取本人账户。"""
from datetime import datetime, timezone
import json
from types import SimpleNamespace

import pytest
from keyring.errors import KeyringError
from sqlalchemy.orm import Session

from sjtu_learning_assistant import canvas_sync
from sjtu_learning_assistant.campus_mail import CampusMailbox
from sjtu_learning_assistant.dashboard_service import DashboardService, DashboardError
from sjtu_learning_assistant.database import create_database_engine, default_sqlite_url
from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
from sjtu_learning_assistant.diagnostic_bundle import DiagnosticBundleService, _safe_error_details
from sjtu_learning_assistant.local_credential_store import LocalCredentialStore
from sjtu_learning_assistant.mail_sync import MailCheckError
from sjtu_learning_assistant.models import SyncRun
from sjtu_learning_assistant.sync_diagnostics import exception_metadata
from sjtu_learning_assistant.unified_keychain import UnifiedKeychain, MCP_SERVICE


@pytest.mark.parametrize('status,exit_code', [('completed', 0), ('partial', 1)])
def test_partial_canvas_sync_reaches_process_exit(monkeypatch, tmp_path, status, exit_code):
    import sync_data_to_db
    from sjtu_learning_assistant.local_settings import LocalSettings
    engine = SimpleNamespace(dialect=SimpleNamespace(name='postgresql'), dispose=lambda: None)
    monkeypatch.setattr(sync_data_to_db, 'create_database_engine', lambda: engine)
    monkeypatch.setattr(sync_data_to_db, 'check_database', lambda _: SimpleNamespace(database='synthetic', server_version='test'))
    monkeypatch.setattr(sync_data_to_db.SettingsStore, 'resolve', lambda *_a, **_k: LocalSettings(
        archive_root=str(tmp_path), auto_download_current_term=False, ai_enabled=False))
    monkeypatch.setattr(sync_data_to_db, 'sync_canvas', lambda *_a, **_k: dict(status=status))
    monkeypatch.setattr('sjtu_learning_assistant.jaccount_content.sync_jaccount_if_connected', lambda _: dict(state='unconnected'))
    assert sync_data_to_db.main(['--canvas-only', '--no-download']) == exit_code


def test_local_instances_refresh_replacement_and_deletion(tmp_path):
    first = UnifiedKeychain(LocalCredentialStore(tmp_path), tmp_path/'vault.lock')
    second = UnifiedKeychain(LocalCredentialStore(tmp_path), tmp_path/'vault.lock')
    first.set_password(MCP_SERVICE, 'synthetic-account', 'synthetic-old')
    assert second.get_password(MCP_SERVICE, 'synthetic-account') == 'synthetic-old'
    first.set_password(MCP_SERVICE, 'synthetic-account', 'synthetic-new')
    assert second.get_password(MCP_SERVICE, 'synthetic-account') == 'synthetic-new'
    first.delete_password(MCP_SERVICE, 'synthetic-account')
    assert second.get_password(MCP_SERVICE, 'synthetic-account') is None


def test_canvas_getter_does_not_reuse_stale_process_token(monkeypatch):
    values = iter(('synthetic-old', 'synthetic-new', None))
    backend = SimpleNamespace(uses_local_store=True, get_password=lambda *_: next(values))
    monkeypatch.setattr(canvas_sync, 'load_keyring_module', lambda: (backend, KeyringError))
    monkeypatch.setattr(canvas_sync, '_cached_token', 'synthetic-stale')
    assert canvas_sync.get_saved_token() == 'synthetic-old'
    assert canvas_sync.get_saved_token() == 'synthetic-new'
    assert canvas_sync.get_saved_token() is None


def test_owned_canvas_client_rotates_and_stops_after_delete(monkeypatch):
    token = ['synthetic-old']
    clients = []
    def build(_url, secret, _timeout):
        client = SimpleNamespace(secret=secret, closed=False)
        client.close = lambda: setattr(client, 'closed', True)
        clients.append(client)
        return client
    monkeypatch.setattr(canvas_sync, 'get_saved_token', lambda: token[0])
    monkeypatch.setattr(canvas_sync, 'build_http_client', build)
    service = DashboardService(SimpleNamespace())
    try:
        original = service._get_canvas_client()
        assert service._get_canvas_client() is original
        token[0] = 'synthetic-new'
        replacement = service._get_canvas_client()
        assert original.closed and replacement.secret == 'synthetic-new'
        assert len(clients) == 2
        token[0] = None
        with pytest.raises(DashboardError, match='尚未保存'):
            service._get_canvas_client()
        assert replacement.closed and len(clients) == 2
    finally:
        service.close()


def test_mail_mismatch_stops_before_fetch_and_has_safe_diagnostic():
    calls = []
    sso = SimpleNamespace(mail_account=lambda: 'synthetic-other@example.invalid',
                          soap=lambda *_: calls.append('must-not-fetch'))
    with pytest.raises(MailCheckError, match='切换校园账户') as caught:
        CampusMailbox(sso).fetch('synthetic-configured@example.invalid', None)
    assert not calls
    metadata = exception_metadata(caught.value)
    assert metadata == {'exception_chain': [{'type': 'MailCheckError', 'code': 'mail_account_mismatch'}]}
    assert 'example.invalid' not in json.dumps(metadata)
    stage = DiagnosticBundleService._stage_metadata(json.dumps(dict(source='email', stage='sync', event='failed', **metadata)))
    assert 'mail_account_mismatch' in stage
    assert _safe_error_details(str(caught.value))['code'] == 'mail_account_mismatch'


@pytest.mark.parametrize('receipt,expected', [('success', 'success'), ('partial', 'partial'), ('failed', 'failed')])
def test_post_sync_failure_preserves_current_receipt(tmp_path, receipt, expected):
    engine = create_database_engine(default_sqlite_url(tmp_path/'app.db'))
    bootstrap_sqlite(engine)
    now = datetime.now(timezone.utc)
    with Session(engine) as session, session.begin():
        session.add(SyncRun(source='sync', resource='run', started_at=now, finished_at=now, status=receipt))
    service = DashboardService(engine)
    service._sync_operation = dict(id='synthetic-operation', baseline_id=0, started_at=now, status='running')
    service._sync_lock.acquire()
    def fail():
        raise OSError('synthetic-private-manifest')
    service._notify_course_markdown_sync = fail
    try:
        service._release_sync_when_done(SimpleNamespace(wait=lambda **_: 0, poll=lambda: 0))
        assert service._sync_operation['status'] == expected
        assert not service._sync_lock.locked()
    finally:
        service.close()
        engine.dispose()
