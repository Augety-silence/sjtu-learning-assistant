import pytest
from pathlib import Path
from sjtu_learning_assistant.campus_web import CampusWebService,CampusWebError
from sjtu_learning_assistant.local_settings import SettingsStore


@pytest.fixture
def mac_native_host(monkeypatch):
    from types import SimpleNamespace
    from sjtu_learning_assistant import campus_web_native_host
    # 这些 fixture 模拟 PyObjC；只选择被测模块的 Mac 分支。
    monkeypatch.setattr(campus_web_native_host, 'sys', SimpleNamespace(platform='darwin'))

def test_access_mode_is_persistent_and_independent_of_file_permissions(tmp_path):
    settings=SettingsStore(tmp_path/'settings.json')
    assert settings.load().campus_web_access_mode=='full'
    settings.update({'campus_web_access_mode':'confirm'})
    assert SettingsStore(tmp_path/'settings.json').load().campus_web_access_mode=='confirm'
    with pytest.raises(ValueError):settings.update({'campus_web_access_mode':'admin'})


def test_mount_accepts_only_bounded_viewport_and_fixed_platform():
    service=CampusWebService(Path('/tmp/synthetic-canvas-dock'),supported=True)
    service._send=lambda *args:None
    assert service.mount('drive','default',{'x':200,'y':160,'width':500,'height':500})['status']=='mounted'
    for rect in ({'x':0,'y':0,'width':-5,'height':10},{'x':0,'y':0,'width':float('nan'),'height':10},{'x':0,'y':0,'width':500,'height':500,'script':'arbitrary'}):
        with pytest.raises(CampusWebError):service.mount('drive','default',rect)
    with pytest.raises(CampusWebError):service.navigate('drive','default','javascript')


def test_mount_passes_bounded_lease_and_rejects_invalid_values():
    sent=[];service=CampusWebService(Path('/tmp/synthetic-browser-lease'),supported=True)
    service._send=lambda *args:sent.append(args)
    rect=dict(x=200,y=160,width=500,height=500)
    service.mount('drive','default',rect,lease_ms=4000,revision=5)
    assert sent[-1][3]['lease_ms']==4000 and sent[-1][3]['revision']==5
    for lease in (True,100,60001,float('nan'),'4000'):
        with pytest.raises(CampusWebError):service.mount('drive','default',rect,lease_ms=lease)


def test_zero_or_offscreen_rect_hides_existing_surface():
    from types import SimpleNamespace
    sent=[];service=CampusWebService(Path('/tmp/synthetic-hidden-browser'),supported=True)
    service._send=lambda *args:sent.append(args)
    service.states['default']={'phase':'loaded','site':'drive'}
    service.processes['default']=SimpleNamespace(poll=lambda:None)
    for rect in (dict(x=1000,y=0,width=400,height=500),dict(x=10,y=10,width=0,height=100)):
        result=service.mount('drive','default',rect,viewport=dict(width=1000,height=800))
        assert result['status']=='hidden' and sent[-1][3]['visible'] is False


def test_latest_layout_hide_applies_across_site_navigation_but_old_revision_does_not():
    from types import SimpleNamespace
    from sjtu_learning_assistant.campus_web_native_host import NativeCampusProcess
    received=[]
    process=NativeCampusProcess.__new__(NativeCampusProcess)
    process.browser=SimpleNamespace(site='transcribe',handle=received.append)
    process.returncode=None
    process.handle(dict(command='mount',site='drive',visible=True,revision=10))
    process.handle(dict(command='mount',site='drive',visible=False,revision=11))
    assert received[-1]['visible'] is False
    process.handle(dict(command='mount',site='drive',visible=True,revision=10))
    assert len(received)==2


