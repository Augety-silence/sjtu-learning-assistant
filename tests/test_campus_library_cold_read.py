"""图书馆第一次读取、原生身份 watchdog 与已核验同页重载的独立回归。"""
import ast
from contextlib import contextmanager
import io
import json
from pathlib import Path
import subprocess
import threading
from types import MethodType, SimpleNamespace
from unittest.mock import Mock

import pytest

from sjtu_learning_assistant import campus_library, campus_web_session
from sjtu_learning_assistant.campus_library import LibraryService
from sjtu_learning_assistant.campus_web import CampusWebError, CampusWebService
from sjtu_learning_assistant.campus_web_session import LIBRARY_SSO_ENTRY_SCRIPT, expire_library_reload
from test_campus_web_macos import library_browser
from test_campus_web_windows import browser as windows_browser


class Clock:
    now = 0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def read_service(tmp_path, monkeypatch, *, signed=True, profile='default'):
    clock = Clock()
    monkeypatch.setattr(campus_library, 'time', clock)
    opened, calls, held = [], [], []
    @contextmanager
    def lease(selected, **kwargs):
        held.append(selected)
        try:yield
        finally:held.pop()
    def status():
        auth = 'signed_in' if signed and opened and clock.now >= .4 else 'unknown'
        return dict(states=[dict(profile=profile, site='library_seat', phase='loaded',
                                host='libseat.sjtu.edu.cn', auth=auth,
                                session=dict(state='saved', cached_cookies=19, encrypted=True))])
    def rpc(site, selected, command, **kwargs):
        assert held == [profile]
        calls.append((site, selected, command, clock.now))
        return dict(status='ready', verified=True, auth_verified=True,
                    items=[dict(booking_id='1234567')])
    child = SimpleNamespace(status=status, profile_lease=lease, rpc=rpc,
                            open=lambda site, selected:opened.append((site, selected)))
    parent = SimpleNamespace(for_site=Mock(return_value=child), open=Mock())
    return LibraryService(tmp_path, lambda:parent), clock, calls, opened, held, parent


@pytest.mark.parametrize('profile', ['default', 'secondary'])
def test_first_cold_query_explicitly_recovers_selected_native_context_once(tmp_path, monkeypatch, profile):
    service, clock, calls, opened, held, parent = read_service(tmp_path, monkeypatch, profile=profile)
    result = service.query(profile=profile)
    assert result['items'] == [dict(booking_id='1234567')]
    assert result['verified'] and result['auth_verified'] and len(calls) == 1
    assert calls[0][0:2] == ('library_seat', profile) and calls[0][3] >= .4
    assert calls[0][2]['operation'] == 'library_request'
    assert opened == [('library_seat', profile)] and not held
    parent.for_site.assert_called_once_with('library_seat', profile)
    parent.open.assert_not_called()


def test_saved_cookie_count_cannot_prove_first_read_or_empty_records(tmp_path, monkeypatch):
    service, clock, calls, opened, held, _ = read_service(tmp_path, monkeypatch, signed=False)
    with pytest.raises(CampusWebError) as error:service.query()
    assert error.value.category == 'not_ready' and 24 <= clock.now < 25
    assert not calls and opened == [('library_seat', 'default')] and not held


def test_cancelled_first_read_releases_profile_without_business_request(tmp_path, monkeypatch):
    service, clock, calls, opened, held, _ = read_service(tmp_path, monkeypatch, signed=False)
    with pytest.raises(CampusWebError) as error:service.query(cancel_check=lambda:clock.now >= .2)
    assert error.value.category == 'cancelled' and not calls and not held
    assert opened == [('library_seat', 'default')]


def test_real_native_rate_limit_prevents_explicit_recovery_and_business_request(tmp_path):
    web = SimpleNamespace(status=lambda:dict(states=[dict(profile='default', site='library_seat',
        phase='loaded', host='libseat.sjtu.edu.cn', auth='unknown',
        library_probe=dict(result='rate_limited', retry_after_seconds=17))]), open=Mock(), rpc=Mock())
    service = LibraryService(tmp_path, lambda:web)
    with pytest.raises(CampusWebError) as error:service.query()
    assert error.value.category == 'rate_limited' and error.value.retry_after_seconds == 17
    web.open.assert_not_called();web.rpc.assert_not_called()


