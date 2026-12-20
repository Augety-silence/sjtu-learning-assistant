/** 实际 History API 与原运行时路由契约：干净 hash、场景恢复及去重。 */
import fs from 'node:fs';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(new URL('../../dashboard-web/package.json', import.meta.url));
const { JSDOM } = require('jsdom');
const source = fs.readFileSync(new URL('../public/story-runtime.js', import.meta.url), 'utf8');
const start = source.indexOf('  function arbitrate('), end = source.indexOf('  function nextPage(', start);
assert.ok(start >= 0 && end > start);
const routing = source.slice(start, end);
const cleanup = source.split('\n').find(line => line.includes('function cleanup() {/* sjtu-task-cleanup */'));
assert.ok(cleanup);
const resizeStart = source.indexOf('  function onResize() {'), resizeEnd = source.indexOf('  function interruptNavigation()', resizeStart);
const lifecycleStart = source.indexOf('  /* sjtu-flow-page-restore */'), lifecycleEnd = source.indexOf('  const started = performance.now();', lifecycleStart);
assert.ok(resizeStart >= 0 && resizeEnd > resizeStart && lifecycleStart >= 0 && lifecycleEnd > lifecycleStart);
const lifecycle = source.slice(lifecycleStart, lifecycleEnd);
const settle = () => new Promise(resolve => setTimeout(resolve, 15));

function fixture(hash = '#welcome', hasLanding = true, lateSmooth = false) {
  const dom = new JSDOM('<!doctype html><html><body><main class="story-shell"><header class="story-header"></header><nav class="story-nav"></nav><span class="story-position"></span><button class="story-page-prev"></button><button class="story-page-next"></button><section id="welcome" class="story-landing"></section><section id="overview" class="story-page"><div class="story-preview"></div></section><section id="assistant" class="story-page"><div class="story-preview"></div></section><section id="materials" class="story-page"><div class="story-preview"></div></section><footer id="story-end" class="story-footer"></footer></main><div class="story-live"></div></body></html>', { url: 'https://example.test/brief.html?source=reader' + hash, runScripts: 'outside-only', pretendToBeVisual: true });
  const win = dom.window, doc = win.document, calls = [], pendingSmooth = new Set();
  const ids = ['welcome', 'overview', 'assistant', 'materials', 'story-end'];
  Object.defineProperty(win, 'innerHeight', { value: 800 });
  Object.defineProperty(win, 'scrollY', { configurable: true, writable: true, value: 0 });
  win.history.scrollRestoration = 'auto';
  win.scrollTo = options => {
    calls.push({ kind: 'scroll', ...options });
    if (options.behavior === 'instant') {pendingSmooth.forEach(timer => clearTimeout(timer)); pendingSmooth.clear();}
    win.scrollY = options.top;
    if (lateSmooth && options.behavior === 'smooth') {
      const timer = setTimeout(() => {pendingSmooth.delete(timer);win.scrollY = options.top;win.__HISTORY_CONTRACT__.arbitrate();}, 1700);
      pendingSmooth.add(timer);
    }
  };
  win.requestAnimationFrame = () => 1; win.cancelAnimationFrame = () => {};
  doc.querySelector('.story-header').getBoundingClientRect = () => ({ height: 72 });
  ids.forEach((id, index) => {
    const node = doc.getElementById(id);
    node.getBoundingClientRect = () => ({ top: 72 + index * 720 - win.scrollY, bottom: 792 + index * 720 - win.scrollY, height: 720 });
    const slot = node.querySelector('.story-preview');
    if (slot) slot.getBoundingClientRect = node.getBoundingClientRect;
  });
  let flowPage = null;
  win.__SJTU_FLOW__ = { beginNavigation: id => {flowPage = id;calls.push({ kind: 'flow', id });}, snapshot: () => ({ page: flowPage }), cleanup: () => {} };
  win.__historyCalls = calls;
  win.eval(`window.__HISTORY_CONTRACT__ = (function () {
    const shell = document.querySelector('.story-shell'), live = document.querySelector('.story-live'), landing = ${hasLanding ? '{}' : 'null'};
    const modules = ['overview', 'assistant', 'materials'].map(id => ({ id, scenes: [{ id: id === 'assistant' ? 'survey-story' : id }, ...(id === 'assistant' ? [{ id: 'system-ai-artworks' }] : [])] }));
    const states = new Map(modules.map(module => [module.id, { page: document.getElementById(module.id), slot: document.getElementById(module.id).querySelector('.story-preview'), scene: module.scenes[0].id, manualRequested: false, playing: false }]));
    let active = null, currentPage = 'welcome', closed = false, frameDocument = null, navigationTarget = null, navigationStartedAt = 0, navigationTimer = 0, readyTimer = 0, timer = 0, startupTimer = 0, scrollFrame = 0, viewportWidth = innerWidth, viewportHeight = innerHeight;
    const observer = null, resizer = null, reduced = () => false;
    const align = () => {}, taskDispose = () => {}, manualCleanup = () => {}, onScroll = () => {}, visibility = () => {}, keydown = () => {}, dismissMenu = () => {};
    function halt(reason, retain = true) { if (active) states.get(active.id).playing = false; if (!retain) active = null; }
    function activate(module, autoplay, force = false) { if (active === module && !force) return; if (active) halt('', false); active = module; currentPage = module.id; states.get(module.id).playing = Boolean(autoplay); window.__historyCalls.push({ kind: 'activate', id: module.id, scene: states.get(module.id).scene }); }
    ${routing}
    ${source.slice(resizeStart, resizeEnd)}
    ${source.split('\n').find(line => line.includes('function interruptNavigation(){'))}
    ${cleanup}
    ${lifecycle}
    window.addEventListener('hashchange', restoreHistory); window.addEventListener('popstate', restoreHistory);
    return { navigate, arbitrate, restoreHistory, syncPageHistory, interruptNavigation, cleanup, select(id, scene) { states.get(id).scene = scene; activate(modules.find(module => module.id === id), false, true); }, state: id => states.get(id), snapshot: () => ({ active: active?.id, currentPage, navigationTarget }), setPlaying(id, value) { states.get(id).playing = value; } };
  }());`);
  return { win, doc, calls, api: win.__HISTORY_CONTRACT__, nativeRestore: top => {if (win.history.scrollRestoration === 'auto') win.scrollY = top;}, pendingSmooth, close: () => { win.__HISTORY_CONTRACT__.cleanup();pendingSmooth.forEach(timer => clearTimeout(timer));dom.window.close(); } };
}

