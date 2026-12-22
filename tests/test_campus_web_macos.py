"""在受控对象上执行原 Mac 方法，核对只读核验与自动续跳的时序。"""
import ast
import io
import json
from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest

from sjtu_learning_assistant.campus_web import SITES, address_target, navigation_kind


@pytest.fixture
def library_browser():
    tree=ast.parse((Path(__file__).resolve().parents[1]/'sjtu_learning_assistant/campus_web_macos.py').read_text())
    cls=next(node for node in tree.body if isinstance(node,ast.ClassDef) and node.name=='CampusBrowser')
    names={'resume_sso','probe_status','automation','open_site','show_primary'}
    methods=[node for node in cls.body if isinstance(node,ast.FunctionDef) and node.name in names]
    namespace=dict(__name__='sjtu_learning_assistant.campus_web_macos_test',__package__='sjtu_learning_assistant',
        json=json,Path=Path,urlsplit=urlsplit,SITES=SITES,AppHelper=SimpleNamespace(callLater=Mock()),
        Foundation=SimpleNamespace(NSURLRequest=SimpleNamespace(requestWithURL_=lambda url:url),
            NSURL=SimpleNamespace(URLWithString_=lambda url:url)))
    exec(compile(ast.Module(body=methods,type_ignores=[]),'<native-mac-library-sso>','exec'),namespace)
    pending=[]
    view=SimpleNamespace(URL=lambda:SimpleNamespace(absoluteString=lambda:'https://libseat.sjtu.edu.cn/'),
        loadRequest_=Mock(),reload=Mock(),callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_=lambda source,args,frame,world,completed:pending.append((args['request'],completed)))
    owner=SimpleNamespace(web=view,site='library_seat',phase='loaded',auth='unknown',stopping=False,clearing=False,
        rpc_busy=False,session_generation=0,navigation_generation=0,sso_revision=0,sso_attempts={},
        automation_world=object(),emit=Mock(),session_ready=True,controlled=True,placement='hidden',
        window=Mock(),host_container=Mock(),cancel_canvas_connection=Mock())
    namespace['__file__']=str(Path(__file__).resolve().parents[1]/'sjtu_learning_assistant/campus_web_macos.py')
    owner.event_stream=io.StringIO()
    for name in names:setattr(owner,name,MethodType(namespace[name],owner))
    return owner,view,pending


@pytest.mark.parametrize('ending', ['success', 'native_error', 'invalid_response'])
def test_rejected_second_rpc_preserves_first_lock_until_its_own_completion(library_browser, ending):
    owner, view, pending = library_browser
    request = lambda identity: dict(request_id=identity * 32, site='library_seat',
                                  arguments=dict(operation='library_request', action='bookings'))
    owner.automation(request('a'))
    assert owner.rpc_busy and len(pending) == 1
    owner.automation(request('b'))
    assert owner.rpc_busy and len(pending) == 1
    response = json.loads(owner.event_stream.getvalue())
    assert response['request_id'] == 'b' * 32 and response['result']['category'] == 'conflict'
    result = 'invalid-json' if ending == 'invalid_response' else json.dumps(dict(status='ready'))
    error = RuntimeError('synthetic native error') if ending == 'native_error' else None
    pending[0][1](result, error)
    assert not owner.rpc_busy
    assert len(owner.event_stream.getvalue().splitlines()) == 2
    owner.automation(request('c'))
    assert owner.rpc_busy and len(pending) == 2
    pending[0][1](result, error)
    assert owner.rpc_busy and len(owner.event_stream.getvalue().splitlines()) == 2
    pending[1][1](json.dumps(dict(status='ready')), None)
    assert not owner.rpc_busy and len(owner.event_stream.getvalue().splitlines()) == 3


@pytest.mark.parametrize('site', ['library_seat','library_space'])
def test_explicit_same_page_library_open_renews_once_without_showing_hidden_surface(library_browser,site):
    owner,view,pending=library_browser
    owner.site=site
    location=SITES[site][1]
    view.URL=lambda:SimpleNamespace(absoluteString=lambda:location)
    owner.auth='needs_login';owner.sso_attempts[site]=1
    owner.library_auth_probe_url=location;owner.library_state_reload_key=(0,site)
    owner.open_site(site);owner.open_site(site)
    assert len(pending)==1 and pending[0][0]=={'allow_login':True}
    assert owner.auth=='unknown' and owner.library_auth_probe_url is None
    assert owner.library_state_reload_key is None and site not in owner.sso_attempts
    assert owner.placement=='hidden'
    owner.window.makeKeyAndOrderFront_.assert_not_called()
    owner.host_container.setHidden_.assert_not_called()
    address=location.rstrip('/')+'/authcenter/toLoginPage'
    pending[0][1](json.dumps(dict(state='continuing',address=address)),None)
    assert owner.sso_attempts[site]==1
    view.loadRequest_.assert_called_once_with(address)
    owner.probe_status();owner.resume_sso(view)
    assert len(pending)==2 and pending[1][0]=={'allow_login':False}
    pending[1][1](json.dumps(dict(state='needs_login')),None)
    assert len(pending)==2
    view.loadRequest_.assert_called_once_with(address)


