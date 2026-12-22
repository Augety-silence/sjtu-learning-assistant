import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
const nativeTimeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, delay, ...args) => nativeTimeout(fn, delay <= 2000 ? 0 : delay, ...args);
const source = readFileSync(new URL('../sjtu_learning_assistant/campus_facilities_transport.js', import.meta.url), 'utf8');
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const run = new AsyncFunction('request', 'location', 'fetch', 'localStorage', 'sessionStorage', 'addEventListener', 'removeEventListener', source);
async function query(request, origin, handler) {
  const storage = { getItem: key => key === 'token' ? 'synthetic-token' : null };
  return JSON.parse(await run({ page: 1, limit: 20, request_id: 'fixture', ...request }, { origin }, handler, storage, storage, () => {}, () => {}));
}
const response = data => new Response(JSON.stringify(data), { status: 200, headers: { 'Content-Type': 'application/json' } });
let requests = [];
let result = await query({ action: 'spaces', date: '2026-12-19' }, 'https://libspace.sjtu.edu.cn', async (path, options) => {
  requests.push([path, options]); return response({ code: 0, data: [{ id: 3, name: '主馆', kindList: [{ kindId: 9, kindName: '研讨室' }] }] });
});
assert.equal(requests.length, 1); assert.equal(result.items.length, 0); assert.equal(result.campuses[0].id, '3');
assert.match(result.message, /请选择/); // 未选馆舍不能静默选首馆。
requests = [];
result = await query({ action: 'spaces', date: '2026-12-19', campus: '3', room: '101', limit: 1 }, 'https://libspace.sjtu.edu.cn', async (path, options) => {
  requests.push([path, options]);
  if (path === '/ic-web/roomMenu') return response({ code: 0, data: [{ id: 3, name: '主馆', kindList: [{ kindId: 9, kindName: '研讨室' }] }] });
  const params = new URL('https://x' + path).searchParams;
  assert.equal(params.get('campusId'), '3');
  return response({ code: 0, data: [{ devId: 102, devName: '研讨室101扩展', labId: 7, labName: '二楼西区' },
    { devId: 101, devName: '研讨室101', labId: 8, labName: '二楼东区' }] });
});
assert.equal(result.items.length, 1); assert.equal(result.items[0].id, '101');
assert.equal(result.items[0].campus_id, '3'); assert.equal(result.items[0].area_id, '8');
assert.equal(result.selected_campus.name, '主馆'); assert.equal(result.has_more, true);
requests = [];
result = await query({ action: 'spaces', date: '2026-12-19', campus: '未知馆' }, 'https://libspace.sjtu.edu.cn', async (path, options) => {
  requests.push([path, options]);
  assert.equal(path, '/ic-web/roomMenu');
  return response({ code: 0, data: [{ id: 3, name: '主馆', kindList: [{ kindId: 9, kindName: '研讨室' }] }] });
});
assert.equal(result.category, 'invalid_params'); assert.equal(requests.length, 1);
requests = [];
result = await query({ action: 'rooms', date: '2026-12-19' }, 'https://scseat.sjtu.edu.cn', async (path, options) => {
  requests.push([path, options]); return response({ code: 200, data: { total: 1, list: [{ zyid: 'R1', zymc: '会议室A', rnrs: '10', zschrs: '2', yyList: [{ yykssj: '09:00', yyjssj: '10:00', yyztmc: '待审核' }] }] } });
});
assert.equal(result.items[0].capacity, 10); assert.equal(result.items[0].participant_count, 2);
assert.equal(result.items[0].reservations[0].start_time, '09:00');
assert.equal(requests[0][0], '/web/appt/zyxx/searchZyList/1/20');
assert.equal(requests[0][1].method, 'POST'); assert.equal(requests[0][1].headers.Authorization, 'Bearer synthetic-token');
assert.equal(JSON.stringify(result).includes('synthetic-token'), false);
requests = [];
result = await query({ action: 'check', date: '2026-12-19', room: '会议室A', start_time: '09:15', end_time: '10:45' }, 'https://scseat.sjtu.edu.cn', async (path, options) => {
  requests.push([path, options]);
  return path.includes('searchZyList') ? response({ code: 200, data: { list: [{ zyid: 'R1', zymc: '会议室A' }] } }) : response({ code: 500, message: '时间冲突' });
});
assert.equal(result.available, false); assert.equal(result.message, '时间冲突');
assert.equal(requests.length, 2); assert.equal(requests[1][0], '/web/appt/yyxx/checkYyxx');
assert.deepEqual(JSON.parse(requests[1][1].body).yysjList, [{ yykssj: '09:15', yyjssj: '10:45' }]);
assert.equal(requests.some(([path]) => path.endsWith('/add') || path.endsWith('/qxyy')), false);
requests = [];
result = await query({ action: 'check', date: '2026-12-19', room: 'R1', limit: 1, start_time: '09:00', end_time: '10:00' }, 'https://scseat.sjtu.edu.cn', async (path, options) => {
  requests.push([path, options]);
  if (path.includes('searchZyList')) {
    assert.equal(new URLSearchParams(options.body).get('zymc'), '');
    return response({ code: 200, data: { total: 2, list: path.endsWith('/1/1') ? [{ zyid: 'R2', zymc: '会议室A-扩展' }] : [{ zyid: 'R1', zymc: '会议室A' }] } });
  }
  assert.equal(JSON.parse(options.body).zyid, 'R1');
  return response({ code: 200 });
});
assert.equal(result.available, true); assert.equal(result.room.id, 'R1'); assert.equal(requests.length, 3);
result = await query({ action: 'rooms', date: '2026-12-19' }, 'https://scseat.sjtu.edu.cn', async () => response({ code: 401 }));
assert.equal(result.category, 'authentication');
result = await query({ action: 'rooms', date: '2026-02-30' }, 'https://scseat.sjtu.edu.cn', () => assert.fail('invalid date reached network'));
assert.equal(result.category, 'invalid_params');
result = await query({ action: 'rooms', date: '2026-12-19' }, 'https://example.com', () => assert.fail('wrong origin reached network'));
assert.equal(result.category, 'authentication');
result = await query({ action: 'book_room', date: '2026-12-19' }, 'https://scseat.sjtu.edu.cn', () => assert.fail('write action reached network'));
assert.equal(result.category, 'invalid_params');

