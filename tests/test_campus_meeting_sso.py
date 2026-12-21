"""会议室官网 SSO、独立原生上下文与只读认证等待。"""
from copy import deepcopy
from contextlib import contextmanager
import ast
import io
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from sjtu_learning_assistant import campus_facilities
from sjtu_learning_assistant.campus_facilities import CampusFacilitiesService
from sjtu_learning_assistant.campus_web import CampusWebError
from sjtu_learning_assistant import campus_web_session
from sjtu_learning_assistant.campus_web import CampusWebService
from sjtu_learning_assistant.campus_web_session import MEETING_SSO_ENTRY_SCRIPT, meeting_sso_address, sanitize_meeting_probe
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
fetch:async(path,opts)=>{calls.push({path,headers:opts.headers});if(c.fetchError)throw Error(c.fetchError);return new Response(c.rawBody??JSON.stringify(path.includes('getUserInfo')?c.identity:c.login),{status:c.status||200,headers:{'content-type':c.contentType||'application/json',...(c.retryAfter?{'retry-after':c.retryAfter}:{})}})}};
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
    assert result['result']['state']=='probe_failed' and len(result['calls'])==1
    assert result['result']['probe']['result'] in {'missing_identity','invalid_response'}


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
    assert result['result']['state']=='probe_failed' and not result['removed']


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
    assert result['status']=='ok' and len(calls)==1 and calls[0]['time']>=.4 and opened==[('meeting','default')]


def test_expired_service_login_resumes_only_selected_business(monkeypatch):
    adapter,clock,calls,opened=service(monkeypatch,lambda c:[dict(state(),auth='needs_login' if c.now<.4 else 'signed_in')])
    assert adapter.dispatch('rooms',{})['status']=='ok'
    assert opened==[('meeting','default')] and len(calls)==1


def test_unknown_auth_timeout_does_not_request_or_claim_empty_success(monkeypatch):
    adapter,clock,calls,opened=service(monkeypatch,lambda c:[dict(state(),auth='unknown')])
    with pytest.raises(CampusWebError) as error:adapter.dispatch('rooms',{})
    assert error.value.category=='not_ready' and 12<=clock.now<13 and not calls


def test_verified_server_login_failure_remains_needs_login_without_business_reads(monkeypatch):
    adapter,clock,calls,opened=service(monkeypatch,lambda c:[dict(state(),auth='needs_login',
        meeting_probe=dict(stage='needs_login',result='needs_login',callback_received=True))])
    result=adapter.dispatch('rooms',{})
    assert result['status']=='needs_login' and not calls and opened==[('meeting','default')]
    assert 12<=clock.now<13


def test_secondary_profile_cannot_inherit_primary_login(monkeypatch):
    adapter,clock,calls,opened=service(monkeypatch,lambda c:[state(),dict(state('secondary'),auth='unknown')])
    with pytest.raises(CampusWebError) as error:adapter.dispatch('rooms',dict(profile='secondary'))
    assert error.value.category=='not_ready' and not calls and opened==[('meeting','secondary')]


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


@pytest.mark.parametrize('case,reason', [
    (dict(status=429,retryAfter='17'), 'rate_limited'),
    (dict(status=500), 'http_error'),
    (dict(contentType='text/plain'), 'invalid_response'),
    (dict(rawBody='synthetic non-json secret'), 'invalid_response'),
    (dict(fetchError='synthetic credential must not escape'), 'network_error'),
])
def test_meeting_unknown_and_http_errors_have_bounded_safe_diagnostics(case,reason):
    result=script(dict(case,identity=dict(code=403)))['result']
    assert result['state']=='probe_failed' and result['probe']['result']==reason
    assert result['probe']==sanitize_meeting_probe(result['probe'])
    assert 'secret' not in json.dumps(result) and 'credential' not in json.dumps(result)
    if reason=='rate_limited':assert result['probe']['retry_after_seconds']==17


