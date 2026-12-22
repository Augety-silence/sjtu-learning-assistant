/** 执行真实 boot 的异步启动和 document.open 生命周期，验证加载前的场景选择。 */
import fs from 'node:fs';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const require = createRequire(new URL('../../dashboard-web/package.json', import.meta.url));
const { JSDOM } = require('jsdom');
const source = fs.readFileSync(new URL('../public/boot.js', import.meta.url), 'utf8');
const resources = Object.fromEntries(Array.from({ length: 441 }, (_, i) => [i ? 'sample-' + i : 'tests/fixtures/product-gallery.html', { text: '' }]));
const bytes = new TextEncoder().encode(JSON.stringify(resources));

async function fixture(pending, hash, reject = false) {
  const dom = new JSDOM('<!doctype html><html><body><div class="download-copy"><a class="download-explore" href="#overview">了解功能</a><a href="/download">下载</a></div></body></html>', { url: 'https://example.test/site/' + hash, runScripts: 'outside-only', pretendToBeVisual: true });
  const win = dom.window, calls = [];
  Object.assign(win, { TextEncoder, TextDecoder, AbortController, DOMException, DecompressionStream: undefined });
  win.__SJTU_PENDING_DEMO__ = pending;
  win.fetch = async () => {
    await new Promise(resolve => setTimeout(resolve, 5));
    if (reject) throw new Error('测试网络中断');
    return { ok: true, arrayBuffer: async () => bytes.buffer };
  };
  win.__SJTU_BOOT_GALLERY__ = value => {
    assert.equal(Object.keys(value).length, 441);
    win.document.open();
    win.document.write('<!doctype html><html><head></head><body><div class="story-landing"><div class="download-copy"><a class="download-explore">继续</a></div></div><div class="story-footer"><div class="download-copy"><a class="download-explore">返回</a></div></div></body></html>');
    win.document.close();
    win.__SJTU_GALLERY__ = {};
    win.__SJTU_SCROLL_SHOWCASE__ = {
      modules: Array.from({ length: 12 }, (_, i) => ({ id: i ? 'm-' + i : 'assistant', scenes: i ? ['sample'] : ['survey-story', 'system-ai-artworks'] })),
      select: (id, scene, autoplay) => { calls.push(['select', id, scene, autoplay]); return true; },
      navigate: id => calls.push(['navigate', id])
    };
  };
  win.eval(source);
  const deadline = Date.now() + 2000;
  while (!['started', 'failed'].includes(win.__SJTU_LOADING__.snapshot().state) && Date.now() < deadline) await new Promise(resolve => setTimeout(resolve, 10));
  return { win, calls, close: () => dom.window.close() };
}

const checks = [];
{
  const f = await fixture({ module: 'assistant', scene: 'system-ai-artworks' }, '#assistant');
  assert.equal(f.win.__SJTU_LOADING__.snapshot().state, 'started');
  assert.deepEqual(f.calls, [['select', 'assistant', 'system-ai-artworks', false], ['navigate', 'assistant']]);
  assert.equal(f.win.__SJTU_PENDING_DEMO__, undefined);
  assert.equal(f.win.document.querySelectorAll('[data-learning-scenes]').length, 2);
  checks.push('加载前选择作品，重建后只选作品且不自动执行'); f.close();
}
{
  const f = await fixture(undefined, '#assistant');
  assert.deepEqual(f.calls, [['navigate', 'assistant']]);
  checks.push('普通AI链接保留原默认场景'); f.close();
}
{
  const f = await fixture({ module: 'assistant', scene: 'unknown' }, '#assistant');
  assert.deepEqual(f.calls, [['navigate', 'assistant']]);
  checks.push('无效场景不会调用选择API或阻断既有导航'); f.close();
}
{
  const f = await fixture({ module: 'assistant', scene: 'system-ai-artworks' }, '#assistant', true);
  assert.equal(f.win.__SJTU_LOADING__.snapshot().state, 'failed');
  assert.equal(f.win.document.querySelector('.story-boot-status button').hidden, false);
  assert.ok(f.win.document.querySelector('a[href="/download"]'));
  assert.deepEqual(f.calls, []);
  checks.push('资源失败可重试，下载保留且不假称场景已打开'); f.close();
}
console.log(JSON.stringify({ environment: 'jsdom执行真实boot，模拟网络与Gallery', browserUsed: false, checks }));
