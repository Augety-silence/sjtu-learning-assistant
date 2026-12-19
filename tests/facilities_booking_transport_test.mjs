import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
// 请求节流使用异步计时器；合成协议用零延迟调度，避免真实等待。
const nativeTimeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, delay, ...args) => nativeTimeout(fn, delay <= 2000 ? 0 : delay, ...args);
const source = readFileSync(new URL('../sjtu_learning_assistant/campus_facilities_booking_transport.js', import.meta.url), 'utf8');
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const run = new AsyncFunction('request', 'location', 'fetch', 'localStorage', 'sessionStorage', 'addEventListener', 'removeEventListener', source);
const date = new Date(Date.now() + 3 * 86400000).toISOString().slice(0, 10);
const plan = { target: 'library_seat', mode: 'auto_book', grant: true, date, start_time: '09:00', end_time: '12:00',
  duration_minutes: 60, preferences: { campus: '3', area: '35' }, booking_details: {} };
const storage = { getItem: key => key === 'userInfo' ? JSON.stringify({ token: 'synthetic-token' }) : null };
const response = data => new Response(JSON.stringify(data), { headers: { 'Content-Type': 'application/json' } });
const epoch = time => Date.parse(date + 'T' + time + ':00+08:00');
let calls = []; let captcha = '0'; let failWrite = false; let currentOwner = 42; let noLogin = false;
let seatReceipt = { statusName: '已预约' };
// 官网 LC2-E-004 的字段形状；账号、座位编号与预约数据均为合成值。
const officialSeat = { devId: 100, devName: 'LC2-E-004', devProp: 2, onlyView: false,
  resvRule: { classKind: 8, minResvTime: 60, maxResvTime: 960 },
  openTimes: [{ openStartTime: '08:00', openEndTime: '22:30', openLimit: 1 }],
  resvInfo: [{ startTime: epoch('09:00'), endTime: epoch('10:00') }] };
let seatOverrides = {}; let noSeats = false;
const fetch = async (path, options) => {
  calls.push([path, options]);
  if (path === '/ic-web/auth/userInfo') return response(noLogin ? { code: 300 } : { code: 0, data: { accNo: currentOwner } });
  if (path === '/ic-web/seatMenu') return response({ code: 0, data: [{ id: 3, name: '闵行主馆', children: [
    { id: 8, name: '二楼', children: [{ id: 35, name: 'B200-东区（E）' }] }] }] });
  if (path.startsWith('/ic-web/reserve?')) {
    assert.equal(new URL('https://x/' + path).searchParams.get('roomIds'), '35');
    assert.equal(new URL('https://x/' + path).searchParams.get('resvDates'), date.replaceAll('-', ''));
    assert.equal(new URL('https://x/' + path).searchParams.get('sysKind'), '8');
    return response({ code: 0, data: noSeats ? [] : [{ ...officialSeat, ...seatOverrides }] });
  }
  if (path === '/ic-web/sysConfig/public') return response({ code: 0, data: [{ sysKey: 'resvCode', sysValue: captcha }] });
  if (path === '/ic-web/reserve' && options.method === 'POST') {
    const payload = JSON.parse(options.body); assert.equal(payload.sysKind, 8); assert.deepEqual(payload.resvDev, [100]);
    assert.equal(payload.appAccNo, 42); assert.deepEqual(payload.resvMember, [42]);
    assert.equal(payload.resvBeginTime, date + ' 10:00:00'); assert.equal(payload.resvEndTime, date + ' 11:00:00');
    assert.equal(options.headers.token, 'synthetic-token');
    if (failWrite) throw Error('response lost'); return response({ code: 0, data: {} });
  }
  if (path.startsWith('/ic-web/reserve/resvInfo?')) return response({ code: 0, data: [{ resvId: 'R1', appAccNo: 42, devId: 100,
    startTime: epoch('10:00'), endTime: epoch('11:00'), ...seatReceipt, devName: '座位100' }] });
  assert.fail('Unexpected endpoint ' + path);
};
const execute = async request => JSON.parse(await run({ plan, transport_request_id: 'native-fixture', ...request },
  { origin: 'https://libseat.sjtu.edu.cn' }, fetch, storage, storage, () => {}, () => {}));