def test_address_navigation_uses_same_profile_and_selects_matching_platform():
    from types import SimpleNamespace
    sent=[];service=CampusWebService(Path('/tmp/synthetic-address'),supported=True)
    service.processes={profile:SimpleNamespace(poll=lambda:None) for profile in ('default','secondary')}
    service._send=lambda *args:sent.append(args)
    service.navigate('drive','secondary','url','wj.sjtu.edu.cn/questionnaire/list')
    assert sent==[('secondary','navigate','questionnaire',{'action':'url','url':'https://wj.sjtu.edu.cn/questionnaire/list'})]
    service.navigate('drive','secondary','url','http://localhost:8080/page?q=1#section')
    assert sent[-1]==('secondary','navigate','web',{'action':'url','url':'http://localhost:8080/page?q=1#section'})
    service.navigate('questionnaire','default','url','https://www.wikipedia.org/')
    assert sent[-1][2]=='web'
    for url in ('javascript:alert(1)','file:///tmp/test','https://account@wj.sjtu.edu.cn/','https://wj.sjtu.edu.cn/\npath'):
        with pytest.raises(CampusWebError):service.navigate('drive','default','url',url)
    assert len(sent)==3


def test_external_address_status_keeps_query_only_for_application_ui():
    from test_campus_web import Process
    import json
    url='http://localhost:8080/view?filter=latest#section'
    process=Process(json.dumps({'phase':'loaded','site':'web','host':'localhost','url':url,'display_url':url})+'\n')
    service=CampusWebService(Path('/tmp/synthetic-web-address'),supported=True)
    service.processes['default']=process;service._read_events('default',process)
    assert service.status()['states'][0]['url']=='http://localhost:8080/view'
    assert 'display_url' not in service.status()['states'][0]
    assert service.status(include_address=True)['states'][0]['display_url']==url


@pytest.mark.parametrize('fails', [False, True])
def test_native_host_publishes_only_initialized_browser(monkeypatch, tmp_path, fails, mac_native_host):
    import sys, threading
    from types import SimpleNamespace
    from sjtu_learning_assistant.campus_web_native_host import NativeCampusProcess, EventPipe
    process=NativeCampusProcess.__new__(NativeCampusProcess)
    process.browser=None;process.root=tmp_path;process.profile='default';process.site='questionnaire'
    process.context=None;process.session_cache=None
    process.view_provider=lambda:'host';process.stdout=EventPipe();process.returncode=None;process.done=threading.Event()
    instances=[]
    class Browser:
        def __init__(self,*args,**kwargs):self.closed=False;instances.append(self)
        def create_window(self,**kwargs):
            assert process.browser is None
            if fails:raise ValueError('fixture initialization failure')
            self.web='ready'
        def shutdown(self):self.closed=True
    monkeypatch.setitem(sys.modules,'sjtu_learning_assistant.campus_web_macos',SimpleNamespace(CampusBrowser=Browser))
    process.initialize()
    if fails:
        assert process.browser is None and instances[0].closed and process.poll()==0
    else:
        assert process.browser.web=='ready' and process.poll() is None
        assert not instances[0].closed


@pytest.mark.parametrize('method', ['terminate', 'kill'])
def test_native_force_close_finishes_even_without_shutdown_callback(method):
    import threading
    from types import SimpleNamespace
    from unittest.mock import Mock
    from sjtu_learning_assistant.campus_web_native_host import NativeCampusProcess, EventPipe
    process = NativeCampusProcess.__new__(NativeCampusProcess)
    process.browser = SimpleNamespace(shutdown=Mock())
    process.closing = False
    process.returncode = None
    process.stdout = EventPipe()
    process.done = threading.Event()
    process.stdin = SimpleNamespace(close=lambda **kwargs: process.finish(**kwargs))
    process.finish()
    assert process.closing and process.poll() is None
    getattr(process, method)()
    assert process.done.is_set() and process.poll() == 0
    assert list(process.stdout) == []


