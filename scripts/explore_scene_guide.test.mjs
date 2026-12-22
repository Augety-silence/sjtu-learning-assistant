import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { JSDOM } from '../dashboard-web/node_modules/jsdom/lib/api.js';

const source = await readFile(new URL('../website/public/explore.js', import.meta.url), 'utf8');
const surveyTips = ['查看问卷内容', '核对创建过程', '打开问卷试填'];
const artworkTips = ['预览 Word 正文', '确认并打开作品', '发起 Word 下载'];

function fixture({ scene = 'survey-story', carousel = true } = {}) {
  const ids = ['assistant', 'settings', 'web', 'mcp'];
  const slot = carousel ? '<div data-learning-scenes="welcome"></div>' : '';
  const dom = new JSDOM(`<main class="story-shell">
    <section class="story-landing"><div class="download-copy">${slot}</div></section>
    ${ids.map(id => `<section id="${id}" class="story-page"><div class="story-copy"><p>功能介绍</p><a class="story-next">下一项</a></div><div class="story-preview"></div></section>`).join('')}
    <footer class="story-footer"><div class="download-copy">${slot}</div><div class="download-channels"><div class="download-resources">安装与使用指南</div></div></footer>
  </main>`, { url: 'https://gallery.test/', runScripts: 'outside-only', pretendToBeVisual: true });
  const w = dom.window, frames = new Map(), calls = [];
  let frameId = 0, active = 'assistant', taskScene = scene, stateScene = scene, revision = 0;
  let tasks = idleTasks();
  function idleTasks() {
    return Array.from({ length: 3 }, (_, index) => ({ index, ok: false, verified: false, revision: ++revision }));
  }
  w.requestAnimationFrame = callback => { frames.set(++frameId, callback); return frameId; };
  w.cancelAnimationFrame = id => frames.delete(id);
  w.setInterval = () => 1;
  w.clearInterval = () => {};
  const showcase = {
    modules: ids.map(id => ({ id, title: id, scene: id === 'assistant' ? scene : id })),
    snapshot: () => ({ active, states: ids.map(id => ({ id, scene: id === 'assistant' ? stateScene : id })) }),
    taskSnapshot: id => ({ scene: id === 'assistant' ? taskScene : id, tasks: id === 'assistant' ? tasks : [] }),
    select(id, nextScene) { active = id; changeScene(nextScene); return true; },
    runTask(id, index, { signal }) {
      return new Promise(resolve => { calls.push({ id, index, signal, scene: taskScene, resolve }); });
    }
  };
  w.__SJTU_SCROLL_SHOWCASE__ = showcase;
  w.eval(source);
  const list = w.document.querySelector('#assistant .explore-todo-list');
  const rows = [...list.children];
  function changeScene(next, { notify = true, state = next } = {}) {
    taskScene = next; stateScene = state; tasks = idleTasks();
    if (notify) w.dispatchEvent(new w.CustomEvent('sjtu:taskchange'));
  }
  async function flush() {
    for (let turn = 0; turn < 8; turn++) {
      await Promise.resolve();
      const next = [...frames.values()]; frames.clear();
      next.forEach(callback => callback(0));
    }
  }
  function finish(callIndex, { ok = true, verified = true, message = '已核验当前任务。' } = {}) {
    const call = calls[callIndex];
    if (call.scene === taskScene) tasks[call.index] = { index: call.index, ok, verified, message, revision: ++revision };
    call.resolve({ scene: call.scene, ok, verified, message });
  }
  return {
    w, showcase, calls, rows, changeScene, flush, finish,
    labels: () => rows.map(row => row.querySelector('.explore-todo-label').textContent),
    checks: () => rows.map(row => row.querySelector('[role="checkbox"]').getAttribute('aria-checked')),
    clickCheck: index => rows[index].querySelector('[role="checkbox"]').click(),
    clickRun: index => rows[index].querySelector('.explore-todo-run').click(),
    cleanup() { w.__SJTU_EXPLORE__.cleanup(); w.close(); }
  };
}

test('问卷和作品双向切换更新文案并清除手动完成，复用三个固定行节点和焦点', async () => {
  const f = fixture();
  try {
    assert.deepEqual(f.labels(), surveyTips);
    f.clickCheck(0);
    assert.deepEqual(f.checks(), ['true', 'false', 'false']);
    const button = f.rows[2].querySelector('.explore-todo-run'); button.focus();
    f.changeScene('system-ai-artworks'); await f.flush();
    assert.deepEqual(f.labels(), artworkTips);
    assert.deepEqual(f.checks(), ['false', 'false', 'false']);
    assert.equal(f.w.document.activeElement, button);
    assert.deepEqual([...f.w.document.querySelector('#assistant .explore-todo-list').children], f.rows);
    assert.ok(f.rows.every(row => row.children.length === 4 && row.dataset.status === 'idle' && row.dataset.source === ''));
    f.clickCheck(2);
    f.changeScene('survey-story'); await f.flush();
    assert.deepEqual(f.labels(), surveyTips);
    assert.deepEqual(f.checks(), ['false', 'false', 'false']);
    assert.ok(f.rows.every(row => row.querySelector('.explore-todo-feedback').textContent === ''));
  } finally { f.cleanup(); }
});

test('任务场景以taskSnapshot为准；RAF之前点击也先更新清单和独立调用', async () => {
  const f = fixture();
  try {
    f.changeScene('system-ai-artworks', { notify: false, state: 'survey-story' });
    f.clickRun(2); await f.flush();
    assert.deepEqual(f.labels(), artworkTips);
    assert.deepEqual(f.calls.map(call => [call.id, call.index, call.scene]), [['assistant', 2, 'system-ai-artworks']]);
    assert.equal(f.calls[0].signal.aborted, false);
    f.finish(0); await f.flush();
    assert.deepEqual(f.checks(), ['false', 'false', 'true']);
    assert.equal(f.rows[2].querySelector('.explore-todo-run').getAttribute('aria-label'), '自动执行：发起 Word 下载');
  } finally { f.cleanup(); }
});

