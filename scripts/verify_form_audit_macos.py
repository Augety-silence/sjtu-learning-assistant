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
                    for mode in ('mkdir','rename','move','delete','sync'):
                        show(mode);wait("Boolean(document.querySelector('.drive-dialog,.extension-modal'))")
                        if mode=='move':wait("!document.querySelector('.drive-picker-list').getAttribute('aria-busy') || document.querySelector('.drive-picker-list').getAttribute('aria-busy')==='false'")
                        if mode=='sync':wait("document.querySelectorAll('.course-sync-issues>li').length===2")
                        record(mode,width,theme)
                    for kind,index in [('canvas',0),('mail',1),('cloud',2),('ai-config',3)]:
                        show('settings');wait("Boolean(document.querySelector('[aria-label=设置分类]'))");click('账户与连接')
                        js("[...document.querySelectorAll('.configuration-edit-button')]["+str(index)+"].click()")
                        wait("Boolean(document.querySelector('.config-dialog'))");threading.Event().wait(.15)
                        record(kind,width,theme)
                    show('settings');click('语音识别');wait("Boolean(document.querySelector('.asr-guide[open]'))")
                    state=js("(()=>{const s=document.querySelector('.v2-settings-section:not([hidden])');return {overflow:s.scrollWidth>s.clientWidth+1,guide:s.querySelector('.asr-guide').open,scope:s.querySelector('.asr-scope select').value,purposes:s.querySelectorAll('.asr-purpose').length}})()")
                    assert not state['overflow'] and state['guide'] and state['scope']=='current_term' and state['purposes']==2,state
                    result['checks'].append(dict(mode='speech-settings',width=width,theme=theme,state=state));capture(f'speech-settings-{width}-{theme}')
                    show('ai');wait("Boolean(document.querySelector('.ai-voice-button'))")
                    if width==1000:
                        state=js("(()=>{const rows=[...document.querySelectorAll('.ai-sidebar .sidebar-nav-item')];return rows.map(b=>{const r=b.querySelector('span')?.getBoundingClientRect(),i=b.firstElementChild.getBoundingClientRect();return {font:getComputedStyle(b).fontSize,delta:r?Math.abs(r.y+r.height/2-i.y-i.height/2):0}})})()")
                        assert all(row['font']=='15px' and row['delta']<2 for row in state),state
                        result['checks'].append(dict(mode='ai-sidebar',width=width,theme=theme,state=state))
                    capture(f'ai-{width}-{theme}')
                    wait("Boolean(document.querySelector('.ai-config-change dl'))")
                    card=js("(()=>{const c=document.querySelector('.ai-config-change');return {overflow:c.scrollWidth>c.clientWidth+1,bg:getComputedStyle(c).backgroundColor,ink:getComputedStyle(c).color}})()")
                    assert not card['overflow'] and card['bg']!='rgba(0, 0, 0, 0)' and card['bg']!=card['ink'],card
                    result['checks'].append(dict(mode='config-card',width=width,theme=theme,state=card));capture(f'config-card-{width}-{theme}')
                    js("document.querySelector('[aria-label=输入敏感配置]').click()")
                    wait("Boolean(document.querySelector('.ai-config-input-form'))");record('config-input',width,theme)
                    js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))")
                    wait("!document.querySelector('.ai-config-input-form')")
                    js("document.querySelector('[aria-label=语音输入]').click()")
                    wait("document.querySelector('[aria-label=停止录音并转写]')?.getAttribute('aria-pressed')==='true'")
                    js("document.querySelector('[aria-label=停止录音并转写]').click()")
                    wait("document.querySelector('.ai-composer-input').value.includes('合成语音输入文字')")
                    assert js("!document.querySelector('.ai-inline-models')")
                    show('schedule');wait("Boolean(document.querySelector('.v2-day-heading strong'))")
                    state=js("getComputedStyle(document.querySelector('.v2-day-heading strong')).fontSize")
                    assert state=='18px',state
                    result['checks'].append(dict(mode='schedule',width=width,theme=theme,dateFont=state));capture(f'schedule-{width}-{theme}')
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
