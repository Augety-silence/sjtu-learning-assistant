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
console.log('10 JavaScript facility transport scenarios passed');
