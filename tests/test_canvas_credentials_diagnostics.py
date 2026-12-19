"""Canvas 本地凭据失败的固定诊断码；不读取本人配置或发起网络请求。"""
import json
from types import SimpleNamespace

import pytest
from keyring.errors import KeyringError

from sjtu_learning_assistant import canvas_sync
from sjtu_learning_assistant.diagnostic_bundle import DiagnosticBundleService, _safe_error_details
from sjtu_learning_assistant.sync_diagnostics import exception_metadata


def test_missing_credentials_are_distinct_from_network_or_expired_token(monkeypatch):
    monkeypatch.setattr(canvas_sync, '_cached_token', None)
    backend = SimpleNamespace(get_password=lambda *_: None)
    monkeypatch.setattr(canvas_sync, 'load_keyring_module', lambda: (backend, KeyringError))
    with pytest.raises(canvas_sync.CanvasCheckError) as caught:
        canvas_sync.get_token(True, interactive=False)
    metadata = exception_metadata(caught.value)
    assert metadata == {'exception_chain': [
        {'type': 'CanvasCheckError', 'code': 'canvas_credentials_missing'}]}
    assert caught.value.status_code is None


def test_unreadable_store_preserves_safe_category_without_exporting_error_body(monkeypatch):
    monkeypatch.setattr(canvas_sync, '_cached_token', None)
    def unreadable(*_):
        raise KeyringError('synthetic-sensitive-body')
    backend = SimpleNamespace(get_password=unreadable)
    monkeypatch.setattr(canvas_sync, 'load_keyring_module', lambda: (backend, KeyringError))
    with pytest.raises(canvas_sync.CanvasCheckError) as caught:
        canvas_sync.get_token(True, interactive=False)
    metadata = exception_metadata(caught.value)
    assert metadata['exception_chain'][0]['code'] == 'canvas_credential_store_unavailable'
    assert metadata['exception_chain'][1]['code'] == 'canvas_credential_store_unavailable'
    assert 'synthetic-sensitive-body' not in json.dumps(metadata)


def test_unknown_error_code_is_not_exported():
    error = RuntimeError('synthetic-sensitive-body')
    error.code = 'synthetic-sensitive-code'
    assert exception_metadata(error) == {'exception_chain': [{'type': 'RuntimeError'}]}


def test_canvas_error_does_not_accept_arbitrary_diagnostic_code():
    error = canvas_sync.CanvasCheckError('synthetic-sensitive-body', code='synthetic-sensitive-code')
    assert error.code is None
    assert 'synthetic-sensitive' not in json.dumps(exception_metadata(error))


@pytest.mark.parametrize('message,code', [
    ('尚未保存 Canvas Access Token，请在设置中配置后重试。', 'canvas_credentials_missing'),
    ('无法读取系统凭据库中的 Canvas Access Token，请在设置中重新保存后重试。',
     'canvas_credential_store_unavailable'),
    ('缺少 keyring 依赖。', 'canvas_dependency_unavailable'),
])
def test_database_history_export_uses_fixed_codes_and_omits_raw_message(message, code):
    details = _safe_error_details(message + ' synthetic-sensitive-body')
    assert details['code'] == code
    assert 'synthetic-sensitive-body' not in json.dumps(details)


def test_existing_http_diagnostics_remain_available():
    error = canvas_sync.CanvasCheckError('synthetic-sensitive-body', status_code=401)
    assert exception_metadata(error) == {'exception_chain': [{'type': 'CanvasCheckError', 'status_code': 401}]}


def test_exported_stage_log_keeps_only_approved_canvas_codes():
    source = json.dumps({'source': 'canvas', 'stage': 'credentials', 'event': 'failed',
                         'exception_chain': [
                             {'type': 'CanvasCheckError', 'code': 'canvas_credentials_missing',
                              'message': 'synthetic-sensitive-body'},
                             {'type': 'RuntimeError', 'code': 'synthetic-sensitive-code'}]})
    result = DiagnosticBundleService._stage_metadata(source)
    decoded = json.loads(result)
    assert decoded['exception_chain'][0]['code'] == 'canvas_credentials_missing'
    assert 'code' not in decoded['exception_chain'][1]
    assert 'synthetic-sensitive' not in result
