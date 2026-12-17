"""Validate bundled UI and avoid Windows file:// navigation ambiguities.

WebView2 virtual host mapping serves *only* the trusted frontend directory.
No HTTP listener, account settings or data-directory fallback is introduced.
"""
from __future__ import annotations

import hashlib
import html
import json
from html.parser import HTMLParser
from pathlib import Path
import threading
from urllib.parse import unquote, urlsplit

UI_HOST = "sjtu-desktop-ui.invalid"
BOOTSTRAP_HTML = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">\n<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<style>body{font:16px system-ui;background:#f5f5f5;color:#222;margin:48px;line-height:1.8}</style>
<h1>SJTU 学习助手</h1><p>正在检查本地界面资源并初始化 WebView2…</p></html>"""


class FrontendResourceError(RuntimeError):
    """A safe relative-path message that can be shown before opening the UI."""


class _References(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.references: list[str] = []
        self.bases: list[str] = []

    def handle_starttag(self, tag, attrs) -> None:
        values = dict(attrs)
        if tag == "base" and values.get("href") is not None:
            self.bases.append(values["href"])
        if tag in {"script", "img"} and values.get("src"):
            self.references.append(values["src"])
        if tag == "link" and values.get("href"):
            self.references.append(values["href"])


def validate_frontend(index: Path) -> str:
    """Check HTML and its direct local script/style/image references before navigation."""
    index = Path(index)
    if not index.is_file():
        raise FrontendResourceError("安装包缺少界面入口 index.html，请完整解压或重新安装。")
    try:
        with index.open("rb") as source:
            payload = source.read(2 * 1024 * 1024 + 1)
        if not payload or len(payload) > 2 * 1024 * 1024:
            raise FrontendResourceError("界面入口文件为空或超出读取范围。")
        parser = _References()
        parser.feed(payload.decode("utf-8"))
    except (OSError, UnicodeError) as exc:
        raise FrontendResourceError("界面入口无法读取，请检查文件权限或重新安装。") from exc
    root = index.parent.resolve()
    if len(parser.references) > 256:
        raise FrontendResourceError("界面资源引用数量异常。")
    if len(parser.bases) > 1:
        raise FrontendResourceError("界面包含重复的资源基准地址。")
    base_directory = root
    if parser.bases:
        try:
            base = urlsplit(parser.bases[0])
        except ValueError as exc:
            raise FrontendResourceError("界面包含无效的资源基准地址。") from exc
        if (base.scheme and base.scheme != "https") or (base.netloc and base.netloc != UI_HOST):
            raise FrontendResourceError("界面资源基准地址必须位于本地安装包。")
        base_path = unquote(base.path).lstrip("/")
        if "\\" in base_path or "\x00" in base_path or ".." in Path(base_path).parts:
            raise FrontendResourceError("界面包含无效的资源基准地址。")
        base_directory = root / (base_path if base.path.endswith("/") else str(Path(base_path).parent))
        base_directory = base_directory.resolve()
        if not base_directory.is_relative_to(root):
            raise FrontendResourceError("界面资源基准地址超出安装包目录。")
    for reference in parser.references:
        try:
            parts = urlsplit(reference)
        except ValueError as exc:
            raise FrontendResourceError("界面包含无效的资源地址。") from exc
        if parts.scheme or parts.netloc or not parts.path:
            # Inline data and explicit remote links are not filesystem paths.
            continue
        relative = unquote(parts.path).lstrip("/")
        if "\\" in relative or "\x00" in relative:
            raise FrontendResourceError("界面包含无效的本地资源引用。")
        directory = root if parts.path.startswith("/") else base_directory
        resource = (directory / relative).resolve()
        if not resource.is_relative_to(root):
            raise FrontendResourceError("界面资源引用超出安装包目录。")
        if not resource.is_file():
            safe_name = Path(relative).name[:80]
            raise FrontendResourceError(f"安装包缺少界面资源：{safe_name}。请完整解压或重新安装。")
        try:
            with resource.open("rb") as source:
                readable = bool(source.read(1))
        except OSError as exc:
            raise FrontendResourceError("界面资源无法读取，请检查安装包文件权限。") from exc
        if not readable:
            raise FrontendResourceError("安装包包含空的界面资源，请重新安装。")
    return hashlib.sha256(payload).hexdigest()[:16]


def frontend_url(fingerprint: str) -> str:
    if len(fingerprint) != 16 or any(c not in "0123456789abcdef" for c in fingerprint):
        raise ValueError("Invalid frontend fingerprint")
    return f"https://{UI_HOST}/index.html?build={fingerprint}"


RENDER_PROBE = r"""(() => {
  const shell = document.querySelector('#root .v2-shell');
  const box = shell?.getBoundingClientRect();
  return {
    frontend_url: window.location.href.split('#')[0],
    app_shell: !!(shell && box.width > 0 && box.height > 0 &&
      document.documentElement.dataset.uiRelease === '2' &&
      shell.querySelector('.v2-sidebar nav[aria-label="主导航"] button') &&
      shell.querySelector('.v2-main .v2-app-header h1')?.textContent.trim()),
    bridge_ready: !!(window.pywebview?.api &&
      typeof window.pywebview.api.invoke === 'function')
  };
})()"""


class WindowsFrontendLoader:
    """Map bundled UI on the UI thread and bound native/render initialization."""

    def __init__(self, index: Path, *, report=None, log=None, error_log=None, timeout_seconds=30) -> None:
        self.index = Path(index)
        self.url = frontend_url(validate_frontend(self.index))
        if not 0 < timeout_seconds <= 30:
            raise ValueError("Frontend startup timeout must be within 30 seconds")
        self.report = report or (lambda text: None)
        self.log = log or (lambda text: None)
        self.error_log = error_log or self.log
        self._state = "bootstrap"
        self._lock = threading.Lock()
        self._window = None
        self._navigation_handler = None
        self._navigation_start_handler = None
        self._navigation_id = None
        self._timeout_seconds = timeout_seconds
        self._timer = None
        self._finished = threading.Event()

    def attach(self, window, *, start_timeout=True) -> None:
        with self._lock:
            if self._window is not None:
                return
            self._window = window
        window.events.loaded += self._loaded
        if getattr(window.events, "closed", None) is not None:
            window.events.closed += self._closed
        if start_timeout:
            self.arm_timeout()

    def arm_timeout(self) -> None:
        """Start the native budget once, immediately before webview.start."""
        with self._lock:
            if (self._window is None or self._timer is not None or self._finished.is_set()
                    or self._state in {"failed", "closed", "loaded"}):
                return
            self._timer = threading.Timer(self._timeout_seconds, self._timed_out)
            self._timer.daemon = True
            self._timer.start()

    def _finish(self) -> None:
        self._finished.set()
        if self._timer is not None:
            self._timer.cancel()

    def _closed(self, *_args) -> None:
        with self._lock:
            self._state = "closed"
        self._finish()

    def _timed_out(self) -> None:
        with self._lock:
            state = self._state
        if state in {"bootstrap", "mapping", "filtering"}:
            self._failed("WebView2 初始化超时，请检查浏览器数据目录写入权限", code="timeout")
        elif state in {"navigating", "rendering"}:
            self._failed("本地界面或应用连接未在限定时间内就绪", code="timeout")

    def _failed(self, reason: str, *, code="native_failure") -> None:
        with self._lock:
            if self._state in {"failed", "closed", "loaded"}:
                return
            stage = self._state
            self._state = "failed"
        self._finish()
        try:
            if stage not in {"bootstrap", "mapping", "filtering", "navigating", "rendering"}:
                stage = "bootstrap"
            if code not in {"timeout", "mapping_failure", "initialization_failure", "navigation_failure", "native_failure"}:
                code = "native_failure"
            self.error_log("frontend-startup stage=" + stage + " code=" + code)
        except Exception:
            pass
        message = (
            "界面启动失败：" + reason
            + "。请确认安装包完整、当前用户的浏览器数据目录可写，并安装或修复 Microsoft Edge WebView2 Runtime。"
        )
        def show_failure() -> None:
            try:
                with self._lock:
                    if self._state != "failed":
                        return
                    window = self._window
                if window is not None:
                    window.load_html(
                        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
                        '<meta name="viewport" content="width=device-width,initial-scale=1">'
                        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">'
                        '<style>body{font:16px system-ui;margin:32px;line-height:1.8}</style>'
                        '<h1>界面启动失败</h1><p>' + html.escape(message) + '</p></html>'
                    )
            except Exception:
                pass

        # Queue the existing HTML worker before a native modal report can wait
        # for dismissal. Neither a stalled control nor thread-start failure may
        # prevent the independent report. Closed windows reject queued work.
        try:
            with self._lock:
                if self._state == "failed":
                    threading.Thread(target=show_failure, daemon=True).start()
        except Exception:
            pass
        try:
            self.report(message)
        except Exception:
            pass

    def _loaded(self, *_args) -> None:
        with self._lock:
            if self._state != "bootstrap":
                return
            self._state = "mapping"
        try:
            native = self._window.native
            control = getattr(native, "webview", None)
            if control is None:
                raise RuntimeError("未找到 WebView2 控件")
            from System import Action
            from Microsoft.Web.WebView2.Core import CoreWebView2HostResourceAccessKind

            def install_mapping() -> None:
                with self._lock:
                    if self._state != "mapping":
                        return
                try:
                    core = control.CoreWebView2
                    if core is None:
                        raise RuntimeError("WebView2 尚未初始化")
                    core.SetVirtualHostNameToFolderMapping(
                        UI_HOST, str(self.index.parent.resolve()),
                        CoreWebView2HostResourceAccessKind.DenyCors,
                    )
                    self._navigation_handler = self._navigation_completed
                    core.NavigationCompleted += self._navigation_handler
                    if getattr(core, "NavigationStarting", None) is not None:
                        self._navigation_start_handler = self._navigation_starting
                        core.NavigationStarting += self._navigation_start_handler
                    with self._lock:
                        if self._state != "mapping":
                            return
                        self._state = "navigating"
                    core.Navigate(self.url)
                except Exception as exc:
                    self._failed("WebView2 本地映射失败（" + type(exc).__name__ + "）", code="mapping_failure")

            dispatch = getattr(native, "BeginInvoke", None) or native.Invoke
            dispatch(Action(install_mapping))
        except Exception as exc:
            self._failed("WebView2 初始化失败（" + type(exc).__name__ + "）", code="initialization_failure")

    def _navigation_starting(self, _sender, args) -> None:
        if str(getattr(args, "Uri", "")).split("#", 1)[0] != self.url:
            return
        with self._lock:
            if self._state == "navigating":
                self._navigation_id = getattr(args, "NavigationId", None)

    def _navigation_completed(self, _sender, args) -> None:
        with self._lock:
            if self._state != "navigating":
                return
            if self._navigation_id is None or getattr(args, "NavigationId", None) != self._navigation_id:
                return
            if args.IsSuccess:
                self._state = "rendering"
        if args.IsSuccess:
            threading.Thread(target=self._probe_render, daemon=True).start()
        else:
            status = str(getattr(args, "WebErrorStatus", "Unknown"))
            if not status.isascii() or not status.replace("_", "").isalnum():
                status = "Unknown"
            self._failed("WebView2 导航失败（" + status[:80] + "）", code="navigation_failure")

    def _probe_render(self) -> None:
        # evaluate_js can wait on the native UI; this daemon never blocks it.
        while not self._finished.is_set():
            with self._lock:
                if self._state != "rendering":
                    return
            try:
                value = self._window.evaluate_js(RENDER_PROBE)
                if (isinstance(value, dict) and value.get("frontend_url") == self.url
                        and value.get("app_shell") is True and value.get("bridge_ready") is True):
                    with self._lock:
                        if self._state != "rendering":
                            return
                        self._state = "loaded"
                    self._finish()
                    self.log("frontend-navigation-ok")
                    return
            except Exception:
                pass
            self._finished.wait(0.2)
