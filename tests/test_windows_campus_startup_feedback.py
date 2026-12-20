"""Windows 同进程原生宿主失败和已过期校园登录的合成回归。"""
from contextlib import nullcontext
import io
import json
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from sjtu_learning_assistant import campus_web_windows as windows
from sjtu_learning_assistant import campus_web
from sjtu_learning_assistant.campus_sso import CampusSSOService
from sjtu_learning_assistant.campus_web import CampusWebError, CampusWebService
from sjtu_learning_assistant.campus_web_native_host import native_launcher
from sjtu_learning_assistant.onboarding import OnboardingError, OnboardingRuntime


def wait_for(predicate):
    deadline = time.monotonic() + 2
    while not predicate():
        if time.monotonic() >= deadline:
            pytest.fail("合成原生回执未在时限内完成")
        time.sleep(.005)


def assert_action_lock_released(lock):
    """另一线程非阻塞获取成功才证明 RLock 已释放，不依赖 .locked()。"""
    acquired = []
    def probe():
        owns = lock.acquire(blocking=False)
        acquired.append(owns)
        if owns:
            lock.release()
    worker = threading.Thread(target=probe, daemon=True)
    worker.start()
    worker.join(1)
    assert not worker.is_alive() and acquired == [True], '动作锁未对另一线程释放'


@pytest.mark.parametrize("stage", ("initialize", "eof"))
def test_windows_native_failure_releases_waiter_and_never_restarts_on_mount(tmp_path, monkeypatch, stage):
    queue = []
    parent = SimpleNamespace(IsDisposed=False, InvokeRequired=True, BeginInvoke=queue.append)
    monkeypatch.setitem(sys.modules, "System", SimpleNamespace(Action=lambda callback: callback))
    monkeypatch.setattr(sys, "platform", "win32")
    native = SimpleNamespace(event_stream=None, host_parent=None, on_host_shutdown=None,
        create_window=Mock(side_effect=RuntimeError("synthetic native failure") if stage == "initialize" else None),
        handle=Mock(), shutdown=Mock())
    factory = Mock(return_value=native)
    monkeypatch.setattr(windows, "WindowsCampusBrowser", factory)
    root = tmp_path / "中文 空格用户"
    root.mkdir()
    profile = root / "preserved-profile.bin"
    profile.write_bytes(b"synthetic-profile-kept")
    launcher = Mock(wraps=native_launcher(lambda: parent))
    service = CampusWebService(root, launcher=launcher, supported=True)
    results, errors = [], []

    def connect():
        try: results.append(service.connect_canvas())
        except BaseException as error: errors.append(error)

    worker = threading.Thread(target=connect)
    worker.start()
    try:
        wait_for(lambda: bool(service.pending) and bool(queue))
        pending = next(iter(service.pending.values()))
        queue.pop(0)()  # 真实 NativeCampusProcess.initialize 的 Windows 分支。
        process = service.processes["default"]
        if stage == "eof": process.complete(1)  # 原生宿主退出但没有最后的 failed 事件。
        assert pending[1].wait(.5), "native failed/EOF 没有立即释放连接等待者"
        worker.join(1)
        assert not worker.is_alive() and errors == []
        assert results[0]["status"] == "invalid_response"
        assert service.status()["states"][0]["phase"] == "failed"
        assert service.pending == {}
        assert_action_lock_released(service.rpc_locks["default"])
        factory.assert_called_once_with(root.resolve(), "default", "canvas", controlled=True,
                                       context=None, session_cache=process.session_cache)
        assert service.mount("canvas", "default", dict(x=0, y=0, width=400, height=300), visible=False) == {"status": "hidden"}
        with pytest.raises(CampusWebError):
            service.mount("canvas", "default", dict(x=0, y=0, width=400, height=300))
        launcher.assert_called_once()
        assert profile.read_bytes() == b"synthetic-profile-kept"
        while queue: queue.pop(0)()
        new_native = SimpleNamespace(event_stream=None, host_parent=None, on_host_shutdown=None,
            create_window=Mock(), handle=Mock(), shutdown=Mock())
        factory.return_value = new_native
        assert service.open("canvas")["status"] == "opening"
        restarted = service.processes["default"]
        assert restarted is not process and restarted.poll() is None
        while queue: queue.pop(0)()
        assert restarted.browser is new_native and launcher.call_count == 2
        new_native.create_window.assert_called_once_with(show=False)
        assert profile.read_bytes() == b"synthetic-profile-kept"
    finally:
        # 基线失败也释放本测试自己的线程，避免等待真实 42 秒。
        for _, ready, response in list(service.pending.values()):
            response["result"] = dict(status="invalid_response", site="canvas")
            ready.set()
        for process in service.processes.values(): process.complete(1)
        worker.join(1)


