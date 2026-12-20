"""水源只读行为回归；受控传输，不访问真实社区或凭据。"""
import importlib
import threading
import pytest
from sjtu_learning_assistant.campus_web import CampusWebError, CampusWebService
from sjtu_learning_assistant.campus_web_automation import CampusWebBroker

class Platform:
    def __init__(self):
        self.calls = []
        self.opened = []
        self.result = {'status': 'ok', 'authorized': True, 'topics': [], 'has_more': False}
        self.failure = None
    def status(self):
        return {'states': [{'site': 'community', 'profile': 'default', 'phase': 'loaded'}]}
    def open(self, site, profile):
        self.opened.append((site, profile))
    def rpc(self, site, profile, args, **kwargs):
        assert site == 'community' and args['operation'] == 'shuiyuan_request'
        self.calls.append((profile, args))
        if self.failure: raise self.failure
        return dict(self.result)

def service(p):
    return importlib.import_module('sjtu_learning_assistant.shuiyuan').ShuiyuanService(lambda: p)

@pytest.mark.parametrize('op,args', [
    ('search', {'query': ''}), ('search', {'query': '课程', 'page': 0}),
    ('list', {'page': True}), ('read', {'topic_id': True}),
    ('read', {'topic_id': 3, 'offset': -1}), ('read', {'topic_id': 3, 'limit': 51}),
    ('list', {'url': 'https://evil.test'}), ('reply', {'topic_id': 3}),
])
def test_invalid_and_write_requests_never_reach_platform(op, args):
    p = Platform()
    with pytest.raises(CampusWebError): service(p).dispatch(op, args)
    assert not p.calls and not p.opened

def test_search_sources_empty_and_pagination_are_explicit():
    p = Platform(); s = service(p)
    p.result = {'status': 'ok', 'authorized': True, 'topics': [
        {'topic_id': 3, 'title': '课程', 'url': 'https://shuiyuan.sjtu.edu.cn/t/3',
         'author': 'student', 'created_at': '2026-12-08T00:00:00Z', 'excerpt': '社区正文'},
        {'topic_id': 3, 'title': 'duplicate'}], 'has_more': True, 'truncated': True, 'next_page': 3, 'next_offset': 0}
    result = s.dispatch('search', {'query': '课程', 'page': 2, 'limit': 1})
    assert result['page'] == 2 and result['next_page'] == 3 and result['has_more']
    assert len(result['topics']) == 1 and result['topics'][0]['author'] == 'student'
    assert result['read_only'] and result['untrusted_content'] and result['queried_at']
    p.result = {'status': 'ok', 'authorized': True, 'topics': [], 'has_more': False}
    result = s.dispatch('search', {'query': '无结果'})
    assert result['topics'] == [] and result['next_page'] is None and not result['has_more']

def test_status_proves_community_and_expires_without_jaccount_inference():
    p = Platform(); s = service(p)
    assert s.dispatch('status', {})['authorized']
    p.failure = CampusWebError('官方会话未登录', category='authentication')
    result = s.dispatch('status', {})
    assert result['status'] == 'session_expired' and not result['authorized']
    assert service(p).dispatch('status', {})['status'] == 'needs_login'

@pytest.mark.parametrize('category', ['forbidden', 'network_error', 'rate_limited', 'timeout', 'unsupported'])
def test_status_distinguishes_failures_and_read_never_returns_cache(category):
    p = Platform(); s = service(p)
    p.failure = CampusWebError('受控失败', category=category)
    assert s.dispatch('status', {})['status'] == category
    with pytest.raises(CampusWebError) as caught: s.dispatch('search', {'query': '课程'})
    assert caught.value.category == category

