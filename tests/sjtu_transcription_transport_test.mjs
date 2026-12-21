import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const source = readFileSync(new URL('../sjtu_learning_assistant/sjtu_transcription_transport.js', import.meta.url), 'utf8');
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const execute = new AsyncFunction('request', 'location', 'fetch', 'addEventListener', 'removeEventListener', 'setTimeout', 'clearTimeout', source);
const task = '72348713-bbe4-45ce-8011-1afa307feeb0';
const other = '72348713-bbe4-45ce-8011-1afa307feeb1';
const jsonResponse = (data, status = 200) => new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } });
async function run(rows, options = {}) {
  const calls = [], events = new Map();
  const location = options.location || { origin: 'https://translate.sjtu.edu.cn', href: 'https://translate.sjtu.edu.cn/ai/ui/transcribe' };
  const fetch = async (path, init) => {
    calls.push({ path, init });
    return options.fetch ? options.fetch(path, init, events, location) : jsonResponse({ errno: 0, data: rows });
  };
  const raw = await execute({ operation: 'transcription_request', action: 'task', task_id: task, ...options.request },
    location, fetch, (name, callback) => events.set(name, callback), (name, callback) => {
      assert.equal(events.get(name), callback); events.delete(name);
    }, options.timer || setTimeout, clearTimeout);
  assert.equal(events.size, 0);
  const result = JSON.parse(raw);
  const expectedId = options.request?.task_id ?? task;
  assert.equal(result.task_id, typeof expectedId === 'string' && /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(expectedId)
    ? expectedId.toLowerCase() : undefined);
  return { result, raw, calls };
}

test('单次只读同源GET仅返回精确UUID原文，保留完整正文', async () => {
  const text = '原始中文\n带引号"与反斜线\\，未经优化';
  const { result, calls } = await run([{ id: other, dealMark: 2, originalText: '其他任务私有正文' },
    { id: task.toUpperCase(), dealMark: 2, originalText: text, destText: '优化文字', filename: '账户信息' }],
    { request: { task_id: task.toUpperCase() } });
  assert.deepEqual(result.rows, [{ id: task, dealMark: 2, originalText: text }]);
  assert.equal(result.auth_verified, true); assert.equal(result.verified, true); assert.equal(result.read_only, true);
  assert.equal(calls.length, 1); assert.equal(calls[0].path, '/ai/file/audioVideo/list');
  assert.equal(calls[0].init.method, 'GET'); assert.equal(calls[0].init.credentials, 'same-origin');
  assert.equal(calls[0].init.cache, 'no-store'); assert.equal(calls[0].init.redirect, 'error');
  assert.deepEqual(calls[0].init.headers, { Accept: 'application/json' });
  assert.equal(calls[0].init.signal instanceof AbortSignal, true);
  assert.equal(JSON.stringify(result).includes('其他任务私有正文'), false);
  assert.equal(JSON.stringify(result).includes('优化文字'), false);
});

test('缺记录或多记录保持已认证但不验证任务，最多2条', async () => {
  const missing = await run([{ id: other, dealMark: 2, originalText: 'other' }]);
  assert.equal(missing.result.auth_verified, true); assert.equal(missing.result.verified, false);
  assert.deepEqual(missing.result.rows, []);
  const duplicate = await run([0, 1, 2].map(dealMark => ({ id: task, dealMark, originalText: '' })));
  assert.equal(duplicate.result.rows.length, 2); assert.equal(duplicate.result.verified, false);
  assert.equal(duplicate.result.auth_verified, true);
});

for (const originalText of ['', null, undefined]) {
  test(`完成状态缺原文原样交给后端，不造文字：${String(originalText)}`, async () => {
    const { result } = await run([{ id: task, dealMark: 2, originalText }]);
    assert.equal(result.status, 'ready'); assert.equal(result.verified, true);
    assert.equal(result.rows[0].originalText, originalText);
  });
}

for (const request of [{ action: 'upload' }, { task_id: '../../x' }, { task_id: 7 }, { url: 'https://example.com' }, { operation: 'click' }]) {
  test(`非法参数不请求：${JSON.stringify(request)}`, async () => {
    const { result, calls } = await run([], { request });
    assert.equal(result.category, 'invalid_params'); assert.equal(calls.length, 0);
  });
}

