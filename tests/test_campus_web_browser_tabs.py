"""内置多标签弹出浏览器（动态 tab_* 上下文）契约与隔离测试。"""
from __future__ import annotations

import ast
import io
import json
from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest

from desktop_app import DesktopBridge
from sjtu_learning_assistant.campus_web import (
    MAX_BROWSER_TABS,
    SITES,
    CampusWebError,
    CampusWebService,
    address_target,
    is_browser_tab,
    navigation_kind,
    validate_context,
    validate_site,
)
from sjtu_learning_assistant.campus_web_layout import clipped_scaled_rect


class FakeProcess:
    def __init__(self, events=None):
        self.stdin = io.StringIO()
        self.stdout = io.StringIO(
            "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in (events or []))
        )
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


def attach_running(root: CampusWebService, site: str, profile: str = "default", **state):
    child = root.for_site(site, profile, allow_tab=is_browser_tab(site))
    proc = FakeProcess()
    child.processes[profile] = proc
    child.states[profile] = dict(phase="loaded", site=site, host="", **state)
    child.page_open_processes[profile] = proc
    return child, proc


def sent_messages(proc: FakeProcess):
    return [json.loads(line) for line in proc.stdin.getvalue().splitlines()]


def test_tab_validation_keeps_business_sites_strict():
    assert is_browser_tab("tab_a1b2c3")
    assert validate_context("tab_a1b2c3") == "tab_a1b2c3"
    assert validate_context("canvas") == "canvas"
    with pytest.raises(CampusWebError):
        validate_site("tab_a1b2c3")
    for invalid in (
        "",
        "tab_",
        "tab_../canvas",
        "tab_ABC",
        "tab_" + "a" * 20,
        "other_1",
    ):
        assert not is_browser_tab(invalid)
        with pytest.raises(CampusWebError):
            validate_context(invalid)


def test_tab_navigation_stays_in_own_tab_and_preserves_sidebar_foreground(tmp_path):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    canvas_child, canvas_proc = attach_running(root, "canvas", surface_mode="embedded")
    root.activate("canvas")

    tab1, tab1_proc = attach_running(root, "tab_one1", surface_mode="embedded")
    tab2, tab2_proc = attach_running(root, "tab_two2", surface_mode="embedded")

    res1 = root.navigate("tab_one1", "default", "url", "https://oc.sjtu.edu.cn/courses/42")
    assert res1["context"] == "tab_one1"
    assert sent_messages(tab1_proc)[-1]["command"] == "navigate"
    assert sent_messages(tab1_proc)[-1]["site"] == "tab_one1"
    assert sent_messages(tab1_proc)[-1]["url"] == "https://oc.sjtu.edu.cn/courses/42"
    assert sent_messages(canvas_proc) == []

    res2 = root.navigate("tab_two2", "default", "url", "https://github.com/example/repo")
    assert res2["context"] == "tab_two2"
    # Activating tab_two2 hides embedded tab_one1, while sidebar foreground stays canvas.
    assert any(
        msg["command"] == "mount" and msg["visible"] is False
        for msg in sent_messages(tab1_proc)
    )
    assert root.foreground == {"default": "canvas"}

    status = root.status(include_address=True)
    assert [row["site"] for row in status["contexts"]] == ["canvas"]
    assert [row["site"] for row in status["states"]] == ["canvas"]
    assert {row["context"] for row in status["browser_tabs"]} == {"tab_one1", "tab_two2"}


def test_tab_events_preserve_title_and_new_tab_requests_with_ack(tmp_path):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    child = root.for_site("tab_reader1", "default", allow_tab=True)
    proc = FakeProcess(
        events=[
            {
                "phase": "loaded",
                "site": "tab_reader1",
                "host": "oc.sjtu.edu.cn",
                "url": "https://oc.sjtu.edu.cn/courses/1",
                "display_url": "https://oc.sjtu.edu.cn/courses/1?tab=home",
                "title": "  高等数学   课程主页  ",
                "navigation": {"can_go_back": True, "can_go_forward": False},
            },
            {
                "type": "new_tab_request",
                "url": "https://example.edu/article?id=9",
                "source_site": "tab_reader1",
            },
            {
                "type": "new_tab_request",
                "url": "javascript:alert(1)",
                "source_site": "tab_reader1",
            },
        ]
    )
    child.processes["default"] = proc
    child._read_events("default", proc)

    status = root.status(include_address=True)
    assert len(status["browser_tabs"]) == 1
    tab_row = status["browser_tabs"][0]
    assert tab_row["title"] == "高等数学 课程主页"
    assert tab_row["display_url"] == "https://oc.sjtu.edu.cn/courses/1"
    assert tab_row["navigation"] == {"can_go_back": True, "can_go_forward": False}

    assert len(status["pending_tabs"]) == 1
    pending = status["pending_tabs"][0]
    assert pending["url"] == "https://example.edu/article?id=9"
    assert pending["source_site"] == "tab_reader1"

    # Calling status() again does not drain pending_tabs until explicitly acked.
    assert len(root.status()["pending_tabs"]) == 1

    root.ack_pending_tabs([pending["id"]])
    assert root.status()["pending_tabs"] == []