// 错误诊断只描述响应结构；不能改变原查询契约、重试或暴露官网正文。
const diagnosticStages = new Set(['space_menu', 'space_list', 'space_identity', 'space_bookings',
  'meeting_list', 'meeting_check', 'meeting_bookings', 'unknown']);
const diagnosticReasons = new Set(['content_type', 'body_size', 'json_decode', 'root_shape',
  'business_code', 'identity_shape', 'data_shape', 'http_status', 'fetch']);
const diagnosticKeys = new Set(['stage', 'reason', 'http_status', 'content_type', 'code_type', 'code', 'data_type', 'message_hint']);
const diagnosticMessageHints = new Set(['authentication', 'parameters', 'date_or_time', 'authorization', 'service', 'unknown']);
const diagnosticTypes = new Set(['undefined', 'object', 'boolean', 'number', 'bigint', 'string',
  'symbol', 'function', 'array', 'null']);
const sentinel = 'DO_NOT_EXPOSE_SECRET_7821';
const officialMenu = { code: 0, data: [{ id: 3, name: '主馆', kindList: [{ kindId: 9, kindName: '研讨室' }] }] };
const spaceRequest = { action: 'spaces', date: '2026-12-19', campus: '3' };
let diagnosticScenarios = 0;
let multiKindScenarios = 0;
let messageHintScenarios = 0;