class SyntheticStore:
    def __init__(self):
        self.value = json.dumps(dict(version=2, cookies=dict(JAAuthCookie="synthetic-expired"),
            captured_at=1000, generation=1))
    def get_password(self, *_): return self.value
    def set_password(self, *args): self.value = args[-1]


def test_actual_sso_probe_keeps_expired_cookie_unconnected_until_new_login(tmp_path, monkeypatch):
    store, requests = SyntheticStore(), []
    authenticated = False

    def respond(request):
        nonlocal authenticated
        requests.append(request)
        if request.url.host == "my.sjtu.edu.cn":
            if authenticated:
                return httpx.Response(200, text="synthetic campus portal")
            return httpx.Response(302, headers={"location": "https://jaccount.sjtu.edu.cn/jaccount/login"})
        if request.url.host == "jaccount.sjtu.edu.cn":
            if "synthetic-fresh" in request.headers.get("cookie", ""):
                authenticated = True
                return httpx.Response(302, headers={"location": "https://my.sjtu.edu.cn/"})
            return httpx.Response(200, text="synthetic official login")
        if request.url.path == "/service/soap":
            return httpx.Response(200, json={"Body": {"GetInfoResponse": {"name": "synthetic@sjtu.edu.cn"}}})
        if request.url.host == "mail.sjtu.edu.cn":
            return httpx.Response(200, headers={"set-cookie": "ZM_AUTH_TOKEN=synthetic-mail; Path=/; Secure"})
        pytest.fail("非预期的合成请求")

    with httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=False) as client:
        sso = CampusSSOService(tmp_path, store=store, client=client, clock=lambda: 2000)
        sso._transaction = lambda: nullcontext()
        runtime = object.__new__(OnboardingRuntime)
        runtime.sso = sso
        with pytest.raises(OnboardingError) as failure: runtime._browser()
        assert failure.value.status == "needs_login"
        assert not sso.status()["connected"] and json.loads(store.value)["needs_login"]
        count = len(requests)
        sso.enable_login()
        stale_cache = SimpleNamespace(load=lambda: [dict(domain="jaccount.sjtu.edu.cn", path="/", name="JAAuthCookie", value="synthetic-older-cache")])
        monkeypatch.setattr("sjtu_learning_assistant.campus_web_session.CampusSessionCache", Mock(return_value=stale_cache))
        assert not sso.has_login() and not sso.status()["connected"]
        assert len(requests) == count
        assert json.loads(store.value)["cookies"] == dict(JAAuthCookie="synthetic-expired")
        assert sso.status()["login_revision"] == 1000
        sso.capture([dict(domain="jaccount.sjtu.edu.cn", path="/", name="JAAuthCookie", value="synthetic-expired")])
        assert not sso.status()["connected"] and json.loads(store.value)["needs_login"]
        sso.capture([dict(domain="jaccount.sjtu.edu.cn", path="/", name="JAAuthCookie", value="synthetic-fresh")])
        assert runtime._browser()["verified"] is True
        assert sso.status()["connected"] and sso.status()["login_revision"] == 2000


