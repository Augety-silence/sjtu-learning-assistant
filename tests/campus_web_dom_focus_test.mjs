import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';

const require = createRequire(new URL('../dashboard-web/package.json', import.meta.url));
const { JSDOM } = require('jsdom');
const source = readFileSync(new URL('../sjtu_learning_assistant/campus_web_dom.js', import.meta.url), 'utf8');
const fixture = (html) => {
  const dom = new JSDOM(html, { url: 'https://libseat.sjtu.edu.cn/', runScripts: 'outside-only' });
  const { window } = dom;
  const computedStyle = window.getComputedStyle.bind(window);
  window.getComputedStyle = element => {
    const style = computedStyle(element);
    if (style.opacity === '') style.opacity = '1';
    return style;
  };
  Object.defineProperty(window.HTMLElement.prototype, 'innerText', { get() { return this.textContent; } });
  window.HTMLElement.prototype.getClientRects = () => [{ width: 100, height: 30 }];
  window.HTMLElement.prototype.getBoundingClientRect = () => ({ width: 100, height: 30 });
  const execute = args => JSON.parse(window.eval(source.replace('CAMPUS_ARGS', JSON.stringify(args))));
  const read = () => execute({ operation: 'read' });
  const act = (snapshot, operation = 'click', value) => execute({ operation, snapshot_id: snapshot.snapshot_id,
    ref: snapshot.items.find(item => item.label === '预约日期').ref, value });
  const element = window.document.querySelector('[aria-label="预约日期"]');
  const events = [];
  for (const name of ['focus', 'click', 'blur', 'input', 'change']) element.addEventListener(name, () => events.push(name));
  return { dom, window, element, events, execute, read, act };
};

// Element UI 的日历由 focus 事件在下一 tick 展开；原生 click 自身不会聚焦。
{
  const f = fixture('<input readonly aria-label="预约日期"><div id="calendar" style="display:none">请选择日期</div>');
  const calendar = f.window.document.getElementById('calendar');
  f.element.addEventListener('focus', () => Promise.resolve().then(() => { calendar.style.display = 'block'; }));
  f.element.click();
  await Promise.resolve();
  assert.equal(f.window.document.activeElement, f.window.document.body);
  assert.equal(calendar.style.display, 'none');
  f.events.length = 0;
  const first = f.read(), second = f.read();
  assert.equal(f.act(first).status, 'dispatched');
  assert.equal(f.window.document.activeElement, f.element);
  assert.deepEqual(f.events, ['focus', 'click']);
  await Promise.resolve();
  assert.equal(calendar.style.display, 'block');
  assert.equal(f.act(first).category, 'conflict');
  assert.equal(f.act(second).category, 'conflict');
  assert.deepEqual(f.events, ['focus', 'click']);
  f.dom.window.close();
}

for (const html of [
  '<input aria-label="预约日期">',
  '<textarea aria-label="预约日期"></textarea>',
  '<select aria-label="预约日期"><option>明天</option></select>',
  '<div contenteditable="true" tabindex="0" aria-label="预约日期">日期</div>',
  '<input type="checkbox" aria-label="预约日期">',
]) {
  const f = fixture(html);
  assert.equal(f.act(f.read()).status, 'dispatched');
  assert.equal(f.window.document.activeElement, f.element);
  assert.deepEqual(f.events, f.element.type === 'checkbox' ? ['focus', 'click', 'input', 'change'] : ['focus', 'click']);
  if (f.element.type === 'checkbox') assert.equal(f.element.checked, true);
  f.dom.window.close();
}

// 普通按钮不额外聚焦；填写保留现有焦点，不自动 blur 或触发表单提交。
{
  const f = fixture('<button aria-label="预约日期">预约日期</button>');
  assert.equal(f.act(f.read()).status, 'dispatched');
  assert.equal(f.window.document.activeElement, f.window.document.body);
  assert.deepEqual(f.events, ['click']);
  f.dom.window.close();
}
{
  const f = fixture('<form><input id="current"><input aria-label="预约日期"></form>');
  const current = f.window.document.getElementById('current');
  let blur = 0, submits = 0;
  current.addEventListener('blur', () => { blur += 1; });
  f.window.document.querySelector('form').addEventListener('submit', event => { event.preventDefault(); submits += 1; });
  current.focus();
  const snapshot = f.read();
  assert.equal(f.act(snapshot, 'fill', '2026-12-20').status, 'filled');
  assert.equal(f.element.value, '2026-12-20');
  assert.equal(f.window.document.activeElement, current);
  assert.deepEqual(f.events, ['input', 'change']);
  assert.equal(blur, 0); assert.equal(submits, 0);
  assert.equal(f.act(snapshot, 'fill', '2026-12-21').category, 'conflict');
  f.dom.window.close();
}

