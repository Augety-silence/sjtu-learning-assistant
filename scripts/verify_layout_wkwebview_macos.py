"""真实 App 各路由的隔离多页长中文布局验收；不会连接本机业务数据。"""
from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

PROJECT = Path(__file__).resolve().parents[1]
ENTRY = 'layout-validation.html'
ROUTES = ['overview', 'calendar', 'messages', 'assignments', 'materials', 'videos', 'backup', 'knowledge', 'settings', 'campus-web', 'ai-chat', 'wiki']


def build_fixture(destination):
    frontend = PROJECT/'dashboard-web'
    config_text = (
        "import react from '@vitejs/plugin-react';import {defineConfig} from 'vite';"
        "export default defineConfig({base:'./',plugins:[react()],resolve:{alias:{'@':"
        + json.dumps(str(frontend/'src')) + "}},build:{outDir:"
        + json.dumps(str(destination.resolve())) + ",emptyOutDir:true,rollupOptions:{input:"
        + json.dumps(str(frontend/ENTRY)) + "}}});"
    )
    with tempfile.NamedTemporaryFile('w', suffix='.mjs', prefix='.layout-validation-', dir=frontend, delete=False) as file:
        file.write(config_text)
        config = Path(file.name)
    try:
        subprocess.run(['npm', 'exec', '--', 'vite', 'build', '--config', str(config)], cwd=frontend, check=True)
    finally:
        config.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--web-dist', type=Path, default=PROJECT/'evidence/global-layout/web')
    parser.add_argument('--evidence', type=Path, default=PROJECT/'evidence/global-layout/native')
    parser.add_argument('--build', action='store_true')
    parser.add_argument('--diagnostic', action='store_true')
    parser.add_argument('--build-only', action='store_true')
    parser.add_argument('--routes', nargs='+', choices=ROUTES, default=ROUTES)
    args = parser.parse_args(argv)
    if args.build or args.build_only:
        build_fixture(args.web_dist)
    if args.build_only:
        print(json.dumps(dict(status='fixture_built', html=str(args.web_dist/ENTRY))))
        return 0
    if sys.platform != 'darwin':
        parser.error('WKWebView 验收需在 macOS 上运行；其他环境可用 --build-only。')
    if not (args.web_dist/ENTRY).is_file():
        parser.error('缺少已构建的隔离验收入口。')

    import webview
    from verify_knowledge_memory_wkwebview_macos import evaluated_true, wait_for_ready
    args.evidence.mkdir(parents=True, exist_ok=True)
    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *_args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(args.web_dist.resolve())))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    window = webview.create_window('SJTU 多页面隔离布局验收', f'http://127.0.0.1:{server.server_port}/{ENTRY}', width=1000, height=820, text_select=True)
    result = dict(ok=False, native='WKWebView', real_app_routes=True, data='内存合成数据与长中文边界夹具', production_business_calls=0, cases=[], case_failures=[], waits=[], screenshots=[])
    def checkpoint(case=None, phase=None):
        if case is not None:
            result['current_case'] = dict(case=case, phase=phase)
        target = args.evidence/'checkpoint.json'
        pending = target.with_suffix('.tmp')
        pending.write_text(json.dumps(result, ensure_ascii=False, indent=2))
        pending.replace(target)
        if args.diagnostic and case:
            print(json.dumps(dict(case=case, phase=phase), ensure_ascii=False), flush=True)
    def js(expression):
        return window.evaluate_js(expression)
    def wait(expression):
        return wait_for_ready(js, expression, timeout=30, history=result['waits'])
    def capture(name):
        from AppKit import NSBitmapImageRep, NSPNGFileType
        from PyObjCTools import AppHelper
        from webview.platforms.cocoa import BrowserView
        event = threading.Event()
        target = args.evidence/(name+'.png')
        failure = []
        def snapshot():
            def done(image, error):
                if image is not None and error is None:
                    bitmap = NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
                    bitmap.representationUsingType_properties_(NSPNGFileType, {}).writeToFile_atomically_(str(target), True)
                else:
                    failure.append('WKWebView snapshot failed')
                event.set()
            BrowserView.instances[window.uid].webview.takeSnapshotWithConfiguration_completionHandler_(None, done)
        AppHelper.callAfter(snapshot)
        if not event.wait(15) or failure or not target.is_file():
            raise RuntimeError('原生截图未取得')
        result['screenshots'].append(target.name)
    def one(route, width, theme, panel=False):
        name = f'{route}-{width}-{theme}'+('-panel' if panel else '')
        checkpoint(name, 'resize')
        window.resize(width, 820)
        actual = 'knowledge' if route == 'wiki' else route
        before = js('window.layoutTest.metrics().readyEpoch')
        checkpoint(name, 'show')
        js('window.layoutTest.show('+json.dumps(actual)+','+json.dumps(theme)+','+json.dumps(panel)+',true);true')
        checkpoint(name, 'shown')
        if args.diagnostic:
            result['initial_dom'] = js('window.layoutTest.metrics()')
            checkpoint(name, 'initial_dom')
            capture(name+'-initial')
        wait('window.layoutTest.metrics().readyEpoch>'+str(before or 0)+' && window.layoutTest.metrics().contentText>100 && window.layoutTest.metrics().calls.length>0')
        if route == 'wiki':
            assert evaluated_true(js('window.layoutTest.openWiki()')), '未打开真实 Wiki 路由'
            wait('window.layoutTest.metrics().wikiTopics>0 && window.layoutTest.metrics().wikiTab.some(tab=>["课程 Wiki","LLM Wiki"].includes(tab.text)&&tab.selected==="true")')
            assert evaluated_true(js('window.layoutTest.openWikiPreview()')), '未打开真实 Wiki 预览'
            wait('window.layoutTest.metrics().reader?.text>100 && Boolean(window.layoutTest.metrics().topicNavigation)')
        if route == 'settings':
            assert evaluated_true(js('window.layoutTest.openSettingsPreferences()')), '未打开真实通用偏好'
        # 连续两次 DOM 稳定，保留渲染结果；不以只加载空态作为完成。
        last = None
        stable = 0
        for _ in range(40):
            metrics = js('window.layoutTest.metrics()')
            signature = json.dumps({key: metrics.get(key) for key in ['main', 'header', 'body', 'reader', 'wikiTopics', 'contentText', 'calls']}, sort_keys=True)
            stable = stable+1 if signature == last else 0
            if stable >= 2:
                break
            last = signature
            threading.Event().wait(.1)
        else:
            raise RuntimeError('页面未达到稳定状态：'+route)
        name = f'{route}-{width}-{theme}'+('-panel' if panel else '')
        metrics['case'] = name
        result['cases'].append(metrics)
        capture(name)
        assert metrics['contentText']>100, '未显示有内容的真实路由'
        assert not metrics['errors'], '前端运行错误：'+str(metrics['errors'])
        assert not metrics['warnings'], '布局失败：'+str(metrics['warnings'])
        if actual != 'ai-chat':
            assert metrics['main'] and metrics['heading'], '未显示真实 AppShell'
        if panel:
            assert metrics['panel'], '未显示真实业务侧栏'
        if route == 'wiki':
            assert metrics['reader'] and metrics['topicNavigation'], '缺少真实 Wiki 正文与导航'
            assert metrics['sources'] and metrics['sourceLinks']>0, '缺少 Wiki 引用来源区'
    def run_case(route, width, theme, panel=False):
        name = f'{route}-{width}-{theme}'+('-panel' if panel else '')
        before = len(result['cases'])
        try:
            one(route, width, theme, panel)
        except Exception as error:
            failure = dict(case=name, error=str(error))
            result['case_failures'].append(failure)
            checkpoint(name, 'failed')
            try:
                metrics = js('window.layoutTest.metrics()')
                failure['metrics'] = metrics
                checkpoint(name, 'failure_metrics')
                if len(result['cases']) == before:
                    metrics['case'] = name
                    result['cases'].append(metrics)
                if name+'.png' not in result['screenshots']:
                    capture(name)
            except Exception as evidence_error:
                failure['evidence_error'] = str(evidence_error)
        finally:
            # 每个场景立即落盘，长批次超时也保留已完成证据。
            checkpoint(name, 'completed')
            failed = any(item['case'] == name for item in result['case_failures'])
            print(json.dumps(dict(case=name, ok=not failed, completed=len(result['cases']), failures=len(result['case_failures'])), ensure_ascii=False), flush=True)
    def check():
        try:
            checkpoint('startup', 'wait_fixture')
            wait('Boolean(window.layoutTest)')
            checkpoint('startup', 'fixture_ready')
            for width in (1000, 760):
                for theme in ('light', 'dark'):
                    for route in args.routes:
                        run_case(route, width, theme)
            for route in args.routes:
                if route != 'wiki':
                    run_case(route, 1000, 'dark', True)
            for route in ('settings', 'campus-web', 'wiki'):
                if route in args.routes:
                    run_case(route, 1800, 'light')
            result['ok'] = not result['case_failures']
        except Exception as error:
            result['error'] = str(error)
            try:
                result['final_dom'] = js('window.layoutTest.metrics()')
            except Exception:
                pass
        finally:
            (args.evidence/'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
            window.destroy()
    try:
        webview.start(check, gui='cocoa', private_mode=True)
    finally:
        server.shutdown()
        server.server_close()
    print(json.dumps(dict(ok=result['ok'], cases=len(result['cases']), failures=len(result['case_failures']), error=result.get('error'), evidence=str(args.evidence)), ensure_ascii=False))
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
