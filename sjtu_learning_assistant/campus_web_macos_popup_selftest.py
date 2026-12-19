"""隔离原生WKWebView验收：窗口切换、表单草稿、target=_blank、会话与退出。"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

CHECKS = (
    'native_window_created', 'page_fills_content', 'no_custom_toolbar', 'window_titles_concise',
    'draft_kept_when_detached', 'late_mount_ignored',
    'close_keeps_same_webview', 'reopen_keeps_draft', 'remount_keeps_draft',
    'script_popup_blocked', 'user_popup_created', 'primary_page_kept',
    'popup_opener_kept', 'popup_shares_cookie', 'popup_count_bounded',
    'popup_close_released', 'no_application_bridge', 'shutdown_completed',
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    if sys.platform != 'darwin':
        parser.error('需要macOS原生WebKit。')
    import AppKit
    import Foundation
    from sjtu_learning_assistant import campus_web_macos as native
    from sjtu_learning_assistant.local_credential_store import LocalCredentialStore
    from sjtu_learning_assistant.unified_keychain import UnifiedKeychain

    report = dict(ok=False, renderer='WKWebView', synthetic_only=True,
                  production_credentials_accessed=False, checks={key: False for key in CHECKS})
    cookie_received = []
    navigation_received = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            path = urlsplit(self.path).path
            navigation_received.append(path)
            if path == '/form':
                cookie_received.append('POPUP_FIXTURE=synthetic-session' in self.headers.get('Cookie', ''))
                html = '<title>临时表单</title><label>姓名<input id="answer"></label><p>隔离验收页面</p>'
            else:
                html = '''<!doctype html><meta charset="utf-8"><title>窗口验收</title>
<style>body{margin:0;padding:20px;font:18px sans-serif}a{display:block;width:240px;height:56px;padding:12px;box-sizing:border-box}input{display:block;margin-top:20px}</style>
<a id="popup" target="_blank" rel="opener" href="/form">打开临时表单</a><input id="draft" value="draft-fixture">
<script>window.syntheticProbe=null;setTimeout(()=>{window.syntheticProbe=window.open('/unwanted')===null},300)</script>'''
            body = html.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            if path == '/':
                self.send_header('Set-Cookie', 'POPUP_FIXTURE=synthetic-session; Path=/; HttpOnly; SameSite=Lax')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    fixture = 'http://127.0.0.1:' + str(server.server_port) + '/'
    app = AppKit.NSApplication.sharedApplication()
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyRegular)
    app.finishLaunching()
    app.activateIgnoringOtherApps_(True)
    browser = None
    host = None

    def pump():
        # 自定义Cocoa循环也要派发应用激活与原生输入事件。只跑NSRunLoop
        # 会留下NSApp.active=False，使WebKit忽略合成鼠标。
        event=app.nextEventMatchingMask_untilDate_inMode_dequeue_(
            AppKit.NSEventMaskAny,Foundation.NSDate.dateWithTimeIntervalSinceNow_(.03),
            Foundation.NSDefaultRunLoopMode,True)
        if event is not None:app.sendEvent_(event)
        app.updateWindows()

    def wait(predicate, seconds=10):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            pump()
            if predicate():
                return
        raise TimeoutError('原生窗口验收步骤超时。')

    def evaluate(view, source):
        pending = []
        view.evaluateJavaScript_completionHandler_(source, lambda result, error: pending.append((result, error)))
        wait(lambda: bool(pending))
        if pending[0][1] is not None:
            raise RuntimeError('隔离网页验收脚本没有完成。')
        return pending[0][0]

    def click(view, element):
        # 通过AppKit真实鼠标事件进入WebKit，保留浏览器的用户激活语义。
        point = json.loads(str(evaluate(view, "JSON.stringify((()=>{const r=document.getElementById(" + json.dumps(element) + ").getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})())")))
        y = point['y'] if view.isFlipped() else view.bounds().size.height - point['y']
        location = view.convertPoint_toView_(Foundation.NSMakePoint(point['x'], y), None)
        window = view.window()
        window.makeKeyAndOrderFront_(None)
        app.activateIgnoringOtherApps_(True)
        wait(lambda: bool(app.isActive()),seconds=3)
        window.makeFirstResponder_(view)
        for kind in (AppKit.NSEventTypeLeftMouseDown, AppKit.NSEventTypeLeftMouseUp):
            event = AppKit.NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
                kind, location, 0, Foundation.NSProcessInfo.processInfo().systemUptime(), window.windowNumber(), None, 0, 1, 1.0)
            app.sendEvent_(event)
        pump()

    try:
        with tempfile.TemporaryDirectory(prefix='sjtu-campus-popup-check-') as directory:
            root = Path(directory)
            (root/'campus-web-local-test.json').write_text(json.dumps({'session_cache': 'local_test', 'web_access': 'full'}))
            backend = UnifiedKeychain(native=LocalCredentialStore(root))
            with patch.dict(os.environ, {'SJTU_APP_SUPPORT_DIR': str(root)}), \
                 patch('sjtu_learning_assistant.unified_keychain.unified_backend', return_value=backend), \
                 patch.object(native, 'navigation_kind', side_effect=lambda url: 'external' if url.startswith(fixture) else 'blank' if url == 'about:blank' else 'blocked'):
                browser = native.CampusBrowser(root, 'secondary', 'web', controlled=True)
                browser.event_stream = io.StringIO()
                browser.create_window(show=False)
                browser.probe_started = True  # 本脚本自行核验；不运行学校业务探测。
                wait(lambda: browser.session_ready)
                flags = AppKit.NSWindowStyleMaskTitled | AppKit.NSWindowStyleMaskClosable | AppKit.NSWindowStyleMaskResizable
                host = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(Foundation.NSMakeRect(200,200,1100,800), flags, AppKit.NSBackingStoreBuffered, False)
                host.setReleasedWhenClosed_(False)
                host.setTitle_('隔离窗口验收')
                browser.host_parent = host.contentView()
                host.makeKeyAndOrderFront_(None)
                rect = dict(x=0,y=0,width=1100,height=800)
                browser.mount(rect, True, False)
                primary = browser.web
                primary.loadRequest_(Foundation.NSURLRequest.requestWithURL_(Foundation.NSURL.URLWithString_(fixture)))
                wait(lambda: browser.phase == 'loaded' and not primary.isLoading())
                wait(lambda: str(evaluate(primary,'JSON.stringify(window.syntheticProbe)')) in {'true','false'})
                report['checks']['script_popup_blocked'] = str(evaluate(primary,'JSON.stringify(window.syntheticProbe)')) == 'true' and len(browser.views) == 1 and '/unwanted' not in navigation_received
                evaluate(primary, "document.getElementById('draft').value='kept-draft';true")
                lease = browser.mount_lease_token
                browser.present_surface('window')
                report['checks']['native_window_created'] = browser.window.isVisible() and browser.placement == 'detached'
                content=browser.window.contentView();bounds=content.bounds();frame=browser.host_container.frame()
                report['checks']['page_fills_content'] = frame.origin.x==0 and frame.origin.y==0 and frame.size.width==bounds.size.width and frame.size.height==bounds.size.height
                report['checks']['no_custom_toolbar'] = list(content.subviews())==[browser.host_container]
                report['window_titles']=dict(primary=str(browser.window.title()))
                report['checks']['window_titles_concise'] = report['window_titles']['primary']==native.SITES[browser.site][0]
                # WebKit原生快照只包含这份合成页面，无需读取用户屏幕。
                snapshots=[]
                try:
                    primary.takeSnapshotWithConfiguration_completionHandler_(None,lambda snapshot,error:snapshots.append((snapshot,error)))
                    wait(lambda: bool(snapshots))
                    if snapshots[0][1] is None and snapshots[0][0] is not None:
                        bitmap=AppKit.NSBitmapImageRep.alloc().initWithData_(snapshots[0][0].TIFFRepresentation())
                        png=bitmap.representationUsingType_properties_(AppKit.NSBitmapImageFileTypePNG,{})
                        args.output.parent.mkdir(parents=True,exist_ok=True)
                        snapshot_path=args.output.with_suffix('.png')
                        report['native_snapshot_saved']=bool(png.writeToFile_atomically_(str(snapshot_path),True))
                except Exception:
                    report['native_snapshot_saved']=False

                report['checks']['draft_kept_when_detached'] = browser.web is primary and evaluate(primary, "document.getElementById('draft').value") == 'kept-draft'
                browser.mount(rect, False, False)
                browser.expire_mount_lease(lease)
                browser.show_primary()
                report['checks']['late_mount_ignored'] = browser.placement == 'detached' and browser.window.isVisible()
                window = browser.window
                window.performClose_(None)
                report['checks']['close_keeps_same_webview'] = browser.web is primary and not window.isVisible() and browser.surface_mode == 'window'
                browser.present_surface('window')
                report['checks']['reopen_keeps_draft'] = browser.window == window and evaluate(primary, "document.getElementById('draft').value") == 'kept-draft'
                browser.present_surface('embedded')
                browser.mount(rect, True, False)
                report['checks']['remount_keeps_draft'] = browser.web is primary and browser.placement == 'embedded' and evaluate(primary, "document.getElementById('draft').value") == 'kept-draft'
                browser.present_surface('window')
                click(primary, 'popup')
                wait(lambda: len(browser.views) == 2)
                child = next(view for view in browser.views if view != primary)
                wait(lambda: child.URL() is not None and str(child.URL().absoluteString()) == fixture + 'form' and not child.isLoading())
                child_window = browser.views[child][0]
                report['checks']['user_popup_created'] = child_window.isVisible() and child != primary
                report['window_titles']['popup']=str(child_window.title())
                report['checks']['window_titles_concise'] = report['checks']['window_titles_concise'] and report['window_titles']['popup'] in {'临时表单',native.SITES[browser.site][0]}
                report['checks']['primary_page_kept'] = str(primary.URL().absoluteString()) == fixture and evaluate(primary, "document.getElementById('draft').value") == 'kept-draft'
                report['checks']['popup_opener_kept'] = evaluate(child, "Boolean(window.opener && window.opener.document.getElementById('draft').value==='kept-draft')") is True
                report['checks']['popup_shares_cookie'] = bool(cookie_received) and all(cookie_received)
                report['checks']['no_application_bridge'] = evaluate(child, "typeof window.pywebview==='undefined' && typeof window.sjtuDesktopBridge==='undefined'") is True
                browser.popup_limit = 1
                window.makeKeyAndOrderFront_(None)
                click(primary, 'popup')
                until = time.monotonic() + .5
                while time.monotonic() < until:
                    pump()
                report['checks']['popup_count_bounded'] = len(browser.views) == 2
                child_window.performClose_(None)
                wait(lambda: len(browser.views) == 1)
                report['checks']['popup_close_released'] = browser.web is primary and child not in browser.scroll_surfaces
                done = []
                browser.on_host_shutdown = lambda: done.append(True)
                browser.shutdown()
                wait(lambda: bool(done))
                report['checks']['shutdown_completed'] = browser.stopping and not browser.views and not browser.scroll_surfaces
                report['ok'] = all(report['checks'].values())
    except Exception as error:
        report['error_type'] = type(error).__name__
    finally:
        if browser is not None and not browser.stopping:
            browser.stopping = True
            for view, (window, _, _) in tuple(browser.views.items()):
                if window is not None:
                    window.close()
                browser.release_view(view)
        if host is not None:
            host.close()
        server.shutdown()
        server.server_close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report['ok'] else 1


def run_selftest(output):
    """供源码与打包程序的独立CLI入口调用，报告只含合成验收结果。"""
    return main(['--output', str(output)])


if __name__ == '__main__':
    raise SystemExit(main())
