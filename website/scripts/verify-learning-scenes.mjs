#!/usr/bin/env node
/* 主要功能相册契约验证：独立DOM、模拟计时/观察器/WAAPI；不代表像素或真机验收。 */
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const require = createRequire(path.join(root, 'dashboard-web/package.json'));
const { JSDOM } = require('jsdom');
const postcss = require('postcss');
const source = fs.readFileSync(path.join(root, 'website/public/learning-scenes.js'), 'utf8');
const css = fs.readFileSync(path.join(root, 'website/public/learning-scenes.css'), 'utf8');
const html = '<!doctype html><section id="welcome"><div data-learning-scenes="welcome"></div></section>' +
  '<footer class="story-footer" id="story-end"><div data-learning-scenes="footer"></div></footer>';
const ids = ['prepare', 'reading', 'assignment', 'outcome', 'artwork', 'calendar', 'knowledge', 'messages', 'cloud', 'media', 'web', 'mcp', 'settings'];
const modules = { prepare: 'overview', reading: 'materials', assignment: 'assignments', outcome: 'assistant', artwork: 'assistant',
  calendar: 'calendar', knowledge: 'knowledge', messages: 'messages', cloud: 'cloud', media: 'media', web: 'web', mcp: 'mcp', settings: 'settings' };
const flush = async () => { await Promise.resolve(); await Promise.resolve(); };
function fixture({ noIntersection = false, reducedAtStart = false } = {}) {
  const dom = new JSDOM(html, { url: 'https://example.test/site/', runScripts: 'outside-only', pretendToBeVisual: true });
  const w = dom.window, d = w.document, timers = new Map(), animations = new Set(), motionCalls = [], intersections = [], mutations = new Set();
  const stylesheet = d.createElement('style'); stylesheet.textContent = css; d.head.append(stylesheet);
  let serial = 0, hidden = false, scrollCalls = 0, rafCalls = 0;
  w.setTimeout = (fn, ms) => { const id = ++serial; timers.set(id, { fn, ms }); return id; };
  w.clearTimeout = id => timers.delete(id);
  w.requestAnimationFrame = () => { rafCalls++; return ++serial; }; w.cancelAnimationFrame = () => {};
  w.scrollTo = () => { scrollCalls++; }; w.Element.prototype.scrollIntoView = () => { scrollCalls++; };
  Object.defineProperty(d, 'hidden', { configurable: true, get: () => hidden });
  w.Element.prototype.getBoundingClientRect = function () { return this._rect || { width: 400, height: 280, top: 100, bottom: 380, left: 10, right: 410 }; };
  w.Element.prototype.animate = function (frames, options) {
    const animation = { target: this, frames, options, cancelled: false, onfinish: null, oncancel: null,
      cancel() { this.cancelled = true; animations.delete(this); this.oncancel?.(); },
      finish() { animations.delete(this); this.onfinish?.(); } };
    animations.add(animation); motionCalls.push(animation); return animation;
  };
  const media = { matches: reducedAtStart, listeners: new Set(), addEventListener(_, fn) { this.listeners.add(fn); },
    removeEventListener(_, fn) { this.listeners.delete(fn); }, set(value) { this.matches = value; this.listeners.forEach(fn => fn({ matches: value })); } };
  w.matchMedia = () => media;
  const NativeMutation = w.MutationObserver;
  w.MutationObserver = class { constructor(fn) { this.native = new NativeMutation(fn); } observe(...args) { mutations.add(this); this.native.observe(...args); } disconnect() { mutations.delete(this); this.native.disconnect(); } };
  if (!noIntersection) w.IntersectionObserver = class {
    constructor(fn) { this.fn = fn; this.targets = new Set(); intersections.push(this); }
    observe(node) { this.targets.add(node); } unobserve(node) { this.targets.delete(node); } disconnect() { this.targets.clear(); }
    emit(value, target) { this.fn([...this.targets].filter(node => !target || node === target).map(node => ({ target: node, isIntersecting: value, intersectionRatio: value ? 1 : 0 }))); }
  };
  const host = key => d.querySelector(`[data-learning-scenes="${key}"]`);
  const state = key => w.__SJTU_LEARNING_SCENES__.snapshot().instances.find(item => item.key === key);
  const rotations = () => [...timers].filter(([, timer]) => timer.ms === 5000);
  function fireRotation() { const task = rotations()[0]; assert.ok(task, '应存在5000ms轮播计时'); const [id, timer] = task; timers.delete(id); timer.fn(); }
  function load() { w.eval(source); d.dispatchEvent(new w.Event('DOMContentLoaded')); w.__SJTU_LEARNING_SCENES__.mountAll(); return w.__SJTU_LEARNING_SCENES__; }
  const api = load();
  return { w, d, api, timers, animations, motionCalls, intersections, mutations, media, host, state, rotations, fireRotation, load,
    get scrollCalls() { return scrollCalls; }, get rafCalls() { return rafCalls; },
    hidden(value) { hidden = value; d.dispatchEvent(new w.Event('visibilitychange')); },
    close() { w.__SJTU_LEARNING_SCENES__?.cleanup(); assert.equal(rotations().length, 0); assert.equal(animations.size, 0); assert.equal(media.listeners.size, 0); dom.window.close(); } };
}
function region(f, key = 'welcome') { return f.host(key).querySelector('.learning-scenes'); }
function liveSlide(f, key = 'welcome') { return [...f.host(key).querySelectorAll('.ls-slide')].find(node => node.getAttribute('aria-hidden') !== 'true' && !node.hasAttribute('inert')); }
function dots(f, key = 'welcome') { return [...f.host(key).querySelectorAll('button.ls-dot')]; }
function noDone(f, key = 'welcome') {
  const item = f.state(key); assert.equal(Object.hasOwn(item, 'done'), false); assert.equal(Object.hasOwn(item, 'completed'), false);
  assert.equal(f.host(key).querySelector('[data-status="complete"],[data-state="done"]'), null); assert.doesNotMatch(item.message, /已完成|创建成功|已提交/);
}
function finishAll(f) { for (const animation of [...f.animations]) animation.finish(); }
function showcase(f) {
  const operations = [], selections = [], navigations = [], snapshot = f.api.snapshot();
  const entries = [...new Set(snapshot.scenes.map(scene => scene.module))].map(id => ({ id, scene: snapshot.scenes.find(scene => scene.module === id).demoScene,
    scenes: snapshot.scenes.filter(scene => scene.module === id).map(scene => scene.demoScene) }));
  const api = { modules: entries, select(module, scene, autoplay) { selections.push({ module, scene, autoplay }); operations.push('select'); return true; },
    navigate(module) { navigations.push(module); operations.push('navigate'); } };
  f.w.__SJTU_SCROLL_SHOWCASE__ = api; return { api, operations, selections, navigations };
}
const passed = [];
async function check(name, test, options) { const f = fixture(options); try { await test(f); passed.push(name); } finally { f.close(); } }
const style = postcss.parse(css);
assert.doesNotMatch(css, /\.ls-(?:tab|step|graphic)\b|transition:\s*all/);
assert.match(css, /font-size:\s*var\(--story-body-size,\s*16px\)/);
assert.match(css, /\.ls-preview\s*\{[^}]*height:/); assert.match(css, /prefers-reduced-motion/); assert.ok(style.nodes.length > 0);
assert.match(css, /height:\s*256px;\s*max-height:\s*256px/);
assert.match(css, /@media\s*\(max-width:\s*760px\)[\s\S]*height:\s*320px;\s*max-height:\s*320px/);
assert.match(css, /\.ls-preview\s*\{[^}]*overflow:\s*hidden/);
assert.match(css, /\.ls-slide\s*\{[^}]*flex:\s*0 0 100%/);
assert.match(css, /data-visual='paused'[^}]*animation-play-state:\s*paused/);
assert.match(css, /@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{\s*\.learning-scenes\s+\.ls-mini-bar\s*\{\s*animation:\s*none/);
passed.push('相册CSS解析、固定预览与正文基准字号、移除旧tab/步骤/图形');
await check('13张卡片覆盖12模块、前五ID顺序与首页末页默认保留', f => {
  const snapshot = f.api.snapshot(); assert.equal(snapshot.mounted, 2); assert.equal(snapshot.periodMilliseconds, 5000);
  assert.deepEqual(Array.from(snapshot.scenes, scene => scene.id), ids); assert.equal(new Set(snapshot.scenes.map(scene => scene.module)).size, 12);
  for (const scene of snapshot.scenes) { assert.equal(scene.module, modules[scene.id]); assert.ok(scene.title); assert.ok(scene.demoScene); }
  assert.equal(f.state('welcome').scene, 'prepare'); assert.equal(f.state('footer').scene, 'outcome');
  assert.equal(snapshot.scenes[3].demoScene, 'survey-story'); assert.equal(snapshot.scenes[4].demoScene, 'system-ai-artworks');
});
await check('相册region、输入隔离、静态正文与13个非数字圆点', f => {
  for (const key of ['welcome', 'footer']) {
    const item = region(f, key); assert.equal(item.getAttribute('role'), 'region'); assert.equal(item.hasAttribute('data-sjtu-input-isolation'), true);
    assert.equal(f.host(key).querySelectorAll('.ls-tab,.ls-step,.ls-graphic').length, 0); assert.equal(dots(f, key).length, 13);
    assert.equal(dots(f, key).filter(dot => dot.getAttribute('aria-current') === 'true').length, 1);
    for (const dot of dots(f, key)) { assert.doesNotMatch(dot.textContent.trim(), /^\d+$/); assert.ok(dot.getAttribute('aria-label')); }
    const slide = liveSlide(f, key); assert.ok(slide); assert.ok(slide.querySelector('.ls-preview-kind').textContent);
    assert.ok(slide.querySelector('.ls-preview-text').textContent); assert.ok(slide.querySelector('.ls-mini')); assert.equal(slide.style.opacity, '');
    assert.equal(f.state(key).step, 0); noDone(f, key);
  }
});
await check('mountAll幂等，不重复相册、计时或观察器', f => {
  f.api.mountAll(); f.api.mountAll(); assert.equal(f.api.snapshot().mounted, 2); assert.equal(f.rotations().length, 2);
  assert.equal(f.host('welcome').querySelectorAll('.learning-scenes').length, 1); assert.equal(f.host('footer').querySelectorAll('.learning-scenes').length, 1);
  assert.equal(f.media.listeners.size, 1); assert.equal(f.intersections.at(-1).targets.size, 2);
});
await check('5000ms自动翻片、末张循环回首张且无循环RAF', f => {
  f.fireRotation(); assert.equal(f.state('welcome').scene, 'reading'); assert.equal(f.state('footer').scene, 'outcome'); assert.equal(f.rafCalls, 0);
  f.api.select('settings', f.host('welcome')); finishAll(f);
  for (let count = 0; count < 2 && f.state('welcome').scene === 'settings'; count++) f.fireRotation();
  assert.equal(f.state('welcome').scene, 'prepare'); assert.equal(f.rotations().length, 2);
});
await check('全部圆点可选对应功能且当前标记唯一', f => {
  for (let index = 0; index < ids.length; index++) {
    dots(f)[index].click(); assert.equal(f.state('welcome').scene, ids[index]); assert.equal(f.state('welcome').step, 0);
    assert.equal(dots(f).filter(dot => dot.getAttribute('aria-current') === 'true').length, 1); assert.equal(dots(f)[index].getAttribute('aria-current'), 'true'); noDone(f);
  }
});
await check('前后箭头独立导航且循环，不抢焦点或滚动', f => {
  const arrows = [...f.host('welcome').querySelectorAll('.ls-arrow')]; assert.equal(arrows.length, 2);
  arrows[1].focus(); const focus = f.d.activeElement; arrows[1].click(); assert.equal(f.state('welcome').scene, 'reading'); assert.equal(f.d.activeElement, focus);
  arrows[0].click(); assert.equal(f.state('welcome').scene, 'prepare'); arrows[0].click(); assert.equal(f.state('welcome').scene, 'settings'); assert.equal(f.scrollCalls, 0);
});
await check('400ms轨道横滑方向相反，正文立即可读与副本隔离', f => {
  finishAll(f); const arrows = [...f.host('welcome').querySelectorAll('.ls-arrow')]; arrows[1].click();
  const forward = f.motionCalls.at(-1); assert.equal(forward.options.duration, 400); assert.equal(forward.options.fill, 'both');
  assert.equal(forward.target.classList.contains('ls-track'), true); assert.ok(forward.frames.some(frame => String(frame.transform).includes('translateX')));
  assert.equal(f.state('welcome').scene, 'reading'); assert.ok(liveSlide(f).textContent.trim());
  const copies = [...f.host('welcome').querySelectorAll('.ls-slide[aria-hidden="true"]')]; assert.ok(copies.length > 0);
  for (const copy of copies) assert.equal(copy.hasAttribute('inert'), true);
  const transform = forward.frames.map(frame => frame.transform).join(' '); forward.finish();
  assert.equal(forward.frames[0].transform, 'translateX(0)'); assert.equal(forward.frames.at(-1).transform, 'translateX(-100%)');
  assert.equal(f.host('welcome').querySelectorAll('.ls-slide').length, 1); assert.equal(f.state('welcome').animationCount, 0);
  assert.equal(forward.cancelled, true, '结束后主动取消填充效果，避免持久位移');
  arrows[0].click(); const backward = f.motionCalls.at(-1); assert.equal(backward.options.duration, 400);
  assert.equal(backward.frames[0].transform, 'translateX(-100%)'); assert.equal(backward.frames.at(-1).transform, 'translateX(0)');
  assert.notEqual(backward.frames.map(frame => frame.transform).join(' '), transform); backward.finish(); assert.equal(f.host('welcome').querySelectorAll('.ls-slide').length, 1);
});
await check('横滑继承短块相位并同步400ms起伏，结束及中断清状态', f => {
  const waves = new WeakMap();
  f.w.Element.prototype.getAnimations = function () {
    if (!this.classList.contains('ls-byte')) return [];
    if (!waves.has(this)) waves.set(this, { animationName: 'ls-byte-hop', currentTime: 0 });
    return [waves.get(this)];
  };
  liveSlide(f).querySelectorAll('.ls-byte').forEach(byte => { byte.getAnimations()[0].currentTime = 875; });
  f.api.select('reading', f.host('welcome'));
  assert.equal(region(f).dataset.transition, 'sliding');
  for (const byte of liveSlide(f).querySelectorAll('.ls-byte')) assert.equal(byte.getAnimations()[0].currentTime, 875);
  assert.match(css, /data-transition='sliding'[^}]*ls-card-beat 400ms/);
  assert.equal(f.motionCalls.at(-1).options.duration, 400);
  finishAll(f); assert.equal(region(f).dataset.transition, undefined);
  f.api.select('artwork', f.host('welcome')); f.hidden(true);
  assert.equal(region(f).dataset.transition, undefined); assert.equal(f.animations.size, 0);
  f.hidden(false); f.media.set(true); f.api.select('settings', f.host('welcome'));
  assert.equal(region(f).dataset.transition, undefined); assert.equal(f.animations.size, 0);
});
await check('旧取消回调迟到不清除新横滑与律动状态', f => {
  f.api.select('reading', f.host('welcome')); const old = f.motionCalls.at(-1), lateCancel = old.oncancel;
  f.api.select('artwork', f.host('welcome')); const current = f.motionCalls.at(-1);
  lateCancel(); assert.equal(region(f).dataset.transition, 'sliding'); assert.equal(f.state('welcome').animationCount, 1);
  assert.equal(current.cancelled, false); assert.equal(f.host('welcome').querySelectorAll('.ls-slide').length, 2);
  finishAll(f); assert.equal(region(f).dataset.transition, undefined); assert.equal(f.host('welcome').querySelectorAll('.ls-slide').length, 1);
});
await check('快速连续翻片每位置至多一个WAAPI，打断清理旧副本', f => {
  for (let index = 1; index <= 30; index++) { f.api.select(ids[index % ids.length], f.host('welcome')); assert.ok(f.state('welcome').animationCount <= 1); assert.ok(f.host('welcome').querySelectorAll('.ls-slide').length <= 2); assert.equal(region(f).dataset.transition, 'sliding'); }
  assert.equal(f.motionCalls.slice(0, -1).every(animation => animation.cancelled), true); finishAll(f);
  assert.equal(f.host('welcome').querySelectorAll('.ls-slide').length, 1); assert.equal(f.animations.size, 0); assert.equal(region(f).dataset.transition, undefined);
});
await check('重复选择同卡无多余动画，未知ID不改状态', f => {
  finishAll(f); const before = f.motionCalls.length; assert.equal(f.api.select('prepare', f.host('welcome')), true); assert.equal(f.motionCalls.length, before);
  assert.equal(f.api.select('missing', f.host('welcome')), false); assert.equal(f.state('welcome').scene, 'prepare'); assert.equal(f.api.select(-1, f.host('welcome')), false);
});
await check('控制区hover与键盘焦点不阻止自动轮播', f => {
  const controls = f.host('welcome').querySelector('.ls-controls'); controls.dispatchEvent(new f.w.Event('pointerenter')); dots(f)[0].focus();
  assert.equal(f.state('welcome').pausedBy.length, 0); assert.equal(f.state('welcome').visualPausedBy.length, 0); assert.equal(f.rotations().length, 2);
  f.fireRotation(); assert.equal(f.state('welcome').scene, 'reading'); assert.equal(f.d.activeElement, dots(f)[0]);
  controls.dispatchEvent(new f.w.Event('pointerleave')); dots(f)[0].blur(); assert.equal(f.rotations().length, 2);
});
await check('画面hover不暂停自动翻片，静态指针不造成停滞', f => {
  f.host('welcome').querySelector('.ls-preview').dispatchEvent(new f.w.Event('pointerenter')); assert.equal(f.state('welcome').pausedBy.includes('hover'), false);
  assert.equal(f.rotations().length, 2); f.fireRotation(); assert.equal(f.state('welcome').scene, 'reading');
});
await check('首末相册无暂停或自动按钮，直接操作后继续轮播', f => {
  for (const key of ['welcome', 'footer']) {
    assert.equal(f.host(key).querySelector('.ls-rotation'), null);
    assert.equal([...f.host(key).querySelectorAll('button')].some(button => /暂停|自动/.test(button.textContent + button.getAttribute('aria-label'))), false);
    assert.equal(f.state(key).auto, true);
  }
  dots(f)[4].click(); finishAll(f); assert.equal(f.rotations().length, 2);
  for (let count = 0; count < 2 && f.state('welcome').scene === 'artwork'; count++) f.fireRotation();
  assert.equal(f.state('welcome').scene, 'calendar'); assert.equal(f.state('welcome').auto, true);
});
await check('后台隐藏取消横滑、清副本并停止视觉，恢复不补播', f => {
  f.api.select('artwork', f.host('welcome')); f.hidden(true); assert.equal(f.animations.size, 0); assert.equal(f.rotations().length, 0);
  assert.equal(f.host('welcome').querySelectorAll('.ls-slide').length, 1); assert.equal(f.state('welcome').visualPausedBy.includes('hidden'), true);
  const count = f.motionCalls.length; f.hidden(false); assert.equal(f.rotations().length, 2); assert.equal(f.motionCalls.length, count);
});
await check('离屏取消横滑和计时、返回后不补播', f => {
  f.api.select('artwork', f.host('welcome')); f.intersections.at(-1).emit(false); assert.equal(f.animations.size, 0); assert.equal(f.rotations().length, 0);
  assert.equal(f.state('welcome').visualPausedBy.includes('offscreen'), true); const count = f.motionCalls.length;
  f.intersections.at(-1).emit(true); assert.equal(f.rotations().length, 2); assert.equal(f.motionCalls.length, count);
});
await check('减少动态停止视觉与自动，手动仍可读全部功能', f => {
  f.api.select('artwork', f.host('welcome')); f.media.set(true); assert.equal(f.animations.size, 0); assert.equal(f.rotations().length, 0);
  assert.equal(f.state('welcome').visualPausedBy.includes('reduced-motion'), true); const count = f.motionCalls.length;
  for (const id of ids) { f.api.select(id, f.host('welcome')); assert.equal(f.state('welcome').scene, id); assert.ok(liveSlide(f).textContent.trim()); }
  assert.equal(f.motionCalls.length, count); f.media.set(false); assert.equal(f.rotations().length, 2); assert.equal(f.motionCalls.length, count);
});
await check('初始减少动态没有入场动画，但正文与圆点仍可操作', f => {
  assert.equal(f.animations.size, 0); assert.equal(f.rotations().length, 0); dots(f)[12].click(); assert.equal(f.state('welcome').scene, 'settings');
  assert.ok(liveSlide(f).querySelector('.ls-mini')); assert.equal(f.animations.size, 0);
}, { reducedAtStart: true });
await check('hidden/inert/aria-hidden及CSS隐藏停止，恢复不补播', async f => {
  const container = f.host('welcome').parentElement;
  for (const attr of ['hidden', 'inert', 'aria-hidden']) {
    f.api.select('artwork', f.host('welcome')); container.setAttribute(attr, attr === 'aria-hidden' ? 'true' : ''); await flush();
    assert.equal(f.state('welcome').animationCount, 0); assert.equal(f.state('welcome').visualPausedBy.includes('hidden-container'), true); assert.equal(f.rotations().length, 1);
    container.removeAttribute(attr); await flush(); assert.equal(f.rotations().length, 2); assert.equal(f.state('welcome').animationCount, 0);
  }
  for (const [property, value] of [['display', 'none'], ['visibility', 'hidden'], ['opacity', '0']]) {
    container.style[property] = value; await flush(); assert.equal(f.rotations().length, 1); container.style[property] = ''; await flush(); assert.equal(f.rotations().length, 2);
  }
});
await check('隐藏回调前旧计时也不能误翻片', async f => {
  const [id, timer] = f.rotations()[0], container = f.host('welcome').parentElement; container.hidden = true; f.timers.delete(id); timer.fn();
  assert.equal(f.state('welcome').scene, 'prepare'); await flush(); container.hidden = false; await flush(); assert.equal(f.rotations().length, 2);
});
await check('13卡入口依次显式select再navigate，不宣称账户任务完成', f => {
  const spy = showcase(f); for (const id of ids) {
    f.api.select(id, f.host('welcome')); f.host('welcome').querySelector('.ls-view').click(); const item = f.state('welcome');
    assert.deepEqual(spy.selections.at(-1), { module: modules[id], scene: item.demoScene, autoplay: false }); assert.equal(spy.navigations.at(-1), modules[id]);
    assert.deepEqual(spy.operations.slice(-2), ['select', 'navigate']); assert.equal(item.message, ''); noDone(f);
  }
});
await check('问卷与作品同模块不同场景，重复入口仍显式选择', f => {
  const spy = showcase(f); for (const id of ['outcome', 'artwork', 'outcome', 'outcome']) {
    f.api.select(id, f.host('welcome')); f.host('welcome').querySelector('.ls-view').click(); assert.equal(spy.selections.at(-1).scene, id === 'outcome' ? 'survey-story' : 'system-ai-artworks');
  } assert.equal(spy.selections.length, 4); assert.equal(spy.navigations.length, 4);
});
await check('select失败或异常不navigate，阻止shell重复导航', f => {
  const spy = showcase(f); let bubbles = 0; f.host('welcome').parentElement.addEventListener('click', () => bubbles++);
  for (const select of [() => false, () => { throw new Error('failure'); }]) {
    f.w.__SJTU_SCROLL_SHOWCASE__ = { ...spy.api, select }; f.host('welcome').querySelector('.ls-view').click();
    assert.equal(spy.navigations.length, 0); assert.equal(bubbles, 0); assert.match(f.state('welcome').message, /暂不可用/); noDone(f);
  }
});
await check('未ready保留最新module/scene pending与hash，成功后清除', f => {
  for (const id of ['outcome', 'artwork', 'calendar']) {
    f.api.select(id, f.host('welcome')); f.host('welcome').querySelector('.ls-view').click();
    assert.deepEqual({ ...f.w.__SJTU_PENDING_DEMO__ }, { module: modules[id], scene: f.state('welcome').demoScene });
    assert.equal(f.w.location.hash, '#' + modules[id]); assert.match(f.state('welcome').message, /加载/); noDone(f);
  } showcase(f); f.host('welcome').querySelector('.ls-view').click(); assert.equal(f.w.__SJTU_PENDING_DEMO__, undefined);
});
await check('重载保留sceneId并继续自动，清理旧实例和计时', f => {
  f.api.select('settings', f.host('welcome')); const old = f.api, next = f.load();
  assert.equal(old.snapshot().mounted, 0); assert.equal(next.snapshot().mounted, 2); assert.equal(f.state('welcome').scene, 'settings'); assert.equal(f.state('welcome').auto, true);
  assert.equal(f.state('welcome').step, 0); assert.equal(f.state('footer').scene, 'outcome'); assert.equal(f.state('footer').auto, true); assert.equal(f.media.listeners.size, 1);
  assert.equal(f.host('welcome').querySelectorAll('.learning-scenes').length, 1); assert.equal(f.rotations().length, 2);
});
await check('旧index和step兼容，sceneId优先且旧暂停状态恢复自动', f => {
  f.api.cleanup(); const slots = f.w.__SJTU_LEARNING_SCENES_STATE__.slots;
  slots.set('welcome', { sceneId: 'artwork', index: 3, step: 2, auto: false }); slots.set('footer', { index: 3, step: 1, auto: true }); f.load();
  assert.equal(f.state('welcome').scene, 'artwork'); assert.equal(f.state('welcome').step, 0); assert.equal(f.state('welcome').auto, true);
  assert.equal(f.state('footer').scene, 'outcome'); assert.equal(f.state('footer').step, 0); assert.equal(slots.get('welcome').sceneId, 'artwork'); assert.equal(slots.get('footer').sceneId, 'outcome'); assert.equal(slots.get('welcome').auto, true); assert.equal(f.rotations().length, 2);
});
await check('document.open颠倒位置仍按key恢复选卡并自动轮播', f => {
  f.api.select('mcp', f.host('welcome')); f.api.select('artwork', f.host('footer')); f.api.cleanup();
  f.d.open(); f.d.write('<!doctype html><footer class="story-footer"><div data-learning-scenes="footer"></div></footer><section><div data-learning-scenes="welcome"></div></section>'); f.d.close(); f.load();
  assert.equal(f.state('welcome').scene, 'mcp'); assert.equal(f.state('welcome').auto, true); assert.equal(f.state('footer').scene, 'artwork'); assert.equal(f.state('footer').auto, true); assert.equal(f.rotations().length, 2);
});
await check('BFCache挂起清横滑与计时，恢复保持选卡且不补播', f => {
  f.api.select('artwork', f.host('welcome')); f.w.dispatchEvent(new f.w.PageTransitionEvent('pagehide', { persisted: true }));
  assert.equal(f.animations.size, 0); assert.equal(f.rotations().length, 0); assert.equal(f.api.snapshot().suspended, true); assert.equal(f.state('welcome').visualPausedBy.includes('pagehide'), true);
  const count = f.motionCalls.length; f.w.dispatchEvent(new f.w.PageTransitionEvent('pageshow', { persisted: true }));
  assert.equal(f.api.snapshot().suspended, false); assert.equal(f.state('welcome').scene, 'artwork'); assert.equal(f.rotations().length, 2); assert.equal(f.motionCalls.length, count);
});
await check('动态删除和重建host释放观察/动画并按key恢复', async f => {
  f.api.select('calendar', f.host('welcome')); const host = f.host('welcome'); host.remove(); await flush();
  assert.equal(f.api.snapshot().mounted, 1); assert.equal(f.animations.size, 0); assert.equal(f.rotations().length, 1);
  f.d.getElementById('welcome').append(host); await flush(); assert.equal(f.api.snapshot().mounted, 2); assert.equal(f.state('welcome').scene, 'calendar'); assert.equal(host.querySelectorAll('.learning-scenes').length, 1);
});
await check('cleanup释放DOM/计时/动画/观察器/媒体，旧事件不复活', f => {
  f.api.select('artwork', f.host('welcome')); f.api.cleanup(); f.api.cleanup(); assert.equal(f.rotations().length, 0); assert.equal(f.animations.size, 0);
  assert.equal(f.host('welcome').children.length, 0); assert.equal(f.host('footer').children.length, 0); assert.equal(f.mutations.size, 0); assert.equal(f.media.listeners.size, 0);
  assert.equal(f.intersections.at(-1).targets.size, 0); f.w.dispatchEvent(new f.w.PageTransitionEvent('pageshow', { persisted: true })); assert.equal(f.api.snapshot().mounted, 0);
});
await check('无IntersectionObserver仍以几何离屏暂停', f => {
  region(f)._rect = { width: 400, height: 280, top: 1200, bottom: 1480, left: 10, right: 410 }; f.w.dispatchEvent(new f.w.Event('scroll'));
  assert.equal(f.state('welcome').visualPausedBy.includes('offscreen'), true); assert.equal(f.rotations().length, 1);
  delete region(f)._rect; f.w.dispatchEvent(new f.w.Event('scroll')); assert.equal(f.rotations().length, 2);
}, { noIntersection: true });
await check('13个圆点键盘左右循环和Home/End，正确聚焦并关联当前项', f => {
  const controls = dots(f); const press = (index, key) => controls[index].dispatchEvent(new f.w.KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
  controls[0].focus(); press(0, 'ArrowLeft'); assert.equal(f.state('welcome').scene, 'settings'); assert.equal(f.d.activeElement, controls[12]);
  press(12, 'ArrowRight'); assert.equal(f.state('welcome').scene, 'prepare'); assert.equal(f.d.activeElement, controls[0]);
  press(0, 'End'); assert.equal(f.state('welcome').scene, 'settings'); press(12, 'Home'); assert.equal(f.state('welcome').scene, 'prepare');
  assert.equal(controls.filter(dot => dot.tabIndex === 0).length, 1); assert.equal(controls[0].getAttribute('aria-current'), 'true');
});
await check('控制区hover和键盘焦点不打断横滑，小幅标记动画继续', f => {
  f.api.select('artwork', f.host('welcome')); const controls = f.host('welcome').querySelector('.ls-controls');
  controls.dispatchEvent(new f.w.Event('pointerenter')); dots(f)[4].focus(); assert.equal(f.state('welcome').animationCount, 1);
  assert.equal(region(f).dataset.rotation, 'playing'); assert.equal(region(f).dataset.visual, 'playing');
  assert.notEqual(f.w.getComputedStyle(liveSlide(f).querySelector('.ls-mini-bar')).animationPlayState, 'paused');
  controls.dispatchEvent(new f.w.Event('pointerleave')); dots(f)[4].blur(); assert.equal(f.rotations().length, 2);
});
await check('手动选片保留横滑和24个跳动短块，继续自动计时', f => {
  f.api.select('reading', f.host('welcome')); const before = f.motionCalls.length;
  f.api.select('settings', f.host('welcome')); assert.equal(f.motionCalls.length, before + 1);
  assert.equal(region(f).dataset.visual, 'playing'); assert.equal(region(f).dataset.rotation, 'playing');
  assert.equal(liveSlide(f).querySelectorAll('.ls-byte').length, 24);
  assert.notEqual(f.w.getComputedStyle(liveSlide(f).querySelector('.ls-byte')).animationPlayState, 'paused');
  assert.equal(f.state('welcome').scene, 'settings'); assert.equal(f.rotations().length, 2);
});
await check('全部卡片样例DOM可读、无旧图形或咖啡题冒充功能首页', f => {
  const fixtures = fs.readFileSync(path.join(root, 'dashboard-web/src/ui/product/fixtures.ts'), 'utf8');
  const knowledge = fs.readFileSync(path.join(root, 'dashboard-web/src/ui/product/knowledgePreview.ts'), 'utf8');
  const artwork = fs.readFileSync(path.join(root, 'dashboard-web/src/ui/product/galleryArtworkPreview.ts'), 'utf8');
  const survey = fs.readFileSync(path.join(root, 'website/public/survey-story.js'), 'utf8');
  const media = fs.readFileSync(path.join(root, 'dashboard-web/src/ui/product/galleryWorkflowPreview.ts'), 'utf8');
  const expected = { reading: '文本表示与分类.pdf', assignment: '实验报告：文本分类基线', artwork: '课程复习计划.docx',
    outcome: '22 题', knowledge: 'TF-IDF', media: '从问题到模型' };
  assert.ok(fixtures.includes('第 3 周 · 文本表示与分类.pdf')); assert.ok(fixtures.includes('实验报告：文本分类基线'));
  assert.ok(knowledge.includes('TF-IDF')); assert.ok(artwork.includes('"课程复习计划"')); assert.ok(artwork.includes('office ? ".docx" : ".md"'));
  assert.ok(survey.includes('22 道题目')); assert.ok(media.includes('从问题到模型'));
  for (const id of ids) {
    f.api.select(id, f.host('welcome')); const slide = liveSlide(f), mini = slide.querySelector('.ls-mini'); assert.ok(mini.textContent.trim());
    assert.equal(slide.querySelector('.ls-preview-kind').tagName, 'H3'); assert.equal(slide.querySelector('.ls-preview-text').tagName, 'P');
    assert.equal(mini.querySelectorAll('.ls-mini-row').length, 2); assert.ok(mini.getAttribute('aria-label'));
    if (expected[id]) assert.ok(mini.textContent.includes(expected[id])); assert.doesNotMatch(mini.textContent, /咖啡|生活费预算/);
    assert.equal(slide.querySelector('.ls-graphic,.ls-wire,.ls-signal'), null); assert.equal(slide.querySelectorAll('img,canvas,iframe').length, 0);
  }
});
await check('缺少WAAPI时直接切片仍可读，无过渡副本或多余计时', f => {
  delete f.w.Element.prototype.animate; const count = f.motionCalls.length;
  for (const id of ids) { f.api.select(id, f.host('welcome')); assert.equal(f.state('welcome').scene, id); assert.equal(f.host('welcome').querySelectorAll('.ls-slide').length, 1); }
  assert.equal(f.motionCalls.length, count); assert.equal(f.rotations().length, 2);
});
console.log(JSON.stringify({ status: 'passed', checkCount: passed.length, checks: passed,
  environment: 'jsdom独立DOM、真实MutationObserver、模拟5000ms计时/IntersectionObserver/WAAPI',
  limitations: ['不证明实际字体排版、横滑像素、Canvas/GPU或触控性能。', '不执行真实账户写入、网络问卷提交或文件下载。'],
  command: 'node website/scripts/verify-learning-scenes.mjs' }, null, 2));