function assertDiagnostic(value, expected) {
  assert.equal(value.category, 'invalid_response');
  assert.equal(value.retryable, false);
  assert.ok(value.error.startsWith('图书馆或会议室查询未完成。'));
  const diagnostic = value.diagnostics;
  assert.ok(diagnostic && typeof diagnostic === 'object' && !Array.isArray(diagnostic));
  assert.ok(Object.keys(diagnostic).every(key => diagnosticKeys.has(key)));
  assert.ok(diagnosticStages.has(diagnostic.stage));
  assert.ok(diagnosticReasons.has(diagnostic.reason));
  if ('content_type' in diagnostic) assert.ok(['json', 'html', 'text', 'other', 'missing'].includes(diagnostic.content_type));
  if ('code_type' in diagnostic) assert.ok(diagnosticTypes.has(diagnostic.code_type));
  if ('data_type' in diagnostic) assert.ok(diagnosticTypes.has(diagnostic.data_type));
  if ('message_hint' in diagnostic) assert.ok(diagnosticMessageHints.has(diagnostic.message_hint));
  if ('code' in diagnostic) assert.ok(Number.isSafeInteger(diagnostic.code));
  for (const [key, value] of Object.entries(expected)) assert.equal(diagnostic[key], value, key);
  // rpc 将 error 字符串保留到任务回执，安全的 stage/reason 必须也出现在其中。
  assert.ok(value.error.includes(diagnostic.stage));
  assert.ok(value.error.includes(diagnostic.reason));
  const serialized = JSON.stringify(value);
  for (const forbidden of [sentinel, 'synthetic-token', '/ic-web/', 'https://private.example/',
    'Authorization', 'Set-Cookie', 'userInfo']) assert.equal(serialized.includes(forbidden), false, forbidden);
}

async function diagnose(request, handler, options = {}) {
  delete globalThis.__sjtuFacilitiesReads;
  delete globalThis.__sjtuFacilitiesThrottle;
  const calls = [];
  const storage = { getItem: key => key === 'userInfo' && options.staleToken
    ? JSON.stringify({ token: sentinel }) : key === 'token' ? 'synthetic-token' : null };
  let pagehide;
  const output = JSON.parse(await run({ page: 1, limit: 20, request_id: 'diagnostic-fixture', ...request },
    { origin: 'https://libspace.sjtu.edu.cn' }, async (path, init) => {
      calls.push([path, init]);
      return handler(path, init, () => pagehide?.());
    }, storage, storage, (type, callback) => { if (type === 'pagehide') pagehide = callback; }, () => {}));
  if (options.messageHint) messageHintScenarios += 1;
  else if (options.multiKind) multiKindScenarios += 1;
  else diagnosticScenarios += 1;
  return { output, calls };
}

let sample = await diagnose(spaceRequest, path => path === '/ic-web/roomMenu'
  ? response(officialMenu) : response({ code: -1, message: sentinel, data: null }));
assertDiagnostic(sample.output, { stage: 'space_list', reason: 'business_code', http_status: 200,
  content_type: 'json', code_type: 'number', code: -1, data_type: 'null' });
assert.equal(sample.calls.length, 2); // 诊断不增加重试或网络请求。
assert.equal(sample.calls[0][0], '/ic-web/roomMenu');
assert.ok(sample.calls[1][0].startsWith('/ic-web/reserve?'));

sample = await diagnose(spaceRequest, () => new Response('<html>' + sentinel + '</html>',
  { headers: { 'Content-Type': 'text/html; charset=utf-8', 'Set-Cookie': sentinel, 'X-Private': sentinel } }));
assertDiagnostic(sample.output, { stage: 'space_menu', reason: 'content_type', http_status: 200,
  content_type: 'html' });
assert.equal(sample.calls.length, 1);

sample = await diagnose(spaceRequest, path => path === '/ic-web/roomMenu' ? response(officialMenu)
  : response({ code: 0, data: { list: [], private: sentinel } }));
assertDiagnostic(sample.output, { stage: 'space_list', reason: 'data_shape', code_type: 'number',
  code: 0, data_type: 'object' });
assert.equal(sample.calls.length, 2);

