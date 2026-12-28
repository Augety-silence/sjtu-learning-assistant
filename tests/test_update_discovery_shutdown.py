"""通过本地真实套接字验证只读版本检查关窗取消及资源归属。"""
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
import pytest

from sjtu_learning_assistant.update_discovery import UpdateDiscovery
from sjtu_learning_assistant.update_service import UpdateService, UpdateServiceError


@pytest.mark.parametrize('phase', ['headers', 'body'])
def test_close_interrupts_native_header_and_body_wait_and_ends_followers(phase):
    received, release, follower_waiting = threading.Event(), threading.Event(), threading.Event()
    body = json.dumps(dict(tag_name='v2.1.6',
        html_url='https://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/v2.1.6',
        draft=False, prerelease=False, assets=[])).encode()
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if phase == 'headers':
                received.set()
                release.wait(5)
            self.send_response(200)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            try:
                if phase == 'body':
                    self.wfile.write(body[:1])
                    self.wfile.flush()
                    received.set()
                    release.wait(5)
                    self.wfile.write(body[1:])
                else:
                    self.wfile.write(body)
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    reader = UpdateDiscovery(UpdateService('2.1.6'))
    owned_clients, owned_responses, owned_sockets = [], [], []
    original_request = httpx.HTTPTransport.handle_request
    original_exit_client = httpx.Client.__exit__
    original_close_response = httpx.Response.close
    def loopback(transport, request):
        # 仅测试 transport 改写到本地；生产仍校验原固定 HTTPS GitHub 地址。
        extensions = dict(request.extensions)
        trace = extensions.get('trace')
        def tracked_trace(event, info):
            if event == 'connection.connect_tcp.complete':
                owned_sockets.append(info['return_value'].get_extra_info('socket'))
            if trace is not None:
                trace(event, info)
        extensions['trace'] = tracked_trace
        local = httpx.Request(request.method,
            request.url.copy_with(scheme='http', host='127.0.0.1', port=server.server_port),
            headers=request.headers, content=request.content, extensions=extensions)
        return original_request(transport, local)
    def exit_client(client, *args):
        result = original_exit_client(client, *args)
        owned_clients.append(client)
        return result
    def close_response(response):
        original_close_response(response)
        owned_responses.append(response)
    observer_ids = {id(thread) for thread in threading.enumerate() if thread.name == 'ai-request-interrupt'}
    try:
        with patch.object(httpx.HTTPTransport, 'handle_request', loopback), \
             patch.object(httpx.Client, '__exit__', exit_client), \
             patch.object(httpx.Response, 'close', close_response), \
             ThreadPoolExecutor(max_workers=2) as pool:
            leader = pool.submit(reader.read)
            try:
                assert received.wait(2)
                shared = reader.pending
                original_result = shared.result
                def wait_for_shared(*args, **kwargs):
                    follower_waiting.set()
                    return original_result(*args, **kwargs)
                with patch.object(shared, 'result', side_effect=wait_for_shared):
                    follower = pool.submit(reader.read)
                    assert follower_waiting.wait(1)
                    started = time.monotonic()
                    close = getattr(reader, 'close', lambda: False)
                    close()
                    for pending in (leader, follower):
                        with pytest.raises(UpdateServiceError, match='停止|关闭'):
                            pending.result(timeout=.8)
                    assert time.monotonic() - started < 1.5
                assert reader.pending is None
                assert reader.result is None
                assert reader.checked_at is None and reader.last_success_at is None
                assert owned_clients and all(client.is_closed for client in owned_clients)
                assert owned_sockets and all(connection.fileno() == -1 for connection in owned_sockets)
                if phase == 'body':
                    assert owned_responses and all(response.is_closed for response in owned_responses)
                assert not any(thread.name == 'ai-request-interrupt' and id(thread) not in observer_ids
                    and thread.is_alive() for thread in threading.enumerate())
            finally:
                release.set()
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=1)