const results = {};
{
  const f = fixture();
  try {
    f.win.history.replaceState({ retained: 'existing-state' }, '', f.win.location.href);
    f.api.arbitrate();
    f.api.select('assistant', 'system-ai-artworks');
    assert.equal(f.win.location.hash, '#welcome', '离屏select保留来源页地址');
    f.api.navigate('assistant'); f.api.arbitrate();
    assert.equal(f.win.location.hash, '#assistant');
    assert.equal(f.win.history.length, 2, '明确导航创建一个历史项');
    assert.equal(f.win.history.state.sjtuStory.scene, 'system-ai-artworks');
    assert.equal(f.win.history.state.retained, 'existing-state');
    assert.equal(f.win.location.pathname, '/brief.html'); assert.equal(f.win.location.search, '?source=reader');
    f.api.navigate('assistant'); f.api.arbitrate(true);
    assert.equal(f.win.history.length, 2, '重复导航与布局同步不增加历史项');
    f.api.setPlaying('assistant', false); f.api.arbitrate(true);
    assert.equal(f.api.state('assistant').playing, false, '地址同步保留暂停');
    results.explicitNavigationAndOffscreenSceneSelection = 'passed';
  } finally { f.close(); }
}
{
  const f = fixture();
  try {
    f.api.arbitrate(); const length = f.win.history.length;
    f.win.scrollY = 720; f.api.arbitrate();
    assert.equal(f.win.location.hash, '#overview'); assert.equal(f.win.history.length, length);
    f.win.scrollY = 2880; f.api.arbitrate();
    assert.equal(f.win.location.hash, '#story-end'); assert.equal(f.win.history.length, length);
    results.visiblePageReplacementWithoutHistorySpam = 'passed';
  } finally { f.close(); }
}
{
  const f = fixture();
  try {
    f.api.arbitrate(); f.api.select('assistant', 'system-ai-artworks'); f.api.navigate('assistant'); f.api.arbitrate();
    f.api.navigate('materials'); f.api.arbitrate();
    f.api.state('assistant').scene = 'survey-story';
    const length = f.win.history.length, before = f.calls.filter(call => call.kind === 'flow').length;
    f.win.history.back(); await settle();
    assert.equal(f.win.location.hash, '#assistant');
    assert.equal(f.api.state('assistant').scene, 'system-ai-artworks', '后退恢复对应AI场景');
    f.api.arbitrate();
    assert.equal(f.api.snapshot().active, 'assistant');
    assert.equal(f.calls.filter(call => call.kind === 'flow').length, before + 1, 'popstate/hashchange仅导航一次');
    assert.equal(f.api.state('assistant').playing, false);
    f.win.dispatchEvent(new f.win.HashChangeEvent('hashchange')); f.api.arbitrate();
    assert.equal(f.calls.filter(call => call.kind === 'flow').length, before + 1, '到达目标后重复事件也去重');
    f.win.history.back(); await settle(); f.api.arbitrate(); assert.equal(f.win.location.hash, '#welcome');
    f.win.history.forward(); await settle(); f.api.arbitrate();
    assert.equal(f.win.location.hash, '#assistant'); assert.equal(f.api.state('assistant').scene, 'system-ai-artworks');
    f.win.history.forward(); await settle(); f.api.arbitrate(); assert.equal(f.win.location.hash, '#materials');
    assert.equal(f.win.history.length, length, '历史恢复不新增记录');
    results.actualBackForwardSceneRestoreAndDeduplication = 'passed';
  } finally { f.close(); }
}
{
  const f = fixture('#materials');
  try {
    f.api.navigate('materials'); f.api.arbitrate(); assert.equal(f.win.history.length, 1, '直链启动不新增历史项');
    assert.equal(f.win.scrollY, 2160, '定位扣除页头高度');
    f.win.location.hash = '#assistant'; await settle(); f.api.arbitrate();
    assert.equal(f.api.snapshot().active, 'assistant');
    assert.ok(f.calls.some(call => call.kind === 'flow' && call.id === 'assistant'), '原生hash导航同步FLOW页锁');
    const count = f.calls.length;
    f.win.history.pushState({}, '', '#unknown'); f.win.dispatchEvent(new f.win.HashChangeEvent('hashchange'));
    assert.equal(f.calls.length, count, '无效片段不触发导航');
    f.api.cleanup(); const stopped = f.calls.length;
    assert.equal(f.win.history.scrollRestoration, 'auto', '清理恢复原生历史滚动设置');
    f.win.history.pushState({}, '', '#overview'); f.win.dispatchEvent(new f.win.PopStateEvent('popstate'));
    f.win.dispatchEvent(new f.win.HashChangeEvent('hashchange'));
    assert.equal(f.calls.length, stopped, '清理后移除历史监听');
    results.directLinksNativeHashAndCleanup = 'passed';
  } finally { f.close(); }
}
{
  const f = fixture('#overview', false);
  try {
    f.api.navigate('story-end'); f.api.arbitrate();
    assert.equal(f.win.location.hash, '#story-end');
    f.win.history.back(); await settle(); f.api.arbitrate();
    assert.equal(f.win.location.hash, '#overview');
    assert.equal(f.api.snapshot().active, 'overview');
    results.footerHistoryWithoutLanding = 'passed';
  } finally { f.close(); }
}
{
  const f = fixture('#welcome', true, true);
  try {
    f.api.arbitrate(); f.api.select('assistant', 'system-ai-artworks');
    f.api.navigate('assistant'); f.api.arbitrate();
    f.api.navigate('materials'); f.api.arbitrate();
    assert.equal(f.pendingSmooth.size, 1, '新导航取消旧smooth，仅保留当前动画');
    f.win.history.back(); await settle(); f.api.arbitrate();
    assert.equal(f.api.snapshot().navigationTarget, 'assistant', '首次对齐后仍保留历史恢复锁');
    assert.equal(f.pendingSmooth.size, 0, '历史恢复取消进行中的smooth');
    f.win.history.forward(); await settle(); f.api.arbitrate();
    assert.equal(f.win.history.scrollRestoration, 'manual');
    f.nativeRestore(1440); f.api.arbitrate();
    assert.equal(f.win.scrollY, 2160, '原生像素恢复不覆盖模块定位');
    f.win.scrollY = 1440; f.api.arbitrate(true);
    assert.equal(f.win.scrollY, 2160, '锁期晚滚动先纠正，布局回调也不能改错章节');
    assert.equal(f.api.snapshot().active, 'materials');
    assert.equal(f.win.location.hash, '#materials');
    assert.equal(f.win.__SJTU_FLOW__.snapshot().page, 'materials');
    await new Promise(resolve => setTimeout(resolve, 1800));
    f.api.arbitrate();
    assert.equal(f.api.snapshot().navigationTarget, null, '历史恢复锁最终释放');
    assert.equal(f.win.scrollY, 2160, '锁结束后旧smooth没有残留回调');
    assert.equal(f.win.location.hash, '#materials');
    assert.equal(f.api.snapshot().active, f.win.__SJTU_FLOW__.snapshot().page);
    results.rapidHistoryCancellationAndDelayedScrollCorrection = 'passed';
  } finally { f.close(); }
}
{
  const f = fixture('#welcome', true, true);
  try {
    f.api.arbitrate(); f.api.select('assistant', 'system-ai-artworks'); f.api.navigate('assistant'); f.api.arbitrate();
    f.api.state('assistant').records = [{ label: '作品已打开', status: 'passed' }];
    f.api.state('materials').records = [];
    f.api.navigate('materials');
    assert.equal(f.api.snapshot().active, undefined, '新目标尚未被激活');
    const length = f.win.history.length;
    f.win.dispatchEvent(new f.win.PageTransitionEvent('pagehide', { persisted: true }));
    assert.equal(f.api.snapshot().navigationTarget, null, '缓存前取消旧导航锁');
    f.win.dispatchEvent(new f.win.PageTransitionEvent('pageshow', { persisted: true })); f.api.arbitrate();
    assert.equal(f.api.snapshot().active, 'materials', 'BFCache恢复待到达章节而非旧active/currentPage');
    assert.equal(f.win.__SJTU_FLOW__.snapshot().page, 'materials');
    assert.equal(f.win.location.hash, '#materials'); assert.equal(f.win.scrollY, 2160);
    assert.equal(f.api.state('materials').playing, false);
    assert.equal(f.api.state('materials').manualRequested, true);
    assert.equal(f.api.state('assistant').scene, 'system-ai-artworks');
    assert.deepEqual(Array.from(f.api.state('assistant').records, row => row.label), ['作品已打开']);
    assert.deepEqual(Array.from(f.api.state('materials').records, row => row.label), []);
    assert.equal(f.win.history.length, length, '恢复不新增历史');
    assert.equal(f.win.history.scrollRestoration, 'manual');
    assert.equal(f.pendingSmooth.size, 0, '恢复取消被冻结的旧smooth');
    results.bfcachePendingNavigationPreservesTargetAndContext = 'passed';
  } finally { f.close(); }
}
{
  const f = fixture();
  try {
    f.api.arbitrate(); f.api.select('assistant', 'system-ai-artworks'); f.api.navigate('assistant'); f.api.arbitrate();
    f.api.state('assistant').records = [{ label: '预览已核验', status: 'passed' }]; f.api.setPlaying('assistant', true);
    f.win.dispatchEvent(new f.win.PageTransitionEvent('pagehide', { persisted: true }));
    f.win.dispatchEvent(new f.win.PageTransitionEvent('pageshow', { persisted: true })); f.api.arbitrate();
    assert.equal(f.api.snapshot().active, 'assistant'); assert.equal(f.api.state('assistant').playing, false);
    assert.equal(f.api.state('assistant').scene, 'system-ai-artworks');
    assert.deepEqual(Array.from(f.api.state('assistant').records, row => row.label), ['预览已核验']);
    f.win.dispatchEvent(new f.win.PageTransitionEvent('pagehide', { persisted: false }));
    const stopped = f.calls.length;
    f.win.dispatchEvent(new f.win.PageTransitionEvent('pageshow', { persisted: true }));
    assert.equal(f.calls.length, stopped, '非缓存离开后不能被pageshow复活');
    assert.equal(f.win.history.scrollRestoration, 'auto');
    results.bfcacheStablePauseAndNonPersistedCleanup = 'passed';
  } finally { f.close(); }
}
{
  const f = fixture();
  try {
    f.api.arbitrate(); f.api.select('assistant', 'system-ai-artworks'); f.api.navigate('assistant'); f.api.arbitrate();
    f.api.navigate('materials'); f.api.arbitrate();
    f.win.history.back(); await settle();
    assert.equal(f.api.snapshot().active, undefined);
    assert.equal(f.api.snapshot().navigationTarget, 'assistant', '尚未激活的历史恢复也有待到达目标');
    f.win.dispatchEvent(new f.win.PageTransitionEvent('pagehide', { persisted: true }));
    assert.equal(f.api.snapshot().navigationTarget, null, 'BFCache取消旧history恢复锁');
    f.win.dispatchEvent(new f.win.PageTransitionEvent('pageshow', { persisted: true })); f.api.arbitrate();
    assert.equal(f.api.snapshot().active, 'assistant'); assert.equal(f.win.__SJTU_FLOW__.snapshot().page, 'assistant');
    assert.equal(f.api.state('assistant').scene, 'system-ai-artworks'); assert.equal(f.api.state('assistant').playing, false);
    assert.equal(f.win.location.hash, '#assistant');
    f.api.navigate('overview'); f.api.arbitrate();
    assert.equal(f.api.snapshot().active, 'overview', '恢复后新导航替换恢复锁');
    results.bfcacheDuringHistoryRestorationAndSubsequentNavigation = 'passed';
  } finally { f.close(); }
}
console.log(JSON.stringify({ browserUsed: false, environment: 'jsdom actual History API and extracted runtime routing', results }));
