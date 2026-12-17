"""从隔离空白配置验证真实协议、失败门禁及跨重启失效。"""
import json
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from sjtu_learning_assistant.onboarding import OnboardingError, OnboardingRuntime, OnboardingService
from sjtu_learning_assistant.ai_classifier import OpenAIClassificationClient
from sjtu_learning_assistant.canvas_client import CanvasClient
from sjtu_learning_assistant.unified_keychain import UnifiedKeychain
from sjtu_learning_assistant.credential_store import CANVAS_SERVICE, CANVAS_ACCOUNT
from sjtu_learning_assistant.ai_keychain import AI_KEYCHAIN_SERVICE, AI_KEYCHAIN_ACCOUNT


@pytest.fixture
def settings():
    return SimpleNamespace(ai_key_saved=True, ai_enabled=True,
        ai_base_url='https://models.sjtu.edu.cn/api/v1', ai_model='deepseek-chat')


def save_key(runtime, target, value='synthetic-private-key'):
    service, account = (CANVAS_SERVICE, CANVAS_ACCOUNT) if target == 'canvas' else (AI_KEYCHAIN_SERVICE, AI_KEYCHAIN_ACCOUNT)
    UnifiedKeychain(native=runtime.native).set_password(service, account, value)


def checker(tmp_path, settings, **kwargs):
    runtime = OnboardingRuntime(tmp_path, settings=lambda: settings, **kwargs)
    return runtime, OnboardingService(tmp_path, identity=runtime.identity, probe=runtime.probe)


def test_empty_root_never_reads_global_credentials_or_calls_network(tmp_path, monkeypatch, settings):
    blocked = Mock(side_effect=AssertionError('production loader forbidden'))
    monkeypatch.setattr('sjtu_learning_assistant.ai_keychain.get_ai_api_key', blocked)
    monkeypatch.setattr('sjtu_learning_assistant.canvas_sync.get_saved_token', blocked)
    monkeypatch.setattr(httpx.Client, 'send', blocked)
    runtime, service = checker(tmp_path, settings)
    assert not service.status()['all_required_verified']
    assert not list(tmp_path.iterdir())
    for target in ('browser', 'canvas', 'ai'):
        result = service.verify({'target': target})
        assert not result['checks'][target]['verified']
        assert not result['all_required_verified']
    assert {path.name for path in tmp_path.iterdir()} == {'onboarding-verification.json'}
    blocked.assert_not_called()
    runtime.close()


def test_explicit_root_rejects_shared_version_store_without_reading(tmp_path, monkeypatch, settings):
    monkeypatch.setenv('SJTU_APP_SUPPORT_DIR', str(tmp_path))
    monkeypatch.setenv('SJTU_VERSION_ROOT', str(tmp_path / 'production'))
    blocked = Mock(side_effect=AssertionError('foreign store forbidden'))
    monkeypatch.setattr('sjtu_learning_assistant.local_credential_store.LocalCredentialStore.get_password', blocked)
    with pytest.raises(OnboardingError): OnboardingRuntime(tmp_path, settings=lambda: settings)
    blocked.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_status_reads_legacy_key_without_migrating_it(tmp_path, settings, monkeypatch):
    runtime, service = checker(tmp_path, settings)
    runtime.native.set_password(AI_KEYCHAIN_SERVICE, AI_KEYCHAIN_ACCOUNT, 'synthetic-legacy-key')
    before = {p.name: p.read_bytes() for p in runtime.native.directory.iterdir() if p.is_file()}
    blocked = Mock(side_effect=AssertionError('status network forbidden'))
    monkeypatch.setattr(httpx.Client, 'send', blocked)
    assert service.status()['checks']['ai']['status'] == 'not_verified'
    after = {p.name: p.read_bytes() for p in runtime.native.directory.iterdir() if p.is_file()}
    assert before == after
    blocked.assert_not_called()
    runtime.close()


