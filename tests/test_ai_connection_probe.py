"""连接检查验证当前模型和首个正文，而非文件分类或完整生成。"""
from concurrent.futures import Future, ThreadPoolExecutor
import json
import threading
from types import SimpleNamespace

import httpx
import pytest

from sjtu_learning_assistant.ai_classifier import AIClassificationError, OpenAIClassificationClient
from sjtu_learning_assistant.dashboard_service import DashboardError, DashboardService
from sjtu_learning_assistant.local_settings import SettingsStore


@pytest.mark.parametrize('model', ['deepseek-chat', 'deepseek-reasoner', 'qwen'])
def test_connection_checks_actual_model_with_minimal_text_request(model):
    calls = []
    def handle(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200, json={'choices': [{'message': {'content': 'OK'}}]})
    client = OpenAIClassificationClient(api_key='synthetic-key', model=model,
        transport=httpx.MockTransport(handle), limiter=lambda: None)
    try:
        assert client.test_connection() == 'other'
        assert calls[0]['model'] == model
        assert len(calls) == 1
        assert sum(len(m['content']) for m in calls[0]['messages']) < 100
        assert calls[0]['max_tokens'] <= 512
    finally:
        client.close()


def test_connection_finishes_at_first_visible_text_and_closes_stream():
    class Reply(httpx.SyncByteStream):
        closed = False
        def __iter__(self):
            yield b'data: {"choices":[{"delta":{"reasoning_content":"thinking"}}]}\n\n'
            yield b'data: {"choices":[{"delta":{"content":"OK"}}]}\n\n'
            raise AssertionError('connection test must not wait for entire answer')
        def close(self): self.closed = True
    stream = Reply()
    client = OpenAIClassificationClient(api_key='synthetic-key', model='deepseek-reasoner',
        transport=httpx.MockTransport(lambda _: httpx.Response(200, stream=stream,
            headers={'content-type': 'text/event-stream'})), limiter=lambda: None)
    try:
        assert client.test_connection() == 'other'
        assert stream.closed
        assert not client._client.is_closed
    finally:
        client.close()


def test_reasoning_alone_cannot_pass_connection_test():
    client = OpenAIClassificationClient(api_key='synthetic-key', model='deepseek-reasoner',
        transport=httpx.MockTransport(lambda _: httpx.Response(200,
            text='data: {"choices":[{"delta":{"reasoning_content":"thinking"}}]}\n\ndata: [DONE]\n\n',
            headers={'content-type': 'text/event-stream'})), limiter=lambda: None)
    try:
        with pytest.raises(AIClassificationError) as failure: client.test_connection()
        assert failure.value.category == 'response_format'
    finally:
        client.close()


@pytest.mark.parametrize('category,retryable', [('authentication', False), ('timeout', True),
    ('network', True), ('endpoint_or_model', False), ('upstream_service', True)])
def test_dashboard_preserves_connection_error_category(tmp_path, category, retryable):
    store = SettingsStore(tmp_path / 'settings.json')
    store.update({'ai_key_saved': True})
    class Client:
        def test_connection(self):
            raise AIClassificationError('固定脱敏错误', category=category)
    service = DashboardService(SimpleNamespace(), settings_store=store,
        ai_key_loader=lambda: 'synthetic-key', ai_client_factory=lambda **_: Client())
    try:
        with pytest.raises(DashboardError) as failure: service.test_ai_connection()
        assert failure.value.category == category
        assert failure.value.retryable is retryable
        assert str(failure.value) == '固定脱敏错误'
    finally:
        service.close()


def test_concurrent_connection_tests_share_inflight_only(tmp_path, monkeypatch):
    store = SettingsStore(tmp_path / 'settings.json')
    store.update({'ai_key_saved': True})
    entered, release = threading.Event(), threading.Event()
    calls = []
    waiting = threading.Event()
    class SharedFuture(Future):
        def result(self, timeout=None):
            waiting.set()
            return super().result(timeout=timeout)
    monkeypatch.setattr('sjtu_learning_assistant.dashboard_service.Future', SharedFuture)
    class Client:
        def test_connection(self):
            calls.append(None)
            entered.set()
            assert release.wait(2)
            return 'other'
    service = DashboardService(SimpleNamespace(), settings_store=store,
        ai_key_loader=lambda: 'synthetic-key', ai_client_factory=lambda **_: Client())
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(service.test_ai_connection)
            assert entered.wait(1)
            second = pool.submit(service.test_ai_connection)
            assert waiting.wait(1)
            release.set()
            assert first.result()['text_verified'] and second.result()['text_verified']
            assert len(calls) == 1
        assert service.test_ai_connection()['ok']
        assert len(calls) == 2
        assert service._ai_test_pending == {}
    finally:
        release.set()
        service.close()


def test_connection_configuration_change_cannot_report_old_success(tmp_path):
    store = SettingsStore(tmp_path / 'settings.json')
    store.update({'ai_key_saved': True})
    class Client:
        def test_connection(self):
            service._bump_config_revision('ai')
            return 'other'
    service = DashboardService(SimpleNamespace(), settings_store=store,
        ai_key_loader=lambda: 'synthetic-key', ai_client_factory=lambda **_: Client())
    try:
        with pytest.raises(DashboardError) as failure: service.test_ai_connection()
        assert failure.value.category == 'configuration'
        assert not service._ai_test_pending
    finally:
        service.close()


def test_connection_deadline_cancels_runtime_queue_without_http_call(tmp_path):
    from sjtu_learning_assistant.ai_runtime import SharedAIRuntime
    requests = []
    client = OpenAIClassificationClient(api_key='synthetic-key',
        transport=httpx.MockTransport(lambda request: requests.append(request)), limiter=lambda: None)
    runtime = SharedAIRuntime(tmp_path / 'runtime.sqlite3', 'synthetic', max_inflight=0)
    client._runtime = runtime
    try:
        with pytest.raises(AIClassificationError) as failure: client.test_connection(timeout_seconds=.03)
        assert failure.value.category == 'timeout'
        assert not requests
        with runtime._db() as db:
            row = db.execute('SELECT outcome,ended FROM requests').fetchone()
        assert row[0] == 'cancelled' and row[1] is not None
    finally:
        client.close()


@pytest.mark.parametrize('shutdown', [False, True])
def test_stalled_native_http_probe_stops_and_releases_observer(shutdown):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import time
    received, release = threading.Event(), threading.Event()
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers['Content-Length']))
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.end_headers()
            self.wfile.write(b'data: {"choices":[{"delta":{"reasoning_content":"thinking"}}]}\n\n')
            self.wfile.flush()
            received.set()
            release.wait(3)
        def log_message(self, *args): pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    client = OpenAIClassificationClient(api_key='synthetic-key',
        base_url=f'http://127.0.0.1:{server.server_port}', limiter=lambda: None)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(client.test_connection, timeout_seconds=1 if shutdown else .08)
            assert received.wait(1)
            if shutdown:
                client.close()
            with pytest.raises(AIClassificationError) as failure: pending.result(timeout=2)
            assert failure.value.category == ('cancelled' if shutdown else 'timeout')
        assert not any(t.name=='ai-request-interrupt' and t.is_alive() for t in threading.enumerate())
    finally:
        release.set()
        client.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=1)
