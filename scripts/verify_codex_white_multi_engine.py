"""多引擎（WebKit WKWebView + Chromium Blink）简约白色重构与多窗口适配验收。

不会访问本机业务数据，仅基于隔离 layout-validation.html 夹具在两个独立渲染引擎中
实测全路由、多尺寸、左右停靠侧栏、分栏侧面板、明暗/Aime 主题以及输入焦点卫生。
"""
from __future__ import annotations

import argparse
import base64
from functools import partial
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

PROJECT = Path(__file__).resolve().parents[1]
ENTRY = "layout-validation.html"
ALL_ROUTES = [
    "overview",
    "calendar",
    "messages",
    "assignments",
    "materials",
    "videos",
    "backup",
    "knowledge",
    "settings",
    "campus-web",
    "ai-chat",
    "wiki",
]
CHROME_BIN = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


def build_fixture(destination: Path) -> None:
    frontend = PROJECT / "dashboard-web"
    config_text = (
        "import react from '@vitejs/plugin-react';import {defineConfig} from 'vite';"
        "export default defineConfig({base:'./',plugins:[react()],resolve:{alias:{'@':"
        + json.dumps(str(frontend / "src"))
        + "}},build:{outDir:"
        + json.dumps(str(destination.resolve()))
        + ",emptyOutDir:true,rollupOptions:{input:"
        + json.dumps(str(frontend / ENTRY))
        + "}}});"
    )
    with tempfile.NamedTemporaryFile(
        "w", suffix=".mjs", prefix=".codex-white-val-", dir=frontend, delete=False
    ) as file:
        file.write(config_text)
        config = Path(file.name)
    try:
        subprocess.run(
            ["npm", "exec", "--", "vite", "build", "--config", str(config)],
            cwd=frontend,
            check=True,
        )
    finally:
        config.unlink(missing_ok=True)


def build_matrix(routes: list[str]) -> list[dict]:
    cases: list[dict] = []
    # 1. 全路由标准桌面（1280×820，正常 248px 侧栏，真实中文标题，亮色 Codex 白）
    for route in routes:
        cases.append(
            dict(
                name=f"{route}-1280x820-light",
                route=route,
                width=1280,
                height=820,
                theme="light",
                panel=False,
                long=False,
                sidebarSide="left",
                sidebarWidth=248,
            )
        )
    # 2. 窄窗、最小桌面与抽屉折叠断点（640×720、720×480、960×640，长中文压力测试）
    for route in ("overview", "ai-chat", "knowledge"):
        if route in routes:
            cases.append(
                dict(
                    name=f"{route}-640x720-drawer",
                    route=route,
                    width=640,
                    height=720,
                    theme="light",
                    panel=False,
                    long=True,
                    sidebarSide="left",
                    sidebarWidth=248,
                )
            )
    for route in ("overview", "calendar", "messages", "assignments", "knowledge", "ai-chat", "settings", "wiki"):
        if route in routes:
            cases.append(
                dict(
                    name=f"{route}-720x480-light-long",
                    route=route,
                    width=720,
                    height=480,
                    theme="light",
                    panel=False,
                    long=True,
                    sidebarSide="left",
                    sidebarWidth=248,
                )
            )
            cases.append(
                dict(
                    name=f"{route}-960x640-light-long",
                    route=route,
                    width=960,
                    height=640,
                    theme="light",
                    panel=False,
                    long=True,
                    sidebarSide="left",
                    sidebarWidth=248,
                )
            )
    # 3. 侧边栏位置与尺寸兼容（右侧停靠 + 192px 紧凑 + 320px 宽栏 + 1280/960 分栏侧面板）
    for route in ("overview", "calendar", "messages", "knowledge", "campus-web"):
        if route in routes:
            cases.append(
                dict(
                    name=f"{route}-1280x820-right-dock",
                    route=route,
                    width=1280,
                    height=820,
                    theme="light",
                    panel=False,
                    long=False,
                    sidebarSide="right",
                    sidebarWidth=224,
                )
            )
            cases.append(
                dict(
                    name=f"{route}-1280x820-split-panel",
                    route=route,
                    width=1280,
                    height=820,
                    theme="light",
                    panel=True,
                    long=False,
                    sidebarSide="left",
                    sidebarWidth=248,
                )
            )
    for route in ("overview", "knowledge"):
        if route in routes:
            cases.append(
                dict(
                    name=f"{route}-1280x820-compact-sidebar",
                    route=route,
                    width=1280,
                    height=820,
                    theme="light",
                    panel=False,
                    long=False,
                    sidebarSide="left",
                    sidebarWidth=192,
                )
            )
            cases.append(
                dict(
                    name=f"{route}-960x640-split-panel",
                    route=route,
                    width=960,
                    height=640,
                    theme="light",
                    panel=True,
                    long=False,
                    sidebarSide="left",
                    sidebarWidth=224,
                )
            )
    # 4. 超宽屏 + 宽侧栏（1680×960，320px 侧栏）
    for route in ("overview", "ai-chat", "wiki", "settings"):
        if route in routes:
            cases.append(
                dict(
                    name=f"{route}-1680x960-wide",
                    route=route,
                    width=1680,
                    height=960,
                    theme="light",
                    panel=False,
                    long=False,
                    sidebarSide="left",
                    sidebarWidth=320,
                )
            )
    # 5. Dark 主题兼容核验
    for route in ("overview", "ai-chat", "knowledge", "settings"):
        if route in routes:
            cases.append(
                dict(
                    name=f"{route}-1280x820-dark",
                    route=route,
                    width=1280,
                    height=820,
                    theme="dark",
                    panel=False,
                    long=False,
                    sidebarSide="left",
                    sidebarWidth=248,
                )
            )
    return cases


