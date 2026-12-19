import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
const AsyncFunction = Object.getPrototypeOf(async function() {}).constructor;
const scripts = Object.fromEntries(['booking','readonly'].map(kind => [kind,new AsyncFunction('request','location','fetch','localStorage','sessionStorage','addEventListener','removeEventListener','globalThis',
  readFileSync(new URL('../sjtu_learning_assistant/campus_facilities' + (kind === 'booking' ? '_booking' : '') + '_transport.js',import.meta.url),'utf8'))]));
let clock=Date.parse('2026-12-22T00:00:00Z');
const realTimeout=globalThis.setTimeout;
Date.now=()=>clock;
globalThis.setTimeout=(fn,delay,...args)=>realTimeout(()=>{if(delay<=2000)clock+=delay;fn(...args);},delay<=2000?0:delay);
const response=value=>new Response(JSON.stringify(value),{headers:{'Content-Type':'application/json'}});
const storage={getItem:()=>null};
const plan={target:'library_seat',mode:'notify',date:'2026-12-25',start_time:'09:00',end_time:'18:00',duration_minutes:60,preferences:{}};
const invoke=(kind,request,handler,runtime={})=>scripts[kind](request,{origin:kind==='booking'?'https://libseat.sjtu.edu.cn':'https://scseat.sjtu.edu.cn'},handler,storage,storage,()=>{},()=>{},runtime).then(JSON.parse);
let calls=[];let failArea=false;
const handler=async path=>{
  calls.push([path,clock]);
  if(path==='/ic-web/auth/userInfo')return response({code:0,data:{accNo:42}});
  if(path==='/ic-web/seatMenu')return response({code:0,data:[{id:3,name:'闵行主馆',children:[{children:[1,2,3].map(id=>({id,name:'区域'+id}))}]}]});
  assert.match(path,/^\/ic-web\/reserve\?/);
  return response(failArea?{code:-1,message:'请求频繁,请稍后再试'}:{code:0,data:[]});
};
const runtime={};
let result=await invoke('booking',{action:'find',plan,transport_request_id:'a'},handler,runtime);
assert.equal(result.status,'monitoring');assert.equal(result.scan_cursor,1);assert.equal(result.scanned_areas,1);assert.equal(result.total_areas,3);assert.equal(result.has_more,true);
assert.equal(calls.length,3);assert.equal(new URL('https://x'+calls[2][0]).searchParams.get('roomIds'),'1');
for(let i=1;i<calls.length;i++)assert.ok(calls[i][1]-calls[i-1][1]>=1000,'every identity/menu/area request is spaced');
calls=[];result=await invoke('booking',{action:'find',plan:{...plan,scan_cursor:1},transport_request_id:'b'},handler,runtime);
assert.equal(result.scan_cursor,2);assert.equal(new URL('https://x'+calls[2][0]).searchParams.get('roomIds'),'2');
calls=[];failArea=true;result=await invoke('booking',{action:'find',plan:{...plan,scan_cursor:2},transport_request_id:'c'},handler,runtime);
assert.equal(result.status,'failed');assert.equal(result.category,'rate_limited');assert.equal(result.retryable,true);assert.equal('scan_cursor' in result,false);
assert.equal(new URL('https://x'+calls[2][0]).searchParams.get('roomIds'),'3');
const limitedCalls=calls.length;await invoke('booking',{action:'find',plan,transport_request_id:'d'},handler,runtime);assert.equal(calls.length,limitedCalls);
clock+=60000;calls=[];failArea=false;result=await invoke('booking',{action:'find',plan:{...plan,scan_cursor:2},transport_request_id:'e'},handler,runtime);
assert.equal(result.scan_cursor,0);assert.equal(new URL('https://x'+calls[2][0]).searchParams.get('roomIds'),'3');
for(const kind of ['booking','readonly']){
  for(const mode of ['http429','business']){
    const isolated={};let count=0;
    const request=kind==='booking'?{action:'find',plan,transport_request_id:'limit'}:{action:'rooms',date:'2026-12-25',page:1,limit:20,request_id:'limit'};
    result=await invoke(kind,request,async()=>{++count;return mode==='http429'?new Response('',{status:429,headers:{'Retry-After':'120'}}):response({code:-1,message:'请求频繁,请稍后再试'});},isolated);
    assert.equal(result.category,'rate_limited');assert.equal(result.retryable,true);assert.equal(result.retry_after_seconds,mode==='http429'?120:60);
    assert.notEqual(result.status,'needs_input');
    await invoke(kind,request,()=>assert.fail('cooldown contacted official service'),isolated);assert.equal(count,1);
  }
}
result=await invoke('booking',{action:'find',plan,transport_request_id:'rejection'},async()=>response({code:500,message:'业务查询暂不可用'}));
assert.equal(result.category,'rejected');assert.notEqual(result.status,'needs_input');
console.log('9 rate limit, request spacing and persistent-cursor transport scenarios passed; no writes sent');
