"""浏览器授权联动、多上下文会话同步与防图书馆座位抢占回归测试。"""
import io
import json
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from cryptography.fernet import Fernet

from sjtu_learning_assistant.campus_sso import CampusSSOService
from sjtu_learning_assistant.campus_web import (
    BACKGROUND_FACILITY_SITES,
    CampusWebService,
    SITES,
)
from sjtu_learning_assistant.campus_web_session import (
    CampusSessionCache,
    ja_auth_cookie_value,
    shared_sso_rows,
)
from sjtu_learning_assistant.onboarding import live_canvas_cookies


class FakeProcess:
    def __init__(self, stdout_lines=()):
        self.stdin = io.StringIO()
        self.stdout = io.StringIO("".join(stdout_lines))
        self.returncode = None

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self.returncode = 0
        return 0

    def terminate(self):
        self.returncode = 0

    def kill(self):
        self.returncode = 0


def attach_running(root, site, profile="default", **state):
    child = root.for_site(site, profile)
    process = FakeProcess()
    child.processes[profile] = process
    child.states[profile] = dict(phase="loaded", site=site, host="", **state)
    child.page_open_processes[profile] = process
    return child, process


def sent_messages(process):
    return [
        json.loads(line)
        for line in process.stdin.getvalue().splitlines()
        if line.strip()
    ]


def test_sites_order_places_everyday_campus_platforms_before_facilities():
    keys = list(SITES)
    assert keys.index("canvas") < keys.index("library_seat")
    assert keys.index("mail") < keys.index("library_seat")
    assert keys.index("drive") < keys.index("library_seat")
    assert keys.index("portal") < keys.index("library_seat")
    assert {"library_seat", "library_space", "meeting"} == set(BACKGROUND_FACILITY_SITES)


def test_stale_context_cannot_clobber_fresh_sso_cookie_in_session_cache(tmp_path):
    key = Fernet.generate_key()
    cache = CampusSessionCache(tmp_path, "default", key_provider=lambda _: key)
    fresh = [
        {
            "name": "JAAuthCookie",
            "domain": "jaccount.sjtu.edu.cn",
            "path": "/",
            "value": "fresh-ja-cookie",
            "secure": True,
            "http_only": True,
            "expires": None,
        }
    ]
    assert cache.save(fresh)
    stale_and_site = [
        {
            "name": "JAAuthCookie",
            "domain": "jaccount.sjtu.edu.cn",
            "path": "/",
            "value": "old-expired-ja-cookie",
            "secure": True,
            "http_only": True,
            "expires": None,
        },
        {
            "name": "canvas_session",
            "domain": "oc.sjtu.edu.cn",
            "path": "/",
            "value": "canvas-val",
            "secure": True,
            "http_only": True,
            "expires": None,
        },
    ]
    assert cache.save(stale_and_site, preserve_existing_sso=True)
    reloaded = cache.load()
    assert ja_auth_cookie_value(reloaded) == "fresh-ja-cookie"
    assert any(r["name"] == "canvas_session" for r in reloaded)
    assert ja_auth_cookie_value(shared_sso_rows(tmp_path, "default", 0, cache=cache)) == "fresh-ja-cookie"


def test_session_updated_broadcasts_sync_session_to_same_profile_siblings_only(tmp_path):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    mail_child, mail_proc = attach_running(root, "mail", "default")
    _, canvas_proc = attach_running(root, "canvas", "default")
    _, drive_proc = attach_running(root, "drive", "default")
    _, sec_canvas_proc = attach_running(root, "canvas", "secondary")

    # Simulate mail child receiving a session_updated event on stdout
    mail_proc.stdout = io.StringIO(json.dumps({"type": "session_updated", "site": "mail"}) + "\n")
    mail_child._read_events("default", mail_proc)

    assert sent_messages(mail_proc) == []
    assert sent_messages(canvas_proc) == [{"command": "sync_session", "site": "canvas"}]
    assert sent_messages(drive_proc) == [{"command": "sync_session", "site": "drive"}]
    assert sent_messages(sec_canvas_proc) == []


