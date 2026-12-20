/** 问卷入口回归：使用真实问卷模块与 DOM 事件核验实际动作。 */
import fs from 'node:fs';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(new URL('../../dashboard-web/package.json', import.meta.url));
const { JSDOM } = require('jsdom');
const scripts = ['survey-data.js', 'survey-preview.js', 'survey-story.js'].map(name => fs.readFileSync(new URL(`../public/${name}`, import.meta.url), 'utf8'));
const editAddress = 'https://wj.sjtu.edu.cn/questionnaire/edit/163060';
const settle = () => new Promise(resolve => setImmediate(resolve));

function fixture() {
  const dom = new JSDOM('<!doctype html><html><body><div id="host"></div></body></html>', { url: 'https://example.test/website/', runScripts: 'outside-only', pretendToBeVisual: true });
  const win = dom.window, doc = win.document, copied = [];
  let frame = 0, clipboardFailure = false;
  win.matchMedia = () => ({ matches: false });
  win.requestAnimationFrame = () => ++frame;
  win.cancelAnimationFrame = () => {};
  win.HTMLElement.prototype.getBoundingClientRect = () => ({ width: 1960, height: 1248, top: 0, left: 0, right: 1960, bottom: 1248 });
  Object.defineProperty(win.navigator, 'clipboard', { configurable: true, value: { writeText: text => {
    if (clipboardFailure) return Promise.reject(new Error('复制被拒绝'));
    copied.push(text); return Promise.resolve();
  } } });
  scripts.forEach(source => win.eval(source));
  const story = win.__SJTU_SURVEY_STORY__, preview = win.__SJTU_SURVEY_PREVIEW__;
  assert.ok(story.mount(doc.getElementById('host')));
  story.activate();
  function click(node) {
    assert.ok(node, '操作入口存在');
    const event = new win.MouseEvent('click', { bubbles: true, cancelable: true });
    node.dispatchEvent(event); return event;
  }
  return { win, doc, story, preview, copied, click, failClipboard: () => { clipboardFailure = true; }, close: () => { story.cleanup(); dom.window.close(); } };
}

