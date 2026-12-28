#!/usr/bin/env python3
"""原生Mac关窗、后台调度、Dock重开、明确退出隔离验收；不读学习数据。"""
import json
import sys
import threading
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import webview
from PyObjCTools import AppHelper
from webview.platforms.cocoa import BrowserView
from sjtu_learning_assistant.desktop_power import install_macos_occlusion
from desktop_app import DesktopScheduler, _install_macos_background_lifecycle


def main():
    assert _install_macos_background_lifecycle()
    count = []
    scheduler = DesktopScheduler(lambda: count.append(1), interval_seconds=0.1)
    dashboard = "--dashboard" in sys.argv
    if dashboard:
        from desktop_app import _static_index_url
        from sjtu_learning_assistant.frontend_self_test import RejectBridge, _isolate_environment, _secure_macos
        isolated = tempfile.TemporaryDirectory(prefix="sjtu-hidden-")
        profile = _isolate_environment(Path(isolated.name))
        profile.mkdir(mode=0o700)
        _secure_macos(profile)
        window = webview.create_window("SJTU后台隔离验收", _static_index_url() + "#/videos",
                                       js_api=RejectBridge("isolated"), width=1100, height=780)
    else:
        window = webview.create_window("SJTU后台隔离验收", html="<p>合成页面</p>")
    def native_call(function):
        event = threading.Event()
        result = []
        def run():
            try:
                result.append(function())
            finally:
                event.set()
        AppHelper.callAfter(run)
        assert event.wait(5), "native call timeout"
        return result[0] if result else None
    def verify_visibility(instance, hidden):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if (bool(native_call(lambda: instance.webview.isHidden())) == hidden
                    and window.evaluate_js("window.__sjtuOccluded") is hidden
                    and (not dashboard or window.evaluate_js(
                        'document.documentElement.hasAttribute("data-occluded")') is hidden)):
                return
            threading.Event().wait(0.1)
        raise AssertionError(f"WKWebView hidden={hidden} was not propagated")

    def cover(instance):
        import AppKit
        frame = AppKit.NSInsetRect(instance.window.frame(), -8, -8)
        panel = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            frame, AppKit.NSWindowStyleMaskBorderless, AppKit.NSBackingStoreBuffered, False)
        panel.setReleasedWhenClosed_(False)
        panel.setBackgroundColor_(AppKit.NSColor.windowBackgroundColor())
        panel.setOpaque_(True)
        panel.orderFrontRegardless()
        return panel

    def check():
        try:
            assert window.events.loaded.wait(30), "等待 WKWebView 加载超时"
            scheduler.start()
            instance = BrowserView.instances[window.uid]
            install_macos_occlusion(window)
            verify_visibility(instance, False)
            if dashboard:
                deadline = time.monotonic() + 15
                while not window.evaluate_js('!!document.querySelector(".video-learning-grid")'):
                    if time.monotonic() >= deadline:
                        raise AssertionError("视频路由未能在本地 WKWebView 完成动态加载")
                    threading.Event().wait(0.1)
            panel = native_call(lambda: cover(instance))
            try:
                verify_visibility(instance, True)
                assert native_call(lambda: instance.window.isVisible() and not instance.window.isMiniaturized())
            finally:
                native_call(panel.close)
            verify_visibility(instance, False)
            native_call(lambda: instance.window.miniaturize_(None))
            verify_visibility(instance, True)
            native_call(lambda: instance.window.deminiaturize_(None))
            verify_visibility(instance, False)
            threading.Event().wait(0.5)  # let the native restore animation finish
            native_call(lambda: instance.window.performClose_(None))
            verify_visibility(instance, True)
            assert not native_call(lambda: instance.window.isVisible())
            before = len(count)
            threading.Event().wait(0.5)
            assert len(count) > before, "隐藏后计划任务停止"
            native_call(lambda: BrowserView.app.delegate().applicationShouldHandleReopen_hasVisibleWindows_(BrowserView.app, False))
            threading.Event().wait(0.3)
            verify_visibility(instance, False)
            assert native_call(lambda: instance.window.isVisible())
            assert native_call(lambda: BrowserView.app.delegate().applicationShouldTerminate_(BrowserView.app))
            print(json.dumps(dict(ok=True, native="Cocoa", dashboard=dashboard, hidden_on_close=True,
                scheduler_continues=True, miniaturize=True, occlusion=True, reopen=True, explicit_quit_allowed=True)), flush=True)
            scheduler.stop()
            if dashboard:
                isolated.cleanup()
            AppHelper.callAfter(BrowserView.app.terminate_, None)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            print(json.dumps(dict(ok=False,error=str(exc))), flush=True)
            scheduler.stop()
            AppHelper.callAfter(BrowserView.app.stop_, None)
    webview.start(check, gui="cocoa", private_mode=True, http_server=False)
    return 1  # 成功的明确退出由NSApplication返回进程状态0。


if __name__ == "__main__":
    raise SystemExit(main())