@pytest.mark.parametrize('phase,host', [('opening','libseat.sjtu.edu.cn'),('authenticating','jaccount.sjtu.edu.cn'),('loaded','jaccount.sjtu.edu.cn')])
def test_same_page_open_does_not_restart_in_progress_or_real_login(library_browser,phase,host):
    owner,view,pending=library_browser
    owner.phase=phase;owner.auth='needs_login';owner.sso_attempts[owner.site]=1
    view.URL=lambda:SimpleNamespace(absoluteString=lambda:'https://'+host+'/')
    owner.open_site(owner.site)
    assert not pending and owner.auth=='needs_login' and owner.sso_attempts[owner.site]==1
    view.loadRequest_.assert_not_called()
    assert owner.placement=='hidden'


def test_explicit_same_page_open_can_refresh_browser_storage_again(library_browser):
    owner,view,pending=library_browser
    owner.auth='signed_in';owner.sso_attempts[owner.site]=1
    owner.library_state_reload_key=(0,owner.site)
    owner.library_auth_probe_url=str(view.URL().absoluteString())
    owner.open_site(owner.site)
    pending[0][1](json.dumps(dict(state='signed_in',browser_state_updated=True)),None)
    view.reload.assert_called_once_with()
    assert owner.auth=='unknown'


@pytest.mark.parametrize('readonly_state', ['needs_login', 'network_error'])
def test_library_readonly_then_auto_resumes_once_after_pending_probe(library_browser,readonly_state):
    owner,view,pending=library_browser
    owner.probe_status();owner.resume_sso(view);owner.resume_sso(view)
    assert len(pending)==1 and pending[0][0]=={'allow_login':False}
    result=json.dumps({'state':'needs_login'}) if readonly_state=='needs_login' else None
    error=None if readonly_state=='needs_login' else RuntimeError('synthetic-network')
    pending[0][1](result,error)
    assert len(pending)==2 and pending[1][0]=={'allow_login':True}
    assert not owner.sso_attempts and getattr(owner,'library_auth_probe_url',None) is None
    view.loadRequest_.assert_not_called()
    owner.probe_status();owner.resume_sso(view)
    pending[1][1](json.dumps({'state':'continuing','address':'https://libseat.sjtu.edu.cn/authcenter/toLoginPage'}),None)
    assert len(pending)==2 and owner.sso_attempts['library_seat']==1
    view.loadRequest_.assert_called_once_with('https://libseat.sjtu.edu.cn/authcenter/toLoginPage')


@pytest.mark.parametrize('changed', [None, 'session_generation', 'navigation_generation'])
def test_library_recovery_native_callback_preserves_newer_page(library_browser, changed):
    owner,view,pending=library_browser
    owner.auth='needs_login'
    owner.automation(dict(request_id='a'*32,site='library_seat',
                          arguments=dict(operation='facilities_booking_request',action='find')))
    if changed:setattr(owner,changed,getattr(owner,changed)+1)
    pending[0][1](json.dumps(dict(status='monitoring',auth_verified=True)),None)
    result=json.loads(owner.event_stream.getvalue())['result']
    assert owner.auth==('needs_login' if changed else 'signed_in')
    assert result.get('category')==('cancelled' if changed else None)


