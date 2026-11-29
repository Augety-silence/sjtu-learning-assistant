"""仅显式运行：隔离工作区验证冻结包、模型工具链与 WKWebView Office 预览。"""
from __future__ import annotations
import argparse
from dataclasses import replace
import io
import json
from pathlib import Path
import sys
import threading
import time
import traceback
from collections import deque


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--html', type=Path)
    parser.add_argument('--live-model', action='store_true')
    args = parser.parse_args(sys.argv[2:])
    if not args.output.is_absolute() or args.output.exists():
        parser.error('output 必须为尚不存在的绝对路径')
    if args.html and not args.html.is_file():
        parser.error('html 必须指向存在的验收页面')
    base = args.output.parent
    base.mkdir(parents=True, exist_ok=True)
    root = base/'workspace'
    root.mkdir(exist_ok=True)
    changes = base/'changes'
    from .ai_workspace import AIWorkspace, AIFileChangeStore
    from .office_workspace import propose_office
    from .office_integrity import validate_office
    workspace = AIWorkspace(root, changes_dir=changes)
    store = AIFileChangeStore(changes)
    report = dict(ok=False, isolated_workspace=True, production_writes=0, scenarios=[])
    try:
        ids = []
        for format, spec in (
            ('docx', {'title':'课程复习', 'blocks':[{'type':'heading','text':'建模与优化'},
             {'type':'paragraph','text':'对偶理论、单纯形与列生成。'}, {'type':'table','rows':[['方法','用途'],['单纯形','线性规划']]}]}),
            ('pptx', {'title':'课程复习', 'slides':[{'title':'建模与优化','blocks':[{'type':'paragraph','text':'对偶理论与列生成。'},
             {'type':'table','rows':[['课程','内容'],['建模','优化']]}, {'type':'paragraph','text':'长正文自动分页。'*150}]}]})):
            change = propose_office(workspace, '验收.'+format, mode='create', document=spec)
            ids.append(change['change_id'])
            if (root/('验收.'+format)).exists():
                raise RuntimeError('确认前不应写入工作区')
            written = store.apply(change['change_id'], current_root=str(root))
            if written['status'] != 'applied':
                raise RuntimeError('冻结包Office写入失败')
            checked = validate_office((root/('验收.'+format)).read_bytes(), format)
            report['scenarios'].append(dict(format=format, ok=True, size=checked['size'], units=checked['unit_count']))
        if args.live_model:
            from sqlalchemy import create_engine
            from .agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
            from .ai_classifier import OpenAIClassificationClient
            from .ai_keychain import get_ai_api_key
            from .local_settings import SettingsStore
            settings = SettingsStore().load()
            key = get_ai_api_key()
            client = OpenAIClassificationClient(api_key=key, base_url=settings.ai_base_url, model='deepseek-chat', timeout=55)
            engine = create_engine('sqlite://')
            allowed = ('inspect_office_document', 'propose_office_document')
            preset = replace(PresetLoader().get('general'), allowed_tools=allowed)
            argument_shapes = []
            class DiagnosticRegistry(ReadOnlyToolRegistry):
                def execute(self, name, arguments, allowed_tools):
                    known = {'path', 'mode', 'document', 'xml_edits', 'summary', 'format', 'title', 'slides', 'blocks', 'content'}
                    keys = set(arguments) if isinstance(arguments, dict) else set()
                    argument_shapes.append(dict(name=name, known_fields=sorted(keys & known),
                        unknown_field_count=len(keys-known), argument_type=type(arguments).__name__))
                    return super().execute(name, arguments, allowed_tools)
            registry = DiagnosticRegistry(engine, workspace=workspace)
            try:
                for format, request in (('docx','请在工作区生成模型验收.docx：标题建模与优化，正文说明目标函数和约束，包含两行表格。调用Office生成工具，完成提议后简短结束。'),
                                        ('pptx','请生成模型验收.pptx，两页：建模概述与对偶理论，每页三条要点。调用Office生成工具，完成提议后简短结束。')):
                    argument_shapes.clear()
                    result = AgentLoop(client, registry, preset, max_steps=3, timeout_seconds=150).run(
                        [{'role':'user','content':request}], user_text=request, max_tokens=2000, temperature=.2)
                    diagnostics = dict(format=format, live_model=True, model='deepseek-chat',
                        status=result.status, steps=result.steps, tool_calls=len(result.tool_runs), ok=False,
                        argument_shapes=list(argument_shapes),
                        tools=[dict(name=r.get('tool_name'), status=r.get('status'),
                            error=(r.get('result_summary') or {}).get('error')) for r in result.tool_runs])
                    report['scenarios'].append(diagnostics)
                    run = next((r for r in result.tool_runs if r.get('tool_name') == 'propose_office_document' and r.get('status') == 'ok'), None)
                    if run is None:
                        raise RuntimeError('真实模型没有成功调用Office生成工具')
                    ident = run['result_summary']['change_id']
                    written = store.apply(ident, current_root=str(root))
                    if written['status'] != 'applied' or written['artifact']['format'] != format:
                        raise RuntimeError('真实模型Office提议无法写入或格式不符')
                    diagnostics.update(units=written['artifact']['unit_count'], ok=True)
            finally:
                client.close(); engine.dispose()
        if args.html:
            _native(args.html, ids, store, root, report)
        report['ok'] = True
    except Exception as exc:
        report.update(error_type=type(exc).__name__)
        chain = []
        current = exc
        while current is not None and len(chain)<4:
            chain.append(dict(type=type(current).__name__, module=type(current).__module__,
                frames=[dict(file=Path(frame.filename).name, function=frame.name, line=frame.lineno)
                    for frame in deque(traceback.extract_tb(current.__traceback__), maxlen=4)]))
            current=current.__context__
        report['error_chain']=chain
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['ok'] else 1


