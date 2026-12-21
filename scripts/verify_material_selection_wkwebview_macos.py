"""隔离 WKWebView 中验证课件跨目录选择与布局，不读取用户资料或下载文件。"""
from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

PROJECT = Path(__file__).resolve().parents[1]
ENTRY = "preview-native-check.html"
METRICS = """(() => {
 const root=document.querySelector('.v2-materials-layout');
 const download=[...root.querySelectorAll('button')].find(e=>e.textContent.includes('打包下载'));
 const scope=root.querySelector('input[aria-label="全选资料"]');
 const tree=root.querySelector('.v2-material-tree');
 const files=root.querySelector('.v2-material-files');
 return {count:Number(download.textContent.match(/\\((\\d+)\\)/)?.[1]||0),
   scopeChecked:scope.checked,scopePartial:scope.indeterminate,
   selected:[...root.querySelectorAll('.v2-material-file-scroll input:checked')].map(e=>e.getAttribute('aria-label')),
   pageOverflow:document.documentElement.scrollWidth>innerWidth+1,
   treeOverflow:tree.scrollWidth>tree.clientWidth+1,
   filesOverflow:files.scrollWidth>files.clientWidth+1,
   toolbarOverflow:root.querySelector('.v2-feature-toolbar').scrollWidth>root.querySelector('.v2-feature-toolbar').clientWidth+1,
   errors:window.__previewErrors||[]};
})()"""


