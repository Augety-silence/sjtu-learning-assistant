import assert from "node:assert/strict";
import test from "node:test";
import vm from "node:vm";
import {getScrollShowcaseStyle} from "./product_gallery_scroll_style.mjs";

const css = getScrollShowcaseStyle();

test("样式工厂可独立序列化进单文件，离线不请求外部字体或资源", () => {
  const isolated = vm.runInNewContext(`(${getScrollShowcaseStyle.toString()})()`);
  assert.equal(isolated, css);
  assert.doesNotMatch(css, /https?:|@import\b|url\(/);
});

test("预览比例与五层应用高度保持同一基准，放大使用动态高度", () => {
  const ratio = css.match(/aspect-ratio:\s*(\d+)\s*\/\s*(\d+)/);
  assert.ok(ratio);
  assert.equal(Number(ratio[1]) / Number(ratio[2]), 1280 / 792);
  assert.match(css, /\.story-live #root\s*\{[^}]*height:\s*792px/);
  assert.match(css, /\.story-live \.gallery-stage, \.story-live \.gallery-extent, \.story-live \.gallery-viewport, \.story-live iframe\.gallery-frame\s*\{\s*height:\s*792px !important/);
  assert.match(css, /\.story-live\.is-expanded #root,[\s\S]*?height:\s*var\(--story-height, 792px\) !important/);
});

test("渐显保持预览几何稳定，避免父容器移动破坏缩放指针位置", () => {
  const blocks = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)];
  for (const [, selector, declarations] of blocks) {
    if (selector.includes(".story-inner") || selector.includes(".story-preview") || selector.includes(".story-demobox")) {
      assert.doesNotMatch(declarations, /(?:transform|translate|scale)\s*:/, selector);
    }
  }
  assert.match(css, /@keyframes story-window-reveal\s*\{ from \{ opacity: \.001; \} to \{ opacity: 1; \} \}/);
  assert.doesNotMatch(css, /transition:\s*all\b/);
  assert.doesNotMatch(css, /@keyframes[^}]+(?:top:|left:|width:|height:)/);
});

test("减少动态效果时标题与内容可见，纹理关闭且操作不等待动画", () => {
  const reduced = css.slice(css.indexOf("@media (prefers-reduced-motion: reduce)"));
  assert.match(reduced, /animation:\s*none !important/);
  assert.match(reduced, /transition:\s*none !important/);
  assert.match(reduced, /opacity:\s*1; filter:\s*none/);
  assert.match(reduced, /\.story-texture\s*\{ display:\s*none/);
  assert.match(css, /@media \(hover: hover\) and \(pointer: fine\)/);
  assert.match(css, /:focus-visible/);
  assert.match(css, /\.story-live\[hidden\]\s*\{ display:\s*none/);
});

test("移动布局折为单列，目录限制在视口内并保留可滚动记录", () => {
  assert.match(css, /width:\s*min\(370px, calc\(100vw - 36px\)\)/);
  assert.match(css, /@media \(max-width: 900px\)[\s\S]*?grid-template-columns:\s*minmax\(0, 1fr\)/);
  assert.match(css, /@media \(max-width: 480px\)[\s\S]*?font-size:\s*32px/);
  assert.match(css, /\.story-records ol\s*\{[^}]*overflow-y:\s*auto/);
  assert.match(css, /\.story-controls\s*\{[^}]*flex-wrap:\s*wrap/);
});

test("顶部目录与body预览共用层级，流程展开不占额外布局高度", () => {
  const shell = css.match(/\.story-shell\s*\{([^}]*)\}/)?.[1];
  assert.ok(shell);
  assert.doesNotMatch(shell, /isolation:\s*isolate|transform:|opacity:/);
  assert.match(css, /\.story-brand\s*\{[^}]*color:\s*var\(--story-ink\);[^}]*text-decoration:\s*none/);
  assert.match(css, /\.story-flow-content\s*\{[^}]*position:\s*absolute;[^}]*overflow-y:\s*auto/);
  assert.match(css, /\.story-flow:not\(\[open\]\) > \.story-flow-content\s*\{ display:\s*none/);
  assert.match(css, /\.story-flow > summary\s*\{[^}]*min-height:\s*40px/);
});