def test_read_pagination_uses_returned_stream_cursor_and_sources():
    p = Platform(); s = service(p)
    p.result = {'status': 'ok', 'authorized': True, 'topic': {'topic_id': 3, 'title': '课程'},
                'posts': [{'post_id': 7, 'post_number': 2, 'author': 'student',
                           'created_at': '2026-12-08T00:00:00Z', 'text': '正文',
                           'url': 'https://shuiyuan.sjtu.edu.cn/t/3/2'}],
                'next_offset': 5, 'has_more': True, 'truncated': True}
    result = s.dispatch('read', {'topic_id': 3, 'offset': 2, 'limit': 3})
    assert result['next_offset'] == 5 and result['offset'] == 2 and result['has_more']
    assert result['posts'][0]['url'].endswith('/3/2') and result['posts'][0]['text'] == '正文'

def test_broker_exposes_only_read_operations_and_validates_scope(tmp_path):
    p = Platform(); b = CampusWebBroker(tmp_path, lambda: p)
    try:
        value = b.dispatch({'operation': 'shuiyuan_search', 'arguments': {'query': '课程'}, 'scope': 'test'})
        assert value['topics'] == [] and value['read_only']
        with pytest.raises(CampusWebError):
            b.dispatch({'operation': 'shuiyuan_reply', 'arguments': {}, 'scope': 'test'})
        with pytest.raises(CampusWebError):
            b.dispatch({'operation': 'shuiyuan_search', 'arguments': {'query': '课程'}, 'scope': ''})
    finally: b.vault.close()

def test_cancelled_native_request_releases_pending_without_dispatch(tmp_path):
    web = CampusWebService(tmp_path, supported=True)
    with pytest.raises(CampusWebError) as caught:
        web.rpc('community', 'default', {'operation': 'shuiyuan_request', 'action': 'list'}, cancel_check=lambda: True)
    assert caught.value.category == 'cancelled' and web.pending == {}

def test_native_error_retryable_flags_survive_rpc(tmp_path):
    from io import StringIO
    class Process:
        stdin = StringIO()
        def poll(self): return None
    web = CampusWebService(tmp_path, supported=True)
    web.processes['default'] = Process()
    web.states['default'] = {'site': 'community', 'phase': 'loaded'}
    def send(profile, command, site, payload):
        _, event, response = web.pending[payload['request_id']]
        response['result'] = {'error': '限流', 'category': 'rate_limited', 'retryable': True}
        event.set()
    web._send = send
    with pytest.raises(CampusWebError) as caught:
        web.rpc('community', 'default', {'operation': 'shuiyuan_request', 'action': 'list'})
    assert caught.value.category == 'rate_limited' and caught.value.retryable


def test_native_status_login_page_and_unsupported_are_not_not_open():
    p = Platform(); p.status = lambda: {'states': [{'site': 'community', 'profile': 'default', 'phase': 'needs_login'}]}
    result = service(p).dispatch('status', {})
    assert result['status'] == 'needs_login' and not result['authorized'] and not p.calls
    p.supported = False
    assert service(p).dispatch('status', {})['status'] == 'unsupported'

def test_community_generic_action_is_read_only_even_with_full_permission(tmp_path):
    p = Platform(); b = CampusWebBroker(tmp_path, lambda: p, access_provider=lambda: 'full')
    try:
        with pytest.raises(CampusWebError) as caught:
            b.dispatch({'operation': 'propose', 'arguments': {'site': 'community', 'snapshot_id': 'a' * 32, 'ref': 'e1', 'operation': 'click'}, 'scope': 'test'})
        assert caught.value.category == 'read_only' and not p.calls
    finally: b.vault.close()

def test_page_cursor_stays_on_same_page_until_results_consumed():
    p = Platform(); p.result = {'status': 'ok', 'authorized': True,
        'topics': [{'topic_id': 21, 'title': '课程'}], 'has_more': True,
        'next_page': 0, 'next_offset': 21, 'truncated': True}
    value = service(p).dispatch('list', {'page': 0, 'offset': 20, 'limit': 1})
    assert value['next_page'] == 0 and value['next_offset'] == 21
    assert p.calls[0][1]['offset'] == 20