def test_non_tab_context_cannot_emit_pending_tabs_and_rpc_rejects_tabs(tmp_path):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    canvas = root.for_site("canvas", "default")
    proc = FakeProcess(
        events=[
            {
                "type": "new_tab_request",
                "url": "https://example.edu/from-canvas",
                "source_site": "canvas",
            }
        ]
    )
    canvas.processes["default"] = proc
    canvas._read_events("default", proc)
    assert root.status()["pending_tabs"] == []

    attach_running(root, "tab_blockrpc")
    with pytest.raises(CampusWebError):
        root.rpc("tab_blockrpc", "default", {"operation": "read"})


def test_tab_limit_close_and_clear_fanout(tmp_path):
    root = CampusWebService(tmp_path, supported=True, multi_context=True)
    procs = []
    for index in range(MAX_BROWSER_TABS):
        _, proc = attach_running(root, f"tab_limit{index}")
        procs.append(proc)

    with pytest.raises(CampusWebError, match=str(MAX_BROWSER_TABS)):
        root.for_site("tab_overflow", "default", allow_tab=True)

    root._clear_account = Mock()
    root.close_context("tab_limit0", "default")
    assert procs[0].poll() == 0
    root._clear_account.assert_not_called()

    # After closing one tab, a new tab can be created.
    _, replacement_proc = attach_running(root, "tab_new1")
    root.clear("default", confirmed=True)
    root._clear_account.assert_called_once_with("default")
    assert sent_messages(replacement_proc)[-1]["command"] == "clear"


def test_desktop_bridge_campus_web_ack_tabs_validation(tmp_path):
    class DummyService:
        pass

    bridge = DesktopBridge(DummyService())
    campus = CampusWebService(tmp_path, supported=True, multi_context=True)
    child = campus.for_site("tab_ack1", "default", allow_tab=True)
    child.pending_tabs.append(
        {"id": "req1", "url": "https://example.edu", "source_site": "tab_ack1", "profile": "default"}
    )
    bridge._campus_browser = campus

    bad = bridge.invoke("campus_web_ack_tabs", {"ids": "not-a-list"})
    assert not bad["ok"]

    ok = bridge.invoke("campus_web_ack_tabs", {"ids": ["req1"]})
    assert ok["ok"]
    assert campus.status()["pending_tabs"] == []


@pytest.mark.parametrize(
    ("module_name", "class_name"),
    [
        ("campus_web_macos.py", "CampusBrowser"),
        ("campus_web_windows.py", "WindowsCampusBrowser"),
    ],
)
def test_native_accepts_context_allows_urls_for_tabs(module_name, class_name):
    source = (Path(__file__).resolve().parents[1] / "sjtu_learning_assistant" / module_name).read_text(encoding="utf-8")
    tree = ast.parse(source)
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == class_name)
    method = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == "accepts_context")
    ns = {"SITES": SITES, "address_target": address_target}
    exec(compile(ast.Module(body=[method], type_ignores=[]), f"<{module_name}>", "exec"), ns)

    owner = SimpleNamespace(context="tab_abc123")
    accepts = MethodType(ns["accepts_context"], owner)
    assert accepts({"command": "navigate", "site": "tab_abc123", "action": "url", "url": "https://oc.sjtu.edu.cn/courses/1"})
    assert accepts({"command": "navigate", "site": "tab_abc123", "action": "url", "url": "https://example.org/docs"})
    assert not accepts({"command": "navigate", "site": "tab_other", "action": "url", "url": "https://example.org"})
    assert not accepts({"command": "canvas_connect", "site": "tab_abc123"})
    assert not accepts({"command": "navigate", "site": "tab_abc123", "action": "url", "url": "javascript:alert(1)"})