def test_sync_login_generation_updates_running_default_contexts_only(tmp_path):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    _, mail_proc = attach_running(root, "mail", "default")
    _, drive_proc = attach_running(root, "drive", "default")
    _, sec_proc = attach_running(root, "mail", "secondary")

    sso = CampusSSOService(tmp_path)
    try:
        sso.disconnect()
        sso.enable_login()
        gen = sso.generation()
    finally:
        sso.close()

    res = root.sync_login_generation("default", gen, clear_sso_cookies=True)
    assert res["updated"] == 2
    assert sent_messages(mail_proc) == [
        {"command": "sync_login_generation", "site": "mail", "generation": gen, "clear_sso_cookies": True}
    ]
    assert sent_messages(drive_proc) == [
        {"command": "sync_login_generation", "site": "drive", "generation": gen, "clear_sso_cookies": True}
    ]
    assert sent_messages(sec_proc) == []


def test_close_context_does_not_promote_background_library_seat_to_foreground(tmp_path):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    # Background service opens library_seat without activating
    attach_running(root, "library_seat", "default")
    # User opens and activates drive
    attach_running(root, "drive", "default")
    root.activate("drive", "default")

    before = root.status()
    assert before["foreground"] == {"default": "drive"}
    lib_row = next(r for r in before["contexts"] if r["site"] == "library_seat")
    drive_row = next(r for r in before["contexts"] if r["site"] == "drive")
    assert lib_row.get("background_only") is True
    assert drive_row.get("background_only") is None

    root.close_context("drive", "default")
    after = root.status()
    assert "default" not in after["foreground"]


def test_clearing_profiles_recovers_if_child_fails(tmp_path):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    child, _ = attach_running(root, "drive", "default")
    root._clear_account = Mock()
    root.clear("default", confirmed=True)
    with pytest.raises(Exception):
        root.for_site("mail", "default")
    # Child fails during clear instead of reaching 'cleared'
    child.states["default"]["phase"] = "failed"
    # for_site must reconcile clearing_profiles automatically instead of wedging forever
    mail_child = root.for_site("mail", "default")
    assert mail_child.context_id == "mail"


def test_live_canvas_cookies_reads_canvas_context_even_when_mail_is_foreground(tmp_path, monkeypatch):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    mail_child, mail_proc = attach_running(root, "mail", "default")
    canvas_child, canvas_proc = attach_running(root, "canvas", "default")
    root.activate("mail", "default")

    canvas_rows = [
        {
            "name": "_legacy_normandy_session",
            "domain": "oc.sjtu.edu.cn",
            "path": "/",
            "value": "canvas-cookie",
            "secure": True,
            "http_only": True,
            "expires": None,
        }
    ]
    mail_proc.browser = SimpleNamespace(
        stopping=False,
        session_generation=1,
        live_cookie_rows=lambda timeout=2.0: [],
        cookie_rows=lambda cookies: [],
        store=SimpleNamespace(
            httpCookieStore=lambda: SimpleNamespace(getAllCookies_=lambda cb: cb([]))
        ),
    )
    canvas_proc.browser = SimpleNamespace(
        stopping=False,
        session_generation=1,
        live_cookie_rows=lambda timeout=2.0: list(canvas_rows),
        cookie_rows=lambda cookies: list(cookies),
        store=SimpleNamespace(
            httpCookieStore=lambda: SimpleNamespace(getAllCookies_=lambda cb: cb(canvas_rows))
        ),
    )

    if sys.platform == "darwin":
        fake_foundation = SimpleNamespace(
            NSThread=SimpleNamespace(isMainThread=lambda: False),
        )
        fake_apphelper = SimpleNamespace(callAfter=lambda fn, *a: fn(*a))
        monkeypatch.setitem(sys.modules, "Foundation", fake_foundation)
        monkeypatch.setitem(sys.modules, "PyObjCTools", SimpleNamespace(AppHelper=fake_apphelper))
        monkeypatch.setitem(sys.modules, "PyObjCTools.AppHelper", fake_apphelper)

    rows = live_canvas_cookies(root)
    assert rows == canvas_rows


