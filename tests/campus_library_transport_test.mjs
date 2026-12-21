import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { webcrypto, generateKeyPairSync, privateDecrypt, constants, createDecipheriv } from 'node:crypto';
if(!globalThis.crypto)Object.defineProperty(globalThis,'crypto',{value:webcrypto});
const nativeTimeout=globalThis.setTimeout;
globalThis.setTimeout=(fn,ms,...args)=>nativeTimeout(fn,ms<=2000?0:ms,...args);
const source=readFileSync(new URL('../sjtu_learning_assistant/campus_library_transport.js',import.meta.url),'utf8');
const AsyncFunction=Object.getPrototypeOf(async function(){}).constructor;
const run=new AsyncFunction('request','location','fetch','sessionStorage','addEventListener','removeEventListener',source);
const storage={getItem:key=>key==='userInfo'?JSON.stringify({token:'synthetic-token'}):null};
const date='2026-12-25',epoch=t=>Date.parse(date+'T'+t+':00+08:00');
const base={classKind:8,resvId:1234567,uuid:'synthetic-private-uuid',logonName:'synthetic-owner',resvStatus:2,statusName:'审核通过',
  resvBeginTime:epoch('08:00'),resvEndTime:epoch('09:00'),resvDevInfoList:[{devId:100,devName:'SYN-01',roomId:35,roomName:'合成东区'}]};
const seatBase={devId:100,devName:'SYN-01',onlyView:false,resvRule:{ruleId:9,minResvTime:60,maxResvTime:180},
  openTimes:[{openStartTime:'08:00',openEndTime:'22:00',openLimit:1}],resvInfo:[]};
let records=[structuredClone(base)],seatRecord=structuredClone(seatBase),countOverride,writeLost=false,writeLostAfterCreation=false,writeCount=0,calls=[],caps='0',owner='synthetic-owner',statusCode=1026;
let availabilityPages,bookingPages,rejectMessage,rejectMsg,rejectCode,responseCode,themeSettings={},rejectBookingAfterWrite=false,prewriteRejection,menuOverride,retainExistingAfterWrite=false;
let endNoChange=false,endLostAfterWrite=false,endChangedUuid=false,endResponseCode=0;
let deleteLostAfterWrite=false;
const keys=generateKeyPairSync('rsa',{modulusLength:2048,publicKeyEncoding:{type:'spki',format:'pem'},privateKeyEncoding:{type:'pkcs8',format:'pem'}});
const response=data=>new Response(JSON.stringify(data),{headers:{'Content-Type':'application/json'}});
const fetch=async(path,options)=>{
  calls.push({path,options});
  assert.equal(options.credentials,'same-origin');assert.equal(options.redirect,'error');
  if(prewriteRejection && path.startsWith(prewriteRejection.path))return response({code:prewriteRejection.code??77,message:prewriteRejection.message});
  if(path==='/ic-web/auth/userInfo')return response({code:0,data:{accNo:42,logonName:owner,token:'synthetic-token'}});
  if(path.startsWith('/ic-web/reserve/resvInfo?')){
    if(rejectBookingAfterWrite && writeCount>0)return response({code:77,message:'synthetic-private-owner 查询权限不足'});
    const qs=new URL('https://libseat.sjtu.edu.cn'+path).searchParams;
    assert.equal(qs.get('needStatus'),'0');
    const entry=bookingPages?.[Number(qs.get('page'))];
    return response({code:responseCode??0,data:entry?.data??records,count:entry?.count??countOverride ?? records.length});
  }
  if(path==='/ic-web/seatMenu')return response({code:0,data:menuOverride??[{id:3,name:'合成主馆',children:[{id:8,name:'二楼',children:[
    {id:35,name:'合成东区'},{id:36,name:'合成西区'}]}]}]});
  if(path.startsWith('/ic-web/reserve?')){
    const qs=new URL('https://libseat.sjtu.edu.cn'+path).searchParams;
    const entry=availabilityPages?.[Number(qs.get('page'))];
    return response({code:responseCode??0,count:entry?.count??1,data:entry?.data??[seatRecord]});
  }
  if(path.startsWith('/ic-web/device/tips?')){
    const qs=new URL('https://libseat.sjtu.edu.cn'+path).searchParams;assert.equal(qs.get('devId'),'100');assert.equal(qs.get('resvRuleId'),'9');
    assert.equal(qs.get('chooseBeginTime'),date+' 08:00:00');return response({code:0,data:{}});
  }
  if(path==='/ic-web/sysConfig/public')return response({code:0,data:[{sysKey:'resvCode',sysValue:caps},
    ...Object.entries(themeSettings).map(([sysKey,sysValue])=>({sysKey,sysValue}))]});
  if(path==='/ic-web/login/publicKey')return response({code:0,data:{publicKey:keys.publicKey}});
  if(path==='/ic-web/reserve/delete'){
    const body=JSON.parse(options.body);assert.deepEqual(body,{uuid:'synthetic-private-uuid'});assert.equal(options.method,'POST');
    writeCount++;if(writeLost)throw Error('response lost');records=[];
    if(deleteLostAfterWrite)throw Error('response lost after server deleted reservation');
    return response({code:0,data:{}});
  }
  if(path==='/ic-web/reserve/endAhaed'){
    const body=JSON.parse(options.body);assert.deepEqual(body,{uuid:'synthetic-private-uuid'});assert.equal(options.method,'POST');
    writeCount++;if(writeLost)throw Error('response lost');
    if(rejectMessage!==undefined || rejectMsg!==undefined)return response({code:rejectCode??77,message:rejectMessage,msg:rejectMsg});
    if(!endNoChange)records=[{...structuredClone(records[0]),resvStatus:4|64|128,resvEndRealTime:epoch('08:15'),
      ...(endChangedUuid?{uuid:'synthetic-different-uuid'}:{})}];
    if(endLostAfterWrite)throw Error('response lost after server ended reservation');
    return response({code:endResponseCode,data:{}});
  }
  if(path==='/ic-web/reserve/seat' && options.method==='POST'){
    const body=JSON.parse(options.body);assert.deepEqual(body.resvDev,[0]);assert.equal(body.appAccNo,42);assert.deepEqual(body.resvMember,[42]);
    assert.equal(options.headers.token,'synthetic-token');assert.equal(body.resvBeginTime,date+' 08:00:00');assert.equal(body.resvEndTime,date+' 09:00:00');
    const padded=privateDecrypt({key:keys.privateKey,padding:constants.RSA_NO_PADDING},Buffer.from(body.encryptVlaue,'base64'));
    assert.equal(padded[0],0);assert.equal(padded[1],2);const separator=padded.indexOf(0,2);assert.ok(separator>=10);
    const key=padded.subarray(separator+1);assert.equal(key.length,16);assert.match(key.toString(),/^[A-Za-z0-9]{16}$/);
    const decipher=createDecipheriv('aes-128-cbc',key,Buffer.from('ABCDEF1234123412'));decipher.setAutoPadding(false);
    const plain=Buffer.concat([decipher.update(Buffer.from(body.resvDevEncrypts[0],'hex')),decipher.final()]);
    assert.equal(plain.subarray(0,3).toString(),'100');assert.ok(plain.subarray(3).every(byte=>byte===0));
    writeCount++;if(writeLost)throw Error('response lost');
    if(rejectMessage!==undefined || rejectMsg!==undefined)return response({code:rejectCode??77,message:rejectMessage,msg:rejectMsg});
    records=[...(retainExistingAfterWrite?records:[]),{...structuredClone(base),resvStatus:statusCode}];
    if(writeLostAfterCreation)throw Error('response lost after server created reservation');
    return response({code:0,data:{}});
  }
  assert.fail('Unexpected path '+path);
};
const execute=async request=>JSON.parse(await run({transport_request_id:'fixture',...request},{origin:'https://libseat.sjtu.edu.cn'},fetch,storage,()=>{},()=>{}));
const reset=()=>{records=[structuredClone(base)];seatRecord=structuredClone(seatBase);countOverride=undefined;writeLost=false;writeLostAfterCreation=false;writeCount=0;calls=[];caps='0';owner='synthetic-owner';statusCode=1026;
  availabilityPages=undefined;bookingPages=undefined;rejectMessage=undefined;rejectMsg=undefined;rejectCode=undefined;responseCode=undefined;themeSettings={};rejectBookingAfterWrite=false;prewriteRejection=undefined;menuOverride=undefined;retainExistingAfterWrite=false;
  endNoChange=false;endLostAfterWrite=false;endChangedUuid=false;endResponseCode=0;deleteLostAfterWrite=false;delete globalThis.g;
  if(globalThis.__sjtuFacilitiesThrottle)globalThis.__sjtuFacilitiesThrottle.cooldownUntil=0};
