// 固定同源问卷传输。页面会话只在WebKit内部使用，返回值不含认证凭据。
if (location.origin !== 'https://wj.sjtu.edu.cn') return JSON.stringify({error:'请先打开交大问卷并完成登录。',category:'authentication'});
const routes = {
  create:['POST','/manage/questionnaire/created?archive=0'],
  metadata:['GET',`/manage/questionnaire/created/${request.questionnaire_id}/get`],
  questions:['GET',`/manage/questionnaire/created/${request.questionnaire_id}/questions`],
  save_metadata:['PUT',`/manage/questionnaire/created/${request.questionnaire_id}/update`],
  save_questions:['PUT',`/manage/questionnaire/created/${request.questionnaire_id}/questions`],
  release:['POST',`/manage/questionnaire/created/${request.questionnaire_id}/release`]
};
const route=routes[request.action];
if (!route || (request.action!=='create' && (!Number.isInteger(request.questionnaire_id)||request.questionnaire_id<1)))
  return JSON.stringify({error:'问卷请求格式无效。',category:'invalid_params'});
const cookie=document.cookie.split(';').map(x=>x.trim()).find(x=>x.startsWith('sjtu_token='));
if (!cookie) return JSON.stringify({error:'问卷会话未登录，请在官方页面完成登录。',category:'authentication'});
const token=decodeURIComponent(cookie.slice('sjtu_token='.length));
const timer=new AbortController();const timeout=setTimeout(()=>timer.abort(),18000);
try {
  const response=await fetch('/api/v1'+route[1],{method:route[0],credentials:'same-origin',redirect:'error',signal:timer.signal,
    headers:{'Accept':'application/json','Content-Type':'application/json','auth':token},
    ...(request.body!==undefined?{body:JSON.stringify(request.body)}:{})});
  if (!response.ok) return JSON.stringify({error:response.status===401||response.status===403?'问卷会话需要重新认证。':'问卷平台接口请求失败。',category:response.status===401||response.status===403?'authentication':'execution'});
  const payload=await response.json();
  if (!payload || payload.success===false || (payload.code && payload.code!==0))
    return JSON.stringify({error:'问卷平台拒绝了本次操作，请回读核对；写操作不会自动重发。',category:'execution'});
  // 仅取业务字段；不返回服务端headers、错误原文或认证响应。
  const pick=(obj,keys)=>Object.fromEntries(keys.filter(k=>obj[k]!==undefined).map(k=>[k,obj[k]]));
  let data=payload.data;
  if (request.action==='metadata') data=pick(data,['id','name','description','attachment_ids','permission','setting','status','submit_count','alias','row_count']);
  if (request.action==='questions') data=data.map(q=>pick(q,['id','title','description','hint','type','row','col','width','option','required','visible_logic','deleted']));
  return JSON.stringify({status:'ok',data});
} catch (_) {
  return JSON.stringify({error:'问卷请求未确认完成，请回读服务器状态；写操作不要自动重发。',category:'execution'});
} finally {clearTimeout(timeout);}