let found = await execute({ action: 'find' });
assert.equal(found.available, true); assert.equal(found.candidate.start_time, '10:00'); assert.equal(found.candidate.end_time, '11:00');
assert.equal(found.candidate.verified, true); assert.equal(found.candidate.campus, '3');
assert.equal(found.candidate.area, '35'); assert.equal(found.candidate.campus_label, '闵行主馆');
assert.equal(found.candidate.area_label, 'B200-东区（E）'); assert.equal(calls.some(([, options]) => options.method === 'POST'), false);
assert.equal(found.candidate.name, 'LC2-E-004'); assert.equal(found.auth_verified, true);
for (const [name, overrides] of [
  ['onlyView', { onlyView: true }],
  ['missing rule', { resvRule: undefined }],
  ['minimum longer than authorized window', { resvRule: { classKind: 8, minResvTime: 240, maxResvTime: 960 } }],
  ['maximum shorter than requested duration', { resvRule: { classKind: 8, minResvTime: 30, maxResvTime: 30 } }],
  ['closed during authorized window', { openTimes: [{ openStartTime: '13:00', openEndTime: '22:30', openLimit: 1 }] }],
  ['fixed opening period', { openTimes: [{ openStartTime: '08:00', openEndTime: '22:30', openLimit: 2 }] }],
  ['fully occupied', { resvInfo: [{ startTime: epoch('09:00'), endTime: epoch('12:00') }] }],
  ['unreadable occupancy', { resvInfo: [{ startTime: 'unknown', endTime: epoch('12:00') }] }],
]) {
  seatOverrides = overrides; calls = [];
  const unavailable = await execute({ action: 'find', plan: { ...plan, mode: 'notify' } });
  assert.equal(unavailable.available, false, name); assert.equal(unavailable.status, 'monitoring', name);
  assert.equal(calls.some(([, options]) => options.method === 'POST'), false, name);
}
seatOverrides = {}; noSeats = true; calls = [];
const emptySeats = await execute({ action: 'find', plan: { ...plan, mode: 'notify' } });
assert.equal(emptySeats.available, false); assert.equal(emptySeats.status, 'monitoring');
assert.equal(calls.filter(([path]) => path.startsWith('/ic-web/reserve?')).length, 1);
assert.equal(calls.some(([, options]) => options.method === 'POST'), false);
noSeats = false;
console.log('9 official seat availability regressions passed; all requests read-only');
calls = [];
let booked = await execute({ action: 'book', candidate: found.candidate, request_id: 'a'.repeat(32) });
assert.equal(booked.status, 'booked'); assert.equal(booked.receipt.id, 'R1'); assert.equal(booked.receipt.verified, true);
assert.equal(calls.filter(([, options]) => options.method === 'POST').length, 1);
assert.equal(JSON.stringify(booked).includes('synthetic-token'), false);
calls = []; captcha = '2';
let blocked = await execute({ action: 'book', candidate: found.candidate, request_id: 'b'.repeat(32) });
assert.equal(blocked.status, 'needs_input'); assert.equal(calls.some(([, options]) => options.method === 'POST'), false);
calls = []; captcha = '0'; failWrite = true;
let unknown = await execute({ action: 'book', candidate: found.candidate, request_id: 'c'.repeat(32) });
assert.equal(unknown.status, 'unknown'); assert.equal(calls.filter(([, options]) => options.method === 'POST').length, 1);
calls = [];
let reconciled = await execute({ action: 'reconcile', candidate: found.candidate, request_id: 'c'.repeat(32) });
assert.equal(reconciled.status, 'booked'); assert.equal(calls.some(([, options]) => options.method === 'POST'), false);
calls = [];
let denied = await execute({ action: 'book', plan: { ...plan, grant: false }, candidate: found.candidate, request_id: 'd'.repeat(32) });
assert.equal(denied.status, 'needs_input'); assert.equal(calls.length, 0);
noLogin = true;
const loggedOut = await execute({ action: 'reconcile', candidate: found.candidate });
assert.equal(loggedOut.status, 'needs_login'); assert.equal('submitted' in loggedOut, false);
noLogin = false; currentOwner = 43; calls = [];
const switched = await execute({ action: 'book', candidate: found.candidate, request_id: 'd'.repeat(32) });
assert.equal(switched.status, 'needs_login'); assert.equal(switched.submitted, false);
assert.equal(calls.some(([path, options]) => path === '/ic-web/reserve' && options.method === 'POST'), false);
const switchedReconcile = await execute({ action: 'reconcile', candidate: found.candidate });
assert.equal(switchedReconcile.status, 'needs_login'); assert.equal('submitted' in switchedReconcile, false);
currentOwner = 42; calls = [];
for (const [resvStatus, expected] of [[2, 'booked'], [4, 'booked'], [3, 'booked'], [64, 'booked'], [1024, 'booked'],
  [256, 'awaiting_review'], [8192, 'awaiting_review'], [258, 'awaiting_review'], [512, 'unknown'], [128, 'unknown'],
  [16, 'unknown'], [4096, 'unknown'], [8, 'unknown'], [32768, 'unknown']]) {
  seatReceipt = { resvStatus };
  assert.equal((await execute({ action: 'reconcile', candidate: found.candidate })).status, expected, 'IC status ' + resvStatus);
}
assert.equal(calls.some(([, options]) => options.method === 'POST'), false);
seatReceipt = { resvStatus: 2, statusName: '已取消' };
assert.equal((await execute({ action: 'reconcile', candidate: found.candidate })).status, 'unknown');
console.log('24 executable seat booking and reconciliation scenarios passed; all writes intercepted');
const meetingPlan = { ...plan, target: 'meeting', preferences: { room: 'M1' }, duration_minutes: 45,
  booking_details: { phone: '13800000000', topic: '模拟预约事由' } };