def test_explicit_cold_recovery_waits_through_official_sso_for_first_service_read(tmp_path, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(campus_library, 'time', clock)
    def status():
        if clock.now == 0:
            return dict(states=[dict(profile='default', site='library_seat', phase='loaded',
                host='libseat.sjtu.edu.cn', auth='unknown')])
        return dict(states=[dict(profile='default', site='library_seat',
            phase='authenticating' if clock.now < .4 else 'loaded',
            host='jaccount.sjtu.edu.cn' if clock.now < .4 else 'libseat.sjtu.edu.cn',
            auth='needs_login' if clock.now < .4 else 'signed_in')])
    web = SimpleNamespace(status=status, open=Mock(), rpc=Mock(return_value=dict(status='ready', items=[])))
    assert LibraryService(tmp_path, lambda:web).query()['status'] == 'ready'
    assert clock.now >= .4
    web.open.assert_called_once_with('library_seat', 'default');web.rpc.assert_called_once()


@pytest.mark.parametrize('already_pending', [False, True])
def test_shared_cold_query_windows_open_coalesces_own_pending_probe(tmp_path, monkeypatch, already_pending):
    clock = Clock()
    monkeypatch.setattr(campus_library, 'time', clock)
    native = windows_browser()
    native.site = 'library_seat';native.auth = 'unknown'
    native.web.Source = 'https://libseat.sjtu.edu.cn/'
    pending, opened = [], []
    native.evaluate_fixed = lambda source, args, callback, **kwargs:pending.append((args, callback))
    if already_pending:native.probe_status()
    def status():
        if opened and pending and clock.now >= .1 and native.auth != 'signed_in':
            pending[0][1](json.dumps(dict(state='signed_in', browser_state_updated=False)), None)
        return dict(states=[dict(profile='default', site=native.site, phase=native.phase,
                               host='libseat.sjtu.edu.cn', auth=native.auth)])
    def open_site(site, profile):
        opened.append((site, profile));native.handle(dict(command='open', site=site))
    def rpc(site, profile, command, **kwargs):
        assert native.auth == 'signed_in' and command['operation'] == 'library_request'
        return dict(status='ready', verified=True, items=[dict(booking_id='1234567')])
    web = SimpleNamespace(status=status, open=open_site, rpc=Mock(side_effect=rpc))
    result = LibraryService(tmp_path, lambda:web).query()
    assert result['items'] == [dict(booking_id='1234567')]
    assert opened == [('library_seat', 'default')] and len(pending) == 1
    assert pending[0][0]['allow_login'] is (not already_pending)
    web.rpc.assert_called_once();native.core.Reload.assert_not_called();native.core.Navigate.assert_not_called()


@pytest.fixture
def native(library_browser):
    owner, view, pending = library_browser
    timers, events = [], []
    helper = owner.resume_sso.__func__.__globals__['AppHelper']
    helper.callLater.side_effect = lambda delay, fn, *args:timers.append((delay, lambda:fn(*args)))
    owner.profile = 'default'
    owner.prepare_guided_page = Mock()
    view.isLoading = lambda:False
    def emit(phase, source):
        events.append((phase, source))
        if source == owner.web:
            owner.phase = phase
            if phase in {'opening', 'failed'}:owner.auth = 'unknown'
    owner.emit = emit
    tree = ast.parse((Path(__file__).parents[1]/'sjtu_learning_assistant/campus_web_macos.py').read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'CampusBrowser')
    method = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == 'finish_navigation')
    namespace = owner.resume_sso.__func__.__globals__
    exec(compile(ast.Module(body=[method], type_ignores=[]), '<library-finish>', 'exec'), namespace)
    owner.finish_navigation = MethodType(namespace[method.name], owner)
    delegate = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'CampusWebDelegate')
    start = next(n for n in delegate.body if isinstance(n, ast.FunctionDef) and n.name == 'webView_didStartProvisionalNavigation_')
    exec(compile(ast.Module(body=[start], type_ignores=[]), '<library-start>', 'exec'), namespace)
    begin = lambda navigation:namespace[start.name](SimpleNamespace(owner=owner), view, navigation)
    return SimpleNamespace(owner=owner, view=view, pending=pending, timers=timers, events=events, begin=begin)


def verified_reload(native):
    owner, view = native.owner, native.view
    owner.resume_sso(view)
    native.pending[0][1](json.dumps(dict(state='signed_in', browser_state_updated=True)), None)
    assert owner.auth == 'unknown' and view.reload.call_count == 1
    proof = owner.library_reload_proof
    native.begin(proof['navigation'])
    return proof


def test_verified_identity_same_native_reload_preserves_auth_without_second_probe(native):
    proof = verified_reload(native)
    native.owner.finish_navigation(native.view)
    assert native.owner.auth == 'signed_in'
    assert native.owner.library_auth_probe_url == 'https://libseat.sjtu.edu.cn/'
    assert native.owner.library_reload_proof is None and len(native.pending) == 1
    assert not any(delay == .25 for delay, _ in native.timers)
    native.owner.resume_sso(native.view)
    expire_library_reload(native.owner, proof)
    assert native.owner.auth == 'signed_in' and len(native.pending) == 1


@pytest.mark.parametrize('changed', ['session', 'revision', 'navigation', 'profile', 'site', 'url', 'loading', 'different_native_navigation', 'no_start'])
def test_verified_reload_never_transfers_identity_across_changed_context(native, changed):
    owner = native.owner
    owner.resume_sso(native.view)
    native.pending[0][1](json.dumps(dict(state='signed_in', browser_state_updated=True)), None)
    proof = owner.library_reload_proof
    if changed != 'no_start':native.begin(object() if changed == 'different_native_navigation' else proof['navigation'])
    if changed == 'session':owner.session_generation += 1
    if changed == 'revision':owner.sso_revision += 1
    if changed == 'navigation':owner.navigation_generation += 1
    if changed == 'profile':owner.profile = 'secondary'
    if changed == 'site':owner.site = 'meeting'
    if changed == 'url':native.view.URL = lambda:SimpleNamespace(absoluteString=lambda:'https://libseat.sjtu.edu.cn/#other')
    if changed == 'loading':native.view.isLoading = lambda:True
    owner.finish_navigation(native.view)
    assert owner.auth != 'signed_in' and owner.library_auth_probe_url is None
    assert owner.library_reload_proof is None and len(native.pending) == 1
    assert any(delay == .25 for delay, _ in native.timers)