reset();
let queried=await execute({action:'bookings',date,booking_id:'1234567'});
assert.equal(queried.items[0].booking_id,'1234567');assert.equal(queried.items[0].seat,'SYN-01');assert.equal(queried.items[0].cancellable,true);
assert.equal(queried.complete_verified,true);assert.equal(queried.items[0].revision.length,24);
assert.equal(queried.items[0].booking_fingerprint.length,64);
assert.equal(JSON.stringify(queried).includes('synthetic-private-uuid'),false);assert.equal(JSON.stringify(queried).includes('synthetic-token'),false);
assert.equal(writeCount,0);
const lastPage=await execute({action:'bookings',date,page:2,limit:20});
assert.equal(lastPage.complete_verified,false);assert.equal(lastPage.coverage.first_page,2);
records=[{...structuredClone(base),logonName:'another-owner'}];queried=await execute({action:'bookings',date,booking_id:'1234567'});
assert.equal(queried.items.length,0);assert.equal(queried.absence_verified,true);
records=[];countOverride=1000;queried=await execute({action:'bookings',date,booking_id:'7654321'});
assert.equal(queried.complete_verified,false);assert.equal(queried.absence_verified,false);assert.equal(queried.has_more,true);
reset();records=[null];queried=await execute({action:'bookings',date,booking_id:'7654321'});
assert.equal(queried.verified,false);assert.equal(queried.category,'invalid_response');
reset();queried=await execute({action:'bookings',date,booking_id:'1234567'});
let cancelled=await execute({...queried.items[0],action:'cancel',request_id:'1'.repeat(32)});
assert.equal(cancelled.status,'verified');assert.equal(cancelled.cancelled,true);assert.equal(cancelled.complete_verified,true);assert.equal(writeCount,1);
assert.equal(cancelled.booking_fingerprint,queried.items[0].booking_fingerprint);
assert.equal(cancelled.cancellation_mode,'cancel');assert.equal(cancelled.ended,false);
for(const field of ['booking_id','date','start_time','end_time','seat','seat_id','area_id','area'])
  assert.equal(cancelled[field],queried.items[0][field],`deleted receipt preserves ${field}`);
assert.match(cancelled.message,/指纹来自原请求/);
// delete 已执行但响应丢失：宿主持久化的原目标指纹跨重启由只读完整查询回执保留。
reset();queried=await execute({action:'bookings',date,booking_id:'1234567'});deleteLostAfterWrite=true;
const originalDeleteTarget=queried.items[0];
const lostDelete=await execute({...originalDeleteTarget,action:'cancel',request_id:'1'.repeat(32)});
assert.equal(lostDelete.status,'unknown');assert.equal(lostDelete.verified,false);assert.equal(lostDelete.booking_fingerprint,undefined);
assert.equal(writeCount,1);assert.equal(records.length,0);
const restartedRun=new AsyncFunction('request','location','fetch','sessionStorage','addEventListener','removeEventListener',source);
const recoveredDeleteStart=calls.length;
const recoveredDelete=JSON.parse(await restartedRun({transport_request_id:'restarted',...originalDeleteTarget,action:'reconcile',write_action:'cancel'},
  {origin:'https://libseat.sjtu.edu.cn'},fetch,storage,()=>{},()=>{}));
assert.equal(recoveredDelete.status,'verified');assert.equal(recoveredDelete.cancelled,true);assert.equal(recoveredDelete.ended,false);
assert.equal(recoveredDelete.booking_fingerprint,originalDeleteTarget.booking_fingerprint);assert.equal(recoveredDelete.cancellation_mode,'cancel');
for(const field of ['booking_id','date','start_time','end_time','seat','seat_id','area_id','area'])
  assert.equal(recoveredDelete[field],originalDeleteTarget[field],`restarted receipt preserves ${field}`);
