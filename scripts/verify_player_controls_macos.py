"""WKWebView 播放器字幕、3秒渐隐、音量和连续全屏合成验收。"""
import argparse
import json
from pathlib import Path
import threading
import time
import webview

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('html',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--screenshots',type=Path,required=True)
    args=parser.parse_args()
    window=webview.create_window('播放器交互验收',args.html.resolve().as_uri(),width=1280,height=900)
    report=dict(ok=False,synthetic=True,production_writes=0,real_mail_sent=False)
    def js(code):return window.evaluate_js(code)
    def wait(code):
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            if js('Boolean('+code+')'):return
            threading.Event().wait(.05)
        raise RuntimeError('原生等待超时：'+code)
    def require(value,name):
        if not value:raise RuntimeError(name)
    def foreground():
        # WKWebView 在测试窗口被遮蔽时会暂停媒体及动画，先固定测试环境。
        from AppKit import NSApplication
        from PyObjCTools import AppHelper
        window.show()
        AppHelper.callAfter(NSApplication.sharedApplication().activateIgnoringOtherApps_, True)
        wait("document.visibilityState==='visible'")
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
            foreground()
            wait("document.querySelector('.v2-sidebar-footer button')")
            main=js("(()=>{const b=document.querySelector('.v2-sidebar-footer button'),r=b.getBoundingClientRect(),n=document.querySelector('.v2-sidebar nav button span');return {x:r.x,y:r.y,width:r.width,height:r.height,font:getComputedStyle(b).fontSize,navFont:getComputedStyle(n).fontSize,iconWidth:b.querySelector('svg').getBoundingClientRect().width}})()")
            js("document.querySelector('[aria-label=\"AI 助手\"]').click()")
            wait("document.querySelector('.ai-sidebar')")
            assistant=js("(()=>{const b=document.querySelector('.v2-sidebar-footer button'),r=b.getBoundingClientRect(),n=document.querySelector('.ui2-config-bars button span');return {x:r.x,y:r.y,width:r.width,height:r.height,font:getComputedStyle(b).fontSize,navFont:getComputedStyle(n).fontSize,iconWidth:b.querySelector('svg').getBoundingClientRect().width}})()")
            require(main==assistant and main['font']=='15px','两处设置或导航尺寸不一致：'+str(main)+' / '+str(assistant))
            require(js("document.querySelector('.ui2-config-bars button svg').classList.contains('lucide-book-open-check')&&document.querySelector('.ai-skill-select-trigger svg').classList.contains('lucide-book-open-check')"),'技能图标未统一替换')
            report['navigation']=dict(main=main,assistant=assistant,shared_settings=True,skill_icon_replaced=True)
            capture('player-ai-navigation')
            js("document.querySelector('.v2-sidebar-footer button').click()")
            wait("document.querySelector('.v2-settings-workspace')")
            require(js("Array.from(document.querySelectorAll('.v2-settings-workspace nav button')).find(b=>b.textContent==='账户与连接').querySelector('svg').classList.contains('lucide-user-round')&&Array.from(document.querySelectorAll('.v2-settings-workspace nav button')).find(b=>b.textContent==='MCP 服务').querySelector('svg').classList.contains('lucide-server')"),'设置账户与MCP图标仍重复')
            js("Array.from(document.querySelectorAll('.v2-settings-workspace nav button')).find(b=>b.textContent==='MCP 服务').click()")
            wait("document.querySelector('[aria-label=课程知识库服务配置]')")
            require(js("document.querySelector('.extension-rows').lastElementChild.dataset.serviceId==='sjtu-knowledge'&&!Array.from(document.querySelectorAll('.extension-toolbar button')).some(b=>b.textContent==='连接课程知识库')"),'知识库未作为列表底部服务')
            capture('player-mcp-service-list')
            js("document.querySelector('[aria-label=课程知识库服务配置]').click()")
            wait("document.querySelector('[aria-label=\"课程知识库 MCP 配置\"]')")
            require(js("document.querySelector('[aria-label=\"课程知识库 MCP 配置\"]').value.includes('--knowledge-mcp-stdio')&&document.querySelector('[aria-label=课程知识库只读工具]').children.length===5"),'知识库不是独立只读服务')
            require(js("(()=>{const p=document.querySelector('.knowledge-mcp-config').getBoundingClientRect(),t=document.querySelector('[aria-label=\"课程知识库 MCP 配置\"]').getBoundingClientRect();return t.width>=p.width-42&&t.right<=p.right})()"),'知识库配置没有正确使用浮层宽度')
            report['knowledge_mcp_service']=dict(last_service_row=True,read_only_tools=5,distinct_stdio_mode=True,config_full_width=True)
            capture('player-knowledge-mcp')
            js("document.querySelector('[aria-label=关闭配置窗口]').click()")
            wait("document.querySelector('[aria-label=课程视频]')")
            js("document.querySelector('[aria-label=课程视频]').click()")
            wait("document.querySelector('[aria-label=\"播放 连续播放验收\"]')")
            js("document.querySelector('[aria-label=\"播放 连续播放验收\"]').click()")
            wait("document.querySelector('video')?.readyState>=2")
            foreground()
            js("window.__video=document.querySelector('video');window.__video.pause();window.__video.loop=true;window.__video.currentTime=1;window.__loads=0;window.__video.addEventListener('loadedmetadata',()=>window.__loads++);window.__video.play()")
            wait("!window.__video.paused&&document.querySelector('.video-player-shell').dataset.controlsVisible==='false'")
            capture('player-play-start')
            wait("getComputedStyle(document.querySelector('.v2-playback-controls')).visibility==='hidden'")
            wait("document.querySelector('.video-caption-overlay')")
            geometry=js("(()=>{const v=window.__video.getBoundingClientRect(),c=document.querySelector('.video-caption-overlay').getBoundingClientRect();return {inside:c.top>=v.top&&c.bottom<=v.bottom&&c.left>=v.left&&c.right<=v.right,captionHeight:c.height,videoHeight:v.height,noOutsideStrip:!document.querySelector('.video-caption-strip')}})()")
            require(geometry['inside'] and geometry['noOutsideStrip'],'字幕未进入画面内下方')
            report.update(default_controls_hidden=True,captions=geometry)
            capture('player-idle-light')
            js("window.__video.volume=.5;window.__video.muted=false;document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowUp',bubbles:true,cancelable:true}))")
            require(js("Math.abs(window.__video.volume-.55)<.001"),'向上键未提高音量')
            js("document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true,cancelable:true}))")
            require(js("Math.abs(window.__video.volume-.5)<.001"),'向下键未降低音量')
            js("window.__video.volume=.01;document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true,cancelable:true}))")
            require(js("window.__video.volume===0&&window.__video.muted"),'音量零值未正确处理')
            js("document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowUp',bubbles:true,cancelable:true}))")
            require(js("Math.abs(window.__video.volume-.05)<.001&&!window.__video.muted"),'向上键不能解除静音')
            report['keyboard_volume']=True
            js("document.querySelector('.v2-volume-toggle').dispatchEvent(new PointerEvent('pointermove',{bubbles:true}));window.__samples=[];window.__sampleStart=performance.now();function sample(){const t=performance.now()-window.__sampleStart;const e=document.querySelector('.v2-playback-controls');window.__samples.push({t,opacity:Number(getComputedStyle(e).opacity),visibility:getComputedStyle(e).visibility});if(t<3700)requestAnimationFrame(sample);else window.__sampleDone=true}requestAnimationFrame(sample)")
            wait("window.__sampleDone===true")
            samples=js("window.__samples")
            changing=list(s for s in samples if s['t']>=2500 and 0<s['opacity']<.99)
            require(any(300<=s['t']<=2500 and s['opacity']==1 for s in samples),'鼠标活动后控件未保持可见')
            require(changing and samples[-1]['opacity']==0 and samples[-1]['visibility']=='hidden','没有真实渐隐或未隐藏')
            first=changing[0]['t']
            require(2900<=first<=3400,'渐隐没有在3秒闲置之后开始')
            report['fade']=dict(idle_seconds=3,first_transition_ms=round(first,2),intermediate_frames=len(changing),sample_count=len(samples),stationary_control_pointer_hides=True)
            capture('player-faded')
            js("document.querySelector('video').dispatchEvent(new PointerEvent('pointermove',{bubbles:true}))")
            wait("document.querySelector('.video-player-shell').dataset.controlsVisible==='true'")
            dimensions=js("(()=>{const b=document.querySelector('.v2-volume-toggle').getBoundingClientRect(),i=document.querySelector('.v2-playback-volume').getBoundingClientRect(),g=document.querySelector('.v2-volume-toggle svg').getBoundingClientRect();return {buttonWidth:b.width,buttonHeight:b.height,sliderWidth:i.width,sliderHeight:i.height,iconWidth:g.width,iconHeight:g.height}})()")
            require(dimensions['buttonWidth']<=25 and dimensions['buttonHeight']<=25 and dimensions['sliderWidth']<=45 and dimensions['sliderHeight']<=17 and dimensions['iconWidth']<=15,'音量控件尺寸仍过大')
            report['volume_dimensions']=dimensions
            capture('player-controls-light')
            js("document.querySelector('[aria-label^=\"播放速度 \"]').click()")
            wait("document.querySelector('[aria-label=播放速度]')")
            threading.Event().wait(3.4)
            require(js("document.querySelector('.video-player-shell').dataset.controlsVisible==='true'"),'菜单操作期间控件消失')
            js("document.querySelector('[aria-label^=\"播放速度 \"]').click()")
            foreground()
            js("window.__video.play()")
            wait("!window.__video.paused")
            for count in range(3):
                js("document.querySelector('video').dispatchEvent(new PointerEvent('pointermove',{bubbles:true}));document.querySelector('[aria-label=全屏播放]').click()")
                wait("document.querySelector('.video-player-shell--pseudo-fullscreen')")
                js("document.querySelector('video').dispatchEvent(new PointerEvent('pointermove',{bubbles:true}));document.querySelector('[aria-label=退出全屏]').click()")
                wait("!document.querySelector('.video-player-shell--pseudo-fullscreen')")
            require(js("document.querySelector('video')===window.__video&&window.__loads===0&&!window.__video.paused"),'全屏切换重建或暂停视频')
            report['fullscreen']=dict(round_trips=3,same_element=True,metadata_reload_count=0,continues_playing=True)
            js("window.__video.pause()")
            threading.Event().wait(3.4)
            require(js("document.querySelector('.video-player-shell').dataset.controlsVisible==='true'"),'暂停时控件消失')
            report['pause_controls_visible']=True
            js("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='深色验收').click()")
            capture('player-controls-dark')
            for width in (1000,600):
                window.resize(width,900);threading.Event().wait(.25)
                require(js("document.documentElement.scrollWidth<=innerWidth+1"),'窄窗口横向溢出')
                capture('player-'+str(width))
            report['ok']=True
        except Exception as exc:
            report['error']=str(exc)
            report['debug']=js("(()=>{const p=document.querySelector('.video-player-shell'),c=document.querySelector('.v2-playback-controls');return {visible:p?.dataset.controlsVisible,paused:document.querySelector('video')?.paused,opacity:c&&getComputedStyle(c).opacity,visibility:c&&getComputedStyle(c).visibility,transition:c&&getComputedStyle(c).transition,documentVisibility:document.visibilityState,animations:c?.getAnimations().map(a=>({property:a.transitionProperty,time:a.currentTime,state:a.playState})),rules:Array.from(document.styleSheets).flatMap(s=>{try{return Array.from(s.cssRules).filter(r=>r.selectorText&&c&&c.matches(r.selectorText)&&(/opacity|visibility|transition/.test(r.cssText))).map(r=>r.cssText)}catch{return []}})}})()")
            capture('player-failed')
        finally:
            args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2))
            print(json.dumps(report,ensure_ascii=False));window.destroy()
    webview.start(run,gui='cocoa',private_mode=True)
    return 0 if report['ok'] else 1
if __name__=='__main__':raise SystemExit(main())
