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
  ['function taskCanContinue(', 'function overviewEvidence('],
  ['function taskPostcondition(', 'async function taskPrepareGallery('],
  ['async function taskPrepareGallery(', 'async function runTask('],
  ['async function runTask(', '/* sjtu-task-api-end */'],
  ['function activate(', '/* sjtu-flow-layout */']
];
const contracts = ranges.map(([start, end]) => {
  const first = runtime.indexOf(start), last = runtime.indexOf(end, first);
  assert.ok(first >= 0 && last > first, `${start} 提取位置有效`);
  assert.equal(runtime.indexOf(start, first + start.length), -1, `${start} 来源唯一`);
  return runtime.slice(first, last);
}).join('\n');
const taskResolvers = ['const taskPlan =', 'const taskScene =', 'const taskIsSurvey ='].map(prefix => {
  const line = runtime.split('\n').find(item => item.trim().startsWith(prefix)); assert.ok(line); return line;
}).join('\n');
const settle = () => new Promise(resolve => setImmediate(resolve));

function fixture() {
  const dom = new JSDOM('<!doctype html><html><body><div id="root"></div><main class="story-shell"><div class="story-header"></div><nav class="story-nav"></nav><span class="story-position"></span><button class="story-page-prev"></button><button class="story-page-next"></button><div class="story-pages"></div></main><div class="story-live"></div></body></html>', { url: 'https://example.test/website/', runScripts: 'outside-only', pretendToBeVisual: true });
  const win = dom.window, doc = win.document;
  let serial = 0, trusted = false;
  const nativeTimeout = win.setTimeout.bind(win);
  win.matchMedia = () => ({ matches: false });
  win.requestAnimationFrame = () => ++serial;
  win.cancelAnimationFrame = () => {};
  win.setTimeout = (fn, ms) => nativeTimeout(fn, ms === 80 ? 0 : ms);
  win.HTMLElement.prototype.getBoundingClientRect = () => ({ width: 1960, height: 1248, top: 0, left: 0, right: 1960, bottom: 1248 });
  scripts.forEach(source => win.eval(source));
  win.eval(`window.__ASSISTANT_RUNTIME_CONTRACTS__ = (function () {
    const shell = document.querySelector('.story-shell'), root = document.getElementById('root'), live = document.querySelector('.story-live');
    const landing = null, modules = [{ id: 'assistant', title: 'AI 与作品', headline: '从问卷开始', description: '问卷默认介绍', scene: 'survey-story', scenes: [{ id: 'survey-story' }, { id: 'system-ai-artworks' }] }, { id: 'settings', scene: 'system-settings-ai', scenes: [] }, { id: 'cloud', scene: 'workflow-cloud-share', scenes: [] }, { id: 'knowledge', scene: 'product-knowledge', scenes: [] }];
    let active = null, closed = false, sequence = 0, readyTimer = 0, currentPage = null, frameDocument = null, manualCleanup = () => {};
    const states = new Map(), taskBooks = new Map(), taskPlans = { cloud: ['workflow-cloud-share', [[0, 5], [6, 12], [15, 17]]], knowledge: ['product-knowledge', [[0, 3], [4, 8], [9, 11]]] };
    let taskRevision = 0, runningTask = null;
    const gallery = { pause() {}, select() {}, snapshot: () => ({ ready: false }) }, api = () => window.__SJTU_GALLERY__ || gallery, reduced = () => false;
    function listenManual() {}
    function align() {}
    function updateRecords() {}
    function setStatus(module, value, text) { const state = states.get(module.id); state.status = value; state.statusNode.textContent = text; }
    for (const module of modules) {
      const page = document.createElement('section'); page.id = module.id;
      page.innerHTML = '<div class="story-copy"><h2 aria-label="从问卷开始">从问卷开始</h2><p>模块简介</p></div><div class="story-windowbar"><span>AI 与作品</span></div><div class="story-preview"><p class="story-wait">准备中</p></div><span class="story-status"></span><p class="story-wait-text"></p>';
      shell.querySelector('.story-pages').append(page);
      states.set(module.id, { page, slot: page.querySelector('.story-preview'), scene: module.scene, records: [], status: 'waiting', manualRequested: false, statusNode: page.querySelector('.story-status'), waitText: page.querySelector('.story-wait-text') });
    }
    ${taskResolvers}
    ${contracts}
    return { activate: (id, autoplay, force) => activate(modules.find(module => module.id === id), autoplay, force), halt: () => halt('离开当前视区', false), selectScene: scene => { states.get('assistant').scene = scene; activate(modules[0], false, true); }, setReady: (doc, id = 'assistant') => { frameDocument = doc; taskWatch(id, doc); }, taskSnapshot, taskPostcondition, taskPlan, taskFrameReady, taskCurrent, runTask, states, close: () => { for (const book of taskBooks.values()) book.cleanup?.(); closed = true; window.__SJTU_SURVEY_STORY__.cleanup(); } };
  }());`);
  const contract = win.__ASSISTANT_RUNTIME_CONTRACTS__, slot = contract.states.get('assistant').slot;
  // jsdom 无法产生 isTrusted 事件；只在测试边界代理其可信标志，原运行时判断保持原样。
  function trustTarget(target) {
    const nativeAdd = target.addEventListener.bind(target), nativeRemove = target.removeEventListener.bind(target), wrappers = new WeakMap();
    target.addEventListener = (type, handler, options) => {
      if (!wrappers.has(handler)) wrappers.set(handler, event => handler(new Proxy(event, { get(value, key) {
        if (key === 'isTrusted') return trusted;
        const property = Reflect.get(value, key, value); return typeof property === 'function' ? property.bind(value) : property;
      } })));
      nativeAdd(type, wrappers.get(handler), options);
    };
    target.removeEventListener = (type, handler, options) => nativeRemove(type, wrappers.get(handler) || handler, options);
  }
  trustTarget(slot);
  function emit(node, type, isTrusted = true) {
    assert.ok(node, '真实入口存在'); trusted = isTrusted;
    try { node.dispatchEvent(new win.Event(type, { bubbles: true, cancelable: true })); }
    finally { trusted = false; }
  }
  const click = (node, isTrusted = true) => emit(node, 'click', isTrusted);
  return { win, doc, contract, slot, story: win.__SJTU_SURVEY_STORY__, click, emit, trustTarget, close: () => { contract.close(); dom.window.close(); } };
}