let meetingCalls = []; let meetingReceiptStatus = '待审核'; let meetingSecondPage = false; let meetingFifthPage = false;
const meetingFetch = async (path, options) => {
  meetingCalls.push([path, options]);
  if (path === '/web/appt/index/getUserInfo') return response({ code: 200, data: { code: 'synthetic-owner', internalUser: true } });
  if (path.includes('searchZyList')) {
    assert.equal(new URLSearchParams(options.body).get('zymc'), '');
    if (meetingFifthPage && !path.endsWith('/5/50')) return response({ code: 200, data: { total: 201,
      list: [{ zyid: 'M2', zymc: '会议室A-扩展', yykfsj: '08:00', yygbsj: '22:00', yyList: [] }] } });
    if (meetingSecondPage && path.endsWith('/1/50')) return response({ code: 200, data: { total: 51,
      list: [{ zyid: 'M2', zymc: '会议室A-扩展', yykfsj: '08:00', yygbsj: '22:00', yyList: [] }] } });
    return response({ code: 200, data: { total: 1, list: [{ zyid: 'M1', zymc: '会议室A',
      yykfsj: '08:00', yygbsj: '22:00', yyList: [], yyxxList: [{ keyName: '事项' }] }] } });
  }
  if (path === '/web/appt/yyxx/checkYyxx') return response({ code: 200 });
  if (path === '/web/appt/main/uuid') return response({ code: 200, data: 'synthetic-booking-id' });
  if (path === '/web/appt/yyxx/add') {
    const payload = JSON.parse(options.body); assert.equal(payload.yyid, 'synthetic-booking-id');
    assert.deepEqual(payload.yysjList, [{ yykssj: '09:00', yyjssj: '10:00' }]);
    assert.equal(payload.yyxxList[0].keyValue, '模拟预约事由');
    return response({ code: 200 });
  }
  if (path.includes('/wdyy/')) {
    const group = new URLSearchParams(options.body).get('wdyyzt');
    return response({ code: 200, data: { list: group === 'dsh' ? [{ yyid: 'synthetic-booking-id', zyid: 'M1',
      zymc: '会议室A', yyrq: date, yykssj: '09:00', yyjssj: '10:00', yyztmc: meetingReceiptStatus }] : [] } });
  }
  assert.fail('Unexpected meeting endpoint ' + path);
};
const meetingStorage = { getItem: key => key === 'token' ? 'synthetic-meeting-token' : null };
const meeting = async request => JSON.parse(await run({ plan: meetingPlan, transport_request_id: 'meeting-fixture', ...request },
  { origin: 'https://scseat.sjtu.edu.cn' }, meetingFetch, meetingStorage, meetingStorage, () => {}, () => {}));