def test_cli_main_accepts_tab_contexts_and_rejects_invalid(monkeypatch):
    import sys
    from types import ModuleType
    from sjtu_learning_assistant import campus_web

    captured = {}

    def fake_run_browser(root, profile, site, *, controlled=False, context=None):
        captured.update(profile=profile, site=site, controlled=controlled, context=context)
        return 0

    monkeypatch.setattr(campus_web, "available", lambda: True)
    # Stub platform-specific browser runners without importing macOS AppKit/WebKit on Linux/Windows.
    fake_mac = ModuleType("sjtu_learning_assistant.campus_web_macos")
    fake_mac.run_browser = fake_run_browser
    fake_win = ModuleType("sjtu_learning_assistant.campus_web_windows")
    fake_win.run_browser = fake_run_browser
    monkeypatch.setitem(sys.modules, "sjtu_learning_assistant.campus_web_macos", fake_mac)
    monkeypatch.setitem(sys.modules, "sjtu_learning_assistant.campus_web_windows", fake_win)
    if sys.platform not in ("darwin", "win32"):
        monkeypatch.setattr(sys, "platform", "win32")

    rc = campus_web.main(["--site", "tab_abc1", "--profile", "default", "--context", "tab_abc1", "--controlled"])
    assert rc == 0
    assert captured == {
        "profile": "default",
        "site": "tab_abc1",
        "controlled": True,
        "context": "tab_abc1",
    }

    with pytest.raises(SystemExit) as exc:
        campus_web.main(["--site", "tab_../bad", "--controlled"])
    assert exc.value.code == 2


def _load_macos_methods(class_name: str, method_names: set[str], extra_globals: dict | None = None) -> dict:
    """Compile selected methods from campus_web_macos.py via AST without loading AppKit or native dylib."""
    source_path = Path(__file__).resolve().parents[1] / "sjtu_learning_assistant" / "campus_web_macos.py"
    tree = ast.parse(source_path.read_text(encoding="utf-8"))
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == class_name)
    methods = [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name in method_names]
    assert {node.name for node in methods} == method_names
    namespace = {
        "__name__": "sjtu_learning_assistant.campus_web_macos_test",
        "__package__": "sjtu_learning_assistant",
        "__file__": str(source_path),
        "json": json,
        "Path": Path,
        "urlsplit": urlsplit,
        "SITES": SITES,
        "address_target": address_target,
        "navigation_kind": navigation_kind,
        "clipped_scaled_rect": clipped_scaled_rect,
        "AppHelper": SimpleNamespace(callLater=Mock()),
        "Foundation": SimpleNamespace(NSMakeRect=lambda x, y, w, h: (x, y, w, h)),
        "WebKit": SimpleNamespace(WKNavigationTypeLinkActivated=0),
    }
    if extra_globals:
        namespace.update(extra_globals)
    exec(compile(ast.Module(body=methods, type_ignores=[]), f"<campus_web_macos:{class_name}>", "exec"), namespace)
    return namespace