def test_loaded_without_server_reload_proof_remains_unverified(native):
    native.owner.library_auth_probe_url = 'https://libseat.sjtu.edu.cn/'
    native.owner.finish_navigation(native.view)
    assert native.owner.auth == 'unknown' and native.owner.library_auth_probe_url is None
    assert any(delay == .25 for delay, _ in native.timers)


def test_reload_that_never_finishes_has_own_bounded_watchdog(native):
    proof = verified_reload(native)
    expire_library_reload(native.owner, proof)
    assert native.owner.auth == 'unknown' and native.owner.phase == 'failed'
    assert native.owner.library_probe['stage'] == 'native_timeout'
    assert native.owner.library_reload_proof is None
    native.owner.finish_navigation(native.view)
    assert native.owner.auth != 'signed_in'


def test_library_probe_timeout_and_old_same_url_callback_cannot_clear_new_probe(native):
    owner = native.owner
    owner.resume_sso(native.view)
    assert native.timers[0][0] == 9
    native.timers[0][1]()
    assert owner.library_sso_pending is None and owner.auth == 'unknown'
    assert owner.library_probe['stage'] == 'native_timeout' and owner.library_probe['callback_received'] is False
    owner.resume_sso(native.view, allow_login=False)
    assert len(native.pending) == 1
    owner.resume_sso(native.view, allow_login=True)
    assert len(native.pending) == 2
    native.pending[0][1](json.dumps(dict(state='continuing', address='https://libseat.sjtu.edu.cn/authcenter/toLoginPage')), None)
    native.view.loadRequest_.assert_not_called()
    assert owner.library_sso_pending is not None and owner.library_probe['result'] == 'pending'
    native.pending[1][1](json.dumps(dict(state='signed_in', browser_state_updated=False)), None)
    assert owner.auth == 'signed_in' and owner.library_probe['result'] == 'signed_in'
    native.timers[-1][1]()
    assert owner.auth == 'signed_in'


def test_library_definitive_rejection_stays_idle_until_new_page_or_explicit_recovery(native, monkeypatch):
    now = SimpleNamespace(value=10)
    monkeypatch.setattr(campus_web_session.time, 'monotonic', lambda:now.value)
    owner = native.owner
    owner.resume_sso(native.view, allow_login=False)
    native.pending[-1][1](json.dumps(dict(state='needs_login')), None)
    owner.resume_sso(native.view, allow_login=False)
    assert len(native.pending) == 1
    owner.navigation_generation += 1
    owner.resume_sso(native.view, allow_login=False)
    assert len(native.pending) == 2
    native.pending[-1][1](json.dumps(dict(state='needs_login')), None)
    now.value = 15
    owner.resume_sso(native.view, allow_login=False)
    assert len(native.pending) == 2
    owner.resume_sso(native.view, allow_login=True)
    assert len(native.pending) == 3


def library_script(**case):
    code = r"""
const vm=require('node:vm');let input='';process.stdin.on('data',x=>input+=x);process.stdin.on('end',async()=>{
const c=JSON.parse(input),calls=[],values={};if(c.token)values.userInfo=JSON.stringify({token:c.token});
const storage={getItem:k=>values[k]??null,setItem:(k,v)=>values[k]=v,removeItem:k=>delete values[k]};
const context={location:{origin:c.origin||'https://libseat.sjtu.edu.cn',href:'https://libseat.sjtu.edu.cn/'},
sessionStorage:storage,AbortController,setTimeout:(fn,ms)=>setTimeout(fn,ms===1000?0:ms),clearTimeout,URL,URLSearchParams,JSON,
fetch:async(path,options)=>{calls.push({path,headers:options.headers});if(c.fetchError)throw Error(c.fetchError);
const body=path.includes('/auth/address')?c.login:c.identity?.[calls.length-1];
return new Response(c.rawBody??JSON.stringify(body),{status:c.status||200,headers:{'content-type':c.contentType||'application/json',...(c.retryAfter?{'retry-after':c.retryAfter}:{})}})}};
const result=await vm.runInNewContext('(async function(request){'+c.script+'})(request)',{...context,request:{allow_login:c.allow!==false}});
process.stdout.write(JSON.stringify({result:JSON.parse(result),calls,values}));});
"""
    completed = subprocess.run(['node', '-e', code], input=json.dumps(dict(case, script=LIBRARY_SSO_ENTRY_SCRIPT)),
                               text=True, capture_output=True, timeout=15)
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout)


def test_library_cookie_recovery_needs_server_identity_and_syncs_only_browser_storage():
    result = library_script(token='synthetic-stale', identity=[dict(code=300),
        dict(code=0, data=dict(accNo='synthetic-identity', token='synthetic-fresh'))])
    assert {k:v for k,v in result['result'].items() if k!='probe'} == dict(state='signed_in', browser_state_updated=True)
    assert len(result['calls']) == 2 and 'token' not in result['calls'][1]['headers']
    assert 'synthetic-' not in json.dumps(result['result'])
    assert json.loads(result['values']['userInfo'])['token'] == 'synthetic-fresh'


