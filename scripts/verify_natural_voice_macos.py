"""Actual WKWebView geometry with synthetic data; no accounts, paid ASR or device audio."""
import argparse,json,threading,time
from pathlib import Path
import webview

def main():
    parser=argparse.ArgumentParser();parser.add_argument('html',type=Path);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--screenshots',type=Path,required=True);args=parser.parse_args()
    result=dict(ok=False,checks=[],errors=[])
    window=webview.create_window('本地二级表单验收 · 演示数据',args.html.resolve().as_uri(),width=1000,height=850)
    def js(code):return window.evaluate_js(code)
    def wait(code):
        deadline=time.monotonic()+15
        while not js(code):
            if time.monotonic()>deadline:raise RuntimeError('状态等待超时: '+code)
            threading.Event().wait(.1)
    def click(label):
        js("(()=>{const b=[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==="+json.dumps(label)+" && b.getClientRects().length);if(!b)throw new Error('找不到按钮');b.click()})()")
    def show(panel):
        js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));window.dispatchEvent(new CustomEvent('form-audit',{detail:"+json.dumps(panel)+"}))")
        threading.Event().wait(.15)
    def capture(name):
        from AppKit import NSBitmapImageRep, NSJPEGFileType, NSImageCompressionFactor
        from PyObjCTools import AppHelper
        from webview.platforms.cocoa import BrowserView
        event=threading.Event();args.screenshots.mkdir(parents=True,exist_ok=True)
        def snap():
            def done(image,error):
                if image is not None and error is None:
                    bitmap=NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
                    bitmap.representationUsingType_properties_(NSJPEGFileType,{NSImageCompressionFactor:.85}).writeToFile_atomically_(str(args.screenshots/(name+'.jpg')),True)
                event.set()
            BrowserView.instances[window.uid].webview.takeSnapshotWithConfiguration_completionHandler_(None,done)
        AppHelper.callAfter(snap)
        if not event.wait(10):raise RuntimeError('截图超时')
    def geometry():
        return js("""(()=>{
            const d=document.querySelector('.drive-dialog,.config-dialog,.extension-modal');if(!d)throw Error('浮层缺失');
            const r=d.getBoundingClientRect(),header=d.querySelector('header'),h=header.getBoundingClientRect(),close=header.querySelector('button'),c=close.getBoundingClientRect();
            const field=d.querySelector('input:not([type=checkbox])'),f=field?.getBoundingClientRect();const foot=d.querySelector('footer'),fr=foot?.getBoundingClientRect();
            return {x:r.x,y:r.y,width:r.width,height:r.height,bottom:r.bottom,windowHeight:innerHeight,overflow:d.scrollWidth>d.clientWidth+1,
                closeAtRight:c.x>r.x+r.width-65,closeInHeader:c.y>=h.y-1&&c.bottom<=h.bottom+1,
                inputWidth:f?.width??null,inputHeight:f?.height??null,footerBottom:fr?.bottom??null,
                ink:getComputedStyle(d).color,bg:getComputedStyle(d).backgroundColor,
                visibleButtons:[...d.querySelectorAll('button')].filter(b=>b.getClientRects().length).length};})()""")
    def record(mode,width,theme):
        g=geometry();checks=dict(mode=mode,width=width,theme=theme,geometry=g)
        assert g['x']>=10 and g['y']>=10 and g['bottom']<=g['windowHeight']-10,checks
        assert not g['overflow'] and g['closeAtRight'] and g['closeInHeader'],checks
        if g['inputWidth'] is not None:assert g['inputWidth']>min(240,width-70),checks
        result['checks'].append(checks);capture(f'{mode}-{width}-{theme}')
    def run():
        try:
            wait("Boolean(document.querySelector('.drive-dialog'))")
            for width in (1000,600):
                window.resize(width,850);threading.Event().wait(.2)
                for theme in ('light','dark'):
                    js('document.documentElement.dataset.theme='+json.dumps(theme))
                    show('settings');wait("Boolean(document.querySelector('[aria-label=设置分类]'))");click('账户与连接')
                    assert js("document.querySelectorAll('.configuration-edit-button').length===5")
                    assert js("![...document.querySelectorAll('nav button')].some(b=>b.textContent.trim()==='语音识别')")
                    js("[...document.querySelectorAll('.configuration-edit-button')][4].click()")
                    wait("Boolean(document.querySelector('.asr-guide[open]'))")
                    record('speech-config',width,theme)
                    state=js("(()=>{const s=document.querySelector('.asr-settings-panel');return {overflow:s.scrollWidth>s.clientWidth+1,guide:s.querySelector('.asr-guide').open,scope:s.querySelector('.asr-scope select').value,purposes:s.querySelectorAll('.asr-purpose').length}})()")
                    assert not state['overflow'] and state['guide'] and state['scope']=='current_term' and state['purposes']==2,state
                    fields=js("""(()=>{const d=document.querySelector('.speech-config-dialog'), b=d.querySelector('.extension-modal-body'), inputs=[...d.querySelectorAll('form input')], r=d.getBoundingClientRect(), br=b.getBoundingClientRect();return {width:r.width,padding:parseFloat(getComputedStyle(b).paddingLeft),fields:inputs.map(i=>{const f=i.getBoundingClientRect(),l=i.closest('label')?.querySelector('strong')?.getBoundingClientRect();return {x:f.x,width:f.width,right:f.right,labelBottom:l?.bottom??null,top:f.top}}),right:br.right}})()""")
                    assert fields['width']<=640 and fields['padding']>=16,fields
                    assert max(f['x'] for f in fields['fields'])-min(f['x'] for f in fields['fields'])<2,fields
                    assert all(f['right']<=fields['right']-15 and (f['labelBottom'] is None or f['top']>=f['labelBottom']) for f in fields['fields']),fields
                    result['checks'].append(dict(mode='speech-field-alignment',width=width,theme=theme,state=fields))
                    result['checks'].append(dict(mode='speech-config-purposes',width=width,theme=theme,state=state))
                    js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))")
                    wait("!document.querySelector('.extension-modal')")
                    show('ai');wait("Boolean(document.querySelector('.ai-voice-button'))")
                    assert js("!document.querySelector('[aria-label=输入敏感配置]')")
                    def composer_geometry():
                        return js("""(()=>{const v=document.querySelector('.ai-voice-button'),s=document.querySelector('.ai-send-button'),f=document.querySelector('.ai-composer-footer');const box=n=>{const r=n.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height,radius:getComputedStyle(n).borderRadius}};return {voice:box(v),send:box(s),footer:box(f),voiceButtons:document.querySelectorAll('.ai-voice-button,.ai-voice-cancel').length,oldError:!!document.querySelector('.ai-chat-error,.ai-voice-status'),overflow:f.scrollWidth>f.clientWidth+1}})()""")
                    initial=composer_geometry()
                    assert initial['voiceButtons']==1 and initial['voice']['radius']=='50%' and initial['send']['radius']=='50%',initial
                    assert initial['voice']['width']==initial['send']['width']==32 and initial['voice']['height']==initial['send']['height']==32,initial
                    states=[]
                    def unchanged(name):
                        current=composer_geometry()
                        for control in ('voice','send','footer'):
                            for coordinate in ('x','y','width','height'):
                                assert abs(current[control][coordinate]-initial[control][coordinate])<1,(name,initial,current)
                        assert current['voiceButtons']==1 and not current['oldError'] and not current['overflow'],current
                        states.append(dict(state=name,geometry=current))
                    js("document.querySelector('[aria-label=语音输入]').click()")
                    wait("Boolean(document.querySelector('[aria-label=正在启动录音]'))");unchanged('starting')
                    wait("document.querySelector('[aria-label=停止录音并转写]')?.getAttribute('aria-pressed')==='true'")
                    unchanged('recording');capture(f'voice-recording-{width}-{theme}')
                    js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))")
                    wait("Boolean(document.querySelector('[aria-label=语音输入]'))");unchanged('cancelled')
                    js("document.querySelector('[aria-label=语音输入]').click()")
                    wait("Boolean(document.querySelector('[aria-label=停止录音并转写]'))")
                    js("document.querySelector('[aria-label=停止录音并转写]').click()")
                    wait("Boolean(document.querySelector('[aria-label=正在转写]'))");unchanged('transcribing')
                    wait("document.querySelector('.ai-composer-input').value.includes('合成语音输入文字')")
                    unchanged('completed')
                    js("document.body.dataset.voiceFail='finish';document.querySelector('[aria-label=语音输入]').click()")
                    wait("Boolean(document.querySelector('[aria-label=停止录音并转写]'))")
                    js("document.querySelector('[aria-label=停止录音并转写]').click()")
                    wait("document.querySelector('.ai-composer-feedback').textContent.includes('语音接口未返回可用文字')");unchanged('error')
                    assert js("document.querySelector('.ai-composer-feedback').previousElementSibling.classList.contains('ai-composer-controls') && document.querySelector('.ai-composer-feedback').nextElementSibling.classList.contains('ai-chat-notice')")
                    capture(f'voice-error-{width}-{theme}')
                    js("delete document.body.dataset.voiceFail;document.querySelector('[aria-label=语音输入]').click()")
                    wait("Boolean(document.querySelector('[aria-label=停止录音并转写]'))")
                    js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))")
                    wait("!document.querySelector('.ai-composer-feedback').textContent.trim()");unchanged('error-cleared')
                    show('ai-error');wait("document.querySelector('.ai-composer-feedback').textContent.includes('合成错误')")
                    assert js("Boolean(document.querySelector('.ai-composer-feedback [aria-label=重试本次]'))")
                    unchanged('chat-error');capture(f'chat-error-{width}-{theme}')
                    result['checks'].append(dict(mode='voice-composer-stability',width=width,theme=theme,states=states))
                    show('sync');wait("document.querySelectorAll('.course-sync-issues>li').length===2")
                    js("window.confirm=()=>true;document.querySelectorAll('.course-sync-actions button')[3].click()")
                    wait("document.querySelectorAll('.course-sync-issues>li')[1].textContent.includes('本次模型请求 2/10')")
                    assert js("!document.querySelectorAll('.course-sync-issues>li')[0].querySelector('.course-recovery-progress')")
                    assert js("document.querySelectorAll('.course-sync-issues>li')[1].textContent.includes('已保存页稿 3/5')")
                    js("document.querySelector('.course-recovery-steps').open=true")
                    record('retry-progress',width,theme)
            result['errors']=js('window.__previewErrors')
            assert not result['errors'],result['errors']
            result['ok']=True
        except Exception as exc:
            result['error']=str(exc);result['errors']=js('window.__previewErrors');capture('failed')
        finally:window.destroy()
    webview.start(run,gui='cocoa',private_mode=True)
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps(dict(ok=result['ok'],checks=len(result['checks']),error=result.get('error')),ensure_ascii=False))
    return 0 if result['ok'] else 1
if __name__=='__main__':raise SystemExit(main())
