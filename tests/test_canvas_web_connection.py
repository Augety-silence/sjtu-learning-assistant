import ast
import io
import json
import threading
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from unittest.mock import patch

from sjtu_learning_assistant.campus_web import CampusWebService, SITES, PROFILES, navigation_kind, address_target
from sjtu_learning_assistant.canvas_web_auth import CANVAS_SETTINGS, CANVAS_HOME, CanvasWebAuth


class Process:
    def __init__(self, events=''):
        self.stdout=io.StringIO(events); self.stdin=io.StringIO(); self.returncode=None
    def poll(self): return self.returncode


def test_fixed_connect_command_has_no_credential_or_caller_url(tmp_path):
    service=CampusWebService(tmp_path,supported=True)
    process=Process();service.processes['default']=process;service._read_events=lambda *_:None
    def send(profile,command,site,payload):
        assert profile=='default' and command=='canvas_connect' and site=='canvas'
        assert set(payload)=={'request_id'}
        def respond():
            with service.lock:
                pending=service.pending[payload['request_id']]
                pending[2]['result']={'status':'signed_in','url':'https://evil.example/secret-ticket','reused':True}
                pending[1].set()
        threading.Timer(.01,respond).start()
    service._send=send
    assert service.connect_canvas()=={'status':'signed_in','site':'canvas','url':CANVAS_HOME,'reused':True}
    assert service.pending=={}


def test_duplicate_clear_unsupported_connect_do_not_start_native(tmp_path):
    service=CampusWebService(tmp_path,supported=True);service._send=lambda *_: (_ for _ in ()).throw(AssertionError('no native'))
    held, release = threading.Event(), threading.Event()
    def hold_other_thread():
        with service.rpc_locks['default']:
            held.set()
            release.wait(2)
    holder = threading.Thread(target=hold_other_thread, daemon=True)
    holder.start()
    try:
        assert held.wait(1), '另一个线程未拿到动作锁'
        assert service.connect_canvas()['status']=='busy'
    finally:
        release.set()
        holder.join(1)
    assert not holder.is_alive()
    service.states['default']={'phase':'clearing'}
    assert service.connect_canvas()['status']=='cancelled'
    service.states.clear();service.supported=False
    assert service.connect_canvas()['status']=='unsupported'


def test_canvas_event_and_opaque_history_are_reconstructed_without_tickets(tmp_path):
    secret='fake-ticket'
    events=[{'type':'canvas_connection','result':{'status':'signed_in','site':'evil','session_url':'https://oc.sjtu.edu.cn/'+secret,'url':'https://evil.example/'+secret,'reused':True}},
        {'phase':'loaded','site':'canvas','host':'oc.sjtu.edu.cn','url':'https://oc.sjtu.edu.cn/'+secret,'display_url':'https://oc.sjtu.edu.cn/'+secret+'?token=private'}]
    process=Process('\n'.join(json.dumps(event) for event in events));service=CampusWebService(tmp_path,supported=True)
    service.processes['default']=process;service._read_events('default',process)
    result=service.status(include_address=True)
    assert secret not in json.dumps(result) and 'private' not in json.dumps(result)
    assert result['canvas_connection']=={'status':'signed_in','site':'canvas','url':CANVAS_HOME,'reused':True}
    assert result['states'][0]['display_url']=='https://oc.sjtu.edu.cn/'


def test_old_process_and_secondary_cannot_publish_canvas_connection(tmp_path):
    event=json.dumps({'type':'canvas_connection','result':{'status':'signed_in'}})
    service=CampusWebService(tmp_path,supported=True);service.processes['default']=Process()
    service._read_events('default',Process(event))
    assert service.status()['canvas_connection']['status']=='needs_login'
    process=Process(event);service.processes['secondary']=process
    service._read_events('secondary',process)
    assert service.status()['canvas_connection']['status']=='needs_login'


