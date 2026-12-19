// 设施预授权任务的固定适配；不接受任意接口，所有凭据留在网页同源上下文。
const plan = request?.plan;
const target = plan?.target;
const origins = { library_seat: 'https://libseat.sjtu.edu.cn', library_space: 'https://libspace.sjtu.edu.cn', meeting: 'https://scseat.sjtu.edu.cn' };
const result = value => JSON.stringify(value);
const invalid = message => result({ status: 'needs_input', needs_input: true, available: false,
  ...(request.action !== 'reconcile' ? { submitted: false } : {}), message });
if (!origins[target] || location.origin !== origins[target]) return result({ status: 'needs_login', needs_login: true, available: false,
  ...(request.action !== 'reconcile' ? { submitted: false } : {}) });
if (!['find', 'book', 'reconcile'].includes(request.action)) return invalid('预约操作类型无效。');
const throttle = globalThis.__sjtuFacilitiesThrottle || (globalThis.__sjtuFacilitiesThrottle = { nextAt: 0, cooldownUntil: 0 });
const limited = seconds => result({ status: writing ? 'unknown' : 'failed', available: false,
  category: 'rate_limited', retryable: true, retry_after_seconds: Math.max(1, Math.ceil(seconds)),
  ...(!writing && request.action !== 'reconcile' ? { submitted: false } : {}),
  message: writing ? '写请求可能已送达，官方服务限流，正在等待只读核对，不重复预约。' : '官方服务请求频繁，已暂停查询，冷却后会自动重试。' });
let writing = false;
if (throttle.cooldownUntil > Date.now()) return limited((throttle.cooldownUntil - Date.now()) / 1000);
const validDate = x => typeof x === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(x) &&
  !Number.isNaN(Date.parse(x + 'T00:00:00Z')) && new Date(x + 'T00:00:00Z').toISOString().slice(0, 10) === x;
const validTime = x => typeof x === 'string' && /^([01]\d|2[0-3]):[0-5]\d$/.test(x);
if (!validDate(plan.date) || !validTime(plan.start_time) || !validTime(plan.end_time) ||
  plan.end_time <= plan.start_time || !Number.isInteger(plan.duration_minutes) || plan.duration_minutes < 1 ||
  plan.duration_minutes > 720) return invalid('预约时间段无效。');
if (request.action === 'book' && (plan.grant !== true || plan.mode !== 'auto_book' || !/^[0-9a-f]{32}$/.test(request.request_id || '')))
  return invalid('该任务没有有效自动预约授权。');

