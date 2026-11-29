"""WKWebView 合成课件播放、分屏和紧凑搜索验收；不访问生产数据。"""
import argparse
import json
from pathlib import Path
import threading
import time
import webview


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('html', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--screenshots', type=Path, required=True)
    args = parser.parse_args()
    window = webview.create_window('课件与搜索验收', args.html.resolve().as_uri(), width=1280, height=900)
    report = dict(ok=False, synthetic=True, production_writes=0, pointer_events='simulated', hardware_three_finger_test=False, checks=[])
    def js(code): return window.evaluate_js(code)
    def wait(code):
        end = time.monotonic()+20
        while time.monotonic()<end:
            if js(code): return
            threading.Event().wait(.1)
        raise RuntimeError('等待原生页面超时：'+code)
    def require(value, name):
        if not value: raise RuntimeError(name)
    def capture(name):
        from AppKit import NSBitmapImageRep, NSJPEGFileType, NSImageCompressionFactor
        from PyObjCTools import AppHelper
        from webview.platforms.cocoa import BrowserView
        event=threading.Event(); args.screenshots.mkdir(parents=True, exist_ok=True)
        def snap():
            def done(image,error):
                if image is not None and error is None:
                    bitmap=NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
                    bitmap.representationUsingType_properties_(NSJPEGFileType,{NSImageCompressionFactor:.8}).writeToFile_atomically_(str(args.screenshots/(name+'.jpg')),True)
                event.set()
            BrowserView.instances[window.uid].webview.takeSnapshotWithConfiguration_completionHandler_(None,done)
        AppHelper.callAfter(snap)
        require(event.wait(10), '截图超时')
    def run():
        try:
            wait("document.querySelector('[aria-label=\"播放 课件同步与字幕搜索验收\"]')")
            js("document.querySelector('[aria-label=\"播放 课件同步与字幕搜索验收\"]').click()")
            wait("document.querySelectorAll('.video-transcript-segment').length===3")
            wait("document.querySelector('video').readyState>=2")
            js("document.querySelector('[aria-label=\"打开 PPT 分屏\"]').click();document.querySelector('video').currentTime=1.1")
            wait("document.querySelector('.video-slide-pane img')?.alt.includes('第 1 页')")
            js("document.querySelector('video').play()")
            wait("document.querySelector('.video-slide-pane img')?.alt.includes('第 2 页')")
            wait("document.querySelector('.video-slide-pane img')?.alt.includes('第 3 页')")
            js("document.querySelector('video').pause();document.querySelector('video').currentTime=1.1")
            wait("document.querySelector('.video-slide-pane img')?.alt.includes('第 1 页')")
            frame_state=js("(()=>{const p=document.querySelector('.video-slide-pane'),s=getComputedStyle(p);return {border:s.borderTopWidth,footer:!!p.querySelector('footer'),title:p.querySelector('.video-slide-pane-title').textContent,classes:p.className}})()")
            report['frame']=frame_state
            require(frame_state['border']=='0px' and not frame_state['footer'] and not frame_state['title'].strip(), '课件仍有外框或重复备注')
            report['checks'].append(dict(playback=True, forward_seek=True, backward_seek=True, borderless=True, labels_removed=True))
            for width in (1280, 1000, 600):
                window.resize(width,900);threading.Event().wait(.3)
                state=js("""(()=>{const t=document.querySelector('.video-material-toolbar'),s=t.querySelector('.content-search-bar'),a=t.querySelector('[role=tablist]'),r=s.getBoundingClientRect(),x=a.getBoundingClientRect();return {same_row:Math.abs(r.y-x.y)<8,search_width:r.width,input_width:s.querySelector('input').getBoundingClientRect().width,toolbar_width:t.clientWidth,inside_toolbar:!!s.closest('.video-material-toolbar'),body_searches:document.querySelectorAll('.video-tool-panel .content-search-bar').length,overflow:document.documentElement.scrollWidth>innerWidth+1}})()""")
                require(state['inside_toolbar'] and state['body_searches']==0 and not state['overflow'] and state['input_width']>=90,'搜索位置或宽度异常')
                if width==1280: require(state['same_row'],'桌面搜索未同排')
                report['checks'].append(dict(width=width, search=state))
                capture('video-'+str(width))
            window.resize(1280,900);threading.Event().wait(.3)
            # 合成指针只验证 WKWebView 几何响应；不冒充真实硬件手势。
            require(js("""(()=>{const p=document.querySelector('.video-slide-pane'),h=p.querySelector('header');h.setPointerCapture=()=>{};const x=parseFloat(p.style.left),y=parseFloat(p.style.top);for(const [type,cx,cy] of [['pointerdown',600,300],['pointermove',630,320],['pointerup',630,320]])h.dispatchEvent(new PointerEvent(type,{bubbles:true,pointerId:1,isPrimary:true,button:0,clientX:cx,clientY:cy}));return Math.abs(parseFloat(p.style.left)-(x+30))<1&&Math.abs(parseFloat(p.style.top)-(y+20))<1})()"""),'分屏拖动失败')
            require(js("""(()=>{const p=document.querySelector('.video-slide-pane'),e=p.querySelector('.edge-e'),w=parseFloat(p.style.width),h=parseFloat(p.style.height);e.setPointerCapture=()=>{};for(const [type,x] of [['pointerdown',500],['pointermove',530],['pointerup',530]])e.dispatchEvent(new PointerEvent(type,{bubbles:true,pointerId:2,isPrimary:true,button:0,clientX:x,clientY:300}));return Math.abs(parseFloat(p.style.width)-w-30)<1&&parseFloat(p.style.height)===h&&p.querySelectorAll('[role=separator]').length===8})()"""),'独立缩放失败')
            js("document.querySelector('[aria-label=\"放大 PPT 分屏\"]').click()")
            wait("document.querySelector('[aria-label=\"还原 PPT 分屏\"]')")
            js("document.querySelector('[aria-label=\"还原 PPT 分屏\"]').click()")
            wait("document.querySelectorAll('.video-slide-pane-edge').length===8")
            report['checks'].append(dict(drag=True, independent_resize=True, restore=True))
            js("document.querySelector('[aria-label=\"关闭 PPT 分屏\"]').click();const f=document.querySelector('input[aria-label=搜索字幕]');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(f,'优化');f.dispatchEvent(new Event('input',{bubbles:true}))")
            wait("document.querySelectorAll('mark.content-search-hit').length===3")
            js("document.querySelector('.video-material-toolbar [aria-label=\"下一个匹配\"]').click()")
            wait("document.querySelector('.content-search-count').textContent==='2 / 3'")
            js("document.querySelectorAll('.video-transcript-segment')[2].click()")
            require(abs(js("document.querySelector('video').currentTime")-4)<.1,'字幕搜索时间定位失败')
            js("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='深色验收').click()")
            capture('video-dark')
            js("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='文档预览验收').click()")
            wait("document.querySelector('.v2-file-preview-header input[type=search]')")
            state=js("""(()=>{const d=document.querySelector('.v2-file-preview-dialog'),s=d.querySelector('.content-search-bar'),c=d.querySelector('[aria-label="关闭文件预览"]'),a=s.getBoundingClientRect(),b=c.getBoundingClientRect();return {same_row:Math.abs(a.y-b.y)<8,only_header:!d.querySelector('.v2-file-preview-body .content-search-bar'),overflow:d.scrollWidth>d.clientWidth+1}})()""")
            require(state['same_row'] and state['only_header'] and not state['overflow'],'文档标题搜索布局异常')
            report['checks'].append(dict(document=state, search_highlights=True, subtitle_seeks=True))
            capture('document-dark')
            report['ok']=True
        except Exception as exc:
            report.update(error=str(exc));capture('failed')
        finally:
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2))
            print(json.dumps(report,ensure_ascii=False)); window.destroy()
    webview.start(run,gui='cocoa',private_mode=True)
    return 0 if report['ok'] else 1

if __name__=='__main__': raise SystemExit(main())