@pytest.mark.parametrize('changed,operation,expected', [
    ('navigation', 'facilities_request', 'navigation_changed'),
    ('session', 'facilities_request', 'cancelled'),
    ('clearing', 'facilities_request', 'cancelled'),
    ('stopping', 'facilities_request', 'cancelled'),
    ('site', 'facilities_request', 'cancelled'),
    ('host', 'facilities_request', 'cancelled'),
    ('scheme', 'facilities_request', 'cancelled'),
    ('navigation', 'facilities_booking_request', 'cancelled'),
])
def test_space_navigation_recovery_never_accepts_old_native_result(library_browser, changed, operation, expected):
    owner, view, pending = library_browser
    owner.site = 'library_space'
    owner.auth = 'needs_login'
    address = SITES['library_space'][1]
    view.URL = lambda: SimpleNamespace(absoluteString=lambda: address)
    owner.automation(dict(request_id='a' * 32, site=owner.site,
                          arguments=dict(operation=operation, action='spaces')))
    assert owner.rpc_busy and len(pending) == 1
    owner.navigation_generation += 1
    if changed == 'session': owner.session_generation += 1
    elif changed in {'clearing', 'stopping'}: setattr(owner, changed, True)
    elif changed == 'site': owner.site = 'meeting'
    elif changed == 'host': address = 'https://jaccount.sjtu.edu.cn/'
    elif changed == 'scheme': address = address.replace('https:', 'http:')
    pending[0][1](json.dumps(dict(status='ready', auth_verified=True, items=[dict(id='obsolete')])), None)
    result = json.loads(owner.event_stream.getvalue())['result']
    assert result['category'] == expected and 'items' not in result
    assert result.get('retryable', False) is (expected == 'navigation_changed')
    assert owner.auth == 'needs_login' and not owner.rpc_busy
    owner.emit.assert_not_called()


def test_library_readonly_needs_login_does_not_cache_before_later_auto(library_browser):
    owner,view,pending=library_browser
    owner.probe_status();pending[0][1](json.dumps({'state':'needs_login'}),None)
    assert owner.auth=='needs_login' and getattr(owner,'library_auth_probe_url',None) is None
    owner.resume_sso(view)
    assert len(pending)==2 and pending[1][0]=={'allow_login':True} and not owner.sso_attempts


def test_library_readonly_signed_in_discards_waiting_auto(library_browser):
    owner,view,pending=library_browser
    owner.probe_status();owner.resume_sso(view);pending[0][1](json.dumps({'state':'signed_in'}),None)
    owner.resume_sso(view)
    assert len(pending)==1 and owner.auth=='signed_in' and owner.library_sso_auto_pending is None
    view.loadRequest_.assert_not_called()


@pytest.mark.parametrize('generation_field', ['session_generation', 'navigation_generation', 'sso_revision'])
def test_library_waiting_auto_is_discarded_after_generation_changes(library_browser,generation_field):
    owner,view,pending=library_browser
    owner.probe_status();owner.resume_sso(view)
    setattr(owner,generation_field,getattr(owner,generation_field)+1)
    pending[0][1](json.dumps({'state':'needs_login'}),None)
    assert len(pending)==1 and owner.auth=='unknown' and owner.library_sso_auto_pending is None
    view.loadRequest_.assert_not_called()


@pytest.mark.parametrize('second_updated', [False,True])
def test_verified_browser_storage_reload_occurs_once_per_session(library_browser,second_updated):
    owner,view,pending=library_browser
    owner.resume_sso(view)
    pending[0][1](json.dumps(dict(state='signed_in',browser_state_updated=True)),None)
    view.reload.assert_called_once_with()
    assert owner.auth=='unknown' and owner.library_auth_probe_url is None
    owner.emit.assert_called_with('opening',view)
    owner.navigation_generation+=1
    owner.resume_sso(view)
    pending[1][1](json.dumps(dict(state='signed_in',browser_state_updated=second_updated)),None)
    assert owner.auth=='signed_in' and owner.library_auth_probe_url=='https://libseat.sjtu.edu.cn/'
    view.reload.assert_called_once_with()


@pytest.mark.parametrize('changed', ['session_generation','navigation_generation','sso_revision'])
def test_old_storage_update_result_cannot_reload_new_mac_page(library_browser,changed):
    owner,view,pending=library_browser
    owner.resume_sso(view);setattr(owner,changed,getattr(owner,changed)+1)
    pending[0][1](json.dumps(dict(state='signed_in',browser_state_updated=True)),None)
    assert owner.auth=='unknown'
    view.reload.assert_not_called();owner.emit.assert_not_called()


def test_browser_storage_failure_stops_auto_login_and_keeps_auth_unknown(library_browser):
    owner,view,pending=library_browser
    owner.probe_status();owner.resume_sso(view)
    pending[0][1](json.dumps(dict(state='browser_state_failed',browser_state_updated=False,reason='missing_token')),None)
    assert owner.auth=='unknown' and owner.library_auth_probe_url is None and len(pending)==1
    view.reload.assert_not_called();view.loadRequest_.assert_not_called()
    owner.emit.assert_called_with('failed',view)


def test_mac_storage_sync_reload_error_is_not_signed_in(library_browser):
    owner,view,pending=library_browser
    view.reload.side_effect=RuntimeError('native reload failed')
    owner.resume_sso(view)
    pending[0][1](json.dumps(dict(state='signed_in',browser_state_updated=True)),None)
    assert owner.auth=='unknown' and owner.library_auth_probe_url is None
    owner.emit.assert_called_with('failed',view)


