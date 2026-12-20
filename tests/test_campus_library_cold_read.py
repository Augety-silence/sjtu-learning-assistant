"""图书馆第一次读取、原生身份 watchdog 与已核验同页重载的独立回归。"""
import ast
from contextlib import contextmanager
import io
import json
from pathlib import Path
import subprocess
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


def test_library_failed_probe_cooldown_expires_and_new_navigation_recovers(native, monkeypatch):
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
    assert len(native.pending) == 3


def library_script(**case):
    code = r"""
const vm=require('node:vm');let input='';process.stdin.on('data',x=>input+=x);process.stdin.on('end',async()=>{
const c=JSON.parse(input),calls=[],values={};if(c.token)values.userInfo=JSON.stringify({token:c.token});
const storage={getItem:k=>values[k]??null,setItem:(k,v)=>values[k]=v};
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
    assert result['result'] == dict(state='signed_in', browser_state_updated=True)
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
