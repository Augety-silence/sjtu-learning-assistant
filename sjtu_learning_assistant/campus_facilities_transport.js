// 固定业务接口；不接收网址、脚本或预约写入，凭据只在当前同源网页内使用。
// 只保留固定阶段与类型，不能把响应正文、URL、凭据或服务端文本带进执行记录。
const safeDiagnostics = value => {
  if (!value || typeof value !== 'object') return undefined;
  const enums = {
    stage: ['space_menu', 'space_list', 'space_identity', 'space_bookings', 'meeting_list', 'meeting_check', 'meeting_bookings', 'unknown'],
    reason: ['content_type', 'body_size', 'json_decode', 'root_shape', 'business_code', 'identity_shape', 'data_shape', 'http_status', 'fetch', 'unknown'],
    content_type: ['json', 'html', 'text', 'other', 'missing'],
    code_type: ['array', 'null', 'object', 'string', 'number', 'boolean', 'undefined'],
    data_type: ['array', 'null', 'object', 'string', 'number', 'boolean', 'undefined'],
    message_hint: ['authentication', 'parameters', 'date_or_time', 'authorization', 'service', 'unknown'],
  };
  const clean = {};
  for (const [key, allowed] of Object.entries(enums)) if (allowed.includes(value[key])) clean[key] = value[key];
  if (!clean.stage || !clean.reason) return undefined;
  if (Number.isInteger(value.http_status) && value.http_status >= 100 && value.http_status <= 599) clean.http_status = value.http_status;
  if (clean.code_type === 'number' && Number.isInteger(value.code) && Math.abs(value.code) <= 1_000_000) clean.code = value.code;
  return clean;
};
const fail = (category, retryable = false, retry_after_seconds, diagnostic) => {
  const diagnostics = safeDiagnostics(diagnostic);
  const detail = diagnostics ? '（' + Object.entries(diagnostics).map(([key, value]) => key + '=' + value).join(';') + '）' : '';
  return JSON.stringify({
    error: (category === 'rate_limited' ? '官方服务请求频繁，冷却后自动重试。' : '图书馆或会议室查询未完成。') + detail, category, retryable,
    ...(retry_after_seconds ? { retry_after_seconds } : {}), ...(diagnostics ? { diagnostics } : {}),
  });
};
const action = request?.action;
const spaceActions = ['spaces', 'library_bookings'];
const meetingActions = ['rooms', 'check', 'meeting_bookings'];
const space = spaceActions.includes(action);
if (!space && !meetingActions.includes(action)) return fail('invalid_params');
const origin = space ? 'https://libspace.sjtu.edu.cn' : 'https://scseat.sjtu.edu.cn';
if (location.origin !== origin) return fail('authentication');
const integer = (x, min, max) => Number.isInteger(x) && x >= min && x <= max;
if (!integer(request.limit, 1, 50) || !integer(request.page, 1, 100)) return fail('invalid_params');
const validDate = value => {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(value + 'T00:00:00Z');
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === value;
};
if (['spaces', 'rooms', 'check'].includes(action) && !validDate(request.date)) return fail('invalid_params');
if (action === 'library_bookings' && (!validDate(request.begin_date) || !validDate(request.end_date) ||
    request.begin_date > request.end_date || !integer(request.status_mask, 0, 65535))) return fail('invalid_params');
if (action === 'check' && (typeof request.room !== 'string' || !request.room.trim() || request.room.length > 100 ||
    !/^([01]\d|2[0-3]):[0-5]\d$/.test(request.start_time) ||
    !/^([01]\d|2[0-3]):[0-5]\d$/.test(request.end_time) || request.end_time <= request.start_time)) return fail('invalid_params');
if (action === 'meeting_bookings' && !['yyy', 'dqr', 'dsh', 'yqx', 'yjs'].includes(request.booking_status)) return fail('invalid_params');
for (const key of ['name', 'campus', 'kind', 'room']) {
  if (request[key] !== undefined && (typeof request[key] !== 'string' || request[key].length > 100)) return fail('invalid_params');
}

