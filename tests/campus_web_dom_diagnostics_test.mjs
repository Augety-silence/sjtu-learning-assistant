import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';

const require = createRequire(new URL('../dashboard-web/package.json', import.meta.url));
const { JSDOM } = require('jsdom');
const source = readFileSync(new URL('../sjtu_learning_assistant/campus_web_dom.js', import.meta.url), 'utf8');
const fixture = (html, url = 'https://libseat.sjtu.edu.cn/') => {
  const dom = new JSDOM(html, { url, runScripts: 'outside-only' });
  const { window } = dom;
  Object.defineProperty(window.HTMLElement.prototype, 'innerText', { get() { return this.textContent; } });
  window.HTMLElement.prototype.getClientRects = () => [{ width: 100, height: 30 }];
  window.HTMLElement.prototype.getBoundingClientRect = () => ({ left: 0, top: 0, width: 100, height: 30 });
  const read = () => JSON.parse(window.eval(source.replace('CAMPUS_ARGS', JSON.stringify({ operation: 'read' }))));
  return { dom, window, read };
};

{
  const f = fixture('<iframe id="same" src="/reserve/form?token=PRIVATE_QUERY#PRIVATE_FRAGMENT"></iframe>' +
    '<iframe id="cross" src="https://user:PRIVATE_PASSWORD@example.org/form?ticket=PRIVATE_TICKET"></iframe>' +
    '<iframe id="inline" src="data:text/html,PRIVATE_HTML"></iframe><iframe hidden src="/hidden"></iframe>');
  const same = f.window.document.getElementById('same');
  Object.defineProperty(same, 'contentDocument', { get() {
    return new Proxy({}, { get() { throw Error('Frame document content must not be read'); } });
  } });
  Object.defineProperty(f.window.document.getElementById('cross'), 'contentDocument', { get() { throw Error('cross origin'); } });
  Object.defineProperty(f.window.document.getElementById('inline'), 'contentDocument', { get() { return null; } });
  const result = f.read(), frames = result.diagnostics.iframes;
  assert.equal(frames.count, 3);
  assert.deepEqual(frames.items, [
    { same_origin: true, url: 'https://libseat.sjtu.edu.cn/reserve/form' },
    { same_origin: false, url: 'https://example.org/form' },
    { same_origin: false, url: '' },
  ]);
  assert.equal(JSON.stringify(result).includes('PRIVATE_'), false);
  f.dom.window.close();
}
{
  const f = fixture('<div class="el-dialog" id="seat"><span class="el-dialog__title">预约座位</span>' +
    '<input type="password" value="PRIVATE_PASSWORD"><input type="hidden" value="PRIVATE_TOKEN"></div>' +
    '<div class="el-message-box" id="message"><span class="el-message-box__title">token=PRIVATE_TITLE</span></div>' +
    '<div class="el-dialog" style="display:none"><span class="el-dialog__title">隐藏弹窗</span></div>');
  Object.defineProperty(f.window, 'innerWidth', { value: 500 });
  Object.defineProperty(f.window, 'innerHeight', { value: 300 });
  f.window.document.getElementById('seat').getBoundingClientRect = () => ({ left: -20, top: 10, width: 600, height: 400 });
  f.window.document.getElementById('message').getBoundingClientRect = () => ({ left: 700, top: 500, width: 100, height: 80 });
  const result = f.read(), dialogs = result.diagnostics.element_dialogs;
  assert.equal(dialogs.count, 2);
  assert.deepEqual(dialogs.viewport, { width: 500, height: 300 });
  assert.equal(dialogs.items[0].kind, 'el-dialog');
  assert.equal(dialogs.items[0].title, '预约座位');
  assert.deepEqual(dialogs.items[0].rect, { x: -20, y: 10, width: 600, height: 400 });
  assert.equal(dialogs.items[0].clipped_by_viewport, true);
  assert.equal(dialogs.items[0].outside_viewport, false);
  assert.equal(dialogs.items[1].kind, 'el-message-box');
  assert.equal(dialogs.items[1].title, '[已隐藏]');
  assert.equal(dialogs.items[1].outside_viewport, true);
  assert.equal(JSON.stringify(result).includes('PRIVATE_'), false);
  f.dom.window.close();
}
{
  const f = fixture('<iframe></iframe>', 'https://wj.sjtu.edu.cn/');
  const result = f.read();
  assert.equal(result.status, 'loading');
  assert.equal(result.diagnostics.iframes.count, 1);
  assert.deepEqual(result.items, []);
  f.dom.window.close();
}
{
  const f = fixture(Array.from({ length: 23 }, () => '<iframe></iframe>').join(''));
  assert.equal(f.read().diagnostics.iframes.count, 23);
  assert.equal(f.read().diagnostics.iframes.items.length, 20);
  f.dom.window.close();
}
console.log('4 safe iframe and Element UI diagnostics scenarios passed');