assert.equal(recoveredDelete.complete_verified,true);assert.equal(recoveredDelete.absence_verified,true);assert.equal(writeCount,1);
assert.ok(calls.slice(recoveredDeleteStart).every(row=>row.options.method==='GET'));
countOverride=1000;
const incompleteDelete=await execute({...originalDeleteTarget,action:'reconcile',write_action:'cancel'});
assert.equal(incompleteDelete.verified,false);assert.equal(incompleteDelete.cancelled,false);
assert.equal(incompleteDelete.booking_fingerprint,undefined);assert.equal(writeCount,1);
reset();queried=await execute({action:'bookings',date,booking_id:'1234567'});owner='changed-owner';
const changed=await execute({...queried.items[0],action:'cancel',request_id:'2'.repeat(32)});
assert.equal(changed.category,'authentication');assert.equal(writeCount,0);
reset();queried=await execute({action:'bookings',date,booking_id:'1234567'});records[0].resvEndTime=epoch('10:00');
assert.equal((await execute({...queried.items[0],action:'cancel',request_id:'3'.repeat(32)})).category,'conflict');assert.equal(writeCount,0);
reset();queried=await execute({action:'bookings',date,booking_id:'1234567'});writeLost=true;
assert.equal((await execute({...queried.items[0],action:'cancel',request_id:'4'.repeat(32)})).status,'unknown');assert.equal(writeCount,1);
// 本人正在使用且官网允许提前结束：固定 endAhaed(uuid)，同记录回读结束位与实际时间。
reset();records=[{...structuredClone(base),resvStatus:4|64,appAccNo:42,endEarly:true}];
queried=await execute({action:'bookings',date,booking_id:'1234567'});
assert.equal(queried.items[0].cancellable,false);assert.equal(queried.items[0].endable,true);
assert.equal(queried.items[0].cancellation_mode,'end_early');assert.equal(queried.items[0].ended,false);
const activeTarget=queried.items[0];
cancelled=await execute({...activeTarget,action:'cancel',request_id:'1'.repeat(32)});
assert.equal(cancelled.status,'verified');assert.equal(cancelled.verified,true);assert.equal(cancelled.cancelled,true);
assert.equal(cancelled.ended,true);assert.equal(cancelled.cancellation_mode,'end_early');
assert.equal(cancelled.actual_end_time,'08:15');assert.equal(cancelled.actual_end_date,date);assert.equal(writeCount,1);
assert.equal(calls.filter(row=>row.options.method==='POST').length,1);
assert.equal(calls.find(row=>row.options.method==='POST').path,'/ic-web/reserve/endAhaed');
assert.equal(JSON.stringify(cancelled).includes('synthetic-private-uuid'),false);
// 本人账户、官网endEarly开关和关闭提前结束配置必须同时通过；禁止退回delete。
for(const change of ['owner','flag','null_flag','string_flag','closed','string_closed','already_ended']){
  reset();records=[{...structuredClone(base),resvStatus:4|64,appAccNo:42,endEarly:true}];
  if(change==='owner')records[0].appAccNo=43;
  if(change==='flag')records[0].endEarly=false;
  if(change==='null_flag')records[0].endEarly=null;
  if(change==='string_flag')records[0].endEarly='false';
  if(change==='closed')globalThis.g={isCloseEndEarly:true};
  if(change==='string_closed')globalThis.g={isCloseEndEarly:'true'};
  if(change==='already_ended')records[0].resvStatus|=128;
  queried=await execute({action:'bookings',date,booking_id:'1234567'});
  assert.equal(queried.items[0].endable,false,change);
  const denied=await execute({...queried.items[0],action:'cancel',request_id:'2'.repeat(32)});
  assert.equal(denied.category,'conflict',change);assert.equal(writeCount,0,change);
}
reset();records=[{...structuredClone(base),resvStatus:4|64,appAccNo:42,endEarly:true}];globalThis.g={isCloseEndEarly:'false'};
assert.equal((await execute({action:'bookings',date,booking_id:'1234567'})).items[0].endable,true);
// 准备后权限变化拒绝写；官网code0但原记录未结束仍未知。
reset();records=[{...structuredClone(base),resvStatus:4|64,appAccNo:42,endEarly:true}];
queried=await execute({action:'bookings',date,booking_id:'1234567'});records[0].endEarly=false;
assert.equal((await execute({...queried.items[0],action:'cancel',request_id:'3'.repeat(32)})).category,'conflict');assert.equal(writeCount,0);
for(const change of ['no_change','uuid_changed','nonzero_success']){
  reset();records=[{...structuredClone(base),resvStatus:4|64,appAccNo:42,endEarly:true}];
  queried=await execute({action:'bookings',date,booking_id:'1234567'});
  if(change==='no_change')endNoChange=true;
  if(change==='uuid_changed')endChangedUuid=true;
  if(change==='nonzero_success')endResponseCode=200;
  const unverified=await execute({...queried.items[0],action:'cancel',request_id:'4'.repeat(32)});
  assert.equal(unverified.status,'unknown',change);assert.equal(unverified.verified,false,change);assert.notEqual(unverified.cancelled,true,change);
  assert.equal(writeCount,1,change);
}
// 提前结束响应丢失后仅GET恢复，原resvId已结束才确认，保留真实实际结束时间。
reset();records=[{...structuredClone(base),resvStatus:4|64,appAccNo:42,endEarly:true}];
queried=await execute({action:'bookings',date,booking_id:'1234567'});endLostAfterWrite=true;
assert.equal((await execute({...queried.items[0],action:'cancel',request_id:'5'.repeat(32)})).status,'unknown');assert.equal(writeCount,1);
const recoverReads=calls.length;
const recoveredEnd=await execute({...queried.items[0],action:'reconcile',write_action:'cancel'});
assert.equal(recoveredEnd.status,'verified');assert.equal(recoveredEnd.cancelled,true);assert.equal(recoveredEnd.ended,true);
assert.equal(recoveredEnd.cancellation_mode,'end_early');assert.equal(recoveredEnd.actual_end_time,'08:15');assert.equal(writeCount,1);
assert.ok(calls.slice(recoverReads).every(row=>row.options.method==='GET'));
records[0].uuid='synthetic-different-uuid';
assert.equal((await execute({...queried.items[0],action:'reconcile',write_action:'cancel'})).verified,false);assert.equal(writeCount,1);
records[0].uuid='synthetic-private-uuid';
// 无同源内存缓存也能凭持久指纹恢复；旧准备记录缺少指纹保持未知。
assert.equal((await execute({...queried.items[0],action:'reconcile',write_action:'cancel'})).verified,true);assert.equal(writeCount,1);
const withoutFingerprint={...queried.items[0],action:'reconcile',write_action:'cancel'};delete withoutFingerprint.booking_fingerprint;
assert.equal((await execute(withoutFingerprint)).verified,false);assert.equal(writeCount,1);
delete records[0].resvEndRealTime;
assert.equal((await execute({...queried.items[0],action:'reconcile',write_action:'cancel'})).verified,false);assert.equal(writeCount,1);
records=[];
const absentEnd=await execute({...queried.items[0],action:'reconcile',write_action:'cancel'});
assert.equal(absentEnd.absence_verified,true);assert.equal(absentEnd.verified,false);assert.equal(absentEnd.cancelled,false);assert.equal(absentEnd.ended,false);
records=[{...structuredClone(base),resvStatus:4|64|128,resvEndRealTime:epoch('08:15')}];
records[0].resvDevInfoList[0].devId=999;
assert.equal((await execute({...queried.items[0],action:'reconcile',write_action:'cancel'})).verified,false);assert.equal(writeCount,1);
reset();records=[];
const target={date,start_time:'08:00',end_time:'09:00',seat:'SYN-01',area:'合成东区'};
let available=await execute({action:'availability',...target});assert.equal(available.items[0].available,true);
assert.equal(available.complete_verified,true);
assert.deepEqual(available.items[0].availability_reasons,[]);
assert.equal(available.items[0].min_reservation_minutes,60);assert.equal(available.items[0].max_reservation_minutes,180);
assert.equal(available.items[0].only_view,false);
assert.deepEqual(available.items[0].open_windows,[{start_time:'08:00',end_time:'22:00',open_limit:1}]);
const shortSlot=await execute({action:'availability',...target,end_time:'08:30'});
assert.equal(shortSlot.items[0].available,false);assert.equal(shortSlot.items[0].min_reservation_minutes,60);
assert.deepEqual(shortSlot.items[0].availability_reasons,['所选时长低于官网最短预约时长']);
assert.equal(writeCount,0);
const longSlot=await execute({action:'availability',...target,end_time:'12:00'});
assert.equal(longSlot.items[0].available,false);assert.deepEqual(longSlot.items[0].availability_reasons,['所选时长超过官网最长预约时长']);
for(const onlyView of [true,1,'false']){
  reset();seatRecord.onlyView=onlyView;
  const limited=await execute({action:'availability',...target});
  assert.equal(limited.items[0].available,false);assert.equal(limited.items[0].only_view,onlyView);
  assert.deepEqual(limited.items[0].availability_reasons,['官网 onlyView 字段当前限制预约']);assert.equal(writeCount,0);
}
reset();seatRecord.openTimes=[{openStartTime:'08:00',openEndTime:'22:00',openLimit:'2',logonName:'synthetic-other-owner'}];
const closed=await execute({action:'availability',...target});assert.equal(closed.items[0].available,false);
assert.equal(closed.items[0].open_windows[0].open_limit,'2');assert.ok(closed.items[0].availability_reasons.includes('所选时间不在已核验的可预约开放时段内'));
assert.equal(JSON.stringify(closed).includes('synthetic-other-owner'),false);
reset();seatRecord.openTimes=[{openStartTime:'08:00:00',openEndTime:'22:00:00',openLimit:1}];
const secondsWindow=await execute({action:'availability',...target});assert.equal(secondsWindow.items[0].available,true);
assert.equal(secondsWindow.items[0].open_windows[0].start_time,'08:00:00');
reset();seatRecord.openTimes=[{openStartTime:epoch('08:00'),openEndTime:epoch('22:00'),openLimit:1}];
const numericWindow=await execute({action:'availability',...target});assert.equal(numericWindow.items[0].available,false);
assert.equal(numericWindow.items[0].open_windows[0].start_time,epoch('08:00'));
reset();seatRecord.resvInfo=[{startTime:epoch('08:15'),endTime:epoch('08:45'),logonName:'synthetic-other-owner',accNo:'synthetic-private-account'}];
const occupied=await execute({action:'availability',...target});assert.equal(occupied.items[0].available,false);
assert.deepEqual(occupied.items[0].availability_reasons,['所选时间与已有占用冲突']);
assert.equal(JSON.stringify(occupied).includes('synthetic-other-owner'),false);assert.equal(JSON.stringify(occupied).includes('synthetic-private-account'),false);
reset();seatRecord.resvRule={ruleId:9};
const noDuration=await execute({action:'availability',...target});assert.equal(noDuration.items[0].min_reservation_minutes,null);
assert.equal(noDuration.items[0].max_reservation_minutes,null);
reset();seatRecord.resvRule=null;
const noRule=await execute({action:'availability',...target});assert.equal(noRule.items[0].available,false);
assert.deepEqual(noRule.items[0].availability_reasons,['官网未返回可核验的预约规则']);assert.equal(noRule.items[0].min_reservation_minutes,null);
const reserveWithoutRule=await execute({...noRule.items[0],action:'reserve',request_id:'0'.repeat(32)});
assert.equal(reserveWithoutRule.status,'failed');assert.equal(reserveWithoutRule.submitted,false);assert.equal(writeCount,0);
reset();records=[];available=await execute({action:'availability',...target});
const whole=await execute({action:'availability',date,start_time:'08:00',end_time:'09:00'});
assert.equal(whole.complete_verified,false);assert.equal(whole.has_more,true);assert.equal(whole.coverage.total_areas,2);
let reserved=await execute({...available.items[0],action:'reserve',request_id:'5'.repeat(32)});
assert.equal(reserved.status,'verified');assert.equal(reserved.reserved,true);assert.equal(writeCount,1);
assert.ok(calls.findIndex(row=>row.path.startsWith('/ic-web/device/tips?')) < calls.findIndex(row=>row.path==='/ic-web/reserve/seat'&&row.options.method==='POST'));
// 相同座位时段的旧提前结束行继续存在：一次重订回读只确认唯一未结束的新行。
reset();records=[{...structuredClone(base),resvId:7654321,uuid:'synthetic-ended-history',
  resvStatus:1217,resvEndRealTime:epoch('07:55')}];retainExistingAfterWrite=true;