@pytest.mark.parametrize('payload', [{}, {'target': 'other'}, {'target': 'ai', 'key': 'x'}, {'target': None}, []])
def test_verify_rejects_unknown_parameters_without_probe(tmp_path, payload):
    probe = Mock()
    service = OnboardingService(tmp_path, identity=lambda _: None, probe=probe)
    with pytest.raises(ValueError): service.verify(payload)
    probe.assert_not_called()


def test_success_requires_three_checks_and_survives_restart(tmp_path):
    identities = {target: {'identity': target, 'private': 'synthetic-private-key'} for target in ('browser', 'canvas', 'ai')}
    details = {'browser': {}, 'canvas': {'course_count': 0}, 'ai': {'model': 'deepseek-chat', 'text_verified': True}}
    probe = Mock(side_effect=lambda target: {'verified': True, 'details': dict(details[target], secret='must-not-return')})
    service = OnboardingService(tmp_path, identity=identities.get, probe=probe)
    for target in ('browser', 'canvas'):
        assert not service.verify({'target': target})['all_required_verified']
    result = service.verify({'target': 'ai'})
    assert result['all_required_verified']
    assert result['checks']['canvas']['details'] == {'course_count': 0}
    assert 'synthetic-private-key' not in json.dumps(result)
    assert 'must-not-return' not in json.dumps(result)
    assert 'synthetic-private-key' not in service.path.read_text()
    restarted = OnboardingService(tmp_path, identity=identities.get, probe=Mock(side_effect=AssertionError()))
    assert restarted.status() == result


@pytest.mark.parametrize('target', ['browser', 'canvas', 'ai'])
def test_identity_change_invalidates_and_reverting_does_not_restore_success(tmp_path, target):
    identity = ['first']
    details = {'browser': {}, 'canvas': {'course_count': 1}, 'ai': {'model': 'deepseek-chat', 'text_verified': True}}
    service = OnboardingService(tmp_path, identity=lambda _: identity[0],
        probe=lambda _: {'verified': True, 'details': details[target]})
    assert service.verify({'target': target})['checks'][target]['verified']
    identity[0] = 'different'
    assert service.status()['checks'][target]['status'] == 'changed'
    identity[0] = 'first'
    restarted = OnboardingService(tmp_path, identity=lambda _: identity[0], probe=Mock())
    assert not restarted.status()['checks'][target]['verified']


def test_changed_during_probe_never_becomes_verified(tmp_path):
    identity = ['first']
    def probe(_):
        identity[0] = 'new-account'
        return {'verified': True, 'details': {}}
    service = OnboardingService(tmp_path, identity=lambda _: identity[0], probe=probe)
    result = service.verify({'target': 'browser'})
    assert result['checks']['browser']['status'] == 'changed'
    assert not result['all_required_verified']


@pytest.mark.parametrize('evidence', [None, {'status': 'loaded'}, {'verified': 'true'}, {'verified': False}])
def test_bad_evidence_does_not_mark_loaded_or_saved_as_verified(tmp_path, evidence):
    service = OnboardingService(tmp_path, identity=lambda _: 'configured', probe=lambda _: evidence)
    assert not service.verify({'target': 'browser'})['checks']['browser']['verified']


def test_failed_reverification_clears_previous_success_and_sanitizes_error(tmp_path):
    probe = Mock(return_value={'verified': True, 'details': {}})
    service = OnboardingService(tmp_path, identity=lambda _: 'configured', probe=probe)
    assert service.verify({'target': 'browser'})['checks']['browser']['verified']
    probe.side_effect = RuntimeError('synthetic-secret-account')
    result = service.verify({'target': 'browser'})
    assert result['checks']['browser']['status'] == 'failed'
    assert not result['checks']['browser']['verified']
    assert 'synthetic-secret-account' not in json.dumps(result)
    assert 'synthetic-secret-account' not in service.path.read_text()


