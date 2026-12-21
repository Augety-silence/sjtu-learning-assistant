import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
const timeout = globalThis.setTimeout;
globalThis.setTimeout = (fn, delay, ...args) => timeout(fn, delay === 1000 ? 0 : delay, ...args);
const module = readFileSync(new URL('../sjtu_learning_assistant/campus_web_session.py',import.meta.url),'utf8');
const source = module.match(/LIBRARY_SSO_ENTRY_SCRIPT = r"""([\s\S]*?)"""/)[1];
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
const run = new AsyncFunction('request','location','fetch','sessionStorage',source);
const response = value => new Response(JSON.stringify(value),{headers:{'content-type':'application/json'}});
let calls=[],assigned=[],saved=[],cleared=[];
const stateEqual=(actual,expected)=>{
  const {probe,...state}=actual;const {probe:expectedProbe,...expectedState}=expected;assert.deepEqual(state,expectedState);if(expectedProbe)for(const [key,value] of Object.entries(expectedProbe))assert.equal(probe[key],value);
  for(const [key,value] of Object.entries(probe||{})){
    if(key==='identity_cookie_code')assert.equal(Number.isInteger(value)&&value>=0&&value<=9999,true);
    else assert.equal(['identity_token_present','identity_token_rejected','identity_cookie_attempted','stale_browser_state_cleared','stage','result','http_status','service_code','retry_after_seconds'].includes(key),true);
  }
};
const location={origin:'https://libseat.sjtu.edu.cn',href:'https://libseat.sjtu.edu.cn/',assign:target=>assigned.push(target)};
const execute=async (user,address,allow_login=true)=>JSON.parse(await run({allow_login},location,async (path,options)=>{
  calls.push(path);assert.equal(options.credentials,'same-origin');assert.equal(options.redirect,'error');
  if ('token' in options.headers) assert.equal(options.headers.token,'fixture-lib-token');
  return response(path==='/ic-web/auth/userInfo'?user:address);
},{getItem:key=>key==='userInfo'?JSON.stringify({token:'fixture-lib-token'}):'true',setItem:(key,value)=>{if(key==='userInfo')saved.push(JSON.parse(value));else assert.equal(value,'true');},removeItem:key=>cleared.push(key)}));
stateEqual(await execute({code:0,data:{accNo:42,token:'fixture-lib-token'}}),{state:'signed_in',browser_state_updated:true});
assert.deepEqual(saved,[{accNo:42,token:'fixture-lib-token'}]);
assert.equal(calls.length,1);assert.equal(assigned.length,0);
calls=[];
stateEqual(await execute({code:300},{code:0,data:'https://libseat.sjtu.edu.cn/authcenter/toLoginPage?synthetic=1'}),
  {state:'continuing',address:'https://libseat.sjtu.edu.cn/authcenter/toLoginPage?synthetic=1'});
assert.equal(calls.length,3);assert.equal(assigned.length,0);
assert.equal(new URL('https://x'+calls[2]).searchParams.get('finalAddress'),location.origin);
calls=[];assigned=[];
stateEqual(await execute({code:300},null,false),{state:'needs_login'});
assert.equal(calls.length,2);assert.equal(assigned.length,0);
calls=[];
stateEqual(await execute({code:300},{code:0,data:'https://outside.example/authcenter/toLoginPage'}),
  {state:'probe_failed',probe:{stage:'login_address',result:'invalid_response',http_status:200,service_code:0}});
assert.equal(assigned.length,0);
calls=[];
stateEqual(await execute({code:500},null),
  {state:'probe_failed',probe:{stage:'identity_response',result:'invalid_response',http_status:200,service_code:500}});
