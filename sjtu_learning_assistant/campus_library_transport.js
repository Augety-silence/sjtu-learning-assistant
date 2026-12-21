// 固定图书馆能力接口；不读控件、不派发点击，凭据只留在同源上下文。
const emit = value => JSON.stringify(value);
const bad = (message, category = 'invalid_params') => emit({status:'failed', verified:false, submitted:false, category, message});
if (location.origin !== 'https://libseat.sjtu.edu.cn') return bad('请先在学习助手完成图书馆登录。', 'authentication');
const action = request?.action;
if (!['bookings','availability','reserve','cancel','reconcile'].includes(action)) return bad('图书馆操作无效。');
const short = (x, limit = 200) => typeof x === 'string' ? x.slice(0, limit) : '';
const id = x => ['number','string'].includes(typeof x) ? String(x).slice(0,100) : '';
const rows = x => Array.isArray(x) ? x.filter(v => v && typeof v === 'object' && !Array.isArray(v)) : [];
const validDate = x => typeof x === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(x) &&
  !Number.isNaN(Date.parse(x+'T00:00:00Z')) && new Date(x+'T00:00:00Z').toISOString().slice(0,10) === x;
const validTime = x => typeof x === 'string' && /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(x);
for (const key of ['date','start_time','end_time','seat','area','booking_id','seat_id','area_id','revision','owner_fingerprint','booking_fingerprint','topic','cancellation_mode']) {
  if (request[key] !== undefined && (typeof request[key] !== 'string' || request[key].length > 200 || /[\u0000-\u001f]/.test(request[key]))) return bad('图书馆参数无效。');
}
if(request.cancellation_mode!==undefined && !['','cancel','end_early','delete'].includes(request.cancellation_mode))return bad('取消方式无效。');
if(request.cancellation_mode==='delete')request.cancellation_mode='cancel';
if(request.booking_fingerprint!==undefined && !/^[a-f0-9]{64}$/.test(request.booking_fingerprint))return bad('预约核验信息无效。');
if (request.date !== undefined && !validDate(request.date)) return bad('图书馆日期无效。');
if (['availability','reserve'].includes(action) && (!validDate(request.date) || !validTime(request.start_time) ||
    !validTime(request.end_time) || request.end_time <= request.start_time)) return bad('请提供完整日期和起止时间。');
if (['cancel','reconcile'].includes(action) && request.write_action !== 'reserve' && !/^\d{1,20}$/.test(request.booking_id || '')) return bad('预约编号无效。');
if (['reserve','cancel'].includes(action) && (!/^[a-f0-9]{32}$/.test(request.request_id || '') ||
    !/^[a-f0-9]{24}$/.test(request.revision || '') || !/^[a-f0-9]{64}$/.test(request.owner_fingerprint || ''))) return bad('请先读取目标的最新核验信息。');
const page = request.page ?? 1, limit = request.limit ?? 20;
if (!Number.isInteger(page) || page<1 || page>100 || !Number.isInteger(limit) || limit<1 || limit>50) return bad('分页无效。');
const throttle = globalThis.__sjtuFacilitiesThrottle || (globalThis.__sjtuFacilitiesThrottle = {nextAt:0,cooldownUntil:0});
if (throttle.cooldownUntil > Date.now()) return emit({status:'failed',verified:false,submitted:false,category:'rate_limited',retryable:true,
  retry_after_seconds:Math.ceil((throttle.cooldownUntil-Date.now())/1000),message:'官方服务正在冷却，稍后重试。'});
const requests = globalThis.__sjtuFacilitiesReads || (globalThis.__sjtuFacilitiesReads = new Map());
if (requests.size) return bad('校园业务正在处理其他请求。','conflict');
const controller = new AbortController();
requests.set(request.transport_request_id,controller);
const timeout = setTimeout(()=>controller.abort(),22000);
const leave = ()=>controller.abort();
addEventListener('pagehide',leave,{once:true});
let writing = false, token, user, owner, personalBookingCheck;
try { const stored=JSON.parse(sessionStorage.getItem('userInfo') || 'null');
  if(typeof stored?.token==='string' && stored.token.length<10000) token=stored.token;
} catch {}
const hash = async value => Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(value))),
  byte=>byte.toString(16).padStart(2,'0')).join('');