available=await execute({action:'availability',...target});
const rebooked=await execute({...available.items[0],action:'reserve',request_id:'5'.repeat(32)});
assert.equal(rebooked.status,'verified');assert.equal(rebooked.reserved,true);assert.equal(rebooked.booking_id,'1234567');
assert.equal(writeCount,1);assert.equal(rebooked.items.length,2);
assert.ok(rebooked.items.some(row=>row.booking_id==='7654321'&&row.ended===true));
const rebookRead=await execute({...available.items[0],action:'reconcile',write_action:'reserve'});
assert.equal(rebookRead.reserved,true);assert.equal(rebookRead.booking_id,'1234567');assert.equal(writeCount,1);
for(const state of [1026,0]){
  reset();records=[{...structuredClone(base),resvId:7654321,uuid:'synthetic-ended-history',resvStatus:1217},
    structuredClone(base),{...structuredClone(base),resvId:7654322,uuid:'synthetic-other-current',resvStatus:state}];
  const ambiguousCurrent=await execute({action:'reconcile',write_action:'reserve',...target,seat_id:'100',area_id:'35'});
  assert.equal(ambiguousCurrent.verified,false);assert.equal(ambiguousCurrent.reserved,false);assert.equal(writeCount,0);
}
reset();records=[];caps='1';available=await execute({action:'availability',...target});
assert.equal((await execute({...available.items[0],action:'reserve',request_id:'6'.repeat(32)})).category,'needs_input');assert.equal(writeCount,0);
for(const [code,business,expected] of [[2,'scheduled',true],[256,'awaiting_review',false],[512,'rejected',false],
  [1024,'approved',true],[4,'active',true],[128,'ended',false],[1024|256,'awaiting_review',false],
  [1024|512,'rejected',false],[1024|128,'ended',false],[1024|16,'rejected',false]]){
  reset();records=[];statusCode=code;available=await execute({action:'availability',...target});
  reserved=await execute({...available.items[0],action:'reserve',request_id:'7'.repeat(32)});
  assert.equal(reserved.status,'verified');assert.equal(reserved.verified,true);assert.equal(reserved.reserved,expected);assert.equal(writeCount,1);
  assert.equal(reserved.business_status,business);assert.equal(reserved.date,date);assert.equal(reserved.seat,'SYN-01');
  if(code===2)assert.match(reserved.message,/待生效/);
}
reset();records=[];countOverride=1000;available=await execute({action:'availability',...target});
reserved=await execute({...available.items[0],action:'reserve',request_id:'8'.repeat(32)});
assert.equal(reserved.reserved,false);assert.equal(reserved.complete_verified,false);
assert.equal(reserved.submitted,false);assert.equal(writeCount,0);assert.equal(reserved.reason_source,'application_precheck');
// 写实际完成但响应丢失：恢复只读精确目标，明确已提交待审核，不重放POST。
reset();records=[];statusCode=256;writeLostAfterCreation=true;
available=await execute({action:'availability',...target});
const pendingTarget=available.items[0];
const lostPending=await execute({...pendingTarget,action:'reserve',request_id:'9'.repeat(32)});
assert.equal(lostPending.status,'unknown');assert.equal(writeCount,1);assert.equal(records.length,1);
const readsStart=calls.length;
const recoveredPending=await execute({...pendingTarget,action:'reconcile',write_action:'reserve'});
assert.equal(recoveredPending.status,'verified');assert.equal(recoveredPending.verified,true);
assert.equal(recoveredPending.business_status,'awaiting_review');assert.equal(recoveredPending.submitted,true);
assert.equal(recoveredPending.reserved,false);assert.equal(recoveredPending.complete_verified,true);
assert.equal(recoveredPending.booking_id,'1234567');assert.equal(writeCount,1);
assert.ok(calls.slice(readsStart).every(row=>row.options.method==='GET'));
for(const change of ['incomplete','wrong_time','wrong_date','wrong_seat','wrong_seat_id','wrong_area_id','another_owner','duplicate']){
  records=[{...structuredClone(base),resvStatus:256}];countOverride=undefined;
  if(change==='incomplete')countOverride=1000;
  if(change==='wrong_time')records[0].resvEndTime=epoch('10:00');
  if(change==='wrong_date'){records[0].resvBeginTime+=86400000;records[0].resvEndTime+=86400000}
  if(change==='wrong_seat')records[0].resvDevInfoList[0].devName='OTHER-01';
  if(change==='wrong_seat_id')records[0].resvDevInfoList[0].devId=101;
  if(change==='wrong_area_id')records[0].resvDevInfoList[0].roomId=36;
  if(change==='another_owner')records[0].logonName='another-owner';
  if(change==='duplicate')records.push(structuredClone(records[0]));
  const unverified=await execute({...pendingTarget,action:'reconcile',write_action:'reserve'});
  assert.equal(unverified.verified,false,change);assert.notEqual(unverified.submitted,true,change);
  assert.equal(unverified.reserved,false,change);assert.equal(writeCount,1,change);
}
// 已查询第二区的具体座位：重新核验不能丢ID回到默认第一区。
reset();records=[];
const west=await execute({action:'availability',date,start_time:'08:00',end_time:'09:00',seat:'SYN-01',seat_id:'100',area_id:'36'});
assert.equal(west.items[0].area_id,'36');assert.equal(west.items[0].area,'合成西区');assert.equal(west.items[0].available,true);
assert.ok(calls.filter(row=>row.path.startsWith('/ic-web/reserve?')).every(row=>new URL('https://libseat.sjtu.edu.cn'+row.path).searchParams.get('roomIds')==='36'));
const inconsistent=await execute({action:'availability',date,start_time:'08:00',end_time:'09:00',seat:'SYN-01',seat_id:'100',area_id:'36',area:'合成东区'});
assert.equal(inconsistent.status,'failed');assert.equal(writeCount,0);
// 精确座位在同一区域第二页；只读翻页不会切区。
reset();records=[];
availabilityPages={1:{count:51,data:Array.from({length:50},(_,i)=>({...structuredClone(seatBase),devId:200+i,devName:'OTHER-'+i}))},
  2:{count:51,data:[structuredClone(seatBase)]}};