def test_macos_open_site_before_session_ready_never_emits_closed_phase():
    import ast
    from pathlib import Path

    source = Path(__file__).resolve().parents[1] / "sjtu_learning_assistant" / "campus_web_macos.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    browser_cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "CampusBrowser")
    init_fn = next(node for node in browser_cls.body if isinstance(node, ast.FunctionDef) and node.name == "__init__")
    open_fn = next(node for node in browser_cls.body if isinstance(node, ast.FunctionDef) and node.name == "open_site")

    # Verify __init__ initializes self.phase = 'opening' (never 'closed')
    phase_assigns = [
        ast.unparse(node.value)
        for node in ast.walk(init_fn)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Attribute) and t.attr == "phase" for t in node.targets)
    ]
    assert phase_assigns == ["'opening'"]

    # Execute open_site with a stub browser whose session_ready is False and phase was 'closed'
    namespace = {"SITES": SITES}
    exec(compile(ast.Module(body=[open_fn], type_ignores=[]), str(source), "exec"), namespace)
    emitted = []
    stub = SimpleNamespace(
        context="portal",
        clearing=False,
        session_ready=False,
        session_pending_site=None,
        phase="closed",
        web=object(),
        cancel_canvas_connection=lambda: None,
        show_primary=lambda: emitted.append(stub.phase),
        emit=lambda phase, _web: emitted.append(phase),
    )
    namespace["open_site"](stub, "portal")
    assert stub.session_pending_site == "portal"
    assert stub.phase == "opening"
    assert emitted == ["opening"]


def test_canvas_resume_sso_auto_continues_once_when_jaccount_cookie_present():
    import ast
    import time
    from pathlib import Path
    from urllib.parse import urlsplit

    source = Path(__file__).resolve().parents[1] / "sjtu_learning_assistant" / "campus_web_macos.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    browser_cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "CampusBrowser")
    resume_fn = next(node for node in browser_cls.body if isinstance(node, ast.FunctionDef) and node.name == "resume_sso")
    after_sync_fn = next(
        node for node in browser_cls.body if isinstance(node, ast.FunctionDef) and node.name == "_after_shared_session_sync"
    )

    loaded_urls = []
    fake_foundation = SimpleNamespace(
        NSURL=SimpleNamespace(URLWithString_=lambda u: u),
        NSURLRequest=SimpleNamespace(requestWithURL_=lambda u: u),
    )
    namespace = {
        "SITES": SITES,
        "urlsplit": urlsplit,
        "time": time,
        "Foundation": fake_foundation,
    }
    exec(compile(ast.Module(body=[resume_fn, after_sync_fn], type_ignores=[]), str(source), "exec"), namespace)

    fake_view = SimpleNamespace(
        URL=lambda: SimpleNamespace(absoluteString=lambda: "https://oc.sjtu.edu.cn/login/canvas"),
        isLoading=lambda: False,
        loadRequest_=lambda req: loaded_urls.append(req),
    )
    stub = SimpleNamespace(
        web=fake_view,
        site="canvas",
        phase="loaded",
        auth="needs_login",
        stopping=False,
        clearing=False,
        rpc_busy=False,
        sso_revision=0,
        sso_attempts={},
        sso_last_attempt={},
        canvas_private_navigation=False,
        canvas_connection=None,
        known_ja_auth_cookie=None,
        resume_sso=lambda view: namespace["resume_sso"](stub, view),
    )

    # Without an active JAAuthCookie, Canvas login page is left untouched
    namespace["resume_sso"](stub, fake_view)
    assert loaded_urls == []

    # With an active JAAuthCookie, Canvas auto-continues via /login/openid_connect ONCE
    stub.known_ja_auth_cookie = "valid-ja-cookie"
    namespace["resume_sso"](stub, fake_view)
    assert loaded_urls == ["https://oc.sjtu.edu.cn/login/openid_connect"]
    assert stub.sso_attempts["canvas"] == 1

    # Second call does not loop
    namespace["resume_sso"](stub, fake_view)
    assert len(loaded_urls) == 1

    # Shared session sync resets attempt and retries Canvas SSO
    namespace["_after_shared_session_sync"](stub)
    assert len(loaded_urls) == 2
    assert loaded_urls[-1] == "https://oc.sjtu.edu.cn/login/openid_connect"