sample = await diagnose(spaceRequest, path => path === '/ic-web/roomMenu' ? response(officialMenu)
  : new Response('{"private":"' + sentinel + '"', { headers: { 'Content-Type': 'application/json' } }));
assertDiagnostic(sample.output, { stage: 'space_list', reason: 'json_decode', content_type: 'json' });
assert.equal(sample.calls.length, 2);

sample = await diagnose(spaceRequest, path => {
  if (path === '/ic-web/auth/userInfo') return response({ code: 0, data: { token: sentinel, private: sentinel } });
  return response({ code: 401, message: sentinel });
}, { staleToken: true });
assertDiagnostic(sample.output, { stage: 'space_identity', reason: 'identity_shape', code_type: 'number',
  code: 0, data_type: 'object' });
assert.equal(sample.calls.length, 2);
assert.deepEqual(sample.calls.map(([path]) => path), ['/ic-web/roomMenu', '/ic-web/auth/userInfo']);
assert.equal(sample.calls[0][1].headers.token, sentinel);
assert.equal('token' in sample.calls[1][1].headers, false);

for (const code of [sentinel + 'https://private.example/session', [sentinel], null]) {
  sample = await diagnose(spaceRequest, path => path === '/ic-web/roomMenu' ? response(officialMenu)
    : response({ code, message: sentinel, data: { private: sentinel } }));
  assertDiagnostic(sample.output, { stage: 'space_list', reason: 'business_code',
    code_type: code === null ? 'null' : Array.isArray(code) ? 'array' : 'string', data_type: 'object' });
  assert.equal('code' in sample.output.diagnostics, false);
  assert.equal(sample.calls.length, 2);
}

sample = await diagnose(spaceRequest, () => response([sentinel]));
assertDiagnostic(sample.output, { stage: 'space_menu', reason: 'root_shape' });
assert.equal(sample.calls.length, 1);

sample = await diagnose(spaceRequest, () => new Response(' '.repeat(4_000_001) + sentinel,
  { headers: { 'Content-Type': 'application/json' } }));
assertDiagnostic(sample.output, { stage: 'space_menu', reason: 'body_size', content_type: 'json' });
assert.equal(sample.calls.length, 1);

for (const code of [1_000_001, 0.5]) {
  sample = await diagnose(spaceRequest, path => path === '/ic-web/roomMenu' ? response(officialMenu)
    : response({ code, data: [] }));
  assertDiagnostic(sample.output, { stage: 'space_list', reason: 'business_code', code_type: 'number', data_type: 'array' });
  assert.equal('code' in sample.output.diagnostics, false);
  assert.equal(sample.calls.length, 2);
}

sample = await diagnose(spaceRequest, () => new Response(sentinel, { status: 503,
  headers: { 'Content-Type': 'text/plain', 'X-Private': sentinel } }));
assert.equal(sample.output.category, 'network_error');
assert.equal(sample.output.retryable, true);
assert.equal('diagnostics' in sample.output, false);
assert.equal(sample.calls.length, 1);
assert.equal(JSON.stringify(sample.output).includes(sentinel), false);

sample = await diagnose(spaceRequest, () => { throw new Error(sentinel + ' https://private.example/session'); });
assert.equal(sample.output.category, 'network_error');
assert.equal(sample.output.retryable, false);
assert.equal('diagnostics' in sample.output, false);
assert.equal(sample.calls.length, 1);
assert.equal(JSON.stringify(sample.output).includes(sentinel), false);

sample = await diagnose(spaceRequest, () => new Response(sentinel, { status: 429,
  headers: { 'Retry-After': '90', 'Content-Type': 'text/plain' } }));
assert.equal(sample.output.category, 'rate_limited');
assert.equal(sample.output.retryable, true);
assert.equal(sample.output.retry_after_seconds, 90);
assert.ok(sample.output.error.startsWith('官方服务请求频繁，冷却后自动重试。'));
assert.equal(sample.calls.length, 1);
assert.equal(JSON.stringify(sample.output).includes(sentinel), false);
let cooldownCalls = 0;
const cooldownOutput = JSON.parse(await run({ page: 1, limit: 20, ...spaceRequest },
  { origin: 'https://libspace.sjtu.edu.cn' }, () => { cooldownCalls += 1; assert.fail('cooldown reached network'); },
  { getItem: () => null }, { getItem: () => null }, () => {}, () => {}));