def test_meeting_probe_sanitizer_drops_untrusted_fields_and_invalid_values():
    value=dict(stage='identity_response',result='missing_identity',http_status=200,service_code=200,
        callback_received=True,background_execution_enabled=False,token='synthetic-secret',
        address='https://evil.example',native_error_domain='private-credential',elapsed_ms=999999,
        retry_after_seconds=True,native_error_code='invalid',body='private document')
    assert sanitize_meeting_probe(value)==dict(stage='identity_response',result='missing_identity',
        http_status=200,service_code=200,callback_received=True,background_execution_enabled=False)
    assert sanitize_meeting_probe([])=={} and sanitize_meeting_probe(dict(result='invented'))=={}


def test_controlled_hidden_mac_webview_disables_suspension_before_creation():
    tree=ast.parse((Path(__file__).parents[1]/'sjtu_learning_assistant/campus_web_macos.py').read_text())
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='CampusBrowser')
    method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='create_window')
    prefs,config,view=Mock(),Mock(),Mock()
    config.preferences.return_value=prefs
    namespace=dict(WebKit=SimpleNamespace(WKInactiveSchedulingPolicyNone=2,
        WKWebView=SimpleNamespace(alloc=lambda:SimpleNamespace(initWithFrame_configuration_=lambda *args:view))),
        Foundation=SimpleNamespace(NSMakeRect=lambda *args:args),campus_scroll_surface=lambda *args:Mock())
    exec(compile(ast.Module(body=[method],type_ignores=[]),'<hidden-meeting-webview>','exec'),namespace)
    owner=SimpleNamespace(controlled=True,web=None,store=object(),delegate=object(),views={},
        scroll_surfaces={},restore_session=Mock())
    assert namespace['create_window'](owner,config=config,show=False) is view
    prefs.setInactiveSchedulingPolicy_.assert_called_once_with(2)
    assert owner.meeting_background_execution is True and owner.web is view
    owner.restore_session.assert_called_once_with()


@pytest.mark.parametrize('platform',['macos','windows'])
def test_meeting_watchdog_releases_only_own_probe_and_late_callback_is_ignored(platform,library_browser):
    pending,timers=[],[]
    if platform=='macos':
        owner,view,_=library_browser
        view.URL=lambda:SimpleNamespace(absoluteString=lambda:'https://scseat.sjtu.edu.cn/')
        view.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_=lambda source,args,*rest:pending.append(rest[-1])
        helper=owner.resume_sso.__func__.__globals__['AppHelper']
        helper.callLater.side_effect=lambda delay,fn,*args:timers.append((delay,lambda:fn(*args)))
        resume=lambda **kwargs:owner.resume_sso(view,**kwargs)
        navigate=view.loadRequest_
    else:
        owner=browser();owner.web.Source='https://scseat.sjtu.edu.cn/'
        owner.evaluate_fixed=lambda source,args,callback,**kwargs:pending.append(callback)
        owner.schedule=lambda delay,fn:timers.append((delay,fn))
        resume=owner.resume_sso;navigate=owner.core.Navigate
    owner.site='meeting';resume()
    assert owner.meeting_probe['result']=='pending' and len(pending)==1
    assert timers[0][0]==9
    timers[0][1]()
    assert owner.library_sso_pending is None and owner.auth=='unknown'
    assert owner.meeting_probe['stage']=='native_timeout' and owner.meeting_probe['callback_received'] is False
    resume(allow_login=False)
    assert len(pending)==1  # 失败冷却，周期探测不能紧接着重发。
    resume(allow_login=True)
    assert len(pending)==2 and owner.meeting_probe['result']=='pending'
    pending[0](json.dumps(dict(state='continuing',address=ADDRESS)),None)
    navigate.assert_not_called()
    assert owner.library_sso_pending is not None and owner.meeting_probe['result']=='pending'
    pending[1](json.dumps(dict(state='signed_in',browser_state_updated=False)),None)
    assert owner.auth=='signed_in' and owner.meeting_probe['result']=='signed_in'
    timers[-1][1]()
    assert owner.auth=='signed_in'


@pytest.mark.parametrize('site',['meeting','questionnaire'])
@pytest.mark.parametrize('probe',[dict(stage='native_timeout',result='timeout',token='synthetic-secret'),
                                 dict(stage='invented',result='invented',token='synthetic-secret')])