def test_clear_ignores_late_success_but_delivers_cancel_to_waiter(tmp_path):
    request='a'*32;ready=threading.Event();response={}
    events=[{'type':'canvas_connection','request_id':request,'result':{'status':'signed_in'}},
        {'type':'canvas_connection','request_id':request,'result':{'status':'cancelled'}}]
    process=Process('\n'.join(json.dumps(event) for event in events));service=CampusWebService(tmp_path,supported=True)
    service.processes['default']=process;service.states['default']={'phase':'clearing'}
    service.pending[request]=(process,ready,response);service._read_events('default',process)
    assert ready.is_set() and response['result']['status']=='cancelled'
    assert service.status()['canvas_connection']['status']=='cancelled'


def native_browser_class(scheduler):
    # Execute the actual owned methods without importing AppKit or initializing UI.
    source=Path(__file__).resolve().parents[1]/'sjtu_learning_assistant/campus_web_macos.py'
    cls=next(node for node in ast.parse(source.read_text()).body if isinstance(node,ast.ClassDef) and node.name=='CampusBrowser')
    methods={'emit','connect_canvas','cancel_canvas_connection','automation','record_canvas_probe'}
    cls.body=[node for node in cls.body if isinstance(node,ast.FunctionDef) and node.name in methods]
    foundation=SimpleNamespace(NSURLRequest=SimpleNamespace(requestWithURL_=lambda url:url),NSURL=SimpleNamespace(URLWithString_=lambda url:url))
    class Thread:
        def __init__(self,*,target,**_):self.target=target
        def start(self):self.target()
    namespace={'__name__':'sjtu_learning_assistant._canvas_native_tests','__package__':'sjtu_learning_assistant',
        'json':json,'urlsplit':urlsplit,'SITES':SITES,'PROFILES':PROFILES,'navigation_kind':navigation_kind,
        'address_target':address_target,'Foundation':foundation,'AppHelper':scheduler,'threading':SimpleNamespace(Thread=Thread)}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[cls],type_ignores=[])),str(source),'exec'),namespace)
    return namespace['CampusBrowser']


class Scheduler:
    def __init__(self):self.queue=[]
    def callLater(self,delay,callback,*args):self.queue.append((callback,args))
    def callAfter(self,callback,*args):self.queue.append((callback,args))
    def run(self):
        for _ in range(150):
            if not self.queue:break
            callback,args=self.queue.pop(0);callback(*args)
        assert not self.queue


def browser_fixture(reused):
    scheduler=Scheduler();browser=native_browser_class(scheduler).__new__(native_browser_class(scheduler))
    browser.site='canvas';browser.profile='default';browser.controlled=True;browser.clearing=False;browser.stopping=False
    browser.sso_revision=0;browser.session_generation=0;browser.canvas_connection=None;browser.canvas_private_navigation=False
    browser.auth='unknown';browser.phase='opening';browser.quality={};browser.views={};browser.placement='hidden'
    browser.session_cache=SimpleNamespace(status=lambda:{'state':'restored'});browser.sso_attempts={}
    browser.window=SimpleNamespace(isVisible=lambda:False);browser.event_stream=io.StringIO()
    class Web:
        def __init__(self):self.url=None;self.signed=reused;self.visits=[]
        def URL(self):return SimpleNamespace(absoluteString=lambda:self.url) if self.url else None
        def loadRequest_(self,url):
            self.url=url;self.visits.append(url)
            if 'opaque-synthetic-ticket' in url:self.signed=True
            scheduler.callLater(0,browser.emit,'loaded',self)
        def isLoading(self):return False
        def canGoBack(self):return bool(self.visits)
        def canGoForward(self):return False
        def callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_(self,source,args,frame,world,callback):
            assert '/api/v1/users/self/profile' in source and args=={}
            callback(self.signed,None)
    browser.web=Web();browser.automation_world=object()
    return browser,scheduler