@pytest.mark.parametrize('case,reason', [
    (dict(status=429, retryAfter='17'), 'rate_limited'), (dict(status=500), 'http_error'),
    (dict(contentType='text/html'), 'invalid_response'), (dict(rawBody='synthetic-private-body'), 'invalid_response'),
    (dict(fetchError='synthetic-private-error'), 'network_error'), (dict(identity=[dict(code=200, data={})]), 'missing_identity'),
])
def test_library_identity_failure_has_safe_diagnostics_without_false_login(case, reason):
    result = library_script(**dict(dict(identity=[dict(code=300)]), **case))
    assert len(result['calls']) == 1 and result['result']['state'] == 'probe_failed'
    probe = result['result']['probe']
    assert probe['result'] == reason and probe == campus_web_session.sanitize_meeting_probe(probe)
    assert 'synthetic-private' not in json.dumps(result['result'])


@pytest.mark.parametrize('site', ['library_seat', 'library_space', 'meeting', 'questionnaire'])
def test_event_consumer_keeps_library_probe_only_for_library_context(tmp_path, site):
    service = CampusWebService(tmp_path, supported=True)
    probe = dict(stage='native_timeout', result='timeout', token='synthetic-private', address='synthetic-private')
    event = dict(phase='loaded', site=site, host='libseat.sjtu.edu.cn', library_probe=probe)
    process = SimpleNamespace(stdout=io.StringIO(json.dumps(event)+'\n'), poll=lambda:0)
    service.processes['default'] = process
    service._read_events('default', process)
    expected = dict(stage='native_timeout', result='timeout') if site.startswith('library_') else {}
    assert service.states['default'].get('library_probe', {}) == expected
    assert 'synthetic-private' not in json.dumps(service.states['default'])


@pytest.fixture
def refreshing_native(native, tmp_path):
    """执行实际原生恢复方法；控制线程、主线程派发与 Cookie 回调。"""
    owner=native.owner
    source=Path(__file__).parents[1]/'sjtu_learning_assistant/campus_web_macos.py'
    cls=next(node for node in ast.parse(source.read_text()).body if isinstance(node,ast.ClassDef) and node.name=='CampusBrowser')
    method=next(node for node in cls.body if isinstance(node,ast.FunctionDef) and node.name=='refresh_library_sso')
    namespace=owner.resume_sso.__func__.__globals__
    jobs=[];dispatch=[];cookies=[];callbacks=[];existing=[];deleted=[]
    namespace['threading']=SimpleNamespace(Thread=lambda target,**kwargs:SimpleNamespace(start=lambda:jobs.append(target)))
    namespace['AppHelper'].callAfter=lambda function,*args:dispatch.append(lambda:function(*args))
    foundation=namespace['Foundation']
    for name in ('Domain','Path','Name','Value','Secure'):setattr(foundation,'NSHTTPCookie'+name,name.lower())
    foundation.NSHTTPCookie=SimpleNamespace(cookieWithProperties_=lambda properties:dict(properties))
    exec(compile(ast.Module(body=[method],type_ignores=[]),'<native-refresh-library-sso>','exec'),namespace)
    owner.refresh_library_sso=MethodType(namespace[method.name],owner)
    owner.support_root=tmp_path;owner.campus_login_generation=1
    def inject(cookie,callback):cookies.append(cookie);callbacks.append(callback)
    def delete(cookie,callback):deleted.append(cookie);callback()
    owner.store=SimpleNamespace(httpCookieStore=lambda:SimpleNamespace(setCookie_completionHandler_=inject,
        getAllCookies_=lambda callback:callback(existing),deleteCookie_completionHandler_=delete))
    return SimpleNamespace(**vars(native),jobs=jobs,dispatch=dispatch,cookies=cookies,callbacks=callbacks,existing=existing,deleted=deleted)


def test_explicit_mac_recovery_refreshes_latest_shared_cookies_once_before_identity_probe(refreshing_native,monkeypatch):
    native=refreshing_native;owner=native.owner
    rows=[dict(name='JAAuthCookie',domain='jaccount.sjtu.edu.cn',path='/',value='synthetic-current',secure=True,http_only=True)]
    reader=Mock(return_value=rows)
    monkeypatch.setattr(campus_web_session,'saved_sso_rows',reader)
    owner.open_site(owner.site);owner.open_site(owner.site)
    assert len(native.jobs)==1 and not native.pending and owner.library_shared_cookie_restore=='pending'
    owner.probe_status();assert not native.pending
    native.jobs[0]();native.dispatch[0]()
    assert len(native.cookies)==1 and native.cookies[0]['value']=='synthetic-current' and not native.pending
    assert reader.call_args_list[0].args==(owner.support_root,'default',1)
    native.callbacks[0]()
    assert owner.library_shared_cookie_restore=='injected' and len(native.pending)==1
    assert native.pending[0][0]==dict(allow_login=True) and owner.auth=='unknown'
    native.pending[0][1](json.dumps(dict(state='needs_login')),None)
    assert owner.auth=='needs_login' and owner.library_probe['shared_cookie_restore']=='injected'
    assert 'synthetic-current' not in json.dumps(owner.library_probe)
    assert not owner.sso_attempts