def test_parent_event_consumer_retains_only_meeting_safe_probe(tmp_path,site,probe):
    service=CampusWebService(tmp_path,supported=True)
    event=dict(phase='loaded',site=site,host='scseat.sjtu.edu.cn' if site=='meeting' else 'wj.sjtu.edu.cn',
               meeting_probe=probe)
    process=SimpleNamespace(stdout=io.StringIO(json.dumps(event)+'\n'),poll=lambda:0)
    service.processes['default']=process
    service._read_events('default',process)
    result=service.states['default']
    expected=sanitize_meeting_probe(probe) if site=='meeting' else {}
    assert result.get('meeting_probe',{})==expected
    assert 'synthetic-secret' not in json.dumps(result)


def test_meeting_probe_cooldown_expires_and_needs_login_is_not_permanent(monkeypatch):
    clock=SimpleNamespace(now=10)
    monkeypatch.setattr(campus_web_session.time,'monotonic',lambda:clock.now)
    owner=SimpleNamespace()
    identity=campus_web_session.begin_meeting_probe(owner,False)
    campus_web_session.finish_meeting_probe(owner,identity,dict(state='needs_login'),None)
    assert not campus_web_session.meeting_probe_due(owner)
    clock.now=15
    assert campus_web_session.meeting_probe_due(owner)
    identity=campus_web_session.begin_meeting_probe(owner,False)
    campus_web_session.finish_meeting_probe(owner,identity,dict(state='signed_in'),None)
    assert campus_web_session.meeting_probe_due(owner)


def test_native_error_diagnostic_excludes_localized_description_and_error_text():
    owner=SimpleNamespace()
    identity=campus_web_session.begin_meeting_probe(owner,True)
    error=SimpleNamespace(domain=lambda:'WKErrorDomain',code=lambda:5,
                          localizedDescription=lambda:'synthetic-secret private token')
    assert campus_web_session.finish_meeting_probe(owner,identity,{},error)
    assert owner.meeting_probe['native_error_domain']=='WKErrorDomain'
    assert owner.meeting_probe['native_error_code']==5
    assert 'synthetic-secret' not in json.dumps(owner.meeting_probe)


def test_service_propagates_real_probe_rate_limit_without_business_request(monkeypatch):
    adapter,clock,calls,opened=service(monkeypatch,lambda c:[dict(state(),auth='unknown',
        meeting_probe=dict(stage='identity_request',result='rate_limited',retry_after_seconds=17))])
    with pytest.raises(CampusWebError) as error:adapter.dispatch('rooms',{})
    assert error.value.category=='rate_limited' and error.value.retry_after_seconds==17 and not calls and not opened


@pytest.mark.parametrize('platform',['macos','windows'])
def test_new_meeting_navigation_allows_one_probe_during_previous_page_cooldown(platform,library_browser):
    pending=[]
    if platform=='macos':
        owner,view,_=library_browser
        view.URL=lambda:SimpleNamespace(absoluteString=lambda:'https://scseat.sjtu.edu.cn/')
        view.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_=lambda source,args,*rest:pending.append(rest[-1])
        resume=lambda:owner.resume_sso(view,allow_login=False)
    else:
        owner=browser();owner.web.Source='https://scseat.sjtu.edu.cn/'
        owner.evaluate_fixed=lambda source,args,callback,**kwargs:pending.append(callback)
        owner.schedule=Mock()
        resume=lambda:owner.resume_sso(allow_login=False)
    owner.site='meeting';resume()
    pending[-1](json.dumps(dict(state='needs_login')),None)
    resume();assert len(pending)==1
    owner.navigation_generation+=1
    resume();resume()
    assert len(pending)==2 and owner.meeting_probe['result']=='pending'