@pytest.fixture
def navigation_browser():
    source=Path(__file__).resolve().parents[1]/'sjtu_learning_assistant/campus_web_macos.py'
    tree=ast.parse(source.read_text())
    cls=next(node for node in tree.body if isinstance(node,ast.ClassDef) and node.name=='CampusBrowser')
    names={'handle','accepts_context','emit','finish_navigation','poll_same_document_navigation'}
    methods=[node for node in cls.body if isinstance(node,ast.FunctionDef) and node.name in names]
    scheduled=[]
    namespace=dict(__name__='sjtu_learning_assistant.campus_web_macos_test',__package__='sjtu_learning_assistant',
        json=json,urlsplit=urlsplit,SITES=SITES,address_target=address_target,navigation_kind=navigation_kind,
        AppHelper=SimpleNamespace(callLater=lambda delay,callback,*args:scheduled.append((delay,callback,args))),
        Foundation=SimpleNamespace(NSURLRequest=SimpleNamespace(requestWithURL_=lambda url:url),
            NSURL=SimpleNamespace(URLWithString_=lambda url:url)))
    exec(compile(ast.Module(body=methods,type_ignores=[]),'<native-mac-navigation>','exec'),namespace)
    state=SimpleNamespace(url='https://libseat.sjtu.edu.cn/',loading=False)
    view=Mock(URL=lambda:SimpleNamespace(absoluteString=lambda:state.url),isLoading=lambda:state.loading,
        canGoBack=lambda:False,canGoForward=lambda:False,
        backForwardList=lambda:SimpleNamespace(currentItem=lambda:'home'))
    owner=SimpleNamespace(web=view,site='library_seat',profile='default',phase='loaded',auth='signed_in',
        quality={},stopping=False,clearing=False,session_ready=True,session_generation=3,navigation_generation=7,
        pending_navigation=None,library_auth_probe_url=state.url,guided_prepared_url=state.url,
        controlled=True,views={},window=None,placement='hidden',surface_mode='hidden',sso_attempts={},
        session_cache=SimpleNamespace(status=lambda:dict(state='restored')),event_stream=io.StringIO(),
        cancel_canvas_connection=Mock(),prepare_guided_page=Mock(),resume_sso=Mock(),poll_history_navigation=Mock())
    for name in names:setattr(owner,name,MethodType(namespace[name],owner))
    observed=[]
    def load(url):
        observed.append((owner.navigation_generation,owner.library_auth_probe_url))
        state.url=url
    view.loadRequest_=Mock(side_effect=load)
    def tick():
        _,callback,args=scheduled.pop(0)
        callback(*args)
    return SimpleNamespace(owner=owner,state=state,scheduled=scheduled,observed=observed,tick=tick)


@pytest.mark.parametrize('identity', [None, 'a'*32])
def test_hash_url_without_did_finish_completes_native_receipt_and_resumes_probe(navigation_browser,identity):
    browser=navigation_browser;owner=browser.owner
    target='https://libseat.sjtu.edu.cn/#/ic/seatPredetermine/38'
    owner.handle(dict(command='navigate',action='url',site='library_seat',request_id=identity,url=target))
    assert owner.phase=='opening' and owner.auth=='unknown'
    assert browser.observed==[(8,None)] and owner.navigation_generation==8
    assert browser.state.url==target and len(browser.scheduled)==1
    browser.tick()
    assert owner.phase=='loaded' and owner.pending_navigation is None
    assert owner.library_auth_probe_url is None and owner.guided_prepared_url is None
    owner.prepare_guided_page.assert_called_once_with(owner.web)
    events=[json.loads(line) for line in owner.event_stream.getvalue().splitlines()]
    assert any(event.get('phase')=='loaded' and event.get('display_url')==target for event in events)
    receipts=[event for event in events if event.get('request_id')]
    assert len(receipts)==(1 if identity else 0)
    if identity:assert receipts[0]['result']['status']=='ready'
    browser.tick()
    owner.resume_sso.assert_called_once_with(owner.web)