@pytest.mark.parametrize('data_changes',[dict(captured_at=0),dict(needs_login=True),dict(disabled=True),dict(generation=2)])
def test_mac_recovery_never_injects_expired_disabled_or_changed_account_shared_cookie(refreshing_native,monkeypatch,data_changes):
    from sjtu_learning_assistant.campus_sso import CampusSSOService
    native=refreshing_native
    data=dict(version=2,cookies={'JAAuthCookie':'synthetic-stale'},captured_at=200000-100,generation=1)
    data.update(data_changes)
    service=SimpleNamespace(lock=threading.RLock(),_read=lambda:data,clock=lambda:200000)
    monkeypatch.setattr(campus_web_session,'saved_sso_rows',lambda root,profile,generation:
        CampusSSOService._browser_session_rows(service,generation=generation))
    native.owner.open_site(native.owner.site);native.jobs[0]();native.dispatch[0]()
    assert not native.cookies and native.owner.library_shared_cookie_restore=='not_available'
    assert len(native.pending)==1 and native.pending[0][0]==dict(allow_login=True)
    assert data['cookies']=={'JAAuthCookie':'synthetic-stale'} and not data.get('renewed')


@pytest.mark.parametrize('changed',['session_generation','navigation_generation','sso_revision','campus_login_generation','profile','site','url'])
def test_mac_shared_cookie_refresh_discards_changed_context_before_injection(refreshing_native,monkeypatch,changed):
    native=refreshing_native;owner=native.owner
    monkeypatch.setattr(campus_web_session,'saved_sso_rows',lambda *args:[dict(name='JAAuthCookie',domain='jaccount.sjtu.edu.cn',path='/',value='synthetic-old-context',secure=True,http_only=True)])
    owner.open_site(owner.site);native.jobs[0]()
    if changed=='url':native.view.URL=lambda:SimpleNamespace(absoluteString=lambda:'https://libseat.sjtu.edu.cn/#new')
    elif changed=='site':owner.site='library_space'
    elif changed=='profile':owner.profile='secondary'
    else:setattr(owner,changed,getattr(owner,changed)+1)
    native.dispatch[0]()
    assert not native.cookies and not native.pending and owner.auth=='unknown'
    assert owner.library_sso_refresh_pending is None


def test_mac_shared_cookie_refresh_timeout_cannot_inject_from_late_worker(refreshing_native,monkeypatch):
    native=refreshing_native
    monkeypatch.setattr(campus_web_session,'saved_sso_rows',lambda *args:[dict(name='JAAuthCookie',domain='jaccount.sjtu.edu.cn',path='/',value='synthetic-late',secure=True,http_only=True)])
    native.owner.open_site(native.owner.site)
    assert native.timers[0][0]==5
    native.timers[0][1]()
    assert native.owner.library_shared_cookie_restore=='timeout' and len(native.pending)==1
    native.jobs[0]();native.dispatch[0]()
    assert not native.cookies and len(native.pending)==1


def test_library_probe_exposes_only_safe_identity_recovery_metadata():
    probe=dict(identity_token_present=True,identity_token_rejected=True,identity_cookie_attempted=True,
        identity_cookie_code=300,stale_browser_state_cleared=True,shared_cookie_restore='not_available',
        token='synthetic-private',address='synthetic-private',userInfo={'accNo':'synthetic-private'})
    clean=campus_web_session.sanitize_meeting_probe(probe)
    assert len(clean)==6 and 'synthetic-private' not in json.dumps(clean)


def test_mac_shared_cookie_record_changed_during_read_cannot_overwrite_current_login(refreshing_native,monkeypatch):
    native=refreshing_native
    rows=[dict(name='JAAuthCookie',domain='jaccount.sjtu.edu.cn',path='/',value='synthetic-replaced',secure=True,http_only=True)]
    monkeypatch.setattr(campus_web_session,'saved_sso_rows',Mock(side_effect=[rows,[]]))
    native.owner.open_site(native.owner.site);native.jobs[0]();native.dispatch[0]()
    assert not native.cookies and native.owner.library_shared_cookie_restore=='failed'
    assert len(native.pending)==1 and native.owner.auth=='unknown'


def test_mac_refresh_removes_only_duplicate_sso_cookie_before_injecting_current_record(refreshing_native,monkeypatch):
    native=refreshing_native
    rows=[dict(name='JAAuthCookie',domain='jaccount.sjtu.edu.cn',path='/',value='synthetic-new',secure=True,http_only=True)]
    monkeypatch.setattr(campus_web_session,'saved_sso_rows',lambda *args:rows)
    cookie=lambda domain,name,path='/':SimpleNamespace(domain=lambda:domain,name=lambda:name,path=lambda:path,value=lambda:'synthetic-old')
    old=cookie('.jaccount.sjtu.edu.cn','JAAuthCookie');current=cookie('jaccount.sjtu.edu.cn','JAAuthCookie')
    native.existing.extend([old,current,cookie('libseat.sjtu.edu.cn','ic-cookie'),
        cookie('jaccount.sjtu.edu.cn','JSESSIONID'),cookie('jaccount.sjtu.edu.cn','JAAuthCookie','/other')])
    native.owner.open_site(native.owner.site);native.jobs[0]();native.dispatch[0]()
    assert native.deleted==[old,current] and len(native.cookies)==1
    assert native.cookies[0]['value']=='synthetic-new' and native.owner.auth=='unknown'


