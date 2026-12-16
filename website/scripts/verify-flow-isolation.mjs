/** 无浏览器行为回归：窗口隔离、外层单步、手势跨区域与 BFCache。 */
import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';

class Target {
  listeners = new Map();
  addEventListener(type, fn) { if (!this.listeners.has(type)) this.listeners.set(type, new Set()); this.listeners.get(type).add(fn); }
  removeEventListener(type, fn) { this.listeners.get(type)?.delete(fn); }
  dispatchEvent(event) { for (const fn of [...(this.listeners.get(event.type) || [])]) fn(event); }
}
const flowPath = fileURLToPath(new URL('../public/flow.js', import.meta.url));
function fixture(reduce = false) {
  let now = 10, serial = 0;
  const timers = new Map(), rafs = new Map(), calls = [];
  const win = new Target();
  Object.assign(win, { scrollY: 0, scrollX: 0, innerHeight: 692, location: { hash: '' }, matchMedia: () => ({ matches: reduce }), getComputedStyle: node => ({ overflowY: node.overflowY || 'visible', lineHeight: '20px' }), scrollTo: value => { win.scrollY = value.top; } });
  const ids = ['welcome', ...Array.from({ length: 12 }, (_, i) => 'm' + i), 'story-end'];
  const pages = new Map(ids.map((id, i) => [id, { getBoundingClientRect: () => ({ top: 72 + i * 620 - win.scrollY, height: 620 }) }]));
  const inner = new Target(), nested = new Target(), doc = new Target();
  for (const frameDoc of [inner, nested]) {
    frameDoc.defaultView = Object.assign(new Target(), { getComputedStyle: win.getComputedStyle });
    frameDoc.documentElement = {}; frameDoc.body = {}; frameDoc.scrollingElement = { scrollTop: 0, scrollHeight: 792, clientHeight: 792 };
    frameDoc.querySelectorAll = () => [];
  }
  const nestedFrame = Object.assign(new Target(), { contentDocument: nested, isConnected: true });
  inner.querySelectorAll = () => [nestedFrame];
  const frame = Object.assign(new Target(), { contentDocument: inner, isConnected: true });
  Object.assign(doc, { defaultView: win, body: {}, documentElement: {}, scrollingElement: { scrollTop: 0, scrollHeight: 8752, clientHeight: 692 }, getElementById: id => pages.get(id), querySelector: () => ({ getBoundingClientRect: () => ({ height: 72 }) }), querySelectorAll: () => [frame] });
  win.__SJTU_SCROLL_SHOWCASE__ = { modules: ids.slice(1, -1).map(id => ({ id })), navigate(id) { calls.push(id); win.__SJTU_FLOW__.beginNavigation(id); win.scrollY = ids.indexOf(id) * 620; } };
  vm.runInNewContext(fs.readFileSync(flowPath, 'utf8'), { window: win, document: doc, performance: { now: () => now }, MutationObserver: class { observe() {} disconnect() {} }, setTimeout(fn, ms) { const id = ++serial; timers.set(id, { fn, due: now + ms }); return id; }, clearTimeout: id => timers.delete(id), requestAnimationFrame(fn) { const id = ++serial; rafs.set(id, fn); return id; }, cancelAnimationFrame: id => rafs.delete(id), Map, Math, Number, parseFloat });
  function advance(ms) { now += ms; for (const [id, task] of [...timers]) if (task.due <= now) { timers.delete(id); task.fn(); } }
  function target(inside = false, frameDoc = doc, props = {}) { return { nodeType: 1, parentElement: frameDoc.body, closest: selector => inside && selector.includes('.story-demobox') ? {} : null, ...props }; }
  function wheel(frameDoc, node, delta, extra = {}) { const event = { type: 'wheel', target: node, deltaY: delta, deltaX: 0, deltaMode: 0, cancelable: true, prevented: false, preventDefault() { this.prevented = true; }, ...extra }; frameDoc.dispatchEvent(event); return event; }
  function touchStart(frameDoc, node, y = 300) { frameDoc.dispatchEvent({ type: 'touchstart', target: node, touches: [{ clientX: 0, clientY: y }] }); }
  function touchMove(frameDoc, node, y) { const event = { type: 'touchmove', target: node, touches: [{ clientX: 0, clientY: y }], cancelable: true, prevented: false, preventDefault() { this.prevented = true; } }; frameDoc.dispatchEvent(event); return event; }
  return { win, doc, inner, nested, ids, calls, advance, target, wheel, touchStart, touchMove };
}

