"""在真实 App 的内存夹具中复核录屏问题；不连接或修改生产业务。"""
from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import threading
import time

from verify_layout_wkwebview_macos import ENTRY, PROJECT, build_fixture
from verify_knowledge_memory_wkwebview_macos import evaluated_true, wait_for_ready

SEARCHES = {
    "messages": ".search-control input",
    "assignments": ".assignment-search input",
    "backup": ".drive-search input",
    "ai-chat": ".ui2-task-search input",
}
SEARCH_METRICS = """(() => {
 const input=document.querySelector(SELECTOR);
 if(!input)return null;
 const shell=input.closest('.search-control,.assignment-search,.drive-search,.ui2-task-search');
 const style=getComputedStyle(input),outer=getComputedStyle(shell);
 const bounds=e=>{const b=e.getBoundingClientRect();return {x:b.x,y:b.y,width:b.width,height:b.height,right:b.right,bottom:b.bottom}};
 return {focused:document.activeElement===input,focusVisible:input.matches(':focus-visible'),
   outlineWidth:style.outlineWidth,outlineStyle:style.outlineStyle,shadow:style.boxShadow,
   shellOutlineWidth:outer.outlineWidth,shellOutlineStyle:outer.outlineStyle,shellShadow:outer.boxShadow,
   input:bounds(input),shell:bounds(shell),pageOverflow:document.documentElement.scrollWidth>innerWidth+1,
   viewport:{width:innerWidth,height:innerHeight}};
})()"""
CALENDAR_METRICS = """(() => {
 const visible=e=>e.getClientRects().length>0&&getComputedStyle(e).display!=='none';
 const summary=[...document.querySelectorAll('.v2-conflict-event')].find(e=>e.getAttribute('aria-label')?.startsWith(window.__recordingQaDate));
 const spans=summary?[...summary.querySelectorAll('time span')]:[];
 return {day:!!document.querySelector('.v2-calendar-day'),summary:summary?{
   visible:visible(summary),title:summary.querySelector('strong')?.textContent.trim(),
   label:summary.querySelector('time')?.getAttribute('aria-label'),
   width:summary.getBoundingClientRect().width,
   times:spans.map(e=>({text:e.textContent.trim(),clipped:e.scrollWidth>e.clientWidth+1,
     visible:visible(e),inside:e.getBoundingClientRect().left>=summary.getBoundingClientRect().left-1&&e.getBoundingClientRect().right<=summary.getBoundingClientRect().right+1}))}:null,
   originals:[...document.querySelectorAll('.v2-timed-event:not(.v2-conflict-event)')]
     .filter(e=>e.textContent.includes('录屏隔离测试安排')).map(e=>({text:e.textContent,visible:visible(e)})),
   viewport:{width:innerWidth,height:innerHeight},pageOverflow:document.documentElement.scrollWidth>innerWidth+1,
   errors:window.layoutTest.metrics().errors};
})()"""
INJECT_CALENDAR = """(() => {
 // 只替换已安装的内存桥；没有 Python js_api 或本机业务连接。
 const original=window.pywebview.api.invoke;
 const now=new Date(), day=new Date(now.getFullYear(),now.getMonth(),now.getDate());
 const stamp=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
 window.__recordingQaDate=stamp(day);
 const items=[1,2].map(id=>({id:'recording-qa-'+id,calendar_id:'recording-qa',calendar_title:'隔离日程',
   title:'录屏隔离测试安排'+id+'：同一时段的完整中文日程标题',
   start_at:new Date(day.getFullYear(),day.getMonth(),day.getDate(),18).toISOString(),
   end_at:new Date(day.getFullYear(),day.getMonth(),day.getDate(),19).toISOString(),
   all_day:false,timezone:'Asia/Shanghai',location:'合成地点',notes:'',revision:'qa',writable:true,recurring:false,alarms:[]}));
 window.__recordingQaCalendarReads=0;
 window.pywebview.api.invoke=async(action,p={})=>{
   if(action==='native_calendar_events'){
     window.__recordingQaCalendarReads++;
     return {ok:true,data:{truncated:false,items}};
   }
   return original(action,p);
 };
 window.dispatchEvent(new Event('focus'));return true;
})()"""


