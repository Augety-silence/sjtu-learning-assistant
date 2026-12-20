"""Windows 通道、代际隔离和界面能力回传的协议回归。"""
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from sjtu_learning_assistant import campus_web_automation as automation
from sjtu_learning_assistant import onboarding
from sjtu_learning_assistant.campus_web import CampusWebError


@pytest.fixture
def local_transport(monkeypatch, tmp_path):
    monkeypatch.setattr(automation, '_in_process_transport', lambda: True)
    service = SimpleNamespace(status=lambda: {'supported': True})
    broker = automation.CampusWebBroker(tmp_path, lambda: service).start()
    try:
        yield broker, automation.CampusWebClient(tmp_path)
    finally:
        broker.close()


def test_windows_dispatch_uses_same_protocol_and_closes(local_transport):
    broker, client = local_transport
    assert client.path is None
    assert client.call('status')['execution_connection']['status'] == 'connected'
    for operation, args in (('status', {'extra': True}), ('read', {'site': 'canvas', 'script': 'unsafe'})):
        with pytest.raises(CampusWebError):
            client.call(operation, args, 'test-scope')
    broker.close()
    with pytest.raises(CampusWebError) as error:
        client.call('status')
    assert error.value.category == 'connection'


def test_windows_dispatch_preserves_business_error_and_result_limit(local_transport):
    broker, client = local_transport
    broker.dispatch = Mock(side_effect=CampusWebError('页面已变化', category='conflict', retryable=True))
    with pytest.raises(CampusWebError) as error:
        client.call('read', {'site': 'canvas'}, 'test-scope')
    assert error.value.category == 'conflict' and error.value.retryable
    broker.dispatch = Mock(return_value={'text': 'x' * (automation.MAX_MESSAGE + 1)})
    with pytest.raises(CampusWebError):
        client.call('read', {'site': 'canvas'}, 'test-scope')


def test_windows_dispatch_does_not_replace_other_root_or_live_broker(local_transport, tmp_path):
    broker, client = local_transport
    other = automation.CampusWebBroker(tmp_path, lambda: None)
    try:
        with pytest.raises(CampusWebError): other.start()
        other.close()
        assert client.call('status')['supported'] is True
        with pytest.raises(CampusWebError) as error:
            automation.CampusWebClient(tmp_path / 'different').call('status')
        assert error.value.category == 'connection'
    finally:
        other.close()


def test_windows_water_reader_receives_cancellation_check(local_transport, monkeypatch):
    broker, client = local_transport
    import sjtu_learning_assistant.ai_runtime as runtime
    cancelled = lambda: True
    monkeypatch.setattr(runtime, 'current_cancellation_check', lambda: cancelled)
    broker.dispatch = Mock(return_value={})
    client.call(automation.SHUIYUAN_TOOLS[0], {}, 'test-scope')
    assert broker.dispatch.call_args.kwargs['cancel_check'] is cancelled


@pytest.mark.parametrize('change', ('none', 'generation', 'stopping', 'replacement', 'closed', 'invalid'))
def test_windows_live_cookies_reject_stale_host_without_mac_import(monkeypatch, change):
    monkeypatch.setattr(onboarding, 'sys', SimpleNamespace(platform='win32'))
    browser = SimpleNamespace(stopping=False, session_generation=1)
    process = SimpleNamespace(browser=browser, poll=lambda: None)
    campus = SimpleNamespace(closed=False, lock=threading.RLock(), processes={'default': process})
    rows = [{'domain': 'oc.sjtu.edu.cn', 'path': '/', 'name': 'synthetic', 'value': 'test'}]
    def read(timeout):
        assert timeout == 2.0
        if change == 'generation': browser.session_generation += 1
        if change == 'stopping': browser.stopping = True
        if change == 'replacement': campus.processes['default'] = object()
        if change == 'closed': campus.closed = True
        return None if change == 'invalid' else rows
    browser.live_cookie_rows = read
    if change == 'invalid':
        with pytest.raises(onboarding.OnboardingError): onboarding.live_canvas_cookies(campus)
    else:
        assert onboarding.live_canvas_cookies(campus) == (rows if change == 'none' else None)


@pytest.mark.parametrize('supported', (False, True))
def test_desktop_projects_browser_capability_without_exposing_cookies(supported):
    from desktop_app import DesktopBridge
    service = SimpleNamespace(_effective_settings=lambda: SimpleNamespace(campus_web_access_mode='full'))
    bridge = DesktopBridge(service)
    bridge._campus_browser = SimpleNamespace(supported=supported,
        status=lambda **kwargs: {'supported': supported, 'states': []},
        connect_canvas=lambda: {'status': 'opening'},
        open=lambda *args, **kwargs: {'status': 'opening'})
    for operation, payload in (('status', {}), ('canvas_connect', {}), ('open', {'site': 'canvas'})):
        result = bridge._campus_web(operation, payload)
        assert result['supported'] is supported
        assert result['presentation'] == ('embedded' if supported else 'unavailable')


def test_desktop_windows_uses_native_launcher(monkeypatch):
    import desktop_app
    from sjtu_learning_assistant import campus_web_native_host
    bridge = desktop_app.DesktopBridge(SimpleNamespace())
    provider = lambda: object()
    bridge._campus_view_provider = provider
    launcher = Mock()
    monkeypatch.setattr(campus_web_native_host, 'native_launcher', Mock(return_value=launcher))
    constructor = Mock(return_value=object())
    monkeypatch.setattr(desktop_app, 'CampusWebService', constructor)
    monkeypatch.setattr(desktop_app, 'sys', SimpleNamespace(platform='win32'))
    bridge._campus_service()
    assert constructor.call_args.kwargs['launcher'] is launcher
    campus_web_native_host.native_launcher.assert_called_once_with(provider)
