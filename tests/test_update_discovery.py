"""只读版本发现的缓存、并发、错误契约和桌面桥接验证。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
import pytest

from desktop_app import DesktopBridge
from sjtu_learning_assistant.dashboard_service import DashboardError, DashboardService
from sjtu_learning_assistant.update_discovery import (
    FAILURE_CACHE_SECONDS,
    SUCCESS_CACHE_SECONDS,
    UpdateDiscovery,
    discovery_error,
)
from sjtu_learning_assistant.update_service import (
    DEFAULT_RELEASE_API_URL,
    DownloadPlan,
    InvalidUpdateMetadataError,
    ReleaseMetadata,
    UpdateCheck,
    UpdateService,
    UpdateServiceError,
)


def candidate() -> UpdateCheck:
    page = 'https://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/v2.1.7'
    name = 'SJTU-Learning-Assistant-2.1.7-Windows-x64-Portable.zip'
    url = 'https://github.com/Augety-silence/sjtu-learning-assistant/releases/download/v2.1.7/' + name
    release = ReleaseMetadata('2.1.7', 'v2.1.7', page, None, '版本说明', False, ())
    plan = DownloadPlan('2.1.7', name, url, 100, 'a' * 64, None, page)
    return UpdateCheck('2.1.6', '2.1.7', True, release, plan)


class Clock:
    def __init__(self):
        self.value = 0.0
        self.origin = datetime(2026, 12, 18, tzinfo=timezone.utc)

    def monotonic(self):
        return self.value

    def now(self):
        return self.origin + timedelta(seconds=self.value)


def discovery(service=None):
    clock = Clock()
    if service is None:
        service = SimpleNamespace(current_version='2.1.6', check=Mock(return_value=candidate()))
    return UpdateDiscovery(service, clock=clock.monotonic, now=clock.now), service, clock


def failed(*, cause=None, text='错误正文含私密内容'):
    failure = UpdateServiceError(text)
    failure.__cause__ = cause
    return failure


def dashboard(service):
    instance = object.__new__(DashboardService)
    instance._client_lock = threading.RLock()
    instance._closed = False
    instance.update_service = service
    instance.automatic_updater = Mock()
    instance.automatic_updater.status.return_value = {'phase': 'downloading'}
    return instance


def windows_service(transport):
    service = UpdateService('2.1.6', transport=httpx.MockTransport(transport))
    service.check = Mock(side_effect=lambda **kwargs: UpdateService.check(
        service, system='Windows', machine='AMD64', **kwargs))
    return service


def test_success_cache_expires_at_four_hours_without_installing():
    reader, service, clock = discovery()
    first = reader.read()
    assert first['update_available']
    assert first['discovery'] == dict(checked_at=clock.now().isoformat(),
        last_success_at=clock.now().isoformat(),
        next_check_at=(clock.now() + timedelta(hours=4)).isoformat(),
        cached=False, stale=False, error=None)
    clock.value = SUCCESS_CACHE_SECONDS - 0.01
    assert reader.read()['discovery']['cached']
    service.check.assert_called_once_with(prefer_portable=sys.platform != 'win32')
    clock.value = SUCCESS_CACHE_SECONDS
    assert not reader.read()['discovery']['cached']
    assert service.check.call_count == 2


def test_failed_refresh_keeps_candidate_and_retries_only_after_cooldown():
    reader, service, clock = discovery()
    first = reader.read()
    service.check.side_effect = failed(cause=httpx.ReadTimeout('secret-key=user-path'))
    clock.value = SUCCESS_CACHE_SECONDS
    stale = reader.read()
    assert stale['update_available']
    assert stale['download_plan'] == first['download_plan']
    assert stale['discovery']['stale']
    assert stale['discovery']['error']['code'] == 'timeout'
    assert stale['discovery']['last_success_at'] == first['discovery']['checked_at']
    assert 'secret-key' not in json.dumps(stale)
    assert reader.read()['discovery']['cached']
    assert service.check.call_count == 2
    clock.value += FAILURE_CACHE_SECONDS
    service.check.side_effect = None
    refreshed = reader.read()
    assert not refreshed['discovery']['stale']
    assert refreshed['discovery']['error'] is None
    assert service.check.call_count == 3


def test_initial_failure_reports_unconfirmed_result_and_default_version():
    reader, service, _ = discovery()
    service.current_version = None
    service.check.side_effect = failed(cause=httpx.ConnectError('/Users/秘密 api_key=123'))
    result = reader.read()
    from sjtu_learning_assistant import __version__
    assert result['current_version'] == __version__
    assert result['latest_version'] == __version__
    assert not result['update_available']
    assert result['release'] is None and result['download_plan'] is None
    assert result['discovery']['last_success_at'] is None
    assert not result['discovery']['stale']
    assert result['discovery']['error']['code'] == 'network'
    assert 'api_key' not in json.dumps(result)


@pytest.mark.parametrize(('failure', 'code', 'retryable'), [
    (failed(cause=httpx.ReadTimeout('private')), 'timeout', True),
    (failed(cause=httpx.ConnectError('private')), 'network', True),
    (failed(cause=OSError('private')), 'network', True),
    (InvalidUpdateMetadataError('private'), 'invalid_metadata', False),
    (failed(), 'unavailable', True),
])
def test_errors_are_fixed_safe_codes(failure, code, retryable):
    result = discovery_error(failure)
    assert result['code'] == code
    assert result['retryable'] is retryable
    assert 'private' not in result['message']


@pytest.mark.parametrize(('status', 'expected'), [(403, 'rate_limited'), (429, 'rate_limited'), (500, 'unavailable')])
def test_http_error_classification_hides_url_and_body(status, expected):
    request = httpx.Request('GET', 'https://example.com/?token=private')
    response = httpx.Response(status, request=request, text='private')
    cause = httpx.HTTPStatusError('private', request=request, response=response)
    assert discovery_error(failed(cause=cause))['code'] == expected
    assert 'private' not in json.dumps(discovery_error(failed(cause=cause)))


def test_snapshots_do_not_allow_caller_to_mutate_cache():
    reader, service, clock = discovery()
    result = reader.read()
    result['release']['notes'] = '污染'
    result['download_plan']['sha256'] = '污染'
    result['discovery']['next_check_at'] = '污染'
    clean = reader.read()
    assert clean['release']['notes'] == '版本说明'
    assert clean['download_plan']['sha256'] == 'a' * 64
    clock.value = SUCCESS_CACHE_SECONDS
    service.check.side_effect = failed()
    result = reader.read()
    result['discovery']['error']['message'] = '污染'
    assert reader.read()['discovery']['error']['message'] != '污染'


def test_concurrent_callers_share_request_and_later_refresh_is_explicit():
    entered, release = threading.Event(), threading.Event()
    def check(**kwargs):
        entered.set()
        assert release.wait(5)
        return candidate()
    service = SimpleNamespace(current_version='2.1.6', check=Mock(side_effect=check))
    reader, _, clock = discovery(service)
    with ThreadPoolExecutor(max_workers=2) as pool:
        leader = pool.submit(reader.read)
        assert entered.wait(5)
        shared = reader.pending
        assert shared is not None
        follower_entered = threading.Event()
        original = shared.result
        def wait_for_shared(*args, **kwargs):
            follower_entered.set()
            return original(*args, **kwargs)
        with patch.object(shared, 'result', side_effect=wait_for_shared):
            follower = pool.submit(reader.read)
            assert follower_entered.wait(5)
            assert service.check.call_count == 1
            release.set()
            assert not leader.result(timeout=5)['discovery']['cached']
            assert follower.result(timeout=5)['discovery']['cached']
    assert reader.pending is None
    clock.value = SUCCESS_CACHE_SECONDS
    assert not reader.read()['discovery']['cached']
    assert service.check.call_count == 2


def test_follower_timeout_does_not_cancel_or_replace_running_refresh():
    entered, release = threading.Event(), threading.Event()
    reader, service, clock = discovery()
    first = reader.read()
    def check(**kwargs):
        entered.set()
        assert release.wait(5)
        return candidate()
    service.check.side_effect = check
    clock.value = SUCCESS_CACHE_SECONDS
    with ThreadPoolExecutor(max_workers=1) as pool:
        leader = pool.submit(reader.read)
        assert entered.wait(5)
        shared = reader.pending
        try:
            with patch.object(shared, 'result', side_effect=TimeoutError):
                waiting = reader.read()
            assert waiting['discovery']['error']['code'] == 'timeout'
            assert waiting['discovery']['stale']
            assert waiting['download_plan'] == first['download_plan']
            assert reader.pending is shared and not shared.cancelled()
            assert reader.error is None
        finally:
            release.set()
        assert leader.result(timeout=5)['discovery']['error'] is None
    assert reader.read()['discovery']['error'] is None


def test_unexpected_program_error_is_not_cached_and_can_be_retried():
    reader, service, _ = discovery()
    service.check.side_effect = RuntimeError('program error')
    with pytest.raises(RuntimeError):
        reader.read()
    assert reader.pending is None
    assert reader.checked_at is None
    service.check.side_effect = None
    assert reader.read()['update_available']
    assert service.check.call_count == 2


def test_dashboard_discovery_does_not_start_or_poll_active_installation():
    service = SimpleNamespace(current_version='2.1.6', check=Mock(return_value=candidate()))
    instance = dashboard(service)
    first = instance.update_discover()
    assert first['automatic_install'] == (sys.platform != 'win32')
    assert first['update_available']
    assert instance.update_discover()['discovery']['cached']
    service.check.assert_called_once_with(prefer_portable=sys.platform != 'win32')
    instance.automatic_updater.start.assert_not_called()
    instance.automatic_updater.status.assert_not_called()


def test_closed_dashboard_refuses_new_requests():
    service = SimpleNamespace(current_version='2.1.6', check=Mock(return_value=candidate()))
    instance = dashboard(service)
    instance._closed = True
    with pytest.raises(DashboardError, match='关闭'):
        instance.update_discover()
    service.check.assert_not_called()


def test_desktop_bridge_discovery_rejects_install_force_and_arbitrary_paths():
    service = SimpleNamespace(update_discover=Mock(return_value={'update_available': True}))
    bridge = DesktopBridge(service)
    for payload in ({'url': 'https://example.com'}, {'path': 'C:/a.exe'},
                    {'force': True}, {'install': True}, {'asset_name': 'a.exe'}):
        result = bridge.invoke('update_discover', payload)
        assert not result['ok'] and result['error']['code'] == 'operation_failed'
    service.update_discover.assert_not_called()
    assert bridge.invoke('update_discover') == {'ok': True, 'data': {'update_available': True}}
    service.update_discover.assert_called_once_with()


def test_official_metadata_and_sha_are_checked_without_download_or_install():
    result = candidate()
    name = result.download_plan.asset_name
    url = result.download_plan.download_url
    payload = dict(tag_name='v2.1.7', html_url=result.release.page_url,
        draft=False, prerelease=False, assets=[
            dict(name=name, browser_download_url=url, size=100),
            dict(name=name+'.sha256', browser_download_url=url+'.sha256', size=100)])
    requests = []
    def transport(request):
        requests.append(str(request.url))
        if str(request.url) == DEFAULT_RELEASE_API_URL:
            return httpx.Response(200, json=payload)
        assert str(request.url) == url + '.sha256'
        return httpx.Response(200, text='a' * 64 + '  ' + name)
    service = windows_service(transport)
    reader, _, _ = discovery(service)
    found = reader.read()
    assert found['download_plan']['sha256'] == 'a' * 64
    assert requests == [DEFAULT_RELEASE_API_URL, url + '.sha256']


@pytest.mark.parametrize('phase', ['headers', 'body', 'redirect'])
def test_metadata_budget_closes_stream_on_slow_headers_body_or_redirect(phase):
    clock = Clock()
    closed = []
    class Stream(httpx.SyncByteStream):
        def __iter__(self):
            if phase == 'body':
                clock.value = 31
                yield b'{}'
            elif phase != 'headers':
                yield b'{}'
        def close(self):
            closed.append(True)
    count = 0
    def transport(request):
        nonlocal count
        count += 1
        if phase == 'headers':
            clock.value = 31
        elif phase == 'redirect':
            clock.value = 16 * count
            return httpx.Response(302, headers={'location': DEFAULT_RELEASE_API_URL}, stream=Stream())
        return httpx.Response(200, stream=Stream())
    service = UpdateService('2.1.6', transport=httpx.MockTransport(transport))
    with patch('sjtu_learning_assistant.update_service.time.monotonic', side_effect=clock.monotonic):
        with pytest.raises(UpdateServiceError, match='超时') as captured:
            service._get(DEFAULT_RELEASE_API_URL, purpose='metadata', maximum=100)
    assert isinstance(captured.value.__cause__, httpx.TimeoutException)
    assert closed and len(closed) == count
    assert count <= 2


def test_discovery_shares_one_budget_with_checksum_and_resets_after_failure():
    clock = Clock()
    known = candidate()
    name, url = known.download_plan.asset_name, known.download_plan.download_url
    payload = dict(tag_name='v2.1.7', html_url=known.release.page_url,
        draft=False, prerelease=False, assets=[
            dict(name=name, browser_download_url=url, size=100),
            dict(name=name+'.sha256', browser_download_url=url+'.sha256', size=100)])
    requests = []
    def transport(request):
        requests.append((str(request.url), request.extensions['timeout'].copy()))
        if str(request.url) == DEFAULT_RELEASE_API_URL:
            clock.value += 20
            return httpx.Response(200, json=payload)
        clock.value += 11
        return httpx.Response(200, text='a' * 64 + '  ' + name)
    service = windows_service(transport)
    reader, _, _ = discovery(service)
    with patch('sjtu_learning_assistant.update_service.time.monotonic', side_effect=clock.monotonic):
        result = reader.read()
        assert result['discovery']['error']['code'] == 'timeout'
        assert result['discovery']['last_success_at'] is None
        assert [request[0] for request in requests] == [DEFAULT_RELEASE_API_URL, url + '.sha256']
        assert requests[-1][1]['read'] == 10
        # 失败后的手动只读请求拥有独立预算，ContextVar 已被恢复。
        service.transport = httpx.MockTransport(lambda request: httpx.Response(200, content=b'{}'))
        assert service._get(DEFAULT_RELEASE_API_URL, purpose='metadata', maximum=100).content == b'{}'


def test_discovery_api_limit_and_official_page_fallback_share_budget():
    clock = Clock()
    requests = []
    def transport(request):
        requests.append(request.extensions['timeout'].copy())
        if len(requests) == 1:
            clock.value += 24
            return httpx.Response(403, text='private upstream body')
        clock.value += 7
        return httpx.Response(200, text='official page delayed')
    service = UpdateService('2.1.6', transport=httpx.MockTransport(transport))
    reader, _, _ = discovery(service)
    with patch('sjtu_learning_assistant.update_service.time.monotonic', side_effect=clock.monotonic):
        result = reader.read()
    assert result['discovery']['error']['code'] == 'timeout'
    assert len(requests) == 2
    assert requests[-1]['connect'] == 6 and requests[-1]['read'] == 6
    assert 'private' not in json.dumps(result)