const secondPage=await execute({action:'availability',...target,seat_id:'100',area_id:'35'});
assert.equal(secondPage.items.length,1);assert.equal(secondPage.items[0].available,true);assert.equal(secondPage.complete_verified,true);
assert.deepEqual(calls.filter(row=>row.path.startsWith('/ic-web/reserve?')).map(row=>new URL('https://libseat.sjtu.edu.cn'+row.path).searchParams.get('page')),['1','2']);
assert.equal(writeCount,0);
// 回读目标在本人第二页，必须完整读取；同名其他ID不能冒充目标。
reset();
bookingPages={1:{count:51,data:Array.from({length:50},(_,i)=>({...structuredClone(base),resvId:2000000+i,uuid:'synthetic-'+i,
  resvDevInfoList:[{devId:200+i,devName:'OTHER-'+i,roomId:35,roomName:'合成东区'}]}))},
  2:{count:51,data:[structuredClone(base)]}};
const recoveredSecondPage=await execute({action:'reconcile',write_action:'reserve',...target,seat_id:'100',area_id:'35'});
assert.equal(recoveredSecondPage.verified,true);assert.equal(recoveredSecondPage.booking_id,'1234567');assert.equal(writeCount,0);
assert.ok(calls.every(row=>row.options.method==='GET'));
// 响应序列化/无关占用变化不会使有效目标的revision失效。
reset();records=[];
const originalSlot=await execute({action:'availability',...target,seat_id:'100',area_id:'35'});
seatRecord.onlyView=0;seatRecord.resvInfo=[{startTime:epoch('10:00'),endTime:epoch('11:00'),logonName:'synthetic-other-owner'}];
const stableSlot=await execute({action:'availability',...target,seat_id:'100',area_id:'35'});
assert.equal(stableSlot.items[0].available,true);assert.equal(stableSlot.items[0].revision,originalSlot.items[0].revision);
reserved=await execute({...originalSlot.items[0],action:'reserve',request_id:'a'.repeat(32)});
assert.equal(reserved.reserved,true);assert.equal(writeCount,1);
// 数值字符串状态码遵循同一协议，缺少合法code不得当成官网拒绝。
reset();responseCode='0';
assert.equal((await execute({action:'availability',...target})).items[0].available,true);
reset();responseCode=false;
assert.equal((await execute({action:'availability',...target})).category,'invalid_response');assert.equal(writeCount,0);
// 官网明确拒绝有脱敏业务原因，区别于网络未知；原文身份不泄露。
for(const message of ['synthetic-private-owner 已达到预约次数上限 token=synthetic-private-token',
  'synthetic-private-owner 所选时间与已有预约冲突', 'synthetic-private-owner unexpected internal payload']){
  reset();records=[];
  available=await execute({action:'availability',...target});rejectMessage=message;
  const refused=await execute({...available.items[0],action:'reserve',request_id:'b'.repeat(32)});
  assert.equal(refused.status,'failed');assert.equal(refused.submitted,true);assert.equal(refused.rejection_verified,true);
  assert.equal(refused.category,'rejected');assert.equal(refused.official_code,77);assert.equal(writeCount,1);
  assert.equal(JSON.stringify(refused).includes('synthetic-private-owner'),false);
  assert.equal(JSON.stringify(refused).includes('synthetic-private-token'),false);
  assert.match(refused.message,/官网.*拒绝/);
}
// 官网实际用途必填位是resvthememust的8位，座位limit的1024位豁免。
reset();records=[];themeSettings={resvthememust:'8'};seatRecord.resvRule.limit=0;
available=await execute({action:'availability',...target});
const missingTopic=await execute({...available.items[0],action:'reserve',request_id:'c'.repeat(32)});
assert.equal(missingTopic.category,'needs_input');assert.equal(missingTopic.submitted,false);assert.equal(writeCount,0);
const suppliedTopic=await execute({...available.items[0],action:'reserve',request_id:'c'.repeat(32),topic:'合成复习'});
assert.equal(suppliedTopic.reserved,true);assert.equal(writeCount,1);
assert.equal(JSON.parse(calls.find(row=>row.path==='/ic-web/reserve/seat'&&row.options.method==='POST').options.body).testName,'合成复习');
reset();records=[];themeSettings={resvthememust:'8'};seatRecord.resvRule.limit=1024;
available=await execute({action:'availability',...target});
assert.equal((await execute({...available.items[0],action:'reserve',request_id:'d'.repeat(32)})).reserved,true);assert.equal(writeCount,1);
reset();records=[];themeSettings={resvTheme:'2',resvthememust:'0'};
available=await execute({action:'availability',...target});
assert.equal((await execute({...available.items[0],action:'reserve',request_id:'e'.repeat(32)})).reserved,true);assert.equal(writeCount,1);
// POST成功后GET被拒绝只说明回读未完成，不能伪装成官方拒绝写入。
reset();records=[];rejectBookingAfterWrite=true;
available=await execute({action:'availability',...target});
const unconfirmedRead=await execute({...available.items[0],action:'reserve',request_id:'f'.repeat(32)});
assert.equal(unconfirmedRead.status,'unknown');assert.equal(unconfirmedRead.verified,false);
assert.equal(unconfirmedRead.rejection_verified,false);assert.notEqual(unconfirmedRead.submitted,false);
assert.equal(unconfirmedRead.official_code,77);assert.match(unconfirmedRead.message,/回读失败/);
assert.equal(writeCount,1);assert.equal(records.length,1);
rejectBookingAfterWrite=false;
const readAfterRefusal=await execute({...available.items[0],action:'reconcile',write_action:'reserve'});
assert.equal(readAfterRefusal.verified,true);assert.equal(readAfterRefusal.reserved,true);assert.equal(writeCount,1);
// 座位available=true仍可能被账户规则tips拒绝，保留固定原因且零POST。
const safeReasons=[
  ['当前尚有未结束预约','官网拒绝：当前仍有未结束的预约。'],
  ['尚有一个未结束的预约','官网拒绝：当前仍有未结束的预约。'],
  ['预约仍在使用中，不能再次预约','官网拒绝：当前仍有使用中的预约。'],
  ['当前仍在使用，请先结束','官网拒绝：当前仍有使用中的预约。'],
  ['预约尚未签退，不能预约','官网拒绝：存在尚未签退的预约。'],
  ['当前未完成签退','官网拒绝：存在尚未签退的预约。'],
  ['当日累计预约时长超过上限','官网拒绝：本次预约不符合当日累计时长限制。'],
  ['每天预约总时长不能超过8小时','官网拒绝：本次预约不符合当日累计时长限制。'],
  ['每天只能预约一次','官网拒绝：本次预约不符合每日预约次数或数量限制。'],
  ['每日最多预约2次','官网拒绝：本次预约不符合每日预约次数或数量限制。'],
  ['两次预约时间间隔不能少于30分钟','官网拒绝：与已有预约的时间间隔不符合规则。'],
  ['预约间隔不足','官网拒绝：与已有预约的时间间隔不符合规则。'],
  ['验证码错误，请重试','官网拒绝：验证码未通过或需要重新验证。'],
  ['captcha validation failed','官网拒绝：验证码未通过或需要重新验证。'],
  ['加密参数校验失败','官网拒绝：预约加密参数未通过校验。'],
  ['decrypt data invalid','官网拒绝：预约加密参数未通过校验。'],
  ['预约参数无效','官网拒绝：预约请求参数未通过校验。'],
  ['预约用途不能为空','官网拒绝：预约用途不符合要求或尚未填写。'],
  ['testName is required','官网拒绝：预约用途不符合要求或尚未填写。'],
  ['unrecognized server business rejection','官网拒绝：unrecognized server business rejection'],
  ['信用分不足无法申请','官网拒绝：当前信用或违约记录不符合预约要求。'],
  ['当前尚有未完成预约','官网拒绝：当前仍有未完成的预约。'],
];
const privatePrefix='synthetic-private-owner token=synthetic-private-token email=synthetic-private@example.invalid ';
for(const [reason,expected] of safeReasons){
  reset();records=[];
  available=await execute({action:'availability',...target});assert.equal(available.items[0].available,true);
  prewriteRejection={path:'/ic-web/device/tips?',message:privatePrefix+reason};
  const tipsRefused=await execute({...available.items[0],action:'reserve',request_id:'a'.repeat(32)});
  assert.equal(tipsRefused.status,'failed',reason);assert.equal(tipsRefused.category,'rejected',reason);
  assert.equal(tipsRefused.submitted,false,reason);assert.equal(tipsRefused.rejection_verified,false,reason);
  assert.equal(tipsRefused.official_code,77,reason);assert.equal(tipsRefused.message,expected,reason);
  assert.equal(writeCount,0,reason);assert.ok(calls.every(row=>row.options.method==='GET'),reason);
  assert.equal(JSON.stringify(tipsRefused).includes('synthetic-private'),false,reason);
  reset();records=[];
  available=await execute({action:'availability',...target});rejectMessage=privatePrefix+reason;
  const postRefused=await execute({...available.items[0],action:'reserve',request_id:'b'.repeat(32)});
  assert.equal(postRefused.status,'failed',reason);assert.equal(postRefused.submitted,true,reason);
  assert.equal(postRefused.rejection_verified,true,reason);assert.equal(postRefused.official_code,77,reason);
  assert.equal(postRefused.message,expected,reason);assert.equal(writeCount,1,reason);
  assert.equal(JSON.stringify(postRefused).includes('synthetic-private'),false,reason);
}
for(const path of ['/ic-web/sysConfig/public','/ic-web/login/publicKey']){
  reset();records=[];
  available=await execute({action:'availability',...target});
  prewriteRejection={path,message:privatePrefix+'预约参数无效'};
  const prewriteRefused=await execute({...available.items[0],action:'reserve',request_id:'c'.repeat(32)});
  assert.equal(prewriteRefused.submitted,false);assert.equal(prewriteRefused.rejection_verified,false);
  assert.equal(prewriteRefused.official_code,77);assert.equal(prewriteRefused.message,'官网拒绝：预约请求参数未通过校验。');
  assert.equal(writeCount,0);assert.equal(JSON.stringify(prewriteRefused).includes('synthetic-private'),false);
}
// 官方code1未命中固定字典时保留有界脱敏业务文本，仍无私有身份或凭据。
const unknownReasons=[
  ['请先完成座位审核后再申请','请先完成座位审核后再申请'],
  ['请在预约开始前15分钟内提交','请在预约开始前15分钟内提交'],
  ['同一日期的申请必须关联有效的课程','同一日期的申请必须关联有效的课程'],
  ['Booking temporarily unavailable for this slot','Booking temporarily unavailable for this slot'],
  ['<b>当前申请不满足连续时段条件</b>','当前申请不满足连续时段条件'],
];
for(const [reason,expected] of unknownReasons){
  reset();records=[];
  available=await execute({action:'availability',...target});rejectCode=1;
  rejectMessage=privatePrefix+reason;
  const unknownRefused=await execute({...available.items[0],action:'reserve',request_id:'e'.repeat(32)});
  assert.equal(unknownRefused.official_code,1);assert.equal(unknownRefused.rejection_verified,true);
  assert.equal(unknownRefused.message,'官网拒绝：'+expected);assert.equal(writeCount,1);
  assert.equal(JSON.stringify(unknownRefused).includes('synthetic-private'),false);
}
reset();records=[];
available=await execute({action:'availability',...target});rejectCode=1;
rejectMessage='预约人：张三，用户：李四，姓名：王五； token="short-secret" password=secret-value '
  +'https://private.example.invalid/a?q=private-key private@example.invalid eyJabcdefghi.abcdefghijk.lmnopqrstuv '
  +'AbCdEfGhIjKlMnOpQrStUvWxYz 998877665544 \u0001尚需管理员核查座位开放设置。';