def build_fixture(destination: Path):
    frontend = PROJECT / "dashboard-web"
    configuration = (
        "import react from '@vitejs/plugin-react';import {defineConfig} from 'vite';"
        "export default defineConfig({base:'./',plugins:[react()],resolve:{alias:{'@':"
        + json.dumps(str(frontend / "src"))
        + "}},build:{outDir:"
        + json.dumps(str(destination.resolve()))
        + ",emptyOutDir:true,rollupOptions:{input:"
        + json.dumps(str(frontend / ENTRY))
        + "}}});"
    )
    with tempfile.NamedTemporaryFile(
        "w", suffix=".mjs", prefix=".material-selection-", dir=frontend, delete=False
    ) as file:
        file.write(configuration)
        config = Path(file.name)
    try:
        subprocess.run(
            ["npm", "exec", "--", "vite", "build", "--config", str(config)],
            cwd=frontend,
            check=True,
        )
    finally:
        config.unlink(missing_ok=True)
    return destination / ENTRY


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web-dist", type=Path, default=PROJECT / "evidence/material-selection/web")
    parser.add_argument("--evidence", type=Path, default=PROJECT / "evidence/material-selection/native")
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--build-only", action="store_true")
    args = parser.parse_args(argv)
    html = build_fixture(args.web_dist) if args.build or args.build_only else args.web_dist / ENTRY
    if args.build_only:
        print(json.dumps(dict(status="fixture_built", html=str(html)), ensure_ascii=False))
        return 0
    if sys.platform != "darwin":
        parser.error("原生验收仅在 macOS 运行；其他环境可使用 --build-only。")
    if not html.is_file():
        parser.error("缺少已构建的隔离课件验收入口。")

    import webview
    from verify_knowledge_memory_wkwebview_macos import evaluated_true, wait_for_ready

    args.evidence.mkdir(parents=True, exist_ok=True)

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(Handler, directory=str(args.web_dist.resolve()))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    window = webview.create_window(
        "SJTU 课件跨目录选择隔离验收",
        f"http://127.0.0.1:{server.server_port}/{ENTRY}",
        width=1000,
        height=820,
    )
    result = dict(
        ok=False, native="WKWebView", data="3份内存合成课件、8门课程与6层长标题目录",
        production_business_calls=0, download_calls=0, cases=[], waits=[], screenshots=[],
    )

    def js(expression):
        return window.evaluate_js(expression)

    def wait(expression):
        return wait_for_ready(js, expression, timeout=20, history=result["waits"])

    def click(selector):
        assert evaluated_true(js(
            "(() => {const e=document.querySelector(" + json.dumps(selector)
            + ");if(!e||e.disabled)return false;e.click();return true})()"
        )), "控件不可操作：" + selector

    def button(text, selector="button"):
        assert evaluated_true(js(
            "(() => {const e=[...document.querySelectorAll(" + json.dumps(selector)
            + ")].find(e=>e.textContent.trim()===" + json.dumps(text)
            + ");if(!e||e.disabled)return false;e.click();return true})()"
        )), "未找到按钮：" + text

    def search(value):
        js("(() => {const e=document.querySelector('input[aria-label=\"搜索文件名\"]');"
           "Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,"
           + json.dumps(value) + ");e.dispatchEvent(new Event('input',{bubbles:true}));return true})()")

    def observe(name, count):
        wait("(" + METRICS + ").count===" + str(count))
        metrics = js(METRICS)
        result["cases"].append(dict(case=name, **metrics))
        (args.evidence / "checkpoint.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
        assert not metrics["errors"], metrics
        assert not any(metrics[key] for key in ("pageOverflow", "treeOverflow", "filesOverflow", "toolbarOverflow")), metrics
        return metrics

    def capture(name):
        from AppKit import NSBitmapImageRep, NSPNGFileType
        from PyObjCTools import AppHelper
        from webview.platforms.cocoa import BrowserView
        ready = threading.Event()
        target = args.evidence / (name + ".png")

        def snapshot():
            def done(image, error):
                if image is not None and error is None:
                    bitmap = NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
                    bitmap.representationUsingType_properties_(NSPNGFileType, {}).writeToFile_atomically_(str(target), True)
                ready.set()
            BrowserView.instances[window.uid].webview.takeSnapshotWithConfiguration_completionHandler_(None, done)

        AppHelper.callAfter(snapshot)
        if not ready.wait(15) or not target.is_file():
            raise RuntimeError("未取得原生课件截图")
        result["screenshots"].append(target.name)

    def run():
        try:
            wait("Boolean(window.previewTest)")
            for width in (1000, 760):
                for theme in ("light", "dark"):
                    label = f"{width}-{theme}"
                    window.resize(width, 820)
                    js("window.previewTest.showUI();true")
                    wait("!document.querySelector('.v2-materials-layout')")
                    js("document.documentElement.dataset.theme=" + json.dumps(theme) + ";window.previewTest.showMaterials();true")
                    wait("Boolean(document.querySelector('.v2-materials-layout'))")
                    button("2026-2027 Fall", ".v2-material-folder-row")
                    wait("document.querySelectorAll('.v2-material-folder-row').length===8")
                    button("中级宏观经济学", ".v2-material-folder-row")
                    wait("Boolean(document.querySelector('input[aria-label=\"选择资料 合成课件甲.pdf\"]'))")
                    click('input[aria-label="选择资料 合成课件甲.pdf"]')
                    observe(label + "-first-file", 1)
                    click(".v2-material-folder-selection > input")
                    observe(label + "-nested-folder", 2)
                    button("2026-2027 Fall", ".v2-file-breadcrumb button")
                    wait("document.querySelectorAll('.v2-material-folder-row').length===8")
                    button("市场调研分析", ".v2-material-folder-row")
                    wait("Boolean(document.querySelector('input[aria-label=\"选择资料 合成课件乙.pdf\"]'))")
                    click('input[aria-label="选择资料 合成课件乙.pdf"]')
                    observe(label + "-cross-course", 3)
                    search("合成课件乙")
                    wait("document.querySelectorAll('.v2-material-row').length===1")
                    assert observe(label + "-search-preserved", 3)["scopeChecked"]
                    click('input[aria-label="全选资料"]')
                    observe(label + "-search-deselect", 2)
                    button("全选全部文件夹")
                    observe(label + "-all-folders-under-search", 3)
                    search("")
                    button("2026-2027 Fall", ".v2-file-breadcrumb button")
                    wait("document.querySelectorAll('.v2-material-folder-row').length===8")
                    button("中级宏观经济学", ".v2-material-folder-row")
                    wait("Boolean(document.querySelector('input[aria-label=\"选择资料 合成课件甲.pdf\"]'))")
                    metrics = observe(label + "-return-preserved", 3)
                    assert metrics["scopeChecked"] and len(metrics["selected"]) == 2, metrics
                    capture(label + "-selected")
                    click('input[aria-label="全选资料"]')
                    observe(label + "-scope-deselect", 1)
            result["ok"] = True
        except Exception as error:
            result["error"] = str(error)
            try:
                result["final_dom"] = js(METRICS)
                capture("failure")
            except Exception as evidence_error:
                result["evidence_error"] = str(evidence_error)
        finally:
            (args.evidence / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
            window.destroy()

    try:
        webview.start(run, gui="cocoa", private_mode=True)
    finally:
        server.shutdown()
        server.server_close()
    print(json.dumps(dict(ok=result["ok"], cases=len(result["cases"]), error=result.get("error"), evidence=str(args.evidence)), ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