assert.equal(cooldownOutput.category, 'rate_limited');
assert.equal(cooldownOutput.retryable, true);
assert.equal(cooldownCalls, 0);

sample = await diagnose(spaceRequest, (_path, _init, hide) => {
  hide();
  throw new Error(sentinel);
});
assert.equal(sample.output.category, 'cancelled');
assert.equal(sample.output.retryable, false);
assert.equal(sample.calls.length, 1);
assert.equal(JSON.stringify(sample.output).includes(sentinel), false);
assert.equal(globalThis.__sjtuFacilitiesReads.size, 0);
delete globalThis.__sjtuFacilitiesReads;
delete globalThis.__sjtuFacilitiesThrottle;

// 官网模式3的列表按单类别请求，未选择设备时不发送空devIds。
// 模拟官网拒绝多值/空参数，以检验实际请求兼容性，而不是只断言内部实现。
const twoKindMenu = { code: 0, data: [{ id: 3, name: '主馆', kindList: [
  { kindId: 22, kindName: '小研讨室' }, { kindId: 36, kindName: '大研讨室' },
] }] };
const twoKindRows = {
  22: [{ devId: 101, devName: '研讨室101' }, { devId: 102, devName: '研讨室102' }],
  36: [{ devId: '102', devName: '研讨室102' }, { devId: 103, devName: '研讨室103' }],
};
function officialKindResponse(path, rows = twoKindRows) {
  if (path === '/ic-web/roomMenu') return response(twoKindMenu);
  const params = new URL('https://fixture.invalid' + path).searchParams;
  const kind = params.get('kindIds');
  if (kind?.includes(',') || params.has('devIds')) return response({ code: 1, data: null });
  assert.ok(['22', '36'].includes(kind));
  return response({ code: 0, data: rows[kind] || [] });
}
const queryKinds = (request = {}, handler = path => officialKindResponse(path)) => diagnose(
  { ...spaceRequest, ...request }, handler, { multiKind: true });
const reserveKinds = calls => calls.filter(([path]) => path.startsWith('/ic-web/reserve?'))
  .map(([path]) => new URL('https://fixture.invalid' + path).searchParams.get('kindIds'));
function assertNoPartialResult(value) {
  assert.notEqual(value.status, 'ok');
  assert.equal('items' in value, false);
  assert.equal('selected_campus' in value, false);
}

sample = await queryKinds();
assert.equal(sample.output.status, 'ok');
assert.deepEqual(sample.output.items.map(row => row.id), ['101', '102', '103']);
assert.equal(sample.output.total, 3);
assert.equal(sample.output.truncated, false);
assert.equal(sample.output.has_more, false);
assert.deepEqual(reserveKinds(sample.calls), ['22', '36']);
assert.equal(sample.calls.length, 3);
for (const [path, init] of sample.calls.slice(1)) {
  const params = new URL('https://fixture.invalid' + path).searchParams;
  assert.deepEqual([...params.keys()].sort(), ['campusId', 'kindIds', 'labId', 'page', 'pageSize', 'resvDates', 'sysKind']);
  assert.equal(params.get('sysKind'), '1');
  assert.equal(params.get('resvDates'), '20261219');
  assert.equal(params.get('campusId'), '3');
  assert.equal(params.get('labId'), '');
  assert.equal(params.get('page'), '1');
  assert.equal(params.get('pageSize'), '20');
  assert.equal(init.method, 'GET');
}

for (const kind of ['36', '大研讨室']) {
  sample = await queryKinds({ kind });
  assert.equal(sample.output.status, 'ok');
  assert.deepEqual(sample.output.items.map(row => row.id), ['102', '103']);
  assert.deepEqual(reserveKinds(sample.calls), ['36']);
  assert.equal(sample.calls.length, 2);
}