@pytest.mark.parametrize('fault',['none','exception'])
def test_mac_shared_cookie_injection_failure_preserves_unknown_identity(refreshing_native,monkeypatch,fault):
    native=refreshing_native
    rows=[dict(name='JAAuthCookie',domain='jaccount.sjtu.edu.cn',path='/',value='synthetic-valid',secure=True,http_only=True)]
    monkeypatch.setattr(campus_web_session,'saved_sso_rows',lambda *args:rows)
    foundation=native.owner.refresh_library_sso.__func__.__globals__['Foundation']
    foundation.NSHTTPCookie.cookieWithProperties_=Mock(return_value=None) if fault=='none' else Mock(side_effect=RuntimeError('synthetic-private'))
    native.owner.open_site(native.owner.site);native.jobs[0]();native.dispatch[0]()
    assert not native.cookies and native.owner.library_shared_cookie_restore=='failed'
    assert len(native.pending)==1 and native.owner.auth=='unknown'
    assert 'synthetic-private' not in json.dumps(native.owner.library_probe)


@pytest.mark.parametrize('callback_received',[False,True])
def test_cold_read_classifies_verified_server_login_rejection_after_single_bounded_recovery(tmp_path,monkeypatch,callback_received):
    clock=Clock();monkeypatch.setattr(campus_library,'time',clock)
    state=dict(profile='default',site='library_seat',phase='loaded',host='libseat.sjtu.edu.cn',auth='needs_login',
        library_probe=dict(stage='needs_login',result='needs_login',callback_received=callback_received))
    web=SimpleNamespace(status=lambda:dict(states=[state]),open=Mock(),rpc=Mock())
    with pytest.raises(CampusWebError) as error:LibraryService(tmp_path,lambda:web).query()
    assert error.value.category==('authentication' if callback_received else 'not_ready')
    assert clock.now>=24 and web.open.call_count==1
    web.rpc.assert_not_called()


@pytest.mark.parametrize('site',['library_seat','library_space'])
def test_hidden_library_creation_starts_one_readonly_probe_lifecycle_before_surface_mount(site):
    source=Path(__file__).parents[1]/'sjtu_learning_assistant/campus_web_macos.py'
    cls=next(node for node in ast.parse(source.read_text()).body if isinstance(node,ast.ClassDef) and node.name=='CampusBrowser')
    method=next(node for node in cls.body if isinstance(node,ast.FunctionDef) and node.name=='create_window')
    prefs,config,view,scroll=Mock(),Mock(),Mock(),Mock();config.preferences.return_value=prefs
    scheduled=[]
    namespace=dict(WebKit=SimpleNamespace(WKInactiveSchedulingPolicyNone=2,
        WKWebView=SimpleNamespace(alloc=lambda:SimpleNamespace(initWithFrame_configuration_=lambda *args:view))),
        Foundation=SimpleNamespace(NSMakeRect=lambda *args:args),campus_scroll_surface=lambda *args:scroll,
        AppHelper=SimpleNamespace(callLater=lambda seconds,callback,*args:scheduled.append((seconds,callback,args))))
    exec(compile(ast.Module(body=[method],type_ignores=[]),'<hidden-library-lifecycle>','exec'),namespace)
    owner=SimpleNamespace(controlled=True,web=None,store=object(),delegate=object(),views={},site=site,
        scroll_surfaces={},restore_session=Mock(),probe_status=Mock(),probe_started=False,phase='closed')
    assert namespace['create_window'](owner,config=config,show=False) is view
    assert owner.probe_started and scheduled==[(1,owner.probe_status,())]
    scroll.setHidden_.assert_called_once_with(True)
    owner.restore_session.assert_called_once_with()
    assert namespace['create_window'](owner,config=config,show=False) is view
    assert len(scheduled)==1


def test_hidden_continuing_without_finish_starts_readonly_identity_probe_and_publishes_pending(native):
    owner=native.owner;owner.probe_started=True;owner.sso_attempts[owner.site]=1
    owner.library_probe=dict(stage='continuing',result='continuing',elapsed_ms=49,allow_login=True,callback_received=True)
    observed=[];owner.emit=lambda *args:observed.append(dict(owner.library_probe))
    owner.probe_status()
    assert len(native.pending)==1 and native.pending[0][0]==dict(allow_login=False)
    assert observed[-1]['stage']=='native_pending' and observed[-1]['callback_received'] is False
    native.pending[0][1](json.dumps(dict(state='needs_login',probe=dict(identity_cookie_attempted=True,identity_cookie_code=300))),None)
    assert owner.auth=='needs_login' and observed[-1]['stage']=='needs_login'
    for _ in range(3):owner.probe_status()
    assert len(native.pending)==1
    native.view.loadRequest_.assert_not_called();native.view.reload.assert_not_called()


@pytest.mark.parametrize('phase',['closed','clearing','cleared','failed'])
def test_hidden_closed_or_unready_library_loop_never_sends_identity_request(native,phase):
    native.owner.probe_started=True;native.owner.phase=phase
    native.owner.probe_status()
    assert not native.pending
    native.view.loadRequest_.assert_not_called()


def test_stopped_hidden_library_loop_does_not_reschedule(native):
    native.owner.probe_started=True;native.owner.stopping=True
    native.owner.probe_status()
    assert not native.pending and not native.timers


