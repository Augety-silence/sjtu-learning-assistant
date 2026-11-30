"""2.0.2 原生隔离验收：侧栏、草稿、确认卡片与日程到期。"""
import argparse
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
            assert js("window.__bugfixNative.creates===0 && document.querySelectorAll('.ai-history-item').length===0")
            ai_font = js("getComputedStyle(document.querySelector('.ai-sidebar .sidebar-nav-item')).fontSize")
            settings_font = js("getComputedStyle(document.querySelector('.ai-sidebar .v2-sidebar-settings')).fontSize")
            assert ai_font == settings_font == '14px'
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