def test_close_cancels_only_discovery_and_preserves_same_service_manual_request():
    received = {'discovery': threading.Event(), 'manual': threading.Event()}
    released = threading.Event()
    roles = threading.local()
    body = json.dumps(dict(tag_name='v2.1.6',
        html_url='https://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/v2.1.6',
        draft=False, prerelease=False, assets=[])).encode()
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            received[self.headers['X-Test-Role']].set()
            released.wait(5)
            try:
                self.send_response(200)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    service = UpdateService('2.1.6')
    reader = UpdateDiscovery(service)
    original = httpx.HTTPTransport.handle_request
    def loopback(transport, request):
        headers = dict(request.headers)
        headers['X-Test-Role'] = roles.value
        local = httpx.Request(request.method,
            request.url.copy_with(scheme='http', host='127.0.0.1', port=server.server_port),
            headers=headers, content=request.content, extensions=request.extensions)
        return original(transport, local)
    def discover():
        roles.value = 'discovery'
        return reader.read()
    def manual():
        roles.value = 'manual'
        return service.check(prefer_portable=True)
    try:
        with patch.object(httpx.HTTPTransport, 'handle_request', loopback), ThreadPoolExecutor(max_workers=2) as pool:
            pending_discovery = pool.submit(discover)
            try:
                assert received['discovery'].wait(2)
                pending_manual = pool.submit(manual)
                assert received['manual'].wait(2)
                assert reader.close()
                with pytest.raises(UpdateServiceError, match='停止|关闭'):
                    pending_discovery.result(timeout=.8)
                assert not pending_manual.done()
                released.set()
                assert pending_manual.result(timeout=2).latest_version == '2.1.6'
            finally:
                released.set()
    finally:
        released.set()
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=1)


def test_noncooperative_work_has_bounded_close_and_cannot_overwrite_previous_cache():
    from sjtu_learning_assistant.update_service import ReleaseMetadata, UpdateCheck
    entered, released = threading.Event(), threading.Event()
    release = ReleaseMetadata('2.1.6', 'v2.1.6',
        'https://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/v2.1.6',
        None, '已确认版本', False, ())
    known = UpdateCheck('2.1.6', '2.1.6', False, release, None)
    service = SimpleNamespace(current_version='2.1.6', check=Mock(return_value=known))
    clock = SimpleNamespace(value=0)
    reader = UpdateDiscovery(service, clock=lambda: clock.value)
    first = reader.read()
    def check(**kwargs):
        entered.set()
        assert released.wait(5)
        return known
    service.check.side_effect = check
    clock.value = 4 * 60 * 60
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(reader.read)
        try:
            assert entered.wait(1)
            started = time.monotonic()
            assert not reader.close()
            assert .9 <= time.monotonic() - started < 1.5
            assert not pending.done()
            with pytest.raises(UpdateServiceError, match='停止|关闭'):
                reader.read()
            released.set()
            with pytest.raises(UpdateServiceError, match='停止|关闭'):
                pending.result(timeout=1)
            assert reader.result is known
            assert reader.checked_at == first['discovery']['checked_at']
            assert reader.last_success_at == first['discovery']['last_success_at']
            assert reader.error is None
            assert reader.close()
        finally:
            released.set()


def test_dashboard_update_discover_returns_promptly_when_closing_during_network_wait(tmp_path):
    from sjtu_learning_assistant.dashboard_service import DashboardError, DashboardService
    from sjtu_learning_assistant.local_settings import SettingsStore
    service = DashboardService(SimpleNamespace(), settings_store=SettingsStore(tmp_path / 'settings.json'))
    entered, release = threading.Event(), threading.Event()
    discovery = Mock()
    def read():
        entered.set()
        release.wait(5)
        return {'update_available': False}
    discovery.read.side_effect = read
    discovery.close.return_value = False
    service._update_discovery_instance = discovery
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(service.update_discover)
            assert entered.wait(2)
            service.close()
            with pytest.raises(DashboardError, match='关闭'):
                pending.result(timeout=1)
    finally:
        release.set()
        service.close()


def test_dashboard_shutdown_closes_discovery_before_other_services(tmp_path):
    from sjtu_learning_assistant.dashboard_service import DashboardError, DashboardService
    from sjtu_learning_assistant.local_settings import SettingsStore
    service = DashboardService(SimpleNamespace(), settings_store=SettingsStore(tmp_path / 'settings.json'))
    discovery = Mock()
    service._update_discovery_instance = discovery
    def close():
        with pytest.raises(DashboardError, match='关闭'):
            service.update_discover()
        return True
    discovery.close.side_effect = close
    try:
        service.close()
        service.close()
        discovery.close.assert_called_once_with()
        assert service._closed
    finally:
        service.close()