def test_duplicate_verification_reuses_current_check_without_extra_probe(tmp_path):
    started, finish = threading.Event(), threading.Event()
    calls = []
    def probe(target):
        calls.append(target); started.set(); assert finish.wait(2)
        return {'verified': True, 'details': {}}
    service = OnboardingService(tmp_path, identity=lambda _: 'configured', probe=probe)
    worker = threading.Thread(target=lambda: service.verify({'target': 'browser'}))
    worker.start(); assert started.wait(2)
    assert service.verify({'target': 'browser'})['checks']['browser']['status'] == 'checking'
    finish.set(); worker.join(2)
    assert calls == ['browser']


def test_corrupt_or_unfinished_persisted_result_is_not_success(tmp_path):
    path = tmp_path / 'onboarding-verification.json'
    path.write_text('{invalid')
    service = OnboardingService(tmp_path, identity=lambda _: 'configured', probe=Mock())
    assert not service.status()['all_required_verified']
    path.write_text(json.dumps({'version': 1, 'checks': {'ai': {'status': 'verified',
        'fingerprint': '0'*64, 'checked_at': '2026-12-16T00:00:00+00:00', 'details': {'model': 'secret'}}}}))
    assert not OnboardingService(tmp_path, identity=lambda _: 'configured', probe=Mock()).status()['all_required_verified']


@pytest.mark.parametrize('course_count', [0, 2])
def test_canvas_reads_real_course_scope_and_zero_is_valid(tmp_path, settings, course_count):
    paths = []
    def transport(request):
        paths.append(request.url.path)
        assert request.headers['Authorization'].split(' ', 1)[1] == runtime._credential('canvas')
        return httpx.Response(200, json={'id': 7} if request.url.path.endswith('/profile') else
            [{'id': index + 1, 'name': 'private-course'} for index in range(course_count)])
    def factory(token, timeout):
        return CanvasClient(token=token, client=httpx.Client(base_url='https://oc.sjtu.edu.cn',
            transport=httpx.MockTransport(transport)))
    runtime, service = checker(tmp_path, settings, canvas_factory=factory)
    save_key(runtime, 'canvas')
    result = service.verify({'target': 'canvas'})
    assert result['checks']['canvas']['verified']
    assert result['checks']['canvas']['details'] == {'course_count': course_count, 'course_count_complete': True}
    assert paths == ['/api/v1/courses']
    assert 'private-course' not in json.dumps(result)
    runtime.close()


@pytest.mark.parametrize('response', [httpx.Response(401), httpx.Response(403), httpx.Response(200, json={'id': 0}),
    httpx.Response(200, json={'id': '7'}), httpx.Response(200, text='<html>login</html>')])
def test_canvas_rejects_authentication_and_bad_profile(tmp_path, settings, response):
    def factory(token, timeout):
        return CanvasClient(token=token, client=httpx.Client(base_url='https://oc.sjtu.edu.cn',
            transport=httpx.MockTransport(lambda _: response)))
    runtime, service = checker(tmp_path, settings, canvas_factory=factory)
    save_key(runtime, 'canvas')
    assert not service.verify({'target': 'canvas'})['checks']['canvas']['verified']
    runtime.close()


@pytest.mark.parametrize('content', ['OK', '', None])
def test_ai_uses_minimal_real_text_reply_and_discards_body(tmp_path, settings, content):
    calls = []
    def transport(request):
        payload = json.loads(request.content)
        calls.append(payload)
        return httpx.Response(200, json={'choices': [{'message': {'content': content,
            'reasoning_content': 'private-reasoning'}, 'finish_reason': 'stop'}]})
    def factory(**kwargs):
        return OpenAIClassificationClient(**kwargs, transport=httpx.MockTransport(transport))
    runtime, service = checker(tmp_path, settings, ai_factory=factory)
    save_key(runtime, 'ai')
    result = service.verify({'target': 'ai'})
    assert result['checks']['ai']['verified'] is (content == 'OK')
    assert calls[0]['messages'] == [{'role': 'user', 'content': '只回复 OK'}]
    assert not calls[0].get('tools')
    assert 'private-reasoning' not in json.dumps(result)
    assert 'synthetic-private-key' not in json.dumps(result)
    runtime.close()