def assert_case_metrics(case: dict, metrics: dict, focus: dict) -> list[str]:
    problems: list[str] = []
    if metrics.get("errors"):
        problems.append(f"前端错误: {metrics['errors']}")
    if metrics.get("warnings"):
        problems.append(f"布局警告: {metrics['warnings']}")
    if (metrics.get("contentText") or 0) <= 40:
        problems.append(f"正文内容过少: {metrics.get('contentText')}")
    surfaces = metrics.get("surfaces") or {}
    body_bg = (surfaces.get("body") or {}).get("bg")
    content_bg = (surfaces.get("content") or {}).get("bg")
    sidebar_bg = (surfaces.get("sidebar") or {}).get("bg")
    theme = case["theme"]
    if theme == "light":
        if body_bg != "rgb(255, 255, 255)":
            problems.append(f"body 背景非纯白: {body_bg}")
        if content_bg != "rgb(255, 255, 255)":
            problems.append(f"主画布非纯白: {content_bg}")
        if sidebar_bg is not None and sidebar_bg != "rgb(249, 249, 250)":
            problems.append(f"侧边栏颜色不符({theme}): {sidebar_bg} != rgb(249, 249, 250)")
    elif theme == "dark":
        if body_bg != "rgb(22, 22, 24)":
            problems.append(f"暗色 body 背景不符: {body_bg}")
        if content_bg != "rgb(22, 22, 24)":
            problems.append(f"暗色主画布背景不符: {content_bg}")
        if sidebar_bg is not None and sidebar_bg != "rgb(19, 19, 21)":
            problems.append(f"暗色侧边栏背景不符: {sidebar_bg}")
        body_color = (surfaces.get("body") or {}).get("color")
        if body_color != "rgb(242, 242, 245)":
            problems.append(f"暗色正文文字未完成过渡或对比不足: {body_color}")
    if case["route"] != "ai-chat" and case["sidebarSide"] == "right":
        if metrics.get("sidebarSide") != "right":
            problems.append(f"右侧停靠未生效: {metrics.get('sidebarSide')}")
    if case["panel"] and not metrics.get("panel"):
        problems.append("右侧业务分栏未渲染")
    if case["route"] == "wiki":
        if not (metrics.get("reader") and metrics.get("topicNavigation")):
            problems.append("Wiki 阅读区或导航缺失")
    if focus.get("checked"):
        if focus.get("outlineStyle") != "none":
            problems.append(f"点击输入框出现轮廓线: {focus.get('outlineStyle')}")
        if not (
            focus.get("bgUnchanged")
            and focus.get("borderUnchanged")
            and focus.get("shadowUnchanged")
            and focus.get("wrapperUnchanged", True)
        ):
            problems.append(f"点击输入框或搜索框外壳发生外观变化: {focus}")
        if focus.get("keyboardModality") != "keyboard" or not focus.get("keyboardInputUnchanged"):
            problems.append(f"键盘导航下输入框外观异常: {focus}")
    return problems


