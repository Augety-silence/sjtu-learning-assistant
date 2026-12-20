/** 提取原运行时契约，与真实问卷 DOM 集成；不启动浏览器或远程平台。 */
import fs from 'node:fs';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(new URL('../../dashboard-web/package.json', import.meta.url));
const { JSDOM } = require('jsdom');
const runtime = fs.readFileSync(new URL('../public/story-runtime.js', import.meta.url), 'utf8');
const scripts = ['survey-data.js', 'survey-preview.js', 'survey-story.js'].map(name => fs.readFileSync(new URL(`../public/${name}`, import.meta.url), 'utf8'));
const ranges = [
  ['function halt(', 'function listenManual('],
  ['function taskBook(', 'function taskPublish('],
  ['function taskPublish(', 'function taskSnapshot('],
  ['function taskSnapshot(', 'function taskReset('],
  ['function taskReset(', 'function taskCurrent('],
  ['function taskCurrent(', 'function taskFacts('],
  ['function taskFacts(', 'function taskManualEvidence('],
  ['function taskManualEvidence(', 'function taskWatch('],
  ['function taskWatch(', 'function taskObserve('],
  ['function taskObserve(', 'function taskCanContinue('],
  ['function taskPostcondition(', 'async function taskPrepareGallery('],
  ['function activate(', '/* sjtu-flow-layout */']
];
const contracts = ranges.map(([start, end]) => {
  const first = runtime.indexOf(start), last = runtime.indexOf(end, first);
  assert.ok(first >= 0 && last > first, `${start} 提取位置有效`);
  assert.equal(runtime.indexOf(start, first + start.length), -1, `${start} 来源唯一`);
  return runtime.slice(first, last);
}).join('\n');
const taskSceneLine = runtime.split('\n').find(line => line.trim().startsWith('const taskScene ='));
assert.ok(taskSceneLine);
const settle = () => new Promise(resolve => setImmediate(resolve));

function fixture() {
  const dom = new JSDOM('<!doctype html><html><body><div id="root"></div><main class="story-shell"><div class="story-header"></div><nav class="story-nav"></nav><span class="story-position"></span><button class="story-page-prev"></button><button class="story-page-next"></button><div class="story-pages"></div></main><div class="story-live"></div></body></html>', { url: 'https://example.test/website/', runScripts: 'outside-only', pretendToBeVisual: true });
  const win = dom.window, doc = win.document;
  let serial = 0, trusted = false;
  win.matchMedia = () => ({ matches: false });
  win.requestAnimationFrame = () => ++serial;
  win.cancelAnimationFrame = () => {};
  win.setTimeout = () => ++serial;
  win.clearTimeout = () => {};
  win.HTMLElement.prototype.getBoundingClientRect = () => ({ width: 1960, height: 1248, top: 0, left: 0, right: 1960, bottom: 1248 });
  scripts.forEach(source => win.eval(source));
  win.eval(`window.__ASSISTANT_RUNTIME_CONTRACTS__ = (function () {
    const shell = document.querySelector('.story-shell'), root = document.getElementById('root'), live = document.querySelector('.story-live');
    const landing = null, modules = [{ id: 'assistant', scene: 'survey-story', scenes: [{ id: 'survey-story' }] }, { id: 'settings', scene: 'system-settings-ai', scenes: [] }];
    let active = null, closed = false, sequence = 0, readyTimer = 0, currentPage = null, frameDocument = null, manualCleanup = () => {};
    const states = new Map(), taskBooks = new Map(), taskPlans = {};
    let taskRevision = 0, runningTask = null;
    const gallery = { pause() {}, select() {}, snapshot: () => ({ ready: false }) }, api = () => gallery, reduced = () => false;
    function align() {}
    function updateRecords() {}
    function setStatus(module, value, text) { const state = states.get(module.id); state.status = value; state.statusNode.textContent = text; }
    for (const module of modules) {
      const page = document.createElement('section'); page.id = module.id;
      page.innerHTML = '<div class="story-copy"><p>模块简介</p></div><div class="story-preview"><p class="story-wait">准备中</p></div><span class="story-status"></span><p class="story-wait-text"></p>';
      shell.querySelector('.story-pages').append(page);
      states.set(module.id, { page, slot: page.querySelector('.story-preview'), scene: module.scene, records: [], status: 'waiting', manualRequested: false, statusNode: page.querySelector('.story-status'), waitText: page.querySelector('.story-wait-text') });
    }
    ${taskSceneLine}
    ${contracts}
    return { activate: (id, autoplay, force) => activate(modules.find(module => module.id === id), autoplay, force), halt: () => halt('离开当前视区', false), taskSnapshot, taskPostcondition, states, close: () => { for (const book of taskBooks.values()) book.cleanup?.(); closed = true; window.__SJTU_SURVEY_STORY__.cleanup(); } };
  }());`);
  const contract = win.__ASSISTANT_RUNTIME_CONTRACTS__, slot = contract.states.get('assistant').slot;
  // jsdom 无法产生 isTrusted 事件；只在测试边界代理其可信标志，原运行时判断保持原样。
  const nativeAdd = slot.addEventListener.bind(slot), nativeRemove = slot.removeEventListener.bind(slot), wrappers = new WeakMap();
  slot.addEventListener = (type, handler, options) => {
    if (!wrappers.has(handler)) wrappers.set(handler, event => handler(new Proxy(event, { get(target, key) {
      if (key === 'isTrusted') return trusted;
      const value = Reflect.get(target, key, target); return typeof value === 'function' ? value.bind(target) : value;
    } })));
    nativeAdd(type, wrappers.get(handler), options);
  };
  slot.removeEventListener = (type, handler, options) => nativeRemove(type, wrappers.get(handler) || handler, options);
  function click(node, isTrusted = true) {
    assert.ok(node, '真实入口存在'); trusted = isTrusted;
    try { node.dispatchEvent(new win.MouseEvent('click', { bubbles: true, cancelable: true })); }
    finally { trusted = false; }
  }
  return { win, doc, contract, slot, story: win.__SJTU_SURVEY_STORY__, click, close: () => { contract.close(); dom.window.close(); } };
}