const requests = globalThis.__sjtuFacilitiesReads || (globalThis.__sjtuFacilitiesReads = new Map());
const throttle = globalThis.__sjtuFacilitiesThrottle || (globalThis.__sjtuFacilitiesThrottle = { nextAt: 0, cooldownUntil: 0 });
if (throttle.cooldownUntil > Date.now()) return fail('rate_limited', true, Math.ceil((throttle.cooldownUntil - Date.now()) / 1000));
if (requests.size) return fail('conflict', true);
const controller = new AbortController();
requests.set(request.request_id, controller);
let timedOut = false;
const timer = setTimeout(() => { timedOut = true; controller.abort(); }, 18000);
const leave = () => controller.abort();
addEventListener('pagehide', leave, { once: true });
const short = (value, limit = 300) => typeof value === 'string' ? value.slice(0, limit) : '';
const id = value => typeof value === 'string' || typeof value === 'number' ? String(value).slice(0, 100) : '';
const records = rows => Array.isArray(rows) ? rows.filter(x => x && typeof x === 'object' && !Array.isArray(x)) : [];
const number = value => Number.isFinite(Number(value)) && Number(value) >= 0 ? Math.min(1e9, Math.floor(Number(value))) : 0;
let icToken;
let authVerified = false;
if (space) {
  try {
    const stored = JSON.parse(sessionStorage.getItem('userInfo') || 'null');
    if (typeof stored?.token === 'string' && stored.token.length > 0 && stored.token.length < 10000) icToken = stored.token;
  } catch {}
}
const shape = value => value === null ? 'null' : Array.isArray(value) ? 'array' : typeof value;
const stageOf = path => path === '/ic-web/roomMenu' ? 'space_menu'
  : path === '/ic-web/auth/userInfo' ? 'space_identity'
  : path.startsWith('/ic-web/reserve?') ? 'space_list'
  : path.startsWith('/ic-web/reserve/resvInfo?') ? 'space_bookings'
  : path.startsWith('/web/appt/zyxx/searchZyList/') ? 'meeting_list'
  : path === '/web/appt/yyxx/checkYyxx' ? 'meeting_check'
  : path.startsWith('/web/appt/yyxx/wdyy/') ? 'meeting_bookings' : 'unknown';