test('切换时中止旧任务，清空执行反馈，迟到成功不能勾选作品；新任务等待旧调用退出', async () => {
  const f = fixture();
  try {
    f.clickRun(1); await f.flush();
    assert.equal(f.calls.length, 1);
    assert.equal(f.rows[1].dataset.status, 'running');
    f.changeScene('system-ai-artworks'); await f.flush();
    assert.equal(f.calls[0].signal.aborted, true);
    assert.deepEqual(f.labels(), artworkTips);
    assert.ok(f.rows.every(row => row.dataset.status === 'idle' && row.querySelector('.explore-todo-feedback').textContent === ''));
    f.clickRun(2); await f.flush();
    assert.equal(f.calls.length, 1, '旧调用尚未结束时不启动另一个runtime任务');
    f.finish(0, { message: '旧问卷已完成' }); await f.flush();
    assert.deepEqual(f.checks(), ['false', 'false', 'false']);
    assert.equal(f.calls.length, 2);
    assert.deepEqual([f.calls[1].index, f.calls[1].scene], [2, 'system-ai-artworks']);
    assert.ok(f.rows.every(row => !row.textContent.includes('旧问卷已完成')));
    f.finish(1); await f.flush();
    assert.deepEqual(f.checks(), ['false', 'false', 'true']);
  } finally { f.cleanup(); }
});

test('实际任务完成与失败反馈都不能跨场景保留', async () => {
  const f = fixture({ scene: 'system-ai-artworks' });
  try {
    f.clickRun(0); await f.flush(); f.finish(0); await f.flush();
    assert.equal(f.checks()[0], 'true');
    f.clickRun(1); await f.flush(); f.finish(1, { ok: false, verified: false, message: '作品未确认' }); await f.flush();
    assert.equal(f.rows[1].dataset.status, 'failed');
    f.changeScene('survey-story'); await f.flush();
    assert.deepEqual(f.labels(), surveyTips);
    assert.deepEqual(f.checks(), ['false', 'false', 'false']);
    assert.ok(f.rows.every(row => row.querySelector('.explore-todo-run').textContent === '执行' && row.querySelector('.explore-todo-feedback').textContent === ''));
  } finally { f.cleanup(); }
});

test('重复同步不会重绘已完成行；手动取消不会被同一回执重新勾选', async () => {
  const f = fixture({ scene: 'system-ai-artworks' });
  try {
    f.clickRun(2); await f.flush(); f.finish(0); await f.flush();
    assert.deepEqual(f.checks(), ['false', 'false', 'true']);
    const changes = [], observer = new f.w.MutationObserver(records => changes.push(...records));
    observer.observe(f.rows[2], { attributes: true, childList: true, characterData: true, subtree: true });
    for (let tick = 0; tick < 4; tick++) {
      f.w.dispatchEvent(new f.w.CustomEvent('sjtu:taskchange'));
      await f.flush();
    }
    observer.disconnect();
    assert.equal(changes.length, 0, '同一完成回执保持行节点、状态、反馈不变');
    f.clickCheck(2);
    for (let tick = 0; tick < 4; tick++) {
      f.w.dispatchEvent(new f.w.CustomEvent('sjtu:taskchange'));
      await f.flush();
    }
    assert.deepEqual(f.checks(), ['false', 'false', 'false']);
    assert.equal(f.rows[2].dataset.status, 'idle');
    assert.equal(f.rows[2].querySelector('.explore-todo-feedback').textContent, '');
  } finally { f.cleanup(); }
});

test('后台恢复后的场景变更会清理旧完成，卸载后不会启动任务', async () => {
  const f = fixture();
  try {
    f.clickCheck(0);
    f.w.dispatchEvent(new f.w.PageTransitionEvent('pagehide', { persisted: true }));
    f.changeScene('system-ai-artworks');
    f.w.dispatchEvent(new f.w.PageTransitionEvent('pageshow', { persisted: true }));
    await f.flush();
    assert.deepEqual(f.labels(), artworkTips);
    assert.deepEqual(f.checks(), ['false', 'false', 'false']);
    f.w.__SJTU_EXPLORE__.cleanup();
    f.clickRun(2); await f.flush();
    assert.equal(f.calls.length, 0);
  } finally { f.cleanup(); }
});

test('新轮播去重旧路线、帮助邻近指南；无轮播时作品路线可独立导航', async () => {
  const fresh = fixture(), fallback = fixture({ carousel: false });
  try {
    assert.equal(fresh.w.document.querySelectorAll('.explore-routes').length, 0);
    assert.equal(fresh.w.document.querySelector('.explore-help').parentElement.className, 'download-channels');
    assert.equal(fresh.w.document.querySelectorAll('.explore-help-item').length, 4);
    assert.equal(fallback.w.document.querySelectorAll('.explore-routes').length, 2);
    const route = fallback.w.document.querySelector('.story-landing .explore-routes');
    route.querySelector('[data-route="creation"]').click();
    const links = [...route.querySelectorAll('.explore-route-link')];
    assert.deepEqual(links.map(link => link.dataset.scene), ['system-settings-ai', 'system-ai-community-sidebar', 'system-ai-mcp', 'system-ai-artworks']);
    links.at(-1).click(); await fallback.flush();
    assert.deepEqual(fallback.labels(), artworkTips);
    assert.equal(fallback.calls.length, 0, '路线只导航，不自动运行清单');
  } finally { fresh.cleanup(); fallback.cleanup(); }
});
