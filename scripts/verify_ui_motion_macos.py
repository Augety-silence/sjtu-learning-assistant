"""2.0.2 会话徽标、滚动条和录音动效的原生合成验收。"""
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
    parser.add_argument('--production-css', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--width', type=int, default=1000)
    args = parser.parse_args()
    result = {'ok': False, 'native': 'WKWebView', 'width': args.width, 'production_accesses': 0, 'checks': []}
    window = webview.create_window('2.0.2 滚动与语音动效验收', args.html.resolve().as_uri(), width=args.width, height=740)
    def js(code): return window.evaluate_js(code)
    def wait(code, seconds=15):
        deadline = time.monotonic()+seconds
        while not js(code):
            if time.monotonic()>deadline: raise AssertionError('等待超时：'+code)
            threading.Event().wait(.05)
    def pause(seconds): threading.Event().wait(seconds)
    def click(selector): js('document.querySelector('+json.dumps(selector)+').click()')
    def type_text(text):
        js("(() => {const e=document.querySelector('.ai-composer-input');Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(e,"+json.dumps(text)+");e.dispatchEvent(new Event('input',{bubbles:true}));})()")
    def wave(): return js("Array.from(document.querySelectorAll('.ai-voice-wave rect')).map(e=>getComputedStyle(e).transform)")
    def check():
        try:
            wait("Boolean(document.querySelector('.ai-composer-input'))")
            css=args.production_css.resolve(strict=True)
            href='./'+css.relative_to(args.html.resolve().parent).as_posix()
            result['production_css_sha256']=hashlib.sha256(css.read_bytes()).hexdigest()
            js("(() => {const e=document.createElement('link');e.id='production-css';e.rel='stylesheet';e.href="+json.dumps(href)+";document.head.appendChild(e);})()")
            wait("Boolean(document.querySelector('#production-css').sheet)")
            type_text('合成配置确认')
            js("document.querySelector('.ai-composer-input').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))")
            wait("Boolean(document.querySelector('.ai-config-change footer'))")
            js("Array.from(document.querySelectorAll('.ai-config-change button')).find(e=>e.textContent.includes('确认保存')).click()")
            wait("document.body.textContent.includes('配置已经完成。')")
            wait("document.querySelector('.ai-history-item.active [data-task-state]')?.dataset.taskState==='completed'")
            result['checks'].append({'completed_round_badge': 'completed'})
            js("window.__bugfixNative.history=true")
            click('[aria-label="返回工作台"]')
            wait("Boolean(document.querySelector('[data-workspace-state=active] #reopen-ai'))")
            wait("document.querySelectorAll('.workspace-scene').length===1")
            click('[data-workspace-state=active] #reopen-ai')
            wait("document.querySelectorAll('[data-workspace-state=active] .ai-history-item').length===8")
            js("document.querySelector('.ai-composer-input').focus()")
            for theme in ['light','dark']:
                js('document.documentElement.dataset.theme='+json.dumps(theme))
                wait("!document.querySelector('.ai-history-list').hasAttribute('data-scroll-active')")
                geometry=js("(() => {const e=document.querySelector('.ai-history-list');return {width:e.clientWidth,height:e.clientHeight,scroll:e.scrollHeight,thumb:getComputedStyle(e).getPropertyValue('--scrollbar-thumb').trim()};})()")
                assert geometry['scroll']>geometry['height'] and geometry['thumb']=='transparent', geometry
                js("(() => {const e=document.querySelector('.ai-history-list');e.scrollTop+=30;e.dispatchEvent(new Event('scroll'));e.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,button:0}));})()")
                pause(1.15)
                assert js("document.querySelector('.ai-history-list').dataset.scrollActive==='true'")
                active=js("getComputedStyle(document.querySelector('.ai-history-list')).getPropertyValue('--scrollbar-thumb').trim()")
                assert active!='transparent'
                js("window.dispatchEvent(new PointerEvent('pointerup'))")
                wait("!document.querySelector('.ai-history-list').hasAttribute('data-scroll-active')", 3)
                assert js("document.querySelector('.ai-history-list').clientWidth")==geometry['width']
                global_thumb=js("getComputedStyle(document.querySelector('.ai-chat-thread')).getPropertyValue('--scrollbar-thumb').trim()")
                result['checks'].append({'scrollbar':{'theme':theme,'idle_thumb':geometry['thumb'],'active_thumb':active,'global_thumb':global_thumb,'layout_stable':True}})
            creates=js('window.__bugfixNative.creates')
            click('[aria-label="语音输入"]')
            wait("document.querySelector('.ai-voice-button').dataset.voiceState==='recording'")
            assert js("document.querySelectorAll('.ai-voice-wave rect').length===5 && !document.querySelector('.ai-voice-button .lucide-square')")
            samples=[]
            for _ in range(5): samples.append(wave()); pause(.14)
            assert len(set(tuple(x) for x in samples))>2, samples
            click('[aria-label="停止录音并转写"]')
            wait("document.querySelector('.ai-composer-input').value.includes('语音合成验收草稿')")
            assert js('window.__bugfixNative.creates')==creates
            result['checks'].append({'voice_wave':{'bars':5,'changing_samples':len(set(tuple(x) for x in samples)),'transcription_to_draft':True}})
            click('[aria-label="语音输入"]')
            wait("document.querySelector('.ai-voice-button').dataset.voiceState==='recording'")
            js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))")
            wait('window.__bugfixNative.speechCancels===1')
            click('[aria-label="语音输入"]')
            wait("document.querySelector('.ai-voice-button').dataset.voiceState==='recording'")
            click('[aria-label="返回工作台"]')
            wait('window.__bugfixNative.speechCancels===2')
            wait("Boolean(document.querySelector('[data-workspace-state=active] #reopen-ai'))")
            js("window.__frames=[];window.__lastFrame=null;window.__sampleFrames=true;requestAnimationFrame(function tick(t){if(window.__lastFrame!==null)window.__frames.push(t-window.__lastFrame);window.__lastFrame=t;if(window.__sampleFrames)requestAnimationFrame(tick);})")
            for _ in range(4):
                click('[data-workspace-state=active] #reopen-ai')
                wait("Boolean(document.querySelector('[data-workspace-state=active] .ai-composer-input'))")
                assert js("document.querySelectorAll('[data-workspace-state=active]').length===1")
                click('[data-workspace-state=active] [aria-label="返回工作台"]')
                wait("Boolean(document.querySelector('[data-workspace-state=active] #reopen-ai'))")
            pause(.3)
            js('window.__sampleFrames=false')
            frames=js('window.__frames')
            result['checks'].append({'rapid_navigation':{'round_trips':4,'single_active_scene':True,'frame_samples':len(frames),'frames_over_50ms':sum(d>50 for d in frames),'max_frame_ms':max(frames) if frames else None}})
            click('[data-workspace-state=active] #reopen-ai')
            wait("Boolean(document.querySelector('[data-workspace-state=active] .ai-composer-input'))")
            # 直接应用生产CSS内的reduce分支，核对视觉降级；不修改用户macOS设置。
            reduced=js("(() => {const text=[];function walk(rules){for(const r of rules){if(r.media?.mediaText.includes('prefers-reduced-motion: reduce')||r.media?.mediaText.includes('prefers-reduced-motion:reduce'))text.push(Array.from(r.cssRules).map(x=>x.cssText).join('\\n'));else if(r.cssRules)walk(r.cssRules);}}for(const sheet of document.styleSheets)walk(sheet.cssRules);const style=document.createElement('style');style.textContent=text.join('\\n');document.head.appendChild(style);return text.length;})()")
            assert reduced>0
            click('[aria-label="语音输入"]')
            wait("document.querySelector('.ai-voice-button').dataset.voiceState==='recording'")
            assert all(x=='none' for x in wave())
            assert js("document.querySelector('.ai-voice-button').getAttribute('aria-pressed')==='true'")
            js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))")
            result['checks'].append({'reduced_motion':{'production_rules_applied':reduced,'method':'CSS分支模拟；系统设置未改变','recording_feedback_retained':True}})
            result['js_errors']=js('window.__bugfixNative.errors')
            assert not result['js_errors']
            result['ok']=True
        except Exception:
            result['error']=traceback.format_exc()
            try: result['visible']=js('document.body.textContent.slice(-1500)'); result['js_errors']=js('window.__bugfixNative.errors')
            except Exception: pass
        finally:
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2))
            window.destroy()
            os._exit(0 if result['ok'] else 1)
    webview.start(check,gui='cocoa',private_mode=True,http_server=True)

if __name__=='__main__': main()
