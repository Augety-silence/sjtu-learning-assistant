/** 墨流在轮播文字变化后重新避让；不借助截图假定 GPU 或真机性能。 */
import fs from 'node:fs';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { createHash } from 'node:crypto';
import { enhanceLearningScenes } from './enhance-learning-scenes.mjs';

const require = createRequire(new URL('../../dashboard-web/package.json', import.meta.url));
const { JSDOM } = require('jsdom');
const source = fs.readFileSync(new URL('../public/particles.js', import.meta.url), 'utf8');
const settle = () => new Promise(resolve => setTimeout(resolve, 10));
function fixture(reduced = false) {
  const dom = new JSDOM('<!doctype html><html><body><main class="story-shell"><header class="story-header"></header><section id="welcome" class="story-landing"><div class="download-layout"><div class="download-copy"><p class="sample">课程样例</p></div><div class="download-channels"><button>下载</button></div></div></section><footer id="story-end" class="story-footer story-download"><div class="download-layout"><div class="download-copy"><p>Word 示例</p></div><div class="download-channels"><button>下载</button></div></div></footer></main><div class="story-live" hidden></div></body></html>', { runScripts: 'outside-only', pretendToBeVisual: true });
  const win = dom.window, doc = win.document, transforms = [], raf = new Map();
  let next = 0, hidden = false;
  Object.defineProperty(doc, 'hidden', { get: () => hidden });
  Object.defineProperty(win, 'innerHeight', { value: 900 });
  win.matchMedia = () => ({ matches: reduced, addEventListener() {}, removeEventListener() {} });
  win.requestAnimationFrame = callback => { raf.set(++next, callback); return next; };
  win.cancelAnimationFrame = id => raf.delete(id);
  win.HTMLElement.prototype.getBoundingClientRect = function () {
    if (this.classList.contains('story-header')) return { left: 0, top: 0, right: 1400, bottom: 72, width: 1400, height: 72 };
    const footer = Boolean(this.closest('.story-footer'));
    return { left: 0, top: footer ? 900 : 0, right: 1400, bottom: footer ? 1800 : 900, width: 1400, height: 900 };
  };
  win.Range.prototype.getClientRects = () => [];
  win.HTMLCanvasElement.prototype.getContext = function () {
    const canvas = this;
    return new Proxy({ setTransform() { transforms.push(canvas); } }, { get(target, key) { return key in target ? target[key] : () => {}; } });
  };
  win.eval(source);
  return { win, doc, transforms, raf, api: win.__SJTU_PARTICLES__, setHidden(value) { hidden = value; doc.dispatchEvent(new win.Event('visibilitychange')); }, close() { win.__SJTU_PARTICLES__.cleanup(); dom.window.close(); } };
}

const checks = [];
{
  const f = fixture();
  try {
    assert.equal(f.api.snapshot().canvasCount, 2);
    const before = f.transforms.length, node = f.doc.querySelector('.sample');
    node.textContent = '讲义样例'; node.textContent = 'Word 真实正文'; node.textContent = '课程复习计划.docx';
    await settle();
    assert.equal(f.transforms.length - before, 1, '同一批三次文字变化仅重测所属页');
    assert.equal(f.api.snapshot().loops, 1, '内容测量没有新增绘制循环');
    f.api.cleanup(); const stopped = f.transforms.length;
    node.textContent = '卸载后变化'; await settle();
    assert.equal(f.transforms.length, stopped); assert.equal(f.raf.size, 0);
    checks.push('轮播同尺寸换文案重新避让，批次合并且卸载清理');
  } finally { f.close(); }
}
{
  const f = fixture();
  try {
    f.setHidden(true); const before = f.transforms.length;
    f.doc.querySelector('.sample').textContent = '后台新内容'; await settle();
    assert.equal(f.transforms.length, before); assert.equal(f.raf.size, 0);
    f.setHidden(false);
    assert.equal(f.transforms.length - before, 2, '恢复可见后重新测量首尾页面');
    assert.equal(f.api.snapshot().loops, 1);
    checks.push('后台停止测量和绘制，恢复重测并保持单循环');
  } finally { f.close(); }
}
{
  const f = fixture(true);
  try {
    const before = f.transforms.length;
    f.doc.querySelector('.sample').textContent = '减少动态仍能阅读新的内容'; await settle();
    assert.equal(f.transforms.length - before, 1); assert.equal(f.raf.size, 0);
    assert.equal(f.api.snapshot().reducedMotion, true);
    checks.push('减少动态设置仍刷新静态避让，不启动动画');
  } finally { f.close(); }
}
{
  const publicDir = new URL('../public/', import.meta.url).pathname;
  const html = enhanceLearningScenes(fs.readFileSync(new URL('../public/index.html', import.meta.url), 'utf8'), publicDir);
  const value = html.match(/data-site-assets="([^"]+)"/)[1];
  const effects = JSON.parse(Buffer.from(value, 'base64').toString());
  assert.equal(effects['particles.js'], createHash('sha256').update(source).digest('hex'));
  checks.push('粒子资源内容指纹进入启动清单，旧缓存不能沿用');
}
console.log(JSON.stringify({ environment: 'jsdom、Canvas测量边界与真实MutationObserver；无像素或GPU性能证明', checks, passed: checks.length }));