assert.equal(calls.length,1);
const wrong=await run({allow_login:true},{origin:'https://jaccount.sjtu.edu.cn'},()=>assert.fail('wrong origin read'));
assert.equal(JSON.parse(wrong),false);
const noToken=JSON.parse(await run({allow_login:false},location,async (path,options)=>{
  assert.equal('token' in options.headers,false);assert.equal(path,'/ic-web/auth/userInfo');
  return response({code:300});
},{getItem:()=>null}));
stateEqual(noToken,{state:'needs_login'});
for (const status of [401,403]) {
  const result=JSON.parse(await run({allow_login:true},location,async path=>path==='/ic-web/auth/userInfo'
    ?new Response('',{status}):response({code:0,data:'https://libseat.sjtu.edu.cn/authcenter/toLoginPage'}),{getItem:()=>null}));
  assert.equal(result.state,'continuing');
}
console.log('9 official library SSO scenarios passed; no account data or booking writes');
let recoveredCalls = [];
let stored=JSON.stringify({token:'old-test-token'});
const storage={getItem:key=>key==='userInfo'?stored:'true',setItem:(key,value)=>{if(key==='userInfo')stored=value;else assert.equal(value,'true');}};
const recovered = JSON.parse(await run({allow_login:true}, location, async (path, options) => {
  recoveredCalls.push([path, options]);
  return response(options.headers.token ? {code:300} : {code:200, data:{accNo:42,token:'new-test-token'}});
}, storage));
stateEqual(recovered,{state:'signed_in',browser_state_updated:true});
assert.deepEqual(JSON.parse(stored),{accNo:42,token:'new-test-token'});
assert.equal(recoveredCalls.length,2);
assert.equal(recoveredCalls.every(([path])=>path==='/ic-web/auth/userInfo'),true);
assert.equal('token' in recoveredCalls[1][1].headers,false);
assert.equal(JSON.stringify(recovered).includes('test-token'),false);
const second=JSON.parse(await run({allow_login:false},location,async (path,options)=>{
  assert.equal(options.headers.token,'new-test-token');
  return response({code:0,data:{accNo:42,token:'new-test-token'}});
},storage));
stateEqual(second,{state:'signed_in',browser_state_updated:false});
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

const staleScenario=async ({allow=true,reject=300,cookieCode=300,fault,hasToken=true}={})=>{
  const values={userInfo:JSON.stringify(hasToken?{token:'old-fixture'}:{}),isLogin:'true',draft:'keep-user-draft'};
  const previous={...values},requests=[],removed=[];
  const result=JSON.parse(await run({allow_login:allow},location,async (path,options)=>{
    requests.push({path,headers:options.headers});
    assert.equal(options.method,undefined);
    if(path.includes('/auth/address')){
      assert.equal('token' in options.headers,false,'login-address must use Cookie-only');
      return response({code:0,data:location.origin+'/authcenter/toLoginPage'});
    }
    if(fault==='network')throw Error('synthetic-private-network');
    if(fault==='rate-limit')return new Response('',{status:429});
    return response({code:options.headers.token?reject:cookieCode});
  },{getItem:key=>values[key]??null,setItem:(key,value)=>values[key]=value,
    removeItem:key=>{if(fault==='storage')throw Error('synthetic-private-storage');removed.push(key);delete values[key];}}));
  assert.equal(JSON.stringify(result).includes('old-fixture'),false);
  assert.equal(JSON.stringify(result).includes('synthetic-private'),false);
  assert.equal(values.draft,'keep-user-draft');
  return {result,values,previous,requests,removed};
};
for(const hasToken of [true,false]){
  const value=await staleScenario({hasToken});
  assert.equal(value.result.state,'continuing');
  assert.deepEqual(value.removed,['userInfo','isLogin']);
  assert.equal(value.result.probe.stale_browser_state_cleared,true);
  assert.equal(value.result.probe.identity_cookie_code,300);
  assert.equal(value.result.probe.identity_token_rejected,hasToken);
  assert.equal(value.requests.length,hasToken?3:2);
}
const readOnly=await staleScenario({allow:false});
assert.equal(readOnly.result.state,'needs_login');
assert.deepEqual(readOnly.values,readOnly.previous);assert.deepEqual(readOnly.removed,[]);
for(const fault of ['network','rate-limit','storage']){
  const value=await staleScenario({fault});
  assert.equal(value.result.state,fault==='storage'?'browser_state_failed':'probe_failed');
  assert.deepEqual(value.values,value.previous);assert.deepEqual(value.removed,[]);
  assert.equal(value.requests.some(item=>item.path.includes('/auth/address')),false);
}
for(const cookieCode of [500,200]){
  const value=await staleScenario({cookieCode});
  assert.equal(value.result.state,'probe_failed');assert.deepEqual(value.values,value.previous);
  assert.equal(value.result.probe.stale_browser_state_cleared,false);
  assert.equal(value.requests.length,2);
}
const verifiedValues={userInfo:JSON.stringify({token:'old-fixture'}),isLogin:'false'};
const verified=JSON.parse(await run({allow_login:true},location,async()=>response({code:0,data:{accNo:42,token:'new-fixture'}}),
  {getItem:key=>verifiedValues[key]??null,setItem:(key,value)=>verifiedValues[key]=value}));
assert.equal(verified.state,'signed_in');assert.equal(verifiedValues.isLogin,'true');
assert.equal(JSON.stringify(verified).includes('new-fixture'),false);
console.log('9 stale-state and Cookie-only recovery regressions passed; drafts and read-only probes preserved');