let meetingFound = await meeting({ action: 'find' });
assert.equal(meetingFound.available, true); assert.equal(meetingFound.candidate.start_time, '09:00');
assert.equal(meetingFound.candidate.end_time, '10:00'); // 45分钟向上取服务端30分钟格，仍在授权窗内。
let meetingBooked = await meeting({ action: 'book', candidate: meetingFound.candidate, request_id: 'e'.repeat(32) });
assert.equal(meetingBooked.status, 'awaiting_review'); assert.equal(meetingBooked.receipt.verified, true);
assert.equal(meetingBooked.submitted, true);
assert.deepEqual(meetingCalls.filter(([path]) => path.includes('/wdyy/')).map(([, options]) =>
  new URLSearchParams(options.body).get('wdyyzt')), ['dqr', 'dsh', 'dqd', 'yyy']);
assert.equal(meetingCalls.filter(([path]) => path === '/web/appt/yyxx/add').length, 1);
assert.equal(JSON.stringify(meetingBooked).includes('synthetic-meeting-token'), false);
let needsInput = await meeting({ action: 'book', plan: { ...meetingPlan, booking_details: {} },
  candidate: meetingFound.candidate, request_id: 'f'.repeat(32) });
assert.equal(needsInput.status, 'needs_input'); assert.equal(needsInput.submitted, false);
assert.equal(meetingCalls.filter(([path]) => path === '/web/appt/yyxx/add').length, 1);
for (const label of ['已取消', '预约失败', '未知状态', '预约成功，已取消']) {
  meetingReceiptStatus = label;
  assert.equal((await meeting({ action: 'reconcile', candidate: meetingFound.candidate })).status, 'unknown');
}
assert.equal(meetingCalls.filter(([path]) => path === '/web/appt/yyxx/add').length, 1);
meetingSecondPage = true; meetingCalls = [];
const pageTwo = await meeting({ action: 'find' });
assert.equal(pageTwo.candidate.id, 'M1'); assert.equal(pageTwo.candidate.room, 'M1');
assert.equal(pageTwo.candidate.room_label, '会议室A');
assert.deepEqual(meetingCalls.filter(([path]) => path.includes('searchZyList')).map(([path]) => path),
  ['/web/appt/zyxx/searchZyList/1/50', '/web/appt/zyxx/searchZyList/2/50']);
assert.equal(meetingCalls.some(([path]) => path.endsWith('/add')), false);
meetingSecondPage = false; meetingFifthPage = true; meetingCalls = [];
const pageFive = await meeting({ action: 'find' });
assert.equal(pageFive.candidate.id, 'M1'); assert.equal(pageFive.candidate.room, 'M1');
assert.equal(meetingCalls.filter(([path]) => path.includes('searchZyList')).length, 5);
assert.equal(meetingCalls.some(([path]) => path.endsWith('/5/50')), true);
assert.equal(meetingCalls.some(([path]) => path.endsWith('/add')), false);
let boundedPages = [];
const bounded = JSON.parse(await run({ plan: meetingPlan, action: 'find', transport_request_id: 'bounded-fixture' },
  { origin: 'https://scseat.sjtu.edu.cn' }, async (path, options) => {
    if (path === '/web/appt/index/getUserInfo') return response({ code: 200, data: { code: 'synthetic-owner', internalUser: true } });
    boundedPages.push(path);
    assert.equal(options.method, 'POST'); assert.equal(path.includes('searchZyList'), true);
    return response({ code: 200, data: { total: 1100, list: [{ zyid: 'M2', zymc: '其它会议室' }] } });
  }, meetingStorage, meetingStorage, () => {}, () => {}));
assert.equal(bounded.available, false); assert.equal(bounded.has_more, true); assert.equal(boundedPages.length, 20);
assert.equal(boundedPages.at(-1), '/web/appt/zyxx/searchZyList/20/50');
assert.match(bounded.message, /未读取/);
console.log('10 executable meeting scenarios passed; all writes intercepted');