@pytest.mark.parametrize('field,value', [('ai_model', 'qwen'), ('ai_base_url', 'https://example.com/v1'),
    ('ai_key_saved', False)])
def test_ai_configuration_change_invalidates_verified_result(tmp_path, settings, field, value):
    client = Mock()
    client.test_connection.return_value = 'other'
    runtime, service = checker(tmp_path, settings, ai_factory=lambda **kwargs: client)
    save_key(runtime, 'ai')
    assert service.verify({'target': 'ai'})['checks']['ai']['verified']
    setattr(settings, field, value)
    assert not service.status()['checks']['ai']['verified']
    runtime.close()


def test_browser_uses_actual_sso_getinfo_without_mail_or_cloud_requirement(tmp_path, settings):
    from sjtu_learning_assistant.campus_sso import CampusSSOService, SERVICE, ACCOUNT
    runtime, service = checker(tmp_path, settings)
    runtime.sealed.set_password(SERVICE, ACCOUNT, json.dumps({'version': 2,
        'cookies': {'JAAuthCookie': 'synthetic-campus-cookie'}, 'generation': 0, 'device_id': 'synthetic-device'}))
    paths = []
    def transport(request):
        paths.append(request.url.host + request.url.path)
        if request.url.path == '/service/soap':
            return httpx.Response(200, json={'Body': {'GetInfoResponse': {'name': 'private@sjtu.edu.cn'}}})
        return httpx.Response(200, text='<html>campus</html>', headers={'Set-Cookie': 'ZM_AUTH_TOKEN=synthetic-mail-token; Path=/; Secure'})
    runtime.sso.close()
    runtime.sso = CampusSSOService(tmp_path, store=runtime.sealed,
        client=httpx.Client(transport=httpx.MockTransport(transport)))
    result = service.verify({'target': 'browser'})
    assert result['checks']['browser']['verified']
    assert paths == ['my.sjtu.edu.cn/', 'mail.sjtu.edu.cn/', 'mail.sjtu.edu.cn/service/soap']
    assert 'private@sjtu.edu.cn' not in json.dumps(result)
    assert 'synthetic-campus-cookie' not in json.dumps(result)
    runtime.sso.client.close()


def test_desktop_dispatch_exposes_onboarding_and_scopes_settings_root(tmp_path, settings, monkeypatch):
    from desktop_app import DesktopBridge
    from sjtu_learning_assistant.local_settings import SettingsStore
    service = Mock()
    service.settings_store = SettingsStore(tmp_path / 'settings.json')
    service._effective_settings = lambda: settings
    bridge = DesktopBridge(service)
    result = bridge._handlers['onboarding_status']({})
    assert not result['all_required_verified']
    assert bridge._onboarding_checker.root == tmp_path
    assert not bridge._handlers['onboarding_verify']({'target': 'canvas'})['checks']['canvas']['verified']
    from sjtu_learning_assistant.dashboard_service import DashboardError
    with pytest.raises(DashboardError): bridge._handlers['onboarding_verify']({'target': 'canvas', 'key': 'x'})
    bridge._onboarding_runtime.close()


@pytest.mark.parametrize('restricted_profile', [False, True])
def test_canvas_cookie_session_works_without_token_and_with_profile_scope_restriction(tmp_path, settings, restricted_profile):
    rows = [{'domain': 'oc.sjtu.edu.cn', 'path': '/', 'name': 'canvas_session', 'value': 'synthetic-session-cookie'}]
    paths = []
    def transport(request):
        paths.append(request.url.path)
        assert request.headers.get('Cookie') == 'canvas_session=synthetic-session-cookie'
        assert 'Authorization' not in request.headers
        if request.url.path.endswith('/profile'):
            return httpx.Response(403) if restricted_profile else httpx.Response(200, json={'id': 7})
        return httpx.Response(200, json=[])
    def factory(cookies):
        http = httpx.Client(base_url='https://oc.sjtu.edu.cn', transport=httpx.MockTransport(transport))
        for row in cookies: http.cookies.set(row['name'], row['value'], domain=row['domain'], path=row['path'])
        return CanvasClient(client=http)
    runtime, service = checker(tmp_path, settings, canvas_session_loader=lambda: rows, canvas_session_factory=factory)
    assert runtime._credential('canvas') is None
    result = service.verify({'target': 'canvas'})
    assert result['checks']['canvas']['verified'] and result['checks']['canvas']['details'] == {
        'course_count': 0, 'course_count_complete': True}
    assert '网页会话' in result['checks']['canvas']['message'] and 'Token 尚未配置' in result['checks']['canvas']['message']
    assert paths == ['/api/v1/courses']
    assert 'synthetic-session-cookie' not in json.dumps(result)
    rows.clear()
    assert not service.status()['checks']['canvas']['verified']
    runtime.close()