def test_native_cookie_reuse_goes_to_dashboard_with_real_probe_only():
    browser,scheduler=browser_fixture(True)
    with patch('sjtu_learning_assistant.canvas_web_auth.CanvasWebAuth',return_value=CanvasWebAuth(token_loader=lambda: (_ for _ in ()).throw(AssertionError('token read forbidden')))):
        browser.connect_canvas({'request_id':'a'*32});scheduler.run()
    events=[json.loads(line) for line in browser.event_stream.getvalue().splitlines()]
    result=next(event['result'] for event in events if event.get('type')=='canvas_connection')
    assert result['status']=='signed_in' and result['reused'] is True
    assert browser.web.visits==[CANVAS_HOME]


def test_native_bootstrap_ticket_never_escapes_events_and_dashboard_is_verified():
    browser,scheduler=browser_fixture(False)
    auth=SimpleNamespace(session_url=lambda:'https://oc.sjtu.edu.cn/opaque-synthetic-ticket?private=x')
    with patch('sjtu_learning_assistant.canvas_web_auth.CanvasWebAuth',return_value=auth):
        browser.connect_canvas({'request_id':'a'*32});scheduler.run()
    output=browser.event_stream.getvalue()
    assert 'synthetic-ticket' not in output and 'private=x' not in output
    events=[json.loads(line) for line in output.splitlines()]
    result=next(event['result'] for event in events if event.get('type')=='canvas_connection')
    assert result['status']=='signed_in' and result['reused'] is False
    assert browser.web.visits[-1]==CANVAS_HOME and browser.auth=='signed_in'


def test_native_cancel_discards_queued_bootstrap_before_navigation():
    browser,scheduler=browser_fixture(False)
    auth=SimpleNamespace(session_url=lambda:'https://oc.sjtu.edu.cn/opaque-synthetic-ticket')
    with patch('sjtu_learning_assistant.canvas_web_auth.CanvasWebAuth',return_value=auth):
        browser.connect_canvas({'request_id':'a'*32})
        browser.cancel_canvas_connection();scheduler.run()
    assert browser.web.visits==[CANVAS_HOME]
    assert '"status": "cancelled"' in browser.event_stream.getvalue()


def test_generic_rpc_cannot_read_private_bootstrap_or_revisited_ticket():
    for address,private in (('https://oc.sjtu.edu.cn/opaque-synthetic-ticket',False),
            (CANVAS_SETTINGS+'?ticket=synthetic-ticket',False),(CANVAS_SETTINGS,True)):
        browser,scheduler=browser_fixture(False);browser.web.url=address
        browser.canvas_private_navigation=private
        browser.automation({'request_id':'a'*32,'site':'canvas','arguments':{'operation':'read'}})
        output=browser.event_stream.getvalue()
        assert 'needs_login' in output and 'synthetic-ticket' not in output


def test_native_one_click_recovers_from_false_and_redirect_then_verifies_dashboard():
    browser,scheduler=browser_fixture(False)
    auth=SimpleNamespace(session_url=lambda:'https://oc.sjtu.edu.cn/opaque-synthetic-ticket?private=x')
    answers=[False,False,None,True]
    original=browser.web.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_
    def redirected_probe(source,args,frame,world,callback):
        if 'opaque-synthetic-ticket' in browser.web.url and answers:
            callback(answers.pop(0),None)
        else:original(source,args,frame,world,callback)
    browser.web.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_=redirected_probe
    with patch('sjtu_learning_assistant.canvas_web_auth.CanvasWebAuth',return_value=auth):
        browser.connect_canvas({'request_id':'a'*32});scheduler.run()
    events=[json.loads(line) for line in browser.event_stream.getvalue().splitlines()]
    results=[event['result'] for event in events if event.get('type')=='canvas_connection']
    assert results==[{'status':'signed_in','site':'canvas','url':CANVAS_HOME,'reused':False}]
    assert browser.web.visits[-1]==CANVAS_HOME and browser.auth=='signed_in'
    assert browser.canvas_private_navigation is False
    assert 'synthetic-ticket' not in browser.event_stream.getvalue()