calls = [];
const unknownCampus = await execute({ action: 'find', plan: { ...plan, mode: 'notify', preferences: { campus: '999', area: '35' } } });
assert.equal(unknownCampus.available, false); assert.equal(unknownCampus.status, 'monitoring');
assert.equal(calls.some(([path]) => path.startsWith('/ic-web/reserve?')), false);
calls = [];
const partialArea = await execute({ action: 'find', plan: { ...plan, mode: 'notify', preferences: { campus: '3', area: 'B200' } } });
assert.equal(partialArea.available, false);
assert.equal(calls.some(([path]) => path.startsWith('/ic-web/reserve?')), false);

const spacePlan = { ...plan, target: 'library_space', mode: 'notify', preferences: { campus: '5', area: '8', room: '101' } };
let spaceCalls = []; let spaceTargetPage = 1; let spaceNeverFound = false;
const spaceFetch = async (path, options) => {
  spaceCalls.push([path, options]);
  if (path === '/ic-web/auth/userInfo') return response({ code: 0, data: { accNo: 42 } });
  if (path === '/ic-web/roomMenu') return response({ code: 0, data: [
    { id: 3, name: '主馆', kindList: [{ kindId: 9, kindName: '研讨室' }] },
    { id: 5, name: '包玉刚图书馆', kindList: [{ kindId: 9, kindName: '研讨室' }] }] });
  const params = new URL('https://x' + path).searchParams;
  assert.equal(params.get('campusId'), '5'); assert.equal(options.method, 'GET');
  if (Number(params.get('page')) < spaceTargetPage || spaceNeverFound)
    return response({ code: 0, data: Array.from({ length: 50 }, (_, index) => ({ devId: 'other-' + index, devName: '其它房间', labId: 8 })) });
  const base = { devProp: 0, resvRule: { minResvTime: 30, maxResvTime: 120 }, openTimes: [{ openStartTime: '08:00', openEndTime: '22:00' }], resvInfo: [] };
  return response({ code: 0, data: [
    { ...base, devId: 102, devName: '研讨室101', labId: 8, labName: '二楼东区' },
    { ...base, devId: 101, devName: '研讨室101', labId: 7, labName: '二楼西区' },
    { ...base, devId: 101, devName: '研讨室101', labId: 8, labName: '二楼东区' }] });
};
const spaceFound = JSON.parse(await run({ plan: spacePlan, action: 'find', transport_request_id: 'space-fixture' },
  { origin: 'https://libspace.sjtu.edu.cn' }, spaceFetch, storage, storage, () => {}, () => {}));
assert.equal(spaceFound.candidate.id, '101'); assert.equal(spaceFound.candidate.campus, '5');
assert.equal(spaceFound.candidate.area, '8'); assert.equal(spaceFound.candidate.area_label, '二楼东区');
assert.equal(spaceFound.candidate.room, '101'); assert.equal(spaceCalls.length, 3);
spaceTargetPage = 5; spaceCalls = [];
const spacePageFive = JSON.parse(await run({ plan: spacePlan, action: 'find', transport_request_id: 'space-page-five' },
  { origin: 'https://libspace.sjtu.edu.cn' }, spaceFetch, storage, storage, () => {}, () => {}));
assert.equal(spacePageFive.candidate.id, '101'); assert.equal(spacePageFive.candidate.campus, '5');
assert.equal(spaceCalls.filter(([path]) => path.startsWith('/ic-web/reserve?')).length, 5);
assert.equal(spaceCalls.some(([, options]) => options.method === 'POST'), false);
spaceNeverFound = true; spaceCalls = [];
const spaceBounded = JSON.parse(await run({ plan: spacePlan, action: 'find', transport_request_id: 'space-bounded' },
  { origin: 'https://libspace.sjtu.edu.cn' }, spaceFetch, storage, storage, () => {}, () => {}));
assert.equal(spaceBounded.available, false); assert.equal(spaceBounded.has_more, true);
assert.equal(spaceCalls.filter(([path]) => path.startsWith('/ic-web/reserve?')).length, 20);
assert.equal(new URL('https://x' + spaceCalls.at(-1)[0]).searchParams.get('page'), '20');
console.log('5 exact library and area scope scenarios passed; all requests read-only');