def cold_meeting_service(monkeypatch,initial,profile='default',ready=True):
    clock=Clock();monkeypatch.setattr(campus_facilities,'time',clock)
    held=[];calls=[];opened=[]
    @contextmanager
    def lease(selected,**kwargs):
        held.append(selected)
        try:yield
        finally:held.pop()
    def status():
        row=dict(profile=profile,site='meeting',phase='closed',host='',auth='unknown')
        if clock.now<.1 or not ready:
            if initial=='absent':return dict(states=[])
            if initial=='old_site':row.update(site='canvas',phase='loaded',host='oc.sjtu.edu.cn',auth='signed_in')
            if initial=='jaccount':row.update(phase='authenticating',host='jaccount.sjtu.edu.cn',auth='needs_login')
        elif clock.now<.2:row.update(phase='opening')
        elif clock.now<.3:pass  # 原生 closed 事件迟于父宿主乐观 opening。
        elif clock.now<.4:row.update(phase='opening',host='scseat.sjtu.edu.cn')
        elif clock.now<.5:row.update(phase='authenticating',host='jaccount.sjtu.edu.cn',auth='needs_login')
        elif clock.now<.6:row.update(phase='loaded',host='scseat.sjtu.edu.cn')
        else:row.update(phase='loaded',host='scseat.sjtu.edu.cn',auth='signed_in')
        other='secondary' if profile=='default' else 'default'
        return dict(states=[state(other),row])
    def rpc(site,selected,command,**kwargs):
        assert held==[profile] and selected==profile and clock.now>=.6
        calls.append((site,selected,command,clock.now))
        return dict(status='ok',items=[dict(id='TEST-ROOM',name='测试会议室')],total=1)
    child=SimpleNamespace(status=status,profile_lease=lease,
        open=lambda site,selected:opened.append((site,selected)),rpc=Mock(side_effect=rpc))
    parent=SimpleNamespace(for_site=Mock(return_value=child),open=Mock())
    return CampusFacilitiesService(lambda:parent,session=Mock()),parent,child,clock,calls,opened,held


@pytest.mark.parametrize('profile',['default','secondary'])
@pytest.mark.parametrize('action',['rooms','check','meeting_bookings'])
@pytest.mark.parametrize('initial',['absent','closed','old_site','jaccount'])
def test_meeting_first_read_waits_through_native_closed_and_sso_before_one_rpc(monkeypatch,profile,action,initial):
    adapter,parent,child,clock,calls,opened,held=cold_meeting_service(monkeypatch,initial,profile)
    arguments=dict(profile=profile)
    if action=='check':arguments.update(room='TEST-ROOM',date='2026-12-21',start_time='10:00',end_time='10:30')
    result=adapter.dispatch(action,arguments)
    assert result['status']=='ok' and result['items'][0]['id']=='TEST-ROOM'
    assert len(calls)==1 and calls[0][0:2]==('meeting',profile) and .6<=clock.now<1
    assert calls[0][2]['action']==action and calls[0][2]['operation']=='facilities_request'
    assert opened==([] if initial=='jaccount' else [('meeting',profile)]) and not held
    parent.for_site.assert_called_once_with('meeting',profile);parent.open.assert_not_called()


@pytest.mark.parametrize('profile',['default','secondary'])
@pytest.mark.parametrize('initial',['absent','closed','old_site','jaccount'])
def test_meeting_unready_timeout_never_sends_rpc_or_claims_empty_records(monkeypatch,profile,initial):
    adapter,parent,child,clock,calls,opened,held=cold_meeting_service(monkeypatch,initial,profile,ready=False)
    with pytest.raises(CampusWebError) as error:adapter.dispatch('rooms',dict(profile=profile))
    assert error.value.category=='not_ready' and 12<=clock.now<13 and not calls and not held
    assert opened==([] if initial=='jaccount' else [('meeting',profile)])
    child.rpc.assert_not_called();parent.open.assert_not_called()


@pytest.mark.parametrize('profile',['default','secondary'])
@pytest.mark.parametrize('initial',['absent','closed','old_site','jaccount'])
def test_meeting_cancelled_startup_releases_selected_profile_without_rpc(monkeypatch,profile,initial):
    adapter,parent,child,clock,calls,opened,held=cold_meeting_service(monkeypatch,initial,profile,ready=False)
    with pytest.raises(CampusWebError) as error:
        adapter.dispatch('rooms',dict(profile=profile),cancel_check=lambda:clock.now>=.2)
    assert error.value.category=='cancelled' and .2<=clock.now<1 and not calls and not held
    child.rpc.assert_not_called();parent.open.assert_not_called()
