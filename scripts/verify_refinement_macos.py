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
    window = webview.create_window('工作台与视频验收', args.html.resolve().as_uri(), width=1280, height=900)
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
            wait("document.querySelector('[aria-label=搜索消息]')")
            js("const f=document.querySelector('[aria-label=搜索消息]');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(f,'重要');f.dispatchEvent(new Event('input',{bubbles:true}))")
            threading.Event().wait(.4)
            js("document.querySelector('[aria-label=\"打开消息详情：课程通知\"]').click()")
            wait("document.querySelectorAll('.message-detail-body mark').length===2")
            wait("document.querySelector('.message-reader-scroll').scrollTop>200")
            state=js("(()=>{const m=document.querySelector('[data-search-current=true]'),s=document.querySelector('.message-reader-scroll'),r=m.getBoundingClientRect(),b=s.getBoundingClientRect();return {hits:document.querySelectorAll('.message-detail-body mark').length,visible:r.top>=b.top&&r.bottom<=b.bottom,scroll:s.scrollTop,imagesBlocked:!document.querySelector('.message-detail-body img').getAttribute('src'),oldSetting:!!document.querySelector('.message-image-consent')}})()")
            require(state['visible'] and state['imagesBlocked'] and not state['oldSetting'],'邮件定位或外部图片配置未迁移')
            js("document.querySelector('[aria-label=下一个正文匹配]').click()")
            wait("document.querySelector('.mail-body-search [role=status]').textContent.includes('2 / 2')")
            capture('mail-light')
            report['mail']=state
            wait("document.querySelector('.message-detail-body a').title==='https://example.com/syllabus?course=1'")
            js("document.querySelector('.message-detail-body a').click()")
            wait("document.querySelector('[aria-label=访问外部内容]')")
            require(js("!document.body.dataset.externalOpenCount"),'外链确认前已访问')
            js("Array.from(document.querySelectorAll('.external-navigation-actions button')).find(b=>b.textContent==='取消').click()")
            require(js("!document.body.dataset.externalOpenCount"),'取消外链后仍访问')
            js("document.querySelector('.message-detail-body a').click()")
            wait("document.querySelector('[aria-label=访问外部内容]')")
            js("Array.from(document.querySelectorAll('.external-navigation-actions button')).find(b=>b.textContent==='确认访问').click()")
            wait("document.body.dataset.externalOpenCount==='1'")
            report['external_links']=dict(hover_url=True,confirmed_only=True,cancelled_no_open=True)
            threading.Event().wait(.25)
            js("document.querySelector('[aria-label=功能说明]').focus()")
            wait("document.querySelector('.info-tooltip-bubble:not([hidden])')")
            require(js("getComputedStyle(document.querySelector('[aria-label=功能说明]')).borderTopWidth==='0px'&&getComputedStyle(document.querySelector('.info-tooltip-bubble')).borderTopWidth==='0px'"),'提示图标或浮框仍有描边')
            capture('tooltip')
            js("document.querySelector('[aria-label=功能说明]').blur();Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='深色验收').click()")
            capture('mail-dark')
            require(js("document.querySelectorAll('.v2-app-header h1').length===1&&!document.querySelector('.v2-page-heading')"),'页头重复')
            js("document.querySelector('[aria-label=调整主侧边栏宽度]').dispatchEvent(new KeyboardEvent('keydown',{key:'End',bubbles:true}));document.querySelector('[aria-label=移动主侧边栏]').click()")
            wait("document.querySelector('.v2-shell').dataset.sidebarSide==='right'")
            require(js("document.querySelector('.v2-sidebar').getBoundingClientRect().right>innerWidth-1&&document.querySelector('.v2-sidebar').getBoundingClientRect().width===340"),'侧栏移动或调宽失败')
            capture('sidebar-right')
            js("document.querySelector('[aria-label=移动主侧边栏]').click();document.querySelector('[aria-label=调整主侧边栏宽度]').dispatchEvent(new KeyboardEvent('keydown',{key:'Home',bubbles:true}));document.querySelector('.v2-sidebar footer button').click()")
            wait("document.querySelector('[aria-label=阻止邮件外部资源]')")
            require(js("document.querySelector('[aria-label=阻止邮件外部资源]').checked"),'总设置缺少阻止开关')
            js("document.querySelector('[aria-label=阻止邮件外部资源]').click()")
            wait("!document.querySelector('[aria-label=阻止邮件外部资源]').checked")
            js("Array.from(document.querySelectorAll('.v2-settings-workspace nav button')).find(b=>b.textContent==='MCP 服务').click()")
            wait("document.querySelector('.extension-row-info strong')?.textContent==='Tavily'")
            capture('settings-mcp')
            report['workspace']=dict(single_title=True,tooltip_borderless=True,sidebar_docking=True,sidebar_width=True,mcp_settings=True,resource_switch=True)
            js("document.querySelector('[aria-label=课程知识库]').click()")
            wait("document.querySelector('.knowledge-automatic-workspace')")
            require(js("!document.querySelector('.knowledge-tools,.compiled-knowledge-connection')&&!Array.from(document.querySelectorAll('button')).some(b=>['资料项目','功能操作树','切换界面版本'].includes(b.textContent))"),'旧入口仍可见')
            capture('knowledge')
            js("document.querySelector('[aria-label=课程视频]').click()")
            wait("document.querySelector('[aria-label=\"播放 连续播放验收\"]')")
            js("document.querySelector('[aria-label=\"播放 连续播放验收\"]').click()")
            wait("document.querySelector('video')?.readyState>=2")
            js("window.__originalVideo=document.querySelector('video');window.__originalVideo.loop=true;window.__originalVideo.currentTime=1;window.__metadataLoads=0;window.__originalVideo.addEventListener('loadedmetadata',()=>window.__metadataLoads++);window.__originalVideo.play()")
            wait("!document.querySelector('video').paused")
            transitions=[]
            for count in range(5):
                js("document.querySelector('[aria-label=全屏播放]').click()")
                wait("document.querySelector('.video-player-shell--pseudo-fullscreen')")
                begin=time.monotonic()
                js("document.querySelector('[aria-label=退出全屏]').click()")
                wait("!document.querySelector('.video-player-shell--pseudo-fullscreen')&&document.querySelector('video')===window.__originalVideo")
                transitions.append(round((time.monotonic()-begin)*1000,2))
            require(js("window.__metadataLoads===0&&window.__originalVideo.currentTime>1&&!window.__originalVideo.paused"),'全屏切换重载视频或中断播放')
            # Restore pointer mode and let the media chrome idle.
            js("document.querySelector('video').dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}));document.querySelector('video').dispatchEvent(new PointerEvent('pointermove',{bubbles:true}))")
            wait("document.querySelector('.video-player-shell').dataset.controlsVisible==='false'")
            require(js("getComputedStyle(document.querySelector('.v2-video-controls-top')).visibility==='hidden'&&getComputedStyle(document.querySelector('.v2-playback-controls')).visibility==='hidden'"),'播放控件未隐藏')
            capture('video-idle')
            js("document.querySelector('video').dispatchEvent(new PointerEvent('pointermove',{bubbles:true}))")
            wait("document.querySelector('.video-player-shell').dataset.controlsVisible==='true'")
            js("document.querySelector('video').pause()")
            threading.Event().wait(2.5)
            require(js("document.querySelector('.video-player-shell').dataset.controlsVisible==='true'"),'暂停后控件不可见')
            capture('video-paused')
            require(js("document.querySelector('.video-caption-strip').getBoundingClientRect().top>=document.querySelector('video').getBoundingClientRect().bottom-1"), '字幕覆盖画面')
            report['video']=dict(captions_below_picture=True,same_element=True,metadata_reload_count=0,playback_continues=True,exit_observed_ms=transitions,controls_idle_hidden=True,pause_visible=True)
            for width in (1280,1000,600):
                window.resize(width,900);threading.Event().wait(.25)
                require(js("document.documentElement.scrollWidth<=innerWidth+1"),'窄窗口产生横向溢出')
                capture('video-'+str(width))
            report['ok']=True
        except Exception as exc:
            report.update(error=str(exc));capture('failed')
        finally:
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2))
            print(json.dumps(report,ensure_ascii=False));window.destroy()
    webview.start(run,gui='cocoa',private_mode=True)
    return 0 if report['ok'] else 1
if __name__=='__main__': raise SystemExit(main())
