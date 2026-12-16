from unittest.mock import Mock
from types import SimpleNamespace
import pytest
from desktop_app import DesktopBridge
from sjtu_learning_assistant.local_credential_store import LocalCredentialStore
from sjtu_learning_assistant.unified_keychain import UnifiedKeychain
from sjtu_learning_assistant.ai_keychain import AI_KEYCHAIN_SERVICE, AI_KEYCHAIN_ACCOUNT
from sjtu_learning_assistant.ai_classifier import OpenAIClassificationClient
from sjtu_learning_assistant.onboarding import OnboardingError


def service_for(root):
    service=Mock()
    service.settings_store.path=root/'settings.json'
    service._effective_settings.return_value=SimpleNamespace(ai_key_saved=True,ai_enabled=False,ai_model='deepseek-chat',ai_base_url='https://models.sjtu.edu.cn/api/v1')
    service.ai_client_factory=OpenAIClassificationClient
    return service


def test_version_profile_uses_explicit_shared_credentials_and_active_evidence(tmp_path,monkeypatch):
    shared=tmp_path/'shared';active=shared/'version-profiles'/'2.1';active.mkdir(parents=True)
    native=LocalCredentialStore(shared)
    UnifiedKeychain(native).set_password(AI_KEYCHAIN_SERVICE,AI_KEYCHAIN_ACCOUNT,'synthetic-context-key')
    monkeypatch.setenv('SJTU_VERSION_ROOT',str(shared));monkeypatch.setenv('SJTU_APP_SUPPORT_DIR',str(active))
    monkeypatch.setattr('desktop_app.APP_SUPPORT_DIR',active)
    bridge=DesktopBridge(service_for(active))
    try:
        status=bridge._onboarding('status',{})
        assert status['checks']['ai']['status']=='not_verified'
        assert bridge._onboarding_runtime.root==active
        assert bridge._onboarding_runtime.native.directory.parent==shared
        assert bridge._onboarding_checker.path.parent==active
        assert not status['all_required_verified']
    finally:bridge._onboarding_runtime.close()


def test_unrelated_environment_root_is_not_accepted_as_shared_profile(tmp_path,monkeypatch):
    active=tmp_path/'blank';foreign=tmp_path/'foreign';active.mkdir()
    monkeypatch.setenv('SJTU_VERSION_ROOT',str(foreign));monkeypatch.setenv('SJTU_APP_SUPPORT_DIR',str(active))
    monkeypatch.setattr('desktop_app.APP_SUPPORT_DIR',active)
    blocked=Mock(side_effect=AssertionError('foreign credential read forbidden'))
    monkeypatch.setattr(LocalCredentialStore,'get_password',blocked)
    bridge=DesktopBridge(service_for(active))
    with pytest.raises(OnboardingError):bridge._onboarding('status',{})
    blocked.assert_not_called()
    assert not list(active.iterdir())