# ---------------- Engine 1: Native macOS WKWebView (WebKit) ----------------

def run_wkwebview(web_dist: Path, out_dir: Path, cases: list[dict]) -> dict:
    import webview

    out_dir.mkdir(parents=True, exist_ok=True)

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(web_dist.resolve())))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    window = webview.create_window(
        "SJTU Multi-Engine Verify (WKWebView)",
        f"http://127.0.0.1:{server.server_port}/{ENTRY}",
        width=1280,
        height=820,
        text_select=True,
    )
    report: dict = dict(engine="WKWebView (WebKit)", ok=False, total=len(cases), failures=[], cases=[])

    def js(expr: str):
        return window.evaluate_js(expr)

    def wait_until(expr: str, timeout: float = 25.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if js(f"Boolean({expr})"):
                return
            time.sleep(0.08)
        raise TimeoutError(f"WKWebView wait timeout: {expr}")

    def capture(filename: str) -> None:
        from AppKit import NSBitmapImageRep, NSPNGFileType
        from PyObjCTools import AppHelper
        from webview.platforms.cocoa import BrowserView

        done_evt = threading.Event()
        err_box: list[str] = []
        target = out_dir / filename

        def snap():
            def cb(image, error):
                if image is not None and error is None:
                    rep = NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
                    rep.representationUsingType_properties_(NSPNGFileType, {}).writeToFile_atomically_(
                        str(target), True
                    )
                else:
                    err_box.append("snapshot failed")
                done_evt.set()

            BrowserView.instances[window.uid].webview.takeSnapshotWithConfiguration_completionHandler_(
                None, cb
            )

        AppHelper.callAfter(snap)
        if not done_evt.wait(15) or err_box:
            raise RuntimeError(f"WKWebView capture failed for {filename}")

    def worker():
        try:
            wait_until("window.layoutTest")
            for case in cases:
                name = case["name"]
                actual = "knowledge" if case["route"] == "wiki" else case["route"]
                window.resize(case["width"], case["height"])
                time.sleep(0.12)
                before = js("window.layoutTest.metrics().readyEpoch") or 0
                opts = dict(sidebarSide=case["sidebarSide"], sidebarWidth=case["sidebarWidth"])
                js(
                    f"window.layoutTest.show({json.dumps(actual)},{json.dumps(case['theme'])},"
                    f"{json.dumps(case['panel'])},{json.dumps(case['long'])},{json.dumps(opts)});true"
                )
                wait_until(
                    f"window.layoutTest.metrics().readyEpoch>{before} && window.layoutTest.metrics().contentText>40"
                )
                if case["route"] == "wiki":
                    assert js("window.layoutTest.openWiki()")
                    wait_until("window.layoutTest.metrics().wikiTopics>0")
                    assert js("window.layoutTest.openWikiPreview()")
                    wait_until("window.layoutTest.metrics().reader?.text>60")
                if case["route"] == "settings":
                    js("window.layoutTest.openSettingsPreferences()")
                # 等待主题过渡、入场淡入与异步水合全部完成，避免半透明截帧
                try:
                    wait_until("window.layoutTest.isSettled()", timeout=3.0)
                except TimeoutError:
                    pass
                time.sleep(0.12)
                metrics = js("window.layoutTest.metrics()")
                if (
                    case["width"] in (1280, 720, 640, 1680)
                    and (case["theme"] in ("light", "dark") or case["panel"] or case["sidebarSide"] == "right")
                ):
                    capture(f"{name}.png")
                focus = js("window.layoutTest.focusHygieneCheck()")
                problems = assert_case_metrics(case, metrics, focus)
                entry = dict(
                    name=name,
                    ok=not problems,
                    problems=problems,
                    surfaces=metrics.get("surfaces"),
                    width=metrics.get("width"),
                    height=metrics.get("height"),
                    focus=focus,
                )
                report["cases"].append(entry)
                if problems:
                    report["failures"].append(entry)
                print(
                    json.dumps(
                        dict(engine="wkwebview", case=name, ok=not problems, problems=problems),
                        ensure_ascii=False,
                    ),
                    flush=True,
                )
            report["ok"] = not report["failures"]
        except Exception as exc:
            report["error"] = repr(exc)
        finally:
            (out_dir / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
            window.destroy()

    try:
        webview.start(worker, gui="cocoa", private_mode=True)
    finally:
        server.shutdown()
        server.server_close()
    return report


# ---------------- Engine 2: Headless Chromium (Blink via CDP) ----------------

class SimpleCDP:
    """Zero-dependency RFC6455 WebSocket CDP client."""

    def __init__(self, ws_url: str) -> None:
        assert ws_url.startswith("ws://")
        rest = ws_url[5:]
        host_port, path = rest.split("/", 1)
        host, port_s = host_port.split(":")
        self.sock = socket.create_connection((host, int(port_s)), timeout=20)
        key = base64.b64encode(b"sjtu-cdp-key-123").decode()
        req = (
            f"GET /{path} HTTP/1.1\r\n"
            f"Host: {host_port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise EOFError(f"CDP handshake closed early: {buf!r}")
            buf += chunk
        header_head = buf.split(b"\r\n\r\n", 1)[0]
        if not header_head.startswith(b"HTTP/1.1 101 "):
            raise RuntimeError(f"CDP handshake failed: {header_head.decode('utf-8', 'replace')}")
        self._buf = buf.split(b"\r\n\r\n", 1)[1]
        self._id = 0

    def _read_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise EOFError("CDP socket closed")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _recv_frame(self) -> str:
        chunks: list[bytes] = []
        collecting = False
        while True:
            hdr = self._read_exact(2)
            fin = (hdr[0] & 0x80) != 0
            opcode = hdr[0] & 0x0F
            length = hdr[1] & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read_exact(8))[0]
            payload = self._read_exact(length)
            if opcode == 0x8:
                raise EOFError("CDP close frame")
            if opcode == 0x9:
                self._send_frame(payload, opcode=0xA)
                continue
            if opcode == 0xA:
                continue
            if opcode == 0x1:
                chunks = [payload]
                collecting = True
                if fin:
                    return b"".join(chunks).decode("utf-8")
            elif opcode == 0x0 and collecting:
                chunks.append(payload)
                if fin:
                    return b"".join(chunks).decode("utf-8")

    def _send_frame(self, data: bytes, opcode: int = 0x1) -> None:
        mask = b"\x12\x34\x56\x78"
        header = bytearray([0x80 | opcode])
        n = len(data)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", n))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", n))
        header.extend(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
        self.sock.sendall(bytes(header) + masked)

    def call(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        call_id = self._id
        msg = json.dumps({"id": call_id, "method": method, "params": params or {}}).encode()
        self._send_frame(msg)
        while True:
            raw = self._recv_frame()
            obj = json.loads(raw)
            if obj.get("id") == call_id:
                if "error" in obj:
                    raise RuntimeError(f"CDP {method} error: {obj['error']}")
                return obj.get("result") or {}

    def eval_js(self, expr: str):
        res = self.call(
            "Runtime.evaluate",
            {"expression": expr, "returnByValue": True, "awaitPromise": True},
        )
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS exception: {res['exceptionDetails']}")
        return (res.get("result") or {}).get("value")

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def run_chromium(web_dist: Path, out_dir: Path, cases: list[dict]) -> dict:
    if not CHROME_BIN.is_file():
        return dict(engine="Chromium (Blink)", ok=False, error="Google Chrome not found")

    out_dir.mkdir(parents=True, exist_ok=True)

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(web_dist.resolve())))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    # Find free CDP port
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        cdp_port = s.getsockname()[1]

    user_data_dir = tempfile.mkdtemp(prefix="sjtu-chrome-verify-")
    stderr_file = tempfile.TemporaryFile("w+t", encoding="utf-8", errors="replace")
    proc = subprocess.Popen(
        [
            str(CHROME_BIN),
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--remote-allow-origins=*",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={user_data_dir}",
            "--window-size=1280,820",
            f"http://127.0.0.1:{server.server_port}/{ENTRY}",
        ],
        stdout=subprocess.DEVNULL,
        stderr=stderr_file,
    )
    report: dict = dict(engine="Chromium (Blink)", ok=False, total=len(cases), failures=[], cases=[])
    cdp: SimpleCDP | None = None
    try:
        # Wait for CDP endpoint
        ws_url = None
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json", timeout=2) as resp:
                    targets = json.loads(resp.read().decode())
                for t in targets:
                    if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                        ws_url = t["webSocketDebuggerUrl"]
                        break
                if ws_url:
                    break
            except Exception:
                pass
            time.sleep(0.15)
        if not ws_url:
            stderr_file.seek(0)
            tail = stderr_file.read().strip().splitlines()[-5:]
            detail = f" (stderr: {' | '.join(tail)})" if tail else ""
            raise TimeoutError(f"Chrome CDP endpoint did not become ready{detail}")

        cdp = SimpleCDP(ws_url)
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")

        def wait_until(expr: str, timeout: float = 20.0) -> None:
            end = time.monotonic() + timeout
            while time.monotonic() < end:
                if cdp.eval_js(f"Boolean({expr})"):
                    return
                time.sleep(0.08)
            raise TimeoutError(f"Chromium wait timeout: {expr}")

        wait_until("window.layoutTest")

        for case in cases:
            name = case["name"]
            actual = "knowledge" if case["route"] == "wiki" else case["route"]
            cdp.call(
                "Emulation.setDeviceMetricsOverride",
                {
                    "width": case["width"],
                    "height": case["height"],
                    "deviceScaleFactor": 2,
                    "mobile": False,
                },
            )
            before = cdp.eval_js("window.layoutTest.metrics().readyEpoch") or 0
            opts = dict(sidebarSide=case["sidebarSide"], sidebarWidth=case["sidebarWidth"])
            cdp.eval_js(
                f"window.layoutTest.show({json.dumps(actual)},{json.dumps(case['theme'])},"
                f"{json.dumps(case['panel'])},{json.dumps(case['long'])},{json.dumps(opts)})"
            )
            wait_until(
                f"window.layoutTest.metrics().readyEpoch>{before} && window.layoutTest.metrics().contentText>40"
            )
            if case["route"] == "wiki":
                assert cdp.eval_js("window.layoutTest.openWiki()")
                wait_until("window.layoutTest.metrics().wikiTopics>0")
                assert cdp.eval_js("window.layoutTest.openWikiPreview()")
                wait_until("window.layoutTest.metrics().reader?.text>60")
            if case["route"] == "settings":
                cdp.eval_js("window.layoutTest.openSettingsPreferences()")
            try:
                wait_until("window.layoutTest.isSettled()", timeout=3.0)
            except TimeoutError:
                pass
            time.sleep(0.12)
            metrics = cdp.eval_js("window.layoutTest.metrics()")
            if (
                case["width"] in (1280, 720, 640, 1680)
                and (case["theme"] in ("light", "dark") or case["panel"] or case["sidebarSide"] == "right")
            ):
                shot = cdp.call("Page.captureScreenshot", {"format": "png"})
                (out_dir / f"{name}.png").write_bytes(base64.b64decode(shot["data"]))
            focus = cdp.eval_js("window.layoutTest.focusHygieneCheck()")
            problems = assert_case_metrics(case, metrics, focus)
            entry = dict(
                name=name,
                ok=not problems,
                problems=problems,
                surfaces=metrics.get("surfaces"),
                width=metrics.get("width"),
                height=metrics.get("height"),
                focus=focus,
            )
            report["cases"].append(entry)
            if problems:
                report["failures"].append(entry)
            print(
                json.dumps(
                    dict(engine="chromium", case=name, ok=not problems, problems=problems),
                    ensure_ascii=False,
                ),
                flush=True,
            )
        report["ok"] = not report["failures"]
    except Exception as exc:
        report["error"] = repr(exc)
    finally:
        if cdp:
            cdp.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        server.shutdown()
        server.server_close()
        stderr_file.close()
        shutil.rmtree(user_data_dir, ignore_errors=True)
        (out_dir / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engines", nargs="+", choices=("wkwebview", "chromium"), default=["wkwebview", "chromium"])
    parser.add_argument("--routes", nargs="+", choices=ALL_ROUTES, default=ALL_ROUTES)
    parser.add_argument("--evidence", type=Path, default=PROJECT / "evidence/codex-white-refactor")
    parser.add_argument("--skip-build", action="store_true")
    args = parser.parse_args(argv)

    web_dist = args.evidence / "web"
    if not args.skip_build:
        build_fixture(web_dist)

    cases = build_matrix(args.routes)
    summary: dict = dict(total_cases_per_engine=len(cases), engines={})
    overall_ok = True
    engine_reports: dict[str, dict] = {}

    if "chromium" in args.engines:
        res = run_chromium(web_dist, args.evidence / "chromium", cases)
        engine_reports["chromium"] = res
        summary["engines"]["chromium"] = dict(
            ok=res.get("ok"),
            total=res.get("total"),
            failures=len(res.get("failures") or []),
            error=res.get("error"),
        )
        overall_ok = overall_ok and bool(res.get("ok"))

    if "wkwebview" in args.engines:
        res = run_wkwebview(web_dist, args.evidence / "wkwebview", cases)
        engine_reports["wkwebview"] = res
        summary["engines"]["wkwebview"] = dict(
            ok=res.get("ok"),
            total=res.get("total"),
            failures=len(res.get("failures") or []),
            error=res.get("error"),
        )
        overall_ok = overall_ok and bool(res.get("ok"))

    if "chromium" in engine_reports and "wkwebview" in engine_reports:
        ch_map = {c["name"]: c for c in engine_reports["chromium"].get("cases") or []}
        wk_map = {c["name"]: c for c in engine_reports["wkwebview"].get("cases") or []}
        mismatches = []
        for case in cases:
            cname = case["name"]
            c_ch, c_wk = ch_map.get(cname), wk_map.get(cname)
            if not c_ch or not c_wk:
                mismatches.append(dict(case=cname, reason="missing"))
                continue
            for key in ("body", "sidebar", "header", "content"):
                bg_ch = ((c_ch.get("surfaces") or {}).get(key) or {}).get("bg")
                bg_wk = ((c_wk.get("surfaces") or {}).get(key) or {}).get("bg")
                if bg_ch != bg_wk:
                    mismatches.append(dict(case=cname, surface=key, chromium=bg_ch, wkwebview=bg_wk))
        summary["cross_engine_parity"] = dict(
            compared=len(cases),
            surface_mismatches=mismatches,
            ok=not mismatches,
        )
        overall_ok = overall_ok and not mismatches

    summary["ok"] = overall_ok
    (args.evidence / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if overall_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
