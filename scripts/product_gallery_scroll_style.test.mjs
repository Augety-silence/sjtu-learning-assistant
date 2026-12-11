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

test("窗口等比渐显、目录浮层和减少动态效果保留",()=>{
 assert.match(css,/aspect-ratio:\s*1280\s*\/\s*792/);
 assert.match(css,/\.story-live #root\s*\{[^}]*height:\s*792px/);
 assert.match(css,/\.story-nav\s*\{[^}]*position:\s*absolute/);
 assert.match(css,/@media \(prefers-reduced-motion: reduce\)[\s\S]*animation:\s*none !important/);
 assert.match(css,/\.story-footer\s*\{[^}]*min-height:calc\(100svh - var\(--story-header\)\)/);
 assert.match(css,/@media \(max-height: 560px\)[\s\S]*scroll-snap-type:none/);
});

test("最新定位要求：单一页眉偏移、整屏定位与窗口高度约束",()=>{
 assert.match(css,/--story-header:\s*72px/);
 assert.match(css,/scroll-padding-top:\s*var\(--story-header\)/);
 assert.match(css,/scroll-snap-type:\s*y mandatory/);
 assert.match(css,/scroll-margin-top:\s*0/);
 assert.match(css,/max-width:\s*min\(900px, calc\(\(100svh/);
 assert.doesNotMatch(css,/story-controls|story-flow|story-progress|story-close/);
});