const addDialog = f => {
  const dialog = f.window.document.createElement('div');
  dialog.setAttribute('role', 'dialog'); dialog.textContent = '请先处理当前对话框';
  f.window.document.body.append(dialog);
};
for (const changed of ['snapshot', 'disabled', 'secret', 'hidden', 'dialog', 'file']) {
  const f = fixture('<input aria-label="预约日期">');
  const snapshot = f.read();
  if (changed === 'snapshot') snapshot.snapshot_id = 'unknown';
  if (changed === 'disabled') f.element.disabled = true;
  if (changed === 'secret') f.element.type = 'password';
  if (changed === 'hidden') f.element.style.display = 'none';
  if (changed === 'dialog') addDialog(f);
  if (changed === 'file') f.element.type = 'file';
  assert.equal(f.act(snapshot).category, 'conflict', changed);
  assert.deepEqual(f.events, [], changed);
  assert.equal(f.window.document.activeElement, f.window.document.body, changed);
  f.dom.window.close();
}
{
  const f = fixture('<div role="dialog">保存会丢失历史答卷数据<input aria-label="预约日期"></div>');
  assert.equal(f.act(f.read()).category, 'data_loss');
  assert.deepEqual(f.events, []);
  f.dom.window.close();
}
{
  const f = fixture('<input type="file" aria-label="预约日期">');
  assert.match(f.act(f.read()).error, /原生选择框/);
  assert.deepEqual(f.events, []);
  f.dom.window.close();
}

// focus 的页面处理器也可能改变目标；不得在变化后继续点击或复用已消耗的引用。
for (const changed of ['disabled', 'secret', 'detached', 'dialog', 'refused']) {
  const f = fixture('<input aria-label="预约日期">');
  const snapshot = f.read();
  if (changed === 'refused') f.element.focus = () => {};
  else f.element.addEventListener('focus', () => {
    if (changed === 'disabled') f.element.disabled = true;
    if (changed === 'secret') f.element.type = 'password';
    if (changed === 'detached') f.element.remove();
    if (changed === 'dialog') addDialog(f);
  });
  assert.equal(f.act(snapshot).category, 'conflict', changed);
  assert.equal(f.events.includes('click'), false, changed);
  const count = f.events.length;
  assert.equal(f.act(snapshot).category, 'conflict', changed);
  assert.equal(f.events.length, count, changed);
  f.dom.window.close();
}
{
  const f = fixture('<input aria-label="预约日期">');
  assert.match(f.act(f.read(), 'focus').error, /不支持/);
  assert.deepEqual(f.events, []);
  f.dom.window.close();
}
console.log('22 DOM focus, calendar, fill and authorization regression scenarios passed');

// Vue router-link 的 tag=li 通过页面 click 处理器导航；只暴露有指针样式的短菜单。
{
  const f = fixture('<input aria-label="预约日期"><ul><li style="cursor:pointer">个人中心</li><li>普通说明</li></ul>');
  const menu = f.window.document.querySelector('li');
  let clicks = 0;
  menu.addEventListener('click', () => { clicks += 1; f.window.location.hash = '/ic/userinfo'; });
  const snapshot = f.read();
  const item = snapshot.items.find(row => row.label === '个人中心');
  assert.ok(item?.ref, '指针菜单须有可操作引用');
  assert.equal(snapshot.items.some(row => row.label === '普通说明'), false);
  assert.equal(f.execute({ operation: 'click', snapshot_id: snapshot.snapshot_id, ref: item.ref }).status, 'dispatched');
  assert.equal(clicks, 1);
  assert.equal(f.window.location.hash, '#/ic/userinfo');
  assert.equal(f.execute({ operation: 'click', snapshot_id: snapshot.snapshot_id, ref: item.ref }).category, 'conflict');
  assert.equal(clicks, 1);
  f.dom.window.close();
}
console.log('Pointer li navigation and plain li exclusion regression scenarios passed');
