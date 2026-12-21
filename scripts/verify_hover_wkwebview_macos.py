"""在隔离真实 App 路由中移动鼠标，验证原生悬浮、对比度与选中态。"""
from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import threading
import time

from verify_layout_wkwebview_macos import build_fixture, ENTRY

PROJECT = Path(__file__).resolve().parents[1]
METRICS = """(() => {
 const e=document.querySelector('[data-hover-probe]'); if(!e) return null;
 const s=getComputedStyle(e), r=e.getBoundingClientRect();
 const canvas=document.createElement('canvas'); canvas.width=canvas.height=1;
 const ctx=canvas.getContext('2d', {willReadFrequently:true});
 const rgba=c=>{ctx.clearRect(0,0,1,1);ctx.fillStyle=c;ctx.fillRect(0,0,1,1);return [...ctx.getImageData(0,0,1,1).data]};
 const chain=[]; for(let n=e;n;n=n.parentElement)chain.unshift(rgba(getComputedStyle(n).backgroundColor));
 let bg=[255,255,255];for(const c of chain)bg=bg.map((v,i)=>c[i]*c[3]/255+v*(1-c[3]/255));
 const fg=rgba(s.color).slice(0,3);
 const lum=c=>c.map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4}).reduce((a,v,i)=>a+v*[.2126,.7152,.0722][i],0);
 const a=lum(bg),b=lum(fg);
 return {text:e.textContent.trim(),hover:e.matches(':hover'),background:s.backgroundColor,color:s.color,decoration:s.textDecorationLine,contrast:(Math.max(a,b)+.05)/(Math.min(a,b)+.05),luminance:a,border:s.borderWidth,shadow:s.boxShadow,rect:{x:r.x+r.width/2,y:r.y+r.height/2},innerHeight:innerHeight};
})()"""


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--evidence', type=Path, required=True)
    p.add_argument('--web-dist', type=Path, required=True)
    p.add_argument('--build', action='store_true')
    p.add_argument('--routes', nargs='+', choices=('overview', 'settings', 'knowledge', 'ai-chat'), default=('overview', 'settings', 'knowledge', 'ai-chat'))
    args = p.parse_args()
    if sys.platform != 'darwin':
        p.error('需要本机 macOS WKWebView。')
    if args.build:
        build_fixture(args.web_dist)
    args.evidence.mkdir(parents=True, exist_ok=True)
    import webview
    from AppKit import NSApplication, NSBitmapImageRep, NSEvent, NSMouseMoved, NSPNGFileType
    from PyObjCTools import AppHelper
    from Quartz import (CGEventCreate, CGEventGetLocation, CGEventCreateMouseEvent,
                        CGEventPost, CGMainDisplayID, CGDisplayBounds,
                        kCGEventMouseMoved, kCGMouseButtonLeft, kCGHIDEventTap)
    from webview.platforms.cocoa import BrowserView
    from verify_knowledge_memory_wkwebview_macos import wait_for_ready

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *_args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(args.web_dist)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    window = webview.create_window('SJTU 悬浮状态隔离验收', f'http://127.0.0.1:{server.server_port}/{ENTRY}', width=1100, height=820)
    result = dict(ok=False, native='WKWebView', real_app_routes=True, actual_mouse_hover=True,
                  production_business_calls=0, cases=[], failures=[], screenshots=[])
    pointer = CGEventGetLocation(CGEventCreate(None))
    def save():
        (args.evidence/'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    def js(expression):
        return window.evaluate_js(expression)
    def move(x, y, height):
        ready = threading.Event()
        failure = []
        def native():
            try:
                view = BrowserView.instances[window.uid].webview
                native_window = view.window()
                native_window.setAcceptsMouseMovedEvents_(True)
                NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
                native_window.makeKeyAndOrderFront_(None)
                yy = y if view.isFlipped() else height-y
                point = view.convertPoint_toView_((x, yy), None)
                screen = native_window.convertPointToScreen_(point)
                top = CGDisplayBounds(CGMainDisplayID()).size.height
                event = CGEventCreateMouseEvent(None, kCGEventMouseMoved, (screen.x, top-screen.y), kCGMouseButtonLeft)
                CGEventPost(kCGHIDEventTap, event)
                # WebKit 通过原生窗口收到鼠标移动；无需点击或辅助功能授权。
                native_event = NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
                    NSMouseMoved, point, 0, time.monotonic(), native_window.windowNumber(), None, 0, 0, 0)
                native_window.sendEvent_(native_event)
                view.mouseMoved_(native_event)
            except Exception as e:
                failure.append(str(e))
            finally:
                ready.set()
        AppHelper.callAfter(native)
        if not ready.wait(5) or failure:
            raise RuntimeError('原生鼠标移动失败：'+str(failure))
    def capture(name):
        ready = threading.Event()
        target = args.evidence/(name+'.png')
        def native():
            def done(image, error):
                if image is not None and error is None:
                    bitmap = NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
                    bitmap.representationUsingType_properties_(NSPNGFileType, {}).writeToFile_atomically_(str(target), True)
                ready.set()
            BrowserView.instances[window.uid].webview.takeSnapshotWithConfiguration_completionHandler_(None, done)
        AppHelper.callAfter(native)
        if not ready.wait(15) or not target.is_file():
            raise RuntimeError('未取得原生截图')
        result['screenshots'].append(target.name)
    def probe(name, selector, selected=False, link=False, borderless=False, snapshot=False):
        js("document.querySelector('[data-hover-probe]')?.removeAttribute('data-hover-probe');true")
        found = js("(() => {const e=[...document.querySelectorAll("+json.dumps(selector)+")].find(e=>e.getClientRects().length&&!e.disabled);if(!e)return false;e.setAttribute('data-hover-probe','true');e.scrollIntoView({block:'nearest'});return true})()")
        if found is not True:
            raise RuntimeError('未找到真实控件：'+name)
        move(5, 5, js('innerHeight'))
        wait_for_ready(js, "!document.querySelector('[data-hover-probe]').matches(':hover')", timeout=5)
        before = js(METRICS)
        move(before['rect']['x'], before['rect']['y'], before['innerHeight'])
        wait_for_ready(js, "document.querySelector('[data-hover-probe]').matches(':hover')", timeout=5)
        time.sleep(.15)
        after = js(METRICS)
        case = dict(name=name, before=before, after=after, selected=selected)
        result['cases'].append(case)
        if not link and 'underline' in after['decoration']:
            raise AssertionError('操作控件不应被全局下划线覆盖')
        if after['contrast'] < 4.5:
            raise AssertionError('悬浮文字对比度不足')
        if selected and after['luminance'] >= before['luminance']:
            raise AssertionError('选中态未加深或变浅')
        if borderless and (after['border'] != '0px' or after['shadow'] != 'none'):
            raise AssertionError('知识点按钮出现描边或阴影')
        if not link and before['background'] == after['background']:
            raise AssertionError('缺少背景悬浮反馈')
        if snapshot:
            capture(name)
        save()
    def run():
        try:
            wait_for_ready(js, 'Boolean(window.layoutTest)', timeout=45)
            for theme in ('light', 'dark'):
                for route in args.routes:
                    previous = js('window.layoutTest.metrics().readyEpoch') or 0
                    js('window.layoutTest.show('+json.dumps(route)+','+json.dumps(theme)+',false,false);true')
                    wait_for_ready(js, 'window.layoutTest.metrics().readyEpoch>'+str(previous), timeout=30)
                    time.sleep(.3)
                    if route == 'overview':
                        probe(theme+'-nav-current', '.v2-sidebar nav > button[aria-current="page"]', True, snapshot=True)
                        probe(theme+'-nav-other', '.v2-sidebar nav > button:not([aria-current])')
                        probe(theme+'-plain', '.v2-sync-trigger')
                        probe(theme+'-outline', '.v2-button-outline:not(:disabled), .v2-button-ghost:not(:disabled)')
                        js("document.querySelector('.v2-sync-trigger').click();true")
                        probe(theme+'-primary', '.v2-button-default:not(:disabled), .v2-button.primary:not(:disabled)', True, snapshot=True)
                        js("document.querySelector('.v2-sync-trigger').click();true")
                    elif route == 'settings':
                        probe(theme+'-settings-current', '.v2-settings-workspace nav > button[aria-current="page"]', True)
                        probe(theme+'-settings-other', '.v2-settings-workspace nav > button:not([aria-current])')
                    elif route == 'knowledge':
                        if js('window.layoutTest.openWiki()') is not True:
                            raise RuntimeError('未打开 Wiki')
                        wait_for_ready(js, 'window.layoutTest.metrics().wikiTopics>0', timeout=30)
                        probe(theme+'-tab-current', '.v2-tabs > button[data-state="active"]', True)
                        probe(theme+'-wiki-topic', 'button.wiki-topic-button', True, borderless=True, snapshot=True)
                    else:
                        probe(theme+'-ai-new-chat', '.ui2-sidebar-actions .is-primary, .ai-workspace-new-chat', True, snapshot=True)
                        probe(theme+'-ai-config', '.ui2-config-bars button:not(.is-active)')
            result['ok'] = True
        except Exception as error:
            result['failures'].append(str(error))
            try:
                result['final_dom'] = js('window.layoutTest.metrics()')
                result['buttons'] = js("[...document.querySelectorAll('button')].filter(e=>e.getClientRects().length).map(e=>({text:e.textContent,class:e.className,current:e.getAttribute('aria-current'),state:e.getAttribute('data-state')}))")
                capture('failure')
            except Exception:
                pass
        finally:
            save()
            CGEventPost(kCGHIDEventTap, CGEventCreateMouseEvent(None, kCGEventMouseMoved, pointer, kCGMouseButtonLeft))
            window.destroy()
    try:
        webview.start(run, gui='cocoa', private_mode=True)
    finally:
        server.shutdown()
    print(json.dumps(dict(ok=result['ok'],cases=len(result['cases']),failures=result['failures'],evidence=str(args.evidence)), ensure_ascii=False))
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
