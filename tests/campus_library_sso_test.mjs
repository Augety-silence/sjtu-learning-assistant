import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
const timeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, delay, ...args) => timeout(fn, delay === 1000 ? 0 : delay, ...args);
const module = readFileSync(new URL('../sjtu_learning_assistant/campus_web_session.py',import.meta.url),'utf8');
const source = module.match(/LIBRARY_SSO_ENTRY_SCRIPT = r"""([\s\S]*?)"""/)[1];
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
const run = new AsyncFunction('request','location','fetch','sessionStorage',source);
const response = value => new Response(JSON.stringify(value),{headers:{'content-type':'application/json'}});
let calls=[],assigned=[],saved=[];
const location={origin:'https://libseat.sjtu.edu.cn',href:'https://libseat.sjtu.edu.cn/',assign:target=>assigned.push(target)};
const execute=async (user,address,allow_login=true)=>JSON.parse(await run({allow_login},location,async (path,options)=>{
  calls.push(path);assert.equal(options.credentials,'same-origin');assert.equal(options.redirect,'error');
  if ('token' in options.headers) assert.equal(options.headers.token,'fixture-lib-token');
  return response(path==='/ic-web/auth/userInfo'?user:address);
},{getItem:()=>JSON.stringify({token:'fixture-lib-token'}),setItem:(key,value)=>{assert.equal(key,'userInfo');saved.push(JSON.parse(value));}}));
assert.deepEqual(await execute({code:0,data:{accNo:42,token:'fixture-lib-token'}}),{state:'signed_in',browser_state_updated:true});
assert.deepEqual(saved,[{accNo:42,token:'fixture-lib-token'}]);
assert.equal(calls.length,1);assert.equal(assigned.length,0);
calls=[];
assert.deepEqual(await execute({code:300},{code:0,data:'https://libseat.sjtu.edu.cn/authcenter/toLoginPage?synthetic=1'}),
  {state:'continuing',address:'https://libseat.sjtu.edu.cn/authcenter/toLoginPage?synthetic=1'});
assert.equal(calls.length,3);assert.equal(assigned.length,0);
assert.equal(new URL('https://x'+calls[2]).searchParams.get('finalAddress'),location.origin);
calls=[];assigned=[];
assert.deepEqual(await execute({code:300},null,false),{state:'needs_login'});
assert.equal(calls.length,2);assert.equal(assigned.length,0);
calls=[];
assert.deepEqual(await execute({code:300},{code:0,data:'https://outside.example/authcenter/toLoginPage'}),
  {state:'probe_failed',probe:{stage:'login_address',result:'invalid_response',http_status:200,service_code:0}});
assert.equal(assigned.length,0);
calls=[];
assert.deepEqual(await execute({code:500},null),
  {state:'probe_failed',probe:{stage:'identity_response',result:'invalid_response',http_status:200,service_code:500}});
assert.equal(calls.length,1);
const wrong=await run({allow_login:true},{origin:'https://jaccount.sjtu.edu.cn'},()=>assert.fail('wrong origin read'));
assert.equal(JSON.parse(wrong),false);
const noToken=JSON.parse(await run({allow_login:false},location,async (path,options)=>{
  assert.equal('token' in options.headers,false);assert.equal(path,'/ic-web/auth/userInfo');
  return response({code:300});
},{getItem:()=>null}));
assert.deepEqual(noToken,{state:'needs_login'});
for (const status of [401,403]) {
  const result=JSON.parse(await run({allow_login:true},location,async path=>path==='/ic-web/auth/userInfo'
    ?new Response('',{status}):response({code:0,data:'https://libseat.sjtu.edu.cn/authcenter/toLoginPage'}),{getItem:()=>null}));
  assert.equal(result.state,'continuing');
}
console.log('9 official library SSO scenarios passed; no account data or booking writes');
let recoveredCalls = [];
let stored=JSON.stringify({token:'old-test-token'});
const storage={getItem:()=>stored,setItem:(key,value)=>{assert.equal(key,'userInfo');stored=value;}};
const recovered = JSON.parse(await run({allow_login:true}, location, async (path, options) => {
  recoveredCalls.push([path, options]);
  return response(options.headers.token ? {code:300} : {code:200, data:{accNo:42,token:'new-test-token'}});
}, storage));
assert.deepEqual(recovered,{state:'signed_in',browser_state_updated:true});
assert.deepEqual(JSON.parse(stored),{accNo:42,token:'new-test-token'});
assert.equal(recoveredCalls.length,2);
assert.equal(recoveredCalls.every(([path])=>path==='/ic-web/auth/userInfo'),true);
assert.equal('token' in recoveredCalls[1][1].headers,false);
assert.equal(JSON.stringify(recovered).includes('test-token'),false);
const second=JSON.parse(await run({allow_login:false},location,async (path,options)=>{
  assert.equal(options.headers.token,'new-test-token');
  return response({code:0,data:{accNo:42,token:'new-test-token'}});
},storage));
assert.deepEqual(second,{state:'signed_in',browser_state_updated:false});
for(const fault of ['missing-token','long-token','invalid-identity','rejected','storage-write','changed-page']) {
  const previous=JSON.stringify({accNo:41,token:'old-test-token'});let value=previous,writes=0;
  const local={getItem:()=>value,setItem:(_,fresh)=>{if(fault==='storage-write')throw Error('denied');value=fresh;writes++;}};
  const current={origin:location.origin,href:location.href};
  const result=JSON.parse(await run({allow_login:true},current,async (path,options)=>{
    assert.equal(path,'/ic-web/auth/userInfo');assert.equal(options.method,undefined);
    if(fault==='changed-page')current.href+='changed';
    const data={accNo:42,token:'server-test-token'};
    if(fault==='missing-token')delete data.token;
    if(fault==='long-token')data.token='x'.repeat(10000);
    if(fault==='invalid-identity')data.accNo=' ';
    return response({code:fault==='rejected'?500:200,data});
  },local));
  assert.equal(value,previous,fault);assert.equal(writes,0,fault);
  if(['missing-token','long-token','storage-write'].includes(fault)) {
    assert.equal(result.state,'browser_state_failed',fault);assert.equal(result.browser_state_updated,false,fault);
  } else if(['invalid-identity','rejected'].includes(fault)) {
    assert.equal(result.state,'probe_failed',fault);
    assert.equal(result.probe.result,fault==='invalid-identity'?'missing_identity':'invalid_response',fault);
  } else assert.equal(result,false,fault);
  assert.equal(JSON.stringify(result).includes('test-token'),false,fault);
}
console.log('8 verified browser storage synchronization regressions passed; no credentials returned');