def test_failed_connection_clears_private_flag_but_opaque_history_stays_masked():
    for address in ('https://oc.sjtu.edu.cn/opaque-synthetic-ticket?private=x',
            'https://jaccount.sjtu.edu.cn/opaque-synthetic-ticket?return_to=private'):
        browser,scheduler=browser_fixture(False)
        browser.connect_canvas({'request_id':'a'*32})
        browser.canvas_private_navigation=True;browser.web.url=address
        browser.canvas_connection._finish('needs_login')
        assert browser.canvas_private_navigation is False
        browser.emit('loaded',browser.web)
        scheduler.run()
        output=browser.event_stream.getvalue()
        assert 'synthetic-ticket' not in output and 'private=' not in output
        assert '"status": "needs_login"' in output


def probe_snapshot(**changes):
    return dict(probe=None,loaded=False,https=True,host='canvas',
        at_account_settings=False,has_query=True,has_fragment=False,
        mounted=False,visible=False,failure_stage='session_probe',**changes)


def test_service_keeps_only_safe_latest_probe_fields(tmp_path):
    snapshot=probe_snapshot()
    snapshot.update(url='https://oc.sjtu.edu.cn/opaque-synthetic-ticket?private=x',
        cookie='synthetic-cookie',title='synthetic-personal-profile',body='synthetic-private-body')
    events=[dict(type='canvas_probe',probe=snapshot)]
    process=Process('\n'.join(json.dumps(event) for event in events))
    service=CampusWebService(tmp_path,supported=True);service.processes['default']=process
    service._read_events('default',process)
    assert service.status()['latest_canvas_probe']==probe_snapshot()
    assert 'synthetic' not in json.dumps(service.status())


def test_service_rejects_foreign_stale_clearing_and_malformed_probe(tmp_path):
    service=CampusWebService(tmp_path,supported=True)
    event=json.dumps(dict(type='canvas_probe',probe=probe_snapshot()))
    service.processes['default']=Process()
    service._read_events('default',Process(event))
    secondary=Process(event);service.processes['secondary']=secondary
    service._read_events('secondary',secondary)
    assert service.status()['latest_canvas_probe'] is None
    process=Process(event);service.processes['default']=process;service.states['default']={'phase':'clearing'}
    service._read_events('default',process)
    assert service.status()['latest_canvas_probe'] is None
    service.states.clear()
    for changes in ({'host':'synthetic-secret-host'},{'probe':'synthetic-secret-result'},
            {'loaded':1},{'failure_stage':'synthetic-secret-stage'}):
        invalid=probe_snapshot();invalid.update(changes)
        process=Process(json.dumps(dict(type='canvas_probe',probe=invalid)))
        service.processes['default']=process;service._read_events('default',process)
    assert service.status()['latest_canvas_probe'] is None
    assert 'synthetic' not in json.dumps(service.status())


def test_native_probe_snapshot_reveals_flags_without_private_page_values():
    browser,scheduler=browser_fixture(False)
    browser.web.url='https://oc.sjtu.edu.cn/opaque-synthetic-ticket?private=x#synthetic-fragment'
    browser.phase='loaded';browser.placement='embedded'
    browser.web.window=lambda:SimpleNamespace(isVisible=lambda:True)
    browser.web.isHiddenOrHasHiddenAncestor=lambda:False
    browser.canvas_probe_stage='session_probe'
    browser.record_canvas_probe(False)
    snapshot=browser.latest_canvas_probe
    assert snapshot==dict(probe=False,loaded=True,https=True,host='canvas',
        at_account_settings=False,has_query=True,has_fragment=True,mounted=True,
        visible=True,failure_stage='session_probe')
    assert 'synthetic' not in browser.event_stream.getvalue()
    before=browser.event_stream.getvalue();browser.record_canvas_probe(False)
    assert browser.event_stream.getvalue()==before