test('外部或非HTTPS页面不请求', async () => {
  const { result, calls } = await run([], { location: { origin: 'http://translate.sjtu.edu.cn', href: 'http://translate.sjtu.edu.cn/' } });
  assert.equal(result.status, 'needs_login'); assert.equal(calls.length, 0);
});

for (const status of [401, 403, 502]) {
  test(`HTTP ${status}无重试、不泄露响应`, async () => {
    const { result, calls } = await run([], { fetch: async () => jsonResponse({ private: 'secret' }, status) });
    assert.equal(result.category, status === 502 ? 'http_error' : 'authentication');
    assert.equal(result.auth_verified, false); assert.equal(calls.length, 1);
    assert.equal(JSON.stringify(result).includes('secret'), false);
  });
}

for (const data of [{ errno: 1, data: [] }, { errno: 0, data: {} }, [], { errno: 0, data: [{ id: task, dealMark: {}, originalText: '' }] },
  { errno: 0, data: [{ id: task, dealMark: 2, originalText: {} }] }]) {
  test('拒绝业务/数据格式错误', async () => {
    const { result } = await run([], { fetch: async () => jsonResponse(data) });
    assert.equal(result.category, 'invalid_response'); assert.equal(result.auth_verified, false);
  });
}

test('拒绝登录HTML及无效JSON', async () => {
  for (const response of [new Response('login'), new Response('{broken', { headers: { 'Content-Type': 'application/json' } })]) {
    const { result } = await run([], { fetch: async () => response });
    assert.equal(result.category, 'invalid_response');
  }
});

test('传输UTF8超限不截断中文，原文字符超1M也拒绝', async () => {
  for (const text of ['文'.repeat(50000), 'x'.repeat(120000), '"'.repeat(70000), 'x'.repeat(1000001)]) {
    const { result, raw } = await run([{ id: task, dealMark: 2, originalText: text }]);
    assert.equal(result.status, 'too_large'); assert.equal(result.category, 'too_large');
    assert.equal(result.rows, undefined); assert.ok(Buffer.byteLength(raw, 'utf8') < 1000);
  }
  const text = '文'.repeat(30000);
  const { result, raw } = await run([{ id: task, dealMark: 2, originalText: text }]);
  assert.equal(result.rows[0].originalText, text); assert.ok(Buffer.byteLength(raw, 'utf8') <= 120000);
});

test('列表响应有界读取并取消超大流', async () => {
  let cancelled = false;
  const response = new Response(new ReadableStream({
    start(controller) { controller.enqueue(new Uint8Array(32 * 1024 * 1024 + 1)); },
    cancel() { cancelled = true; },
  }), { headers: { 'Content-Type': 'application/json' } });
  const { result } = await run([], { fetch: async () => response });
  assert.equal(result.status, 'too_large'); assert.equal(cancelled, true);
});

test('页面变化或pagehide取消结果，网络错误不重试', async () => {
  for (const change of ['url', 'pagehide', 'network']) {
    const { result, calls } = await run([], { fetch: async (_path, _init, events, location) => {
      if (change === 'network') throw new Error('private network detail');
      if (change === 'url') location.href += '?changed'; else events.get('pagehide')();
      return jsonResponse({ errno: 0, data: [{ id: task, dealMark: 2, originalText: 'private response' }] });
    } });
    assert.equal(result.category, change === 'network' ? 'network_error' : 'cancelled');
    assert.equal(calls.length, 1); assert.equal(JSON.stringify(result).includes('private'), false);
  }
});

test('固定18秒超时Abort且无重试', async () => {
  const { result, calls } = await run([], { timer: (callback, delay) => {
    assert.equal(delay, 18000); return setTimeout(callback, 1);
  }, fetch: async (_path, init) => new Promise((_resolve, reject) => {
    init.signal.addEventListener('abort', () => reject(new DOMException('private timeout', 'AbortError')));
  }) });
  assert.equal(result.category, 'timeout'); assert.equal(calls.length, 1);
});