function artworkFixture({ failedStep = -1, missingExport = false } = {}) {
  const f = fixture(), calls = [], instances = [];
  const cardHtml = '<section class="ai-file-change is-pending" aria-label="文件修改提议：课程复习计划.docx"><strong>课程复习计划.docx</strong><small>DOCX · 3 KB · 已校验</small><button>预览文件</button><button>确认写入</button><button>打开文件</button><button>另存为</button></section>';
  function makeInstance(container) {
    const frame = f.doc.createElement('iframe'); frame.className = 'gallery-frame'; frame.dataset.ready = 'true'; container.append(frame);
    const doc = frame.contentDocument; doc.body.innerHTML = '<div id="root">' + cardHtml + '</div>';
    frame.contentWindow.HTMLElement.prototype.getBoundingClientRect = () => ({ width: 900, height: 700, top: 0, left: 0, right: 900, bottom: 700 });
    f.trustTarget(doc);
    let selected = 'system-ai-artworks';
    const card = () => doc.querySelector('.ai-file-change');
    function preview() {
      const dialog = doc.createElement('section'); dialog.setAttribute('role', 'dialog');
      const close = doc.createElement('button'); close.setAttribute('aria-label', '关闭文件预览'); close.textContent = '关闭'; close.addEventListener('click', () => dialog.remove());
      const office = doc.createElement('iframe'); dialog.append(office, close); doc.body.append(dialog);
      office.contentDocument.body.textContent = 'AI 仿真作品 · 隔离演示工作区：课程复习计划包含三个阶段。';
    }
    card().querySelectorAll('button').forEach(button => button.addEventListener('click', () => {
      if (/预览文件|打开文件/.test(button.textContent)) preview();
      if (button.textContent === '确认写入') card().className = 'ai-file-change is-applied';
      if (button.textContent === '另存为') { const note = doc.createElement('p'); note.setAttribute('role', 'status'); note.textContent = '已另存为 课程复习计划.docx'; card().append(note); }
    }));
    const engine = {
      scenes: [{ id: 'system-ai-artworks', steps: Array.from({ length: 54 }, (_, index) => ({ label: `作品步骤 ${index}` })) }],
      select: id => { selected = id; }, pause() {}, snapshot: () => ({ id: selected, ready: true }),
      async run(scene, speed, { stepIndices }) {
        calls.push({ scene, speed, indices: Array.from(stepIndices), hiddenPreparation: container.dataset.taskPreparation === 'true' });
        const last = stepIndices.at(-1);
        if (last === 25) card().className = 'ai-file-change is-pending';
        if (last >= 49) card().className = 'ai-file-change is-applied';
        if (last === 53 && !missingExport) { const note = doc.createElement('p'); note.setAttribute('role', 'status'); note.textContent = '已另存为 课程复习计划.docx'; card().append(note); }
        return Array.from(stepIndices, index => ({ label: `作品步骤 ${index}`, status: index === failedStep ? 'failed' : 'passed', detail: index === failedStep ? '正文或下载步骤失败' : '' }));
      }
    };
    const instance = { container, engine, doc, getApi: () => engine, dispose: () => { container.remove(); } }; instances.push(instance); return instance;
  }
  const container = f.doc.createElement('div'); f.doc.getElementById('root').append(container);
  const initial = makeInstance(container);
  f.win.__SJTU_GALLERY__ = initial.engine;
  f.win.__SJTU_TASK_GALLERY_INSTANCE__ = initial;
  f.win.__SJTU_TASK_GALLERY_MOUNT__ = makeInstance;
  f.contract.selectScene('system-ai-artworks'); f.contract.setReady(initial.doc);
  return { ...f, calls, instances, initial, card: () => initial.doc.querySelector('.ai-file-change') };
}