const sanitizedUnknown=await execute({...available.items[0],action:'reserve',request_id:'f'.repeat(32)});
assert.match(sanitizedUnknown.message,/尚需管理员核查座位开放设置/);assert.equal(sanitizedUnknown.official_code,1);
for(const secret of ['张三','李四','王五','short-secret','secret-value','private.example','private@example','eyJabcdefghi','AbCdEfGh','998877665544','\u0001'])
  assert.equal(sanitizedUnknown.message.includes(secret),false,secret);
assert.ok(sanitizedUnknown.message.length<=160);
for(const raw of ['{"failure":"尚需管理员核查座位开放设置"}',
  'token=synthetic-private-token synthetic-private-owner private@example.invalid 998877665544',
  '待管理员核查'.repeat(500)]){
  reset();records=[];
  available=await execute({action:'availability',...target});rejectCode=1;rejectMessage=raw;
  const suppressed=await execute({...available.items[0],action:'reserve',request_id:'a'.repeat(32)});
  assert.equal(suppressed.message,'官网明确拒绝本次请求，尚未获得可展示的具体业务原因。');assert.equal(suppressed.official_code,1);
}
for(const [code,category,expected] of [[401,'authentication','官网拒绝：当前登录状态尚未通过核验。'],
  [429,'rate_limited','官网拒绝：请求频率受到限制，需等待冷却后重试。']]){
  reset();records=[];
  available=await execute({action:'availability',...target});
  prewriteRejection={path:'/ic-web/device/tips?',code,message:privatePrefix+'untrusted raw rejection'};
  const rejectedApi=await execute({...available.items[0],action:'reserve',request_id:'d'.repeat(32)});
  assert.equal(rejectedApi.category,category);assert.equal(rejectedApi.official_code,code);
  assert.equal(rejectedApi.message,expected);assert.equal(rejectedApi.submitted,false);assert.equal(rejectedApi.rejection_verified,false);
  assert.equal(writeCount,0);assert.equal(JSON.stringify(rejectedApi).includes('synthetic-private'),false);
}
// 无空格中文尾文必须保留；身份空壳不构成具体官网规则。
const rejectionFunctions=source.slice(source.indexOf('const safeUnknownReason ='),source.indexOf('const api ='));
const pureRejection=Function(rejectionFunctions+'return {safeUnknownReason,rejectionMessage}')();
for(const label of ['学工号：','学号：','工号：','学工号为：','学工号是：']){
  const raw=label+'998877665544的预约申请必须等待管理员核查座位开放设置。';
  const clean=pureRejection.rejectionMessage(raw);
  assert.match(clean,/的预约申请必须等待管理员核查座位开放设置/);
  assert.equal(clean.includes('998877665544'),false);assert.equal(clean.includes(label),false);
}
const businessTail='的预约申请必须等待管理员核查座位开放设置。';
for(const prefix of ['学工号为：','学工号为：""','学工号为：\'\'','学工号为：张三','学工号为："张三"','学号：李四','工号是：王五']){
  assert.equal(pureRejection.rejectionMessage(prefix+businessTail),'官网拒绝：'+businessTail,prefix);
}
for(const raw of ['学工号为：张三需要管理员核查座位开放设置。',
  '学号：无法可靠分离的中文值的预约申请必须等待管理员核查座位开放设置。',
  '学工号为：""的预约','学工号为：张三的预约申请']){
  assert.equal(pureRejection.rejectionMessage(raw),'官网明确拒绝本次请求，尚未获得可展示的具体业务原因。',raw);
}
for(const fields of [
  {message:'   ',msg:'学工号为：张三'+businessTail},
  {message:{private:'synthetic-private-object'},msg:'学工号为：""'+businessTail},
  {message:42,msg:'学工号为：'+businessTail},
  {msg:'学工号为：张三'+businessTail},
  {message:businessTail,msg:'备用字段的业务说明。'},
]){
  reset();records=[];
  available=await execute({action:'availability',...target});
  rejectCode=1;rejectMessage=fields.message;rejectMsg=fields.msg;
  const rejected=await execute({...available.items[0],action:'reserve',request_id:'2'.repeat(32)});
  assert.equal(rejected.message,'官网拒绝：'+businessTail);
  assert.equal(rejected.reason_code,'official_business_reason');
  assert.equal(rejected.submitted,true);assert.equal(rejected.rejection_verified,true);
  assert.equal(writeCount,1);
  assert.equal(JSON.stringify(rejected).includes('张三'),false);
  assert.equal(JSON.stringify(rejected).includes('synthetic-private-object'),false);
}
reset();records=[];
available=await execute({action:'availability',...target});
rejectMessage={private:'synthetic-private-object'};rejectMsg=false;
const invalidMessage=await execute({...available.items[0],action:'reserve',request_id:'3'.repeat(32)});
assert.equal(invalidMessage.message,'官网明确拒绝本次请求，尚未获得可展示的具体业务原因。');
assert.equal(invalidMessage.reason_code,'official_reason_unavailable');
assert.equal(JSON.stringify(invalidMessage).includes('synthetic-private-object'),false);
for(const raw of ['学工号为： 的 预约','学工号为：998877665544的预约','学号：张三的预约'])
  assert.equal(pureRejection.rejectionMessage(raw),'官网明确拒绝本次请求，尚未获得可展示的具体业务原因。');