def _native(html, ids, store, root, report):
    import webview
    from .office_workspace import office_change_payload
    from .office_preview import office_preview
    class Bridge:
        def invoke(self, action, payload=None):
            payload = payload or {}
            ident = payload.get('change_id')
            if ident not in ids:
                return {'ok':False, 'error':{'message':'未知验收产物'}}
            if action == 'ai_file_change_get':
                return {'ok':True, 'data':store.get(ident)}
            if action == 'ai_file_change_preview':
                target, data, _ = office_change_payload(store, ident, current_root=str(root))
                return {'ok':True, 'data':office_preview(data, target.path.name)}
            return {'ok':False, 'error':{'message':'验收只允许读取和预览'}}
    window = webview.create_window('Office产物验收', url=html.resolve().as_uri()+'?id='+ids[0], width=1000, height=780, js_api=Bridge())
    def verify():
        phase = 'page_load'
        try:
            def wait(js):
                end = time.monotonic()+35
                while time.monotonic()<end:
                    value=window.evaluate_js(js)
                    if value:return value
                    threading.Event().wait(.15)
                raise RuntimeError('原生Office预览超时')
            for ident, format in zip(ids, ('docx','pptx')):
                for width, dark in ((1000,False),(760,True)):
                    window.resize(width,780)
                    window.load_url(html.resolve().as_uri()+'?id='+ident+('&dark=1' if dark else ''))
                    wait("!!Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='预览文件')")
                    phase = 'warning_style'
                    warning = window.evaluate_js("(()=>{const badges=Array.from(document.querySelectorAll('.ai-session-task-badge'));return badges.length===2&&badges.every(b=>{const c=b.querySelector('svg circle');return getComputedStyle(b).borderWidth==='0px'&&c&&getComputedStyle(c).stroke==='none'&&getComputedStyle(c).fill==='rgb(244, 196, 79)'})})()")
                    if not warning:raise RuntimeError('黄色感叹号样式验收失败')
                    phase = 'office_preview'
                    window.evaluate_js("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='预览文件').click()")
                    text=wait("(()=>{const f=document.querySelector('iframe');const d=f&&f.contentDocument;const s=d&&d.getElementById('stage');return s&&s.textContent.includes('建模')&&s.textContent})()")
                    report['scenarios'].append(dict(native='WKWebView',format=format,width=width,dark=dark,rendered_text=True,warning_borderless=True,ok=True))
                    if len(text)<10:raise RuntimeError('原生预览没有可读正文')
        except Exception as exc:
            report.update(native_error_type=type(exc).__name__, native_phase=phase)
            report['native_dom'] = window.evaluate_js("(()=>{const f=document.querySelector('iframe'),d=f&&f.contentDocument,s=d&&d.getElementById('stage');return {ready:document.readyState,has_preview_button:Array.from(document.querySelectorAll('button')).some(b=>b.textContent==='预览文件'),badges:Array.from(document.querySelectorAll('.ai-session-task-badge')).map(b=>({border:getComputedStyle(b).borderWidth,background:getComputedStyle(b).backgroundColor,svg:!!b.querySelector('svg')})),frame:!!f,stage:!!s,text_length:s?s.textContent.length:0}})()")
        finally:
            window.destroy()
    webview.start(verify, gui='cocoa', private_mode=True)
    if report.get('native_error_type'):
        raise RuntimeError('原生Office预览验收未通过')
