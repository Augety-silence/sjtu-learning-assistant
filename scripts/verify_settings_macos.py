"""独立 WKWebView 验证单层滚动、圆弧加载与四种主题预览；仅合成资料。"""
import argparse
import json
from pathlib import Path
import threading
import time
import webview


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--screenshots", type=Path, required=True)
    args = parser.parse_args()
    window = webview.create_window("滚动与加载隔离验收", args.html.resolve().as_uri(), width=1000, height=820)
    report = dict(ok=False, synthetic=True, production_writes=0, checks=[])

    def wait(js):
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            value = window.evaluate_js(js)
            if value:
                return value
            threading.Event().wait(.1)
        raise RuntimeError("验收页面等待超时")

    def screenshot(name):
        from AppKit import NSBitmapImageRep, NSJPEGFileType, NSImageCompressionFactor
        from PyObjCTools import AppHelper
        from webview.platforms.cocoa import BrowserView
        event = threading.Event()
        args.screenshots.mkdir(parents=True, exist_ok=True)
        def capture():
            def done(image, error):
                if image is not None and error is None:
                    bitmap = NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
                    bitmap.representationUsingType_properties_(NSJPEGFileType, {NSImageCompressionFactor: .8}).writeToFile_atomically_(str(args.screenshots/(name+".jpg")), True)
                event.set()
            BrowserView.instances[window.uid].webview.takeSnapshotWithConfiguration_completionHandler_(None, done)
        AppHelper.callAfter(capture)
        if not event.wait(10):
            raise RuntimeError("原生截图超时")

    def run():
        phase = "appearance"
        try:
            phase = "general"
            wait("document.querySelector('.settings-reading-preview .ai-markdown')")
            for width, mode in ((1000, "light"), (760, "dark")):
                window.resize(width, 820)
                window.evaluate_js("Array.from(document.querySelectorAll('nav button')).find(b=>b.textContent==='外观').click()")
                window.evaluate_js("document.querySelector('input[name=theme-mode][value="+mode+"]').click()")
                wait("document.querySelector('.theme-option.is-selected input')?.value==='"+mode+"'")
                window.evaluate_js("Array.from(document.querySelectorAll('nav button')).find(b=>b.textContent==='通用').click()")
                for size, pixels in (("small",14),("standard",15),("large",17)):
                    window.evaluate_js("document.querySelector('.v2-settings-section:not([hidden]) input[value="+size+"]').click()")
                    wait("document.documentElement.dataset.chatFontSize==='"+size+"'")
                    actual = window.evaluate_js("parseFloat(getComputedStyle(document.querySelector('.settings-reading-preview .ai-markdown')).fontSize)")
                    if actual != pixels: raise RuntimeError("对话字号未实际生效")
                    report["checks"].append(dict(width=width,theme=mode,font=size,pixels=actual,ok=True))
                screenshot("general-"+str(width)+"-"+mode)
            search = "document.querySelector('[aria-label=搜索设置]')"
            window.evaluate_js("(()=>{const e="+search+";Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,'附件');e.dispatchEvent(new Event('input',{bubbles:true}))})()")
            wait("document.querySelector('nav button[aria-current=page]')?.textContent==='AI 偏好'")
            window.evaluate_js("(()=>{const e="+search+";Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,'');e.dispatchEvent(new Event('input',{bubbles:true}))})()")
            wait("document.querySelector('nav button[aria-current=page]')?.textContent==='通用'")
            report["checks"].append(dict(search_settings=True,restore_category=True,ok=True))
            window.evaluate_js("Array.from(document.querySelectorAll('nav button')).find(b=>b.textContent==='外观').click()")
            wait("document.querySelectorAll('.theme-preview-image').length===4")
            for width in (1000, 760):
                window.resize(width, 820)
                for mode in ("light", "dark", "system", "aime"):
                    window.evaluate_js("document.querySelector('input[name=theme-mode][value="+mode+"]').click()")
                    wait("document.querySelector('.theme-option.is-selected input')?.value==='"+mode+"'")
                    state = window.evaluate_js("""(()=>{const images=Array.from(document.querySelectorAll('.theme-preview-image'));return {count:images.length,widths:images.map(e=>e.getBoundingClientRect().width),overflow:document.documentElement.scrollWidth>innerWidth,selected:document.querySelector('.theme-option.is-selected input').value}})()""")
                    if state["count"] != 4 or min(state["widths"]) < 90 or state["overflow"]:
                        raise RuntimeError("主题缩略图布局失败")
                    report["checks"].append(dict(width=width, mode=mode, previews=state, ok=True))
                    if (width, mode) in ((1000, "light"), (760, "dark")):
                        screenshot("appearance-"+str(width)+"-"+mode)
            phase = "loading"
            window.evaluate_js("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='加载与状态').click()")
            wait("document.querySelector('.fixture-task-states .loading-spinner[data-active=true]')")
            samples = []
            for _ in range(8):
                samples.append(window.evaluate_js("""(()=>{const e=document.querySelector('.fixture-task-states .loading-spinner'),r=e.getBoundingClientRect(),s=getComputedStyle(e),svg=e.querySelector('svg');return {x:r.x+r.width/2,y:r.y+r.height/2,transform:s.transform,duration:s.animationDuration,easing:s.animationTimingFunction,viewBox:svg.getAttribute('viewBox'),glyph:svg.classList.contains('lucide-loader-circle')}})()"""))
                threading.Event().wait(.15)
            report.update(rotation_samples=samples, system_reduce_motion=window.evaluate_js("matchMedia('(prefers-reduced-motion: reduce)').matches"))
            if max(s["x"] for s in samples)-min(s["x"] for s in samples) > .1 or max(s["y"] for s in samples)-min(s["y"] for s in samples) > .1 or len(set(s["transform"] for s in samples)) < 4:
                raise RuntimeError("旋转中心不稳定或未旋转")
            if not all(s["easing"]=="linear" and s["glyph"] and s["viewBox"]=="0 0 24 24" for s in samples):
                raise RuntimeError("加载图标不符合圆弧旋转规范")
            loading = window.evaluate_js("""(()=>{const c=document.querySelector('[data-task-state=incomplete] .ai-session-task-symbol circle');return {dynamic:!!document.querySelector('.video-list-loading .loading-spinner'),static_skeletons:document.querySelectorAll('.video-recording-skeleton').length,warning_stroke:getComputedStyle(c).stroke,warning_fill:getComputedStyle(c).fill}})()""")
            if not loading["dynamic"] or loading["static_skeletons"] or loading["warning_stroke"] != "none" or loading["warning_fill"] != "rgb(244, 196, 79)":
                raise RuntimeError("视频反馈或黄色无描边状态异常")
            dimensions = window.evaluate_js("""(()=>{const e=document.querySelector('.fixture-task-states .loading-spinner');const svg=e.querySelector('svg'),icon=e.closest('.ai-session-task-icon').querySelector(':scope>svg'),badge=e.closest('.ai-session-task-badge');return {spinner:parseFloat(getComputedStyle(e).width),glyph:parseFloat(getComputedStyle(svg).width),main:parseFloat(getComputedStyle(icon).width),badge:parseFloat(getComputedStyle(badge).width)}})()""")
            report.update(icon_dimensions=dimensions)
            if dimensions["glyph"]!=10 or dimensions["main"]!=17 or dimensions["badge"]!=12: raise RuntimeError("会话图标尺寸被全局样式覆盖")
            report["checks"].append(dict(icon_dimensions=dimensions,ok=True))
            report["checks"].append(dict(loading=loading, samples=samples, ok=True))
            screenshot("loading-760")
            phase = "scroll"
            window.resize(1000, 820)
            window.evaluate_js("document.querySelector('[aria-label=同步模块]').click()")
            wait("document.querySelector('.sync-floating-menu .markdown-progress-row')")
            window.evaluate_js("document.querySelectorAll('.sync-floating-menu details').forEach(d=>d.open=true)")
            state = window.evaluate_js("""(()=>{const r=document.querySelector('.sync-floating-menu'),all=[r,...r.querySelectorAll('*')],scrolls=all.filter(e=>['auto','scroll'].includes(getComputedStyle(e).overflowY)&&e.scrollHeight>e.clientHeight+1);r.scrollTop=180;return {scrolls:scrolls.map(e=>e.className),scrollTop:r.scrollTop,bodyScroll:document.documentElement.scrollTop,bottom:r.getBoundingClientRect().bottom,viewport:innerHeight}})()""")
            if len(state["scrolls"]) != 1 or state["scrollTop"] < 100 or state["bottom"] > state["viewport"]:
                raise RuntimeError("同步存在嵌套滚动或浮层越界")
            report["checks"].append(dict(scroll=state, ok=True))
            screenshot("sync-single-scroll")
            window.evaluate_js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))")
            wait("!document.querySelector('.sync-floating-menu')")
            if not window.evaluate_js("document.activeElement.getAttribute('aria-label')==='同步模块'"):
                raise RuntimeError("关闭同步未恢复焦点")
            phase = "calendar"
            window.evaluate_js("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='日历与图标').click()")
            wait("document.querySelector('.v2-day-heading .is-today')")
            calendar = window.evaluate_js("""(()=>{const e=document.querySelector('.v2-day-heading .is-today'),s=getComputedStyle(e),r=e.getBoundingClientRect();return {foreground:s.color,background:s.backgroundColor,width:r.width,height:r.height,day:e.textContent,theme:document.documentElement.dataset.theme}})()""")
            if calendar["foreground"]==calendar["background"] or calendar["theme"]!="dark" or calendar["width"]!=30 or calendar["height"]!=30: raise RuntimeError("深色当天日期对比或尺寸异常")
            report["checks"].append(dict(calendar=calendar,ok=True))
            screenshot("calendar-dark")
            window.evaluate_js("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='加载与状态').click()")
            wait("document.querySelector('.fixture-task-states .loading-spinner')")
            phase = "reduced_motion"
            reduced = window.evaluate_js("""(()=>{let css='';const walk=rules=>Array.from(rules).forEach(r=>{if(r.conditionText?.includes('prefers-reduced-motion: reduce'))css+=Array.from(r.cssRules).filter(x=>x.cssText.includes('.loading-spinner')).map(x=>x.cssText).join('');else if(r.cssRules)walk(r.cssRules)});Array.from(document.styleSheets).forEach(s=>{try{walk(s.cssRules)}catch{}});const style=document.createElement('style');style.textContent=css;document.head.append(style);return css.length>0})()""")
            if not reduced or not window.evaluate_js("getComputedStyle(document.querySelector('.fixture-task-states .loading-spinner')).animationName==='none'"):
                raise RuntimeError("减少动效规则没有停止旋转")
            report["checks"].append(dict(reduced_motion_rules_applied=True, keyboard_escape=True, ok=True))
            report["ok"] = True
        except Exception as exc:
            report.update(error_type=type(exc).__name__, error=str(exc), phase=phase)
            report.update(dom_text=window.evaluate_js("document.body.textContent"))
            screenshot("failed-"+phase)
        finally:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
            window.destroy()
    webview.start(run, gui="cocoa", private_mode=True)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