const results = {};
{
  const f = fixture();
  try {
    f.contract.activate('assistant');
    assert.equal(f.story.snapshot().playing, true, '首次进入允许自动播放');
    f.click(f.slot.querySelectorAll('.ss-suggestion')[2]); await settle();
    assert.equal(f.story.snapshot().sourceTime, 0, '试看独立于录制完成位置');
    assert.equal(f.story.snapshot().playing, false, '用户打开问卷后暂停');
    assert.equal(f.slot.querySelectorAll('.sjtu-survey-question').length, 22);
    assert.deepEqual(Array.from(f.contract.taskSnapshot('assistant').tasks, row => row.ok), [false, false, true], '直接试看只完成第三项');
    assert.equal(f.contract.taskPostcondition('assistant', 2), true);
    assert.equal(f.contract.taskPostcondition('assistant', 1), false);
    f.contract.halt(); f.contract.activate('assistant');
    assert.equal(f.story.snapshot().playing, false, '同页重新进入视区不恢复自动播放');
    assert.deepEqual(Array.from(f.contract.taskSnapshot('assistant').tasks, row => row.ok), [false, false, true], '同页重新进入保留真实完成记录');
    f.contract.activate('assistant', true, true);
    assert.equal(f.story.snapshot().playing, false, '同模块强制激活也不自动播放');
    f.contract.activate('settings', false);
    f.contract.activate('assistant', true);
    assert.equal(f.story.snapshot().playing, true, '切换模块后明确进入允许播放');
    results.directPreviewIndependentCompletionAndAutoplay = 'passed';
  } finally { f.close(); }
}
{
  const f = fixture();
  try {
    f.contract.activate('assistant');
    f.click(f.slot.querySelectorAll('.ss-suggestion')[2], false); await settle();
    assert.equal(f.story.snapshot().surveyReady, true);
    assert.deepEqual(Array.from(f.contract.taskSnapshot('assistant').tasks, row => row.ok), [false, false, false], '程序点击打开问卷不算用户完成');
    f.click(f.slot.querySelector('[aria-label="关闭问卷浏览器"]'));
    f.click(f.slot.querySelector('[aria-label="恢复问卷附件"]'));
    assert.deepEqual(Array.from(f.contract.taskSnapshot('assistant').tasks, row => row.ok), [false, false, false], '无关可信点击不完成试看');
    f.click(f.slot.querySelectorAll('.ss-suggestion')[2]); await settle();
    assert.deepEqual(Array.from(f.contract.taskSnapshot('assistant').tasks, row => row.ok), [false, false, true]);
    f.slot.querySelector('.sjtu-survey-question').remove();
    assert.equal(f.contract.taskPostcondition('assistant', 2), false, '要求22个实际题目，不能只信接口计数');
    results.trustedActionAndActualQuestionEvidence = 'passed';
  } finally { f.close(); }
}
{
  const f = fixture();
  try {
    f.contract.activate('assistant');
    f.click(f.slot.querySelectorAll('.ss-suggestion')[0]); await settle();
    assert.deepEqual(Array.from(f.contract.taskSnapshot('assistant').tasks, row => row.ok), [true, false, false], '内容入口独立完成第一项');
    f.click(f.slot.querySelectorAll('.ss-suggestion')[1]);
    assert.equal(f.story.snapshot().playing, true);
    assert.equal(f.story.snapshot().sourceTime, 0);
    assert.equal(f.contract.taskSnapshot('assistant').tasks[1].ok, false, '刚启动回放不宣称流程完成');
    f.click(f.slot.querySelector('.ss-control-primary'));
    assert.equal(f.story.snapshot().playing, false, '原播放按钮仍可暂停');
    f.contract.halt(); f.contract.activate('assistant');
    assert.equal(f.story.snapshot().playing, false, '手动暂停同页重入保留暂停状态');
    results.outlineReplayAndManualPause = 'passed';
  } finally { f.close(); }
}
console.log(JSON.stringify({ browserUsed: false, environment: 'extracted runtime contracts with real survey modules', results }));
