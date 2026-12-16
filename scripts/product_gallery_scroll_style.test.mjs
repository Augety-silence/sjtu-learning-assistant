import assert from "node:assert/strict";
import test from "node:test";
import vm from "node:vm";
import {getScrollShowcaseStyle} from "./product_gallery_scroll_style.mjs";

const css = getScrollShowcaseStyle();
const labStart = css.indexOf("体验室以内容和操作组织版面");
const storyCss = css.slice(0, labStart);
const labCss = css.slice(labStart);

test("旧纯白展示样式独立序列化，保留黑白灰兼容约束", () => {
  assert.equal(vm.runInNewContext(`(${getScrollShowcaseStyle.toString()})()`), css);
  assert.ok(labStart > 0, "缺少独立的体验室样式边界");
  assert.match(storyCss, /--story-paper:\s*#fff;/);
  assert.doesNotMatch(css, /(?:radial|linear)-gradient\(|https?:|@import\b|url\(/);
  for (const [color] of storyCss.matchAll(/#[\da-f]{3,8}\b/gi)) {
    const hex = color.slice(1);
    const rgb = hex.length < 5 ? [...hex.slice(0, 3)].map(value => value + value) : hex.match(/../g).slice(0, 3);
    assert.equal(new Set(rgb.map(value => value.toLowerCase())).size, 1, color);
  }
  assert.match(css, /\.story-texture\s*\{[^}]*filter:\s*grayscale\(1\)/);
});

test("体验室纯白中性灰，无渐变与彩色侧边条", () => {
  assert.match(labCss, /--lab-paper:\s*#fff;/);
  assert.match(labCss, /--lab-surface:\s*#fff;/);
  assert.match(labCss, /--lab-ink:\s*#222;/);
  for (const [color] of labCss.matchAll(/#[\da-f]{3,8}\b/gi)) {
    const hex = color.slice(1);
    const rgb = hex.length < 5 ? [...hex.slice(0, 3)].map(value => value + value) : hex.match(/../g).slice(0, 3);
    assert.equal(new Set(rgb.map(value => value.toLowerCase())).size, 1, color);
  }
  assert.doesNotMatch(labCss, /(?:radial|linear|conic)-gradient\(/);
  assert.doesNotMatch(labCss, /border-(?:left|right):\s*(?:[2-9]|\d{2,})px/);
  assert.match(labCss, /\.lab-stage\s*\{[^}]*background:\s*#fff/);
  assert.match(labCss, /html:has\(\.lab-shell\)\s*\{[^}]*scroll-snap-type:\s*none !important/);
});

test("体验室删除右栏与三栏限制，深灰外观和专注布局可选", () => {
  assert.match(labCss, /\.lab-shell\[data-theme="dark"\]\s*\{[^}]*--lab-paper:\s*#202020;[^}]*--lab-ink:\s*#f0f0f0/);
  assert.doesNotMatch(css, /lab-panel/);
  assert.match(labCss, /\.lab-body\s*\{[^}]*grid-template-columns:\s*204px minmax\(0,1fr\);[^}]*width:\s*100%/);
  assert.match(labCss, /\.lab-shell\[data-layout="focus"\] \.lab-sidebar\s*\{\s*display:\s*none/);
  assert.match(labCss, /\.lab-shell\[data-layout="focus"\] \.lab-body\s*\{[^}]*grid-template-columns:\s*minmax\(0,1fr\)/);
  assert.match(labCss, /\.lab-shell\[data-layout="focus"\] \.lab-main\s*\{[^}]*width:\s*100%/);
  assert.doesNotMatch(labCss, /[;{]\s*max-width:\s*\d+px|grid-template-columns:\s*\d+px minmax\(0,1fr\) \d+px/);
});

test("体验窗口按容器原尺寸显示，使用可用高度且不再等比缩放", () => {
  assert.match(labCss, /\.lab-stage\s*\{[^}]*width:\s*100%;[^}]*height:\s*var\(--lab-stage-height,calc\(100svh - var\(--lab-header\) - 212px\)\)/);
  assert.match(labCss, /\.lab-stage\s*\{[^}]*aspect-ratio:\s*auto/);
  assert.match(labCss, /\.lab-live #root,[\s\S]*iframe\.gallery-frame\s*\{[^}]*width:\s*100% !important;\s*height:\s*100% !important;[^}]*transform:\s*none !important/);
  assert.doesNotMatch(labCss, /transform:\s*scale\(|(?:width|height):\s*(?:1280|792)px/);
});

test("体验室900px目录可展开，600px操作保持自然单列", () => {
  const tablet = labCss.slice(labCss.indexOf("@media (max-width:900px)"), labCss.indexOf("@media (max-width:600px)"));
  const narrow = labCss.slice(labCss.indexOf("@media (max-width:600px)"), labCss.indexOf("@media (prefers-reduced-motion:reduce)"));
  assert.ok(tablet.length > 0 && narrow.length > 0);
  assert.match(tablet, /\.lab-sidebar\s*\{\s*display:\s*none/);
  assert.match(tablet, /\[data-sidebar="open"\] \.lab-sidebar\s*\{\s*display:\s*block/);
  assert.match(tablet, /\.lab-body\s*\{\s*display:\s*block/);
  assert.match(tablet, /\.lab-sidebar-toggle\s*\{\s*display:\s*inline-flex/);
  assert.match(narrow, /\.lab-sidebar \.lab-nav-group\s*\{\s*grid-template-columns:\s*repeat\(2,minmax\(0,1fr\)\)/);
  assert.match(narrow, /\.lab-stage-caption\s*\{\s*flex-direction:\s*column/);
  assert.doesNotMatch(narrow, /(?:height|min-width):\s*\d{3,}px/);
});

test("体验室可见焦点、选中与禁用状态以及减少动效完整", () => {
  assert.match(labCss, /\.lab-shell :focus-visible\s*\{\s*outline:\s*2px solid var\(--lab-focus\);\s*outline-offset:\s*3px/);
  assert.match(labCss, /\.lab-shell button:disabled\s*\{[^}]*cursor:\s*default/);
  assert.match(labCss, /\.lab-nav-item\[aria-current\]/);
  assert.match(labCss, /\.lab-mode-tabs button\[aria-selected="true"\]/);
  assert.match(labCss, /@media \(prefers-reduced-motion:reduce\)[\s\S]*animation:\s*none !important;\s*transition:\s*none !important/);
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

test("极窄宿主保留全部导航入口与36px按钮，并用紧凑品牌避免挤出",()=> {
 const narrow=css.slice(css.indexOf("@media (max-width: 360px)"),css.indexOf("@media (max-height: 560px)"));
 assert.ok(narrow.length>0,"缺少极窄宿主布局");
 assert.match(narrow,/\.story-header\s*\{[^}]*padding:\s*0 12px;[^}]*gap:\s*6px/);
 assert.match(narrow,/\.story-brand\s*\{[^}]*flex-direction:\s*column;[^}]*gap:\s*0/);
 assert.match(narrow,/\.story-menu > summary\s*\{[^}]*gap:\s*4px;[^}]*padding-left:\s*0/);
 assert.doesNotMatch(narrow,/display:\s*none|min-width:\s*(?:[0-2]\d|3[0-5])px/);
 assert.match(css,/\.story-shell button\s*\{[^}]*min-width:36px;[^}]*min-height:36px/);
});
