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
const keys=generateKeyPairSync('rsa',{modulusLength:2048,publicKeyEncoding:{type:'spki',format:'pem'},privateKeyEncoding:{type:'pkcs8',format:'pem'}});
const response=data=>new Response(JSON.stringify(data),{headers:{'Content-Type':'application/json'}});
const fetch=async(path,options)=>{
  calls.push({path,options});
  assert.equal(options.credentials,'same-origin');assert.equal(options.redirect,'error');
  if(path==='/ic-web/auth/userInfo')return response({code:0,data:{accNo:42,logonName:owner,token:'synthetic-token'}});
  if(path.startsWith('/ic-web/reserve/resvInfo?')){
    const qs=new URL('https://libseat.sjtu.edu.cn'+path).searchParams;
    assert.equal(qs.get('needStatus'),'0');
    return response({code:0,data:records,count:countOverride ?? records.length});
  }
  if(path==='/ic-web/seatMenu')return response({code:0,data:[{id:3,name:'合成主馆',children:[{id:8,name:'二楼',children:[
    {id:35,name:'合成东区'},{id:36,name:'合成西区'}]}]}]});
  if(path.startsWith('/ic-web/reserve?'))return response({code:0,count:1,data:[seatRecord]});
  if(path.startsWith('/ic-web/device/tips?')){
    const qs=new URL('https://libseat.sjtu.edu.cn'+path).searchParams;assert.equal(qs.get('devId'),'100');assert.equal(qs.get('resvRuleId'),'9');
    assert.equal(qs.get('chooseBeginTime'),date+' 08:00:00');return response({code:0,data:{}});
  }
  if(path==='/ic-web/sysConfig/public')return response({code:0,data:[{sysKey:'resvCode',sysValue:caps}]});
  if(path==='/ic-web/login/publicKey')return response({code:0,data:{publicKey:keys.publicKey}});
  if(path==='/ic-web/reserve/delete'){
    const body=JSON.parse(options.body);assert.deepEqual(body,{uuid:'synthetic-private-uuid'});assert.equal(options.method,'POST');
    writeCount++;if(writeLost)throw Error('response lost');records=[];return response({code:0,data:{}});
  }
  if(path==='/ic-web/reserve' && options.method==='POST'){
    const body=JSON.parse(options.body);assert.deepEqual(body.resvDev,[0]);assert.equal(body.appAccNo,42);assert.deepEqual(body.resvMember,[42]);
    assert.equal(options.headers.token,'synthetic-token');assert.equal(body.resvBeginTime,date+' 08:00:00');assert.equal(body.resvEndTime,date+' 09:00:00');
    const padded=privateDecrypt({key:keys.privateKey,padding:constants.RSA_NO_PADDING},Buffer.from(body.encryptVlaue,'base64'));
    assert.equal(padded[0],0);assert.equal(padded[1],2);const separator=padded.indexOf(0,2);assert.ok(separator>=10);
    const key=padded.subarray(separator+1);assert.equal(key.length,16);assert.match(key.toString(),/^[A-Za-z0-9]{16}$/);
    const decipher=createDecipheriv('aes-128-cbc',key,Buffer.from('ABCDEF1234123412'));decipher.setAutoPadding(false);
    const plain=Buffer.concat([decipher.update(Buffer.from(body.resvDevEncrypts[0],'hex')),decipher.final()]);
    assert.equal(plain.subarray(0,3).toString(),'100');assert.ok(plain.subarray(3).every(byte=>byte===0));
    writeCount++;if(writeLost)throw Error('response lost');records=[{...structuredClone(base),resvStatus:statusCode}];
    if(writeLostAfterCreation)throw Error('response lost after server created reservation');
    return response({code:0,data:{}});
  }
  assert.fail('Unexpected path '+path);
};
const execute=async request=>JSON.parse(await run({transport_request_id:'fixture',...request},{origin:'https://libseat.sjtu.edu.cn'},fetch,storage,()=>{},()=>{}));
const reset=()=>{records=[structuredClone(base)];seatRecord=structuredClone(seatBase);countOverride=undefined;writeLost=false;writeLostAfterCreation=false;writeCount=0;calls=[];caps='0';owner='synthetic-owner';statusCode=1026};
reset();
let queried=await execute({action:'bookings',date,booking_id:'1234567'});
assert.equal(queried.items[0].booking_id,'1234567');assert.equal(queried.items[0].seat,'SYN-01');assert.equal(queried.items[0].cancellable,true);
assert.equal(queried.complete_verified,true);assert.equal(queried.items[0].revision.length,24);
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
reset();queried=await execute({action:'bookings',date,booking_id:'1234567'});owner='changed-owner';
const changed=await execute({...queried.items[0],action:'cancel',request_id:'2'.repeat(32)});
assert.equal(changed.category,'authentication');assert.equal(writeCount,0);
reset();queried=await execute({action:'bookings',date,booking_id:'1234567'});records[0].resvEndTime=epoch('10:00');
assert.equal((await execute({...queried.items[0],action:'cancel',request_id:'3'.repeat(32)})).category,'conflict');assert.equal(writeCount,0);
reset();queried=await execute({action:'bookings',date,booking_id:'1234567'});writeLost=true;
assert.equal((await execute({...queried.items[0],action:'cancel',request_id:'4'.repeat(32)})).status,'unknown');assert.equal(writeCount,1);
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
assert.ok(calls.findIndex(row=>row.path.startsWith('/ic-web/device/tips?')) < calls.findIndex(row=>row.path==='/ic-web/reserve'&&row.options.method==='POST'));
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
for(const change of ['incomplete','wrong_time','wrong_date','wrong_seat','another_owner','duplicate']){
  records=[{...structuredClone(base),resvStatus:256}];countOverride=undefined;
  if(change==='incomplete')countOverride=1000;
  if(change==='wrong_time')records[0].resvEndTime=epoch('10:00');
  if(change==='wrong_date'){records[0].resvBeginTime+=86400000;records[0].resvEndTime+=86400000}
  if(change==='wrong_seat')records[0].resvDevInfoList[0].devName='OTHER-01';
  if(change==='another_owner')records[0].logonName='another-owner';
  if(change==='duplicate')records.push(structuredClone(records[0]));
  const unverified=await execute({...pendingTarget,action:'reconcile',write_action:'reserve'});
  assert.equal(unverified.verified,false,change);assert.notEqual(unverified.submitted,true,change);
  assert.equal(unverified.reserved,false,change);assert.equal(writeCount,1,change);
}
assert.equal(source.includes('.click('),false);assert.equal(source.includes('dispatchEvent'),false);
console.log('library API protocol, RSA PKCS1 v1.5 / AES CBC ZeroPadding, owner, coverage and unknown write scenarios passed');