sample = await queryKinds({ limit: 3 }, path => officialKindResponse(path, {
  22: [{ devId: 101 }, { devId: 102 }], 36: [{ devId: 103 }, { devId: 104 }],
}));
assert.equal(sample.output.status, 'ok');
assert.equal(sample.output.items.length, 3);
assert.equal(sample.output.total, 4);
assert.equal(sample.output.truncated, true);
assert.equal(sample.output.has_more, true); // 各类别未满页，合并超limit仍不能称完整。
assert.equal(sample.calls.length, 3);

sample = await queryKinds({ limit: 2 }, path => officialKindResponse(path, { 22: twoKindRows[22], 36: [] }));
assert.equal(sample.output.status, 'ok');
assert.equal(sample.output.total, 2);
assert.equal(sample.output.items.length, 2);
assert.equal(sample.output.truncated, false);
assert.equal(sample.output.has_more, true); // 任一类别满页，不能因为其他类别空而消除分页信号。
assert.equal(sample.calls.length, 3);

sample = await queryKinds({ room: '102' });
assert.equal(sample.output.status, 'ok');
assert.deepEqual(sample.output.items.map(row => row.id), ['102']);
assert.equal(sample.output.total, 1);
assert.equal(sample.calls.length, 3);
assert.ok(sample.calls.slice(1).every(([path]) => !new URL('https://fixture.invalid' + path).searchParams.has('devIds')));

sample = await queryKinds({ room: '研讨室102' }, path => officialKindResponse(path, {
  22: [{ devId: 101, devName: '研讨室102扩展' }], 36: [{ devId: 102, devName: '研讨室102' }],
}));
assert.equal(sample.output.status, 'ok');
assert.deepEqual(sample.output.items.map(row => row.id), ['102']);
assert.equal(sample.calls.length, 3);

sample = await queryKinds({ room: '研讨室102' }, path => officialKindResponse(path, {
  22: [{ devId: 102, devName: '研讨室102扩展' }], 36: [{ devId: '102', devName: '研讨室102' }],
}));
assert.equal(sample.output.status, 'ok');
assert.deepEqual(sample.output.items.map(row => [row.id, row.name]), [['102', '研讨室102']]);
assert.equal(sample.output.total, 1); // 先前同ID的非匹配名称不能吞掉后来的精确匹配行。
assert.equal(sample.calls.length, 3);

sample = await queryKinds({}, path => officialKindResponse(path, { 22: [], 36: [] }));
assert.equal(sample.output.status, 'ok');
assert.deepEqual(sample.output.items, []);
assert.equal(sample.output.total, 0);
assert.equal(sample.output.has_more, false);
assert.equal(sample.calls.length, 3);

for (const failedKind of ['22', '36']) {
  sample = await queryKinds({}, path => path.includes('kindIds=' + failedKind)
    ? response({ code: 1, message: sentinel, data: null }) : officialKindResponse(path));
  assertDiagnostic(sample.output, { stage: 'space_list', reason: 'business_code', code: 1, data_type: 'null' });
  assertNoPartialResult(sample.output);
  assert.deepEqual(reserveKinds(sample.calls), failedKind === '22' ? ['22'] : ['22', '36']);
  assert.equal(sample.calls.length, failedKind === '22' ? 2 : 3);
}

sample = await queryKinds({}, path => path.includes('kindIds=36')
  ? response({ code: 0, data: { list: [], private: sentinel } }) : officialKindResponse(path));
assertDiagnostic(sample.output, { stage: 'space_list', reason: 'data_shape', code: 0, data_type: 'object' });
assertNoPartialResult(sample.output);
assert.equal(sample.calls.length, 3);

sample = await queryKinds({}, (path, _init, hide) => {
  if (path.includes('kindIds=22')) hide();
  return officialKindResponse(path);
});
assert.equal(sample.output.category, 'cancelled');
assert.equal(sample.output.retryable, false);
assertNoPartialResult(sample.output);
assert.equal(sample.calls.length, 2);
assert.deepEqual(reserveKinds(sample.calls), ['22']);
assert.equal(globalThis.__sjtuFacilitiesReads.size, 0);

