"""2.0.2 原生隔离验收：侧栏、草稿、确认卡片与日程到期。"""
import argparse
import hashlib
import json
import os
import threading
import time
import traceback
from pathlib import Path
import webview


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('html', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--width', type=int, default=1000)
    parser.add_argument('--production-css', type=Path)
    args = parser.parse_args()
    result = {'ok':False, 'native':'WKWebView', 'width':args.width, 'production_accesses':0, 'checks':[]}
    window = webview.create_window('2.0.2 连续交互隔离验收',args.html.resolve().as_uri(),width=args.width,height=820)
    def js(expression): return window.evaluate_js(expression)
    def wait(expression, seconds=15):
        deadline = time.monotonic() + seconds
        while not js(expression):
            if time.monotonic() >= deadline: raise AssertionError('等待超时：'+expression)
            threading.Event().wait(.1)
    def type_text(text):
        js("(() => {const e=document.querySelector('.ai-composer-input'); Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(e,"+json.dumps(text)+"); e.dispatchEvent(new Event('input',{bubbles:true}));})()")
    def check():
        try:
            wait("Boolean(document.querySelector('.ai-composer-input'))")
            if args.production_css:
                source_css = args.production_css.resolve(strict=True)
                css = './' + source_css.relative_to(args.html.resolve().parent).as_posix()
                result['production_css_sha256'] = hashlib.sha256(source_css.read_bytes()).hexdigest()
                js("(() => {const e=document.createElement('link');e.rel='stylesheet';e.id='production-css';e.href="+json.dumps(css)+";document.head.appendChild(e);})()")
                wait("Boolean(document.querySelector('#production-css').sheet)")
            assert js("window.__bugfixNative.creates===0 && document.querySelectorAll('.ai-history-item').length===0")
            ai_font = js("getComputedStyle(document.querySelector('.ai-sidebar .sidebar-nav-item')).fontSize")
            settings_font = js("getComputedStyle(document.querySelector('.ai-sidebar .v2-sidebar-settings')).fontSize")
            assert ai_font == settings_font == '13px'
            initial = js("document.querySelector('.ai-sidebar').getBoundingClientRect().width")
            js("(() => {const e=document.querySelector('.ai-pane-resizer-left'),r=e.getBoundingClientRect(); e.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,button:0,clientX:r.left,clientY:200})); window.dispatchEvent(new PointerEvent('pointermove',{clientX:r.left+50,clientY:200})); window.dispatchEvent(new PointerEvent('pointerup',{clientX:r.left+50,clientY:200}));})()")
            wait("Number(document.querySelector('.ai-pane-resizer-left').getAttribute('aria-valuenow'))>=298")
            resized = js("document.querySelector('.ai-sidebar').getBoundingClientRect().width")
            assert abs(resized-initial-50)<1
            result['checks'].append({'sidebar_resize':{'before':initial,'after':resized}})
            type_text('保留我的草稿')
            js("document.querySelector('[aria-label=\"唤起技能与工具\"]').click()")
            wait("Boolean(document.querySelector('[role=menuitem]'))")
            js("Array.from(document.querySelectorAll('[role=menuitem]')).find(e=>e.textContent.includes('添加本地文件')).click()")
            wait("document.body.textContent.includes('保留附件.txt')")
            js("document.querySelector('[aria-label=\"返回学习助手\"]').click()")
            wait("Boolean(document.querySelector('#reopen-ai'))")
            main_font = js("getComputedStyle(document.querySelector('.v2-sidebar .sidebar-nav-item')).fontSize")
            assert main_font == ai_font
            result['checks'].append({'sidebar_fonts':{'main':main_font,'ai':ai_font,'settings':settings_font}})
            wait("document.body.textContent.includes('即将结束的日程')")
            assert not js("document.body.textContent.includes('已经结束的日程')")
            wait("!document.body.textContent.includes('即将结束的日程')",10)
            result['checks'].append({'agenda_auto_expiry':True})
            js("document.querySelector('#reopen-ai').click()")
            wait("Boolean(document.querySelector('.ai-composer-input'))")
            wait("document.querySelector('.ai-composer-input').value==='保留我的草稿'")
            assert js("document.body.textContent.includes('保留附件.txt') && window.__bugfixNative.creates===0")
            result['checks'].append({'draft_text_attachment_restored':True})
            type_text('把主题改成深色')
            js("document.querySelector('.ai-composer-input').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))")
            wait("Boolean(document.querySelector('.ai-config-change footer'))")
            wait("document.body.textContent.includes('持续进行')")
            assert js("window.__bugfixNative.creates===1 && !window.__bugfixNative.applied")
            result['checks'].append({'proposal_visible_before_confirmation':True})
            js("document.querySelector('[aria-label=\"返回学习助手\"]').click()")
            wait("Boolean(document.querySelector('#reopen-ai'))")
            js("document.querySelector('#reopen-ai').click()")
            wait("Boolean(document.querySelector('.ai-config-change footer'))")
            assert js("document.body.textContent.includes('持续进行')")
            js("Array.from(document.querySelectorAll('.ai-config-change button')).find(e=>e.textContent.includes('确认保存')).click()")
            wait("document.body.textContent.includes('配置已经完成。')")
            assert js("window.__bugfixNative.applied && document.body.textContent.includes('已保存')")
            result['checks'].append({'waiting_task_restored_and_auto_continued':True})
            wait("!document.querySelector('.ai-inline-execution')")
            for theme in ['light', 'dark']:
                js("document.documentElement.dataset.theme="+json.dumps(theme))
                ai_rows = js("Array.from(document.querySelectorAll('.ai-sidebar .sidebar-nav-item,.ai-sidebar .ui2-sidebar-actions button,.ai-sidebar .v2-sidebar-settings,.ai-sidebar .ai-history-item strong')).map(e=>({text:e.textContent.trim(),font:getComputedStyle(e).fontSize}))")
                assert len(ai_rows) >= 9 and all(e['font']=='13px' for e in ai_rows), ai_rows
                js("document.querySelector('.ai-sidebar .v2-sidebar-settings').click()")
                wait("Boolean(document.querySelector('.v2-settings-workspace'))")
                nav_rows = js("Array.from(document.querySelectorAll('.v2-sidebar .sidebar-nav-item,.v2-sidebar .v2-sidebar-settings,.v2-settings-workspace>nav button')).map(e=>({text:e.textContent.trim(),font:getComputedStyle(e).fontSize}))")
                assert len(nav_rows) >= 15 and all(e['font']=='13px' for e in nav_rows), nav_rows
                for value, font in [('small','14px'), ('standard','15px'), ('large','17px')]:
                    js("document.querySelector('.settings-preference-choices input[value="+value+"]').click()")
                    wait("document.documentElement.dataset.chatFontSize==="+json.dumps(value))
                    preview_font = js("getComputedStyle(document.querySelector('[aria-label=\"对话字号预览\"] .ai-markdown')).fontSize")
                    assert preview_font == font, (value,preview_font)
                js("Array.from(document.querySelectorAll('.v2-settings-workspace>nav button')).find(e=>e.textContent.includes('账户与连接')).click()")
                wait("Boolean(document.querySelector('.v2-settings-section:not([hidden]) .configuration-card'))")
                card_rows = js("Array.from(document.querySelectorAll('.configuration-card')).map(e=>({title:e.querySelector('h4').textContent,heading:getComputedStyle(e.querySelector('h4')).fontSize,status:getComputedStyle(e.querySelector('.config-status')).fontSize,button:getComputedStyle(e.querySelector('button')).fontSize}))")
                assert len(card_rows)==5 and all(e['heading']=='14px' and e['status']==e['button']=='13px' for e in card_rows), card_rows
                search_font=js("getComputedStyle(document.querySelector('.v2-settings-search input')).fontSize")
                header_font=js("getComputedStyle(document.querySelector('#configuration-title')).fontSize")
                assert search_font=='12px' and header_font=='15px', (search_font,header_font)
                overflow=js("document.documentElement.scrollWidth>window.innerWidth+1 || Array.from(document.querySelectorAll('.v2-settings-section:not([hidden]) .configuration-card')).some(e=>e.scrollWidth>e.clientWidth+1)")
                assert not overflow
                result['checks'].append({'typography':{'theme':theme,'ai_rows':ai_rows,'navigation_rows':nav_rows,'cards':card_rows,'settings_search':search_font,'section_title':header_font,'chat_choices':{'small':'14px','standard':'15px','large':'17px'},'overflow':False}})
                js("document.querySelector('#reopen-ai').click()")
                wait("Boolean(document.querySelector('.ai-composer-input'))")
                wait("getComputedStyle(document.querySelector('.ai-composer-input')).fontSize==='17px'")
            result['js_errors']=js("window.__bugfixNative.errors")
            assert not result['js_errors']
            result['ok']=True
        except Exception:
            result['error']=traceback.format_exc()
            try: result['visible']=js("document.body.textContent.slice(-3000)"); result['js_errors']=js("window.__bugfixNative.errors")
            except Exception: pass
        finally:
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2))
            window.destroy()
            # 已写报告并关闭独立窗口；库线程不阻止验收进程收尾。
            os._exit(0 if result['ok'] else 1)
    webview.start(check,gui='cocoa',private_mode=True,http_server=True)

if __name__=='__main__': main()
