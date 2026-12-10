import assert from "node:assert/strict";
import test from "node:test";
import vm from "node:vm";
import {getScrollShowcaseStyle} from "./product_gallery_scroll_style.mjs";

const css = getScrollShowcaseStyle();

test("纯白展示样式独立序列化，所有显式色值为黑白灰且无彩色渐变", () => {
  assert.equal(vm.runInNewContext(`(${getScrollShowcaseStyle.toString()})()`), css);
  assert.match(css, /--story-paper:\s*#fff;/);
  assert.doesNotMatch(css, /(?:radial|linear)-gradient\(|https?:|@import\b|url\(/);
  for (const [color] of css.matchAll(/#[\da-f]{3,8}\b/gi)) {
    const hex = color.slice(1);
    const rgb = hex.length < 5 ? [...hex.slice(0, 3)].map(value => value + value) : hex.match(/../g).slice(0, 3);
    assert.equal(new Set(rgb.map(value => value.toLowerCase())).size, 1, color);
  }
  assert.match(css, /\.story-texture\s*\{[^}]*filter:\s*grayscale\(1\)/);
});

test("应用比例与动态展开高度保持原本机基准，渐显不移动预览容器", () => {
  assert.match(css, /aspect-ratio:\s*1280\s*\/\s*792/);
  assert.match(css, /\.story-live #root\s*\{[^}]*height:\s*792px/);
  assert.match(css, /\.story-live \.gallery-stage, \.story-live \.gallery-extent, \.story-live \.gallery-viewport, \.story-live iframe\.gallery-frame\s*\{\s*height:\s*792px !important/);
  assert.match(css, /height:\s*var\(--story-height, 792px\) !important/);
  for (const [, selector, declarations] of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    if (/\.story-(?:inner|preview|demobox)/.test(selector)) assert.doesNotMatch(declarations, /(?:transform|translate|scale)\s*:/, selector);
  }
});

test("更多流程和目录仍为浮层，窄窗限制宽度并保留减少动态效果", () => {
  const shell = css.match(/\.story-shell\s*\{([^}]*)\}/)?.[1];
  assert.ok(shell);
  assert.doesNotMatch(shell, /isolation:\s*isolate|transform:|opacity:/);
  assert.match(css, /\.story-flow-content\s*\{[^}]*position:\s*absolute;[^}]*overflow-y:\s*auto/);
  assert.match(css, /width:\s*min\(380px, calc\(100vw - 36px\)\)/);
  assert.match(css, /\.story-flow:not\(\[open\]\) > \.story-flow-content\s*\{ display:\s*none/);
  const reduced = css.slice(css.indexOf("@media (prefers-reduced-motion: reduce)"));
  assert.match(reduced, /animation:\s*none !important/);
  assert.match(reduced, /transition:\s*none !important/);
  assert.match(reduced, /opacity:\s*1; filter:\s*none/);
  assert.match(css, /@media \(max-width: 480px\)[\s\S]*?\.story-flow-content\s*\{ width:\s*100%; max-width:\s*100%/);
});

test("使用原生连续滚动，页面与页尾不会触发二次吸附推走窗口", () => {
  assert.doesNotMatch(css, /scroll-snap-(?:type|align|stop)\s*:/);
  assert.match(css, /\.story-footer\s*\{[^}]*scroll-margin-top:\s*72px;/);
});