const results = {};
{
  const f = fixture(), windowRegions = ['空白', '窗口标题栏', 'AI问卷DOM', 'SVG子节点'];
  for (const region of windowRegions) for (const delta of [-30000, 30000]) {
    f.advance(500); assert(f.wheel(f.doc, f.target(true), delta).prevented, region);
    assert.equal(f.calls.length, 0, region);
  }
  const outside = f.target();
  assert(f.wheel(f.doc, outside, 30000, { composedPath: () => [outside, f.target(true)] }).prevented);
  assert.equal(f.calls.length, 0);
  results.windowRegionsAndComposedPath = 'passed';
}
{
  const f = fixture();
  for (const d of [f.doc, f.inner, f.nested]) {
    const reader = f.target(d === f.doc, d, { overflowY: 'auto', scrollTop: 100, scrollHeight: 800, clientHeight: 200 });
    for (const delta of [-60, 60]) { f.advance(500); assert(!f.wheel(d, reader, delta).prevented); }
    reader.scrollTop = 0; assert(f.wheel(d, reader, -30000).prevented);
    reader.scrollTop = 600; assert(f.wheel(d, reader, 30000).prevented);
    assert.equal(f.calls.length, 0);
  }
  for (const d of [f.inner, f.nested]) for (const delta of [-30000, 30000]) { f.advance(500); assert(f.wheel(d, f.target(false, d), delta).prevented); }
  assert.equal(f.calls.length, 0);
  results.internalScrollingAndBothEdges = 'passed';
}
{
  const f = fixture(); f.wheel(f.doc, f.target(true), 30000);
  for (let i = 0; i < 120; i++) { f.advance(10); assert(f.wheel(f.doc, f.target(), 30000).prevented); }
  assert.equal(f.calls.length, 0); assert.equal(f.win.__SJTU_FLOW__.snapshot().wheelGestureOrigin, 'inside');
  f.advance(500); f.wheel(f.doc, f.target(), 30000); assert.deepEqual(f.calls, ['m0']);
  results.gestureStartingInsideRemainsIsolated = 'passed';
}
{
  const f = fixture(); f.wheel(f.doc, f.target(), 30000);
  const reader = f.target(true, f.doc, { overflowY: 'auto', scrollTop: 100, scrollHeight: 800, clientHeight: 200 });
  assert(!f.wheel(f.doc, reader, 60).prevented);
  for (let i = 0; i < 120; i++) { f.advance(10); f.wheel(f.doc, f.target(), 30000); }
  assert.deepEqual(f.calls, ['m0']); assert.equal(f.win.scrollY, 620);
  f.advance(500); f.wheel(f.doc, f.target(), 30000); assert.deepEqual(f.calls, ['m0', 'm1']);
  f.wheel(f.doc, f.target(), -30000); assert.equal(f.calls.length, 2);
  f.advance(500); f.wheel(f.doc, f.target(), -30000); assert.equal(f.calls.at(-1), 'm0');
  results.outsideOneStepAndInsideScrollDuringLock = 'passed';
}
{
  const f = fixture();
  for (const d of [f.doc, f.inner, f.nested]) for (const y of [30, 570]) {
    f.touchStart(d, f.target(d === f.doc, d)); assert(f.touchMove(d, f.target(d === f.doc, d), y).prevented);
    assert.equal(f.calls.length, 0);
  }
  f.touchStart(f.doc, f.target(true)); assert(f.touchMove(f.doc, f.target(), 30).prevented); assert.equal(f.calls.length, 0);
  const reader = f.target(true, f.doc, { overflowY: 'auto', scrollTop: 100, scrollHeight: 800, clientHeight: 200 });
  f.touchStart(f.doc, reader); assert(!f.touchMove(f.doc, reader, 230).prevented);
  f.touchStart(f.doc, f.target()); for (const y of [230, 160, 90, 20]) f.touchMove(f.doc, f.target(), y);
  assert.deepEqual(f.calls, ['m0']);
  results.touchIsolationAndOutsideOneStep = 'passed';
}
{
  const f = fixture(true);
  for (const extra of [{ deltaX: 100 }, { ctrlKey: true }, { metaKey: true }, { shiftKey: true }]) assert(!f.wheel(f.doc, f.target(), 60, extra).prevented);
  assert.equal(f.calls.length, 0);
  f.win.__SJTU_FLOW__.beginNavigation('m8'); f.win.scrollY = 9 * 620; f.advance(500);
  const key = { type: 'keydown', target: f.doc.body, key: 'PageDown', preventDefault() {}, stopPropagation() {} };
  f.win.dispatchEvent(key); assert.equal(f.calls.at(-1), 'm9');
  f.win.dispatchEvent({ type: 'pagehide', persisted: true }); assert(f.win.__SJTU_FLOW__.snapshot().suspended);
  f.win.dispatchEvent({ type: 'pageshow', persisted: true }); assert(f.win.__SJTU_FLOW__.snapshot().active);
  const count = f.calls.length; f.wheel(f.inner, f.target(false, f.inner), 30000); assert.equal(f.calls.length, count);
  f.win.__SJTU_FLOW__.cleanup(); assert.equal(f.doc.listeners.get('wheel').size, 0); assert.equal(f.inner.listeners.get('wheel').size, 0);
  results.zoomKeyboardDirectoryReducedMotionAndBfcache = 'passed';
}
console.log(JSON.stringify({ version: '20261216-flow-3', browserUsed: false, results }));
