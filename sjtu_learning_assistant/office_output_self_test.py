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
    parser.add_argument('--model', help='真实模型验收使用的模型；默认读取已保存配置')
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
            ('xlsx', {'title':'课程复习','sheets':[{'name':'进度','rows':[['科目','时数'],['建模',3],['优化',5],['合计',{'formula':'=SUM(B2:B3)'}]],'charts':[{'type':'bar','end_row':3}]}]}),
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
        from .office_documents import generate_office
        from openpyxl import load_workbook
        finance_data,_=generate_office('xlsx',_financial_document())
        (root/'金融规范自检.xlsx').write_bytes(finance_data)
        finance_book=load_workbook(io.BytesIO(finance_data))
        try:
            report['scenarios'].append(dict(format='xlsx',financial=True,ok=True,**_check_financial_book(finance_book)))
        finally:finance_book.close()
        if args.live_model:
            from sqlalchemy import create_engine
            from .agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
            from .ai_classifier import OpenAIClassificationClient
            from .ai_keychain import get_ai_api_key
            from .local_settings import SettingsStore
            from .local_credential_store import LocalCredentialStore
            from .unified_keychain import UnifiedKeychain
            from .agent_runtime.presets import default_resource_root
            from .skill_packages import SkillPackages
            # 显式自检只读取本应用已存凭据，不触发系统钥匙串或迁移。
            support_root = Path.home()/'Library/Application Support/SJTU Learning Assistant'
            settings = SettingsStore(_settings_path(support_root)).load()
            backend = UnifiedKeychain(LocalCredentialStore(support_root))
            key = get_ai_api_key(keyring_module=backend)
            if not key:
                raise RuntimeError('真实模型验收缺少本机已保存密钥')
            model = args.model or settings.ai_model
            client = OpenAIClassificationClient(api_key=key, base_url=settings.ai_base_url, model=model, timeout=55)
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
            registry = DiagnosticRegistry(engine, workspace=workspace,
                skill_packages=SkillPackages(base/'skills.json', default_resource_root()))
            try:
                for format, request in (('docx','请在工作区生成模型验收.docx：标题建模与优化，正文说明目标函数和约束，包含两行表格。调用Office生成工具，完成提议后简短结束。'),
                                        ('pptx','请生成模型验收.pptx，两页：建模概述与对偶理论，每页三条要点。调用Office生成工具，完成提议后简短结束。'),
                                        ('xlsx','生成学习统计.xlsx：建模 3 小时、优化 5 小时，包含合计公式和柱状图。'),
                                        ('xlsx','生成金融样式验证.xlsx，采用金融Excel规范，包含两张表：假设表的增长率15%为需要关注的可编辑假设；模型表的2024年历史收入100、2025年可编辑收入120、费用为-30和0、回报倍数1.5x，分别保留收入加费用的合计公式，并用公式引用假设表增长率。增加灰色斜体说明，首列留空，冻结科目和年份表头，不用斑马纹或网格线。')):
                    argument_shapes.clear()
                    result = AgentLoop(client, registry, preset, max_steps=4, timeout_seconds=240 if '金融样式验证' in request else 150).run(
                        [{'role':'user','content':request}], user_text=request, max_tokens=2000, temperature=.2)
                    diagnostics = dict(format=format, live_model=True, model=model,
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
                    if format == 'xlsx':
                        from openpyxl import load_workbook
                        from openpyxl.chart import BarChart
                        from openpyxl.utils import range_boundaries
                        import re
                        book=load_workbook(root/written['path'])
                        try:
                            if '金融样式验证' in request:
                                diagnostics.update(_check_financial_book(book))
                                continue
                            sheet=book.worksheets[0]
                            formulas=[cell.value for row in sheet for cell in row if cell.data_type=='f']
                            if len(formulas)!=1 or len(sheet._charts)!=1 or not isinstance(sheet._charts[0],BarChart):
                                raise RuntimeError('真实模型没有保留合计公式和柱状图')
                            formula=formulas[0]
                            match=re.fullmatch(r'=SUM\(([A-Z]+\d+:[A-Z]+\d+)\)',formula,re.I)
                            if match is None:
                                raise RuntimeError('真实模型合计公式不是明确的SUM范围')
                            left,top,right,bottom=range_boundaries(match[1])
                            numbers=[sheet.cell(r,c).value for r in range(top,bottom+1) for c in range(left,right+1)]
                            if numbers!=[3,5]:raise RuntimeError('合计公式未绑定用户给定的两条数据')
                            series=sheet._charts[0].series[0]
                            if not series.val or not series.val.numRef:
                                raise RuntimeError('柱状图没有绑定数值范围')
                            chart_range=series.val.numRef.f.rsplit('!',1)[-1].replace('$','')
                            if chart_range.upper()!=match[1].upper():
                                raise RuntimeError('柱状图范围未与两条原始数据对应')
                            diagnostics.update(formula_preserved=True,bar_chart=True,chart_data_rows=2,
                                verified_input_sum=sum(numbers),formula_cache_verified=False)
                        finally:book.close()
            finally:
                client.close(); engine.dispose()
        if args.html:
            _native(args.html, ids, store, root, report)
        report['ok'] = True
    except Exception as exc:
        report.update(error_type=type(exc).__name__, error_category=getattr(exc, 'category', None), status_code=getattr(exc, 'status_code', None))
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


def _settings_path(support_root):
    """自检读取当前实际配置，支持同版本重发与跨版本替换。"""
    from . import __version__
    from .version_profiles import read_json, version_line, VersionProfileError
    profiles = support_root / 'version-profiles'
    active = profiles / 'active.json'
    line = version_line(__version__)
    if active.exists():
        payload = read_json(active)
        candidate = payload.get('line')
        if not isinstance(candidate, str) or version_line(candidate + '.0') != candidate:
            raise VersionProfileError()
        line = candidate
    return profiles / line / 'settings.json'


def _financial_document():
    return {'title':'金融规范验证','sheets':[
        {'name':'假设','style':'financial','rows':[[None,'假设','数值'],[None,'增长率',{'value':.15,'role':'assumption','number_format':'percent'}]]},
        {'name':'模型','style':'financial','row_roles':['header','data','data','total','data','note'],
         'rows':[[None,'科目',2024,2025],[None,'收入',{'value':100,'role':'historical'},120],
                 [None,'费用',-30,0],[None,'合计',{'formula':'=SUM(C2:C3)'},{'formula':'=SUM(D2:D3)'}],
                 [None,'回报倍数',{'value':1.5,'number_format':'multiple'},None],
                 [None,'辅助说明',{'formula':"='假设'!C2"},None]]}]}


def _check_financial_book(book):
    from .spreadsheet_preview import PreviewCalculator,display_value
    calc=PreviewCalculator(book)
    cells=[c for sheet in book for row in sheet for c in row if c.value is not None]
    def color(c):return c.font.color.rgb[-6:] if c.font.color and c.font.color.type=='rgb' else None
    if any(sheet.sheet_view.showGridLines is not False or not 2<=sheet.column_dimensions['A'].width<=4
           or any(c.value not in (None,'') for c in sheet['A']) or not sheet.freeze_panes for sheet in book):
        raise RuntimeError('金融表留白、网格或冻结设置不符合规范')
    inputs=[c for c in cells if c.value==120 and c.data_type!='f']
    historical=[c for c in cells if c.value==100 and c.data_type!='f']
    negatives=[c for c in cells if c.value==-30 and c.data_type!='f']
    zeroes=[c for c in cells if c.value==0 and c.data_type!='f']
    multiples=[c for c in cells if c.value==1.5 and c.data_type!='f']
    assumptions=[c for c in cells if c.value==.15 and c.data_type!='f']
    cross=[c for c in cells if c.data_type=='f' and '!' in c.value]
    formulas=[c for c in cells if c.data_type=='f' and '!' not in c.value]
    if not inputs or any(color(c)!='0000FF' for c in inputs) or not historical or any(color(c)!='000000' for c in historical):
        raise RuntimeError('输入和历史数据的颜色不符合规范')
    if (not negatives or not zeroes or not multiples or not assumptions
        or display_value(negatives[0].value,negatives[0].number_format)!='(30)'
        or display_value(zeroes[0].value,zeroes[0].number_format)!='-'
        or display_value(multiples[0].value,multiples[0].number_format)!='1.5x'
        or assumptions[0].fill.fgColor.rgb[-6:]!='FFF2CC'):
        raise RuntimeError('金融数字格式或假设高亮不符合规范')
    if not cross or any(color(c)!='008000' for c in cross) or not formulas or any(color(c)!='000000' for c in formulas):
        raise RuntimeError('公式及跨表引用的颜色不符合规范')
    if .15 not in [calc.value(c.parent.title,c.coordinate) for c in cross] or not {70,120}.issubset({calc.value(c.parent.title,c.coordinate) for c in formulas}):
        raise RuntimeError('金融公式预览计算与原始数据不符')
    if not any(c.font.italic and color(c)=='6B7280' for c in cells):
        raise RuntimeError('金融辅助说明没有灰色斜体')
    return dict(financial_style=True,financial_number_formats=True,semantic_colors=True,formula_preview=True)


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
            for ident, format in zip((ids[0], ids[2]), ('docx','pptx')):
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