@pytest.mark.parametrize('changed',['session_generation','navigation_generation','sso_revision','url','replace'])
def test_terminal_hidden_identity_is_not_reused_after_context_changes(native,changed):
    owner=native.owner;owner.probe_started=True
    owner.resume_sso(native.view,allow_login=False)
    native.pending[0][1](json.dumps(dict(state='needs_login')),None)
    owner.probe_status();assert len(native.pending)==1
    if changed=='url':native.view.URL=lambda:SimpleNamespace(absoluteString=lambda:'https://libseat.sjtu.edu.cn/#new')
    elif changed=='replace':owner.web=SimpleNamespace(**vars(native.view),view_identity=object())
    else:setattr(owner,changed,getattr(owner,changed)+1)
    owner.probe_status()
    assert len(native.pending)==2 and native.pending[1][0]==dict(allow_login=False)
    native.view.loadRequest_.assert_not_called()


def test_replaced_hidden_view_cannot_publish_old_identity_callback(native):
    owner=native.owner;owner.probe_started=True
    owner.resume_sso(native.view,allow_login=False)
    original_probe=dict(owner.library_probe)
    owner.web=SimpleNamespace(**vars(native.view),view_identity=object())
    native.pending[0][1](json.dumps(dict(state='signed_in',browser_state_updated=False)),None)
    assert owner.auth=='unknown' and owner.library_probe==original_probe
    assert getattr(owner,'library_identity_terminal',None) is None


def test_replaced_hidden_view_never_coalesces_with_old_same_url_pending_probe(native):
    owner=native.owner;owner.probe_started=True
    owner.resume_sso(native.view,allow_login=False)
    replacement=SimpleNamespace(**vars(native.view),view_identity=object());owner.web=replacement
    owner.resume_sso(replacement,allow_login=False)
    assert len(native.pending)==2
    native.pending[0][1](json.dumps(dict(state='signed_in',browser_state_updated=False)),None)
    assert owner.auth=='unknown' and owner.library_sso_pending_view==replacement
    native.pending[1][1](json.dumps(dict(state='signed_in',browser_state_updated=False)),None)
    assert owner.auth=='signed_in' and owner.library_sso_pending_view is None


def test_replaced_hidden_view_does_not_inherit_old_verified_url(native):
    owner=native.owner;owner.probe_started=True
    owner.resume_sso(native.view,allow_login=False)
    native.pending[0][1](json.dumps(dict(state='signed_in',browser_state_updated=False)),None)
    owner.web=SimpleNamespace(**vars(native.view),view_identity=object())
    owner.probe_status()
    assert len(native.pending)==2 and native.pending[1][0]==dict(allow_login=False)
    assert owner.auth=='unknown' and owner.library_auth_probe_url is None


def boot_read_service(tmp_path,monkeypatch,initial,profile='default',ready=True):
    """重放启动事件滞后：乐观opening之后仍可能收到原生closed。"""
    clock=Clock();monkeypatch.setattr(campus_library,'time',clock)
    opened=[];calls=[];held=[]
    @contextmanager
    def lease(selected,**kwargs):
        held.append(selected)
        try:yield
        finally:held.pop()
    def status():
        row=dict(profile=profile,site='library_seat',host='libseat.sjtu.edu.cn',phase='closed',auth='unknown',
            session=dict(cached_cookies=19,encrypted=True))
        if clock.now<.1 or not ready:
            if initial=='absent':return dict(states=[])
            if initial=='old_site':row.update(site='portal',phase='loaded',host='my.sjtu.edu.cn',auth='signed_in')
        elif clock.now<.2:row.update(phase='opening',host='')
        elif clock.now<.4:pass
        elif clock.now<.6:row.update(phase='opening')
        elif clock.now<.8:row.update(phase='authenticating',host='jaccount.sjtu.edu.cn',auth='needs_login')
        elif clock.now<.9:row.update(phase='loaded')
        else:row.update(phase='loaded',auth='signed_in')
        return dict(states=[row])
    def rpc(site,selected,command,**kwargs):
        assert held==[profile] and selected==profile
        assert clock.now>=.9 and status()['states'][0]['auth']=='signed_in'
        calls.append((site,selected,command,clock.now))
        return dict(status='ready',verified=True,auth_verified=True,items=[dict(booking_id='1234567')])
    web=SimpleNamespace(status=status,profile_lease=lease,rpc=Mock(side_effect=rpc),
        open=lambda site,selected:opened.append((site,selected)))
    return LibraryService(tmp_path,lambda:web),web,clock,opened,calls,held


@pytest.mark.parametrize('initial',['absent','closed','old_site'])
@pytest.mark.parametrize('profile',['default','secondary'])
@pytest.mark.parametrize('action',['bookings','availability','reconcile'])
def test_one_cold_read_waits_through_closed_and_sso_without_early_rpc_or_second_open(tmp_path,monkeypatch,initial,profile,action):
    service,web,clock,opened,calls,held=boot_read_service(tmp_path,monkeypatch,initial,profile)
    result=service._call(profile,action,dict(date='2026-12-21',booking_id='1234567',start_time='10:00',end_time='10:30'))
    assert result['status']=='ready' and result['verified'] and result['auth_verified']
    assert result['items']==[dict(booking_id='1234567')]
    assert len(calls)==1 and calls[0][0:2]==('library_seat',profile) and calls[0][3]>=.9
    assert opened==[('library_seat',profile)] and not held
    assert calls[0][2]['action']==action


