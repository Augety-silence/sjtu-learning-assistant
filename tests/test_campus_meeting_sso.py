"""会议室官网 SSO、独立原生上下文与只读认证等待。"""
from copy import deepcopy
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from sjtu_learning_assistant import campus_facilities
from sjtu_learning_assistant.campus_facilities import CampusFacilitiesService
from sjtu_learning_assistant.campus_web import CampusWebError
from sjtu_learning_assistant.campus_web_session import MEETING_SSO_ENTRY_SCRIPT, meeting_sso_address
from test_campus_web_macos import library_browser
from test_campus_web_windows import browser

ADDRESS = ('https://jaccount.sjtu.edu.cn/oauth2/authorize?response_type=code&scope=essential'
           '&redirect_uri=https%3A%2F%2Fscseat.sjtu.edu.cn%2Fssologin')


def script(case):
    code = r"""
const vm=require('node:vm');let input='';process.stdin.on('data',x=>input+=x);
process.stdin.on('end',async()=>{const c=JSON.parse(input),calls=[],values={},removed=[];
const store={getItem:k=>values[k]??null,setItem:(k,v)=>{values[k]=v},removeItem:k=>{removed.push(k);delete values[k]}};
if(c.token)values.token=c.token;
const address=new URL((c.origin||'https://scseat.sjtu.edu.cn')+(c.path||'/pc/home'));
const location={origin:address.origin,pathname:address.pathname,href:address.href};
const context={location,document:{cookie:c.cookie||''},localStorage:store,sessionStorage:store,
AbortController,setTimeout,clearTimeout,URL,URLSearchParams,JSON,
fetch:async(path,opts)=>{calls.push({path,headers:opts.headers});return new Response(JSON.stringify(path.includes('getUserInfo')?c.identity:c.login),{headers:{'content-type':'application/json'}})}};
const result=await vm.runInNewContext('(async function(request){'+c.script+'})(request)',{...context,request:{allow_login:c.allow!==false}});
process.stdout.write(JSON.stringify({result:JSON.parse(result),calls,values,removed}));});
"""
    result = subprocess.run(['node', '-e', code], input=json.dumps(dict(case, script=MEETING_SSO_ENTRY_SCRIPT)),
                            text=True, capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_cookie_is_only_used_after_real_service_identity_succeeds():
    result = script(dict(cookie='JSESSIONID=synthetic-cookie', token='stale', identity=dict(code=200,data=dict(xgh='synthetic-id'))))
    assert result['result'] == dict(state='signed_in', browser_state_updated=True)
    assert result['calls'][0]['path'] == '/web/appt/index/getUserInfo'
    assert result['calls'][0]['headers']['Authorization'] == 'Bearer synthetic-cookie'
    assert result['values']['token'] == 'synthetic-cookie'
    assert 'synthetic-cookie' not in json.dumps(result['result'])


@pytest.mark.parametrize('identity', [dict(code=200,data={}),dict(code=500),None])
def test_cookie_or_loaded_page_cannot_prove_service_login(identity):
    result=script(dict(cookie='JSESSIONID=synthetic-cookie',identity=identity))
    assert result['result'] is False and len(result['calls'])==1


def test_explicit_auth_failure_uses_verified_official_entry_and_clears_only_service_token():
    result=script(dict(token='stale',identity=dict(code=403),login=dict(code=200,data=ADDRESS)))
    assert result['result']==dict(state='continuing',address=ADDRESS)
    assert result['calls'][1]['path']=='/web/sso/sjtuyy/getSsoLoginUrl?url=https%3A%2F%2Fscseat.sjtu.edu.cn'
    assert not result['values'] and result['removed']==['token','token']


@pytest.mark.parametrize('case', [dict(allow=False),dict(path='/ssologin?code=synthetic')])
def test_probe_and_in_progress_callback_do_not_restart_login(case):
    result=script(dict(case,identity=dict(code=403)))
    assert result['result']==dict(state='needs_login') and len(result['calls'])==1


@pytest.mark.parametrize('address', [ADDRESS.replace('jaccount.sjtu.edu.cn','evil.example'),
    ADDRESS.replace('%2Fssologin','%2Fother'), ADDRESS+'&redirect_uri=https://evil.example',
    ADDRESS.replace('response_type=code','response_type=token'), ADDRESS+'#secret',
    ADDRESS.replace('https://jaccount','https://user@jaccount')])
def test_redirect_must_preserve_exact_code_flow_and_official_callback(address):
    assert not meeting_sso_address(address)
    result=script(dict(identity=dict(code=403),login=dict(code=200,data=address)))
    assert result['result'] is False and not result['removed']


def test_other_origin_cannot_read_tokens_or_call_service():
    result=script(dict(origin='https://wj.sjtu.edu.cn'))
    assert result['result'] is False and not result['calls']


@pytest.mark.parametrize('platform', ['macos','windows'])
def test_native_meeting_uses_own_probe_and_authorized_navigation(platform,library_browser):
    pending=[]
    if platform=='macos':
        owner,view,_=library_browser
        view.URL=lambda:SimpleNamespace(absoluteString=lambda:'https://scseat.sjtu.edu.cn/pc/home')
        view.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_=lambda source,args,*rest:pending.append((source,args['request'],rest[-1]))
        resume=lambda:owner.resume_sso(view)
        navigate=view.loadRequest_
    else:
        owner=browser();owner.web.Source='https://scseat.sjtu.edu.cn/pc/home'
        owner.evaluate_fixed=lambda source,args,callback,**kwargs:pending.append((source,args,callback))
        resume=owner.resume_sso;navigate=owner.core.Navigate
    owner.site='meeting';resume()
    assert pending[0][0]==MEETING_SSO_ENTRY_SCRIPT and pending[0][1]['allow_login'] is True
    pending[0][2](json.dumps(dict(state='continuing',address=ADDRESS)),None)
    navigate.assert_called_once_with(ADDRESS)
    assert owner.sso_attempts=={'meeting':1}
    assert owner.auth!='signed_in'


@pytest.mark.parametrize('platform', ['macos','windows'])
def test_native_stale_meeting_probe_cannot_affect_another_business(platform,library_browser):
    if platform=='macos':
        owner,view,pending=library_browser
        view.URL=lambda:SimpleNamespace(absoluteString=lambda:'https://scseat.sjtu.edu.cn/')
        owner.site='meeting';owner.resume_sso(view);callback=pending[-1][1];navigate=view.loadRequest_
    else:
        owner=browser();owner.web.Source='https://scseat.sjtu.edu.cn/';pending=[]
        owner.evaluate_fixed=lambda source,args,callback,**kwargs:pending.append(callback)
        owner.site='meeting';owner.resume_sso();callback=pending[-1];navigate=owner.core.Navigate
    owner.site='questionnaire';callback(json.dumps(dict(state='continuing',address=ADDRESS)),None)
    navigate.assert_not_called();assert not owner.sso_attempts


class Clock:
    def __init__(self):self.now=0
    def monotonic(self):return self.now
    def sleep(self,seconds):self.now+=seconds


def state(profile='default',**changes):
    return dict(profile=profile,site='meeting',phase='loaded',host='scseat.sjtu.edu.cn',auth='signed_in',**changes)


def service(monkeypatch,states,response=None):
    clock=Clock();monkeypatch.setattr(campus_facilities,'time',clock)
    calls=[];opened=[]
    web=SimpleNamespace(status=lambda:dict(states=deepcopy(states(clock))),open=lambda site,profile:opened.append((site,profile)))
    def rpc(site,profile,command,**kwargs):
        calls.append(dict(site=site,profile=profile,command=command,time=clock.now))
        return response(len(calls),clock) if response else dict(status='ok',items=[dict(name='会议室')])
    web.rpc=rpc
    return CampusFacilitiesService(lambda:web,session=Mock()),clock,calls,opened


def test_cold_meeting_waits_for_service_authentication(monkeypatch):
    adapter,clock,calls,opened=service(monkeypatch,lambda c:[dict(state(),auth='unknown' if c.now<.4 else 'signed_in')])
    result=adapter.dispatch('rooms',{})
    assert result['status']=='ok' and len(calls)==1 and calls[0]['time']>=.4 and not opened


def test_expired_service_login_resumes_only_selected_business(monkeypatch):
    adapter,clock,calls,opened=service(monkeypatch,lambda c:[dict(state(),auth='needs_login' if c.now<.4 else 'signed_in')])
    assert adapter.dispatch('rooms',{})['status']=='ok'
    assert opened==[('meeting','default')] and len(calls)==1


def test_unknown_auth_timeout_does_not_request_or_claim_empty_success(monkeypatch):
    adapter,clock,calls,opened=service(monkeypatch,lambda c:[dict(state(),auth='unknown')])
    with pytest.raises(CampusWebError) as error:adapter.dispatch('rooms',{})
    assert error.value.category=='not_ready' and 12<=clock.now<13 and not calls


def test_server_login_failure_remains_needs_login_without_repeated_reads(monkeypatch):
    adapter,clock,calls,opened=service(monkeypatch,lambda c:[dict(state(),auth='needs_login')],lambda n,c:dict(category='authentication'))
    result=adapter.dispatch('rooms',{})
    assert result['status']=='needs_login' and len(calls)==1 and opened==[('meeting','default')]


def test_secondary_profile_cannot_inherit_primary_login(monkeypatch):
    adapter,clock,calls,opened=service(monkeypatch,lambda c:[state(),dict(state('secondary'),auth='unknown')])
    with pytest.raises(CampusWebError) as error:adapter.dispatch('rooms',dict(profile='secondary'))
    assert error.value.category=='not_ready' and not calls and not opened


def test_cancelled_auth_wait_never_sends_business_request(monkeypatch):
    adapter,clock,calls,opened=service(monkeypatch,lambda c:[dict(state(),auth='unknown')])
    with pytest.raises(CampusWebError) as error:adapter.dispatch('rooms',{},cancel_check=lambda:clock.now>=.2)
    assert error.value.category=='cancelled' and not calls


def test_only_read_request_is_repeated_once_after_confirmed_auth(monkeypatch):
    adapter,clock,calls,opened=service(monkeypatch,lambda c:[state()],lambda n,c:dict(category='authentication') if n==1 else dict(status='ok',items=[]))
    assert adapter.dispatch('rooms',{})['status']=='ok' and len(calls)==2
    assert all(row['command']['operation']=='facilities_request' for row in calls)
    assert opened==[('meeting','default')]


def test_query_does_not_take_over_parent_or_other_business_contexts(monkeypatch):
    from contextlib import contextmanager
    clock=Clock();monkeypatch.setattr(campus_facilities,'time',clock)
    held=[]
    @contextmanager
    def lease(profile,**kwargs):
        held.append(profile)
        try:yield
        finally:held.pop()
    def rpc(site,profile,command,**kwargs):
        assert site=='meeting' and held==['secondary']
        return dict(status='ok',items=[dict(name='会议室')])
    child=SimpleNamespace(profile_lease=lease,status=lambda:dict(states=[state('secondary')]),rpc=rpc)
    parent=SimpleNamespace(for_site=Mock(return_value=child),open=Mock(side_effect=AssertionError('parent navigation')))
    result=CampusFacilitiesService(lambda:parent,session=Mock()).dispatch('rooms',dict(profile='secondary'))
    assert result['status']=='ok' and not held
    parent.for_site.assert_called_once_with('meeting','secondary');parent.open.assert_not_called()