@pytest.mark.parametrize('method', ['terminate', 'kill'])
def test_native_force_close_requests_main_thread_cleanup_even_when_delivery_is_delayed(monkeypatch, method, mac_native_host):
    import sys, threading
    from types import SimpleNamespace
    from unittest.mock import Mock
    from sjtu_learning_assistant.campus_web_native_host import NativeCampusProcess, EventPipe, CommandPipe
    queued = []
    monkeypatch.setitem(sys.modules, 'Foundation', SimpleNamespace(NSThread=SimpleNamespace(isMainThread=lambda: False)))
    monkeypatch.setitem(sys.modules, 'PyObjCTools', SimpleNamespace(AppHelper=SimpleNamespace(callAfter=lambda callback, **kwargs: queued.append((callback, kwargs)))))
    process = NativeCampusProcess.__new__(NativeCampusProcess)
    process.browser = SimpleNamespace(shutdown=Mock())
    process.closing = False
    process.returncode = None
    process.stdout = EventPipe()
    process.done = threading.Event()
    process.stdin = CommandPipe(process)
    getattr(process, method)()
    assert process.done.is_set() and process.poll() == 0
    assert len(queued) == 1
    callback, kwargs = queued[0]
    callback(**kwargs)
    process.browser.shutdown.assert_called_once()
    process.complete()
    assert list(process.stdout) == []


def test_native_shutdown_failure_still_closes_event_reader():
    import threading
    from types import SimpleNamespace
    from unittest.mock import Mock
    from sjtu_learning_assistant.campus_web_native_host import NativeCampusProcess, EventPipe
    process = NativeCampusProcess.__new__(NativeCampusProcess)
    process.browser = SimpleNamespace(shutdown=Mock(side_effect=RuntimeError('synthetic failure')))
    process.closing = False
    process.returncode = None
    process.stdout = EventPipe()
    process.done = threading.Event()
    process.finish()
    assert process.done.is_set() and list(process.stdout) == []


@pytest.mark.parametrize('closing', [False, True])
def test_native_initialization_cancelled_before_delivery_creates_no_browser(monkeypatch, closing, mac_native_host):
    import sys
    from types import SimpleNamespace
    from unittest.mock import Mock
    from sjtu_learning_assistant.campus_web_native_host import NativeCampusProcess
    constructor=Mock()
    monkeypatch.setitem(sys.modules,'sjtu_learning_assistant.campus_web_macos',SimpleNamespace(CampusBrowser=constructor))
    process=NativeCampusProcess.__new__(NativeCampusProcess)
    process.returncode=None if closing else 0;process.closing=closing;process.browser=None
    process.initialize()
    constructor.assert_not_called()
    assert process.browser is None


def test_native_closed_during_initialization_releases_unpublished_browser(monkeypatch,tmp_path,mac_native_host):
    import sys,threading
    from types import SimpleNamespace
    from unittest.mock import Mock
    from sjtu_learning_assistant.campus_web_native_host import NativeCampusProcess,EventPipe
    process=NativeCampusProcess.__new__(NativeCampusProcess)
    process.returncode=None;process.closing=False;process.browser=None;process.root=tmp_path
    process.profile='default';process.site='questionnaire';process.stdout=EventPipe();process.done=threading.Event()
    process.context=None;process.session_cache=None
    process.view_provider=lambda:None
    instance=SimpleNamespace(create_window=Mock(side_effect=process.complete),shutdown=Mock())
    constructor=Mock(return_value=instance)
    monkeypatch.setitem(sys.modules,'sjtu_learning_assistant.campus_web_macos',SimpleNamespace(CampusBrowser=constructor))
    process.initialize()
    assert process.browser is None and process.done.is_set()
    instance.shutdown.assert_called_once()


def test_native_closed_event_pipe_ignores_delayed_browser_events():
    from sjtu_learning_assistant.campus_web_native_host import EventPipe
    pipe=EventPipe();pipe.close();pipe.write('delayed event\n')
    assert list(pipe)==[] and pipe.queue.empty()
