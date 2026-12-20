"""App-owned session binding and durable restart preferences."""
import threading
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from desktop_app import DesktopBridge, _initialize_desktop_window
from sjtu_learning_assistant.dashboard_service import DashboardService, DashboardError
from sjtu_learning_assistant.local_settings import LocalSettings, SettingsStore


def dashboard(tmp_path, *, paused=False):
    service = object.__new__(DashboardService)
    service.settings_store = SettingsStore(tmp_path / 'settings.json')
    service.settings_store.save(LocalSettings(asr_provider='sjtu',
        recording_asr_enabled=True, recording_asr_paused=paused, asr_key_saved=False))
    service._effective_settings = service.settings_store.load
    service._client_lock = threading.RLock()
    service._recording_asr_instance = Mock()
    service._recording_asr_instance.wait_closed.return_value = True
    service._recording_asr_call = Mock()
    return service


def test_normal_shutdown_preserves_enabled_preference_and_resumes_new_instance(tmp_path):
    first = dashboard(tmp_path)
    before = first._effective_settings().to_dict()
    assert first.prepare_recording_asr_quit()
    assert first._effective_settings().to_dict() == before
    first._recording_asr_instance.pause.assert_not_called()
    first._recording_asr_instance.wait_closed.assert_called_once_with(timeout=None)
    first.prepare_recording_asr_quit()
    first._recording_asr_instance.close.assert_called_once()
    new = object.__new__(DashboardService)
    new._effective_settings = first.settings_store.load
    new._recording_asr_call = Mock()
    new._recording_school_backend = Mock()
    assert new.start_recording_asr_sync() is True
    new._recording_asr_call.assert_called_once_with('resume')


def test_manual_pause_survives_shutdown_and_new_instance(tmp_path):
    service = dashboard(tmp_path)
    service.recording_asr_pause()
    assert service.prepare_recording_asr_quit()
    new = object.__new__(DashboardService)
    new._effective_settings = service.settings_store.load
    new._recording_asr_call = Mock()
    new._recording_school_backend = Mock()
    assert new.start_recording_asr_sync() is False
    new._recording_asr_call.assert_not_called()
    assert new._effective_settings().recording_asr_enabled
    assert new._effective_settings().recording_asr_paused


def test_school_start_waits_for_native_session_binding_without_key(tmp_path):
    service = dashboard(tmp_path)
    service._recording_school_backend = None
    assert service.start_recording_asr_sync() is False
    service._recording_asr_call.assert_not_called()
    backend = Mock()
    service.set_recording_school_backend(backend)
    assert service._recording_asr_instance.school_backend is backend
    backend.identity.assert_not_called()
    assert service.start_recording_asr_sync() is True
    service._recording_asr_call.assert_called_once_with('resume')
    assert not service._effective_settings().asr_key_saved


def test_backend_binding_requires_capability_contract(tmp_path):
    with pytest.raises(DashboardError):
        dashboard(tmp_path).set_recording_school_backend(object())


@pytest.mark.parametrize('platform', ['darwin', 'win32'])
def test_native_window_initialization_binds_queue_without_opening_sidebar(platform):
    calls = []
    window = SimpleNamespace(_sjtu_recording_asr_start=lambda: calls.append('resume'))
    with patch('desktop_app.sys.platform', platform), \
         patch('desktop_app._MACOS_NATIVE_DROP_HOOK_INSTALLED', True), \
         patch('desktop_app._enable_macos_window_material'):
        _initialize_desktop_window(window)
    assert calls == ['resume']


def test_optional_recording_start_error_does_not_break_window():
    window = SimpleNamespace(_sjtu_recording_asr_start=Mock(side_effect=RuntimeError('private')))
    with patch('desktop_app._MACOS_NATIVE_DROP_HOOK_INSTALLED', True), \
         patch('desktop_app._enable_macos_window_material'):
        _initialize_desktop_window(window)
    window._sjtu_recording_asr_start.assert_called_once()


def test_bridge_binds_saved_school_session_before_automatic_resume(tmp_path):
    service = dashboard(tmp_path)
    bridge = DesktopBridge(service)
    calls = []
    bridge._school_transcription = lambda: calls.append('bind')
    service.start_recording_asr_sync = lambda: calls.append('resume')
    bridge._initialize_recording_asr()
    assert calls == ['bind', 'resume']


def test_bridge_user_resume_binds_session_before_queue_resume(tmp_path):
    service = dashboard(tmp_path, paused=True)
    bridge = DesktopBridge(service)
    calls = []
    bridge._school_transcription = lambda: calls.append('bind')
    service.recording_asr_resume = lambda: calls.append('resume') or {'status': 'running'}
    assert bridge.invoke('recording_asr_resume', {})['ok']
    assert calls == ['bind', 'resume']


def test_saved_global_sso_is_used_without_native_browser_snapshot(tmp_path):
    service = dashboard(tmp_path)
    bridge = DesktopBridge(service)
    browser = Mock()
    bridge._campus_service = Mock(return_value=browser)
    saved = [dict(domain='jaccount.sjtu.edu.cn', path='/', name='JAAuthCookie', value='synthetic-session')]
    with patch('sjtu_learning_assistant.campus_sso.CampusSSOService') as factory:
        source = factory.return_value
        source.generation.return_value = 7
        source._browser_session_rows.return_value = saved
        assert bridge._school_transcription_snapshot() == saved
        source._browser_session_rows.assert_called_once_with(generation=7)
        source.close.assert_called_once()
    bridge._campus_service.assert_not_called()
    browser.transcription_cookie_snapshot.assert_not_called()


def test_transcription_only_login_can_use_native_cookie_snapshot(tmp_path):
    bridge = DesktopBridge(dashboard(tmp_path))
    browser = Mock()
    browser.transcription_cookie_snapshot.return_value = [dict(domain='translate.sjtu.edu.cn', name='synthetic', value='synthetic')]
    bridge._campus_service = lambda: browser
    with patch('sjtu_learning_assistant.campus_sso.CampusSSOService') as factory:
        factory.return_value._browser_session_rows.return_value = []
        assert bridge._school_transcription_snapshot() == browser.transcription_cookie_snapshot.return_value
    browser.transcription_cookie_snapshot.assert_called_once()


def test_unreadable_global_identity_does_not_switch_accounts_silently(tmp_path):
    from sjtu_learning_assistant.asr_service import ASRError
    bridge = DesktopBridge(dashboard(tmp_path))
    bridge._campus_service = Mock()
    with patch('sjtu_learning_assistant.campus_sso.CampusSSOService', side_effect=RuntimeError('private')):
        with pytest.raises(ASRError, match='暂不可读取'):
            bridge._school_transcription_snapshot()
    bridge._campus_service.assert_not_called()
