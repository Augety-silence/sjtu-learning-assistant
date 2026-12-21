"""隔离知识/记忆界面的 WKWebView 批量验收；真实知识只读，记忆使用临时库。"""
from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import quote

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
ENTRY = 'knowledge-memory-validation.html'


def build_fixture(destination: Path):
    frontend = PROJECT / 'dashboard-web'
    # 配置放在前端目录以使用现有依赖，不改生产 vite.config.ts。
    configuration = (
        "import react from '@vitejs/plugin-react';\n"
        "import { defineConfig } from 'vite';\n"
        "export default defineConfig({base:'./',plugins:[react()],"
        "resolve:{alias:{'@':" + json.dumps(str(frontend / 'src')) + "}},"
        "build:{outDir:" + json.dumps(str(destination.resolve())) + ",emptyOutDir:true,"
        "rollupOptions:{input:" + json.dumps(str(frontend / ENTRY)) + "}}});\n"
    )
    with tempfile.NamedTemporaryFile('w', suffix='.mjs', prefix='.knowledge-validation-', dir=frontend, delete=False) as file:
        file.write(configuration)
        config = Path(file.name)
    try:
        subprocess.run(['npm', 'exec', '--', 'vite', 'build', '--config', str(config)], cwd=frontend, check=True)
    finally:
        config.unlink(missing_ok=True)
    return destination / ENTRY


def evaluated_true(value):
    """仅接受布尔真或原生宿主精确序列化的 true，拒绝字符串 false 和对象。"""
    return value is True or (type(value) is str and value == 'true')


def wait_for_ready(evaluate, expression, guard=None, *, timeout=45, interval=.1, history=None):
    started = time.monotonic()
    stable = 0
    polls = 0
    value = None
    guarded = False
    while True:
        value = evaluate(expression)
        guarded = guard() is True if guard else True
        polls += 1
        stable = stable+1 if evaluated_true(value) and guarded else 0
        if stable >= 2:
            record = dict(expression=expression, polls=polls, elapsed=round(time.monotonic()-started, 4), value_type=type(value).__name__, ready=True)
            if history is not None:
                history.append(record)
            return record
        if time.monotonic()-started >= timeout:
            record = dict(expression=expression, polls=polls, elapsed=round(time.monotonic()-started, 4), value_type=type(value).__name__, value=str(value)[:80], guard=guarded, ready=False)
            if history is not None:
                history.append(record)
            raise RuntimeError('原生界面等待超时：'+expression)
        threading.Event().wait(interval)