const results = {};
{
  const f = fixture();
  try {
    const suggestions = f.doc.querySelectorAll('.ss-suggestion');
    assert.equal(suggestions.length, 3);
    f.click(suggestions[0]); await settle();
    const questions = f.doc.querySelectorAll('.ss-question-outline li');
    assert.equal(questions.length, 22, '第一个入口实际读取全部题目');
    assert.equal(questions[0].querySelector('strong').textContent, f.win.__SJTU_SURVEY_DATA__.questions[0].title);
    f.story.prepareTask(1); assert.equal(f.story.snapshot().sourceTime, 277);
    f.click(suggestions[1]);
    assert.equal(f.story.snapshot().sourceTime, 0, '第二个入口回到流程起点');
    assert.equal(f.story.snapshot().playing, true);
    assert.equal(f.story.snapshot().duration, 30);
    assert.equal(f.doc.querySelector('.ss-info'), null, '回放关闭内容提要');
    const replay = Array.from(f.doc.querySelectorAll('.ss-controls button')).find(node => node.textContent === '原流程回放');
    assert.ok(replay.classList.contains('ss-control-button'), '复用现有控制按钮字号样式');
    f.story.prepareTask(1); f.click(replay);
    assert.equal(f.story.snapshot().sourceTime, 0);
    assert.equal(f.story.snapshot().playing, true);
    results.questionOutlineAndReplay = 'passed';
  } finally { f.close(); }
}
{
  const f = fixture();
  try {
    f.click(f.doc.querySelectorAll('.ss-suggestion')[2]); await settle();
    assert.equal(f.story.snapshot().panelOpen, true, '第三个入口打开问卷');
    assert.equal(f.story.snapshot().surveyReady, true);
    assert.equal(f.story.snapshot().playing, false, '手动试看暂停回放');
    const host = f.doc.querySelector('.ss-survey-host');
    assert.equal(f.preview.snapshot(host).questionCount, 22);
    const input = host.querySelector('input[data-question="10836480"]');
    input.value = '2500'; input.dispatchEvent(new f.win.Event('input', { bubbles: true }));
    assert.equal(f.preview.snapshot(host).answers[10836480], '2500', '真实问卷字段记录填写内容');
    assert.equal(f.preview.snapshot(host).answeredCount, 1);
    assert.ok(f.preview.snapshot(host).hiddenQuestionIds.includes(10836483));
    const cups = host.querySelector('input[data-question="10836482"][value="option5"]');
    cups.checked = true; cups.dispatchEvent(new f.win.Event('change', { bubbles: true }));
    assert.ok(f.preview.snapshot(host).visibleQuestionIds.includes(10836483), '选4杯及以上显示准确杯数题');
    const zeroCups = host.querySelector('input[data-question="10836482"][value="option1"]');
    zeroCups.checked = true; zeroCups.dispatchEvent(new f.win.Event('change', { bubbles: true }));
    assert.ok(f.preview.snapshot(host).hiddenQuestionIds.includes(10836483), '选择0杯恢复跳题');
    f.click(f.doc.querySelector('[aria-label="关闭问卷浏览器"]'));
    f.click(f.doc.querySelectorAll('.ss-suggestion')[2]); await settle();
    assert.equal(f.preview.snapshot(host).answers[10836480], '2500', '关闭再开保留填写');
    assert.equal(f.preview.snapshot(host).instanceCount, 1, '重复打开复用问卷实例');
    results.realFillPreviewJumpLogicAndReopen = 'passed';
  } finally { f.close(); }
}
{
  const f = fixture();
  try {
    f.story.prepareTask(1);
    f.click(f.doc.querySelector('[aria-label="移除问卷附件"]'));
    assert.equal(f.doc.querySelector('.ss-input-attachment').hidden, true);
    assert.equal(f.doc.querySelector('.ss-send').disabled, true);
    f.click(f.doc.querySelector('[aria-label="恢复问卷附件"]'));
    assert.equal(f.doc.querySelector('.ss-input-attachment').hidden, false, '中途仍可恢复原附件');
    assert.equal(f.doc.querySelector('.ss-send').disabled, false);
    assert.equal(f.story.snapshot().sourceTime, 277, '恢复附件保持当前位置');
    assert.equal(f.doc.querySelector('.ss-status').textContent, '已恢复原演示的问卷附件。');
    assert.equal(f.doc.body.textContent.includes('本机资料模块'), false);
    f.click(f.doc.querySelector('.ss-send'));
    assert.equal(f.story.snapshot().sourceTime, 2, '恢复后发送按钮实际可用');
    assert.equal(f.story.snapshot().playing, true);
    results.restoreAttachmentDuringReplay = 'passed';
  } finally { f.close(); }
}
{
  const f = fixture();
  try {
    f.story.prepareTask(1);
    const edit = f.doc.querySelector('[aria-label="复制原录制的问卷编辑地址"]');
    assert.equal(edit.href, editAddress, '保留录制地址');
    assert.equal(f.click(edit).defaultPrevented, true, '点击阻止导航至平台编辑页'); await settle();
    assert.deepEqual(f.copied, [editAddress]);
    assert.equal(f.doc.querySelector('.ss-status').textContent, '已复制原录制的问卷编辑地址。');
    f.failClipboard(); f.click(edit); await settle();
    assert.equal(f.doc.querySelector('.ss-status').textContent, '复制未成功，可选择并复制此处的编辑地址。');
    assert.equal(f.copied.length, 1, '复制失败不显示成功结果');
    Object.defineProperty(f.win.navigator, 'clipboard', { configurable: true, value: undefined });
    f.click(edit); await settle();
    assert.equal(f.doc.querySelector('.ss-status').textContent, '可选择并复制此处的编辑地址。');
    assert.equal(f.win.location.href, 'https://example.test/website/');
    results.recordedAddressClipboardAndFallbacks = 'passed';
  } finally { f.close(); }
}
console.log(JSON.stringify({ browserUsed: false, environment: 'jsdom with actual survey modules', results }));
