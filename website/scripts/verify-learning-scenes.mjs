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
const fixtures = fs.readFileSync(path.join(root, 'dashboard-web/src/ui/product/fixtures.ts'), 'utf8');
const knowledge = fs.readFileSync(path.join(root, 'dashboard-web/src/ui/product/knowledgePreview.ts'), 'utf8');
const artwork = fs.readFileSync(path.join(root, 'dashboard-web/src/ui/product/galleryArtworkPreview.ts'), 'utf8');
const surveyData = fs.readFileSync(path.join(root, 'website/public/survey-data.js'), 'utf8');
const surveyStory = fs.readFileSync(path.join(root, 'website/public/survey-story.js'), 'utf8');
const html = '<!doctype html><section id="welcome"><div data-learning-scenes="welcome"></div></section>' +
  '<footer class="story-footer" id="story-end"><div data-learning-scenes="footer"></div></footer>';
const dom = new JSDOM(html, { url: 'https://example.test/site/', runScripts: 'outside-only' });
const w = dom.window;
let timerSequence = 0, hidden = false;
const timers = new Map(), animations = new Set(), motionCalls = [], mediaListeners = new Set(), intersections = [];
const passed = [];
function check(name, run) { run(); passed.push(name); }
async function checkAsync(name, run) { await run(); passed.push(name); }
const flush = async () => { await Promise.resolve(); await Promise.resolve(); };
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
w.Element.prototype.animate = function (frames, options) {
  const animation = { target: this, frames, options, cancel() { animations.delete(animation); this.oncancel?.(); },
    finish() { animations.delete(animation); this.onfinish?.(); }, onfinish: null, oncancel: null };
  motionCalls.push(animation);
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
  check('场景舞台固定空间、内容层级与暂停流线', () => {
    postcss.parse(css);
    assert.match(css, /height:\s*256px;\s*max-height:\s*256px/);
    assert.match(css, /grid-template-columns:\s*repeat\(5,\s*minmax\(0,\s*1fr\)\)/);
    assert.match(css, /@media \(max-width: 760px\)[\s\S]*\.ls-tab\s*\{\s*min-height:\s*52px;\s*padding-block:\s*2px/);
    assert.match(css, /\.ls-tab\s*\{[^}]*white-space:\s*normal;[^}]*overflow-wrap:\s*anywhere/);
    assert.match(css, /\.ls-controls\s*\{[^}]*flex-wrap:\s*wrap/);
    assert.match(css, /font-size:\s*var\(--story-body-size, 16px\)/);
    assert.match(css, /\.ls-preview-text\s*\{[^}]*font-size:\s*20px;[^}]*line-height:\s*28px/);
    assert.match(css, /\.ls-preview\s*\{[^}]*grid-template-columns:\s*104px minmax\(0, 1fr\)[^}]*height:\s*100px/);
    assert.match(css, /data-rotation='paused'[^}]*animation-play-state:\s*paused/);
    assert.match(css, /prefers-reduced-motion: reduce[\s\S]*ls-signal[^}]*animation:\s*none/);
    assert.match(css, /\.ls-preview-text\s*\{[^}]*overflow-wrap:\s*anywhere/);
    assert.doesNotMatch(css, /ls-merge|ls-clue|text-overflow|line-clamp/);
    assert.doesNotMatch(css, /transition:\s*all/);
  });
  check('首次双位置挂载与不同默认场景', () => {
    api = load(); assert.equal(api.snapshot().mounted, 2);
    assert.equal(state('welcome').scene, 'prepare'); assert.equal(state('footer').scene, 'outcome');
    assert.equal(api.snapshot().scenes[3].title, '问卷试看');
    assert.deepEqual(Array.from(api.snapshot().scenes, scene => scene.id), ['prepare', 'reading', 'assignment', 'outcome', 'artwork']);
    assert.equal(api.snapshot().scenes[4].title, 'AI 作品');
    assert.equal(api.snapshot().scenes[3].demoScene, 'survey-story');
    assert.equal(api.snapshot().scenes[4].demoScene, 'system-ai-artworks');
    assert.equal(host('welcome').querySelectorAll('[role="tab"]').length, 5);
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
  const navigations = [], selections = [], operations = [];
  const showcase = { modules: [{ id: 'assignments', scene: 'system-assignment-file' }, { id: 'calendar', scene: 'product-calendar-connect' }, { id: 'overview', scene: 'product-overview' }, { id: 'assistant', scene: 'survey-story', scenes: ['survey-story', 'system-ai-artworks'] }],
    select: (module, scene, autoplay) => { selections.push({ module, scene, autoplay }); operations.push('select'); return true; },
    navigate: id => { navigations.push(id); operations.push('navigate'); } };
  check('明确查看演示导航且不标任务完成', () => {
    w.__SJTU_SCROLL_SHOWCASE__ = showcase;
    host('welcome').querySelector('.ls-view').click();
    assert.equal(navigations.at(-1), 'assignments'); assert.equal(state('welcome').message, '', '成功打开不留下遮盖预览的旧加载提示'); noDone('welcome');
    assert.deepEqual(selections.at(-1), { module: 'assignments', scene: 'system-assignment-file', autoplay: false });
    assert.deepEqual(operations.slice(-2), ['select', 'navigate']);
  });
  check('手动步骤切换现有模块入口', () => {
    api.select('prepare', host('welcome')); host('welcome').querySelectorAll('.ls-step')[2].click();
    assert.equal(state('welcome').module, 'calendar'); host('welcome').querySelector('.ls-view').click();
    assert.equal(navigations.at(-1), 'calendar'); noDone('welcome');
    assert.equal(selections.at(-1).scene, 'product-calendar-connect');
  });
  check('AI作品三线索区分演示边界且显式选择同模块场景', () => {
    api.select('artwork', host('welcome'));
    assert.deepEqual([...host('welcome').querySelectorAll('.ls-step')].map(button => button.textContent), ['预览正文', '确认作品', '另存 Word']);
    assert.equal(state('welcome').demoScene, 'system-ai-artworks');
    assert.equal(host('welcome').querySelector('.ls-view').textContent, '查看作品');
    assert.match(host('welcome').querySelector('.ls-detail').textContent, /演示.*并非实时模型/);
    w.__SJTU_PENDING_DEMO__ = { module: 'assistant', scene: 'survey-story' };
    for (let step = 0; step < 3; step++) {
      host('welcome').querySelectorAll('.ls-step')[step].click(); host('welcome').querySelector('.ls-view').click();
      assert.deepEqual(selections.at(-1), { module: 'assistant', scene: 'system-ai-artworks', autoplay: false });
      assert.equal(navigations.at(-1), 'assistant'); assert.deepEqual(operations.slice(-2), ['select', 'navigate']); noDone('welcome');
    }
    assert.equal(w.__SJTU_PENDING_DEMO__, undefined);
    host('welcome').querySelectorAll('.ls-step')[1].click(); assert.match(host('welcome').querySelector('.ls-detail').textContent, /只保留演示状态.*不写入真实账户/);
    host('welcome').querySelectorAll('.ls-step')[2].click(); assert.match(host('welcome').querySelector('.ls-detail').textContent, /另存为 Word.*不调用实时模型或写入真实账户/);
    api.select('outcome', host('welcome')); host('welcome').querySelector('.ls-view').click();
    assert.equal(host('welcome').querySelector('.ls-view').textContent, '试看问卷');
    assert.deepEqual(selections.at(-1), { module: 'assistant', scene: 'survey-story', autoplay: false });
    const count = selections.length; host('welcome').querySelector('.ls-view').click();
    assert.equal(selections.length, count + 1, '同module/scene再次进入仍调用显式select');
  });
  check('场景选择失败不导航、不冒泡触发shell二次导航', () => {
    const count = navigations.length; let bubbled = 0;
    const bubble = () => { bubbled++; }; host('welcome').parentElement.addEventListener('click', bubble);
    w.__SJTU_SCROLL_SHOWCASE__ = { ...showcase, select: () => false };
    host('welcome').querySelector('.ls-view').click();
    assert.equal(navigations.length, count); assert.equal(bubbled, 0); assert.match(state('welcome').message, /暂不可用/); noDone('welcome');
    host('welcome').parentElement.removeEventListener('click', bubble); w.__SJTU_SCROLL_SHOWCASE__ = showcase;
  });
  check('预启动AI作品与问卷同module按scene保存最新pending', () => {
    w.__SJTU_SCROLL_SHOWCASE__ = undefined; api.select('artwork', host('welcome')); host('welcome').querySelector('.ls-view').click();
    assert.deepEqual({ ...w.__SJTU_PENDING_DEMO__ }, { module: 'assistant', scene: 'system-ai-artworks' });
    assert.equal(w.location.hash, '#assistant'); assert.match(state('welcome').message, /加载/); noDone('welcome');
    api.select('outcome', host('welcome')); host('welcome').querySelector('.ls-view').click();
    assert.deepEqual({ ...w.__SJTU_PENDING_DEMO__ }, { module: 'assistant', scene: 'survey-story' });
    w.__SJTU_SCROLL_SHOWCASE__ = showcase; host('welcome').querySelector('.ls-view').click(); assert.equal(w.__SJTU_PENDING_DEMO__, undefined);
  });
  check('未启动写hash与加载态、不假完成', () => {
    w.__SJTU_SCROLL_SHOWCASE__ = undefined;
    api.select('prepare', host('welcome')); host('welcome').querySelectorAll('.ls-step')[2].click();
    host('welcome').querySelector('.ls-view').click();
    assert.equal(w.location.hash, '#calendar'); assert.match(state('welcome').message, /加载/); noDone('welcome');
    assert.deepEqual({ ...w.__SJTU_PENDING_DEMO__ }, { module: 'calendar', scene: 'product-calendar-connect' });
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
    assert.equal(animations.size, 2);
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
  check('sceneId优先于冲突index且旧index3仍对应问卷试看', () => {
    api.cleanup();
    const slots = w.__SJTU_LEARNING_SCENES_STATE__.slots;
    slots.set('welcome', { sceneId: 'outcome', index: 4, step: 1, auto: false });
    slots.set('footer', { index: 3, step: 2, auto: true });
    api = load();
    assert.equal(state('welcome').scene, 'outcome'); assert.equal(state('welcome').step, 1); assert.equal(state('welcome').auto, false);
    assert.equal(state('footer').scene, 'outcome'); assert.equal(state('footer').step, 2);
    assert.equal(slots.get('footer').sceneId, 'outcome');
    api.cleanup(); slots.set('welcome', { sceneId: 'artwork', index: 3, step: 2, auto: false });
    slots.set('footer', { sceneId: 'removed', index: 99, auto: true }); api = load();
    assert.equal(state('welcome').scene, 'artwork'); assert.equal(state('welcome').demoScene, 'system-ai-artworks');
    assert.equal(state('welcome').step, 2); assert.equal(state('footer').scene, 'outcome');
  });
  check('第五场景自动循环回到准备、数字select保持前四项映射', () => {
    api.select('artwork', host('footer')); assert.equal(state('footer').scene, 'artwork');
    fireRotation(); assert.equal(state('footer').scene, 'prepare');
    assert.equal(api.select(3, host('welcome')), true); assert.equal(state('welcome').scene, 'outcome');
    assert.equal(api.select(4, host('welcome')), true); assert.equal(state('welcome').scene, 'artwork');
  });
  check('同场景重复选择取消旧线索反馈并重置首步骤', () => {
    api.select('reading', host('welcome')); host('welcome').querySelectorAll('.ls-step')[1].click();
    assert.equal(state('welcome').step, 1); assert.equal(state('welcome').animationCount, 1);
    api.select('reading', host('welcome')); assert.equal(state('welcome').step, 0); assert.equal(state('welcome').animationCount, 0);
  });
  check('快速切场景与线索每位置最多1个动画、后台不补播', () => {
    for (let index = 0; index < 20; index++) {
      api.select(index % 5, host('welcome')); assert.ok(state('welcome').animationCount <= 1);
      host('welcome').querySelectorAll('.ls-step')[index % 3].click(); assert.equal(state('welcome').animationCount, 1);
    }
    hidden = true; w.document.dispatchEvent(new w.Event('visibilitychange')); assert.equal(animations.size, 0);
    hidden = false; w.document.dispatchEvent(new w.Event('visibilitychange')); assert.equal(animations.size, 0);
  });
  await checkAsync('hidden/inert/aria-hidden及CSS隐藏立即暂停、恢复不补播', async () => {
    const container = host('footer').parentElement;
    for (const attribute of ['hidden', 'inert', 'aria-hidden']) {
      api.select('artwork', host('footer')); container.setAttribute(attribute, attribute === 'aria-hidden' ? 'true' : '');
      await flush(); assert.equal(state('footer').animationCount, 0); assert.equal(state('footer').visible, false);
      assert.equal(state('footer').pausedBy.includes('hidden-container'), true); assert.equal(rotationTimers().length, 0);
      api.select('reading', host('footer')); assert.equal(state('footer').animationCount, 0);
      container.removeAttribute(attribute); await flush(); assert.equal(state('footer').animationCount, 0);
      assert.equal(state('footer').visible, true); assert.equal(rotationTimers().length, 1);
    }
    for (const [property, value] of [['display', 'none'], ['visibility', 'hidden'], ['opacity', '0']]) {
      api.select('artwork', host('footer')); container.style[property] = value; await flush();
      assert.equal(state('footer').animationCount, 0); assert.equal(rotationTimers().length, 0);
      container.style[property] = ''; await flush(); assert.equal(rotationTimers().length, 1); assert.equal(state('footer').animationCount, 0);
    }
  });
  await checkAsync('隐藏后尚未触发观察回调的旧timer也不能自动换场景', async () => {
    const [id, timer] = rotationTimers()[0], container = host('footer').parentElement, previous = state('footer').scene;
    container.hidden = true; timers.delete(id); timer.fn(); assert.equal(state('footer').scene, previous);
    await flush(); container.hidden = false; await flush(); assert.equal(rotationTimers().length, 1);
  });
  check('第五标签键盘循环和Home/End保留正确焦点与关联', () => {
    const tabs = [...host('welcome').querySelectorAll('[role="tab"]')];
    const press = (index, key) => tabs[index].dispatchEvent(new w.KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
    tabs[4].focus(); press(4, 'ArrowRight'); assert.equal(state('welcome').scene, 'prepare'); assert.equal(w.document.activeElement, tabs[0]);
    press(0, 'ArrowLeft'); assert.equal(state('welcome').scene, 'artwork'); assert.equal(w.document.activeElement, tabs[4]);
    press(4, 'Home'); assert.equal(state('welcome').scene, 'prepare'); press(0, 'End'); assert.equal(state('welcome').scene, 'artwork');
    assert.equal(w.document.activeElement, tabs[4]); assert.equal(host('welcome').querySelector('[role="tabpanel"]').getAttribute('aria-labelledby'), tabs[4].id);
    assert.equal(tabs.filter(tab => tab.getAttribute('aria-selected') === 'true').length, 1); tabs[4].blur();
  });
  check('hover与焦点同时暂停，单独移出指针不能恢复轮播', () => {
    const region = host('footer').firstElementChild, tab = region.querySelector('[role="tab"]');
    region.dispatchEvent(new w.Event('pointerenter')); tab.focus(); assert.equal(rotationTimers().length, 0);
    region.dispatchEvent(new w.Event('pointerleave')); assert.equal(state('footer').pausedBy.includes('focus'), true); assert.equal(rotationTimers().length, 0);
    tab.blur(); assert.equal(rotationTimers().length, 1);
  });
  check('五场景内容条引用实际课程、讲义、公开问卷和Word示例', () => {
    assert.ok(fixtures.includes('"文本分析与大模型"')); assert.ok(fixtures.includes('"实验报告：文本分类基线"'));
    assert.ok(fixtures.includes('"第 3 周 · 文本表示与分类.pdf"')); assert.ok(fixtures.includes('"第 3–4 节"'));
    assert.ok(knowledge.includes('词袋模型将文本映射到词频向量')); assert.ok(knowledge.includes('逆文档频率'));
    assert.ok(artwork.includes('"课程复习计划"')); assert.ok(artwork.includes('office ? ".docx" : ".md"'));
    for (const word of ['知识整理', '练习复盘', '成果检查']) assert.ok(artwork.includes(word + '：'));
    assert.ok(surveyStory.includes('回放 30 秒问卷创建流程')); w.eval(surveyData);
    assert.equal(w.__SJTU_SURVEY_DATA__.question_count, 22); assert.equal(w.__SJTU_SURVEY_DATA__.questions.length, 22);
    const expected = {
      prepare: ['文本分析与大模型', '实验报告：文本分类基线', '文本表示与分类 · 第 3–4 节'],
      reading: ['第 3 周 · 文本表示与分类.pdf', '词袋模型将文本映射到词频向量', 'TF-IDF · 逆文档频率'],
      assignment: ['实验报告：文本分类基线', '仅使用已嵌入的本机资料', '演示提交已验证（隔离状态）'],
      outcome: ['从一份附件，到一份问卷', '30 秒问卷创建流程', '22 道题，可以直接试填'],
      artwork: ['课程复习计划.docx', '知识整理 / 练习复盘 / 成果检查', '课程复习计划.docx']
    };
    for (const [scene, texts] of Object.entries(expected)) {
      api.select(scene, host('welcome'));
      for (let index = 0; index < 3; index++) {
        host('welcome').querySelectorAll('.ls-step')[index].click();
        assert.equal(state('welcome').preview.text, texts[index]);
        assert.equal(host('welcome').querySelector('.ls-preview-text').textContent, texts[index]); noDone('welcome');
      }
    }
    assert.equal(host('welcome').querySelectorAll('.ls-merge,.ls-clue').length, 0);
    assert.equal(host('welcome').querySelectorAll('.ls-preview').length, 1);
  });
  check('附件预览只使用实际注入资源名称且安全显示文本', () => {
    const name = '第 3 周 · 文本表示与分类.pdf'; assert.ok(fixtures.includes(JSON.stringify(name)));
    w.__SJTU_LOCAL_RESOURCES__ = { resources: [{ name }] }; api.select('assignment', host('welcome'));
    host('welcome').querySelectorAll('.ls-step')[1].click(); assert.equal(state('welcome').preview.text, name);
    assert.equal(state('welcome').preview.kind, '附件示例'); assert.equal(state('welcome').preview.source, 'local-resource');
    w.__SJTU_LOCAL_RESOURCES__ = { resources: [{ name: '<img src=x onerror=alert(1)>.pdf' }] };
    host('welcome').querySelectorAll('.ls-step')[1].click(); assert.equal(host('welcome').querySelector('.ls-preview img'), null);
    assert.equal(state('welcome').preview.text, '<img src=x onerror=alert(1)>.pdf');
    delete w.__SJTU_LOCAL_RESOURCES__; host('welcome').querySelectorAll('.ls-step')[1].click();
    assert.equal(state('welcome').preview.text, '仅使用已嵌入的本机资料');
  });
  check('内容舞台360ms过渡、正常结束清理且不抢焦点或滚动', () => {
    let scrollCalls = 0; w.scrollTo = () => { scrollCalls++; }; w.Element.prototype.scrollIntoView = () => { scrollCalls++; };
    const tab = host('welcome').querySelector('[role="tab"]'); tab.focus(); const focus = w.document.activeElement;
    const count = motionCalls.length; api.select('artwork', host('welcome')); assert.equal(motionCalls.length, count + 1);
    const animation = motionCalls.at(-1); assert.equal(animation.target, host('welcome').querySelector('.ls-preview'));
    assert.equal(animation.options.duration, 360); assert.equal(animation.options.fill, 'none'); assert.equal(animation.frames.length, 2);
    assert.equal(w.document.activeElement, focus); assert.equal(scrollCalls, 0);
    assert.equal(animation.target.style.opacity, ''); assert.equal(animation.target.style.transform, '');
    animation.finish(); assert.equal(state('welcome').animationCount, 0); tab.blur();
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