@pytest.mark.parametrize('initial',['absent','closed'])
def test_cold_absent_or_closed_timeout_never_sends_business_rpc_or_claims_empty(tmp_path,monkeypatch,initial):
    service,web,clock,opened,calls,held=boot_read_service(tmp_path,monkeypatch,initial,ready=False)
    with pytest.raises(CampusWebError) as error:service.query()
    assert error.value.category=='not_ready' and 24<=clock.now<25
    assert opened==[('library_seat','default')] and not calls and not held
    web.rpc.assert_not_called()


def test_cold_closed_cancellation_releases_profile_without_business_rpc(tmp_path,monkeypatch):
    service,web,clock,opened,calls,held=boot_read_service(tmp_path,monkeypatch,'closed',ready=False)
    with pytest.raises(CampusWebError) as error:service.query(cancel_check=lambda:clock.now>=.2)
    assert error.value.category=='cancelled' and .2<=clock.now<1
    assert opened==[('library_seat','default')] and not calls and not held
    web.rpc.assert_not_called()


def existing_sso_read_service(tmp_path,monkeypatch,profile='default',ready=True,phase='authenticating'):
    """查询开始前同目标窗口已跳到官方 SSO，不由本次查询重新打开。"""
    clock=Clock();monkeypatch.setattr(campus_library,'time',clock)
    held=[];calls=[]
    @contextmanager
    def lease(selected,**kwargs):
        held.append(selected)
        try:yield
        finally:held.pop()
    def status():
        row=dict(profile=profile,site='library_seat',phase=phase,
            host='jaccount.sjtu.edu.cn',auth='needs_login')
        if ready and clock.now>=.2:row.update(phase='loaded',host='libseat.sjtu.edu.cn',auth='unknown')
        if ready and clock.now>=.4:row['auth']='signed_in'
        # 另一账户已经就绪也不能代替所选账户的 SSO。
        other='secondary' if profile=='default' else 'default'
        return dict(states=[dict(profile=other,site='library_seat',phase='loaded',
            host='libseat.sjtu.edu.cn',auth='signed_in'),row])
    def rpc(site,selected,command,**kwargs):
        assert held==[profile] and selected==profile and clock.now>=.4
        calls.append((site,selected,command,clock.now))
        return dict(status='ready',verified=True,auth_verified=True,items=[dict(booking_id='1234567')])
    web=SimpleNamespace(status=status,profile_lease=lease,open=Mock(),rpc=Mock(side_effect=rpc))
    return LibraryService(tmp_path,lambda:web),web,clock,calls,held


@pytest.mark.parametrize('profile',['default','secondary'])
@pytest.mark.parametrize('action',['bookings','availability','reconcile'])
@pytest.mark.parametrize('phase',['opening','loaded','authenticating'])
def test_existing_official_sso_read_waits_for_selected_account_and_sends_one_rpc_without_open(tmp_path,monkeypatch,profile,action,phase):
    service,web,clock,calls,held=existing_sso_read_service(tmp_path,monkeypatch,profile,phase=phase)
    result=service._call(profile,action,{})
    assert result['status']=='ready' and result['verified'] and result['auth_verified']
    assert result['items']==[dict(booking_id='1234567')]
    assert .4<=clock.now<1 and len(calls)==1 and calls[0][0:2]==('library_seat',profile)
    assert calls[0][2]['action']==action and not held
    web.open.assert_not_called();web.rpc.assert_called_once()


@pytest.mark.parametrize('profile',['default','secondary'])
@pytest.mark.parametrize('action',['bookings','availability','reconcile'])
def test_existing_official_sso_timeout_never_opens_or_sends_business_rpc(tmp_path,monkeypatch,profile,action):
    service,web,clock,calls,held=existing_sso_read_service(tmp_path,monkeypatch,profile,ready=False)
    with pytest.raises(CampusWebError) as error:service._call(profile,action,{})
    assert error.value.category=='not_ready' and 24<=clock.now<25 and not calls and not held
    web.open.assert_not_called();web.rpc.assert_not_called()


@pytest.mark.parametrize('profile',['default','secondary'])
@pytest.mark.parametrize('action',['bookings','availability','reconcile'])
def test_existing_official_sso_cancel_releases_profile_without_open_or_business_rpc(tmp_path,monkeypatch,profile,action):
    service,web,clock,calls,held=existing_sso_read_service(tmp_path,monkeypatch,profile,ready=False)
    with pytest.raises(CampusWebError) as error:
        service._call(profile,action,{},cancel_check=lambda:clock.now>=.2)
    assert error.value.category=='cancelled' and .2<=clock.now<1 and not calls and not held
    web.open.assert_not_called();web.rpc.assert_not_called()


@pytest.mark.parametrize('host',['example.com','jaccount.sjtu.edu.cn.example.com','libspace.sjtu.edu.cn'])
def test_existing_sso_wait_does_not_accept_other_hosts(tmp_path,monkeypatch,host):
    clock=Clock();monkeypatch.setattr(campus_library,'time',clock)
    web=SimpleNamespace(status=lambda:dict(states=[dict(profile='default',site='library_seat',
        phase='authenticating',host=host,auth='needs_login')]),open=Mock(),rpc=Mock())
    assert LibraryService(tmp_path,lambda:web)._wait_for_read_auth(web,'default') is False
    assert clock.now==0
    web.open.assert_not_called();web.rpc.assert_not_called()