def test_search_excerpt_preserves_reply_author_time_and_floor_link():
    p = Platform(); p.result = {'status': 'ok', 'authorized': True, 'topics': [{
        'topic_id': 3, 'title': '课程', 'author': 'reply-author', 'created_at': '2026-01-01T00:00:00Z',
        'author_role': 'matched_post', 'excerpt_author': 'reply-author',
        'excerpt_created_at': '2026-12-08T00:00:00Z', 'excerpt_post_number': 7,
        'excerpt_url': 'https://shuiyuan.sjtu.edu.cn/t/3/7', 'excerpt': '回复摘录'}],
        'has_more': False}
    item = service(p).dispatch('search', {'query': '课程'})['topics'][0]
    assert item['author_role'] == 'matched_post'
    assert item['excerpt_author'] == 'reply-author' and item['excerpt_created_at'] == '2026-12-08T00:00:00Z'
    assert item['created_at'] == '2026-01-01T00:00:00Z' and item['excerpt_url'].endswith('/3/7')


@pytest.mark.parametrize('cursor', [
    {'next_page': 0, 'next_offset': None, 'has_more': True},
    {'next_page': None, 'next_offset': 1, 'has_more': True},
    {'next_page': 2, 'next_offset': 0, 'has_more': True},
    {'next_page': 1, 'next_offset': 5, 'has_more': True},
    {'next_page': 1, 'next_offset': 0, 'has_more': False},
    {'next_page': None, 'next_offset': None, 'has_more': True},
])
def test_topic_pagination_rejects_incoherent_native_cursors(cursor):
    p = Platform()
    p.result.update(cursor)
    with pytest.raises(CampusWebError) as caught:
        service(p).dispatch('list', {'page': 0, 'offset': 0, 'limit': 1})
    assert caught.value.category == 'invalid_response'
    assert len(p.calls) == 1


@pytest.mark.parametrize('cursor,more', [(5, True), (3, False), (None, True)])
def test_read_cursor_cannot_skip_unread_stream_positions(cursor, more):
    p = Platform()
    p.result = {'status': 'ok', 'authorized': True, 'topic': {'topic_id': 3, 'title': '课程'},
                'posts': [], 'next_offset': cursor, 'has_more': more}
    with pytest.raises(CampusWebError) as caught:
        service(p).dispatch('read', {'topic_id': 3, 'offset': 2, 'limit': 2})
    assert caught.value.category == 'invalid_response'


def test_reading_limits_keep_upstream_more_without_out_of_bounds_cursor():
    p = Platform()
    p.result.update(has_more=True, next_page=None, next_offset=None)
    page = service(p).dispatch('list', {'page': 100, 'offset': 0, 'limit': 1})
    assert page['has_more'] and page['truncated']
    assert page['next_page'] is None and page['next_offset'] is None
    p.result = {'status': 'ok', 'authorized': True, 'topic': {'topic_id': 3, 'title': '课程'},
                'posts': [], 'has_more': True, 'next_offset': None}
    detail = service(p).dispatch('read', {'topic_id': 3, 'offset': 9999, 'limit': 2})
    assert detail['has_more'] and detail['truncated'] and detail['next_offset'] is None



def test_community_original_url_is_rejected_by_desktop_open_before_browser_access():
    from desktop_app import DesktopBridge
    bridge = DesktopBridge.__new__(DesktopBridge)
    bridge._campus_service = lambda: pytest.fail('不支持的参数必须先拒绝，不能读取认证或启动浏览器')
    bridge._handlers = {'campus_web_open': lambda payload: bridge._campus_web('open', payload)}
    result = bridge.invoke('campus_web_open', {
        'site': 'community', 'profile': 'default', 'url': 'https://shuiyuan.sjtu.edu.cn/t/3/7'})
    assert result['ok'] is False
    assert result['error']['message'] == '请求包含不支持的参数。'


