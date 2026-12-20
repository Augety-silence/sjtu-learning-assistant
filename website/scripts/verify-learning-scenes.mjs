#!/usr/bin/env node
/* 可重跑的模块交互验证；jsdom、模拟时钟和观察器不等同真实浏览器验收。
 * 运行：node website/scripts/verify-learning-scenes.mjs
 * 依赖使用 dashboard-web 现有安装；不安装新依赖，不读取真实账户。 */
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
const dom = new JSDOM(html, { url: 'https://example.test/site/', runScripts: 'outside-only' });
const w = dom.window;
let timerSequence = 0, hidden = false;
const timers = new Map(), animations = new Set(), mediaListeners = new Set(), intersections = [];
const passed = [];
function check(name, run) { run(); passed.push(name); }
w.setTimeout = (fn, milliseconds) => {
  const id = ++timerSequence; timers.set(id, { fn, milliseconds }); return id;
};
w.clearTimeout = id => timers.delete(id);
// jsdom 会为 hashchange 创建自己的 0ms 任务；轮播计时按实际 8000ms 分开检查。
const rotationTimers = () => [...timers].filter(([, timer]) => timer.milliseconds === 8000);
function fireRotation() {
  const [id, timer] = rotationTimers()[0]; timers.delete(id); timer.fn(); return timer.milliseconds;
}
Object.defineProperty(w.document, 'hidden', { configurable: true, get: () => hidden });
w.Element.prototype.getBoundingClientRect = () => ({ width: 400, height: 180, top: 100, bottom: 280, left: 10, right: 410 });
w.Element.prototype.animate = function () {
  const animation = { cancel() { animations.delete(animation); }, onfinish: null };
  animations.add(animation); return animation;
};
const media = { matches: false, addEventListener: (_, fn) => mediaListeners.add(fn), removeEventListener: (_, fn) => mediaListeners.delete(fn) };
w.matchMedia = () => media;
w.IntersectionObserver = class {
  constructor(callback) { this.callback = callback; this.targets = new Set(); intersections.push(this); }
  observe(element) { this.targets.add(element); }
  unobserve(element) { this.targets.delete(element); }
  disconnect() { this.targets.clear(); }
  emit(visible) {
    this.callback([...this.targets].map(target => ({ target, isIntersecting: visible, intersectionRatio: visible ? 1 : 0 })));
  }
};
function load() {
  w.eval(source);
  w.document.dispatchEvent(new w.Event('DOMContentLoaded'));
  w.__SJTU_LEARNING_SCENES__.mountAll();
  return w.__SJTU_LEARNING_SCENES__;
}
function host(key) { return w.document.querySelector(`[data-learning-scenes="${key}"]`); }
function state(key) { return w.__SJTU_LEARNING_SCENES__.snapshot().instances.find(item => item.key === key); }
function noDone(key) {
  const item = state(key);
  assert.equal(Object.hasOwn(item, 'done'), false);
  assert.equal(Object.hasOwn(item, 'completed'), false);
  assert.equal(host(key).querySelector('[data-status="complete"],[data-state="done"]'), null);
  assert.doesNotMatch(item.message, /已完成|创建成功|已提交/);
}
let api;
try {
  check('CSS解析和200px高度边界', () => {
    postcss.parse(css);
    assert.match(css, /max-height:\s*200px/);
    assert.doesNotMatch(css, /transition:\s*all/);
  });
  check('首次双位置挂载与不同默认场景', () => {
    api = load(); assert.equal(api.snapshot().mounted, 2);
    assert.equal(state('welcome').scene, 'prepare'); assert.equal(state('footer').scene, 'outcome');
    assert.equal(api.snapshot().scenes[3].title, '问卷试看');
    assert.match(host('footer').textContent, /历史回放/);
  });
  check('mountAll幂等与统一输入隔离属性', () => {
    api.mountAll(); api.mountAll();
    for (const key of ['welcome', 'footer']) {
      assert.equal(host(key).querySelectorAll('.learning-scenes').length, 1);
      assert.equal(host(key).firstElementChild.hasAttribute('data-sjtu-input-isolation'), true);
    }
    assert.equal(rotationTimers().length, 2);
  });
  check('8000ms自动切换', () => {
    assert.equal(fireRotation(), 8000); assert.equal(state('welcome').scene, 'reading');
  });
  check('hover暂停且移出恢复', () => {
    host('welcome').firstElementChild.dispatchEvent(new w.Event('pointerenter'));
    assert.equal(state('welcome').pausedBy.includes('hover'), true);
    assert.equal(rotationTimers().length, 1);
    host('welcome').firstElementChild.dispatchEvent(new w.Event('pointerleave'));
    assert.equal(rotationTimers().length, 2);
  });
  check('焦点暂停、方向键切tab且仅用户操作移焦点', () => {
    const tabs = [...host('welcome').querySelectorAll('[role="tab"]')];
    tabs[1].focus(); assert.equal(state('welcome').pausedBy.includes('focus'), true);
    tabs[1].dispatchEvent(new w.KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true, cancelable: true }));
    assert.equal(state('welcome').scene, 'assignment'); assert.equal(w.document.activeElement, tabs[2]);
  });
  const navigations = [];
  check('明确查看演示导航且不标任务完成', () => {
    w.__SJTU_SCROLL_SHOWCASE__ = { modules: [{ id: 'assignments' }, { id: 'calendar' }, { id: 'overview' }, { id: 'assistant' }], navigate: id => navigations.push(id) };
    host('welcome').querySelector('.ls-view').click();
    assert.equal(navigations.at(-1), 'assignments'); assert.match(state('welcome').message, /正在打开/); noDone('welcome');
  });
  check('手动步骤切换现有模块入口', () => {
    api.select('prepare', host('welcome')); host('welcome').querySelectorAll('.ls-step')[2].click();
    assert.equal(state('welcome').module, 'calendar'); host('welcome').querySelector('.ls-view').click();
    assert.equal(navigations.at(-1), 'calendar'); noDone('welcome');
  });
  check('未启动写hash与加载态、不假完成', () => {
    w.__SJTU_SCROLL_SHOWCASE__ = undefined;
    host('welcome').querySelector('.ls-view').click();
    assert.equal(w.location.hash, '#calendar'); assert.match(state('welcome').message, /加载/); noDone('welcome');
  });
  check('隐藏暂停并取消动效、显示后恢复', () => {
    w.document.activeElement.blur(); hidden = true; w.document.dispatchEvent(new w.Event('visibilitychange'));
    assert.equal(api.snapshot().timers, 0); assert.equal(animations.size, 0);
    hidden = false; w.document.dispatchEvent(new w.Event('visibilitychange')); assert.equal(api.snapshot().timers, 2);
  });
  check('离屏暂停、重新可见恢复', () => {
    intersections.at(-1).emit(false); assert.equal(api.snapshot().timers, 0);
    intersections.at(-1).emit(true); assert.equal(api.snapshot().timers, 2);
  });
  check('减少动态停止自动和动效、手动内容仍可操作', () => {
    media.matches = true; for (const fn of mediaListeners) fn();
    assert.equal(api.snapshot().timers, 0); assert.equal(animations.size, 0);
    assert.equal(host('welcome').querySelector('.ls-rotation').disabled, true);
    assert.equal(api.select('outcome', host('footer')), true);
    host('footer').querySelectorAll('.ls-step')[1].click();
    assert.match(host('footer').querySelector('.ls-detail').textContent, /历史流程回放.*并非实时/);
    host('footer').querySelectorAll('.ls-step')[2].click();
    assert.match(host('footer').querySelector('.ls-detail').textContent, /真实公开问卷.*22/);
    assert.equal(api.select('unknown'), false);
    media.matches = false; for (const fn of mediaListeners) fn();
  });
  check('用户暂停状态独立保存到位置key', () => {
    api.select('reading', host('welcome')); host('welcome').querySelectorAll('.ls-step')[2].click();
    host('welcome').querySelector('.ls-rotation').click();
    assert.equal(state('welcome').auto, false); assert.equal(state('footer').auto, true);
    assert.equal(w.__SJTU_LEARNING_SCENES_STATE__.slots.get('welcome').step, 2);
  });
  check('重复脚本加载保留选择且清理旧实例', () => {
    w.document.activeElement.blur(); api = load();
    assert.equal(state('welcome').scene, 'reading'); assert.equal(state('welcome').step, 2); assert.equal(state('welcome').auto, false);
    assert.equal(state('footer').scene, 'outcome'); assert.equal(state('footer').step, 2);
    assert.equal(host('welcome').querySelectorAll('.learning-scenes').length, 1);
    assert.equal(mediaListeners.size, 1); assert.equal(rotationTimers().length, 1);
    assert.equal(animations.size, 8);
  });
  check('cleanup移除DOM、模块timer/监听/动画/observer并保留轻量选择', () => {
    api.cleanup(); assert.equal(host('welcome').children.length, 0); assert.equal(host('footer').children.length, 0);
    assert.equal(rotationTimers().length, 0); assert.equal(mediaListeners.size, 0); assert.equal(animations.size, 0);
    assert.equal(intersections.at(-1).targets.size, 0);
    assert.equal(w.__SJTU_LEARNING_SCENES_STATE__.slots.get('welcome').auto, false);
  });
  check('document.open重建按attribute key保留场景/步骤/自动选择', () => {
    // 故意颠倒 DOM 顺序，确认使用 attribute key，而非位置索引误配状态。
    const rebuilt = '<!doctype html><footer class="story-footer" id="story-end"><div data-learning-scenes="footer"></div></footer>' +
      '<section id="welcome"><div data-learning-scenes="welcome"></div></section>';
    w.document.open(); w.document.write(rebuilt); w.document.close(); api = load();
    assert.equal(state('welcome').scene, 'reading'); assert.equal(state('welcome').step, 2); assert.equal(state('welcome').auto, false);
    assert.equal(state('footer').scene, 'outcome'); assert.equal(state('footer').step, 2); assert.equal(state('footer').auto, true);
    assert.equal(rotationTimers().length, 1);
  });
  check('BFCache暂停恢复不改变用户选择', () => {
    w.dispatchEvent(new w.PageTransitionEvent('pagehide', { persisted: true }));
    assert.equal(rotationTimers().length, 0); assert.equal(api.snapshot().suspended, true);
    w.dispatchEvent(new w.PageTransitionEvent('pageshow', { persisted: true }));
    assert.equal(api.snapshot().suspended, false); assert.equal(rotationTimers().length, 1); assert.equal(state('welcome').auto, false);
  });
  console.log(JSON.stringify({ status: 'passed', checkCount: passed.length, checks: passed,
    environment: 'jsdom、模拟时钟/IntersectionObserver/WAAPI，无浏览器或真实网络',
    limitations: ['不验证实际字体排版、高度与下载区溢出。', '不验证真实触控、GPU性能或账号功能完成。'],
    command: 'node website/scripts/verify-learning-scenes.mjs' }, null, 2));
} finally {
  w.__SJTU_LEARNING_SCENES__?.cleanup();
  assert.equal(rotationTimers().length, 0); assert.equal(mediaListeners.size, 0); assert.equal(animations.size, 0);
  dom.window.close();
}