reset();records=[];rejectCode=1;rejectMessage='学工号为：998877665544的预约';
available=await execute({action:'availability',...target});
const unavailableReason=await execute({...available.items[0],action:'reserve',request_id:'1'.repeat(32)});
assert.equal(unavailableReason.reason_code,'official_reason_unavailable');assert.equal(unavailableReason.reason_source,'official_response');
assert.equal(unavailableReason.rejection_verified,true);assert.equal(unavailableReason.submitted,true);
// 别名只通过本轮官方菜单的唯一规范化名称解析，ID不作为猜测常量。
const officialAliasMenu=[{id:3,name:'合成主馆',children:[{id:8,name:'二楼',children:[{id:36,name:'B200-中区（M）'}]}]}];
for(const alias of ['B200中区','b200 中区','Ｂ２００－中区（Ｍ）','B200-中区(M)']){
  reset();records=[];menuOverride=structuredClone(officialAliasMenu);
  const resolved=await execute({action:'availability',...target,area:alias});
  assert.equal(resolved.status,'ready');assert.equal(resolved.area_id,'36');assert.equal(resolved.items[0].area,'B200-中区（M）');
  assert.equal(resolved.area_resolution.requested,alias);assert.equal(resolved.area_resolution.verified,true);
  assert.ok(calls.filter(row=>row.path.startsWith('/ic-web/reserve?')).every(row=>new URL('https://libseat.sjtu.edu.cn'+row.path).searchParams.get('roomIds')==='36'));
  assert.equal(writeCount,0);
}
reset();menuOverride=structuredClone(officialAliasMenu);
menuOverride.push({id:4,name:'合成其他馆',children:[{id:9,name:'二楼',children:[{id:99,name:'B200-中区（M）'}]}]});
const ambiguousAlias=await execute({action:'availability',...target,area:'B200中区'});
assert.equal(ambiguousAlias.status,'failed');assert.equal(ambiguousAlias.areas.length,2);
assert.ok(calls.every(row=>!row.path.startsWith('/ic-web/reserve?')));assert.equal(writeCount,0);
reset();menuOverride=structuredClone(officialAliasMenu);
assert.equal((await execute({action:'availability',...target,area:'B200中区',area_id:'35'})).status,'failed');
assert.equal(writeCount,0);
// 本人长时段预约的交叠为事实诊断，不推定官网禁止，也不取消已有条目。
reset();records=[{...structuredClone(base),resvId:7654321,uuid:'synthetic-existing-overlap',resvBeginTime:epoch('08:30'),resvEndTime:epoch('22:14'),
  resvDevInfoList:[{devId:130,devName:'OTHER-030',roomId:35,roomName:'合成东区'}]}];