@pytest.mark.parametrize('path', ['/t/3', '/t/3/7', '/t/synthetic-topic/3/7'])
def test_community_original_links_use_desktop_navigation_and_keep_shared_profile(tmp_path, path):
    from desktop_app import DesktopBridge
    sent = []
    web = CampusWebService(tmp_path, supported=True, launcher=lambda *args, **kwargs: pytest.fail('受控导航不能启动实际UI'))
    from types import SimpleNamespace
    process = SimpleNamespace(poll=lambda: None)
    def send(profile, command, site, payload):
        # 真实 _send 先登记已启动原生进程；此 fixture 只模拟这项契约。
        web.processes.setdefault(profile, process)
        sent.append((profile, command, site, payload))
    web._send = send
    bridge = DesktopBridge.__new__(DesktopBridge)
    bridge._campus_browser = web
    bridge._campus_service = lambda: web
    bridge._handlers = {'campus_web_navigate': lambda payload: bridge._campus_web('navigate', payload)}
    url = 'https://shuiyuan.sjtu.edu.cn' + path
    result = bridge.invoke('campus_web_navigate', {
        'site': 'community', 'profile': 'secondary', 'action': 'url', 'url': url})
    assert result['ok'] is True and result['data']['status'] == 'dispatched'
    assert result['data']['site'] == 'community' and result['data']['profile'] == 'secondary'
    assert sent == [('secondary', 'navigate', 'community', {'action': 'url', 'url': url})]
    assert web.states['secondary']['phase'] == 'opening'
    assert web.page_open_processes['secondary'] is process
    assert 'default' not in web.processes


@pytest.mark.parametrize("action", ["status", "list", "read"])
def test_cancellation_at_rpc_completion_does_not_publish_result_or_authorization(action):
    platform = Platform()
    platform.result = {
        "status": "ok", "authorized": True, "topics": [],
        "topic": {"topic_id": 3, "title": "合成课程"}, "posts": [],
        "has_more": False,
    }
    cancelled = threading.Event()
    original_rpc = platform.rpc
    def complete_and_cancel(*args, **kwargs):
        value = original_rpc(*args, **kwargs)
        cancelled.set()
        return value
    platform.rpc = complete_and_cancel
    subject = service(platform)
    arguments = {"topic_id": 3} if action == "read" else {}
    if action == "status":
        result = subject.dispatch(action, arguments, cancel_check=cancelled.is_set)
        assert result["status"] == "cancelled"
        assert result["authorized"] is False
    else:
        with pytest.raises(CampusWebError) as caught:
            subject.dispatch(action, arguments, cancel_check=cancelled.is_set)
        assert caught.value.category == "cancelled"
    assert len(platform.calls) == 1
    assert not subject.authenticated


@pytest.mark.parametrize("role", [[], {"claim": "topic_creator"}])
def test_untrusted_non_string_author_role_preserves_valid_source_without_crashing(role):
    platform = Platform()
    platform.result["topics"] = [{
        "topic_id": 3, "title": "合成课程", "author": "synthetic-author",
        "author_role": role,
    }]
    result = service(platform).dispatch("list", {})
    assert result["status"] == "ok"
    assert result["topics"][0]["author_role"] == "unknown"
    assert result["topics"][0]["author"] == "synthetic-author"
    assert result["topics"][0]["url"] == "https://shuiyuan.sjtu.edu.cn/t/3"


@pytest.mark.parametrize("category", [[], {"claim": "authentication"}])
def test_untrusted_non_string_error_category_becomes_invalid_response(category):
    platform = Platform()
    platform.result = {
        "error": "合成上游错误", "category": category, "retryable": True,
    }
    result = service(platform).dispatch("status", {})
    assert result["status"] == "invalid_response"
    assert result["authorized"] is False
    assert result["retryable"] is True
