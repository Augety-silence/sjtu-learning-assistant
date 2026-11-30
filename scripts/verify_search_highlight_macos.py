"""真机 WKWebView 验收独立预览分发；使用合成文件，不访问生产账户或资料。"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import threading
import time
import traceback
from pathlib import Path

import webview


def fixtures() -> list[tuple[str, dict, str | None]]:
    from docx import Document
    from pptx import Presentation
    from pptx.util import Inches
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
    for number in (1, 2):
        page = writer.add_blank_page(width=612, height=792)
        stream = DecodedStreamObject()
        stream.set_data(f'BT /F1 18 Tf 40 720 Td (Native preview page {number}) Tj 0 -40 Td (Native preview sample) Tj ET'.encode())
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
        page[NameObject('/Contents')] = writer._add_object(stream)
    pdf = io.BytesIO(); writer.write(pdf)
    word = Document(); word.add_paragraph('Native preview sample'); word.add_paragraph('Native preview second paragraph')
    table = word.add_table(rows=1, cols=2); table.cell(0, 0).text = 'Native preview table'; table.cell(0, 1).text = 'Cell preserved'
    docx = io.BytesIO(); word.save(docx)
    slides = Presentation()
    for number in (1, 2):
        slide = slides.slides.add_slide(slides.slide_layouts[6])
        slide.shapes.add_textbox(Inches(.5), Inches(.5), Inches(7), Inches(1)).text = f'Native preview slide {number}'
    pptx = io.BytesIO(); slides.save(pptx)
    def data(mime, value):
        return 'data:' + mime + ';base64,' + base64.b64encode(value).decode()
    return [
        ('pdf', {'kind': 'pdf', 'name': '本机预览.pdf', 'data_url': data('application/pdf', pdf.getvalue())}, 'Native'),
        ('docx', {'kind': 'office', 'format': 'docx', 'name': '本机预览.docx', 'data_url': data('application/vnd.openxmlformats-officedocument.wordprocessingml.document', docx.getvalue())}, 'Native'),
        ('pptx', {'kind': 'office', 'format': 'pptx', 'name': '本机预览.pptx', 'data_url': data('application/vnd.openxmlformats-officedocument.presentationml.presentation', pptx.getvalue())}, 'Native'),
        ('text', {'kind': 'text', 'name': '正文降级.pdf', 'text': 'Native preview text\nNative preview second line'}, 'Native'),
        ('markdown', {'kind': 'text', 'name': '正文.md', 'text': '# Native preview\n\nNative preview second paragraph'}, 'Native'),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('html', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    cases = fixtures()
    result = dict(ok=False, renderer='WKWebView', version='2.0.2', synthetic_files=True, production_accesses=0, checks=[])
    window = webview.create_window('2.0.2 独立预览真机验收', args.html.resolve().as_uri(), width=1000, height=820)
    def evaluate(expression):
        return window.evaluate_js(expression)
    def wait(expression, seconds=35):
        deadline = time.monotonic() + seconds
        while not evaluate(expression):
            if time.monotonic() >= deadline:
                raise AssertionError('等待超时：' + expression)
            threading.Event().wait(.1)
    def snapshot():
        from AppKit import NSBitmapImageRep, NSPNGFileType
        from PyObjCTools import AppHelper
        from webview.platforms.cocoa import BrowserView
        from PIL import Image
        event = threading.Event()
        images = []
        def capture():
            def done(image, error):
                try:
                    if error is not None or image is None:
                        raise RuntimeError("native snapshot failed")
                    bitmap = NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
                    data = bitmap.representationUsingType_properties_(NSPNGFileType, {})
                    images.append(Image.open(io.BytesIO(bytes(data))).convert("RGB"))
                finally:
                    event.set()
            BrowserView.instances[window.uid].webview.takeSnapshotWithConfiguration_completionHandler_(None, done)
        AppHelper.callAfter(capture)
        assert event.wait(10) and images, "snapshot timeout"
        return images[0]

    def verify_pdf_ink():
        rectangles = evaluate("Array.from(document.querySelectorAll('.pdf-text-layer mark')).map(e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height,current:e.dataset.searchCurrent==='true'}}).filter(r=>r.y>=0&&r.y+r.height<innerHeight)")
        highlighted = snapshot()
        evaluate("document.querySelectorAll('.pdf-text-layer').forEach(e=>e.style.opacity='0')")
        try:
            threading.Event().wait(.1)
            original = snapshot()
        finally:
            evaluate("document.querySelectorAll('.pdf-text-layer').forEach(e=>e.style.removeProperty('opacity'))")
        scale = original.width / evaluate('innerWidth')
        assert original.size == highlighted.size and rectangles
        checks = []
        for rect in rectangles:
            box = tuple(round(value*scale) for value in (rect['x'],rect['y'],rect['x']+rect['width'],rect['y']+rect['height']))
            before = list(original.crop(box).getdata())
            after = list(highlighted.crop(box).getdata())
            ink = [i for i,pixel in enumerate(before) if max(pixel)<20]
            preserved = sum(max(after[i])<25 for i in ink)
            assert len(ink)>10 and preserved/len(ink)>.98, (rect,len(ink),preserved)
            checks.append(dict(current=rect['current'],black_pixels=len(ink),preserved_black_pixels=preserved))
        assert {c['current'] for c in checks}=={True,False}, checks
        return checks

    def run():
        try:
            wait('Boolean(window.previewTest)')
            for width in (1000, 760):
                window.resize(width, 820)
                for theme in ('light', 'dark'):
                    evaluate('document.documentElement.dataset.theme=' + json.dumps(theme))
                    for mode in ('show', 'showDialog'):
                        for kind, payload, query in cases:
                            result['active_case'] = dict(width=width, theme=theme, mode=mode, format=kind)
                            evaluate('window.previewTest.' + mode + '(' + json.dumps(payload, ensure_ascii=False) + ')')
                            wait('Boolean(document.querySelector("[data-preview-renderer]"))')
                            wait('Boolean(document.querySelector("input[type=search]"))')
                            if kind == 'pdf':
                                wait('Boolean(document.querySelector(".pdf-text-layer span"))')
                            if kind in ('docx', 'pptx'):
                                wait('Boolean(document.querySelector("iframe")?.contentDocument?.querySelector("#stage")?.textContent.includes("Native"))')
                            # 等待切换内容后的搜索状态重置，模拟用户看见正文后再输入。
                            threading.Event().wait(.25)
                            evaluate('''(() => {const input=document.querySelector('input[type=search]');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,''' + json.dumps(query) + ''');input.dispatchEvent(new Event('input',{bubbles:true}));})()''')
                            wait('parseInt(document.querySelector(".content-search-count").textContent.split("/").pop())>1')
                            wait('Boolean((document.querySelector("iframe")?.contentDocument||document).querySelector("mark[data-search-current=true]"))')
                            state = evaluate('''(() => {const frame=document.querySelector('iframe'),doc=frame?.contentDocument||document,marks=doc.querySelectorAll('mark.content-search-hit'),canvas=document.querySelector('canvas');return {renderer:document.querySelector('[data-preview-renderer]').dataset.previewRenderer,marks:marks.length,current:doc.querySelectorAll('mark[data-search-current=true]').length,canvasBytes:canvas?canvas.toDataURL().length:0,table:doc.querySelectorAll('table').length,csp:frame?!!doc.head.querySelector('meta[http-equiv="Content-Security-Policy"]'):null,overflow:document.documentElement.scrollWidth>innerWidth+1,count:document.querySelector('.content-search-count').textContent};})()''')
                            expected = 'office' if kind in ('docx', 'pptx') else kind
                            assert state['renderer'] == expected and state['current'] > 0 and not state['overflow'], state
                            if kind == 'pdf': assert state['canvasBytes'] > 10000, state
                            if kind == 'docx': assert state['table'] > 0, state
                            if kind in ('docx', 'pptx'):
                                assert state['csp'], state
                                state['scrollbar_color']=evaluate("(() => {const f=document.querySelector('iframe');return f.contentWindow.getComputedStyle(f.contentDocument.body).scrollbarColor;})()")
                                assert '210, 210, 210' in state['scrollbar_color'] or '#d2d2d2' in state['scrollbar_color'], state
                            colors = evaluate("(() => {const frame=document.querySelector('iframe'),doc=frame?.contentDocument||document,selected=doc.querySelector('mark[data-search-current=true]'),other=Array.from(doc.querySelectorAll('mark.content-search-hit')).find(e=>e.dataset.searchCurrent!=='true'),view=doc.defaultView;return {current:view.getComputedStyle(selected).backgroundColor,other:other?view.getComputedStyle(other).backgroundColor:null,blend:view.getComputedStyle(document.querySelector('.pdf-text-layer')||selected).mixBlendMode};})()")
                            if kind == 'pdf':
                                assert colors['current'].startswith('rgba(255, 242, 53,') and colors['other'].startswith('rgba(57, 142, 237,') and colors['blend']=='multiply', colors
                            else:
                                assert colors['current']=='rgb(255, 242, 75)', colors
                                assert colors['other'] in {'rgb(156, 199, 245)','rgb(132, 183, 239)'}, colors
                            state['highlight_colors']=colors
                            if kind=='pdf' and width==1000 and theme=='light' and mode=='show':
                                state['black_ink_preservation']=verify_pdf_ink()
                            before = state['count']
                            evaluate('document.querySelector("button[aria-label=\\"下一个匹配\\"]").click()')
                            wait('document.querySelector(".content-search-count").textContent!==' + json.dumps(before))
                            evaluate('document.querySelector("button[aria-label=\\"清除搜索\\"]").click()')
                            wait('!(document.querySelector("iframe")?.contentDocument||document).querySelector("mark.content-search-hit")')
                            if mode == 'showDialog':
                                evaluate('document.querySelector("button[aria-label=\\"关闭文件预览\\"]").click()')
                                wait('!document.querySelector("[role=dialog]")')
                            result['checks'].append(dict(width=width, theme=theme, mode=mode, format=kind, state=state, search_navigation=True, search_clear=True))
            result['errors'] = evaluate('window.__previewErrors')
            assert not result['errors'], result['errors']
            result['ok'] = True
        except Exception:
            result['error'] = traceback.format_exc()
            try: result['visible'] = evaluate('document.body.textContent.slice(-1600)'); result['errors'] = evaluate('window.__previewErrors')
            except Exception: pass
        finally:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
            window.destroy()
            os._exit(0 if result['ok'] else 1)
    webview.start(run, gui='cocoa', private_mode=True, http_server=True)


if __name__ == '__main__':
    main()