def test_native_probe_keeps_terminal_failure_stage_for_later_live_probe():
    browser,scheduler=browser_fixture(False)
    browser.web.url=CANVAS_SETTINGS;browser.phase='loaded'
    browser.canvas_probe_stage='settings_timeout'
    browser.record_canvas_probe(False)
    browser.record_canvas_probe(True)
    assert browser.latest_canvas_probe['probe'] is True
    assert browser.latest_canvas_probe['at_account_settings'] is True
    assert browser.latest_canvas_probe['failure_stage']=='settings_timeout'


def test_cancelled_native_async_probe_cannot_navigate_or_replace_last_snapshot():
    browser,scheduler=browser_fixture(False)
    auth=SimpleNamespace(session_url=lambda:'https://oc.sjtu.edu.cn/opaque-synthetic-ticket')
    pending=[]
    original=browser.web.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_
    def capture_probe(source,args,frame,world,callback):
        if 'opaque-synthetic-ticket' in browser.web.url:pending.append(callback)
        else:original(source,args,frame,world,callback)
    browser.web.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_=capture_probe
    with patch('sjtu_learning_assistant.canvas_web_auth.CanvasWebAuth',return_value=auth):
        browser.connect_canvas({'request_id':'a'*32});scheduler.run()
    assert len(pending)==1
    browser.cancel_canvas_connection()
    before=dict(browser.latest_canvas_probe);visits=list(browser.web.visits)
    pending[0](True,None)
    assert browser.web.visits==visits
    assert browser.latest_canvas_probe==before


def test_native_login_uses_dashboard_when_account_settings_requires_password():
    browser,scheduler=browser_fixture(True)
    load=browser.web.loadRequest_
    def protected_settings(url):
        if url=='https://oc.sjtu.edu.cn/profile/settings':
            browser.web.visits.append(url)
            browser.web.url='https://oc.sjtu.edu.cn/login/canvas?requires_password=1'
            scheduler.callLater(0,browser.emit,'loaded',browser.web)
        else:load(url)
    browser.web.loadRequest_=protected_settings
    auth=SimpleNamespace(session_url=lambda:'https://oc.sjtu.edu.cn/opaque-synthetic-ticket')
    with patch('sjtu_learning_assistant.canvas_web_auth.CanvasWebAuth',return_value=auth):
        browser.connect_canvas({'request_id':'a'*32});scheduler.run()
    events=[json.loads(line) for line in browser.event_stream.getvalue().splitlines()]
    results=[event['result'] for event in events if event.get('type')=='canvas_connection']
    assert results==[{'status':'signed_in','site':'canvas','url':'https://oc.sjtu.edu.cn/','reused':True}]
    assert browser.web.visits==['https://oc.sjtu.edu.cn/']


def test_bootstrap_dashboard_query_is_removed_before_web_login_success():
    browser,scheduler=browser_fixture(False)
    load=browser.web.loadRequest_
    def landing(url):
        if 'opaque-synthetic-ticket' in url:
            browser.web.visits.append(url);browser.web.signed=True
            browser.web.url='https://oc.sjtu.edu.cn/?login_success=1'
            scheduler.callLater(0,browser.emit,'loaded',browser.web)
        else:load(url)
    browser.web.loadRequest_=landing
    auth=SimpleNamespace(session_url=lambda:'https://oc.sjtu.edu.cn/opaque-synthetic-ticket')
    with patch('sjtu_learning_assistant.canvas_web_auth.CanvasWebAuth',return_value=auth):
        browser.connect_canvas({'request_id':'a'*32});scheduler.run()
    assert browser.web.url==CANVAS_HOME
    assert browser.web.visits[-1]==CANVAS_HOME
    assert browser.canvas_private_navigation is False
    events=[json.loads(line) for line in browser.event_stream.getvalue().splitlines()]
    results=[event['result'] for event in events if event.get('type')=='canvas_connection']
    assert results==[{'status':'signed_in','site':'canvas','url':CANVAS_HOME,'reused':False}]
