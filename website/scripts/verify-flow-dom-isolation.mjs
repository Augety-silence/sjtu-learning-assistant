/** 实际 DOM 事件回归：独立轮播、iframe、全屏键盘及惯性隔离。 */
import fs from 'node:fs';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(new URL('../../dashboard-web/package.json', import.meta.url));
const { JSDOM } = require('jsdom');
const source = fs.readFileSync(new URL('../public/flow.js', import.meta.url), 'utf8');

function fixture() {
  const dom = new JSDOM('<!doctype html><html><body><header class="story-header"></header><section id="welcome"></section><section id="overview"><div data-sjtu-input-isolation><div class="reader" tabindex="0" style="overflow-y:auto">阅读内容</div><button>轮播操作</button><iframe></iframe></div></section><section id="materials"></section><footer id="story-end"></footer></body></html>', { url: 'https://example.test/#welcome', runScripts: 'outside-only' });
  const win = dom.window, doc = win.document, calls = [], timers = new Map();
  let now = 10, serial = 0, fullscreen = null;
  const ids = ['welcome', 'overview', 'materials', 'story-end'];
  Object.defineProperty(win.performance, 'now', { value: () => now });
  Object.defineProperty(doc, 'fullscreenElement', { get: () => fullscreen });
  win.matchMedia = () => ({ matches: true });
  win.scrollTo = ({ top }) => { Object.defineProperty(win, 'scrollY', { configurable: true, value: top }); };
  win.setTimeout = (fn, ms) => { const id = ++serial; timers.set(id, { fn, due: now + ms }); return id; };
  win.clearTimeout = id => timers.delete(id);
  win.requestAnimationFrame = () => ++serial;
  win.cancelAnimationFrame = () => {};
  doc.querySelector('header').getBoundingClientRect = () => ({ height: 72 });
  ids.forEach((id, index) => { doc.getElementById(id).getBoundingClientRect = () => ({ top: 72 + index * 620 - win.scrollY }); });
  win.__SJTU_SCROLL_SHOWCASE__ = { modules: [{ id: 'overview' }, { id: 'materials' }], navigate(id) { calls.push(id); win.__SJTU_FLOW__.beginNavigation(id); win.scrollTo({ top: ids.indexOf(id) * 620 }); } };
  win.eval(source);
  function advance(ms) { now += ms; for (const [id, task] of [...timers]) if (task.due <= now) { timers.delete(id); task.fn(); } }
  function dimensions(node, top = 100) {
    Object.defineProperties(node, { scrollHeight: { configurable: true, value: 800 }, clientHeight: { configurable: true, value: 200 }, scrollTop: { configurable: true, writable: true, value: top } });
  }
  function wheel(target, delta = 80) { const event = new target.ownerDocument.defaultView.WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: delta }); target.dispatchEvent(event); return event; }
  function key(target, name) { const event = new win.KeyboardEvent('keydown', { bubbles: true, cancelable: true, key: name }); target.dispatchEvent(event); return event; }
  function touch(target, type, y) {
    const event = new win.Event(type, { bubbles: true, cancelable: type === 'touchmove' });
    Object.defineProperty(event, 'touches', { value: type === 'touchend' ? [] : [{ clientX: 100, clientY: y }] });
    target.dispatchEvent(event); return event;
  }
  return { win, doc, calls, advance, dimensions, wheel, key, touch, fullscreen: value => { fullscreen = value; }, close: () => { win.__SJTU_FLOW__.cleanup(); dom.window.close(); } };
}

const results = {};
{
  const f = fixture(), region = f.doc.querySelector('[data-sjtu-input-isolation]'), reader = region.querySelector('.reader');
  f.dimensions(reader);
  assert.equal(f.wheel(reader).defaultPrevented, false, '轮播内仍可阅读');
  reader.scrollTop = 600;
  assert.equal(f.wheel(reader).defaultPrevented, true, '滚到底部不翻章');
  assert.equal(f.key(reader, 'PageDown').defaultPrevented, true, '键盘到底部不翻章');
  f.touch(region, 'touchstart', 300);
  assert.equal(f.touch(region, 'touchmove', 180).defaultPrevented, true);
  f.touch(region, 'touchend', 180);
  for (let i = 0; i < 50; i++) { f.advance(10); assert.equal(f.wheel(f.doc.body).defaultPrevented, true, '同一手势从轮播移出仍隔离'); }
  assert.deepEqual(f.calls, []);
  f.advance(300); f.wheel(f.doc.body);
  for (let i = 0; i < 100; i++) { f.advance(10); f.wheel(f.doc.body); }
  assert.deepEqual(f.calls, ['overview'], '外层惯性只切一章');
  results.carouselReadingEdgesAndInertia = 'passed'; f.close();
}
{
  const f = fixture(), frame = f.doc.querySelector('[data-sjtu-input-isolation] iframe');
  assert.equal(f.win.__SJTU_FLOW__.snapshot().frames, 1, '发现独立轮播iframe');
  assert.equal(f.win.__SJTU_FLOW__.snapshot().documents, 2);
  assert.equal(f.wheel(frame.contentDocument.body, 500).defaultPrevented, true);
  assert.deepEqual(f.calls, []);
  f.win.__SJTU_FLOW__.cleanup();
  assert.equal(f.wheel(frame.contentDocument.body, 500).defaultPrevented, false, '清理子文档监听');
  results.carouselIframeDiscoveryAndCleanup = 'passed'; f.close();
}
{
  const f = fixture(), region = f.doc.querySelector('[data-sjtu-input-isolation]');
  let legacyCalls = 0, controlCalls = 0;
  f.doc.addEventListener('keydown', event => { if (!event.defaultPrevented && event.target === f.doc.body && ['PageDown', 'PageUp'].includes(event.key)) legacyCalls++; });
  f.fullscreen(region);
  for (const name of ['PageDown', 'PageUp', 'ArrowDown', 'ArrowUp', 'Home', 'End', ' ']) assert.equal(f.key(f.doc.body, name).defaultPrevented, true);
  const button = region.querySelector('button');
  button.addEventListener('keydown', () => controlCalls++);
  assert.equal(f.key(button, ' ').defaultPrevented, false, '全屏控件仍接收默认键盘操作');
  assert.equal(controlCalls, 1); assert.equal(legacyCalls, 0); assert.deepEqual(f.calls, []);
  f.fullscreen(null); f.key(f.doc.body, 'PageDown');
  assert.deepEqual(f.calls, ['overview'], '退出全屏恢复章节键盘导航');
  results.fullscreenKeyboardAndControlDefaults = 'passed'; f.close();
}
console.log(JSON.stringify({ browserUsed: false, environment: 'jsdom DOM events', results }));