@pytest.mark.parametrize('pending', ['loading','wrong_fragment'])
def test_hash_completion_requires_exact_native_target_and_not_loading(navigation_browser,pending):
    browser=navigation_browser;owner=browser.owner
    target='https://libseat.sjtu.edu.cn/#route'
    owner.handle(dict(command='navigate',action='url',site='library_seat',request_id='a'*32,url=target))
    if pending=='loading':browser.state.loading=True
    else:browser.state.url='https://libseat.sjtu.edu.cn/#other'
    browser.tick()
    assert owner.phase=='opening' and owner.pending_navigation=='a'*32 and len(browser.scheduled)==1
    owner.prepare_guided_page.assert_not_called()
    browser.state.loading=False;browser.state.url=target
    browser.tick()
    assert owner.phase=='loaded' and owner.pending_navigation is None


@pytest.mark.parametrize('target', [
    'https://libseat.sjtu.edu.cn/another#route',
    'https://libseat.sjtu.edu.cn/?account=another#route',
    'https://libspace.sjtu.edu.cn/#route',
])
def test_document_navigation_keeps_did_finish_gate(navigation_browser,target):
    browser=navigation_browser;owner=browser.owner
    owner.handle(dict(command='navigate',action='url',site='library_seat',request_id='a'*32,url=target))
    assert owner.phase=='opening' and owner.pending_navigation=='a'*32
    assert owner.navigation_generation==7 and not browser.scheduled
    owner.prepare_guided_page.assert_not_called()


@pytest.mark.parametrize('changed', ['request','session','navigation','clearing','stopping'])
def test_old_hash_completion_cannot_overwrite_newer_navigation_or_session(navigation_browser,changed):
    browser=navigation_browser;owner=browser.owner
    owner.handle(dict(command='navigate',action='url',site='library_seat',request_id='a'*32,
                      url='https://libseat.sjtu.edu.cn/#route'))
    if changed=='request':owner.pending_navigation='b'*32
    elif changed=='session':owner.session_generation+=1
    elif changed=='navigation':owner.navigation_generation+=1
    else:setattr(owner,changed,True)
    browser.tick()
    assert owner.phase=='opening' and not browser.scheduled
    owner.prepare_guided_page.assert_not_called();owner.resume_sso.assert_not_called()
    assert not any(json.loads(line).get('result') for line in owner.event_stream.getvalue().splitlines())


def test_hash_completion_captures_generation_before_native_load(navigation_browser):
    browser=navigation_browser;owner=browser.owner
    def load(url):
        browser.state.url=url
        owner.navigation_generation+=1
    owner.web.loadRequest_.side_effect=load
    owner.handle(dict(command='navigate',action='url',site='library_seat',request_id='a'*32,
                      url='https://libseat.sjtu.edu.cn/#route'))
    browser.tick()
    assert owner.phase=='opening' and owner.pending_navigation=='a'*32 and not browser.scheduled
    owner.prepare_guided_page.assert_not_called();owner.resume_sso.assert_not_called()


def test_real_did_finish_wins_over_scheduled_hash_completion(navigation_browser):
    browser=navigation_browser;owner=browser.owner
    owner.handle(dict(command='navigate',action='url',site='library_seat',request_id='a'*32,
                      url='https://libseat.sjtu.edu.cn/#route'))
    tree=ast.parse((Path(__file__).resolve().parents[1]/'sjtu_learning_assistant/campus_web_macos.py').read_text())
    cls=next(node for node in tree.body if isinstance(node,ast.ClassDef) and node.name=='CampusWebDelegate')
    method=next(node for node in cls.body if isinstance(node,ast.FunctionDef) and node.name=='webView_didFinishNavigation_')
    namespace={}
    exec(compile(ast.Module(body=[method],type_ignores=[]),'<native-mac-did-finish>','exec'),namespace)
    namespace[method.name](SimpleNamespace(owner=owner),owner.web,None)
    browser.tick()
    assert owner.phase=='loaded' and owner.pending_navigation is None
    owner.prepare_guided_page.assert_called_once_with(owner.web)
    browser.tick()
    owner.resume_sso.assert_called_once_with(owner.web)


def test_hash_target_timeout_finishes_pending_with_failure(navigation_browser):
    browser=navigation_browser;owner=browser.owner
    owner.handle(dict(command='navigate',action='url',site='library_seat',request_id='a'*32,
                      url='https://libseat.sjtu.edu.cn/#route'))
    browser.state.url='https://libseat.sjtu.edu.cn/#other'
    owner.poll_same_document_navigation('a'*32,'https://libseat.sjtu.edu.cn/#route',3,8,150)
    assert owner.phase=='failed' and owner.pending_navigation is None
    owner.prepare_guided_page.assert_not_called();owner.resume_sso.assert_not_called()
    receipt=json.loads(owner.event_stream.getvalue().splitlines()[-1])
    assert receipt['request_id']=='a'*32 and receipt['result']['status']=='failed'