let lastRead = {};
const rejectResponse = reason => ({ category: 'invalid_response', diagnostics: { ...lastRead, reason } });
const requestOnce = async (path, options = {}) => {
  lastRead = { stage: stageOf(path) };
  const wait = Math.max(0, throttle.nextAt - Date.now());
  if (wait) await new Promise(resolve => { const finish = () => { clearTimeout(delay); controller.signal.removeEventListener('abort', finish); resolve(); };
    const delay = setTimeout(finish, wait); controller.signal.addEventListener('abort', finish, { once: true }); });
  if (controller.signal.aborted) throw { category: 'cancelled' };
  throttle.nextAt = Date.now() + 1000;
  const headers = { Accept: 'application/json', ...(space ? { lan: '1' } : {}) };
  if (space) {
    if (icToken && !options.omitToken) headers.token = icToken;
  }
  if (!space) {
    // 当前官方前端同样只使用token这个键；不扫描其它存储或导出凭据。
    const token = localStorage.getItem('token') || sessionStorage.getItem('token');
    if (typeof token === 'string' && token.length > 0 && token.length < 10000) headers.Authorization = 'Bearer ' + token;
  }
  const init = { method: 'GET', credentials: 'same-origin', cache: 'no-store', redirect: 'error', signal: controller.signal, headers };
  if (options.form) {
    init.method = 'POST'; headers['Content-Type'] = 'application/x-www-form-urlencoded';
    init.body = new URLSearchParams(options.form).toString();
  } else if (options.json) {
    init.method = 'POST'; headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(options.json);
  }
  const response = await fetch(path, init);
  const contentType = response.headers.get('content-type') || '';
  lastRead.http_status = response.status;
  lastRead.content_type = !contentType ? 'missing' : /json/i.test(contentType) ? 'json'
    : /html/i.test(contentType) ? 'html' : /^text\//i.test(contentType) ? 'text' : 'other';
  if (response.status === 429) {
    const seconds = Number(response.headers.get('Retry-After'));
    throw { category: 'rate_limited', retryable: true,
      retry_after_seconds: Number.isFinite(seconds) && seconds > 0 ? Math.min(3600, seconds) : 60 };
  }
  if ([401, 403].includes(response.status)) throw { category: 'authentication' };
  if (!response.ok) throw { category: 'network_error', retryable: response.status >= 500 || response.status === 429 };
  if (!contentType.includes('json')) throw rejectResponse('content_type');
  const reader = response.body.getReader(); const chunks = []; let size = 0;
  try {
    while (true) {
      const { done, value } = await reader.read(); if (done) break;
      size += value.byteLength;
      if (size > 4_000_000) { await reader.cancel(); throw rejectResponse('body_size'); }
      chunks.push(value);
    }
  } finally { reader.releaseLock(); }
  const bytes = new Uint8Array(size); let cursor = 0;
  for (const chunk of chunks) { bytes.set(chunk, cursor); cursor += chunk.byteLength; }
  let data;
  try { data = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes)); }
  catch { throw rejectResponse('json_decode'); }
  if (!data || typeof data !== 'object' || Array.isArray(data)) throw rejectResponse('root_shape');
  lastRead.code_type = shape(data.code); lastRead.data_type = shape(data.data);
  if (typeof data.code === 'number') lastRead.code = data.code;
  // 仅记录关键词类别，不保留原文；提示不能代替业务码或改变认证/重试判定。
  const message = typeof data.message === 'string' ? data.message : typeof data.msg === 'string' ? data.msg : '';
  lastRead.message_hint = /身份|登录|login|authentication|token.{0,20}expired/i.test(message) ? 'authentication'
    : /参数|param/i.test(message) ? 'parameters' : /日期|时段|\bdate\b|\btime\b/i.test(message) ? 'date_or_time'
    : /权限|permission|forbidden/i.test(message) ? 'authorization' : /系统|服务|system|service/i.test(message) ? 'service' : 'unknown';
  if ([300, 401, 403, 302].includes(data.code)) throw { category: 'authentication' };
  if (![0, 200].includes(data.code) && (Number(data.code) === 429 || /请求[过太]?于?频繁|操作[过太]?于?频繁|访问[过太]?于?频繁|too many requests|rate.?limit/i.test(data.message || data.msg || '')))
    throw { category: 'rate_limited', retryable: true, retry_after_seconds: 60 };
  if (data.code !== 0 && data.code !== 200 && action !== 'check') throw rejectResponse('business_code');
  return data;
};
const api = async (path, options = {}) => {
  try { return await requestOnce(path, options); }
  catch (error) {
    if (!space || !icToken || error?.category !== 'authentication') throw error;
    // 查询均为只读；先用Cookie核验身份，再以服务端的新token重读一次。
    const identity = await requestOnce('/ic-web/auth/userInfo', { omitToken: true });
    if (!identity.data || !['number', 'string'].includes(typeof identity.data.accNo) || String(identity.data.accNo).length === 0)
      throw rejectResponse('identity_shape');
    icToken = typeof identity.data.token === 'string' && identity.data.token.length > 0 && identity.data.token.length < 10000
      ? identity.data.token : undefined;
    authVerified = true;
    return await requestOnce(path, options);
  }
};
const booking = row => ({ id: id(row.yyid ?? row.resvId), room: short(row.zymc || row.devName || row.roomName),
  name: short(row.zymc || row.devName || row.roomName), room_name: short(row.zymc || row.devName || row.roomName),
  date: short(row.yyrqStr || row.yyrq || row.resvDate, 100),
  time: short(row.yysj || [row.yykssj, row.yyjssj].filter(Boolean).join('-'), 100),
  start_time: typeof row.startTime === 'number' ? row.startTime : short(row.startTime || row.yykssj, 100),
  end_time: typeof row.endTime === 'number' ? row.endTime : short(row.endTime || row.yyjssj, 100),
  title: short(records(row.yyxxList).map(x => short(x.keyValue)).join('；') || row.title || row.zyyy),
  topic: short(records(row.yyxxList).map(x => short(x.keyValue)).join('；') || row.title || row.zyyy),
  status: short(row.yyztmc || row.spztmc || row.statusName || id(row.resvStatus), 100),
  status_label: short(row.yyztmc || row.spztmc || row.statusName || id(row.resvStatus), 100),
});
const room = row => ({ id: id(row.zyid), number: id(row.zybh), name: short(row.zymc, 100),
  capacity: number(row.rnrs), participant_count: number(row.zschrs),
  open_time: short(row.yykfsj, 50), close_time: short(row.yygbsj, 50),
  fields: records(row.yyxxList).slice(0, 30).map(x => ({ name: short(x.keyName, 100), value: short(x.keyValue), required: true })),
  equipment: records(row.sbxxList).slice(0, 30).map(x => ({ id: id(x.sbid || x.id), name: short(x.sbmc || x.name, 100) })),
  reservations: records(row.yyList).slice(0, 50).map(booking),
});
try {
  let output;
  if (action === 'spaces') {
    const menu = await api('/ic-web/roomMenu');
    if (!Array.isArray(menu.data)) throw rejectResponse('data_shape');
    const campuses = records(menu.data).slice(0, 30).map(x => ({ id: id(x.id), name: short(x.name, 100),
      kinds: records(x.kindList).slice(0, 30).map(k => ({ id: id(k.kindId), name: short(k.kindName, 100) })) }));
    if (!request.campus) output = { items: [], campuses, total: 0, date: request.date, message: '请选择馆舍后查询空间。' };
    else {
      const matches = campuses.filter(x => x.id === request.campus || x.name === request.campus);
      if (matches.length !== 1) throw { category: 'invalid_params' };
      const campus = matches[0]; let kinds = campus.kinds;
      if (request.kind) kinds = kinds.filter(k => k.id === request.kind || k.name === request.kind);
      if (!kinds.length) throw { category: 'invalid_params' };
      // 官方模式3按单类别生成路由；未选择设备时不发送空devIds。
      // 全馆查询分别读取各类别，全部核验成功后合并，不把部分结果当作完整结果。
      const sourceRows = []; let kindHasMore = false;
      const uniqueKinds = [...new Map(kinds.map(k => [k.id, k])).values()];
      for (const kind of uniqueKinds) {
        const qs = new URLSearchParams({ sysKind: '1', resvDates: request.date.replaceAll('-', ''), page: String(request.page),
          pageSize: String(request.limit), kindIds: kind.id, labId: '', campusId: campus.id });
        const data = await api('/ic-web/reserve?' + qs);
        if (!Array.isArray(data.data)) throw rejectResponse('data_shape');
        const kindRows = records(data.data);
        kindHasMore ||= kindRows.length >= request.limit;
        sourceRows.push(...kindRows);
      }
      const seen = new Set();
      const rows = sourceRows.filter(x => {
        const key = id(x.devId);
        if (request.room && key !== request.room && short(x.devName || x.roomName, 100) !== request.room) return false;
        if (key && seen.has(key)) return false;
        if (key) seen.add(key);
        return true;
      });
      const items = rows.slice(0, request.limit).map(x => ({ id: id(x.devId), room_id: id(x.devId), name: short(x.devName || x.roomName, 100),
        campus_id: campus.id, campus_name: campus.name, area_id: id(x.labId), area_name: short(x.labName, 100),
        location: short(x.labName, 100), kind: short(x.kindName, 100), min_users: number(x.minUser), max_users: number(x.maxUser), capacity: number(x.maxUser),
        open_times: records(x.openTimes).slice(0, 20).map(t => ({ start: short(t.openStartTime, 50), end: short(t.openEndTime, 50) })),
        reservations: records(x.resvInfo).slice(0, 50).map(booking),
        rules: Object.fromEntries(['ruleName', 'earliestResvTime', 'latestResvTime', 'minResvTime', 'maxResvTime', 'minUser', 'maxUser']
          .filter(k => typeof x.resvRule?.[k] === 'string' || typeof x.resvRule?.[k] === 'number')
          .map(k => [k, typeof x.resvRule[k] === 'string' ? short(x.resvRule[k], 100) : x.resvRule[k]])) }));
      output = { items, campuses, selected_campus: campus, date: request.date, total: rows.length, truncated: rows.length > items.length,
        has_more: kindHasMore || rows.length > items.length, page: request.page };
    }
  } else if (action === 'library_bookings') {
    const qs = new URLSearchParams({ beginDate: request.begin_date, endDate: request.end_date, needStatus: String(request.status_mask),
      page: String(request.page), pageNum: String(request.limit), orderKey: 'gmt_create', orderModel: 'desc' });
    const data = await api('/ic-web/reserve/resvInfo?' + qs);
    if (!Array.isArray(data.data)) throw rejectResponse('data_shape');
    const items = records(data.data).slice(0, request.limit).map(booking);
    output = { items, total: items.length, page: request.page, has_more: items.length >= request.limit };
  } else if (action === 'meeting_bookings') {
    const data = await api('/web/appt/yyxx/wdyy/' + request.page + '/' + request.limit, { form: { wdyyzt: request.booking_status } });
    if (!Array.isArray(data.data?.list)) throw rejectResponse('data_shape');
    const items = records(data.data.list).slice(0, request.limit).map(booking);
    output = { items, total: number(data.data.total), page: request.page,
      has_more: request.page * request.limit < number(data.data.total) };
  } else {
    // room可能是官方ID；zymc只接受名称，不能把ID当作服务端名称筛选。
    let data = await api('/web/appt/zyxx/searchZyList/' + request.page + '/' + request.limit,
      { form: { zymc: action === 'check' ? '' : request.name || '', zylx: '', yyrq: request.date } });
    if (!Array.isArray(data.data?.list)) throw rejectResponse('data_shape');
    const rows = records(data.data.list); const items = rows.slice(0, request.limit).map(room);
    if (action === 'rooms') output = { items, total: number(data.data.total), date: request.date, page: request.page,
      has_more: request.page * request.limit < number(data.data.total) };
    else {
      // 单次check最多读取4页；列表没读全时明确报错，不把未找到误作任意房间。
      let page = request.page;
      while (page * request.limit < number(data.data.total) && page < request.page + 3) {
        ++page;
        data = await api('/web/appt/zyxx/searchZyList/' + page + '/' + request.limit,
          { form: { zymc: '', zylx: '', yyrq: request.date } });
        if (!Array.isArray(data.data?.list)) throw rejectResponse('data_shape');
        rows.push(...records(data.data.list));
      }
      const matches = rows.filter(x => [id(x.zyid), id(x.zybh), short(x.zymc, 100)].includes(request.room));
      if (matches.length !== 1) throw { category: 'invalid_params' };
      const selected = matches[0];
      const check = await api('/web/appt/yyxx/checkYyxx', { json: { yyid: '', zyid: selected.zyid, yyrq: request.date,
        yysjList: [{ yykssj: request.start_time, yyjssj: request.end_time }] } });
      output = { items: [], available: [0, 200].includes(check.code), room: room(selected), date: request.date,
        message: short(check.message) || ([0, 200].includes(check.code) ? '时段校验通过，尚未提交预约。' : '该时段不可预约。') };
    }
  }
  return JSON.stringify({ status: 'ok', ...output, ...(authVerified ? { auth_verified: true } : {}) });
} catch (error) {
  if (error?.category === 'rate_limited') {
    const seconds = Math.max(60, Math.min(3600, error.retry_after_seconds || 60));
    throttle.cooldownUntil = Date.now() + seconds * 1000;
    return fail('rate_limited', true, seconds);
  }
  return fail(controller.signal.aborted ? timedOut ? 'timeout' : 'cancelled' : error?.category || 'network_error',
    error?.retryable === true, undefined, error?.category === 'invalid_response' ? error.diagnostics : undefined);
} finally {
  clearTimeout(timer); requests.delete(request.request_id); removeEventListener('pagehide', leave);
}
