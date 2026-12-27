#!/usr/bin/env python3
"""本机无窗口 WebKit 样式回归：生产 CSS + 合成表单，不连接正常应用或登录存储。"""
from __future__ import annotations

import argparse
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
import time


def stylesheet(path: Path, root: Path, loaded: set[Path]) -> str:
    path = path.resolve()
    if not path.is_relative_to(root) or path.suffix != ".css":
        raise ValueError("样式必须来自当前仓库。")
    if path in loaded:
        return ""
    loaded.add(path)
    text = path.read_text(encoding="utf-8")
    def include(match):
        return stylesheet((path.parent / match.group(1)), root, loaded)
    return re.sub(r'@import\s+["\']([^"\']+)["\']\s*;', include, text)


def source_styles(root: Path) -> tuple[str, list[str]]:
    src = root / "src"
    loaded: set[Path] = set()
    parts = [
        stylesheet(src / "components/shuiyuan.css", root, loaded),
        stylesheet(src / "components/ai-browser.css", root, loaded),
        stylesheet(src / "v2/settings-preferences.css", root, loaded),
        stylesheet(src / "v2/content-search.css", root, loaded),
    ]
    entry = src / "productionStyles.ts"
    for name in re.findall(r'^import\s+["\']([^"\']+\.css)["\'];', entry.read_text(), re.M):
        parts.append(stylesheet((entry.parent / name), root, loaded))
    return "\n".join(parts), sorted(str(path.relative_to(root)) for path in loaded)


def built_styles(root: Path) -> tuple[str, list[str]]:
    dist = (root / "dist").resolve()
    class Links(HTMLParser):
        def __init__(self):
            super().__init__()
            self.styles = []
        def handle_starttag(self, tag, attrs):
            values = dict(attrs)
            if tag == "link" and "stylesheet" in values.get("rel", "").split():
                self.styles.append(values.get("href", ""))
    index = Links()
    index.feed((dist / "index.html").read_text(encoding="utf-8"))
    if not 1 <= len(index.styles) <= 16:
        raise ValueError("生产入口必须包含 1 到 16 个样式链接。")
    parts, paths = [], []
    for href in index.styles:
        if href.startswith("./"):
            href = href[2:]
        if href.startswith("/"):
            href = href[1:]
        path = (dist / href).resolve()
        if not path.is_relative_to(dist / "assets") or path.suffix != ".css":
            raise ValueError("生产样式必须来自同仓库 dist/assets。")
        parts.append(path.read_text(encoding="utf-8"))
        paths.append(str(path.relative_to(root)))
    return "\n".join(parts), paths