def test_enabling_existing_valid_login_keeps_cookie_and_revision(tmp_path):
    store = SyntheticStore()
    document = json.loads(store.value)
    document["mail"] = dict(token="synthetic-mail", expires_at=10000)
    store.value = json.dumps(document)
    def respond(_): return httpx.Response(200, json={"Body": {"GetInfoResponse": {"name": "synthetic@sjtu.edu.cn"}}})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        sso = CampusSSOService(tmp_path, store=store, client=client, clock=lambda: 2000)
        sso._transaction = lambda: nullcontext()
        runtime = object.__new__(OnboardingRuntime)
        runtime.sso = sso
        assert runtime._browser()["verified"] is True
        before = sso.status()
        sso.enable_login()
        assert runtime._browser()["verified"] is True
        assert sso.status()["connected"] and sso.status()["login_revision"] == before["login_revision"]
        assert json.loads(store.value)["cookies"] == dict(JAAuthCookie="synthetic-expired")


@pytest.mark.parametrize("expired", (True, False))
@pytest.mark.parametrize("trust_change", ("added", "changed", "omitted"))
def test_same_auth_cookie_trust_changes_keep_existing_login_verdict(tmp_path, expired, trust_change):
    store = SyntheticStore()
    document = json.loads(store.value)
    if trust_change != "added": document["cookies"]["JATrustCookie"] = "synthetic-old-trust"
    if expired: document["needs_login"] = True
    store.value = json.dumps(document)
    selected = dict(JAAuthCookie="synthetic-expired")
    if trust_change != "omitted": selected["JATrustCookie"] = "synthetic-new-trust"
    rows = [dict(domain="jaccount.sjtu.edu.cn", path="/", name=name, value=value) for name, value in selected.items()]
    def respond(_): pytest.fail("capture 不应发起网络请求")
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        sso = CampusSSOService(tmp_path, store=store, client=client, clock=lambda: 2000)
        sso._transaction = lambda: nullcontext()
        assert sso.capture(rows) is True
        saved = json.loads(store.value)
        assert saved["cookies"] == selected
        assert bool(saved.get("needs_login")) is expired
        assert sso.status()["login_revision"] == (1000 if expired else 2000)
        assert sso.status()["connected"] is not expired
        sso.enable_login()
        assert sso.has_login() is not expired


@pytest.mark.parametrize("failure", ("network", "server"))
def test_network_or_server_failure_does_not_mark_existing_cookie_expired(tmp_path, failure):
    store = SyntheticStore()
    document = json.loads(store.value)
    document["mail"] = dict(token="synthetic-mail", expires_at=10000)
    store.value = json.dumps(document)
    def respond(request):
        if failure == "network": raise httpx.ConnectError("synthetic network unavailable", request=request)
        return httpx.Response(503, json={"Body": {}})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        sso = CampusSSOService(tmp_path, store=store, client=client, clock=lambda: 2000)
        sso._transaction = lambda: nullcontext()
        runtime = object.__new__(OnboardingRuntime)
        runtime.sso = sso
        with pytest.raises(OnboardingError) as error: runtime._browser()
        assert error.value.status == "network_error"
        assert not json.loads(store.value).get("needs_login")
        before = store.value
        sso.enable_login()
        assert store.value == before and sso.status()["connected"]