def page_ready_expression(route, theme, before):
    markers = {
        **{name: "visible(document.querySelector(" + json.dumps(selector) + "))"
           for name, selector in SEARCHES.items() if name != "ai-chat"},
        "ai-chat": "visible(document.querySelector('.ui2-all-tasks'))",
        "knowledge": "Array.isArray(m.wikiTab)&&m.wikiTab.some(tab=>['课程 Wiki','LLM Wiki'].includes(tab.text))",
        "calendar": "visible(document.querySelector('.v2-calendar-week'))",
    }
    if route not in markers:
        raise ValueError("未定义页面就绪条件：" + route)
    # 空作业页和资料入口可合法少于100字；按本场景实际控件判断就绪。
    # AI 工作区使用自己的布局，其余页面仍须显示 AppShell 标题与正文容器。
    shell = "true" if route == "ai-chat" else "Boolean(m.main&&m.heading)"
    return """(() => {
 const m=window.layoutTest.metrics();
 const visible=e=>Boolean(e&&e.getClientRects().length>0&&getComputedStyle(e).visibility!=='hidden');
 return m.readyEpoch>BEFORE && m.spec?.view===ROUTE && m.spec?.theme===THEME && SHELL
   && Array.isArray(m.errors)&&m.errors.length===0
   && Array.isArray(m.warnings)&&m.warnings.length===0 && MARKER;
})()""".replace("BEFORE", str(before)).replace("ROUTE", json.dumps(route)).replace(
        "THEME", json.dumps(theme)
    ).replace("SHELL", shell).replace("MARKER", markers[route])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web-dist", type=Path, default=PROJECT / "evidence/recording-qa/web")
    parser.add_argument("--evidence", type=Path, default=PROJECT / "evidence/recording-qa/native")
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--build-only", action="store_true")
    args = parser.parse_args(argv)
    if args.build or args.build_only:
        build_fixture(args.web_dist)
    if args.build_only:
        print(json.dumps(dict(status="fixture_built", html=str(args.web_dist / ENTRY)), ensure_ascii=False))
        return 0
    if sys.platform != "darwin":
        parser.error("WKWebView 验收需要 macOS；其他环境仅支持 --build-only。")
    if not (args.web_dist / ENTRY).is_file():
        parser.error("缺少隔离 App 入口；请先运行 --build-only。")

    import webview

    args.evidence.mkdir(parents=True, exist_ok=True)

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(Handler, directory=str(args.web_dist.resolve()))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    window = webview.create_window(
        "SJTU 录屏问题隔离验收",
        f"http://127.0.0.1:{server.server_port}/{ENTRY}",
        width=850, height=600, text_select=True,
    )
    result = dict(
        ok=False, native="WKWebView", real_app=True, data="PreviewEnvironment 内存合成数据",
        production_business_calls=0, target_viewport=dict(width=850, height=570),
        cases=[], failures=[], waits=[], screenshots=[], resize_attempts=[],
    )

    def checkpoint(case, phase):
        result["current"] = dict(case=case, phase=phase)
        target = args.evidence / "checkpoint.json"
        pending = target.with_suffix(".tmp")
        pending.write_text(json.dumps(result, ensure_ascii=False, indent=2))
        pending.replace(target)

    def js(expression):
        return window.evaluate_js(expression)

    def wait(expression, timeout=20):
        return wait_for_ready(js, expression, timeout=timeout, history=result["waits"])

    def capture(name):
        from AppKit import NSBitmapImageRep, NSPNGFileType
        from PyObjCTools import AppHelper
        from webview.platforms.cocoa import BrowserView

        event = threading.Event()
        target = args.evidence / (name + ".png")
        failures = []

        def snapshot():
            def done(image, error):
                try:
                    if image is None or error is not None:
                        raise RuntimeError("WKWebView 未返回图像")
                    bitmap = NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
                    success = bitmap.representationUsingType_properties_(NSPNGFileType, {}).writeToFile_atomically_(str(target), True)
                    if not success:
                        raise RuntimeError("原生截图写入失败")
                except Exception as error:
                    failures.append(str(error))
                finally:
                    event.set()
            try:
                BrowserView.instances[window.uid].webview.takeSnapshotWithConfiguration_completionHandler_(None, done)
            except Exception as error:
                failures.append(str(error))
                event.set()

        AppHelper.callAfter(snapshot)
        if not event.wait(15) or failures or not target.is_file():
            raise RuntimeError("未取得原生截图：" + str(failures))
        result["screenshots"].append(target.name)

    def calibrate():
        # resize 接受外窗大小；逐次用 DOM 实际可用大小反推标题栏等差值。
        outer_width, outer_height = 850, 600
        for attempt in range(6):
            before = js("JSON.stringify([innerWidth,innerHeight])")
            window.resize(outer_width, outer_height)
            started = time.monotonic()
            previous = None
            stable = 0
            while time.monotonic() - started < 3:
                viewport = js("({width:innerWidth,height:innerHeight})")
                stable = stable + 1 if viewport == previous else 0
                previous = viewport
                if stable >= 2 and (js("JSON.stringify([innerWidth,innerHeight])") != before or attempt == 0):
                    break
                threading.Event().wait(.1)
            result["resize_attempts"].append(dict(outer_width=outer_width, outer_height=outer_height, viewport=viewport))
            checkpoint("viewport", "calibrating")
            if abs(viewport["width"] - 850) <= 1 and abs(viewport["height"] - 570) <= 1:
                result["viewport"] = viewport
                return
            outer_width += 850 - viewport["width"]
            outer_height += 570 - viewport["height"]
        raise AssertionError("实际内容 viewport 未校准到 850×570")

    def show(route, theme):
        before = js("window.layoutTest.metrics().readyEpoch") or 0
        js("window.layoutTest.show(" + json.dumps(route) + "," + json.dumps(theme) + ",false,false);true")
        wait(page_ready_expression(route, theme, before))
        assert evaluated_true(js("Math.abs(innerWidth-850)<=1 && Math.abs(innerHeight-570)<=1")), "实际内容 viewport 在切换页面后发生变化"

    def click(selector):
        assert evaluated_true(js("(() => {const e=document.querySelector(" + json.dumps(selector) + ");if(!e||e.disabled)return false;e.click();return true})()")), "控件未显示或无法点击：" + selector

    def search_case(route, theme):
        show(route, theme)
        if route == "ai-chat":
            wait("Boolean(document.querySelector('.ui2-all-tasks'))")
            click(".ui2-all-tasks")
        selector = SEARCHES[route]
        wait("Boolean(document.querySelector(" + json.dumps(selector) + "))")
        metric_js = SEARCH_METRICS.replace("SELECTOR", json.dumps(selector))
        js("document.querySelector(" + json.dumps(selector) + ").blur();true")
        before = js(metric_js)
        js("document.querySelector(" + json.dumps(selector) + ").focus();true")
        wait("document.activeElement===document.querySelector(" + json.dumps(selector) + ")")
        after = js(metric_js)
        metrics = dict(before=before, after=after)
        result["cases"].append(dict(case=f"search-{route}-{theme}", **metrics))
        capture(f"search-{route}-{theme}")
        assert after["focused"], "搜索输入未获得焦点"
        assert float(after["outlineWidth"].removesuffix("px")) == 0 or after["outlineStyle"] == "none", "搜索输入仍有额外 outline"
        assert after["shadow"] == "none", "搜索输入仍有额外阴影"
        assert float(after["shellOutlineWidth"].removesuffix("px")) == 0 or after["shellOutlineStyle"] == "none", "搜索外壳出现额外 outline"
        assert after["shellShadow"] == "none", "搜索外壳出现额外阴影"
        for boundary in ("input", "shell"):
            assert all(abs(before[boundary][key] - after[boundary][key]) <= 1 for key in ("x", "y", "width", "height")), "聚焦导致搜索边界变化"
        assert not before["pageOverflow"] and not after["pageOverflow"], "页面存在横向溢出"
        assert not js("window.layoutTest.metrics().errors"), "页面报运行错误"

    def wiki_case(theme):
        show("knowledge", theme)
        assert evaluated_true(js("window.layoutTest.openWiki()")), "未找到 Wiki 页签"
        wait("window.layoutTest.metrics().wikiTopics>0")
        topics = js("window.layoutTest.metrics().wikiTopics")
        capture("wiki-topics-" + theme)
        assert evaluated_true(js("window.layoutTest.openWikiPreview()")), "未打开知识点正文"
        wait("window.layoutTest.metrics().reader?.text>100 && Boolean(window.layoutTest.metrics().topicNavigation)")
        metrics = js("window.layoutTest.metrics()")
        result["cases"].append(dict(
            case="wiki-" + theme, topics=topics, reader_chars=metrics["reader"]["text"],
            source_links=metrics["sourceLinks"], errors=metrics["errors"], warnings=metrics["warnings"],
            viewport=dict(width=metrics["width"], height=metrics["height"]),
        ))
        capture("wiki-reader-" + theme)
        assert metrics["sourceLinks"] > 0 and metrics["sources"], "Wiki 缺少引用来源"
        assert not metrics["errors"] and not metrics["warnings"], "Wiki 加载或布局异常"
        assert evaluated_true(js("document.documentElement.scrollWidth<=innerWidth+1")), "Wiki 页面横向溢出"

    def calendar_case(theme):
        show("calendar", theme)
        wait("Boolean(document.querySelector('.v2-calendar-week'))")
        assert evaluated_true(js(INJECT_CALENDAR)), "未安装隔离合成日程"
        wait("window.__recordingQaCalendarReads>0 && Boolean((" + CALENDAR_METRICS + ").summary)")
        js("document.querySelector('.v2-time-scroll').scrollTop=17.5*64;true")
        wait("(" + CALENDAR_METRICS + ").summary.visible")
        week = js(CALENDAR_METRICS)
        result["cases"].append(dict(case="calendar-week-" + theme, **week))
        capture("calendar-overlap-" + theme)
        summary = week["summary"]
        assert summary["title"] == "2 项安排" and summary["label"] == "18:00至19:00", "重叠汇总缺少完整数量或时间"
        assert [row["text"] for row in summary["times"]] == ["18:00", "19:00"], "时间未完整显示"
        assert all(row["visible"] and row["inside"] and not row["clipped"] for row in summary["times"]), "时间显示被截断"
        assert len(week["originals"]) == 2 and not any(row["visible"] for row in week["originals"]), "窄周视图未使用重叠汇总"
        assert not week["pageOverflow"] and not week["errors"], "周视图布局或运行异常"
        assert evaluated_true(js("(() => {const e=[...document.querySelectorAll('.v2-conflict-event')].find(e=>e.getAttribute('aria-label')?.startsWith(window.__recordingQaDate));e?.click();return !!e})()")), "未找到合成汇总"
        wait("(" + CALENDAR_METRICS + ").day && (" + CALENDAR_METRICS + ").originals.filter(e=>e.visible).length===2")
        day = js(CALENDAR_METRICS)
        result["cases"].append(dict(case="calendar-day-" + theme, **day))
        capture("calendar-day-" + theme)
        assert not day["pageOverflow"] and not day["errors"], "日视图布局或运行异常"

    def run_case(name, operation):
        checkpoint(name, "running")
        try:
            operation()
        except Exception as error:
            failure = dict(case=name, error=str(error))
            result["failures"].append(failure)
            checkpoint(name, "failed")
            try:
                failure["dom"] = js("window.layoutTest.metrics()")
                capture(name + "-failure")
            except Exception as evidence_error:
                failure["evidence_error"] = str(evidence_error)
        finally:
            checkpoint(name, "completed")
            print(json.dumps(dict(case=name, failed=any(item["case"] == name for item in result["failures"])), ensure_ascii=False), flush=True)

    def check():
        try:
            checkpoint("startup", "waiting")
            wait("Boolean(window.layoutTest)")
            calibrate()
            for theme in ("light", "dark"):
                for route in SEARCHES:
                    run_case(f"search-{route}-{theme}", lambda route=route, theme=theme: search_case(route, theme))
                run_case("wiki-" + theme, lambda theme=theme: wiki_case(theme))
                run_case("calendar-" + theme, lambda theme=theme: calendar_case(theme))
            result["ok"] = not result["failures"]
        except Exception as error:
            result["error"] = str(error)
        finally:
            checkpoint("complete", "finished")
            (args.evidence / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
            window.destroy()

    try:
        webview.start(check, gui="cocoa", private_mode=True)
    finally:
        server.shutdown()
        server.server_close()
    print(json.dumps(dict(ok=result["ok"], cases=len(result["cases"]), failures=len(result["failures"]), error=result.get("error"), evidence=str(args.evidence)), ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
