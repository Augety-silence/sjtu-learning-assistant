import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
const timeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, delay, ...args) => timeout(fn, delay <= 2000 ? 0 : delay, ...args);
const source=readFileSync(new URL('../sjtu_learning_assistant/campus_facilities_booking_transport.js',import.meta.url),'utf8');
const run=new (Object.getPrototypeOf(async function(){}).constructor)('request','location','fetch','localStorage','sessionStorage','addEventListener','removeEventListener',source);
const plan={target:'library_seat',mode:'notify',date:new Date(Date.now()+86400000).toISOString().slice(0,10),
  start_time:'09:00',end_time:'12:00',duration_minutes:60,preferences:{},booking_details:{}};
const response=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{'content-type':'application/json'}});
for(const code of [300,302,401,403]) {
  const calls=[];
  const output=JSON.parse(await run({action:'find',plan,transport_request_id:'recover-'+code},
    {origin:'https://libseat.sjtu.edu.cn'},async (path,options)=>{
      calls.push([path,options]);
      if(path==='/ic-web/auth/userInfo') return response(options.headers.token==='expired-private-token'?{code}:{code:200,data:{accNo:42,token:'fresh-private-token'}});
      assert.equal(options.headers.token,'fresh-private-token');
      assert.equal(path,'/ic-web/seatMenu');return response({code:0,data:[]});
    },{getItem:()=>null},{getItem:()=>JSON.stringify({token:'expired-private-token'})},()=>{},()=>{}));
  assert.equal(output.status,'monitoring');assert.equal(output.auth_verified,true);
  assert.equal(calls.filter(([path])=>path==='/ic-web/auth/userInfo').length,2);
  assert.equal(calls.some(([,options])=>options.method==='POST'),false);
  assert.equal(JSON.stringify(output).includes('private-token'),false);
}
for(const fault of ['network','invalid-json','invalid-identity','expired-cookie','storage-denied']) {
  const calls=[];
  const output=JSON.parse(await run({action:'find',plan,transport_request_id:fault},
    {origin:'https://libseat.sjtu.edu.cn'},async (path,options)=>{
      calls.push([path,options]);
      if(fault==='network')throw Error('offline');
      if(fault==='invalid-json')return new Response('<html>maintenance</html>',{headers:{'content-type':'text/html'}});
      if(fault==='expired-cookie')return response({code:300});
      if(fault==='invalid-identity')return response({code:0,data:{token:'fresh-private-token'}});
      if(path==='/ic-web/auth/userInfo')return response({code:0,data:{accNo:42,token:'fresh-private-token'}});
      return response({code:0,data:[]});
    },{getItem:()=>null},{getItem:()=>{if(fault==='storage-denied')throw Error('denied');return JSON.stringify({token:'expired-private-token'});}},()=>{},()=>{}));
  if(fault==='expired-cookie') {assert.equal(output.status,'needs_login');assert.equal(calls.length,2);}
  else if(fault==='storage-denied'){assert.equal(output.status,'monitoring');assert.equal(output.auth_verified,true);}
  else{assert.notEqual(output.status,'needs_login');assert.equal(calls.length,1);}
  assert.equal(calls.some(([,options])=>options.method==='POST'),false);
}
console.log('9 stale token, cookie, identity and no-write recovery scenarios passed');