sample = await queryKinds({}, path => path === '/ic-web/roomMenu'
  ? response({ code: 0, data: [{ ...twoKindMenu.data[0], kindList: [
    ...twoKindMenu.data[0].kindList, { kindId: '22', kindName: '小研讨室' },
  ] }] }) : officialKindResponse(path));
assert.equal(sample.output.status, 'ok');
assert.deepEqual(reserveKinds(sample.calls), ['22', '36']);
assert.equal(sample.calls.length, 3);

sample = await queryKinds({ kind: '不存在的类别' });
assert.equal(sample.output.category, 'invalid_params');
assertNoPartialResult(sample.output);
assert.equal(sample.calls.length, 1);

sample = await queryKinds({}, path => path.includes('kindIds=36')
  ? new Response(sentinel, { status: 503 }) : officialKindResponse(path));
assert.equal(sample.output.category, 'network_error');
assert.equal(sample.output.retryable, true);
assertNoPartialResult(sample.output);
assert.equal(sample.calls.length, 3);
assert.equal(JSON.stringify(sample.output).includes(sentinel), false);
delete globalThis.__sjtuFacilitiesReads;
delete globalThis.__sjtuFacilitiesThrottle;

// 固定词类别只补充可观察性，不能把code=1改判为认证或增加重试。
for (const [message, message_hint] of [
  ['登录已失效', 'authentication'], ['参数格式错误', 'parameters'],
  ['日期或时段不支持', 'date_or_time'], ['权限不足', 'authorization'],
  ['服务异常', 'service'], ['请联系管理员', 'unknown'],
]) {
  const rawMessage = message + ':' + sentinel + ' https://private.example/session';
  sample = await diagnose(spaceRequest, path => path === '/ic-web/roomMenu' ? response(officialMenu)
    : response({ code: 1, message: rawMessage, data: null }), { messageHint: true, staleToken: true });
  assertDiagnostic(sample.output, { stage: 'space_list', reason: 'business_code', code: 1, data_type: 'null', message_hint });
  assert.equal(sample.output.category, 'invalid_response');
  assert.equal(sample.output.retryable, false);
  assert.ok(sample.output.error.includes('message_hint'));
  assert.ok(sample.output.error.includes(message_hint));
  assert.equal(JSON.stringify(sample.output).includes(rawMessage), false);
  assert.equal(sample.calls.length, 2);
  assert.equal(sample.calls.some(([path]) => path === '/ic-web/auth/userInfo'), false);
}

sample = await diagnose(spaceRequest, path => path === '/ic-web/roomMenu' ? response(officialMenu)
  : response({ code: 1, msg: 'permission ' + sentinel, data: null }), { messageHint: true });
assertDiagnostic(sample.output, { stage: 'space_list', reason: 'business_code', code: 1, message_hint: 'authorization' });
assert.equal(sample.calls.length, 2);

sample = await diagnose(spaceRequest, path => path === '/ic-web/roomMenu' ? response(officialMenu)
  : response({ code: 1, message: { private: '登录 ' + sentinel }, msg: ['参数 ' + sentinel], data: null }),
  { messageHint: true, staleToken: true });
assertDiagnostic(sample.output, { stage: 'space_list', reason: 'business_code', code: 1, message_hint: 'unknown' });
assert.equal(sample.calls.length, 2);
assert.equal(sample.calls.some(([path]) => path === '/ic-web/auth/userInfo'), false);
delete globalThis.__sjtuFacilitiesReads;
delete globalThis.__sjtuFacilitiesThrottle;
console.log(`10 JavaScript facility transport scenarios, ${diagnosticScenarios} safe diagnostic scenarios, ${multiKindScenarios} official single-kind scenarios and ${messageHintScenarios} safe message-hint scenarios passed`);
