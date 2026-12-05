"""运行真实原生回调方法，避免回调码被远端导航或普通网页事件处理。"""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from tests.test_campus_embedded_visibility import method


def test_callback_is_consumed_by_local_exchange_before_remote_navigation():
    service = Mock()
    service.browser_callback_matches.return_value = True
    thread = SimpleNamespace(Thread=lambda target, **kwargs: SimpleNamespace(start=target))
    fn = method('CampusBrowser', 'accept_oauth_callback',
                dict(__name__='sjtu_learning_assistant.campus_web_macos', threading=thread))
    owner = SimpleNamespace(support_root=Path('/tmp/synthetic-campus-root'))
    callback = 'https://example.org/callback?code=synthetic-code&state=synthetic-state'
    with patch('sjtu_learning_assistant.jaccount.JAccountService', return_value=service):
        assert fn(owner, callback)
    service.complete_authorization.assert_called_once_with(callback)
    service.client.close.assert_called_once()
    assert not owner.oauth_callback_busy


def test_unmatched_target_does_not_consume_callback_or_start_exchange():
    service = Mock()
    service.browser_callback_matches.return_value = False
    fn = method('CampusBrowser', 'accept_oauth_callback',
                dict(__name__='sjtu_learning_assistant.campus_web_macos'))
    with patch('sjtu_learning_assistant.jaccount.JAccountService', return_value=service):
        assert not fn(SimpleNamespace(support_root=Path('/tmp/synthetic-campus-root')), 'https://other.example/')
    service.complete_authorization.assert_not_called()
    service.client.close.assert_called_once()


def test_configuration_initialization_exception_does_not_escape_native_delegate():
    fn = method('CampusBrowser', 'accept_oauth_callback',
                dict(__name__='sjtu_learning_assistant.campus_web_macos'))
    with patch('sjtu_learning_assistant.jaccount.JAccountService', side_effect=RuntimeError('synthetic-init-failure')):
        assert not fn(SimpleNamespace(support_root=Path('/tmp/synthetic-campus-root')), 'https://example.org/callback')


def test_policy_cancels_matched_main_frame_callback():
    calls = []
    owner = SimpleNamespace(accept_oauth_callback=lambda url: True, site='mail')
    action = SimpleNamespace(request=lambda: SimpleNamespace(URL=lambda: SimpleNamespace(
        absoluteString=lambda: 'https://example.org/callback?code=synthetic-code')),
        targetFrame=lambda: SimpleNamespace(isMainFrame=lambda: True))
    fn = method('CampusWebDelegate', 'webView_decidePolicyForNavigationAction_decisionHandler_',
                dict(navigation_kind=lambda url: 'external', WebKit=SimpleNamespace(WKNavigationActionPolicyCancel=0),
                     _policy=lambda callback, value: calls.append(value)))
    fn(SimpleNamespace(owner=owner), None, action, None)
    assert calls == [0]