HTML = """
<div class="probe-area">
  <div class="ai-workspace"><section class="ai-browser-panel"><section class="shuiyuan-panel">
    <div id="community" class="shuiyuan-search-input"><svg width="14" height="14"></svg><input aria-label="合成社区检索"></div>
    <button class="shuiyuan-source"><svg id="source-arrow" class="lucide lucide-arrow-up-right" width="14" height="14"></svg></button>
  </section><form id="address" class="ai-browser-address"><svg></svg><input aria-label="合成地址"></form></section></div>
  <div class="extension-search-test"><label id="extension"><svg></svg><input aria-label="合成扩展检索"></label></div>
  <div id="task" class="ui2-task-search"><svg></svg><input aria-label="合成任务检索"></div>
  <div id="general" class="search-control"><svg></svg><input aria-label="合成通用检索"></div>
  <div id="materials" class="v2-search"><svg></svg><input aria-label="合成资料检索"></div>
  <div id="drive" class="drive-search"><svg></svg><input aria-label="合成云盘检索"></div>
  <div id="settings" class="v2-settings-search"><svg></svg><input aria-label="合成设置检索"></div>
  <div class="ai-sidebar"><label>合成独立字段<input id="sidebar-field" type="text"></label></div>
  <form><label>合成独立表单<input id="form-field" type="text"></label><textarea id="textarea-field"></textarea><select id="select-field"><option>合成选项</option></select></form>
  <div class="content-search-bar"><div id="content" class="content-search-field"><svg></svg><input aria-label="合成正文检索"></div></div>
  <label id="archive" class="archive-search"><svg></svg><input aria-label="合成归档检索"></label>
</div>
"""
PROBE = r"""
(() => {
  const cases = ["community", "address", "extension", "task", "general", "materials", "drive", "settings"];
  const result = { rows: [], failures: [], focus_mode: "equal_specificity_selector_simulation" };
  // A windowless WKWebView cannot become the focused OS view. Map only focus
  // pseudo classes to ordinary classes with the same CSS specificity.
  const focusSheet = document.createElement("style");
  focusSheet.textContent = document.querySelector("style").textContent
    .replace(/:focus-visible\b/g, ".probe-focus-visible")
    .replace(/:focus-within\b/g, ".probe-focus-within")
    .replace(/:focus\b/g, ".probe-focus");
  document.head.appendChild(focusSheet);
  const resolvedColor = (name) => {
    const sample = document.createElement("span");
    sample.style.color = "var(" + name + ")";
    document.body.appendChild(sample);
    const color = getComputedStyle(sample).color;
    sample.remove();
    return color;
  };
  const bg = resolvedColor("--v2-bg");
  const soft = resolvedColor("--v2-soft");
  const ink = resolvedColor("--v2-ink");
  const record = (name, actual, expected) => {
    if (actual !== expected) result.failures.push({ name, actual, expected });
  };
  for (const name of cases) {
    const shell = document.getElementById(name);
    const input = shell.querySelector("input");
    input.blur();
    const normal = getComputedStyle(input);
    const outer = getComputedStyle(shell);
    const beforeBorder = outer.borderTopColor;
    const beforeBg = outer.backgroundColor;
    const row = { name, inner_border: normal.borderTopWidth, inner_radius: normal.borderTopLeftRadius, inner_padding: normal.padding, outer_border: outer.borderTopWidth };
    record(name + ".inner_border", normal.borderTopWidth, "0px");
    record(name + ".inner_radius", normal.borderTopLeftRadius, "0px");
    record(name + ".inner_background", normal.backgroundColor, "rgba(0, 0, 0, 0)");
    if (name === "community" && document.documentElement.dataset.styleMode === "built") {
      record(name + ".inner_padding", normal.padding, "0px");
    }
    record(name + ".outer_border", outer.borderTopWidth, "1px");
    input.focus();
    const ancestors = [];
    for (let node = input.parentElement; node; node = node.parentElement) {
      node.classList.add("probe-focus-within");
      ancestors.push(node);
    }
    input.classList.add("probe-focus", "probe-focus-visible");
    const focused = getComputedStyle(input);
    const focusedOuter = getComputedStyle(shell);
    row.focused = input.matches(":focus");
    row.focus_within = shell.matches(":focus-within");
    row.inner_outline_style = focused.outlineStyle;
    row.outer_border_color = focusedOuter.borderTopColor;
    row.outer_background = focusedOuter.backgroundColor;
    row.outer_outline_style = focusedOuter.outlineStyle;
    row.focus_background = focused.backgroundColor;
    record(name + ".inner_outline_style", focused.outlineStyle, "none");
    record(name + ".outer_outline_style", focusedOuter.outlineStyle, "none");
    // 搜索框聚焦保持原样，不变背景色、不变边框色，仅显示输入光标。
    record(name + ".outer_border_color", focusedOuter.borderTopColor, beforeBorder);
    record(name + ".outer_background", focusedOuter.backgroundColor, beforeBg);
    record(name + ".focus_background", focused.backgroundColor, "rgba(0, 0, 0, 0)");
    result.rows.push(row);
    input.blur();
    input.classList.remove("probe-focus", "probe-focus-visible");
    ancestors.forEach((node) => node.classList.remove("probe-focus-within"));
  }
  result.standalone = [];
  for (const name of ["sidebar-field", "form-field", "textarea-field", "select-field"]) {
    const field = document.getElementById(name);
    const style = getComputedStyle(field);
    result.standalone.push({ name, border: style.borderTopWidth, radius: style.borderTopLeftRadius, padding: style.padding, background: style.backgroundColor });
    record(name + ".border", style.borderTopWidth, "1px");
    record(name + ".padding", style.padding, name === "select-field" ? "0px" : "8px 10px");
    record(name + ".background", style.backgroundColor, bg);
    record(name + ".radius", style.borderTopLeftRadius, name === "select-field" ? "5px" : "8px");
  }
  for (const name of ["content", "archive"]) {
    const field = document.getElementById(name).querySelector("input");
    record(name + ".single_field_border", getComputedStyle(field).borderTopWidth, "1px");
  }
  const arrow = getComputedStyle(document.getElementById("source-arrow"));
  result.source_arrow = { width: arrow.width, height: arrow.height };
  record("source_arrow.width", arrow.width, "14px");
  record("source_arrow.height", arrow.height, "14px");
  result.pass = result.failures.length === 0;
  return JSON.stringify(result);
})()
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--built", action="store_true", help="按同仓库 dist/index.html 的顺序读取生产构建 CSS")
    mode_group.add_argument("--compiled-css", type=Path, help="同仓库 dist/assets 的精确 CSS 文件")
    parser.add_argument("--report", type=Path, help="可选仓库外统计回执路径")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if Path.cwd().resolve() != root:
        parser.error("请从固定仓库的 dashboard-web 目录执行。")
    if sys.platform != "darwin":
        parser.error("此检查需要已有 macOS PyObjC/WebKit 环境，不下载依赖。")
    if args.built:
        styles, paths = built_styles(root)
        mode = "built"
    elif args.compiled_css:
        css = args.compiled_css.resolve()
        if not css.is_relative_to(root / "dist/assets") or css.suffix != ".css":
            parser.error("--compiled-css 必须是当前仓库 dist/assets 的精确文件。")
        styles = css.read_text()
        paths = [str(css.relative_to(root))]
        mode = "compiled"
    else:
        styles, paths = source_styles(root)
        mode = "source"
    if args.report and args.report.resolve().is_relative_to(root.parent):
        parser.error("统计回执必须保存在仓库外。")

    from AppKit import NSApplication
    from Foundation import NSDate, NSObject, NSRunLoop
    from WebKit import WKWebView, WKWebViewConfiguration, WKWebsiteDataStore

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(2)
    if any(window.isVisible() for window in app.windows()):
        raise RuntimeError("隔离样式检查不得创建可见窗口。")

    class Navigation(NSObject):
        def webView_didFinishNavigation_(self, _view, _navigation):
            self.ready = True
        def webView_didFailNavigation_withError_(self, _view, _navigation, _error):
            self.failed = True
        def webView_didFailProvisionalNavigation_withError_(self, _view, _navigation, _error):
            self.failed = True

    navigation = Navigation.alloc().init()
    navigation.ready = False
    navigation.failed = False
    configuration = WKWebViewConfiguration.alloc().init()
    configuration.setWebsiteDataStore_(WKWebsiteDataStore.nonPersistentDataStore())
    view = WKWebView.alloc().initWithFrame_configuration_(((0, 0), (1440, 1000)), configuration)
    view.setNavigationDelegate_(navigation)
    markup = '<!doctype html><html data-ui-release="2" data-style-mode="' + mode + '"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; script-src \'unsafe-inline\'"><style>' + styles.replace("</style", "<\\/style") + '</style></head><body>' + HTML + '</body></html>'
    view.loadHTMLString_baseURL_(markup, None)
    loop = NSRunLoop.currentRunLoop()
    deadline = time.monotonic() + 20
    while not navigation.ready and not navigation.failed and time.monotonic() < deadline:
        loop.runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.05))
    if not navigation.ready:
        raise RuntimeError("合成 WebKit 样式页面加载未完成。")
    response = {}
    def complete(value, error):
        response["done"] = True
        if error:
            response["error"] = True
        else:
            response["value"] = value
    view.evaluateJavaScript_completionHandler_(PROBE, complete)
    deadline = time.monotonic() + 10
    while not response.get("done") and time.monotonic() < deadline:
        loop.runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.05))
    if response.get("error") or "value" not in response:
        raise RuntimeError("合成 computed 样式检查未完成。")
    result = json.loads(response["value"])
    visible_count = sum(bool(window.isVisible()) for window in app.windows())
    if visible_count:
        raise RuntimeError("隔离样式检查不得显示窗口。")
    result.update(mode=mode, css_files=paths, non_persistent_store=True, visible_window_count=visible_count, total_window_count=len(app.windows()), normal_app_used=False, credentials_read=False)
    view.setNavigationDelegate_(None)
    view.stopLoading()
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
