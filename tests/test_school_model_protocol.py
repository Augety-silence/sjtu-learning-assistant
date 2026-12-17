"""学校申请读取协议的字节上限、总期限及响应关闭。"""
import json
import threading
import time

import httpx
import pytest

from sjtu_learning_assistant.school_model_protocol import PORTAL, SchoolApplicationClient, SchoolModelError


class Reply(httpx.SyncByteStream):
    closed = False
    def close(self): self.closed = True


def test_oversized_response_stops_reading_at_limit_and_closes_owned_stream():
    class Oversize(Reply):
        def __iter__(self):
            yield b'x' * 8_000_001
            raise AssertionError('response limit must stop before reading further data')
    stream = Oversize()
    client = SchoolApplicationClient([], transport=httpx.MockTransport(
        lambda _: httpx.Response(200, stream=stream)))
    try:
        with pytest.raises(SchoolModelError, match='读取上限'):
            client.request('GET', PORTAL + '/')
        assert stream.closed
        assert not client.client.is_closed
    finally:
        client.close()


def test_near_deadline_sets_remaining_http_timeout(monkeypatch):
    # 配置传播使用可精确表示的时间；真实阻塞期限由后面的流式测试验证。
    monkeypatch.setattr(time, 'monotonic', lambda: 128.0)
    seen = []
    def handle(request):
        seen.append(request.extensions['timeout'])
        return httpx.Response(200, json={'entities': []})
    client = SchoolApplicationClient([], transport=httpx.MockTransport(handle))
    try:
        client.deadline = 128.125
        response = client.request('GET', PORTAL + '/')
        assert response.json() == {'entities': []}
        assert seen[0]['read'] == .125
        assert seen[0]['connect'] == .125
    finally:
        client.close()


def test_slow_response_checks_total_deadline_and_closes_observer():
    class Slow(Reply):
        def __iter__(self):
            time.sleep(.06)
            yield b'{"entities": []}'
    stream = Slow()
    client = SchoolApplicationClient([], transport=httpx.MockTransport(
        lambda _: httpx.Response(200, stream=stream, headers={'content-type': 'application/json'})))
    try:
        client.deadline = time.monotonic() + .02
        with pytest.raises(SchoolModelError, match='超时'):
            client.request('GET', PORTAL + '/')
        assert stream.closed
        assert not any(t.name == 'ai-request-interrupt' and t.is_alive() for t in threading.enumerate())
    finally:
        client.close()


@pytest.mark.parametrize('payload', [[], {}, {'entities': None}, {'entities': {}}, 'text'])
def test_malformed_application_envelopes_remain_safe(payload):
    calls = []
    def handle(request):
        calls.append(request)
        return httpx.Response(200, json=payload)
    client = SchoolApplicationClient([], transport=httpx.MockTransport(handle))
    try:
        with pytest.raises(SchoolModelError, match='格式无效'): client.list_applications()
        assert len(calls) == 2
    finally:
        client.close()


def test_streamed_gzip_json_is_decoded_once():
    import gzip
    payload = {'entities': [{'name': '中文申请'}]}
    compressed = gzip.compress(json.dumps(payload, ensure_ascii=False).encode('utf-8'))
    client = SchoolApplicationClient([], transport=httpx.MockTransport(lambda _:
        httpx.Response(200, content=compressed, headers={'content-encoding': 'gzip',
            'content-type': 'application/json; charset=utf-8'})))
    try:
        assert client.request('GET', PORTAL + '/').json() == payload
    finally:
        client.close()


def test_redirect_headers_do_not_consume_unnecessary_body():
    class Redirect(Reply):
        def __iter__(self):
            raise AssertionError('redirect body must not delay the official next page')
            yield b''
    stream = Redirect()
    calls = []
    def handle(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(302, stream=stream, headers={'Location': PORTAL + '/next'})
        return httpx.Response(200, json={'entities': []})
    client = SchoolApplicationClient([], transport=httpx.MockTransport(handle))
    try:
        assert client.request('GET', PORTAL + '/').json() == {'entities': []}
        assert stream.closed and len(calls) == 2
    finally:
        client.close()


def test_business_failure_preserves_fixed_error_without_response_text():
    response = httpx.Response(200, json={'errno': 1, 'error': 'synthetic-private-upstream-data'})
    with pytest.raises(SchoolModelError) as failure: SchoolApplicationClient.data(response)
    assert failure.value.phase == 'failed'
    assert 'synthetic-private-upstream-data' not in str(failure.value)


def test_invalid_redirect_port_is_a_safe_protocol_error():
    client = SchoolApplicationClient([], transport=httpx.MockTransport(lambda _:
        httpx.Response(302, headers={'Location': 'https://my.sjtu.edu.cn:wrong/'})))
    try:
        with pytest.raises(SchoolModelError): client.request('GET', PORTAL + '/')
    finally:
        client.close()
