#!/usr/bin/env node
/* 结果反馈契约验证：实际 DOM、事件、iframe 与可控观察器；不等同浏览器视觉验收。 */
import fs from 'node:fs';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const require = createRequire(new URL('../../dashboard-web/package.json', import.meta.url));
const { JSDOM } = require('jsdom');
const postcss = require('postcss');
const source = fs.readFileSync(new URL('../public/chapter-motion.js', import.meta.url), 'utf8');
const css = fs.readFileSync(new URL('../public/chapter-motion.css', import.meta.url), 'utf8');
const chapter = id => `<section id="${id}" class="story-page${id === 'overview' ? ' is-current' : ''}"><div class="story-inner"><div class="story-copy">内容</div><div class="story-demobox"><div class="story-preview"></div></div></div></section>`;
const overview = '<div class="workspace-scene" data-workspace-state="active"><div class="v2-summary" aria-label="学习概览">摘要</div><div class="v2-section"><h2>最近截止</h2></div><div class="v2-agenda-scroll" aria-label="今日日程，可上下滚动">日程</div></div>';
const survey = '<div class="ss-info" aria-label="问卷内容提要">提要</div><div class="ss-result">回放结果</div><div class="ss-survey-host">问卷</div>';
const rect = (left = 20, top = 100, width = 200, height = 120) => ({ left, top, width, height, right: left + width, bottom: top + height });
const flush = async () => { await Promise.resolve(); await Promise.resolve(); };
function fixture({ late = false, noIntersection = false } = {}) {
  const markup = `<main class="story-shell">${chapter('overview')}${chapter('assistant')}<div class="story-live"><iframe class="gallery-frame"></iframe></div></main>`;
  const dom = new JSDOM(`<!doctype html><html><body>${late ? '' : markup}</body></html>`, { url: 'https://example.test/site/', runScripts: 'outside-only', pretendToBeVisual: true });
  const w = dom.window, d = w.document, calls = [], running = new Set(), ios = [], resizes = [], mutations = new Set(), intervals = new Map();
  let hidden = false, revision = 0, activeId = 'overview', frame, serial = 0, rafCalls = 0, scrollCalls = 0;
  Object.defineProperty(d, 'hidden', { configurable: true, get: () => hidden });
  w.requestAnimationFrame = () => { rafCalls++; return 1; };
  w.scrollTo = () => { scrollCalls++; };
  w.setInterval = (fn, ms) => { const id = ++serial; intervals.set(id, { fn, ms }); return id; };
  w.clearInterval = id => intervals.delete(id);
  const media = query => ({ media: query, matches: false, listeners: new Set(), addEventListener(_, fn) { this.listeners.add(fn); }, removeEventListener(_, fn) { this.listeners.delete(fn); }, set(value) { this.matches = value; this.listeners.forEach(fn => fn()); } });
  const reduced = media('(prefers-reduced-motion: reduce)'), narrow = media('(max-width:760px)');
  w.matchMedia = query => query.includes('prefers-reduced-motion') ? reduced : narrow;
  const NativeMutation = w.MutationObserver;
  w.MutationObserver = class {
    constructor(fn) { this.native = new NativeMutation(fn); }
    observe(...args) { mutations.add(this); this.native.observe(...args); }
    disconnect() { mutations.delete(this); this.native.disconnect(); }
  };
  class Observer {
    constructor(fn, list) { this.fn = fn; this.targets = new Set(); list.push(this); }
    observe(target) { this.targets.add(target); }
    unobserve(target) { this.targets.delete(target); }
    disconnect() { this.targets.clear(); }
  }
  if (!noIntersection) w.IntersectionObserver = class extends Observer {
    constructor(fn) { super(fn, ios); }
    emit(value, target) { this.fn([...this.targets].filter(item => !target || item === target).map(item => ({ target: item, isIntersecting: value }))); }
  };
  w.ResizeObserver = class extends Observer { constructor(fn) { super(fn, resizes); } };
  function instrument(view) {
    view.Element.prototype.getBoundingClientRect = function () {
      if (this._rect) return this._rect;
      if (this.matches('.story-page')) return rect(0, 50, 1200, 600);
      if (this.matches('.story-copy')) return rect(50, 100, 300, 300);
      if (this.matches('.story-demobox,iframe,.story-live')) return rect(600, 100, 500, 400);
      return rect();
    };
    view.Element.prototype.animate = function (frames, options) {
      const animation = { target: this, frames, options, cancelled: false, onfinish: null, oncancel: null,
        cancel() { this.cancelled = true; running.delete(this); this.oncancel?.(); },
        finish() { running.delete(this); this.onfinish?.(); } };
      running.add(animation); calls.push(animation); return animation;
    };
    view.scrollTo = () => { scrollCalls++; };
  }
  instrument(w);
  function prepare() {
    frame = d.querySelector('iframe'); instrument(frame.contentWindow);
    frame.contentDocument.body.innerHTML = overview;
    d.querySelector('#assistant .story-preview').innerHTML = survey;
  }
  if (!late) prepare();
  w.__SJTU_SCROLL_SHOWCASE__ = { snapshot: () => ({ active: activeId }) };
  function load() { w.eval(source); return w.__SJTU_CHAPTER_MOTION__; }
  const api = load();
  return { w, d, api, calls, running, ios, resizes, mutations, intervals, reduced, narrow,
    get frame() { return frame; }, get rafCalls() { return rafCalls; }, get scrollCalls() { return scrollCalls; },
    emit(data = {}) { const detail = { module: 'overview', index: 0, ok: true, verified: true, invalidated: false, revision: ++revision, ...data }; w.dispatchEvent(new w.CustomEvent('sjtu:taskchange', { detail })); return detail; },
    hidden(value) { hidden = value; d.dispatchEvent(new w.Event('visibilitychange')); },
    activate(id) { activeId = id; d.querySelectorAll('.story-page').forEach(page => page.classList.toggle('is-current', page.id === id)); },
    appendShell() { d.body.innerHTML = markup; prepare(); for (const { fn } of [...intervals.values()]) fn(); },
    load, close() { w.__SJTU_CHAPTER_MOTION__.cleanup(); dom.window.close(); } };
}
const passed = [];
async function check(name, test, options) {
  const f = fixture(options);
  try { await test(f); passed.push(name); } finally { f.close(); }
}
postcss.parse(css);
assert.doesNotMatch(css, /chapter-window-arrive|\.story-demobox/);
assert.match(css, /max-width:760px\).*display:none/);
assert.match(css, /prefers-reduced-motion:reduce/);
passed.push('CSS解析、移除窗口淡入、移动端与减少动画规则');
await check('初始结果可见且切章不触发反馈', async f => {
  const target = f.frame.contentDocument.querySelector('.v2-summary');
  assert.equal(target.style.opacity, ''); assert.equal(target.style.visibility, '');
  assert.equal(f.calls.length, 0); assert.equal(f.api.snapshot().chapters, 2);
  f.activate('assistant'); await flush(); f.activate('overview'); await flush();
  assert.equal(f.calls.length, 0); assert.equal(f.rafCalls, 0);
});
await check('真实事件形状准确定位、180ms且无布局属性', f => {
  f.emit(); const animation = f.calls[0];
  assert.equal(animation.target, f.frame.contentDocument.querySelector('.v2-summary'));
  assert.equal(animation.options.duration, 180); assert.equal(animation.options.fill, 'none');
  assert.equal(f.api.snapshot().feedbackCount, 1); assert.equal(f.api.snapshot().activeAnimations, 1);
  for (const keyframe of animation.frames) assert.deepEqual(Object.keys(keyframe).filter(key => !key.startsWith('outline') && key !== 'offset'), []);
});
await check('重复和跨任务旧revision不播放、新revision可播放', f => {
  f.emit({ revision: 5 }); f.emit({ revision: 5 }); f.emit({ revision: 4, index: 1 });
  assert.equal(f.calls.length, 1); f.emit({ revision: 6, index: 1 });
  assert.equal(f.calls.length, 2); assert.equal(f.calls[0].cancelled, true);
  assert.equal(f.calls[1].target, f.frame.contentDocument.querySelector('.v2-section'));
});
await check('失败、未核验、失效和无效事件均不播放', f => {
  f.emit({ ok: false }); f.emit({ verified: false }); f.emit({ invalidated: true });
  f.emit({ ok: 'true' }); f.emit({ verified: 1 });
  for (const revision of [undefined, 0, -1, 1.5, Infinity, '9']) f.emit({ revision });
  for (const index of [-1, 3, 1.5, '0']) f.emit({ index });
  f.emit({ module: 'missing' }); f.w.dispatchEvent(new f.w.CustomEvent('sjtu:taskchange', { detail: null }));
  assert.equal(f.calls.length, 0);
});
await check('失败新revision打断同任务并阻止迟到旧成功', f => {
  f.emit({ revision: 1 }); f.emit({ revision: 2, ok: false }); f.emit({ revision: 1 });
  assert.equal(f.calls[0].cancelled, true); assert.equal(f.running.size, 0); assert.equal(f.calls.length, 1);
});
await check('无结果节点不回退到整窗口', f => {
  f.frame.contentDocument.body.replaceChildren(); f.emit(); assert.equal(f.calls.length, 0);
});
await check('隐藏结果及CSS隐藏祖先不播放', f => {
  const target = f.frame.contentDocument.querySelector('.v2-summary');
  target.hidden = true; f.emit(); target.hidden = false;
  target.parentElement.style.display = 'none'; f.emit(); assert.equal(f.calls.length, 0);
});
await check('结果离屏、iframe离屏与滚动容器裁剪不播放', f => {
  const target = f.frame.contentDocument.querySelector('.v2-summary');
  target._rect = rect(20, 1000); f.emit(); delete target._rect;
  f.frame._rect = rect(600, 1000, 500, 400); f.emit(); delete f.frame._rect;
  target.parentElement.style.overflow = 'auto'; target.parentElement._rect = rect(20, 400, 300, 200);
  f.emit(); assert.equal(f.calls.length, 0);
});
await check('非当前章节、snapshot不匹配与预览隐藏不播放', f => {
  f.activate('assistant'); f.emit(); f.activate('overview');
  f.w.__SJTU_SCROLL_SHOWCASE__ = { snapshot: () => ({ active: 'assistant' }) }; f.emit();
  f.w.__SJTU_SCROLL_SHOWCASE__ = { snapshot: () => ({ active: 'overview' }) };
  f.d.querySelector('.story-live').hidden = true; f.emit(); assert.equal(f.calls.length, 0);
});
await check('页面隐藏取消反馈且显示后不补播旧revision', f => {
  f.emit({ revision: 1 }); f.hidden(true); f.emit({ revision: 2 });
  assert.equal(f.running.size, 0); f.hidden(false); f.emit({ revision: 2 });
  assert.equal(f.calls.length, 1); f.emit({ revision: 3 }); assert.equal(f.calls.length, 2);
});
await check('observer离屏取消且不补播；重新可见可接受新核验', f => {
  f.emit({ revision: 1 }); f.ios[0].emit(false); f.emit({ revision: 2 });
  assert.equal(f.running.size, 0); f.ios[0].emit(true); f.emit({ revision: 2 });
  assert.equal(f.calls.length, 1); f.emit({ revision: 3 }); assert.equal(f.calls.length, 2);
});
await check('减少动画取消且不补播旧revision', f => {
  f.emit({ revision: 1 }); f.reduced.set(true); f.emit({ revision: 2 });
  assert.equal(f.running.size, 0); f.reduced.set(false); f.emit({ revision: 2 });
  assert.equal(f.calls.length, 1); f.emit({ revision: 3 }); assert.equal(f.calls.length, 2);
});
await check('快速核验全局最多一个反馈且正常结束清理', f => {
  for (let i = 0; i < 12; i++) { f.emit({ index: i % 3 }); assert.equal(f.running.size, 1); }
  assert.equal(f.calls.slice(0, -1).every(item => item.cancelled), true);
  f.calls.at(-1).finish(); assert.equal(f.api.snapshot().activeAnimations, 0); assert.equal(f.mutations.size, 1);
});
await check('焦点、滚动和持久style不受反馈影响', f => {
  const button = f.frame.contentDocument.createElement('button'); f.frame.contentDocument.body.append(button); button.focus();
  const initialStyle = f.frame.contentDocument.querySelector('.v2-summary').getAttribute('style');
  f.emit(); assert.equal(f.frame.contentDocument.activeElement, button); assert.equal(f.scrollCalls, 0);
  f.calls[0].finish(); assert.equal(f.frame.contentDocument.querySelector('.v2-summary').getAttribute('style'), initialStyle);
});
await check('当前焦点结果不覆盖焦点轮廓', f => {
  const target = f.frame.contentDocument.querySelector('.v2-summary'); target.tabIndex = 0; target.focus();
  f.emit(); assert.equal(f.calls.length, 0); assert.equal(f.frame.contentDocument.activeElement, target);
});
await check('反馈中用户聚焦目标时取消、不抢焦点', f => {
  const target = f.frame.contentDocument.querySelector('.v2-summary'); target.tabIndex = 0;
  f.emit(); assert.equal(f.running.size, 1); target.focus();
  assert.equal(f.running.size, 0); assert.equal(f.frame.contentDocument.activeElement, target);
});
await check('iframe结果隐藏或移除立即取消且清理短期观察器', async f => {
  f.emit(); f.calls[0].target.hidden = true; await flush(); assert.equal(f.running.size, 0);
  f.calls[0].target.hidden = false; f.emit(); f.calls.at(-1).target.remove(); await flush();
  assert.equal(f.running.size, 0); assert.equal(f.mutations.size, 1);
});
await check('iframe内滚动使结果离屏时取消', f => {
  f.emit(); f.calls[0].target._rect = rect(20, -300);
  f.frame.contentDocument.dispatchEvent(new f.w.Event('scroll')); assert.equal(f.running.size, 0);
});
await check('移动端双线不画、桌面宽度不超过110px', f => {
  const svg = f.d.querySelector('#overview .story-connections');
  assert.equal(svg.querySelectorAll('path').length, 2); assert.equal(svg.style.visibility, 'visible');
  for (const line of svg.querySelectorAll('path')) {
    const numbers = line.getAttribute('d').match(/-?\d+(?:\.\d+)?/g).map(Number);
    assert.ok(numbers[6] - numbers[0] <= 110); assert.ok(numbers[6] > numbers[0]);
  }
  f.narrow.set(true); assert.equal(svg.style.visibility, 'hidden'); f.narrow.set(false); assert.equal(svg.style.visibility, 'visible');
});
await check('assistant直接定位章节问卷、不选iframe旧结果', f => {
  f.activate('assistant'); f.emit({ module: 'assistant', index: 2 });
  assert.equal(f.calls[0].target, f.d.querySelector('#assistant .ss-survey-host'));
});
const modules = [
  ['settings', '<div class="school-model-connection"><span role="status">连接结果</span></div><textarea aria-label="语音识别结果，可选择复制"></textarea><div class="configuration-grid">配置</div>', ['[role="status"]', 'textarea', '.configuration-grid']],
  ['calendar', '<div aria-label="演示连接结果">连接结果</div><div data-schedule-source="manual">手动日程</div><div aria-label="日程同步结果">同步结果</div>', ['[aria-label="演示连接结果"]', '[data-schedule-source="manual"]', '[aria-label="日程同步结果"]']],
  ['materials', '<div class="v2-material-row">文本表示</div><mark data-search-current="true">匹配正文</mark>', ['.v2-material-row', 'mark', 'mark']],
  ['knowledge', '<div class="v2-knowledge-file-row">知识文件</div><mark data-search-current="true">匹配正文</mark>', ['.v2-knowledge-file-row', 'mark', 'mark']],
  ['assignments', '<button>选择本地文件</button><button>准备提交本地文件</button><div class="submission-success" role="status">已核验结果</div>', ['button:first-child', 'button:nth-child(2)', '.submission-success']],
  ['messages', '<div class="mail-compose-dialog">草稿</div><div class="mail-compose-result">结果</div>', ['.mail-compose-dialog', '.mail-compose-dialog', '.mail-compose-result']],
  ['cloud', '<div class="drive-share-target">对象</div><div class="drive-share-body"><input readonly value="https://example.invalid/share/demo"></div><div class="drive-share-row">仿真分享</div>', ['.drive-share-target', 'input', '.drive-share-row']],
  ['media', '<div class="video-transcript-segment" aria-current="true">字幕</div><h3>从问题到模型</h3>', ['.video-transcript-segment', 'h3', '.video-transcript-segment']],
  ['web', '<aside aria-label="AI 辅助侧栏">辅助阅读</aside><div class="shuiyuan-panel">主题</div><div class="shuiyuan-title">标题</div>', ['aside', '.shuiyuan-panel', '.shuiyuan-title']],
  ['mcp', '<div class="extension-rows">配置</div><div aria-label="MCP 搜索结果">搜索</div>', ['.extension-rows', '[aria-label="MCP 搜索结果"]', '.extension-rows']]
];
for (const [module, markup, selectors] of modules) await check(`${module}三项实际核验选择器定位正确`, async f => {
  f.d.querySelector('.story-shell').insertAdjacentHTML('afterbegin', chapter(module)); await flush(); f.activate(module);
  f.frame.contentDocument.body.innerHTML = markup;
  for (let index = 0; index < 3; index++) {
    f.emit({ module, index }); assert.equal(f.calls.at(-1)?.target, f.frame.contentDocument.querySelector(selectors[index]));
    assert.equal(f.calls.length, index + 1); assert.equal(f.running.size, 1);
  }
});
await check('assistant作品按当前scene定位iframe卡片，忽略问卷旧结果', f => {
  f.activate('assistant');
  f.w.__SJTU_SCROLL_SHOWCASE__ = { snapshot: () => ({ active: 'assistant', scene: 'system-ai-artworks' }) };
  f.frame.contentDocument.body.innerHTML = '<div class="ai-file-change is-pending">课程复习计划.docx</div>';
  const card = f.frame.contentDocument.querySelector('.ai-file-change');
  f.emit({ module: 'assistant', index: 0 }); assert.equal(f.calls.at(-1)?.target, card);
  card.className = 'ai-file-change is-applied';
  for (const index of [1, 2]) { f.emit({ module: 'assistant', index }); assert.equal(f.calls.at(-1)?.target, card); }
  assert.equal(f.calls.length, 3); assert.equal(f.running.size, 1);
});
await check('BFCache暂停、恢复接受新事件且不补播', f => {
  f.emit({ revision: 1 }); const hide = new f.w.Event('pagehide'); Object.defineProperty(hide, 'persisted', { value: true });
  f.w.dispatchEvent(hide); f.emit({ revision: 2 }); assert.equal(f.running.size, 0); assert.equal(f.api.snapshot().suspended, true);
  const show = new f.w.Event('pageshow'); Object.defineProperty(show, 'persisted', { value: true }); f.w.dispatchEvent(show);
  f.emit({ revision: 2 }); assert.equal(f.calls.length, 1); f.emit({ revision: 3 }); assert.equal(f.calls.length, 2);
});
await check('重复脚本清理旧动画且不重复短线', f => {
  f.emit(); const old = f.api; const next = f.load();
  assert.equal(old.snapshot().ready, false); assert.equal(f.running.size, 0);
  assert.equal(f.d.querySelectorAll('.story-connections').length, 2); f.emit();
  assert.equal(next.snapshot().feedbackCount, 1); assert.equal(f.calls.length, 2);
});
await check('动态移除与重新添加章节注销并恢复观察', async f => {
  const page = f.d.getElementById('overview'); f.emit(); page.remove(); await flush();
  assert.equal(f.running.size, 0); assert.equal(f.api.snapshot().chapters, 1); assert.equal(f.ios[0].targets.has(page), false);
  f.d.querySelector('.story-shell').prepend(page); await flush(); assert.equal(f.api.snapshot().chapters, 2);
  assert.equal(page.querySelectorAll('.story-connections').length, 1); f.emit(); assert.equal(f.calls.length, 2);
});
await check('cleanup取消动画并释放所有观察、媒体事件和节点', f => {
  f.emit(); f.api.cleanup(); f.api.cleanup(); f.emit();
  assert.equal(f.running.size, 0); assert.equal(f.mutations.size, 0); assert.equal(f.d.querySelectorAll('.story-connections').length, 0);
  assert.equal(f.ios.every(item => item.targets.size === 0), true); assert.equal(f.resizes.every(item => item.targets.size === 0), true);
  assert.equal(f.reduced.listeners.size, 0); assert.equal(f.narrow.listeners.size, 0); assert.equal(f.calls.length, 1);
});
await check('无IntersectionObserver时使用几何可见性', f => {
  f.emit(); assert.equal(f.calls.length, 1); f.d.getElementById('overview')._rect = rect(0, 1000, 1200, 600);
  f.w.dispatchEvent(new f.w.Event('scroll')); f.emit(); assert.equal(f.running.size, 0); assert.equal(f.calls.length, 1);
}, { noIntersection: true });
await check('延迟shell挂载停止等待且不留下循环RAF', f => {
  assert.equal(f.api.snapshot().ready, false); assert.equal(f.intervals.size, 1); f.appendShell();
  assert.equal(f.api.snapshot().ready, true); assert.equal(f.intervals.size, 0); f.emit(); assert.equal(f.calls.length, 1); assert.equal(f.rafCalls, 0);
}, { late: true });
console.log(JSON.stringify({ environment: 'jsdom DOM事件、iframe及模拟WAAPI/观察器', browserUsed: false, passed: passed.length, checks: passed }, null, 2));