@pytest.mark.parametrize("stage", ("portal", "mail"))
@pytest.mark.parametrize("failure", ("network", "server"))
def test_uncached_mail_token_network_or_503_is_not_login_expiry(tmp_path, stage, failure):
    store, requests = SyntheticStore(), []
    failed_host = "my.sjtu.edu.cn" if stage == "portal" else "mail.sjtu.edu.cn"
    def respond(request):
        requests.append(request)
        if request.url.host == failed_host:
            if failure == "network": raise httpx.ConnectError("synthetic network unavailable", request=request)
            return httpx.Response(503, text="synthetic temporarily unavailable")
        if request.url.host == "my.sjtu.edu.cn": return httpx.Response(200, text="synthetic portal")
        if request.url.host == "mail.sjtu.edu.cn": return httpx.Response(200, text="synthetic mail")
        pytest.fail("不应在失败后继续请求 SOAP")
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        sso = CampusSSOService(tmp_path, store=store, client=client, clock=lambda: 2000)
        sso._transaction = lambda: nullcontext()
        runtime = object.__new__(OnboardingRuntime)
        runtime.sso = sso
        before = store.value
        with pytest.raises(OnboardingError) as error: runtime._browser()
        assert error.value.status == "network_error"
        assert store.value == before and not json.loads(store.value).get("needs_login")
        assert requests[-1].url.host == failed_host
        sso.enable_login()
        assert store.value == before and sso.status()["connected"]


def test_eof_releases_private_requests_but_preserves_completed_reply(tmp_path):
    process = SimpleNamespace(stdout=io.StringIO(""), poll=lambda: 1)
    service = CampusWebService(tmp_path, supported=True)
    service.processes["default"] = process
    service.states["default"] = dict(phase="opening", site="canvas", host="")
    ready, completed = threading.Event(), threading.Event()
    completed.set()
    reply = dict(result=dict(status="signed_in", site="canvas"))
    service.canvas_connection = dict(status="signed_in", site="canvas", reused=True)
    service.pending["completed"] = (process, completed, reply)
    cookies = {}
    service.private_cookie_requests["private"] = (process, ready, cookies)
    service._read_events("default", process)
    assert ready.is_set() and cookies == dict(cookies=[])
    assert reply["result"]["status"] == "signed_in"
    assert service.canvas_connection == dict(status="signed_in", site="canvas", reused=True)
    assert service.states["default"]["phase"] == "failed"


@pytest.mark.parametrize("termination", ("closed", "failed", "eof"))
def test_signed_in_canvas_survives_browser_close_or_load_failure(tmp_path, termination):
    event = "" if termination == "eof" else json.dumps(dict(phase=termination, site="canvas", host=""))
    code = 1 if termination == "failed" else 0
    process = SimpleNamespace(stdout=io.StringIO(event), poll=lambda: code, returncode=code)
    service = CampusWebService(tmp_path, supported=True)
    service.processes["default"] = process
    service.states["default"] = dict(phase="loaded", site="canvas", host="")
    service.canvas_connection = dict(status="signed_in", site="canvas", reused=True)
    service._read_events("default", process)
    assert service.status()["canvas_connection"] == dict(status="signed_in", site="canvas", reused=True)
    assert service.pending == {} and service.private_cookie_requests == {}


def test_eof_without_exit_code_or_pending_marks_channel_failed(tmp_path):
    process = SimpleNamespace(stdout=io.StringIO(""), poll=lambda: None, returncode=None, stdin=Mock())
    service = CampusWebService(tmp_path, supported=True)
    service.processes["default"] = process
    service.states["default"] = dict(phase="loaded", site="canvas", host="")
    service.canvas_connection = dict(status="signed_in", site="canvas", reused=True)
    service._read_events("default", process)
    assert service.status()["states"][0]["phase"] == "failed"
    assert service.canvas_connection["status"] == "signed_in"
    with pytest.raises(CampusWebError):
        service.mount("canvas", "default", dict(x=0, y=0, width=400, height=300))
    assert service.mount("canvas", "default", dict(x=0, y=0, width=400, height=300), visible=False) == dict(status="hidden")
    process.stdin.write.assert_not_called()


