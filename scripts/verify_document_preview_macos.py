"""真实 WKWebView 的 PDF／Office 正文渲染、搜索和合并 UI 验收；不写生产数据。"""
import argparse
import base64
import io
import json
import threading
import time
import zipfile
from pathlib import Path
import webview
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sjtu_learning_assistant.office_preview import office_preview


def docx_fixture():
    files = {
      '[Content_Types].xml': '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
      '_rels/.rels': '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
      'word/document.xml': '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:rPr><w:b/><w:sz w:val="36"/></w:rPr><w:t>Market research</w:t></w:r></w:p><w:p><w:r><w:t>Document preview preserves tables and page layout.</w:t></w:r></w:p><w:tbl><w:tblPr><w:tblBorders><w:top w:val="single"/><w:bottom w:val="single"/><w:insideH w:val="single"/><w:insideV w:val="single"/></w:tblBorders></w:tblPr><w:tblGrid><w:gridCol w:w="4000"/><w:gridCol w:w="4000"/></w:tblGrid><w:tr><w:tc><w:p><w:r><w:t>Market</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Analysis</w:t></w:r></w:p></w:tc></w:tr></w:tbl><w:sectPr><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/></w:sectPr></w:body></w:document>'}
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as archive:
        for name,text in files.items():archive.writestr(name,text)
    return office_preview(stream.getvalue(),'页面和表格测试.docx')


def pdf_fixture():
    lines = [
        'Market Research Summary and Field Analysis',
        'Market segment positioning, survey metrics, and market demand.',
        'This synthetic market document verifies PDF text layer and canvas rendering.',
    ] + [f'Row {i}: market indicator sample data value {i * 17} for preview.' for i in range(1, 28)]
    ops = ['0.15 0.25 0.45 RG 2 w 36 36 540 720 re S', '0.93 0.95 0.98 rg 54 680 504 54 re f', '0 0 0 rg']
    y = 720
    for idx, line in enumerate(lines):
        size = 18 if idx == 0 else 12
        ops.append(f'BT /F1 {size} Tf 54 {y} Td ({line}) Tj ET')
        y -= 22
    stream = '\n'.join(ops).encode('ascii')
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
        b'<< /Length %d >>\nstream\n' % len(stream) + stream + b'\nendstream',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    ]
    out = bytearray(b'%PDF-1.4\n')
    offsets = []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f'{n} 0 obj\n'.encode('ascii') + body + b'\nendobj\n'
    xref = len(out)
    out += f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n'.encode('ascii')
    for off in offsets:
        out += f'{off:010d} 00000 n \n'.encode('ascii')
    out += f'trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode('ascii')
    return {'kind': 'pdf', 'name': '市场调研合成样本.pdf', 'data_url': 'data:application/pdf;base64,' + base64.b64encode(bytes(out)).decode('ascii')}