def test_canvas_same_root_encrypted_session_cache_works_without_global_keys(tmp_path, settings, monkeypatch):
    from cryptography.fernet import Fernet
    from sjtu_learning_assistant.campus_web_session import CampusSessionCache, SESSION_SERVICE
    client = Mock()
    client.__enter__ = Mock(return_value=client); client.__exit__ = Mock(return_value=False)
    client.probe_course_access.return_value = {'course_count': 0, 'course_count_complete': True}
    runtime, service = checker(tmp_path, settings, canvas_session_factory=lambda _: client)
    key = Fernet.generate_key()
    cache = CampusSessionCache(tmp_path, 'default', key_provider=lambda _: key)
    UnifiedKeychain(native=runtime.native).set_password(SESSION_SERVICE, cache.identity, key.decode())
    assert cache.save([{'domain': 'oc.sjtu.edu.cn', 'path': '/', 'name': 'canvas_session', 'value': 'synthetic-cache-cookie'}])
    blocked = Mock(side_effect=AssertionError('global credentials forbidden'))
    monkeypatch.setattr('sjtu_learning_assistant.campus_web_session.session_key', blocked)
    assert service.verify({'target': 'canvas'})['checks']['canvas']['verified']
    blocked.assert_not_called()
    runtime.close()


def test_empty_live_canvas_session_never_restores_stale_cache(tmp_path, settings):
    from cryptography.fernet import Fernet
    from sjtu_learning_assistant.campus_web_session import CampusSessionCache, SESSION_SERVICE
    runtime, service = checker(tmp_path, settings, canvas_session_loader=lambda: [])
    key = Fernet.generate_key()
    cache = CampusSessionCache(tmp_path, 'default', key_provider=lambda _: key)
    UnifiedKeychain(native=runtime.native).set_password(SESSION_SERVICE, cache.identity, key.decode())
    assert cache.save([{'domain': 'oc.sjtu.edu.cn', 'path': '/', 'name': 'canvas_session', 'value': 'stale-cookie'}])
    assert service.status()['checks']['canvas']['status'] == 'not_configured'
    runtime.close()


def test_live_canvas_cookie_snapshot_only_uses_existing_process(monkeypatch):
    import sys
    import sjtu_learning_assistant.onboarding as onboarding_module
    from sjtu_learning_assistant.onboarding import live_canvas_cookies
    monkeypatch.setattr(onboarding_module, 'sys', SimpleNamespace(platform='darwin'))
    rows = [{'domain': 'oc.sjtu.edu.cn', 'path': '/', 'name': 'session', 'value': 'synthetic-private'}]
    store = SimpleNamespace(getAllCookies_=lambda callback: callback([]))
    browser = SimpleNamespace(stopping=False, session_generation=3,
        store=SimpleNamespace(httpCookieStore=lambda: store), cookie_rows=lambda _: rows)
    process = SimpleNamespace(browser=browser, poll=lambda: None)
    campus = SimpleNamespace(closed=False, lock=threading.RLock(), processes={'default': process})
    monkeypatch.setitem(sys.modules, 'Foundation', SimpleNamespace(NSThread=SimpleNamespace(isMainThread=lambda: True)))
    monkeypatch.setitem(sys.modules, 'PyObjCTools', SimpleNamespace(AppHelper=SimpleNamespace(callAfter=lambda callback: callback())))
    assert live_canvas_cookies(campus) == rows
    campus.processes.clear()
    assert live_canvas_cookies(campus) is None