const controller = new AbortController();
const reads = globalThis.__sjtuFacilitiesReads || (globalThis.__sjtuFacilitiesReads = new Map());
if (reads.size) return result({ error: '校园业务正在处理其他操作。', category: 'conflict', retryable: true, retry_after_seconds: 5 });
reads.set(request.transport_request_id, controller);
const timer = setTimeout(() => controller.abort(), 22000);
const leave = () => controller.abort();
addEventListener('pagehide', leave, { once: true });
const text = (x, length = 200) => typeof x === 'string' ? x.slice(0, length) : '';
const id = x => ['string', 'number'].includes(typeof x) ? String(x).slice(0, 100) : '';
const rows = x => Array.isArray(x) ? x.filter(v => v && typeof v === 'object' && !Array.isArray(v)) : [];
const minutes = x => Number(x.slice(0, 2)) * 60 + Number(x.slice(3, 5));
const hhmm = x => String(Math.floor(x / 60)).padStart(2, '0') + ':' + String(x % 60).padStart(2, '0');
const timestamp = x => {
  if (typeof x === 'number') return x;
  if (typeof x !== 'string') return NaN;
  if (/^\d{1,2}:\d{2}/.test(x)) return Date.parse(plan.date + 'T' + x.slice(0, 5).padStart(5, '0') + ':00+08:00');
  return Date.parse(x.replace(' ', 'T').replaceAll('/', '-') + (/Z$|[+-]\d\d:\d\d$/.test(x) ? '' : '+08:00'));
};
const instant = x => Date.parse(plan.date + 'T' + x + ':00+08:00');
let icUser;
let meetingUser;
// 只读取官网现用键。旧标签页的业务token可能过期，Cookie会话仍有效；
// 身份核验允许一次无旧token的只读恢复，写请求始终只发送一次。
let icToken;
try {
  const stored = JSON.parse(sessionStorage.getItem('userInfo') || 'null');
  if (typeof stored?.token === 'string' && stored.token.length > 0 && stored.token.length < 10000) icToken = stored.token;
} catch {}
let identityVerified = false;
const owner = async value => {
  if (!value || !['string', 'number'].includes(typeof value)) throw { category: 'authentication' };
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(target + ':' + value));
  return Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, '0')).join('');
};
const api = async (path, { json, form, write = false, acceptFailure = false, omitToken = false } = {}) => {
  const wait = Math.max(0, throttle.nextAt - Date.now());
  if (wait) await new Promise(resolve => { const finish = () => { clearTimeout(delay); controller.signal.removeEventListener('abort', finish); resolve(); };
    const delay = setTimeout(finish, wait); controller.signal.addEventListener('abort', finish, { once: true }); });
  if (controller.signal.aborted) throw { category: 'cancelled' };
  throttle.nextAt = Date.now() + 1000;
  const headers = { Accept: 'application/json', lan: '1' };
  if (target === 'meeting') {
    const token = localStorage.getItem('token') || sessionStorage.getItem('token');
    if (typeof token === 'string' && token.length < 10000) headers.Authorization = 'Bearer ' + token;
  } else {
    if (!omitToken && icToken) headers.token = icToken;
  }
  const options = { method: 'GET', credentials: 'same-origin', redirect: 'error', signal: controller.signal, cache: 'no-store', headers };
  if (json !== undefined) { options.method = 'POST'; headers['Content-Type'] = 'application/json'; options.body = JSON.stringify(json); }
  if (form !== undefined) { options.method = 'POST'; headers['Content-Type'] = 'application/x-www-form-urlencoded'; options.body = new URLSearchParams(form).toString(); }
  if (write) writing = true;
  const response = await fetch(path, options);
  if (response.status === 429) {
    const seconds = Number(response.headers.get('Retry-After'));
    throw { category: 'rate_limited', retry_after_seconds: Number.isFinite(seconds) && seconds > 0 ? Math.min(3600, seconds) : 60 };
  }
  if ([401, 403].includes(response.status)) throw { category: 'authentication' };
  if (!response.ok) throw { category: 'network_error' };
  if (!response.headers.get('content-type')?.includes('json')) throw { category: 'invalid_response' };
  const reader = response.body.getReader(); let size = 0; const chunks = [];
  try {
    while (true) { const { done, value } = await reader.read(); if (done) break;
      size += value.byteLength; if (size > 2000000) { await reader.cancel(); throw { category: 'invalid_response' }; } chunks.push(value); }
  } finally { reader.releaseLock(); }
  const bytes = new Uint8Array(size); let pos = 0;
  for (const chunk of chunks) { bytes.set(chunk, pos); pos += chunk.byteLength; }
  let data;
  try { data = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes)); } catch { throw { category: 'invalid_response' }; }
  if (!data || typeof data !== 'object' || Array.isArray(data)) throw { category: 'invalid_response' };
  if ([300, 302, 401, 403].includes(data.code)) throw { category: 'authentication' };
  if (![0, 200].includes(data.code) && (Number(data.code) === 429 || /请求[过太]?于?频繁|操作[过太]?于?频繁|访问[过太]?于?频繁|too many requests|rate.?limit/i.test(data.message || data.msg || '')))
    throw { category: 'rate_limited', retry_after_seconds: 60 };
  if (![0, 200].includes(data.code) && !acceptFailure) throw { category: 'rejected', message: text(data.message) };
  return data;
};
const identity = async () => {
  let data;
  try { data = await api('/ic-web/auth/userInfo'); }
  catch (error) {
    if (error?.category !== 'authentication' || !icToken) throw error;
    data = await api('/ic-web/auth/userInfo', { omitToken: true });
  }
  if (!data.data || !['number', 'string'].includes(typeof data.data.accNo) || String(data.data.accNo).length === 0)
    throw { category: 'invalid_response' };
  if (typeof data.data.token === 'string' && data.data.token.length > 0 && data.data.token.length < 10000) icToken = data.data.token;
  identityVerified = true;
  return data;
};
const matches = (value, key, item) => !value || id(item[key]) === value || text(item.name || item.zymc || item.devName, 100) === value;
const scope = (candidate, labels) => {
  const out = { ...candidate };
  for (const key of ['campus', 'area', 'room']) {
    const value = plan.preferences?.[key]; const label = labels[key];
    if (label) { out[key] = value || label.name; out[key + '_label'] = label.name; out[key + '_id'] = label.id; }
    if (value && !label) return null;
  }
  return out;
};
const slot = (item, periods, occupied) => {
  if (!periods.length) return null;
  const rule = item.resvRule;
  // 官网可约座位也会携带 devProp=2；是否可约按 onlyView、开放时段及预约规则核验。
  if (target !== 'meeting' && (!rule || typeof rule !== 'object' || item.onlyView)) return null;
  const min = Number(rule?.minResvTime || 0), max = Number(rule?.maxResvTime || 0);
  let length = Math.max(plan.duration_minutes, Number.isFinite(min) ? min : 0);
  // 当前学生中心官方前端按30分钟生成可选格，使用同样粒度，再交服务器check。
  if (target === 'meeting') length = Math.ceil(length / 30) * 30;
  if (max > 0 && length > max) return null;
  const floor = Math.max(minutes(plan.start_time), Math.ceil((Date.now() - instant('00:00')) / 60000) + 1);
  const latest = minutes(plan.end_time);
  for (const period of periods) {
    if (!validTime(period.start) || !validTime(period.end)) continue;
    let start = Math.max(floor, minutes(period.start)); const end = Math.min(latest, minutes(period.end));
    if (target === 'meeting') start = Math.ceil(start / 30) * 30;
    for (let minute = start; minute + length <= end; minute += target === 'meeting' ? 30 : 1) {
      const begin = instant(hhmm(minute)); const finish = instant(hhmm(minute + length));
      const ahead = (begin - Date.now()) / 60000;
      const earliest = Number(rule?.earliestResvTime || 0), minimumAhead = Number(rule?.latestResvTime || 0);
      if (minimumAhead > 0 && ahead < minimumAhead || earliest > 0 && ahead > earliest) continue;
      // 固定开放时段只允许完整匹配，不任意切割服务端声明的时段。
      if ((Number(period.openLimit) & 2) && (minute !== minutes(period.start) || minute + length !== minutes(period.end))) continue;
      let invalid = false; const conflicts = [];
      for (const busy of occupied) { const a = timestamp(busy.startTime || busy.yykssj); const b = timestamp(busy.endTime || busy.yyjssj);
        if (!Number.isFinite(a) || !Number.isFinite(b)) { invalid = true; break; } conflicts.push([a, b]); }
      if (invalid || conflicts.some(([a, b]) => a < finish && b > begin)) continue;
      return { date: plan.date, start_time: hhmm(minute), end_time: hhmm(minute + length) };
    }
  }
  return null;
};
let selected;
let hasMore = false;
let scanCursor;
let totalAreas;
let scannedAreas;
// 与位置下拉一致：每次最多20页、每页50条；仍有未读候选时明确标记。
const maxCandidatePages = 20;
const find = async () => {
  if (target === 'meeting') {
    const identity = await api('/web/appt/index/getUserInfo'); meetingUser = identity.data;
    const ownerFingerprint = await owner(meetingUser?.code || meetingUser?.xgh);
    for (let page = 1; page <= maxCandidatePages; ++page) {
    const data = await api('/web/appt/zyxx/searchZyList/' + page + '/50', { form: { zymc: '', zylx: '', yyrq: plan.date } });
    if (!Array.isArray(data.data?.list)) throw { category: 'invalid_response' };
    for (const room of rows(data.data.list)) {
      if (!matches(plan.preferences?.room, 'zyid', room) && id(room.zybh) !== plan.preferences?.room) continue;
      const weekday = new Date(plan.date + 'T00:00:00Z').getUTCDay(); const weekend = weekday === 0 || weekday === 6;
      const times = slot(room, [{ start: text(weekend && room.zmyykfsj || room.yykfsj, 5), end: text(weekend && room.zmyygbsj || room.yygbsj, 5) }],
        rows(room.yyList).filter(row => !row.yyrq || text(row.yyrq, 10) === plan.date));
      if (!times) continue;
      const check = await api('/web/appt/yyxx/checkYyxx', { json: { yyid: '', zyid: room.zyid, yyrq: plan.date,
        yysjList: [{ yykssj: times.start_time, yyjssj: times.end_time }] }, acceptFailure: true });
      if (![0, 200].includes(check.code)) continue;
      selected = room;
      return scope({ id: id(room.zyid), target, name: text(room.zymc), ...times, verified: true, owner_fingerprint: ownerFingerprint }, { room: { id: id(room.zyid), name: text(room.zymc) } });
    }
    if (page * 50 >= Number(data.data.total || 0)) break;
    if (page === maxCandidatePages) hasMore = true;
    }
    return null;
  }
  const user = await identity();
  icUser = user.data;
  const ownerFingerprint = await owner(icUser.accNo);
  if (target === 'library_seat') {
    const menu = await api('/ic-web/seatMenu'); if (!Array.isArray(menu.data)) throw { category: 'invalid_response' };
    const preferences = request.action === 'book' ? { ...plan.preferences,
      campus: request.candidate?.campus_id || request.candidate?.campus,
      area: request.candidate?.area_id || request.candidate?.area, room: request.candidate?.id } : plan.preferences || {};
    const areas = [];
    for (const campus of rows(menu.data)) {
      if (!matches(preferences.campus, 'id', campus)) continue;
      for (const floor of rows(campus.children)) for (const area of rows(floor.children)) {
        if (matches(preferences.area, 'id', area)) areas.push({ campus, area });
      }
    }
    totalAreas = areas.length; scannedAreas = 0; hasMore = areas.length > 1;
    if (!areas.length) return null;
    const index = request.action === 'book' ? 0 : (Number.isInteger(plan.scan_cursor) ? plan.scan_cursor : 0) % areas.length;
    const { campus, area } = areas[index];
        const qs = new URLSearchParams({ roomIds: id(area.id), resvDates: plan.date.replaceAll('-', ''), sysKind: '8' });
        const data = await api('/ic-web/reserve?' + qs); if (!Array.isArray(data.data)) throw { category: 'invalid_response' };
        // 只有本区域成功读完才推进持久游标；失败/限流下轮仍检查相同区域。
        scannedAreas = 1; scanCursor = (index + 1) % areas.length;
        for (const seat of rows(data.data)) {
          if (!matches(preferences.room, 'devId', { ...seat, name: seat.devName })) continue;
          const times = slot(seat, rows(seat.openTimes).map(x => ({ start: text(x.openStartTime, 5), end: text(x.openEndTime, 5), openLimit: x.openLimit })), rows(seat.resvInfo));
          if (!times) continue;
          selected = seat;
          return scope({ id: id(seat.devId), target, name: text(seat.devName), ...times, verified: true, owner_fingerprint: ownerFingerprint }, {
            campus: { id: id(campus.id), name: text(campus.name) }, area: { id: id(area.id), name: text(area.name) },
            room: { id: id(seat.devId), name: text(seat.devName) } });
        }
    return null;
  }
  const menu = await api('/ic-web/roomMenu'); if (!Array.isArray(menu.data)) throw { category: 'invalid_response' };
  for (const campus of rows(menu.data)) {
    if (!matches(plan.preferences?.campus, 'id', campus)) continue;
    const kinds = rows(campus.kindList).map(x => id(x.kindId)).join(',');
    for (let page = 1; page <= maxCandidatePages; ++page) {
    const qs = new URLSearchParams({ sysKind: '1', resvDates: plan.date.replaceAll('-', ''), page: String(page), pageSize: '50',
      kindIds: kinds, campusId: id(campus.id), labId: '', devIds: '' });
    const data = await api('/ic-web/reserve?' + qs); if (!Array.isArray(data.data)) throw { category: 'invalid_response' };
    for (const room of rows(data.data)) {
      if (!matches(plan.preferences?.room, 'devId', { ...room, name: room.devName || room.roomName }) ||
          !matches(plan.preferences?.area, 'labId', { ...room, name: room.labName })) continue;
      const times = slot(room, rows(room.openTimes).map(x => ({ start: text(x.openStartTime, 5), end: text(x.openEndTime, 5), openLimit: x.openLimit })), rows(room.resvInfo));
      if (!times) continue;
      selected = room;
      return scope({ id: id(room.devId), target, name: text(room.devName || room.roomName), ...times, verified: true, owner_fingerprint: ownerFingerprint }, {
        campus: { id: id(campus.id), name: text(campus.name) }, area: { id: id(room.labId), name: text(room.labName) },
        room: { id: id(room.devId), name: text(room.devName || room.roomName) } });
    }
    if (data.data.length < 50) break;
    if (page === maxCandidatePages) hasMore = true;
    }
  }
  return null;
};
const candidateMatches = (a, b) => a && b && a.id === b.id && a.target === b.target && a.date === b.date &&
  a.start_time === b.start_time && a.end_time === b.end_time && a.owner_fingerprint === b.owner_fingerprint;