def pptx_fixture():
    from pptx import Presentation
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = '索引结构与检索'
    slide.placeholders[1].text = '聚集索引与非聚集索引对比。\nB+树索引结构支持范围查询。'
    stream = io.BytesIO()
    prs.save(stream)
    return office_preview(stream.getvalue(), '索引结构合成样本.pptx')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('html',type=Path);parser.add_argument('--result',type=Path,required=True);parser.add_argument('--screenshots',type=Path,required=True);parser.add_argument('--study-root',type=Path,default=None);args=parser.parse_args()
    window=webview.create_window('文档合并修正验收',args.html.resolve().as_uri(),width=1000,height=820)
    result={'ok':False,'checks':[]}
    def wait_for(script,timeout=40):
        deadline=time.monotonic()+timeout
        while not window.evaluate_js(script):
            if time.monotonic()>deadline:raise RuntimeError('等待正文超时: '+script+'；'+str(window.evaluate_js("({text:document.body.textContent,errors:window.__previewErrors,scroll:document.querySelector('.pdf-page-scroll')?.scrollTop,canvas:document.querySelectorAll('canvas').length,marks:document.querySelectorAll('mark').length})")))
            threading.Event().wait(.15)
    def screenshot(name):
        from AppKit import NSBitmapImageRep,NSJPEGFileType,NSImageCompressionFactor
        from PyObjCTools import AppHelper
        from webview.platforms.cocoa import BrowserView
        event=threading.Event();args.screenshots.mkdir(parents=True,exist_ok=True)
        def capture():
            def done(image,error):
                if image is not None and error is None:
                    bitmap=NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
                    bitmap.representationUsingType_properties_(NSJPEGFileType,{NSImageCompressionFactor:.78}).writeToFile_atomically_(str(args.screenshots/(name+'.jpg')),True)
                event.set()
            BrowserView.instances[window.uid].webview.takeSnapshotWithConfiguration_completionHandler_(None,done)
        AppHelper.callAfter(capture);event.wait(10)
    def run():
        try:
            wait_for('Boolean(window.previewTest)')
            for width in (1000,760):
                window.resize(width,820)
                for theme in ('light','dark'):
                    window.evaluate_js('document.documentElement.dataset.theme='+json.dumps(theme));threading.Event().wait(.3)
                    state=window.evaluate_js('''(() => {
                      const row=document.querySelector('.v2-knowledge-folder-row'),name=row.querySelector('span'),count=row.querySelector('small');
                      const n=name.getBoundingClientRect(),c=count.getBoundingClientRect();
                      return {aligned:n.right<=c.left,ellipsis:getComputedStyle(name).textOverflow,overflow:document.documentElement.scrollWidth>innerWidth,
                        barBottom:document.querySelector('.ui2-all-tasks').getBoundingClientRect().bottom,
                        historyGap:document.querySelector('.ai-sidebar-label').getBoundingClientRect().top-document.querySelector('.ui2-all-tasks').getBoundingClientRect().bottom,
                        historyHeights:[...document.querySelectorAll('.ai-history-item')].map(e=>e.getBoundingClientRect().height),
                        states:[...document.querySelectorAll('[data-task-state]')].map(x=>x.dataset.taskState),
                        skillIcons:[...document.querySelectorAll('.extension-row>svg')].map(x=>x.innerHTML)};
                    })()''')
                    assert state['aligned'] and state['ellipsis']=='ellipsis' and not state['overflow'],state
                    assert state['barBottom']<330 and 'incomplete' in state['states'],state
                    assert state['historyGap']>=16 and max(state['historyHeights'])<=34,state
                    assert len(set(state['skillIcons']))==8,state
                    result['checks'].append({'width':width,'theme':theme,'ui':state});screenshot(f'ui-{width}-{theme}')
            for width in (1000,760):
                window.resize(width,820)
                for theme in ('light','dark'):
                    window.evaluate_js('document.documentElement.dataset.theme='+json.dumps(theme))
                    window.evaluate_js('window.previewTest.showMaterials()')
                    wait_for('Boolean(document.querySelector(".v2-file-breadcrumb"))')
                    baseline=None
                    for depth in range(6):
                        state=window.evaluate_js('''(() => {
                          const path=document.querySelector('.v2-file-path'),columns=document.querySelector('.v2-material-columns'),files=document.querySelector('.v2-material-file-scroll'),tree=document.querySelector('.v2-material-tree'),last=document.querySelector('.v2-file-breadcrumb li:last-child button');
                          const r=last.getBoundingClientRect(),p=path.getBoundingClientRect();
                          return {pathHeight:p.height,columnTop:columns.getBoundingClientRect().top,fileHeight:files.getBoundingClientRect().height,treeOverflow:tree.scrollWidth>tree.clientWidth+1,
                            rows:[...tree.querySelectorAll('.tree-row')].map(e=>e.getBoundingClientRect().top),
                            leftCourses:[...tree.querySelectorAll('[role=treeitem][aria-level="3"] > .tree-row .tree-name')].map(e=>e.textContent),
                            rightFolders:[...document.querySelectorAll('.v2-material-folder-row strong')].map(e=>e.textContent),
                            currentVisible:r.right<=p.right+1 && r.left>=p.left,overflow:document.documentElement.scrollWidth>innerWidth+1};
                        })()''')
                        assert state['pathHeight']==44 and not state['treeOverflow'] and not state['overflow'] and state['currentVisible'],state
                        assert all(b>a for a,b in zip(state['rows'],state['rows'][1:])),state
                        if baseline is None:baseline=state
                        assert state['columnTop']==baseline['columnTop'] and state['fileHeight']==baseline['fileHeight'],state
                        if depth==1:assert len(state['leftCourses'])==8 and state['leftCourses']==state['rightFolders'],state
                        result['checks'].append({'width':width,'theme':theme,'directoryDepth':depth,'layout':state})
                        if depth in (0,1,5):screenshot(f'directory-{width}-{theme}-{depth}')
                        if depth<5:
                            window.evaluate_js('document.querySelector(".v2-material-folder-row").click()')
                            threading.Event().wait(.15)
                    for depth in range(5):window.evaluate_js('document.querySelector(".v2-file-path-up").click()');threading.Event().wait(.1)
                    assert window.evaluate_js('document.querySelector(".v2-file-path-up").disabled')
                    window.evaluate_js('window.previewTest.showUI()');threading.Event().wait(.1)
            window.resize(1000,820);window.evaluate_js('document.documentElement.dataset.theme="light"')
            pdf_case=None;ppt_case=None
            if args.study_root is not None:
                pdf=args.study_root/'市场调研分析/其他/Section 3-1.pdf'
                ppt=args.study_root/'数据库原理与系统/其他/2+索引结构1.pptx'
                if pdf.is_file():
                    pdf_case={'kind':'pdf','name':pdf.name,'data_url':'data:application/pdf;base64,'+base64.b64encode(pdf.read_bytes()).decode()}
                if ppt.is_file():
                    ppt_case=office_preview(ppt.read_bytes(),ppt.name)
            if pdf_case is None:pdf_case=pdf_fixture()
            if ppt_case is None:ppt_case=pptx_fixture()
            cases=[('pdf',pdf_case,'market'),('docx',docx_fixture(),'market'),('pptx',ppt_case,'索引'),('text',{'kind':'text','name':'字幕和正文注意力测试.md','text':'# 索引测试\n\n索引内容与索引定位。'},'索引')]
            themed_cases = [(kind,payload,query,theme) for theme in ('light','dark') for kind,payload,query in cases]
            for kind,payload,query,theme in themed_cases:
                window.evaluate_js('document.documentElement.dataset.theme='+json.dumps(theme))
                window.evaluate_js('window.previewTest.show('+json.dumps(payload,ensure_ascii=False)+')')
                if kind=='pdf':
                    wait_for('Boolean(document.querySelector(".pdf-text-layer span"))',60)
                    wait_for('document.querySelector(".preview-page-tools").textContent.includes("页")')
                elif kind=='text':wait_for('Boolean(document.querySelector(".content-search"))')
                else:wait_for('Boolean(document.querySelector("iframe")?.contentDocument?.querySelector("#stage")?.textContent.length)',60)
                threading.Event().wait(.6)
                window.evaluate_js('''(() => {const i=document.querySelector('input[type=search]');const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;setter.call(i,'''+json.dumps(query)+''');i.dispatchEvent(new Event('input',{bubbles:true}));})()''')
                wait_for('parseInt(document.querySelector(".content-search-count").textContent.split("/").pop())>0',60)
                wait_for('Boolean((document.querySelector("iframe")?.contentDocument||document).querySelector("mark.content-search-hit"))',40)
                state=window.evaluate_js('''(() => {const frame=document.querySelector('iframe'),root=frame?.contentDocument?.querySelector('#stage')||document.querySelector('.pdf-page-scroll')||document.querySelector('.content-search-body');
                  const marks=[...root.querySelectorAll('mark')];const canvas=root.querySelector('canvas');return {marks:marks.length,current:root.querySelectorAll('[data-search-current=true]').length,
                    count:document.querySelector('.content-search-count').textContent,canvasBytes:canvas?canvas.toDataURL().length:0,table:root.querySelectorAll('table').length,
                    images:root.querySelectorAll('img,svg').length,overflow:document.documentElement.scrollWidth>innerWidth,errors:window.__previewErrors,
                    transparent:marks[0]?getComputedStyle(marks[0]).color:null,
                    currentBackground:getComputedStyle(root.querySelector('[data-search-current=true]')).backgroundColor,
                    otherBackground:root.querySelector('mark:not([data-search-current=true])')?getComputedStyle(root.querySelector('mark:not([data-search-current=true])')).backgroundColor:null};})()''')
                assert state['marks']>0 and state['current']>0 and not state['overflow'],state
                if kind in ('docx','pptx'):
                    assert window.evaluate_js('Boolean(document.querySelector("iframe").contentDocument.head.querySelector("meta[http-equiv=Content-Security-Policy]"))')
                import re
                current_rgb=list(map(float,re.findall(r'[\d.]+',state['currentBackground'])))
                assert current_rgb[1]>current_rgb[0] and current_rgb[1]>current_rgb[2],state
                if state['otherBackground']:
                    other_rgb=list(map(float,re.findall(r'[\d.]+',state['otherBackground'])))
                    assert other_rgb[2]>other_rgb[0] and other_rgb[2]>other_rgb[1],state
                if kind=='pdf':assert state['canvasBytes']>10000 and state['transparent']=='rgba(0, 0, 0, 0)',state
                if kind=='docx':assert state['table']>0,state
                result['checks'].append({'format':kind,'theme':theme,'render':state});screenshot(kind+'-'+theme)
                window.evaluate_js('document.querySelector("button[aria-label=\\"下一个匹配\\"]").click()');threading.Event().wait(.3)
                window.evaluate_js('document.querySelector("button[aria-label=\\"清除搜索\\"]").click()');threading.Event().wait(.3)
                assert window.evaluate_js('''(() => {const f=document.querySelector('iframe');return !(f?.contentDocument||document).querySelector('mark.content-search-hit');})()''')
            result['ok']=True
        except Exception as exc:result['error']=str(exc);screenshot('failure')
        finally:window.destroy()
    webview.start(run,gui='cocoa',private_mode=True)
    args.result.parent.mkdir(parents=True,exist_ok=True);args.result.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'ok':result['ok'],'checks':len(result['checks']),'error':result.get('error')}));return 0 if result['ok'] else 1
if __name__=='__main__':raise SystemExit(main())