function knowledgeFixture() {
  const f = fixture(), frame = f.doc.createElement('iframe'); frame.className = 'gallery-frame'; frame.dataset.ready = 'true'; f.doc.getElementById('root').append(frame);
  const doc = frame.contentDocument;
  doc.body.innerHTML = '<div id="root"><section class="compiled-knowledge" aria-busy="false"><form aria-label="知识点搜索"><input placeholder="课程名、知识点或公式关键词"><button type="submit" aria-label="搜索正文">搜索</button></form><nav class="v2-file-path">搜索结果</nav><button class="v2-knowledge-file-row"><mark class="content-search-hit" data-search-hit="old:0">文本表示</mark>旧结果</button></section></div>';
  frame.contentWindow.HTMLElement.prototype.getBoundingClientRect = () => ({ width: 900, height: 700, top: 0, left: 0, right: 900, bottom: 700 });
  f.trustTarget(doc);
  f.win.__SJTU_GALLERY__ = { pause() {}, select() {}, snapshot: () => ({ id: 'product-knowledge', ready: true }) };
  f.contract.activate('knowledge', false); f.contract.setReady(doc, 'knowledge');
  return { ...f, inner: doc, input: doc.querySelector('input'), form: doc.querySelector('form'), button: doc.querySelector('form button'), browser: doc.querySelector('.compiled-knowledge'), row: doc.querySelector('.v2-knowledge-file-row') };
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
{
  const f = artworkFixture();
  try {
    assert.deepEqual(Array.from(f.contract.taskPlan('assistant')[1], row => Array.from(row)), [[0, 25], [26, 49], [50, 53]]);
    assert.equal(f.contract.taskSnapshot('assistant').scene, 'system-ai-artworks');
    assert.ok(f.contract.states.get('assistant').page.querySelector('.story-copy h2').textContent.includes('Word'));
    assert.equal(f.doc.querySelector('.ai-demo-select'), null, '不生成旧主题选择器');
    const buttons = f.card().querySelectorAll('button');
    f.click(buttons[0]);
    assert.equal(f.contract.taskSnapshot('assistant').tasks[0].ok, false, '正文预览仍打开时不提前完成整项');
    f.click(f.initial.doc.querySelector('[aria-label="关闭文件预览"]'));
    assert.deepEqual(Array.from(f.contract.taskSnapshot('assistant').tasks, row => row.ok), [true, false, false]);
    f.click(buttons[1]);
    assert.equal(f.contract.taskSnapshot('assistant').tasks[1].ok, false, '仅确认没有再次读正文不能完成第二项');
    f.click(buttons[2]); f.contract.taskSnapshot('assistant');
    f.click(f.initial.doc.querySelector('[aria-label="关闭文件预览"]'));
    assert.deepEqual(Array.from(f.contract.taskSnapshot('assistant').tasks, row => row.ok), [true, true, false]);
    f.click(buttons[3]);
    assert.deepEqual(Array.from(f.contract.taskSnapshot('assistant').tasks, row => row.ok), [true, true, true]);
    f.contract.selectScene('survey-story');
    assert.deepEqual(Array.from(f.contract.taskSnapshot('assistant').tasks, row => row.ok), [false, false, false], '作品完成不带到问卷');
    assert.equal(f.contract.states.get('assistant').page.querySelector('.story-copy h2').textContent, '从问卷开始');
    f.click(f.slot.querySelectorAll('.ss-suggestion')[2]); await settle();
    assert.deepEqual(Array.from(f.contract.taskSnapshot('assistant').tasks, row => row.ok), [false, false, true]);
    f.contract.selectScene('system-ai-artworks'); f.contract.setReady(f.initial.doc);
    assert.deepEqual(Array.from(f.contract.taskSnapshot('assistant').tasks, row => row.ok), [false, false, false], '问卷完成不带回作品');
    results.artworkManualEvidenceAndSceneIsolation = 'passed';
  } finally { f.close(); }
}
{
  const f = artworkFixture();
  try {
    for (const index of [0, 1, 2]) assert.equal((await f.contract.runTask('assistant', index)).ok, true);
    assert.deepEqual(f.calls.map(call => [call.indices[0], call.indices.at(-1), call.hiddenPreparation]), [[0, 25, false], [26, 49, false], [50, 53, false]], '依次执行只播放各项对应区间');
    assert.deepEqual(Array.from(f.contract.taskSnapshot('assistant').tasks, row => row.ok), [true, true, true]);
    results.sequentialArtworkTaskRanges = 'passed';
  } finally { f.close(); }
}
{
  const f = artworkFixture();
  try {
    const result = await f.contract.runTask('assistant', 2);
    assert.equal(result.ok, true);
    assert.equal(result.message, '已发起课程复习计划.docx 下载。');
    assert.deepEqual(f.calls.map(call => [call.indices[0], call.indices.at(-1), call.hiddenPreparation]), [[0, 49, true], [50, 53, false]], '独立第三项只在可见预览执行下载区间');
    assert.deepEqual(Array.from(f.contract.taskSnapshot('assistant').tasks, row => row.ok), [false, false, true]);
    assert.equal(f.instances.length, 2, '复用已有独立Gallery准备机制');
    assert.equal(f.initial.container.isConnected, false, '准备完成替换原实例');
    results.independentArtworkDownloadRange = 'passed';
  } finally { f.close(); }
}
for (const options of [{ failedStep: 53 }, { missingExport: true }]) {
  const f = artworkFixture(options);
  try {
    const result = await f.contract.runTask('assistant', 2);
    assert.equal(result.ok, false, '失败步骤或缺失实际导出反馈均不宣称完成');
    assert.equal(f.contract.taskSnapshot('assistant').tasks[2].ok, false);
    results[options.failedStep ? 'failedArtworkStepRejected' : 'missingArtworkExportRejected'] = 'passed';
  } finally { f.close(); }
}
{
  const f = artworkFixture();
  try {
    f.initial.doc.defaultView.__SJTU_GALLERY_ERRORS__ = ['Unable to preload CSS for data:text/css;base64,undefined'];
    f.initial.doc.body.replaceChildren();
    const failed = await f.contract.runTask('assistant', 0);
    assert.equal(failed.ok, false);
    assert.ok(failed.message.includes('Unable to preload CSS'), '实际App卸载时显示懒加载错误');
    const recovered = await f.contract.runTask('assistant', 0);
    assert.equal(recovered.ok, true, '旧失败页面可通过独立重建恢复');
    assert.equal(f.instances.length, 2);
    results.activeAppFrameErrorAndRebuildRecovery = 'passed';
  } finally { f.close(); }
}
{
  const f = artworkFixture();
  try {
    f.initial.doc.defaultView.__SJTU_GALLERY_ERRORS__ = ['已经恢复的历史CSS加载错误'];
    assert.equal((await f.contract.runTask('assistant', 0)).ok, true, '历史错误不阻断有实际App内容的页面');
    results.historicalAppFrameErrorAllowsExecution = 'passed';
  } finally { f.close(); }
}
{
  const f = artworkFixture();
  try {
    const run = f.initial.engine.run;
    f.initial.engine.run = async (...args) => {
      const rows = await run(...args);
      const previous = f.initial.container.querySelector('iframe');
      const fresh = f.doc.createElement('iframe'); fresh.className = 'gallery-frame'; fresh.dataset.ready = 'true';
      previous.replaceWith(fresh); fresh.contentDocument.body.innerHTML = '<div id="root"><p>新实例已加载</p></div>';
      return rows;
    };
    const result = await f.contract.runTask('assistant', 0);
    assert.equal(result.ok, false, '任务结果不能使用已被替换的旧文档');
    assert.ok(result.message.includes('预览已更换'));
    results.replacedAppFrameCannotVerifyOldResults = 'passed';
  } finally { f.close(); }
}
{
  const f = artworkFixture();
  try {
    const mount = f.win.__SJTU_TASK_GALLERY_MOUNT__;
    let preparation;
    f.win.__SJTU_TASK_GALLERY_MOUNT__ = container => {
      preparation = mount(container);
      preparation.engine.run = () => new Promise(() => {});
      return preparation;
    };
    const controller = new AbortController();
    const pending = f.contract.runTask('assistant', 2, { signal: controller.signal });
    await settle(); assert.ok(preparation); controller.abort();
    const result = await pending;
    assert.equal(result.ok, false);
    assert.equal(preparation.container.isConnected, false, '取消时清理未完成准备实例');
    assert.equal(f.initial.container.isConnected, true, '取消保留原实例');
    assert.equal(f.initial.container.inert, false, '取消恢复原实例操作');
    assert.equal(f.win.__SJTU_GALLERY__, f.initial.engine);
    assert.equal(f.calls.length, 0, '取消不执行可见下载目标');
    results.cancelledArtworkPreparationRestoresPreviousInstance = 'passed';
  } finally { f.close(); }
}
{
  const f = artworkFixture();
  try {
    assert.equal(f.contract.taskCurrent('assistant'), f.initial.doc);
    f.initial.doc.defaultView.__SJTU_GALLERY_ERRORS__ = ['加载失败，应用已卸载'];
    f.initial.doc.body.replaceChildren();
    assert.equal(f.contract.taskCurrent('assistant'), null, '失效应用不提供手动完成证据');
    assert.doesNotThrow(() => f.contract.taskSnapshot('assistant'), '快照轮询不会抛出应用错误');
    const fresh = f.doc.createElement('iframe'); fresh.className = 'gallery-frame'; fresh.dataset.ready = 'true';
    f.initial.container.querySelector('iframe').replaceWith(fresh);
    fresh.contentDocument.body.innerHTML = '<div id="root"><p>有效的新页面</p></div>';
    assert.equal(f.contract.taskCurrent('assistant'), null, '旧frameDocument不能作为当前手动证据');
    f.contract.setReady(fresh.contentDocument);
    assert.equal(f.contract.taskCurrent('assistant'), fresh.contentDocument);
    results.manualObservationRejectsStaleOrUnmountedApp = 'passed';
  } finally { f.close(); }
}
{
  const f = fixture(), calls = [], copied = [];
  try {
    Object.defineProperty(f.win.navigator, 'clipboard', { value: { writeText: value => { copied.push(value); return Promise.resolve(); } }, configurable: true });
    function mount(container) {
      const frame = f.doc.createElement('iframe'); frame.className = 'gallery-frame'; frame.dataset.ready = 'true'; container.append(frame);
      const doc = frame.contentDocument; doc.body.innerHTML = '<div id="root"><p>云盘</p></div>';
      frame.contentWindow.HTMLElement.prototype.getBoundingClientRect = () => ({ width: 900, height: 700, top: 0, left: 0, right: 900, bottom: 700 });
      f.trustTarget(doc);
      const engine = {
        scenes: [{ id: 'workflow-cloud-share', steps: Array.from({ length: 18 }, (_, index) => ({ label: `分享步骤 ${index}` })) }],
        select() {}, pause() {}, snapshot: () => ({ id: 'workflow-cloud-share', ready: true }),
        async run(scene, speed, { stepIndices }) {
          calls.push({ indices: Array.from(stepIndices), hiddenPreparation: container.dataset.taskPreparation === 'true' });
          if (stepIndices.includes(13)) await f.win.navigator.clipboard.writeText('https://example.invalid/share/demo');
          if (stepIndices.includes(12)) doc.getElementById('root').innerHTML = '<div class="drive-share-body"><input readonly value="https://example.invalid/share/demo"></div>';
          if (stepIndices.includes(17)) doc.getElementById('root').innerHTML = '<div class="drive-share-row">仿真分享</div>';
          return Array.from(stepIndices, index => ({ label: `分享步骤 ${index}`, status: 'passed' }));
        }
      };
      return { container, getApi: () => engine, dispose: () => container.remove(), doc };
    }
    const container = f.doc.createElement('div'); f.doc.getElementById('root').append(container);
    const initial = mount(container); f.win.__SJTU_GALLERY__ = initial.getApi(); f.win.__SJTU_TASK_GALLERY_INSTANCE__ = initial; f.win.__SJTU_TASK_GALLERY_MOUNT__ = mount;
    f.contract.activate('cloud', false); f.contract.setReady(initial.doc, 'cloud');
    assert.equal((await f.contract.runTask('cloud', 2)).ok, true);
    assert.deepEqual(calls, [{ indices: Array.from({ length: 13 }, (_, index) => index), hiddenPreparation: true }, { indices: [15, 16, 17], hiddenPreparation: false }], '独立管理分享仅准备必要前缀并在可见页面执行第三项');
    assert.equal(copied.length, 0, '离屏准备不能写入系统剪贴板');
    assert.deepEqual(Array.from(f.contract.taskSnapshot('cloud').tasks, row => row.ok), [false, false, true]);
    results.cloudPreparationExcludesClipboardSideEffect = 'passed';
  } finally { f.close(); }
}
for (const trigger of ['click', 'submit']) {
  const f = knowledgeFixture();
  try {
    f.input.value = '文本表示'; f.emit(f.input, 'input');
    assert.equal(f.contract.taskSnapshot('knowledge').tasks[0].ok, false, '仅输入查询且已有文件结果不能完成搜索');
    f.emit(trigger === 'click' ? f.button : f.form, trigger);
    assert.equal(f.contract.taskSnapshot('knowledge').tasks[0].ok, false, '提交后旧结果不能立即算新响应');
    f.browser.setAttribute('aria-busy', 'true'); await settle();
    f.row.innerHTML = '<mark class="content-search-hit" data-search-hit="new:0">文本表示</mark>新查询结果';
    assert.equal(f.contract.taskSnapshot('knowledge').tasks[0].ok, false, '仍在加载的新匹配结果不提前完成');
    f.browser.setAttribute('aria-busy', 'false'); await settle();
    assert.deepEqual(Array.from(f.contract.taskSnapshot('knowledge').tasks, row => row.ok), [true, false, false], '可信提交的新匹配结果到达才完成第一项');
    results[trigger === 'click' ? 'knowledgeClickWaitsForQueryResponse' : 'knowledgeEnterSubmitWaitsForQueryResponse'] = 'passed';
  } finally { f.close(); }
}
for (const failure of ['untrusted', 'wrong-query', 'error']) {
  const f = knowledgeFixture();
  try {
    f.input.value = '文本表示'; f.emit(f.form, 'submit', failure !== 'untrusted');
    // 同一轮 MutationObserver 内发生完整加载周期，也必须准确核验结果。
    f.browser.setAttribute('aria-busy', 'true');
    if (failure === 'wrong-query') f.row.innerHTML = '<mark class="content-search-hit">其他查询</mark>';
    if (failure === 'error') { const alert = f.inner.createElement('p'); alert.setAttribute('role', 'alert'); alert.textContent = '编译结果加载失败'; f.browser.append(alert); }
    f.browser.setAttribute('aria-busy', 'false'); await settle();
    assert.equal(f.contract.taskSnapshot('knowledge').tasks[0].ok, false, '程序提交、错误查询高亮或失败响应均不能完成');
    results[`knowledgeRejects-${failure}`] = 'passed';
  } finally { f.close(); }
}
console.log(JSON.stringify({ browserUsed: false, environment: 'extracted runtime contracts, real survey modules, artwork and knowledge DOM, Gallery API boundary', results }));