const receiptStatus = value => /取消|失败|未通过|不通过|拒绝|已结束|违约/.test(value) ? 'unknown' :
  /待审核|待审批|待确认/.test(value) ? 'awaiting_review' :
  /已预约|预约成功|已批准|审核通过|已确认|已通过|使用中|预约中|已生效|待生效|生效中|已签到|暂离中/.test(value) ? 'booked' : 'unknown';
// 当前官方 IC 前端使用位掩码；见 chunk-common 的状态表与个人预约 statusOption。
const icReceiptStatus = row => {
  if (/取消|失败|未通过|不通过|拒绝|已结束|违约/.test(text(row.statusName))) return 'unknown';
  if (row.resvStatus !== undefined && row.resvStatus !== null && row.resvStatus !== '') {
    const bits = Number(row.resvStatus);
    if (!Number.isSafeInteger(bits) || bits < 0 || bits > 32767) return 'unknown';
    if (bits & (16 | 128 | 512 | 4096) || bits & ~(1 | 2 | 4 | 32 | 64 | 256 | 1024 | 2048 | 8192)) return 'unknown';
    if (bits & (256 | 8192)) return 'awaiting_review';
    if (bits & (2 | 4 | 64 | 1024 | 2048)) return 'booked';
    return 'unknown';
  }
  return receiptStatus(text(row.statusName));
};
const reconcile = async candidate => {
  if (target === 'meeting') {
    const identity = await api('/web/appt/index/getUserInfo');
    if (await owner(identity.data?.code || identity.data?.xgh) !== candidate.owner_fingerprint) return { status: 'needs_login', message: '网页登录账号已变化，请切回原预约账号。' };
    // 官方页面分别读取待确认、待审核、待签到、已预约，不把待审核误作写入丢失。
    const entries = new Map();
    for (const group of ['dqr', 'dsh', 'dqd', 'yyy']) {
      const data = await api('/web/appt/yyxx/wdyy/1/50', { form: { wdyyzt: group } });
      if (!Array.isArray(data.data?.list)) throw { category: 'invalid_response' };
      for (const row of rows(data.data.list)) {
        if (!row.yyid) continue;
        const previous = entries.get(id(row.yyid));
        if (previous && (id(previous.yyzt) !== id(row.yyzt) || text(previous.yyztmc) !== text(row.yyztmc)))
          return { status: 'unknown', message: '本人预约状态正在变化，继续只读核对。' };
        entries.set(id(row.yyid), row);
      }
    }
    const matches = [...entries.values()].filter(row => id(row.zyid) === candidate.id && text(row.yyrqStr || row.yyrq, 10) === candidate.date &&
      text(row.yykssj, 5) === candidate.start_time && text(row.yyjssj, 5) === candidate.end_time);
    if (matches.length !== 1) return { status: 'unknown', message: '尚未读到唯一对应预约，继续核对，不重复提交。' };
    const row = matches[0]; if (!row.yyid) return { status: 'unknown', message: '尚未取得预约编号。' };
    return { status: receiptStatus(row.yyztmc || row.spztmc || ''),
      receipt: { id: id(row.yyid), status: text(row.yyztmc || row.spztmc), verified: true, date: candidate.date,
        start_time: candidate.start_time, end_time: candidate.end_time, name: text(row.zymc) }, message: '已从本人预约列表回读确认。' };
  }
  if (!icUser) { const user = await identity(); icUser = user.data; }
  if (!icUser || !['number', 'string'].includes(typeof icUser.accNo)) throw { category: 'invalid_response' };
  if (await owner(icUser.accNo) !== candidate.owner_fingerprint) return { status: 'needs_login', message: '网页登录账号已变化，请切回原预约账号。' };
  const qs = new URLSearchParams({ beginDate: candidate.date, endDate: candidate.date, needStatus: '8582', page: '1',
    pageNum: '50', orderKey: 'gmt_create', orderModel: 'desc' });
  const data = await api('/ic-web/reserve/resvInfo?' + qs); if (!Array.isArray(data.data)) throw { category: 'invalid_response' };
  const matches = rows(data.data).filter(row => id(row.appAccNo) === id(icUser.accNo) &&
    (id(row.devId) === candidate.id || rows(row.resvDevInfoList).some(dev => id(dev.devId) === candidate.id) || text(row.devName) === candidate.name) &&
    timestamp(row.startTime || row.resvBeginTime) === instant(candidate.start_time) &&
    timestamp(row.endTime || row.resvEndTime) === instant(candidate.end_time));
  if (matches.length !== 1 || !matches[0].resvId) return { status: 'unknown', message: '尚未读到唯一对应预约，继续核对，不重复提交。' };
  const row = matches[0];
  return { status: icReceiptStatus(row),
    receipt: { id: id(row.resvId), status: text(row.statusName || String(row.resvStatus || '')), verified: true,
      date: candidate.date, start_time: candidate.start_time, end_time: candidate.end_time, name: text(row.devName || row.roomName) },
    message: '已从本人预约列表回读确认。' };
};
try {
  if (request.action === 'reconcile') return result(await reconcile(request.candidate));
  if (request.action === 'find') {
    const candidate = await find();
    if (candidate && plan.mode === 'auto_book') {
      const details = plan.booking_details || {};
      if (target === 'meeting') {
        const internal = meetingUser?.internalUser === true || meetingUser?.internalUser === 1;
        if (!/^1[3-9]\d{9}$/.test(details.phone || '') || typeof details.topic !== 'string' || !details.topic.trim())
          return invalid('请补充有效联系电话和预约事由后自动预约。');
        if (!internal && rows(details.participants).length !== Number(selected.zschrs || 0))
          return invalid('请补齐会议室要求的参会人后自动预约。');
      } else {
        const config = await api('/ic-web/sysConfig/public');
        if (!Array.isArray(config.data)) return invalid('尚未核验官方预约配置。');
        const code = rows(config.data).find(row => row.sysKey === 'resvCode');
        if (!code || String(code.sysValue) !== '0') return invalid('官方预约要求验证码，请先在页面完成验证。');
        if (target === 'library_space') return invalid('研讨空间需要补齐成员和动态用途，请在官方页面预约或改为到位提醒。');
      }
    }
    return result({ status: candidate ? 'available' : 'monitoring', available: Boolean(candidate), has_more: hasMore,
      ...(identityVerified ? { auth_verified: true } : {}),
      ...(scanCursor !== undefined ? { scan_cursor: scanCursor, scanned_areas: scannedAreas, total_areas: totalAreas } : {}),
      ...(candidate ? { candidate } : {}), message: candidate ? '已核验具体位置和时间段。' :
        totalAreas > 1 ? `本轮检查了1/${totalAreas}个区域，已读区域暂无符合时段的空位；后续轮次继续检查其余区域。` :
        hasMore ? '本轮已达查询范围上限，仍有未读取的候选；已读范围暂未发现满足条件的空位。' : '指定时间范围内暂未发现满足条件的空位。' });
  }
  const input = request.candidate;
  if (!input || input.verified !== true || input.target !== target || input.date !== plan.date || input.start_time < plan.start_time ||
    input.end_time > plan.end_time) return invalid('预约候选超出授权范围。');
  // 在同一任务范围中再次读取可约性；候选发生变化时不擅自换位置或时间。
  const fresh = await find();
  if (fresh && fresh.owner_fingerprint !== input.owner_fingerprint) return result({ status: 'needs_login', needs_login: true,
    available: false, submitted: false, message: '网页登录账号已变化，请切回原预约账号。' });
  if (!candidateMatches(fresh, input)) return result({ status: 'monitoring', available: false, submitted: false,
    message: '原候选空位或时间段已变化，继续核验跟踪。' });
  const details = plan.booking_details || {};
  if (target === 'meeting') {
    const user = { data: meetingUser }; const internal = user.data?.internalUser === true || user.data?.internalUser === 1;
    const people = rows(details.participants); const need = Number(selected.zschrs || 0);
    if (!internal && people.length !== need) return invalid('参会人数与会议室要求不符，请补齐参会人信息。');
    if (!/^1[3-9]\d{9}$/.test(details.phone || '') || typeof details.topic !== 'string' || !details.topic.trim())
      return invalid('自动预约会议室需要有效联系电话和预约事由。');
    const members = []; const seen = new Set();
    for (const person of people) {
      if (!person.jaccount || seen.has(person.jaccount) || [user.data?.code, user.data?.xgh].includes(person.jaccount)) return invalid('参会人重复或包含本人。');
      const lookup = await api('/web/appt/main/userSelect/1/20', { form: { code: person.jaccount } });
      const entries = Array.isArray(lookup.data) ? lookup.data : rows(lookup.data?.list);
      const found = entries.filter(row => [row.code, row.xgh].includes(person.jaccount));
      if (found.length !== 1 || person.name && person.name !== found[0].userName) return invalid('参会人账号或姓名尚未核验。');
      members.push({ chrjaccount: person.jaccount, chrmc: found[0].userName }); seen.add(person.jaccount);
    }
    const uuid = await api('/web/appt/main/uuid', { form: {} });
    if (typeof uuid.data !== 'string' || !uuid.data) return invalid('未能取得预约编号。');
    const yysjList = [{ yykssj: input.start_time, yyjssj: input.end_time }];
    const check = await api('/web/appt/yyxx/checkYyxx', { json: { yyid: uuid.data, zyid: selected.zyid, yyrq: input.date, yysjList }, acceptFailure: true });
    if (![0, 200].includes(check.code)) return invalid(text(check.message) || '提交前时段校验未通过。');
    const fields = rows(selected.yyxxList).map((field, i) => ({ keyName: text(field.keyName), keyValue: i === 0 ? details.topic : text(field.keyValue) }));
    if (fields.some(field => !field.keyValue)) return invalid('会议室还有未填写的动态必填信息，请在官方页面补齐。');
    const payload = { yyid: uuid.data, zyid: selected.zyid, yyrq: input.date, yyrlxdh: details.phone, sfbjsy: '否', internalyy: internal ? 1 : 0,
      yysjList, yyxxList: fields.length ? fields : [{ keyName: '预约事由', keyValue: details.topic }], yyxxChrList: members };
    await api('/web/appt/yyxx/add', { json: payload, write: true });
  } else {
    const config = await api('/ic-web/sysConfig/public'); if (!Array.isArray(config.data)) return invalid('预约配置未能核验。');
    const settings = Object.fromEntries(rows(config.data).map(row => [row.sysKey, row.sysValue]));
    if (String(settings.resvCode) !== '0') return invalid('官方预约当前要求验证码，请在页面完成验证。');
    if (target === 'library_space') return invalid('研讨空间需要核验成员和动态用途，请在官方页面完成预约；空位继续自动跟踪。');
    if ((Number(settings.resvTheme) & 2) && !details.topic) return invalid('预约规则要求填写用途，请补充预约事由。');
    const payload = { sysKind: target === 'library_seat' ? 8 : 2, appAccNo: icUser.accNo, memberKind: 1, resvMember: [icUser.accNo],
      resvBeginTime: input.date + ' ' + input.start_time + ':00', resvEndTime: input.date + ' ' + input.end_time + ':00',
      testName: details.topic || '', captcha: '', resvProperty: 0, resvDev: [selected.devId], memo: '' };
    await api('/ic-web/reserve', { json: payload, write: true });
  }
  return result({ ...await reconcile(input), submitted: true });
} catch (error) {
  if (error?.category === 'rate_limited') {
    const seconds = Math.max(60, Math.min(3600, error.retry_after_seconds || 60));
    throttle.cooldownUntil = Date.now() + seconds * 1000;
    return limited(seconds);
  }
  if (writing) return result({ status: 'unknown', message: '写请求可能已送达，正在只读核对，不重复预约。' });
  if (error?.category === 'authentication') return result({ status: 'needs_login', needs_login: true, available: false,
    ...(request.action !== 'reconcile' ? { submitted: false } : {}), message: '请在右侧官方页面完成登录。' });
  if (error?.category === 'rejected' && request.action !== 'find') return invalid(error.message || '服务端未通过预约校验。');
  return result({ error: '设施查询或预约预检未完成。', category: controller.signal.aborted ? 'cancelled' : error?.category || 'network_error' });
} finally {
  clearTimeout(timer); reads.delete(request.transport_request_id); removeEventListener('pagehide', leave);
}