class ReadOnlyBridge:
    def __init__(self, knowledge, stores):
        self.knowledge = knowledge
        self.stores = stores
        self.calls = []
        self.courses = {}
        self.blocked_writes = 0
        self.lock = threading.RLock()

    def sequence(self):
        with self.lock:
            return len(self.calls)

    def completed(self, role, after):
        with self.lock:
            return any(row['id']>after and row['role']==role and row['status']=='completed' for row in self.calls)

    def require_completed(self, role, after):
        with self.lock:
            failures = [row for row in self.calls if row['id']>after and row['role']==role and row['status']=='failed']
            if failures:
                raise RuntimeError('原生只读请求失败：'+str(failures[-1].get('error_type', 'unknown')))
        return self.completed(role, after)

    def snapshot(self):
        with self.lock:
            return dict(calls=[dict(row) for row in self.calls], courses={key:dict(value) for key,value in self.courses.items()}, pending=sum(row['status']=='running' for row in self.calls), blocked_writes=self.blocked_writes)

    def invoke(self, action, payload=None):
        payload = payload if isinstance(payload, dict) else {}
        started = time.monotonic()
        role = ('wiki_page' if payload.get('page_id') else 'wiki_directory') if action=='compiled_knowledge_wiki' else 'raw_source' if action=='compiled_knowledge_read' else 'memory' if action=='user_memory_status' else 'blocked'
        with self.lock:
            row = dict(id=len(self.calls)+1, action=action, role=role, status='running')
            self.calls.append(row)
        try:
            if action == 'compiled_knowledge_wiki':
                result = self.knowledge.wiki(**payload)
                if not payload.get('page_id'):
                    with self.lock:
                        for course in result.get('items', []):
                            self.courses[course['id']] = dict(topics=len(course.get('topics', [])), total=course.get('total_topics'), page_id=course.get('page_id'))
            elif action == 'compiled_knowledge_read':
                result = self.knowledge.read(**payload)
            elif action == 'user_memory_status':
                profile = payload.get('profile', 'default')
                if profile not in self.stores:
                    raise ValueError('未知临时账户')
                result = self.stores[profile].list()
            else:
                with self.lock:
                    self.blocked_writes += 1
                    row['status'] = 'blocked'
                return dict(ok=False, error=dict(code='not_allowed', message='原生只读验收禁止修改资料和记忆。'))
            with self.lock:
                row.update(status='completed', elapsed=round(time.monotonic()-started, 4), returned_chars=len(result.get('text', '')), returned_items=len(result.get('items', [])))
            return dict(ok=True, data=result)
        except Exception as error:
            with self.lock:
                row.update(status='failed', elapsed=round(time.monotonic()-started, 4), error_type=type(error).__name__)
            return dict(ok=False, error=dict(code='validation_read_failed', message='验收读取失败：'+type(error).__name__))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', type=Path)
    parser.add_argument('--database', type=Path)
    parser.add_argument('--web-dist', type=Path, default=PROJECT/'evidence/knowledge-ui-native/web')
    parser.add_argument('--evidence', type=Path, default=PROJECT/'evidence/knowledge-ui-native')
    parser.add_argument('--build', action='store_true')
    parser.add_argument('--build-only', action='store_true')
    args = parser.parse_args(argv)
    html = build_fixture(args.web_dist) if args.build or args.build_only else args.web_dist/ENTRY
    if args.build_only:
        print(json.dumps(dict(status='fixture_built', html=str(html)), ensure_ascii=False))
        return 0
    if sys.platform != 'darwin':
        parser.error('原生阶段仅在 macOS 运行；可在其他环境使用 --build-only。')
    if not args.profile or not args.database or not args.database.is_file() or not html.is_file():
        parser.error('原生阶段需 --profile、已存在的 --database 和构建后的 --web-dist。')
    settings_file = args.profile/'settings.json'
    if not settings_file.is_file() or settings_file.is_symlink():
        parser.error('设置文件不可用。')
    from sqlalchemy import create_engine
    from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
    from sjtu_learning_assistant.local_settings import SettingsStore
    from sjtu_learning_assistant.user_memory import UserMemoryStore
    import webview

    args.evidence.mkdir(parents=True, exist_ok=True)
    temporary = tempfile.TemporaryDirectory(prefix='sjtu-native-memory-')
    temp_root = Path(temporary.name)
    shutil.copy2(settings_file, temp_root/'settings.json')
    settings = SettingsStore(temp_root/'settings.json').load(environ={})
    engine = create_engine('sqlite:///file:'+quote(str(args.database.resolve()), safe='/')+'?mode=ro&uri=true')
    knowledge = CompiledKnowledge(lambda: settings, args.profile/'local-projects.json', engine=engine)
    stores = {name: UserMemoryStore(temp_root/'memory', principal='native-validation', profile=name) for name in ('default', 'secondary')}
    stores['default'].update('library', 'area', 'B200中区')
    stores['default'].update('library', 'seat', 'LB2-M-030')
    stores['default'].update('study', 'goal', '理解数据结构基本概念')
    stores['default'].update('interaction', 'answer_style', '先给结论，再列出处')
    bridge = ReadOnlyBridge(knowledge, stores)

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *_args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(args.web_dist.resolve())))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{server.server_port}/{ENTRY}'
    window = webview.create_window('SJTU 知识与记忆只读验收', url, js_api=bridge, width=1000, height=900, text_select=True)
    result = dict(ok=False, native='WKWebView', knowledge_read_only=True, memory_temporary=True, production_memory_writes=0, raw_source_verified=False, cases=[], screenshots=[], waits=[])

    def js(expression):
        return window.evaluate_js(expression)

    def wait(expression, guard=None, timeout=45):
        return wait_for_ready(js, expression, guard, timeout=timeout, history=result['waits'])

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

    def record(scene, width, theme):
        observation = js('window.knowledgeTest.metrics()')
        observation.update(scene=scene, requested_width=width, requested_theme=theme)
        assert observation['errors']==[], observation['errors']
        assert observation['noHorizontalOverflow'], '页面横向溢出'
        assert observation['dialogInside'] and not observation['readerOverflow'], '阅读浮层横向溢出'
        assert observation['topicButtonsBorderless'], '知识点按钮仍有边框或阴影'
        result['cases'].append(observation)
        if scene == 'wiki':
            assert observation['mode']=='wiki' and observation['directoryReady'], '目录尚未完成真实回读'
        if scene == 'memory':
            assert observation['mode']=='memory' and observation['memoryReady'], '记忆尚未完成真实回读'
        capture(f'{scene}-{width}-{theme}')
        return observation

    def check():
        try:
            wait('Boolean(window.knowledgeTest) && Boolean(document.querySelector("main[data-mode]"))')
            for width in (1000, 760):
                for theme in ('light', 'dark'):
                    window.resize(width, 900)
                    js('window.knowledgeTest.theme('+json.dumps(theme)+');true')
                    marker = bridge.sequence()
                    js("window.knowledgeTest.show('wiki');true")
                    wait('window.knowledgeTest.metrics().mode === "wiki" && window.knowledgeTest.metrics().directoryReady', lambda: bridge.require_completed('wiki_directory', marker))
                    threading.Event().wait(.25)
                    directory = record('wiki', width, theme)
                    expected = sum(row['topics'] for row in bridge.courses.values())
                    assert expected>0, '未读取真实本学期知识点，不能视为完成验收'
                    assert directory['concepts']==expected, '知识点未完整显示'
                    assert all(row['total'] is None or row['topics']==row['total'] for row in bridge.courses.values()), '目录仍只返回部分知识点'
                    assert directory['manualBatchButtons']==0, '仍存在手动批次按钮'
                    if directory['courseOverviews']:
                        marker = bridge.sequence()
                        assert evaluated_true(js('window.knowledgeTest.openOverview()'))
                        wait('window.knowledgeTest.metrics().readerTextLength>0', lambda: bridge.require_completed('wiki_page', marker))
                        overview = record('overview', width, theme)
                        assert not overview['sourceHashExposed'], '仍显示原始来源哈希'
                        if overview['sourceLinks']:
                            before = bridge.sequence()
                            assert evaluated_true(js('window.knowledgeTest.openCitation()'))
                            wait('Boolean(Array.from(document.querySelectorAll("button")).find(b=>b.textContent==="返回 Wiki")) && window.knowledgeTest.metrics().readerTextLength>0', lambda: bridge.require_completed('raw_source', before))
                            record('source', width, theme)
                            assert any(row['action']=='compiled_knowledge_read' for row in bridge.calls[before:]), '来源未回读原始 MD'
                            result['raw_source_verified'] = True
                            assert evaluated_true(js('window.knowledgeTest.returnWiki()'))
                        assert evaluated_true(js('window.knowledgeTest.closeDocument()'))
                    marker = bridge.sequence()
                    js("window.knowledgeTest.show('memory');true")
                    wait('window.knowledgeTest.metrics().mode === "memory" && window.knowledgeTest.metrics().memoryReady', lambda: bridge.require_completed('memory', marker))
                    memory = record('memory', width, theme)
                    assert memory['memoryItems']==4 and memory['memoryLibraryDisplayed'], '临时记忆未显示'
                    assert memory['memoryManagementButtons']==8, '记忆管理入口未显示'
            assert result['raw_source_verified'], '未取得真实原始 MD 的短来源回读证据'
            result['ok'] = True
        except Exception as error:
            result['error'] = str(error)
        finally:
            trace = bridge.snapshot()
            result['bridge_calls'] = trace['calls']
            result['courses'] = trace['courses']
            result['pending_reads'] = trace['pending']
            result['blocked_writes'] = trace['blocked_writes']
            try:
                result['final_dom'] = js('window.knowledgeTest.metrics()')
            except Exception:
                result['final_dom'] = None
            result['read_cache'] = knowledge._read_cache.metrics()
            window.destroy()
    try:
        webview.start(check, gui='cocoa', private_mode=True)
    finally:
        server.shutdown()
        engine.dispose()
        temporary.cleanup()
    (args.evidence/'native-result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(dict(ok=result['ok'], cases=len(result['cases']), screenshots=len(result['screenshots']), evidence=str(args.evidence)), ensure_ascii=False))
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
