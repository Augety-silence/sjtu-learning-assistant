import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
const timeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, delay, ...args) => timeout(fn, delay === 1000 ? 0 : delay, ...args);
const module = readFileSync(new URL('../sjtu_learning_assistant/campus_web_session.py',import.meta.url),'utf8');
const source = module.match(/LIBRARY_SSO_ENTRY_SCRIPT = r"""([\s\S]*?)"""/)[1];
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
const run = new AsyncFunction('request','location','fetch','sessionStorage',source);
const response = value => new Response(JSON.stringify(value),{headers:{'content-type':'application/json'}});
let calls=[],assigned=[];
const location={origin:'https://libseat.sjtu.edu.cn',assign:target=>assigned.push(target)};
const execute=async (user,address,allow_login=true)=>JSON.parse(await run({allow_login},location,async (path,options)=>{
  calls.push(path);assert.equal(options.credentials,'same-origin');assert.equal(options.redirect,'error');
  if ('token' in options.headers) assert.equal(options.headers.token,'fixture-lib-token');
  return response(path==='/ic-web/auth/userInfo'?user:address);
},{getItem:()=>JSON.stringify({token:'fixture-lib-token'})}));
assert.deepEqual(await execute({code:0,data:{accNo:42}}),{state:'signed_in'});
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
assert.equal(await execute({code:300},{code:0,data:'https://outside.example/authcenter/toLoginPage'}),false);
assert.equal(assigned.length,0);
calls=[];
assert.equal(await execute({code:500},null),false);assert.equal(calls.length,1);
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
const recovered = JSON.parse(await run({allow_login:true}, location, async (path, options) => {
  recoveredCalls.push([path, options]);
  return response(options.headers.token ? {code:300} : {code:200, data:{accNo:42,token:'renewed-private-token'}});
}, {getItem:()=>JSON.stringify({token:'expired-private-token'})}));
assert.deepEqual(recovered,{state:'signed_in'});
assert.equal(recoveredCalls.length,2);
assert.equal(recoveredCalls.every(([path])=>path==='/ic-web/auth/userInfo'),true);
assert.equal('token' in recoveredCalls[1][1].headers,false);
assert.equal(JSON.stringify(recovered).includes('private-token'),false);