def test_metadata_write_failure_does_not_leave_memory_verified(tmp_path, monkeypatch):
    service = OnboardingService(tmp_path, identity=lambda _: 'configured',
        probe=lambda _: {'verified': True, 'details': {}})
    monkeypatch.setattr(service, '_save', Mock(side_effect=OSError('synthetic-failure')))
    with pytest.raises(OnboardingError): service.verify({'target': 'browser'})
    assert not service.status()['checks']['browser']['verified']
    assert not service.verifying['browser'].locked()


def test_invalid_saved_canvas_token_is_not_masked_by_valid_web_cookie(tmp_path, settings):
    rows = [{'domain': 'oc.sjtu.edu.cn', 'path': '/', 'name': 'session', 'value': 'valid-web-cookie'}]
    fallback = Mock()
    def factory(token, timeout):
        return CanvasClient(token=token, client=httpx.Client(base_url='https://oc.sjtu.edu.cn',
            transport=httpx.MockTransport(lambda request: httpx.Response(401))))
    runtime, service = checker(tmp_path, settings, canvas_factory=factory,
        canvas_session_loader=lambda: rows, canvas_session_factory=fallback)
    save_key(runtime, 'canvas')
    result = service.verify({'target': 'canvas'})
    assert result['checks']['canvas']['status'] == 'invalid_token'
    assert not result['checks']['canvas']['verified']
    fallback.assert_not_called()
    runtime.close()


def test_onboarding_records_actual_custom_model_without_claiming_client_support(tmp_path, settings):
    settings.ai_model = 'provider/custom-model-v1'
    client = Mock()
    client.test_connection.return_value = 'other'
    runtime, service = checker(tmp_path, settings, ai_factory=lambda **kwargs: client)
    save_key(runtime, 'ai')
    result = service.verify({'target': 'ai'})
    assert result['checks']['ai']['verified']
    assert result['checks']['ai']['details'] == {'model': settings.ai_model, 'text_verified': True}
    runtime.close()


def test_default_disabled_auto_classification_still_verifies_actual_ai_api(tmp_path):
    from sjtu_learning_assistant.local_settings import SettingsStore
    store = SettingsStore(tmp_path / 'settings.json')
    store.update({'ai_key_saved': True})
    assert store.load().ai_enabled is False
    before = store.path.read_bytes()
    calls = []
    def transport(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200, json={'choices': [{'message': {'content': 'OK'}, 'finish_reason': 'stop'}]})
    def factory(**kwargs):
        return OpenAIClassificationClient(**kwargs, transport=httpx.MockTransport(transport))
    runtime = OnboardingRuntime(tmp_path, settings=store.load, ai_factory=factory)
    save_key(runtime, 'ai')
    service = OnboardingService(tmp_path, identity=runtime.identity, probe=runtime.probe)
    result = service.verify({'target': 'ai'})
    assert result['checks']['ai']['verified']
    assert result['checks']['ai']['details']['text_verified']
    assert calls[0]['messages'] == [{'role': 'user', 'content': '只回复 OK'}]
    assert store.load().ai_enabled is False and store.path.read_bytes() == before
    runtime.close()


def test_optional_auto_classification_toggle_keeps_verified_ai_connection(tmp_path, settings):
    settings.ai_enabled = False
    calls = []
    def transport(request):
        calls.append(request)
        return httpx.Response(200, json={'choices': [{'message': {'content': 'OK'}, 'finish_reason': 'stop'}]})
    def factory(**kwargs):
        return OpenAIClassificationClient(**kwargs, transport=httpx.MockTransport(transport))
    runtime, service = checker(tmp_path, settings, ai_factory=factory)
    save_key(runtime, 'ai')
    verified = service.verify({'target': 'ai'})['checks']['ai']
    assert verified['verified']
    for enabled in (True, False):
        settings.ai_enabled = enabled
        assert service.status()['checks']['ai'] == verified
    restarted = OnboardingService(tmp_path, identity=runtime.identity, probe=Mock())
    assert restarted.status()['checks']['ai'] == verified
    assert len(calls) == 1
    runtime.close()


