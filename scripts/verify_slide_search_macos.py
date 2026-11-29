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
                require(state['inside_toolbar'] and state['body_searches']==0 and not state['overflow'] and state['input_width']>=60,'搜索位置或宽度异常')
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
            require(js("document.querySelector('.v2-file-preview-header').querySelectorAll('.lucide-x').length===1&&!document.querySelector('.v2-file-preview-header [aria-label=清除搜索]')"), '空搜索时存在第二个叉')
            js("const f=document.querySelector('.v2-file-preview-header input');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(f,'优化');f.dispatchEvent(new Event('input',{bubbles:true}))")
            wait("document.querySelector('.v2-file-preview-header .content-search-field .lucide-eraser')")
            require(js("document.querySelector('.v2-file-preview-header').querySelectorAll('.lucide-x').length===1"), '清除与关闭仍混淆')
            js("document.querySelector('.v2-file-preview-header [aria-label=清除搜索]').click()")
            require(js("!!document.querySelector('.v2-file-preview-dialog')&&document.querySelector('.v2-file-preview-header input').value===''"), '擦除关闭了预览')
            report['single_close']=True
            capture('document-dark')
            js("document.querySelector('[aria-label=\"关闭文件预览\"]').click()")
            js("(()=>{const b=Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='讲义');b.dispatchEvent(new MouseEvent('mousedown',{bubbles:true,button:0,ctrlKey:false}));b.click();})()")
            wait("document.querySelector('.video-tool-panel h1')?.textContent==='已有课堂总结'")
            require(js("!!document.querySelector('.video-material-toolbar input[type=search]')"), '讲义搜索未合入工具栏')
            js("(()=>{const b=Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='课件');b.dispatchEvent(new MouseEvent('mousedown',{bubbles:true,button:0,ctrlKey:false}));b.click();})()")
            wait("document.querySelector('.video-courseware img')")
            js("document.querySelector('[aria-label=\"下一页课件\"]').click()")
            wait("document.querySelector('.video-courseware img')?.alt.includes('第 3 页')")
            report['materials']=dict(existing_markdown=True,inline_courseware=True,page_navigation=True)
            # 给左侧全局栏预留空间，在实际可用内容宽度下检查同排。
            window.resize(1280,900)
            js("document.querySelector('main').style.marginLeft='196px';(()=>{const b=Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='字幕');b.dispatchEvent(new MouseEvent('mousedown',{bubbles:true,button:0,ctrlKey:false}));b.click();})()")
            wait("document.querySelector('input[aria-label=搜索字幕]')")
            require(js("(()=>{const t=document.querySelector('.video-material-toolbar'),s=t.querySelector('.content-search-bar').getBoundingClientRect(),a=t.querySelector('[role=tablist]').getBoundingClientRect();return Math.abs(s.y-a.y)<8})()"), '包含全局栏时搜索仍换行')
            capture('video-with-sidebar')
            js("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='消息与发信验收').click()")
            wait("document.querySelectorAll('.v2-message-row').length===8")
            for width in (1280,760):
                window.resize(width,900);threading.Event().wait(.2)
                density=js("(()=>{const r=Array.from(document.querySelectorAll('.v2-message-row')).slice(0,3).map(e=>e.getBoundingClientRect());return {gaps:[r[1].y-r[0].bottom,r[2].y-r[1].bottom],first_height:r[0].height,overflow:document.documentElement.scrollWidth>innerWidth+1}})()")
                require(all(abs(g-4)<1 for g in density['gaps']) and not density['overflow'], '消息卡片仍有空白或溢出')
                report['checks'].append(dict(messages_width=width,density=density))
            js("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='写邮件验收').click()")
            wait("document.querySelector('.mail-compose-dialog input')")
            wait("Array.from(document.querySelectorAll('.mail-compose-dialog button')).find(b=>b.textContent.includes('确认邮件'))?.disabled===false")
            js("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.includes('添加附件')).click()")
            wait("document.querySelector('.mail-compose-attachments strong')?.textContent==='课程讲义.pdf'")
            js("(()=>{const f=document.querySelector('form');for(const [label,value] of [['收件人','recipient@example.com'],['主题','学习计划'],['正文','这是合成验收邮件正文。']]){const input=Array.from(f.querySelectorAll('label')).find(e=>e.textContent.startsWith(label)).querySelector('input,textarea');Object.getOwnPropertyDescriptor(input.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype,'value').set.call(input,value);input.dispatchEvent(new Event('input',{bubbles:true}));}})()")
            js("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.includes('确认邮件')).click()")
            wait("document.querySelector('.mail-compose-preview')")
            require(js("!document.body.dataset.syntheticSubmissions"), '确认之前已经发送')
            require(js("document.querySelector('[aria-label=确认邮件附件] .mail-compose-attachments strong')?.textContent==='课程讲义.pdf'"),'确认页缺少附件')
            capture('mail-dark')
            js("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.includes('确认发送')).click()")
            wait("document.body.dataset.syntheticSubmissions==='1'")
            require(js("document.querySelector('.mail-compose-result').textContent.includes('已提交')"),'发送状态未展示')
            report['mail']=dict(synthetic_only=True,no_real_mail=True,confirmation=True,single_submit=True,attachments=True)
            js("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='完成').click();document.documentElement.dataset.theme='light';document.querySelector('main').style.marginLeft='0'")
            capture('messages-light')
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