const overlapAvailability=await execute({action:'availability',...target});
assert.equal(overlapAvailability.items[0].available,true);
assert.equal(overlapAvailability.personal_booking_check.records_verified,true);
assert.equal(overlapAvailability.personal_booking_check.state,'overlap_detected');
assert.equal(overlapAvailability.personal_booking_check.official_rule_verified,false);
assert.equal(overlapAvailability.personal_booking_check.decision,'informational');
assert.equal(overlapAvailability.personal_booking_check.overlapping_bookings[0].booking_id,'7654321');
retainExistingAfterWrite=true;
const acceptedOverlap=await execute({...overlapAvailability.items[0],action:'reserve',request_id:'2'.repeat(32)});
assert.equal(acceptedOverlap.reserved,true);assert.equal(writeCount,1);
assert.ok(records.some(row=>row.resvId===7654321));
assert.equal(acceptedOverlap.personal_booking_check.state,'overlap_detected');
assert.ok(calls.every(row=>!row.path.includes('/reserve/delete')&&!row.path.includes('/reserve/endAhaed')));
for(const [begin,end,status,ended] of [['09:00','10:00',2,false],['07:00','08:00',2,false],['08:30','22:14',128,true],['08:30','22:14',512,false]]){
  reset();records=[{...structuredClone(base),resvBeginTime:epoch(begin),resvEndTime:epoch(end),resvStatus:status}];
  const untouched=await execute({action:'availability',...target});
  assert.equal(untouched.personal_booking_check.state,'no_overlap_observed');assert.equal(writeCount,0);
}
reset();records=[];countOverride=1000;
const incompleteOwnRecords=await execute({action:'availability',...target});
assert.equal(incompleteOwnRecords.items[0].available,true);assert.equal(incompleteOwnRecords.personal_booking_check.records_verified,false);
const blockedIncomplete=await execute({...incompleteOwnRecords.items[0],action:'reserve',request_id:'3'.repeat(32)});
assert.equal(blockedIncomplete.submitted,false);assert.equal(blockedIncomplete.reason_code,'personal_booking_check_incomplete');assert.equal(writeCount,0);
assert.equal(source.includes('.click('),false);assert.equal(source.includes('dispatchEvent'),false);
console.log('library API protocol, RSA PKCS1 v1.5 / AES CBC ZeroPadding, owner, coverage and unknown write scenarios passed');