def test_explicit_retry_replaces_live_failed_windows_host(tmp_path, monkeypatch):
    queue = []
    parent = SimpleNamespace(IsDisposed=False, InvokeRequired=True, BeginInvoke=queue.append)
    monkeypatch.setitem(sys.modules, "System", SimpleNamespace(Action=lambda callback: callback))
    monkeypatch.setattr(sys, "platform", "win32")
    def browser():
        return SimpleNamespace(event_stream=None, host_parent=None, on_host_shutdown=None,
            create_window=Mock(), handle=Mock(), shutdown=Mock())
    factory = Mock(side_effect=lambda *args, **kwargs: browser())
    monkeypatch.setattr(windows, "WindowsCampusBrowser", factory)
    service = CampusWebService(tmp_path, launcher=native_launcher(lambda: parent), supported=True)
    profile = tmp_path / "synthetic-preserved-profile"
    profile.write_bytes(b"synthetic-profile-kept")
    try:
        service.open("canvas")
        queue.pop(0)()
        old = service.processes["default"]
        old.wait = Mock(wraps=old.wait)
        old.stdout.write(json.dumps(dict(phase="failed", site="canvas", host="")) + "\n")
        wait_for(lambda: service.states["default"]["phase"] == "failed")
        assert old.poll() is None
        service.open("canvas")
        assert service.processes["default"] is not old
        assert old.poll() is not None
        old.wait.assert_called_once_with(timeout=2)
        while queue: queue.pop(0)()
        assert factory.call_count == 2
        assert profile.read_bytes() == b"synthetic-profile-kept"
    finally:
        for process in service.processes.values(): process.complete(1)


@pytest.mark.parametrize("kind", ("canvas", "ordinary", "private"))
def test_late_reply_cannot_overwrite_failed_request(tmp_path, kind):
    failed = dict(phase="failed", site="canvas", host="")
    if kind == "private":
        late = dict(type="school_model_cookies", request_id="request", cookies=[dict(name="JAAuthCookie", value="synthetic-late")])
    else:
        late = dict(request_id="request", result=dict(status="signed_in", site="canvas"))
        if kind == "canvas": late["type"] = "canvas_connection"
    process = SimpleNamespace(stdout=io.StringIO(json.dumps(failed) + "\n" + json.dumps(late)), poll=lambda: 1)
    service = CampusWebService(tmp_path, supported=True)
    service.processes["default"] = process
    service.states["default"] = dict(phase="opening", site="canvas", host="")
    service.canvas_connection = dict(status="opening", site="canvas")
    ready, response = threading.Event(), {}
    (service.private_cookie_requests if kind == "private" else service.pending)["request"] = (process, ready, response)
    service._read_events("default", process)
    assert ready.is_set()
    if kind == "private": assert response == dict(cookies=[])
    else: assert response["result"]["status"] == "invalid_response"
    assert service.canvas_connection["status"] == "invalid_response"


def test_connection_timeout_returns_failure_and_releases_action_lock(tmp_path, monkeypatch):
    waits = []
    class TimedOut:
        def wait(self, timeout): waits.append(timeout); return False
    service = CampusWebService(tmp_path, supported=True)
    process = SimpleNamespace(poll=lambda: None)
    service.processes["default"] = process
    service._send = Mock()
    with monkeypatch.context() as timeout_events:
        timeout_events.setattr(campus_web.threading, "Event", TimedOut)
        assert service.connect_canvas()["status"] == "invalid_response"
    assert waits == [42] and service.pending == {}
    assert_action_lock_released(service.rpc_locks["default"])


def test_stale_failed_host_does_not_release_new_host_requests(tmp_path):
    old = SimpleNamespace(stdout=io.StringIO(json.dumps(dict(phase="failed", site="canvas", host=""))), poll=lambda: 1)
    current = SimpleNamespace(poll=lambda: None)
    service = CampusWebService(tmp_path, supported=True)
    service.processes["default"] = current
    service.states["default"] = dict(phase="opening", site="canvas", host="")
    ready = threading.Event()
    service.pending["new-host"] = (current, ready, {})
    service._read_events("default", old)
    assert not ready.is_set() and service.states["default"]["phase"] == "opening"