def test_explicit_shared_credentials_work_with_active_disabled_default_settings(tmp_path, monkeypatch):
    from sjtu_learning_assistant.local_settings import SettingsStore
    shared = tmp_path / 'shared'
    active = shared / 'version-profiles' / '2.1'
    active.mkdir(parents=True)
    monkeypatch.setenv('SJTU_APP_SUPPORT_DIR', str(active))
    monkeypatch.setenv('SJTU_VERSION_ROOT', str(shared))
    store = SettingsStore(active / 'settings.json')
    store.update({'ai_key_saved': True})
    assert not store.load().ai_enabled
    calls = []
    def transport(request):
        calls.append(request)
        return httpx.Response(200, json={'choices': [{'message': {'content': 'OK'}, 'finish_reason': 'stop'}]})
    def factory(**kwargs):
        return OpenAIClassificationClient(**kwargs, transport=httpx.MockTransport(transport))
    runtime = OnboardingRuntime(active, credential_root=shared, settings=store.load, ai_factory=factory)
    assert runtime.root == active and runtime.credential_root == shared
    assert runtime.native.directory.parent == shared and runtime.sso.root == active
    save_key(runtime, 'ai')
    runtime.sso.enable_login()
    assert (active / 'local-config' / 'campus-sso.lock').is_file()
    assert not (shared / 'local-config' / 'campus-sso.lock').exists()
    before = store.path.read_bytes()
    service = OnboardingService(active, identity=runtime.identity, probe=runtime.probe)
    result = service.verify({'target': 'ai'})
    assert result['checks']['ai']['verified'] and len(calls) == 1
    assert not store.load().ai_enabled and store.path.read_bytes() == before
    assert service.path.parent == active and service.path.is_file()
    assert not (shared / 'onboarding-verification.json').exists()
    runtime.close()


def test_active_canvas_cache_decrypts_only_with_explicit_shared_credential_key(tmp_path, settings, monkeypatch):
    from cryptography.fernet import Fernet
    from sjtu_learning_assistant.campus_web_session import CampusSessionCache, SESSION_SERVICE
    shared = tmp_path / 'shared'
    active = shared / 'version-profiles' / '2.1'
    active.mkdir(parents=True)
    monkeypatch.setenv('SJTU_APP_SUPPORT_DIR', str(active))
    monkeypatch.setenv('SJTU_VERSION_ROOT', str(shared))
    client = Mock()
    client.__enter__ = Mock(return_value=client); client.__exit__ = Mock(return_value=False)
    client.probe_course_access.return_value = {'course_count': 0, 'course_count_complete': True}
    runtime = OnboardingRuntime(active, credential_root=shared, settings=lambda: settings,
        canvas_session_factory=lambda rows: client)
    key = Fernet.generate_key()
    cache = CampusSessionCache(active, 'default', key_provider=lambda _: key)
    UnifiedKeychain(native=runtime.native).set_password(SESSION_SERVICE, cache.identity, key.decode())
    assert cache.save([{'domain': 'oc.sjtu.edu.cn', 'path': '/', 'name': 'session', 'value': 'synthetic-active-cache'}])
    blocked = Mock(side_effect=AssertionError('global key forbidden'))
    monkeypatch.setattr('sjtu_learning_assistant.campus_web_session.session_key', blocked)
    service = OnboardingService(active, identity=runtime.identity, probe=runtime.probe)
    assert service.verify({'target': 'canvas'})['checks']['canvas']['verified']
    assert cache.path.parent.parent == active and not (shared / 'campus-web-sessions').exists()
    blocked.assert_not_called()
    with pytest.raises(OnboardingError): OnboardingRuntime(active, settings=lambda: settings)
    runtime.close()