const safeUnknownReason = value => {
  if(typeof value!=='string' || value.length>2000 || /^\s*[\[{]|"[^"\n]{1,80}"\s*:/.test(value))return '';
  let clean=value.replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1\s*>/gi,' ')
    .replace(/<[^>]*>/g,' ').replace(/[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]/g,' ')
    // 仅在明确的“身份前缀＋的预约”边界删除身份，保留后续业务说明。
    .replace(/(?:学工号|学号|工号)\s*(?:为|是)?\s*[:：=]\s*(?:"[A-Za-z0-9_\-\u4e00-\u9fff·]{0,40}"|'[A-Za-z0-9_\-\u4e00-\u9fff·]{0,40}'|[A-Za-z0-9_-]{1,40}|[\u4e00-\u9fff·]{2,8}?)?\s*(?=的\s*预约(?:申请)?)/g,'')
    .replace(/\b(?:https?:\/\/|ftp:\/\/|file:\/\/|javascript:|data:|www\.)[^\s<>'"（）()，。；;]+/gi,'[已隐藏]')
    .replace(/[A-Z0-9.!#$%&'*+\/=?^_`{|}~-]+@[A-Z0-9.-]+\.[A-Z]{2,}/gi,'[已隐藏]')
    .replace(/\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}(?:\.[A-Za-z0-9_-]{5,})?\b/g,'[已隐藏]')
    .replace(/\bBearer\s+[^\s,，;；]+/gi,'[已隐藏]')
    .replace(/(?:学工号|学号|工号)\s*(?:为|是)?\s*[:：=]?\s*(?:"[A-Za-z0-9_-]{1,40}"|'[A-Za-z0-9_-]{1,40}'|[A-Za-z0-9_-]{1,40})(?![A-Za-z0-9_-])/g,'[已隐藏]')
    .replace(/(?:用户(?:名)?|预约人|姓名|账户(?:名)?)\s*(?:[:：=]|为|是)?\s*[\u4e00-\u9fff·]{2,8}?(?=[，,。；;\s]|已|尚|仍|当前|未|不能|不允许|预约|$)/g,'[已隐藏]')
    .replace(/(?:cookie|set-cookie|(?:access|refresh|id)[_-]?token|token|authorization|password|passwd|secret|api[_-]?key|session(?:id)?|ticket|signature|accno|logonname|jaccount|user[_-]?id|username|owner|real[_-]?name|email|邮箱|姓名|预约人|用户名|手机号|电话|身份证(?:号)?)\s*[:：=]\s*(?:"[^"\n]*"|'[^'\n]*'|\[[^\]]*\]|[^\s,，;；<>{}\[\]]+)/gi,'[已隐藏]')
    .replace(/\bsynthetic[-_][A-Za-z0-9_-]+\b/gi,'[已隐藏]')
    .replace(/[A-Za-z0-9_+=\/-]{20,}/g,'[已隐藏]')
    .replace(/\d{4,}/g,'[已隐藏]')
    .replace(/\[已隐藏\]/g,' ').replace(/\s+/g,' ').replace(/^[\s,，;；:.：…-]+|[\s,，;；:.：…-]+$/g,'');
  // 不把残留身份标签、或无法可靠分离的中文身份值当成业务规则。
  if(/(?:学工号|学号|工号)\s*(?:为|是)?\s*[:：=]/.test(clean))return '';
  if(/^(?:的\s*)?预约(?:申请)?[。.!！]?$/.test(clean))return '';
  if(!clean || !/[\u4e00-\u9fff]/.test(clean) && !/reservation|booking|seat|unavailable|invalid|denied|quota|limit|failed|error|credit|permission|not allowed|cannot|conflict|finish|sign.?out|reject/i.test(clean))return '';
  return clean.slice(0,150)+(clean.length>150?'…':'');
};
const rejectionMessage = value => {
  const message=typeof value==='string'?value.slice(0,2000):'';
  // Known reasons use fixed wording; other business text is bounded and
  // stripped of names, identifiers, credentials and raw response payloads.
  if(/信用分|诚信分|信用积分|信誉分|积分不足|违约次数|黑名单/.test(message))return '官网拒绝：当前信用或违约记录不符合预约要求。';
  if(/未完成.{0,12}预约|预约.{0,12}未完成|尚有.{0,12}未完成/.test(message))return '官网拒绝：当前仍有未完成的预约。';
  if(/未签退|尚未签退|未退座|未完成签退/.test(message))return '官网拒绝：存在尚未签退的预约。';
  if(/使用中|正在使用|仍在使用|生效中/.test(message))return '官网拒绝：当前仍有使用中的预约。';
  if(/未结束.{0,12}预约|预约.{0,12}未结束|尚有.{0,12}预约|尚未结束/.test(message))return '官网拒绝：当前仍有未结束的预约。';
  if(/当日|当天|每日|每天/.test(message) && /累计|累积|总时长|合计/.test(message) && /时长|时间|小时|分钟/.test(message))
    return '官网拒绝：本次预约不符合当日累计时长限制。';
  if(/每天只能|每日只能|每天最多|每日最多|一天只能|当日.{0,12}(只能|最多)|每日.{0,12}(次数|数量)|每天.{0,12}(次数|数量)/.test(message))
    return '官网拒绝：本次预约不符合每日预约次数或数量限制。';
  if(/时间间隔|预约间隔|间隔.{0,12}(分钟|小时)|预约.{0,12}间隔/.test(message))return '官网拒绝：与已有预约的时间间隔不符合规则。';
  if(/验证码|验证.{0,6}(错误|失败|无效|过期)|captcha/i.test(message))return '官网拒绝：验证码未通过或需要重新验证。';
  if(/加密|解密|密文|公钥|encrypt|decrypt/i.test(message))return '官网拒绝：预约加密参数未通过校验。';
  if(/参数.{0,6}(错误|无效|异常|不正确|缺失)|缺少.{0,8}参数|参数校验|invalid parameter/i.test(message))return '官网拒绝：预约请求参数未通过校验。';
  if(/用途|预约主题|使用主题|预约目的|testName|resvTheme/i.test(message))return '官网拒绝：预约用途不符合要求或尚未填写。';
  if(/已有.{0,12}预约|重复预约|同一时间|时间.{0,12}冲突|预约.{0,12}冲突/.test(message))return '官网拒绝：所选时间与已有预约冲突。';
  if(/预约次数|预约数量|预约上限|最多.{0,12}预约|已达.{0,12}上限/.test(message))return '官网拒绝：已达到预约次数或数量上限。';
  if(/最[短少].{0,12}(分钟|时间|时长)|预约.{0,12}时长|时间.{0,12}范围/.test(message))return '官网拒绝：所选时段不符合预约时长或时间范围规则。';
  if(/未开放|不开放|闭馆|不在.{0,12}开放|预约.{0,12}截止/.test(message))return '官网拒绝：所选时段当前未开放预约。';
  if(/权限|无权|身份|角色/.test(message))return '官网拒绝：当前身份或权限不符合预约规则。';
  const clean=safeUnknownReason(value);if(clean)return '官网拒绝：'+clean;
  return '官网明确拒绝本次请求，尚未获得可展示的具体业务原因。';
};
const api = async (path,{body,write=false,omitToken=false,requireZero=false}={}) => {
  const wait=Math.max(0,throttle.nextAt-Date.now());
  if(wait) await new Promise(resolve=>{const done=()=>{clearTimeout(delay);controller.signal.removeEventListener('abort',done);resolve()};
    const delay=setTimeout(done,wait);controller.signal.addEventListener('abort',done,{once:true})});
  if(controller.signal.aborted) throw {category:'cancelled'};
  throttle.nextAt=Date.now()+1000;
  const headers={Accept:'application/json',lan:'1'};
  if(token && !omitToken) headers.token=token;
  const options={method:body===undefined?'GET':'POST',credentials:'same-origin',redirect:'error',cache:'no-store',headers,signal:controller.signal};
  if(body!==undefined){headers['Content-Type']='application/json';options.body=JSON.stringify(body)}
  if(write) writing=true;
  const response=await fetch(path,options);
  if(response.status===429) throw {category:'rate_limited',retry_after_seconds:Math.max(60,Number(response.headers.get('Retry-After'))||60)};
  if([401,403].includes(response.status)) throw {category:'authentication'};
  if(!response.ok) throw {category:'network_error'};
  if(!response.headers.get('content-type')?.includes('json')) throw {category:'invalid_response'};
  const reader=response.body.getReader();let length=0;const chunks=[];
  try{while(true){const {done,value}=await reader.read();if(done)break;length+=value.byteLength;
    if(length>4000000){await reader.cancel();throw {category:'invalid_response'}}chunks.push(value)}}finally{reader.releaseLock()}
  const bytes=new Uint8Array(length);let offset=0;for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.length}
  let output;try{output=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes))}catch{throw {category:'invalid_response'}}
  if(!output || typeof output!=='object' || Array.isArray(output)) throw {category:'invalid_response'};
  const code=typeof output.code==='number' && Number.isSafeInteger(output.code)?output.code:
    typeof output.code==='string' && /^\d{1,6}$/.test(output.code)?Number(output.code):undefined;
  if(code===undefined)throw {category:'invalid_response'};
  const officialMessage=typeof output.message==='string' && output.message.trim()?output.message:
    typeof output.msg==='string' && output.msg.trim()?output.msg:'';
  const rejection={business_rejected:true,rejection_verified:write,request_write:write,
    official_code:code>=0 && code<=999999?code:undefined};
  if([300,302,401,403].includes(code)) throw {...rejection,category:'authentication',
    message:'官网拒绝：当前登录状态尚未通过核验。'};
  if(![0,200].includes(code) && (code===429 || /请求[过太]?于?频繁|操作[过太]?于?频繁|too many requests|rate.?limit/i.test(officialMessage)))
    throw {...rejection,category:'rate_limited',retry_after_seconds:60,
      message:'官网拒绝：请求频率受到限制，需等待冷却后重试。'};
  if(![0,200].includes(code)){
    const message=rejectionMessage(officialMessage);
    throw {...rejection,category:'rejected',reason_source:'official_response',
      reason_code:message.startsWith('官网拒绝：')?'official_business_reason':'official_reason_unavailable',message};
  }
  if(requireZero && code!==0)throw {category:'invalid_response'};
  return output;
};
const authenticate=async()=>{
  let value;try{value=await api('/ic-web/auth/userInfo')}catch(error){if(error?.category!=='authentication'||!token)throw error;value=await api('/ic-web/auth/userInfo',{omitToken:true})}
  if(!value.data || !id(value.data.accNo) || typeof value.data.logonName!=='string' || !value.data.logonName) throw {category:'authentication'};
  user=value.data;if(typeof user.token==='string' && user.token.length<10000)token=user.token;
  owner=await hash('library_seat:'+id(user.accNo)+':'+user.logonName);
};
const shanghai = x => {
  const number=typeof x==='number'?x:typeof x==='string'?Date.parse(x.replaceAll('/','-').replace(' ','T')+(/Z$|[+-]\d\d:\d\d$/.test(x)?'':'+08:00')):NaN;
  if(!Number.isFinite(number))throw {category:'invalid_response'};
  const time=new Date(number+8*3600000).toISOString();return {date:time.slice(0,10),time:time.slice(11,16),epoch:number};
};
// 当前官网公开 a59f 模块的状态位；2是待生效、128是已结束。
const statusLabels = [[256,'待审核'],[512,'审核未通过'],[1024,'审核通过'],[2048,'暂离中'],
  [16,'违约'],[64,'已签到'],[2,'待生效'],[4,'生效中'],[128,'已结束']];
const statusOf = code => {
  if(code&128)return 'ended';
  if(code&512 || code&16)return 'rejected';
  if(code&256)return 'awaiting_review';
  if(code&4)return 'active';
  if(code&1024)return 'approved';
  if(code&2)return 'scheduled';
  return 'unknown';
};
const booking = async raw => {
  const devices=rows(raw.resvDevInfoList);
  if(!['number','string'].includes(typeof raw.classKind))throw {category:'invalid_response'};
  if(raw.classKind!==8 && raw.classKind!=='8')return null;
  if(typeof raw.logonName!=='string')throw {category:'invalid_response'};
  if(raw.logonName!==user.logonName)return null;
  if(devices.length!==1 || !id(raw.resvId) || !id(raw.uuid))throw {category:'invalid_response'};
  const device=devices[0], start=shanghai(raw.resvBeginTime), end=shanghai(raw.resvEndTime);
  if(start.date!==end.date || !short(device.devName))throw {category:'invalid_response'};
  const mine=raw.logonName===user.logonName;
  const ended=Boolean(Number(raw.resvStatus)&128);
  // 官网普通列表的提前结束判据；不调用特殊列表的 endReserve。
  const allowEndEarly=[undefined,null,false,0,'0','false'].includes(globalThis.g?.isCloseEndEarly);
  const endable=mine && id(raw.appAccNo)===id(user.accNo) && raw.endEarly===true && allowEndEarly && !ended;
  const cancellable=mine && Number.isInteger(Number(raw.resvStatus)) && !(Number(raw.resvStatus)&4) && !ended;
  let actualEnd;
  if(raw.resvEndRealTime!==undefined && raw.resvEndRealTime!==null && raw.resvEndRealTime!=='' && raw.resvEndRealTime!==0)
    actualEnd=shanghai(raw.resvEndRealTime);
  const value={booking_id:id(raw.resvId),date:start.date,start_time:start.time,end_time:end.time,seat:short(device.devName),
    seat_id:id(device.devId),area:short(device.roomName),area_id:id(device.roomId),status:statusLabels.filter(([bit])=>Number(raw.resvStatus)&bit).map(([,label])=>label).join('，'),status_code:Number(raw.resvStatus),
    booking_status:statusLabels.filter(([bit])=>Number(raw.resvStatus)&bit).map(([,label])=>label).join('，'),business_status:statusOf(Number(raw.resvStatus)),
    cancellable,endable,ended,cancellation_mode:endable?'end_early':cancellable?'cancel':'',
    ...(actualEnd?{actual_end_date:actualEnd.date,actual_end_time:actualEnd.time}:{}),owner_fingerprint:owner,
    booking_fingerprint:await hash(JSON.stringify([owner,id(raw.uuid),id(raw.resvId)]))};
  value.revision=(await hash(JSON.stringify([owner,id(raw.uuid),id(raw.resvId),raw.resvStatus,start.epoch,end.epoch,id(device.devId),raw.logonName,endable,cancellable,actualEnd?.epoch]))).slice(0,24);
  return {value,raw};
};
const today=()=>new Date(Date.now()+8*3600000).toISOString().slice(0,10);
const bookings=async(target,collectAll=false)=>{
  const begin=request.date || today(), end=request.date || new Date(Date.parse(begin+'T00:00:00Z')+30*86400000).toISOString().slice(0,10);
  let current=target||collectAll?1:page, pageSize=target||collectAll?50:limit, total=0, scanned=0, complete=false;const all=[];let found;
  // 指定编号最多读取10页；不能从截断范围推断不存在。
  for(let round=0;round<(target||collectAll?10:1);round++){
    const qs=new URLSearchParams({beginDate:begin,endDate:end,needStatus:'0',page:String(current),pageNum:String(pageSize),orderKey:'gmt_create',orderModel:'desc'});
    const response=await api('/ic-web/reserve/resvInfo?'+qs);
    if(!Array.isArray(response.data) || !Number.isInteger(Number(response.count)) || Number(response.count)<0)throw {category:'invalid_response'};
    if(rows(response.data).length!==response.data.length)throw {category:'invalid_response'};
    total=Number(response.count);scanned+=response.data.length;
    for(const raw of rows(response.data)){const parsed=await booking(raw);if(parsed){all.push(parsed.value);if(parsed.value.booking_id===target)found=parsed}}
    complete=Boolean(current*pageSize>=total && (target || collectAll || page===1));if(found || current*pageSize>=total)break;current++;
  }
  const selected=target?all.filter(row=>row.booking_id===target):all;
  return {status:'ready',verified:true,auth_verified:true,items:selected,page:target||collectAll?1:page,limit:pageSize,total,
    has_more:current*pageSize<total,complete_verified:complete,absence_verified:Boolean(target && !found && complete),
    coverage:{begin_date:begin,end_date:end,status_mask:0,account_verified:true,scanned_rows:scanned,first_page:target||collectAll?1:page,last_page:current},found};
};
const areaMenu=async()=>{
  const value=await api('/ic-web/seatMenu');if(!Array.isArray(value.data))throw {category:'invalid_response'};
  const areas=[];
  for(const campus of rows(value.data))for(const floor of rows(campus.children))for(const area of rows(floor.children))
    if(id(area.id) && short(area.name))areas.push({area_id:id(area.id),area:short(area.name),campus:short(campus.name),floor:short(floor.name)});
  if(!areas.length)throw {category:'invalid_response'};return areas;
};
const areaKey=value=>typeof value==='string'?value.normalize('NFKC').toUpperCase().replace(/[\s\-_·]/g,''):'';
const areaAlias=value=>areaKey(value).replace(/\([A-Z]{1,3}\)$/,'');
const resolveArea=areas=>{
  let selected=request.area_id?areas.filter(row=>row.area_id===request.area_id):areas;
  let matchedBy=request.area_id?'area_id':'default';
  if(request.area){
    const exact=selected.filter(row=>row.area===request.area || row.area_id===request.area);
    selected=exact.length?exact:selected.filter(row=>areaKey(row.area)===areaKey(request.area) || areaAlias(row.area)===areaAlias(request.area));
    matchedBy=exact.length?'exact':'normalized_alias';
  }else if(!request.area_id)selected=selected.slice(0,1);
  return {selected,matchedBy};
};
const personalBookings=async()=>{
  const result=await bookings(undefined,true);
  const complete=result.status==='ready' && result.verified===true && result.auth_verified===true && result.complete_verified===true && result.has_more===false;
  const overlapping=complete?result.items.filter(row=>row.date===request.date && row.start_time<request.end_time && row.end_time>request.start_time &&
    row.ended!==true && ['approved','active','scheduled','awaiting_review'].includes(row.business_status)):[];
  return {source:'application_precheck',records_verified:complete,official_rule_verified:false,decision:'informational',
    state:complete?overlapping.length?'overlap_detected':'no_overlap_observed':'incomplete',
    overlapping_bookings:overlapping.map(row=>({booking_id:row.booking_id,date:row.date,start_time:row.start_time,end_time:row.end_time,
      seat:row.seat,area:row.area,business_status:row.business_status})),
    message:complete?overlapping.length?'本人已有预约与所选时段重叠；这是记录比对结果，尚未核实官网是否禁止同时间预约。':'完整本人列表未发现所选时段的有效预约重叠。':'本人预约列表未完整核验，不能判断是否重叠。'};
};
const availability=async()=>{
  const areas=await areaMenu(),{selected,matchedBy}=resolveArea(areas);
  if(selected.length!==1)return {status:'failed',verified:false,submitted:false,category:'invalid_params',message:'请使用区域菜单中的准确区域。',areas};
  const area=selected[0],targeted=Boolean(request.seat || request.seat_id),pageSize=targeted?50:limit;
  let current=targeted?1:page,total=0,complete=false,hasMore=false;const records=[];
  for(let round=0;round<(targeted?10:1);round++){
    const qs=new URLSearchParams({sysKind:'8',resvDates:request.date.replaceAll('-',''),roomIds:area.area_id,page:String(current),pageSize:String(pageSize)});
    const response=await api('/ic-web/reserve?'+qs);
    if(!Array.isArray(response.data) || rows(response.data).length!==response.data.length)throw {category:'invalid_response'};
    const counted=Number(response.count);if(response.count!==undefined && (!Number.isInteger(counted)||counted<0))throw {category:'invalid_response'};
    total=response.count===undefined?Math.max(total,(current-1)*pageSize+response.data.length):counted;
    records.push(...response.data);
    hasMore=response.count===undefined?response.data.length>=pageSize:current*pageSize<total;
    complete=!hasMore && (targeted || page===1);
    if(!hasMore || request.seat_id && records.some(row=>id(row.devId)===request.seat_id && (!request.seat || short(row.devName)===request.seat)))break;
    current++;
  }
  const begin=Date.parse(request.date+'T'+request.start_time+':00+08:00'),end=Date.parse(request.date+'T'+request.end_time+':00+08:00'),duration=(end-begin)/60000;
  const items=[];
  for(const raw of records){
    if(!id(raw.devId) || !short(raw.devName) || request.seat && short(raw.devName)!==request.seat || request.seat_id && id(raw.devId)!==request.seat_id)continue;
    const scalar=x=>x===null || ['number','boolean','string'].includes(typeof x)?typeof x==='string'?short(x):x:null;
    const minutes=x=>['number','string'].includes(typeof x) && x!=='' && Number.isFinite(Number(x)) && Number(x)>=0?Number(x):null;
    const reasons=[],windows=rows(raw.openTimes);
    const rule=raw.resvRule;let available=Boolean(rule && typeof rule==='object' && !raw.onlyView);
    if(!rule || typeof rule!=='object')reasons.push('官网未返回可核验的预约规则');
    if(raw.onlyView)reasons.push('官网 onlyView 字段当前限制预约');
    if(rule && typeof rule==='object'){
      const minimum=Number(rule.minResvTime || 0),maximum=Number(rule.maxResvTime);
      if(!Number.isFinite(minimum))reasons.push('官网最短预约时长无法核验');
      else if(duration<minimum)reasons.push('所选时长低于官网最短预约时长');
      if(maximum && duration>maximum)reasons.push('所选时长超过官网最长预约时长');
    }
    available=available && duration>=Number(rule?.minResvTime || 0) && (!Number(rule?.maxResvTime) || duration<=Number(rule?.maxResvTime));
    const open=windows.some(t=>validTime(short(t.openStartTime).slice(0,5)) && validTime(short(t.openEndTime).slice(0,5)) &&
      t.openLimit!==2 && t.openLimit!=='2' && short(t.openStartTime).slice(0,5)<=request.start_time && short(t.openEndTime).slice(0,5)>=request.end_time);
    if(!open)reasons.push(!windows.length?'官网未返回开放时段':'所选时间不在已核验的可预约开放时段内');
    available=available && open;
    for(const busy of rows(raw.resvInfo)){let a,b;try{a=shanghai(busy.startTime).epoch;b=shanghai(busy.endTime).epoch}catch{available=false;reasons.push('官网占用时段无法核验');break}
      if(a<end && b>begin){available=false;reasons.push('所选时间与已有占用冲突')}}
    const value={date:request.date,start_time:request.start_time,end_time:request.end_time,seat:short(raw.devName),seat_id:id(raw.devId),
      area:area.area,area_id:area.area_id,rule_id:id(rule?.ruleId),
      rule_limit:rule?.limit!==undefined && Number.isInteger(Number(rule.limit))?Number(rule.limit):null,
      available:available===true,owner_fingerprint:owner,
      availability_reasons:[...new Set(reasons)],min_reservation_minutes:minutes(rule?.minResvTime),max_reservation_minutes:minutes(rule?.maxResvTime),
      only_view:scalar(raw.onlyView),open_windows:windows.slice(0,50).map(t=>({start_time:scalar(t.openStartTime),end_time:scalar(t.openEndTime),open_limit:scalar(t.openLimit)}))};
    const windowsIdentity=windows.map(t=>[short(t.openStartTime).slice(0,5),short(t.openEndTime).slice(0,5),t.openLimit===2 || t.openLimit==='2'])
      .sort((a,b)=>JSON.stringify(a).localeCompare(JSON.stringify(b)));
    // Bind the exact slot and effective rules, rather than incidental response
    // order or unrelated reservations outside this requested slot.
    value.revision=(await hash(JSON.stringify([owner,request.date,request.start_time,request.end_time,id(raw.devId),area.area_id,
      value.available,Boolean(raw.onlyView),value.rule_id,value.rule_limit,value.min_reservation_minutes,value.max_reservation_minutes,windowsIdentity]))).slice(0,24);
    items.push(value);
  }
  const areaSpecified=Boolean(request.area || request.area_id);
  return {status:'ready',verified:true,auth_verified:true,items,areas,area:area.area,area_id:area.area_id,
    area_resolution:{requested:request.area || '',area:area.area,area_id:area.area_id,source:'official_menu',verified:true,matched_by:matchedBy},
    page:targeted?1:page,limit:pageSize,total,
    has_more:!areaSpecified || hasMore,complete_verified:areaSpecified && complete,
    coverage:{date:request.date,area_id:area.area_id,account_verified:true,scanned_areas:1,total_areas:areas.length,
      first_page:targeted?1:page,last_page:current}};
};
// 自实现标准 RSA PKCS#1 v1.5 公钥加密；不依赖官网框架或复制其打包模块。
const rsaEncrypt=(pem,message)=>{
  if(typeof pem!=='string'||pem.length>10000)throw {category:'invalid_response'};
  const data=Uint8Array.from(atob(pem.replace(/-----[^-]+-----|\s/g,'')),c=>c.charCodeAt(0));
  const der=(bytes,offset=0)=>{const tag=bytes[offset++];let length=bytes[offset++];if(length&128){const n=length&127;length=0;for(let i=0;i<n;i++)length=length*256+bytes[offset++]}
    if(!Number.isSafeInteger(length)||offset+length>bytes.length)throw {category:'invalid_response'};return {tag,bytes:bytes.slice(offset,offset+length),end:offset+length}};
  let seq=der(data);if(seq.tag!==48)throw {category:'invalid_response'};
  let first=der(seq.bytes);if(first.tag===48){const bits=der(seq.bytes,first.end);if(bits.tag!==3||bits.bytes[0]!==0)throw {category:'invalid_response'};seq=der(bits.bytes.slice(1));first=der(seq.bytes)}
  const second=der(seq.bytes,first.end);if(first.tag!==2||second.tag!==2)throw {category:'invalid_response'};
  const number=bytes=>BigInt('0x'+Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join(''));
  const modulus=first.bytes[0]===0?first.bytes.slice(1):first.bytes,n=number(modulus),e=number(second.bytes),k=modulus.length,msg=new TextEncoder().encode(message);
  if(k<128||k>1024||msg.length>k-11||e<3n||e>0xffffffffn)throw {category:'invalid_response'};
  const block=new Uint8Array(k);block[1]=2;const length=k-msg.length-3;
  for(let i=0;i<length;i++){let byte=0;while(byte===0)byte=crypto.getRandomValues(new Uint8Array(1))[0];block[i+2]=byte}
  block.set(msg,k-msg.length);let base=number(block),power=e,value=1n;while(power){if(power&1n)value=value*base%n;base=base*base%n;power>>=1n}
  const hex=value.toString(16).padStart(k*2,'0'),result=new Uint8Array(k);for(let i=0;i<k;i++)result[i]=parseInt(hex.slice(i*2,i*2+2),16);
  return btoa(Array.from(result,b=>String.fromCharCode(b)).join(''));
};
const encryptDevice=async(device,key)=>{
  const encoder=new TextEncoder(),bytes=encoder.encode(device),padded=new Uint8Array(Math.ceil(bytes.length/16)*16);padded.set(bytes);
  const imported=await crypto.subtle.importKey('raw',encoder.encode(key),'AES-CBC',false,['encrypt']);
  // WebCrypto增加PKCS#7末块；移除该末块得到官网ZeroPadding的CBC密文。
  const encrypted=new Uint8Array(await crypto.subtle.encrypt({name:'AES-CBC',iv:encoder.encode('ABCDEF1234123412')},imported,padded));
  return Array.from(encrypted.slice(0,-16),b=>b.toString(16).padStart(2,'0')).join('').toUpperCase();
};
const reconcile=async(kind,expectedUuid,expectedMode)=>{
  const result=await bookings(kind==='cancel'?request.booking_id:undefined,kind==='reserve');
  if(kind==='cancel'){
    const gone=result.absence_verified===true;
    const entry=result.found;
    // 稳定的匿名指纹包含本人账户、官网UUID及resvId；状态改变或应用重启后仍可核实原记录。
    const same=entry && result.items.length===1 && id(entry.raw.resvId)===request.booking_id && request.booking_fingerprint &&
      entry.value.booking_fingerprint===request.booking_fingerprint && (!expectedUuid || id(entry.raw.uuid)===expectedUuid) &&
      ['date','start_time','end_time','seat','seat_id','area_id'].every(key=>request[key]===undefined || entry.value[key]===request[key]);
    const ended=Boolean(same && entry.value.ended===true && entry.value.actual_end_date && entry.value.actual_end_time);
    const mode=expectedMode || request.cancellation_mode || (ended?'end_early':'cancel');
    const verified=ended || gone && mode!=='end_early';
    return {...result,...(same?entry.value:{}),status:verified?'verified':'unknown',verified,cancelled:verified,ended,booking_id:request.booking_id,
      // delete 后官网不再返回原行；保留预检绑定、宿主持久化的完整原目标，
      // 使后续短句只读核验仍指向同一预约，不能从模型文字推测目标。
      ...(verified && gone && mode==='cancel' && request.booking_fingerprint?{
        booking_fingerprint:request.booking_fingerprint,
        seat_id:request.seat_id,area_id:request.area_id,area:request.area}:{}),
      cancellation_mode:mode,
      date:request.date,start_time:request.start_time,end_time:request.end_time,seat:request.seat,revision:request.revision,
      message:ended?'已从本人预约记录核实原预约已结束及实际结束时间。':gone && mode!=='end_early'?'已从完整本人预约查询确认原记录不存在；指纹来自原请求。':'尚未确认原记录已取消或结束，保持原目标只读核对。',found:undefined};
  }
  const sameTarget=result.items.filter(row=>row.date===request.date&&row.start_time===request.start_time&&row.end_time===request.end_time&&row.seat===request.seat &&
    (!request.seat_id || row.seat_id===request.seat_id) && (!request.area_id || row.area_id===request.area_id));
  // 同时段重订会保留已结束历史；有当前记录时只在未结束记录中判定唯一性。
  // 未知的未结束记录仍参与歧义判断，完整历史继续随items返回。
  const current=sameTarget.filter(row=>row.ended!==true);
  const matched=current.length?current:sameTarget;
  const verified=result.complete_verified===true && matched.length===1 && matched[0].business_status!=='unknown';
  const good=verified && ['approved','active','scheduled'].includes(matched[0].business_status);
  const messages={approved:'已从本人预约列表核实审核通过，预约时段尚未开始不表示已生效。',active:'已从本人预约列表核实预约生效中。',
    scheduled:'已从本人预约列表核实创建成功、待生效，不能称审核通过或已生效。',awaiting_review:'已核实预约仍待审核，尚未确认生效，不重复提交。',
    rejected:'已核实预约审核未通过或存在违约，不能称预约成功。',ended:'已核实对应预约已结束，不能称本次预约成功。'};
  return {...result,...(verified?matched[0]:{}),status:verified?'verified':'unknown',verified,reserved:good,
    // 未知写恢复只在完整本人范围中读到唯一同目标待审核记录时确认已提交。
    ...(verified && matched[0].business_status==='awaiting_review'?{submitted:true}:{}),
    date:request.date,start_time:request.start_time,end_time:request.end_time,seat:request.seat,
    message:verified?messages[matched[0].business_status]:'尚未回读唯一有效预约，不重复提交。',found:undefined};
};
try{
  await authenticate();
  if(request.owner_fingerprint && request.owner_fingerprint!==owner)return bad('网页登录账号已变化，请重新核验原账户。','authentication');
  if(action==='bookings'){const result=await bookings(request.booking_id);delete result.found;return emit(result)}
  if(action==='availability'){
    const result=await availability();
    if(result.status==='ready'){
      try{result.personal_booking_check=await personalBookings()}catch(error){result.personal_booking_check={source:'application_precheck',records_verified:false,
        official_rule_verified:false,decision:'informational',state:'unavailable',message:'本人预约记录读取未完成，不能判断是否重叠。'}}
    }
    return emit(result);
  }
  if(action==='reconcile')return emit(await reconcile(request.write_action));
  if(action==='cancel'){
    const before=await bookings(request.booking_id),entry=before.found;
    if(!entry || before.items.length!==1 || (!entry.value.cancellable && !entry.value.endable) || entry.value.revision!==request.revision ||
      entry.value.booking_fingerprint!==request.booking_fingerprint ||
      request.cancellation_mode && request.cancellation_mode!==entry.value.cancellation_mode ||
      ['date','start_time','end_time','seat'].some(key=>entry.value[key]!==request[key]) ||
      ['seat_id','area_id','area'].some(key=>request[key]!==undefined && entry.value[key]!==request[key]))return bad('预约已变化或当前不可取消，请重新查询。','conflict');
    const mode=entry.value.cancellation_mode;
    await api(mode==='end_early'?'/ic-web/reserve/endAhaed':'/ic-web/reserve/delete',{body:{uuid:entry.raw.uuid},write:true,requireZero:true});
    return emit({...await reconcile('cancel',id(entry.raw.uuid),mode),submitted:true});
  }
  const before=await availability(),matches=before.items?.filter(row=>row.seat===request.seat&&row.seat_id===request.seat_id&&row.area_id===request.area_id&&row.available===true);
  if(matches?.length!==1||matches[0].revision!==request.revision)return bad('座位可约状态已改变，请重新查询。','conflict');
  personalBookingCheck=await personalBookings();
  if(personalBookingCheck.records_verified!==true)return emit({status:'failed',verified:false,submitted:false,reserved:false,complete_verified:false,category:'verification',
    reason_source:'application_precheck',reason_code:'personal_booking_check_incomplete',personal_booking_check:personalBookingCheck,
    message:'本人预约记录尚未完整核验，本次未提交预约。'});
  if(!matches[0].rule_id)return bad('官方座位规则编号尚未核验。','needs_input');
  const tips=new URLSearchParams({devId:request.seat_id,classKind:'8',resvRuleId:matches[0].rule_id,
    chooseBeginTime:request.date+' '+request.start_time+':00',isConsole:'false'});
  await api('/ic-web/device/tips?'+tips);
  const config=await api('/ic-web/sysConfig/public');if(!Array.isArray(config.data))throw {category:'invalid_response'};
  const settings=Object.fromEntries(rows(config.data).map(row=>[row.sysKey,row.sysValue]));
  if(String(settings.resvCode)!=='0')return bad('官网当前要求验证码，请先完成官方验证。','needs_input');
  if((Number(settings.resvthememust)&8) && !(Number(matches[0].rule_limit)&1024) && !request.topic)
    return bad('官方规则要求预约用途，请补充用途。','needs_input');
  const pub=await api('/ic-web/login/publicKey');const publicKey=pub.data?.publicKey;
  const alphabet='ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789';let key='';
  for(const byte of crypto.getRandomValues(new Uint8Array(16)))key+=alphabet[byte%alphabet.length];
  const encryptVlaue=rsaEncrypt(publicKey,key),resvDevEncrypts=[await encryptDevice(request.seat_id,key)];
  const payload={sysKind:8,appAccNo:user.accNo,memberKind:1,resvMember:[user.accNo],resvBeginTime:request.date+' '+request.start_time+':00',
    resvEndTime:request.date+' '+request.end_time+':00',testName:request.topic || '',captcha:'',resvProperty:0,resvDev:[0],memo:'',encryptVlaue,resvDevEncrypts};
  await api('/ic-web/reserve/seat',{body:payload,write:true});
  return emit({...await reconcile('reserve'),submitted:true,personal_booking_check:personalBookingCheck});
}catch(error){
  if(error?.category==='rate_limited')throttle.cooldownUntil=Date.now()+Math.max(60,Math.min(3600,error.retry_after_seconds || 60))*1000;
  const businessRejected=error?.business_rejected===true;
  const rejected=businessRejected && error?.rejection_verified===true && error?.request_write===true;
  return emit({status:writing&&!rejected?'unknown':'failed',verified:false,...(!writing?{submitted:false}:rejected?{submitted:true}:{}),
    category:error?.category || (controller.signal.aborted?'cancelled':'network_error'),retryable:!writing&&['rate_limited','network_error'].includes(error?.category),
    ...(error?.category==='rate_limited'?{retry_after_seconds:Math.max(60,Math.min(3600,error.retry_after_seconds || 60))}:{}),
    ...(businessRejected?{rejection_verified:rejected,official_code:error.official_code}:{}),
    ...(error?.reason_code?{reason_code:error.reason_code,reason_source:error.reason_source}:{}),
    ...(personalBookingCheck?{personal_booking_check:personalBookingCheck}:{}),
    message:businessRejected?(writing&&!rejected?'写请求已发出，回读失败：'+error.message+'请保持原目标只读核对，不重复提交。':error.message):
      writing?'写请求可能已送达，请保持原目标只读核对，不重复提交。':'图书馆能力请求未完成，请检查登录或参数。'});
}finally{clearTimeout(timeout);requests.delete(request.transport_request_id);removeEventListener('pagehide',leave)}