def test_macos_cold_start_tab_emits_opening_not_closed_and_raises_zorder():
    method_names = {"accepts_context", "handle", "mount", "emit", "cancel_canvas_connection"}
    ns = _load_macos_methods("CampusBrowser", method_names)

    b = SimpleNamespace()
    for name in method_names:
        setattr(b, name, MethodType(ns[name], b))
    b.is_tab = True
    b.context = "tab_cold1"
    b.site = "tab_cold1"
    b.profile = "default"
    b.controlled = True
    b.stopping = False
    b.clearing = False
    b.session_ready = False
    b.surface_mode = "embedded"
    b.placement = "hidden"
    b.phase = "opening" if b.is_tab else "closed"
    b.auth = "unknown"
    b.quality = {}
    b.sso_attempts = {}
    b.session_cache = SimpleNamespace(status=lambda: {"state": "ready"})
    b.views = {}
    b.window = None
    b.mount_lease_token = 0
    b.probe_started = True
    b.canvas_connection = None
    b.canvas_private_navigation = False
    b.latest_canvas_probe = None
    b.cloud_cookie_polling = False
    b.event_stream = io.StringIO()

    other_view = object()
    added = []

    class DummyWeb:
        def URL(self):
            return None

        def title(self):
            return ""

        def canGoBack(self):
            return False

        def canGoForward(self):
            return False

        def isLoading(self):
            return False

    class DummyScroll:
        def __init__(self, parent):
            self._parent = parent

        def superview(self):
            return self._parent

        def removeFromSuperview(self):
            pass

        def setAutoresizingMask_(self, _m):
            pass

        def setHasHorizontalScroller_(self, _v):
            pass

        def setFrame_(self, _r):
            pass

        def frame(self):
            return SimpleNamespace(size=SimpleNamespace(width=800, height=600))

        def resizeSubviewsWithOldSize_(self, _s):
            pass

        def setHidden_(self, _v):
            pass

    class DummyParent:
        def bounds(self):
            return SimpleNamespace(size=SimpleNamespace(width=1200, height=900))

        def subviews(self):
            return [b.host_container, other_view]

        def addSubview_(self, view):
            added.append(view)

        def isFlipped(self):
            return False

    parent = DummyParent()
    b.web = DummyWeb()
    b.host_container = DummyScroll(parent)
    b.host_parent = parent

    b.handle({"command": "navigate", "site": "tab_cold1", "action": "url", "url": "https://example.com/"})
    b.handle(
        {
            "command": "mount",
            "site": "tab_cold1",
            "rect": {"x": 10, "y": 10, "width": 800, "height": 600},
            "visible": True,
            "detached": False,
        }
    )
    events = [json.loads(line) for line in b.event_stream.getvalue().splitlines()]
    assert events
    assert all(ev.get("phase") == "opening" for ev in events)
    assert b.session_pending_navigation["url"] == "https://example.com/"
    # Since other_view was above b.host_container, mount re-added host_container on top.
    assert added == [b.host_container]


def test_detached_tab_popups_do_not_swallow_blank_links_on_macos_and_windows():
    from sjtu_learning_assistant import campus_web_windows as win

    # Windows: embedded tab -> new_tab_request; detached window tab -> popup path (no new_tab_request)
    wb = win.WindowsCampusBrowser.__new__(win.WindowsCampusBrowser)
    wb.is_tab = True
    wb.site = "tab_win1"
    wb.surface_mode = "embedded"
    wb.stopping = False
    wb.clearing = False
    wb.event_stream = io.StringIO()
    args = SimpleNamespace(
        Handled=False,
        Uri="https://example.edu/next",
        IsUserInitiated=True,
        WindowFeatures=SimpleNamespace(HasSize=False),
        GetDeferral=Mock(side_effect=RuntimeError("popup-attempted")),
    )
    wb._new_window(None, args)
    events = [json.loads(line) for line in wb.event_stream.getvalue().splitlines()]
    assert events == [{"type": "new_tab_request", "url": "https://example.edu/next", "source_site": "tab_win1"}]

    wb.event_stream = io.StringIO()
    wb.surface_mode = "window"
    wb._new_window(None, args)
    assert wb.event_stream.getvalue() == ""
    args.GetDeferral.assert_called_once()

    # Windows automation on a tab must fail with conflict, never KeyError on SITES[self.site]
    wb.rpc_busy = False
    wb.canvas_private_navigation = False
    wb.event_stream = io.StringIO()
    wb.automation({"request_id": "a" * 32, "site": "tab_win1", "arguments": {"operation": "read"}})
    reply = json.loads(wb.event_stream.getvalue())
    assert reply["request_id"] == "a" * 32
    assert reply["result"]["category"] == "conflict"

    # macOS delegate check via AST (works on clean checkouts without prebuilt native dylib)
    method_name = "webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_"
    ns = _load_macos_methods("CampusWebDelegate", {method_name})
    owner = SimpleNamespace(
        is_tab=True,
        surface_mode="embedded",
        popup_source_visible=lambda _v: True,
        emit=Mock(),
        emit_new_tab=Mock(),
        create_window=Mock(return_value="native-popup"),
    )
    delegate = SimpleNamespace(owner=owner)
    create_webview = MethodType(ns[method_name], delegate)
    action = SimpleNamespace(
        request=lambda: SimpleNamespace(URL=lambda: SimpleNamespace(absoluteString=lambda: "https://example.edu/article")),
        navigationType=lambda: 0,
    )
    res_embedded = create_webview(object(), object(), action, object())
    assert res_embedded is None
    owner.emit_new_tab.assert_called_once_with("https://example.edu/article")
    owner.create_window.assert_not_called()

    owner.surface_mode = "window"
    res_window = create_webview(object(), object(), action, object())
    assert res_window == "native-popup"
    owner.create_window.assert_called_once()
