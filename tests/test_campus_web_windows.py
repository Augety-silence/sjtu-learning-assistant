"""用受控原生对象核对 Windows 宿主协议；真机自检另行覆盖 WebView2。"""
import io
import json
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from sjtu_learning_assistant import campus_web_windows as windows
from sjtu_learning_assistant.campus_web_native_host import NativeCampusProcess, native_launcher


class Event:
    def __init__(self): self.handlers = []
    def __iadd__(self, fn): self.handlers.append(fn); return self
    def __isub__(self, fn):
        if fn in self.handlers: self.handlers.remove(fn)
        return self
    def fire(self, sender, args):
        for handler in tuple(self.handlers): handler(sender, args)


class Control:
    def __init__(self):
        self.Controls = SimpleNamespace(Add=Mock(side_effect=self.add), Remove=Mock(side_effect=self.remove))
        self.ClientSize = SimpleNamespace(Width=1200, Height=800)
        self.Location = SimpleNamespace(X=0, Y=0)
        self.Visible = False
        self.IsDisposed = self.InvokeRequired = False
        self.BringToFront = Mock()
        self.Parent = None
        self.Dispose = Mock(side_effect=lambda: setattr(self, 'IsDisposed', True))

    def add(self, child):
        if child.Parent is not None: child.Parent.Controls.Remove(child)
        child.Parent = self

    def remove(self, child):
        if child.Parent is self: child.Parent = None


class Form(Control):
    def __init__(self):
        super().__init__()
        self.Resize, self.FormClosing, self.FormClosed = Event(), Event(), Event()
        self.Show = Mock(side_effect=lambda *_: setattr(self, 'Visible', True))
        self.Hide = Mock(side_effect=lambda: setattr(self, 'Visible', False))
        self.Activate = Mock()

    def Close(self):
        args = SimpleNamespace(Cancel=False)
        self.FormClosing.fire(self, args)
        if not args.Cancel:
            self.Visible = False
            self.FormClosed.fire(self, args)
            self.Dispose()


def net():
    def make_web():
        web = Control()
        web.Source = None
        web.CoreWebView2InitializationCompleted = Event()
        web.NavigationStarting = Event()
        web.NavigationCompleted = Event()
        web.EnsureCoreWebView2Async = Mock()
        web.CoreWebView2 = SimpleNamespace(Settings=SimpleNamespace(), NewWindowRequested=Event(), WindowCloseRequested=Event())
        return web
    return SimpleNamespace(forms=SimpleNamespace(Panel=Control, Form=Mock(side_effect=Form),
        DockStyle=SimpleNamespace(**{'Fill':'fill', 'None':'none'}), CloseReason=SimpleNamespace(UserClosing='user'),
        Application=SimpleNamespace(DoEvents=Mock())),
        Action=lambda fn: fn, WebView2=make_web, CreationProperties=SimpleNamespace,
        Color=SimpleNamespace(White='white'), Point=lambda x, y: SimpleNamespace(X=x, Y=y),
        Size=lambda w, h: SimpleNamespace(Width=w, Height=h))


def browser():
    b = windows.WindowsCampusBrowser.__new__(windows.WindowsCampusBrowser)
    b.net = net()
    b.host_parent = Control()
    b.host_parent.webview = Control()
    b.host_parent.webview.Parent = b.host_parent
    b.host_container = Control()
    b.web = Control()
    b.host_container.Parent = b.host_parent
    b.web.Parent = b.host_container
    b.web.CreationProperties = SimpleNamespace(UserDataFolder='synthetic-isolated-profile')
    b.web.Source = 'https://wj.sjtu.edu.cn/questionnaire/list'
    b.core = SimpleNamespace(CanGoBack=False, CanGoForward=False, Navigate=Mock(), Reload=Mock(), Stop=Mock(),
        CookieManager=SimpleNamespace(DeleteAllCookies=Mock()), Profile=SimpleNamespace(ClearBrowsingDataAsync=Mock()), Environment=object())
    b.site = 'questionnaire'
    b.profile = 'default'
    b.phase = 'loaded'
    b.auth, b.quality = 'unknown', {}
    b.placement = 'hidden'
    b.surface_mode, b.surface_window, b._embedded_bounds = 'embedded', None, None
    b._popups = []
    b.session_generation = b.navigation_generation = b.mount_lease_token = 0
    b.stopping = b.clearing = b.rpc_busy = False
    b.session_ready = True
    b.session_pending = []
    b.pending_navigation = b.canvas_connection = None
    b.canvas_private_navigation = False
    b.canvas_probe_stage = 'none'
    b.latest_canvas_probe = None
    b._timers, b._downloads = set(), {}
    b._cdp_context = None
    b.sso_attempts = {}
    b.event_stream = io.StringIO()
    b.session_cache = SimpleNamespace(status=lambda: {}, clear=Mock(), generation=0)
    b.schedule = Mock()
    b.on_host_shutdown = Mock()
    return b


@pytest.mark.parametrize('ending', ['success', 'native_error', 'invalid_response'])
def test_rejected_second_rpc_preserves_first_lock_until_its_own_completion(ending):
    b = browser()
    b.site = 'library_seat'
    b.current_url = lambda: 'https://libseat.sjtu.edu.cn/'
    b._reply = Mock()
    pending = []
    b.evaluate_fixed = lambda source, args, completed, **kwargs: pending.append(completed)
    request = lambda identity: dict(request_id=identity * 32, site='library_seat',
                                  arguments=dict(operation='library_request', action='bookings'))
    b.automation(request('a'))
    assert b.rpc_busy and len(pending) == 1
    b.automation(request('b'))
    assert b.rpc_busy and len(pending) == 1
    assert b._reply.call_args.args[0] == 'b' * 32
    assert b._reply.call_args.args[1]['category'] == 'conflict'
    result = 'invalid-json' if ending == 'invalid_response' else json.dumps(dict(status='ready'))
    error = RuntimeError('synthetic native error') if ending == 'native_error' else None
    pending[0](result, error)
    assert not b.rpc_busy and b._reply.call_count == 2
    assert b._reply.call_args.args[0] == 'a' * 32
    b.automation(request('c'))
    assert b.rpc_busy and len(pending) == 2
    # 第一请求的迟到重复完成不能释放第三请求，也不重复回包。
    pending[0](result, error)
    assert b.rpc_busy and b._reply.call_count == 2
    pending[1](json.dumps(dict(status='ready')), None)
    assert not b.rpc_busy and b._reply.call_count == 3


@pytest.mark.parametrize('changed', [None, 'session_generation', 'navigation_generation'])
def test_library_auth_recovery_updates_only_current_native_session(changed):
    b = browser()
    b.site = 'library_seat'
    b.auth = 'needs_login'
    b.current_url = lambda: 'https://libseat.sjtu.edu.cn/#/ic/home'
    b._reply = Mock()
    b.emit = Mock()
    b.evaluate_fixed = Mock()
    b.automation(dict(request_id='a' * 32, site=b.site,
                      arguments=dict(operation='facilities_booking_request', action='find')))
    callback = b.evaluate_fixed.call_args.args[2]
    if changed:
        setattr(b, changed, getattr(b, changed) + 1)
    callback(json.dumps(dict(status='monitoring', available=False, auth_verified=True)), None)
    assert b.auth == ('needs_login' if changed else 'signed_in')
    assert b._reply.call_args.args[1].get('category') == ('cancelled' if changed else None)
    assert b.emit.call_count == (0 if changed else 1)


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
def test_space_navigation_recovery_never_accepts_old_native_result(changed, operation, expected):
    from sjtu_learning_assistant.campus_web import SITES
    b = browser()
    b.site = 'library_space'
    b.auth = 'needs_login'
    address = SITES['library_space'][1]
    b.current_url = lambda: address
    b._reply, b.emit, b.evaluate_fixed = Mock(), Mock(), Mock()
    b.automation(dict(request_id='a' * 32, site=b.site,
                      arguments=dict(operation=operation, action='spaces')))
    assert b.rpc_busy and b.evaluate_fixed.call_count == 1
    callback = b.evaluate_fixed.call_args.args[2]
    b.navigation_generation += 1
    if changed == 'session': b.session_generation += 1
    elif changed in {'clearing', 'stopping'}: setattr(b, changed, True)
    elif changed == 'site': b.site = 'meeting'
    elif changed == 'host': address = 'https://jaccount.sjtu.edu.cn/'
    elif changed == 'scheme': address = address.replace('https:', 'http:')
    callback(json.dumps(dict(status='ready', auth_verified=True, items=[dict(id='obsolete')])), None)
    result = b._reply.call_args.args[1]
    assert result['category'] == expected and 'items' not in result
    assert result.get('retryable', False) is (expected == 'navigation_changed')
    assert b.auth == 'needs_login' and not b.rpc_busy
    b.emit.assert_not_called()


def test_library_loading_is_retryable_without_invalidating_auth():
    b = browser()
    b.site = 'library_seat'
    b.phase = 'opening'
    b.auth = 'signed_in'
    b.current_url = lambda: 'https://libseat.sjtu.edu.cn/'
    b._reply = Mock()
    b.automation(dict(request_id='a' * 32, site=b.site, arguments=dict(operation='facilities_booking_request')))
    assert b._reply.call_args.args[1]['category'] == 'not_ready'
    assert b._reply.call_args.args[1]['retryable'] is True
    assert b.auth == 'signed_in'


def test_module_import_is_platform_neutral():
    assert windows._load_dotnet.__name__ == '_load_dotnet'
    assert 'clr' not in windows.__dict__


def test_host_creates_only_child_controls_without_navigation_or_application_bridge(tmp_path, monkeypatch):
    b = browser()
    b.web = None
    b.support_root, b.profile = tmp_path, 'default'
    monkeypatch.setattr(windows, '_load_dotnet', net)
    prepare = Mock(return_value=SimpleNamespace(path=tmp_path / 'writable-profile'))
    monkeypatch.setitem(sys.modules, 'sjtu_learning_assistant.windows_browser_storage',
        SimpleNamespace(prepare_browser_storage=prepare))
    web = b.create_window()
    b.host_parent.Controls.Add.assert_called_once_with(b.host_container)
    b.host_container.Controls.Add.assert_called_once_with(web)
    assert not b.host_container.Visible
    assert web.Source is None and not hasattr(web, 'WebMessageReceived')
    assert b._core_initialization_task is web.EnsureCoreWebView2Async.return_value
    assert str(tmp_path) in web.CreationProperties.UserDataFolder
    assert web.CreationProperties.UserDataFolder == str(tmp_path / 'writable-profile')
    assert prepare.call_args.kwargs['purpose'] == 'campus' and prepare.call_args.kwargs['profile'] == 'default'
    assert prepare.call_args.kwargs['preferred'].parent == tmp_path / 'campus-webview2'
    assert b.create_window() is web
    b.host_parent.Controls.Add.assert_called_once()


def test_two_business_contexts_create_separate_controls_and_native_stores(tmp_path, monkeypatch):
    monkeypatch.setattr(windows, '_load_dotnet', net)
    prepare = Mock(side_effect=lambda root, **kw: SimpleNamespace(path=kw['preferred']))
    monkeypatch.setitem(sys.modules, 'sjtu_learning_assistant.windows_browser_storage',
        SimpleNamespace(prepare_browser_storage=prepare))
    first, second = browser(), browser()
    for owner, site in ((first, 'library_seat'), (second, 'transcribe')):
        owner.web = None
        owner.support_root, owner.context, owner.site = tmp_path, site, site
        owner.create_window()
    assert first.web is not second.web and first.host_container is not second.host_container
    assert first.web.CreationProperties.UserDataFolder != second.web.CreationProperties.UserDataFolder
    assert tuple(call.kwargs['context'] for call in prepare.call_args_list) == ('library_seat', 'transcribe')
    first.rpc_busy = True
    assert second.rpc_busy is False
    second.core = SimpleNamespace(CanGoBack=False, CanGoForward=False, Stop=Mock(), CookieManager=SimpleNamespace(DeleteAllCookies=Mock()),
        Profile=SimpleNamespace(ClearBrowsingDataAsync=Mock()))
    second._continue = Mock()
    second.clear(clear_account_session=False)
    second.session_cache.clear.assert_not_called()
    second.core.CookieManager.DeleteAllCookies.assert_called_once()
    assert first.rpc_busy and not first.clearing


@pytest.mark.parametrize('clearing,stopping', [(True, False), (False, True)])
def test_late_native_core_callback_cannot_restore_a_cleared_or_closed_context(clearing, stopping):
    b = browser()
    b.clearing, b.stopping = clearing, stopping
    b.core = None
    b._restore_session = Mock()
    b._initialized(b.web, SimpleNamespace(IsSuccess=True))
    assert b.core is None
    b._restore_session.assert_not_called()


def test_windows_unopened_store_is_cleared_before_restoring_shared_account(tmp_path, monkeypatch):
    from sjtu_learning_assistant.campus_web import store_identifier
    from sjtu_learning_assistant.campus_web_storage_epoch import NativeStorageEpoch
    b = browser()
    b.support_root, b.profile, b.campus_login_generation = tmp_path, 'secondary', 0
    b.session_ready = False
    b.session_cache.load = lambda: []
    b.session_cache.account_epoch = lambda: 1
    b.storage_epoch = NativeStorageEpoch(tmp_path, store_identifier(tmp_path, 'secondary', context='questionnaire'), b.session_cache)
    b._get_cookies = lambda completed: completed([], None)
    b._continue = lambda task, completed: completed(None, None)
    monkeypatch.setattr(windows.threading, 'Thread', lambda target, **kwargs: SimpleNamespace(start=target))
    b._restore_session()
    b.core.CookieManager.DeleteAllCookies.assert_called_once()
    b.core.Profile.ClearBrowsingDataAsync.assert_called_once()
    assert b.session_ready and b.storage_epoch.path.read_bytes() == b'1'
    b._restore_session()
    b.core.Profile.ClearBrowsingDataAsync.assert_called_once()


def test_account_clear_during_windows_native_reset_cannot_restore_stale_session(tmp_path, monkeypatch):
    from sjtu_learning_assistant.campus_web import store_identifier
    from sjtu_learning_assistant.campus_web_storage_epoch import NativeStorageEpoch
    b = browser()
    b.support_root, b.profile, b.campus_login_generation = tmp_path, 'secondary', 0
    b.session_ready = False
    account = {'epoch': 1}
    b.session_cache.load = lambda: []
    b.session_cache.account_epoch = lambda: account['epoch']
    b.storage_epoch = NativeStorageEpoch(tmp_path, store_identifier(tmp_path, 'secondary'), b.session_cache)
    b._get_cookies = lambda completed: completed([], None)
    pending = []
    b._continue = lambda task, completed: pending.append(completed)
    b._fail_startup = Mock()
    monkeypatch.setattr(windows.threading, 'Thread', lambda target, **kwargs: SimpleNamespace(start=target))
    b._restore_session()
    account['epoch'] = 2
    pending[0](None, None)
    assert not b.session_ready and not b.storage_epoch.path.exists()
    b._fail_startup.assert_called_once()


def test_unwritable_profile_fails_before_creating_native_child_controls(tmp_path, monkeypatch):
    b = browser()
    b.web = None
    b.support_root = tmp_path
    load = Mock()
    monkeypatch.setattr(windows, '_load_dotnet', load)
    monkeypatch.setitem(sys.modules, 'sjtu_learning_assistant.windows_browser_storage',
        SimpleNamespace(prepare_browser_storage=Mock(side_effect=RuntimeError('unwritable storage'))))
    with pytest.raises(RuntimeError): b.create_window()
    load.assert_not_called()
    b.host_parent.Controls.Add.assert_not_called()


def test_initialization_disables_both_bridge_and_host_objects():
    b = browser()
    b.web.CoreWebView2 = SimpleNamespace(Settings=SimpleNamespace(), NewWindowRequested=Event(),
        SourceChanged=Event(), DownloadStarting=Event())
    b._restore_session = Mock()
    b._initialized(b.web, SimpleNamespace(IsSuccess=True))
    assert b.core.Settings.IsWebMessageEnabled is False
    assert b.core.Settings.AreHostObjectsAllowed is False
    b._restore_session.assert_called_once()


def test_dpi_mount_hide_remount_keeps_same_page_and_only_latest_lease():
    b = browser()
    original = b.web
    rect = dict(x=600, y=100, width=400, height=500)
    viewport = dict(width=1000, height=800)
    b.mount(rect, True, True, 4000, viewport)
    assert (b.host_container.Location.X, b.host_container.Location.Y) == (720, 100)
    assert b.host_container.Size.Width == 480
    assert b.placement == 'embedded' and b.host_container.Visible
    first = b.mount_lease_token
    b.mount(rect, False)
    assert b.placement == 'hidden' and not b.host_container.Visible
    b.mount(rect, True)
    b.expire_mount_lease(first)
    assert b.placement == 'embedded'
    b.expire_mount_lease(b.mount_lease_token)
    assert b.placement == 'hidden' and b.web is original
    b.core.Navigate.assert_not_called()


def test_mount_clips_to_client_bounds_and_hides_fully_offscreen_view():
    b = browser()
    b.mount(dict(x=1100,y=700,width=400,height=200),True)
    assert (b.host_container.Size.Width,b.host_container.Size.Height)==(100,100)
    b.mount(dict(x=1200,y=0,width=400,height=500),True)
    assert not b.host_container.Visible and b.placement=='hidden'
    b.core.Navigate.assert_not_called()


@pytest.mark.parametrize('scale', [1,1.5,2])
def test_mount_uses_main_client_and_native_parent_origin_without_double_dpi(scale):
    b=browser(); original=b.web
    b.host_parent.ClientSize=SimpleNamespace(Width=1000*scale,Height=700*scale)
    main=b.host_parent.webview
    main.ClientSize=SimpleNamespace(Width=800*scale,Height=600*scale)
    main.Location=SimpleNamespace(X=999,Y=999)  # 嵌套父控件内的Location不能直接使用。
    main.Parent=Control()
    main.PointToScreen=Mock(return_value=SimpleNamespace(X=1200,Y=900))
    b.host_parent.PointToClient=Mock(return_value=SimpleNamespace(X=48*scale,Y=30*scale))
    b.mount(dict(x=500,y=120,width=250,height=300),True,lease_ms=4000,
        viewport=dict(width=800,height=600))
    assert (b.host_container.Location.X,b.host_container.Location.Y)==(548*scale,150*scale)
    assert (b.host_container.Size.Width,b.host_container.Size.Height)==(250*scale,300*scale)
    assert b.host_container.Visible and b.web is original
    b.core.Navigate.assert_not_called()


def test_translated_main_client_is_clipped_again_to_parent_and_illegal_mount_hides():
    b=browser()
    b.host_parent.webview.Location=SimpleNamespace(X=100,Y=100)
    b.mount(dict(x=1000,y=650,width=200,height=150),True)
    assert (b.host_container.Location.X,b.host_container.Location.Y)==(1100,750)
    assert (b.host_container.Size.Width,b.host_container.Size.Height)==(100,50)
    b.mount({},True,viewport={})
    assert not b.host_container.Visible and b.placement=='hidden'
    b.core.Navigate.assert_not_called()


def test_subpixel_rounding_never_places_a_pixel_beyond_native_client():
    assert windows.scaled_rect(dict(x=799.8,y=0,width=.2,height=100),None,800,600) is None


def test_nested_origin_that_cannot_be_converted_hides_instead_of_using_wrong_location():
    b=browser(); b.host_parent.webview.Parent=Control()
    b.mount(dict(x=100,y=100,width=200,height=200),True)
    assert not b.host_container.Visible and b.placement=='hidden'
    b.core.Navigate.assert_not_called()


def test_invalid_visible_mount_does_not_open_a_blank_browser_in_the_background():
    b=browser(); b.web.Source=None
    b.handle(dict(command='mount',site='questionnaire',profile='default',rect={},visible=True))
    assert b.placement=='hidden'
    b.core.Navigate.assert_not_called()


def test_authentication_width_is_measured_with_scroll_fallback_at_minimum_zoom():
    b=browser(); b.phase='authenticating'; b.web.Source='https://jaccount.sjtu.edu.cn/jaccount/login'
    callbacks=[]
    b.evaluate_fixed=lambda source,args,completed:callbacks.append(completed)
    b.mount(dict(x=600,y=100,width=200,height=500),True,fit_content=True)
    assert len(callbacks)==1
    callbacks[0](1440,None)
    assert b.web.ZoomFactor==.25 and b.web.Size.Width==360 and b.host_container.AutoScroll
    b.mount(dict(x=600,y=100,width=400,height=500),True,fit_content=True)
    assert b.web.ZoomFactor==400/1440 and b.web.Size.Width==400 and not b.host_container.AutoScroll
    assert len(callbacks)==1
    b.web.Source='https://libseat.sjtu.edu.cn/'
    callbacks[0](1920,None)
    assert b.fit_reference_width==1440
    b.core.Navigate.assert_not_called()


@pytest.mark.parametrize('site', ['library_seat','library_space'])
def test_explicit_same_page_library_open_renews_once_without_showing_hidden_surface(site):
    b=browser();b.site=site;b.web.Source=windows.SITES[site][1]
    b.auth='needs_login';b.sso_attempts[site]=1
    b.library_auth_probe_url=b.current_url();b.library_state_reload_key=(0,site)
    pending=[];b.evaluate_fixed=lambda source,args,completed,**kwargs:pending.append((args,completed))
    b.handle(dict(command='open',site=site));b.handle(dict(command='open',site=site))
    assert len(pending)==1 and pending[0][0]=={'allow_login':True}
    assert b.auth=='unknown' and b.library_auth_probe_url is None and b.library_state_reload_key is None
    assert site not in b.sso_attempts
    assert b.placement=='hidden' and not b.host_container.Visible and not b.web.Visible
    events=[json.loads(line) for line in b.event_stream.getvalue().splitlines()]
    assert events[-1]['phase']=='loaded' and events[-1]['auth']=='unknown' and events[-1]['visibility']=='hidden'
    address=b.current_url().rstrip('/')+'/authcenter/toLoginPage'
    pending[0][1](json.dumps(dict(state='continuing',address=address)),None)
    assert b.sso_attempts[site]==1
    b.core.Navigate.assert_called_once_with(address)
    b.probe_status();b.resume_sso()
    assert len(pending)==2 and pending[1][0]=={'allow_login':False}
    pending[1][1](json.dumps(dict(state='needs_login')),None)
    assert len(pending)==2
    b.core.Navigate.assert_called_once_with(address)


@pytest.mark.parametrize('phase,host', [('opening','libseat.sjtu.edu.cn'),('authenticating','jaccount.sjtu.edu.cn'),('loaded','jaccount.sjtu.edu.cn')])
def test_same_page_open_does_not_restart_in_progress_or_real_login(phase,host):
    b=browser();b.site='library_seat';b.phase=phase;b.auth='needs_login';b.sso_attempts[b.site]=1
    b.web.Source='https://'+host+'/'
    b.evaluate_fixed=Mock()
    b.handle(dict(command='open',site=b.site))
    b.evaluate_fixed.assert_not_called();b.core.Navigate.assert_not_called()
    assert b.auth==('unknown' if phase=='opening' else 'needs_login')
    assert b.sso_attempts[b.site]==1 and b.placement=='hidden'
    # 原生 emit 将正在加载设为 unknown，并把 jAccount 页归为 authenticating。
    assert json.loads(b.event_stream.getvalue().splitlines()[-1])['phase']==('authenticating' if host=='jaccount.sjtu.edu.cn' else phase)


def test_explicit_same_page_open_can_refresh_browser_storage_again():
    b=browser();b.site='library_seat';b.web.Source=windows.SITES[b.site][1]
    b.auth='signed_in';b.sso_attempts[b.site]=1
    b.library_state_reload_key=(0,b.site);b.library_auth_probe_url=b.current_url()
    pending=[];b.evaluate_fixed=lambda source,args,completed,**kwargs:pending.append(completed)
    b.handle(dict(command='open',site=b.site))
    pending[0](json.dumps(dict(state='signed_in',browser_state_updated=True)),None)
    b.core.Reload.assert_called_once_with()
    assert b.auth=='unknown' and b.phase=='opening'


def test_library_sso_updates_auth_only_from_verified_userinfo():
    b=browser();b.site='library_seat';b.web.Source='https://libseat.sjtu.edu.cn/'
    calls=[]
    def evaluate(source,args,completed,**kwargs):
        calls.append((args,kwargs));completed(json.dumps({'state':'signed_in'}),None)
    b.evaluate_fixed=evaluate
    b.resume_sso()
    assert b.auth=='signed_in' and calls==[({'allow_login':True},{'async_body':True})]
    b.resume_sso();assert len(calls)==1
    b.library_auth_probe_url=None;b.resume_sso()
    assert calls[-1][0]['allow_login'] is True and not b.sso_attempts
    b.core.Navigate.assert_not_called()


def test_library_sso_failed_preflight_can_retry_and_only_navigation_consumes_attempt():
    b=browser();b.site='library_seat';b.web.Source='https://libseat.sjtu.edu.cn/'
    pending=[];b.evaluate_fixed=lambda source,args,completed,**kwargs:pending.append((args,completed))
    b.resume_sso();pending[0][1](None,RuntimeError('synthetic-network'))
    assert not b.sso_attempts and b.library_sso_pending is None
    b.resume_sso()
    assert len(pending)==2 and pending[1][0]['allow_login'] is True
    pending[1][1](json.dumps({'state':'continuing','address':'https://libseat.sjtu.edu.cn/authcenter/toLoginPage'}),None)
    b.core.Navigate.assert_called_once_with('https://libseat.sjtu.edu.cn/authcenter/toLoginPage')
    assert b.sso_attempts['library_seat']==1


def test_periodic_library_probe_uses_verified_userinfo_and_never_starts_login():
    b=browser();b.site='library_seat';b.web.Source='https://libseat.sjtu.edu.cn/'
    calls=[]
    def evaluate(source,args,completed,**kwargs):
        calls.append(args);completed(json.dumps({'state':'signed_in'}),None)
    b.evaluate_fixed=evaluate;b.probe_status();b.probe_status()
    assert calls==[{'allow_login':False}] and b.auth=='signed_in' and not b.sso_attempts
    b.core.Navigate.assert_not_called()


@pytest.mark.parametrize('readonly_state', ['needs_login', 'network_error'])
def test_library_readonly_then_auto_resumes_once_after_pending_probe(readonly_state):
    b=browser();b.site='library_seat';b.web.Source='https://libseat.sjtu.edu.cn/'
    pending=[];b.evaluate_fixed=lambda source,args,completed,**kwargs:pending.append((args,completed))
    b.probe_status();b.resume_sso();b.resume_sso()
    assert len(pending)==1 and pending[0][0]=={'allow_login':False}
    result=json.dumps({'state':'needs_login'}) if readonly_state=='needs_login' else None
    error=None if readonly_state=='needs_login' else RuntimeError('synthetic-network')
    pending[0][1](result,error)
    assert len(pending)==2 and pending[1][0]=={'allow_login':True}
    assert not b.sso_attempts and getattr(b,'library_auth_probe_url',None) is None
    b.core.Navigate.assert_not_called()
    b.probe_status();b.resume_sso()
    pending[1][1](json.dumps({'state':'continuing','address':'https://libseat.sjtu.edu.cn/authcenter/toLoginPage'}),None)
    assert len(pending)==2 and b.sso_attempts['library_seat']==1
    b.core.Navigate.assert_called_once_with('https://libseat.sjtu.edu.cn/authcenter/toLoginPage')


def test_library_readonly_needs_login_does_not_cache_before_later_auto():
    b=browser();b.site='library_seat';b.web.Source='https://libseat.sjtu.edu.cn/'
    pending=[];b.evaluate_fixed=lambda source,args,completed,**kwargs:pending.append((args,completed))
    b.probe_status();pending[0][1](json.dumps({'state':'needs_login'}),None)
    assert b.auth=='needs_login' and getattr(b,'library_auth_probe_url',None) is None
    b.resume_sso()
    assert len(pending)==2 and pending[1][0]=={'allow_login':True} and not b.sso_attempts


def test_library_readonly_signed_in_discards_waiting_auto():
    b=browser();b.site='library_seat';b.web.Source='https://libseat.sjtu.edu.cn/'
    pending=[];b.evaluate_fixed=lambda source,args,completed,**kwargs:pending.append((args,completed))
    b.probe_status();b.resume_sso();pending[0][1](json.dumps({'state':'signed_in'}),None)
    b.resume_sso()
    assert len(pending)==1 and b.auth=='signed_in' and b.library_sso_auto_pending is None
    b.core.Navigate.assert_not_called()


@pytest.mark.parametrize('generation_field', ['session_generation', 'navigation_generation'])
def test_library_waiting_auto_is_discarded_after_generation_changes(generation_field):
    b=browser();b.site='library_seat';b.web.Source='https://libseat.sjtu.edu.cn/'
    pending=[];b.evaluate_fixed=lambda source,args,completed,**kwargs:pending.append((args,completed))
    b.probe_status();b.resume_sso()
    setattr(b,generation_field,getattr(b,generation_field)+1)
    pending[0][1](json.dumps({'state':'needs_login'}),None)
    assert len(pending)==1 and b.auth=='unknown' and b.library_sso_auto_pending is None
    b.core.Navigate.assert_not_called()


def test_library_userinfo_from_old_same_url_navigation_cannot_mark_new_page_signed_in():
    b=browser();b.site='library_seat';b.web.Source='https://libseat.sjtu.edu.cn/'
    pending=[];b.evaluate_fixed=lambda source,args,completed,**kwargs:pending.append(completed)
    b.resume_sso();b.navigation_generation+=1;b.resume_sso()
    pending[0](json.dumps({'state':'signed_in'}),None)
    assert b.auth=='unknown'
    pending[1](json.dumps({'state':'signed_in'}),None)
    assert b.auth=='signed_in'
    b.core.Navigate.assert_not_called()


@pytest.mark.parametrize('second_updated', [False,True])
def test_verified_browser_storage_reloads_windows_once_per_session(second_updated):
    b=browser();b.site='library_seat';b.web.Source='https://libseat.sjtu.edu.cn/'
    pending=[];b.evaluate_fixed=lambda source,args,completed,**kwargs:pending.append(completed)
    b.resume_sso();pending[0](json.dumps(dict(state='signed_in',browser_state_updated=True)),None)
    assert b.auth=='unknown' and b.phase=='opening' and b.library_auth_probe_url is None
    b.core.Reload.assert_called_once_with()
    b.phase='loaded';b.navigation_generation+=1
    b.resume_sso();pending[1](json.dumps(dict(state='signed_in',browser_state_updated=second_updated)),None)
    assert b.auth=='signed_in' and b.library_auth_probe_url=='https://libseat.sjtu.edu.cn/'
    b.core.Reload.assert_called_once_with()


@pytest.mark.parametrize('changed', ['session_generation','navigation_generation'])
def test_old_storage_update_cannot_reload_new_windows_page(changed):
    b=browser();b.site='library_seat';b.web.Source='https://libseat.sjtu.edu.cn/'
    pending=[];b.evaluate_fixed=lambda source,args,completed,**kwargs:pending.append(completed)
    b.resume_sso();setattr(b,changed,getattr(b,changed)+1)
    pending[0](json.dumps(dict(state='signed_in',browser_state_updated=True)),None)
    assert b.auth=='unknown';b.core.Reload.assert_not_called()


def test_windows_browser_storage_failure_does_not_start_login():
    b=browser();b.site='library_seat';b.web.Source='https://libseat.sjtu.edu.cn/'
    pending=[];b.evaluate_fixed=lambda source,args,completed,**kwargs:pending.append(completed)
    b.probe_status();b.resume_sso()
    pending[0](json.dumps(dict(state='browser_state_failed',browser_state_updated=False,reason='missing_token')),None)
    assert b.auth=='unknown' and b.phase=='failed' and b.library_auth_probe_url is None and len(pending)==1
    b.core.Reload.assert_not_called();b.core.Navigate.assert_not_called()


def test_windows_storage_sync_reload_error_is_explicit_failure():
    b=browser();b.site='library_seat';b.web.Source='https://libseat.sjtu.edu.cn/'
    b.core.Reload.side_effect=RuntimeError('native reload failed')
    b.evaluate_fixed=lambda source,args,completed,**kwargs:completed(json.dumps(dict(state='signed_in',browser_state_updated=True)),None)
    b.resume_sso()
    assert b.auth=='unknown' and b.phase=='failed' and b.library_auth_probe_url is None


def test_restore_replaces_conflicting_live_default_identity_before_injecting(tmp_path,monkeypatch):
    from sjtu_learning_assistant import campus_web_session
    b=browser();b.support_root=tmp_path;b.campus_login_generation=0
    saved=[dict(name='JAAuthCookie',domain='jaccount.sjtu.edu.cn',path='/',value='synthetic-current',secure=True,http_only=True,expires=None)]
    monkeypatch.setattr(campus_web_session,'saved_sso_rows',lambda *args:saved)
    monkeypatch.setattr(windows.threading,'Thread',lambda target,**kwargs:SimpleNamespace(start=target))
    b.session_cache.load=lambda:[];b.session_cache.invalidate_pending=Mock()
    old=SimpleNamespace(Name='JAAuthCookie',Domain='jaccount.sjtu.edu.cn',Path='/',Value='synthetic-old',IsSecure=True,IsHttpOnly=True,IsSession=True)
    b._get_cookies=lambda completed:completed([old],None)
    b._continue=lambda task,completed:completed(None,None)
    b.core.CookieManager.CreateCookie=lambda *args:SimpleNamespace()
    b.core.CookieManager.AddOrUpdateCookie=Mock()
    b._restore_session()
    b.core.CookieManager.DeleteAllCookies.assert_called_once()
    b.core.Profile.ClearBrowsingDataAsync.assert_called_once()
    b.session_cache.invalidate_pending.assert_called_once()
    assert b.core.CookieManager.AddOrUpdateCookie.call_count==1 and b.session_ready


def test_late_identity_replacement_after_clear_never_injects_cookie(tmp_path,monkeypatch):
    from sjtu_learning_assistant import campus_web_session
    b=browser();b.support_root=tmp_path;b.campus_login_generation=0;b.session_ready=False
    saved=[dict(name='JAAuthCookie',domain='jaccount.sjtu.edu.cn',path='/',value='synthetic-current',secure=True,http_only=True,expires=None)]
    monkeypatch.setattr(campus_web_session,'saved_sso_rows',lambda *args:saved)
    monkeypatch.setattr(windows.threading,'Thread',lambda target,**kwargs:SimpleNamespace(start=target))
    b.session_cache.load=lambda:[];b.session_cache.invalidate_pending=Mock()
    old=SimpleNamespace(Name='JAAuthCookie',Domain='jaccount.sjtu.edu.cn',Path='/',Value='synthetic-old',IsSecure=True,IsHttpOnly=True,IsSession=True)
    b._get_cookies=lambda completed:completed([old],None)
    pending=[];b._continue=lambda task,completed:pending.append(completed)
    b.core.CookieManager.AddOrUpdateCookie=Mock()
    b._restore_session()
    b.clearing=True;b.session_generation+=1
    pending[0](None,None)
    b.core.CookieManager.AddOrUpdateCookie.assert_not_called()
    assert not b.session_ready


@pytest.mark.parametrize('target, user', [('https://jaccount.sjtu.edu.cn/',False),('file:///private/data',True)])
def test_new_window_rejects_background_and_file_scheme_without_replacing_main_page(target,user):
    b = browser()
    args = SimpleNamespace(Uri=target, Handled=False,IsUserInitiated=user,GetDeferral=Mock())
    b._new_window(None, args)
    assert args.Handled
    b.core.Navigate.assert_not_called()
    args.GetDeferral.assert_not_called()
    b.net.forms.Form.assert_not_called()


def test_clear_invalidates_cookie_generation_and_waits_for_native_data_clear():
    b = browser()
    pending = []
    b._continue = lambda task, completed: pending.append(completed)
    b.clear()
    assert b.clearing and b.session_generation == 1
    b.session_cache.clear.assert_called_once()
    b.core.CookieManager.DeleteAllCookies.assert_called_once()
    assert not b.stopping
    pending[0](None, None)
    assert b.stopping and b.session_generation == 2
    assert json.loads(b.event_stream.getvalue().splitlines()[-1])['phase'] == 'cleared'
    b.web.Dispose.assert_called_once()
    b.on_host_shutdown.assert_called_once_with()


def test_failed_native_clear_has_failed_receipt_and_nonzero_exit():
    b = browser()
    b._continue = lambda task, completed: completed(None, RuntimeError())
    b.clear()
    assert b.phase == 'failed'
    b.on_host_shutdown.assert_called_once_with(1)


def test_private_cookie_read_does_not_publish_cookie_and_rejects_stale_callback():
    b = browser()
    rows = [dict(name='JAAuthCookie', domain='jaccount.sjtu.edu.cn', path='/', value='test-only')]
    b.cookie_rows = lambda _: rows
    b._get_cookies = lambda completed: completed([], None)
    assert b.live_cookie_rows() == rows
    assert b.event_stream.getvalue() == ''
    def stale(completed):
        b.session_generation += 1
        completed([], None)
    b._get_cookies = stale
    with pytest.raises(RuntimeError): b.live_cookie_rows(.01)


def test_cookie_conversion_preserves_httponly_and_excludes_external_domain():
    c = SimpleNamespace(Name='JAAuthCookie', Domain='jaccount.sjtu.edu.cn', Path='/',
        Value='test-only', IsSecure=True, IsHttpOnly=True, IsSession=True)
    other = SimpleNamespace(**(c.__dict__ | {'Domain': 'outside.example'}))
    rows = windows.WindowsCampusBrowser.cookie_rows([c, other])
    assert len(rows) == 1 and rows[0]['http_only'] is True and rows[0]['expires'] is None


def test_isolated_cdp_executes_async_fixed_script_and_rejects_old_navigation():
    b = browser()
    calls, pending = [], []
    def cdp(method, args, completed):
        calls.append((method, args))
        if method == 'Page.getFrameTree': completed({'frameTree': {'frame': {'id': 'main'}}}, None)
        elif method == 'Page.createIsolatedWorld': completed({'executionContextId': 9}, None)
        else: pending.append(completed)
    b._cdp = cdp
    results = []
    b.evaluate_fixed('return request.action;', {'action': 'probe'}, lambda *args: results.append(args), async_body=True)
    assert calls[1][0] == 'Page.createIsolatedWorld'
    params = calls[2][1]
    assert params['contextId'] == 9 and params['awaitPromise'] is True
    assert 'async function(request)' in params['expression']
    b.navigation_generation += 1
    pending[0]({'result': {'value': 'probe'}}, None)
    assert results[0][0] is None and isinstance(results[0][1], RuntimeError)


def test_canvas_connection_only_reports_signed_in_after_real_probe(monkeypatch):
    b = browser()
    b.site, b.web.Source = 'canvas', 'https://oc.sjtu.edu.cn/'
    def evaluate(source, args, completed, **_): completed(True, None)
    b.evaluate_fixed = evaluate
    b.connect_canvas({'request_id': 'a' * 32})
    messages = [json.loads(line) for line in b.event_stream.getvalue().splitlines()]
    result = next(m for m in messages if m.get('type') == 'canvas_connection')['result']
    assert result['status'] == 'signed_in' and result['reused'] is True
    assert 'ticket' not in b.event_stream.getvalue()


def test_native_launcher_preserves_process_protocol_and_queues_on_host_ui(tmp_path, monkeypatch):
    queue = []
    parent = SimpleNamespace(IsDisposed=False, InvokeRequired=True, BeginInvoke=queue.append)
    monkeypatch.setitem(sys.modules, 'System', SimpleNamespace(Action=lambda fn: fn))
    monkeypatch.setattr(sys, 'platform', 'win32')
    fake = SimpleNamespace(event_stream=None, host_parent=None, on_host_shutdown=None,
        create_window=Mock(), handle=Mock(), shutdown=Mock())
    monkeypatch.setattr(windows, 'WindowsCampusBrowser', Mock(return_value=fake))
    process = native_launcher(lambda: parent)(['app', '--profile', 'default', '--site', 'canvas'],
        env={'SJTU_APP_SUPPORT_DIR': str(tmp_path)})
    assert process.poll() is None and len(queue) == 1
    queue.pop(0)()
    assert process.browser is fake and fake.host_parent is parent
    process.stdin.write(json.dumps(dict(command='mount', site='canvas', revision=2)) + '\n')
    process.stdin.flush()
    queue.pop(0)()
    fake.handle.assert_called_once()
    process.handle(dict(command='mount', site='canvas', revision=1))
    fake.handle.assert_called_once()
    process.complete()
    assert process.poll() == 0 and process.wait(0) == 0


def test_windows_and_macos_availability_remain_separate(monkeypatch):
    from sjtu_learning_assistant import campus_web
    monkeypatch.setattr(sys, 'platform', 'win32')
    assert campus_web.available()
    monkeypatch.setattr(sys, 'platform', 'linux')
    assert not campus_web.available()


def test_startup_timeout_replies_to_queued_canvas_and_private_cookie_requests():
    b = browser()
    b.session_ready = False
    b.session_pending = [dict(command='canvas_connect', request_id='a' * 32),
        dict(command='school_model_cookies', request_id='b' * 32),
        dict(command='navigate', request_id='c' * 32)]
    b._startup_timeout()
    assert b.stopping and b.phase == 'failed' and b.session_pending == []
    messages = [json.loads(line) for line in b.event_stream.getvalue().splitlines()]
    assert messages[0]['type'] == 'canvas_connection' and messages[0]['result']['status'] == 'invalid_response'
    assert messages[1]['type'] == 'school_model_cookies' and messages[1]['cookies'] == []
    assert messages[2]['result']['category'] == 'execution'
    b.on_host_shutdown.assert_called_once_with(1)


def test_old_core_deadline_cannot_abort_active_private_session_restore():
    b = browser()
    b.session_ready = False
    b._startup_stage = 'session'
    b._fail_startup = Mock()
    b._startup_timeout('core', b.session_generation)
    b._fail_startup.assert_not_called()
    b._startup_timeout('session', b.session_generation)
    b._fail_startup.assert_called_once()


def test_core_completion_starts_separate_session_deadline_and_never_reissues_ensure():
    b = browser()
    b.session_ready = False
    b._startup_stage = 'core'
    b.core.Settings = SimpleNamespace()
    b.core.NewWindowRequested, b.core.SourceChanged, b.core.DownloadStarting = Event(), Event(), Event()
    b.web.CoreWebView2 = b.core
    b._restore_session, b._fail_startup = Mock(), Mock()
    b._initialized(b.web, SimpleNamespace(IsSuccess=True))
    assert b._startup_stage == 'session'
    assert b.schedule.call_args.args[0] == windows.SESSION_STARTUP_SECONDS
    b._restore_session.assert_called_once()
    b._startup_timeout('core', b.session_generation)
    b._fail_startup.assert_not_called()
    b.schedule.call_args.args[1]()
    b._fail_startup.assert_called_once()


@pytest.mark.parametrize('state', ('generation', 'clearing', 'stopping', 'ready'))
def test_startup_deadlines_cannot_abort_new_closed_or_ready_context(state):
    b = browser()
    b.session_ready = False
    b._startup_stage = 'session'
    b._fail_startup = Mock()
    prior = b.session_generation
    if state == 'generation':b.session_generation += 1
    elif state == 'ready':
        b._startup_stage = 'ready'
        b.session_ready = True
    else:setattr(b, state, True)
    b._startup_timeout('session', prior)
    b._fail_startup.assert_not_called()


def test_restore_thread_failure_releases_host_instead_of_remaining_opening():
    b = browser()
    b.session_ready, b.phase = False, 'opening'
    b.session_cache.load = Mock(side_effect=RuntimeError('synthetic store error'))
    done = threading.Event()
    b.on_host_shutdown = lambda code: done.set()
    b._restore_session()
    assert done.wait(1)
    assert b.stopping and b.phase == 'failed'


def test_synchronous_native_cookie_failure_always_completes_callback():
    b = browser()
    b.core.CookieManager.GetCookiesAsync = Mock(side_effect=RuntimeError('native disposed'))
    results = []
    b._get_cookies(lambda *value: results.append(value))
    assert results[0][0] is None and isinstance(results[0][1], RuntimeError)
    with pytest.raises(RuntimeError): b.live_cookie_rows(.01)


def test_ui_cookie_read_pumps_queued_completion_without_deadlock():
    b = browser()
    pending = []
    b.cookie_rows = lambda _: []
    b._get_cookies = lambda callback: pending.append(lambda: callback([], None))
    b.net.forms.Application.DoEvents = lambda: pending.pop(0)()
    assert b.live_cookie_rows(.1) == []
    assert pending == []


def test_synchronous_clear_error_and_timed_out_clear_finish_once():
    b = browser()
    b.core.Stop = Mock(side_effect=RuntimeError('native disposed'))
    b.clear()
    assert b.stopping and b.phase == 'failed'
    b.on_host_shutdown.assert_called_once_with(1)
    b = browser()
    pending = []
    b._continue = lambda task, callback: pending.append(callback)
    b.clear()
    delay, callback = b.schedule.call_args.args
    assert delay == 12
    callback()
    assert b.stopping and b.phase == 'failed'
    pending[0](None, None)
    b.on_host_shutdown.assert_called_once_with(1)


def test_native_commands_before_initialize_are_replayed_and_closed_host_is_safe(tmp_path, monkeypatch):
    queue = []
    parent = SimpleNamespace(IsDisposed=False, InvokeRequired=True, BeginInvoke=queue.append)
    monkeypatch.setitem(sys.modules, 'System', SimpleNamespace(Action=lambda fn: fn))
    monkeypatch.setattr(sys, 'platform', 'win32')
    fake = SimpleNamespace(event_stream=None, host_parent=None, on_host_shutdown=None,
        create_window=Mock(), handle=Mock(), shutdown=Mock())
    monkeypatch.setattr(windows, 'WindowsCampusBrowser', Mock(return_value=fake))
    process = native_launcher(lambda: parent)(['app', '--profile', 'default', '--site', 'canvas'],
        env={'SJTU_APP_SUPPORT_DIR': str(tmp_path)})
    value = dict(command='open', site='canvas')
    process.handle(value)
    assert process.pending_commands == [value]
    queue.pop(0)()
    fake.handle.assert_called_once_with(value)
    parent.IsDisposed = True
    process.stdin.close(force=True)
    assert process.wait(0) == 0
    with pytest.raises(OSError): process.stdin.write('{}\n')


def test_spa_source_change_finishes_navigation_and_old_document_completion_is_ignored():
    b = browser()
    b.phase, b.pending_navigation = 'opening', 'a' * 32
    b._source_changed(None, SimpleNamespace(IsNewDocument=False))
    assert b.phase == 'loaded' and b.pending_navigation is None
    b.phase, b._navigation_id = 'opening', 2
    b.checkpoint_session = Mock()
    b._navigation_completed(None, SimpleNamespace(IsSuccess=True, NavigationId=1))
    assert b.phase == 'opening'
    b.checkpoint_session.assert_not_called()


def test_native_navigation_error_returns_one_error_receipt_and_failed_state():
    b = browser()
    b.core.Navigate = Mock(side_effect=RuntimeError('native disposed'))
    b.handle(dict(command='navigate', action='url', site='questionnaire',
        url='https://wj.sjtu.edu.cn/questionnaire/list', request_id='a' * 32))
    assert b.phase == 'failed'
    messages = [json.loads(line) for line in b.event_stream.getvalue().splitlines()]
    replies = [value for value in messages if value.get('request_id') == 'a' * 32]
    assert len(replies) == 1 and replies[0]['result']['category'] == 'execution'


def test_explicit_window_reparents_same_webview_preserves_draft_and_ignores_late_mounts():
    b = browser()
    b.mount(dict(x=600, y=100, width=400, height=500), True, lease_ms=4000)
    original, container, core = b.web, b.host_container, b.core
    b.web.draft = 'synthetic-unsaved-form'
    lease = b.mount_lease_token
    b.handle(dict(command='present', mode='window', site=b.site))
    form = b.surface_window
    assert container.Parent is form and b.placement == 'detached' and form.Visible
    assert b.surface_mode == 'window' and b.web is original and b.core is core
    assert b.web.draft == 'synthetic-unsaved-form' and b.web.ZoomFactor == 1
    b.mount({}, False)
    b.mount(dict(x=0, y=0, width=100, height=100), True, detached=True)
    b.expire_mount_lease(lease)
    b.expire_mount_lease(b.mount_lease_token)
    assert b.placement == 'detached' and container.Parent is form and form.Visible
    assert json.loads(b.event_stream.getvalue().splitlines()[-1])['visibility'] == 'visible'
    b.core.Navigate.assert_not_called()
    form.Close()
    assert b.placement == 'hidden' and b.surface_mode == 'window' and not form.Visible
    assert not form.IsDisposed and not b.web.IsDisposed
    b.mount(dict(x=0, y=0, width=100, height=100), True)
    assert b.placement == 'hidden' and container.Parent is form
    b.present_surface('window')
    assert form.Visible and b.surface_window is form and b.web.draft == 'synthetic-unsaved-form'
    b.present_surface('embedded')
    assert container.Parent is b.host_parent and b.placement == 'embedded' and not form.Visible
    assert (container.Location.X,container.Location.Y)==(600,100)
    b.core.Navigate.assert_not_called()


def test_explicit_hidden_waits_for_present_embedded_and_window_resize_is_native_client_size():
    b = browser()
    b.present_surface('window')
    b.surface_window.ClientSize = SimpleNamespace(Width=720,Height=480)
    b.surface_window.Resize.fire(b.surface_window,None)
    assert (b.web.Size.Width,b.web.Size.Height)==(720,480) and not b.host_container.AutoScroll
    b.present_surface('hidden')
    b.mount(dict(x=100,y=100,width=300,height=300),True)
    assert b.placement=='hidden' and b.surface_mode=='hidden'
    b.present_surface('embedded')
    assert b.host_container.Parent is b.host_parent and b.placement=='hidden'
    b.mount(dict(x=100,y=100,width=300,height=300),True,detached=True)
    assert b.placement=='embedded'


def test_owned_surface_window_does_not_cancel_host_or_system_shutdown():
    b=browser();b.present_surface('window')
    for reason in ('owner','windows_shutdown','application_exit'):
        args=SimpleNamespace(Cancel=False,CloseReason=reason)
        b._close_surface_window(b.surface_window,args)
        assert not args.Cancel
    args=SimpleNamespace(Cancel=False,CloseReason='user')
    b._close_surface_window(b.surface_window,args)
    assert args.Cancel and b.placement=='hidden' and not b.surface_window.Visible


def test_present_before_session_ready_never_navigates_and_background_open_does_not_focus():
    b=browser();b.session_ready=False
    b.handle(dict(command='present',mode='window',site=b.site))
    assert b.placement=='detached' and not b.session_pending
    form=b.surface_window
    b.session_ready=True
    b.handle(dict(command='open',site='canvas'))
    b.core.Navigate.assert_called_once()
    assert form.Show.call_count==1 and form.Activate.call_count==1
    with pytest.raises(ValueError): b.present_surface('invalid')


def test_invalid_present_reports_a_bounded_failure_without_navigating():
    b=browser()
    b.handle(dict(command='present',mode='invalid',request_id='a'*32))
    assert b.phase=='failed' and b.surface_mode=='embedded'
    messages=[json.loads(line) for line in b.event_stream.getvalue().splitlines()]
    assert messages[0]['result']['category']=='execution'
    b.core.Navigate.assert_not_called()


def popup_request(b, target='https://wj.sjtu.edu.cn/q/synthetic'):
    deferral=SimpleNamespace(Complete=Mock())
    args=SimpleNamespace(Uri=target,Handled=False,IsUserInitiated=True,NewWindow=None,
        GetDeferral=lambda:deferral)
    b._new_window(b.core,args)
    return args,deferral,b._popups[-1]


def finish_popup(record, success=True):
    record['web'].CoreWebView2InitializationCompleted.fire(record['web'],SimpleNamespace(IsSuccess=success))


def test_user_popup_uses_same_environment_and_profile_without_touching_main_draft():
    b=browser();b.web.draft='synthetic-main-draft'
    args,deferral,record=popup_request(b)
    child=record['web']
    assert child.CreationProperties is b.web.CreationProperties
    child.EnsureCoreWebView2Async.assert_called_once_with(b.core.Environment)
    assert args.Handled and args.NewWindow is None
    deferral.Complete.assert_not_called()
    finish_popup(record)
    assert args.NewWindow is child.CoreWebView2 and record['form'].Visible
    deferral.Complete.assert_called_once()
    assert not child.CoreWebView2.Settings.IsWebMessageEnabled
    assert not child.CoreWebView2.Settings.AreHostObjectsAllowed
    assert b.web.draft=='synthetic-main-draft'
    b.core.Navigate.assert_not_called()
    invalid=SimpleNamespace(Uri='file:///private/data',Cancel=False)
    child.NavigationStarting.fire(child,invalid)
    assert invalid.Cancel
    record['form'].Close()
    assert not b._popups and child.IsDisposed
    assert not b.web.IsDisposed
    deferral.Complete.assert_called_once()


def test_popup_limit_includes_initializing_windows_and_disposal_recovers_capacity():
    b=browser();records=[popup_request(b) for _ in range(3)]
    blocked=SimpleNamespace(Uri='https://wj.sjtu.edu.cn/q/fourth',Handled=False,
        IsUserInitiated=True,GetDeferral=Mock())
    b._new_window(b.core,blocked)
    assert blocked.Handled and len(b._popups)==3
    blocked.GetDeferral.assert_not_called()
    b._dispose_popup(records[0][2])
    popup_request(b)
    assert len(b._popups)==3
    records[0][1].Complete.assert_called_once()


@pytest.mark.parametrize('failure',['initialization','timeout','shutdown'])
def test_popup_failure_releases_deferral_once_and_late_initialization_cannot_show(failure):
    b=browser();args,deferral,record=popup_request(b)
    initialized=record['initialized']
    if failure=='initialization': finish_popup(record,False)
    elif failure=='timeout':
        delay,callback=b.schedule.call_args.args
        assert delay==15
        callback()
    else: b.shutdown()
    assert not b._popups and record['web'].IsDisposed and record['form'].IsDisposed
    deferral.Complete.assert_called_once()
    initialized(record['web'],SimpleNamespace(IsSuccess=True))
    assert args.NewWindow is None and not record['form'].Show.called
    deferral.Complete.assert_called_once()


def test_native_window_close_requested_disposes_popup_and_shutdown_releases_primary_window():
    b=browser();b.present_surface('window')
    primary=b.surface_window
    args,deferral,record=popup_request(b)
    finish_popup(record)
    record['core'].WindowCloseRequested.fire(record['core'],None)
    assert not b._popups and record['web'].IsDisposed and record['form'].IsDisposed
    b.shutdown()
    assert primary.IsDisposed and b.host_container.IsDisposed and b.web.IsDisposed
    b.on_host_shutdown.assert_called_once_with()


def test_clear_disposes_initializing_popups_before_native_clear_and_rejects_late_completion():
    b=browser();args,deferral,record=popup_request(b)
    initialized=record['initialized']
    pending=[]
    b._continue=lambda task,completed:pending.append(completed)
    b.clear()
    assert b.clearing and not b.stopping and not b._popups
    assert record['web'].IsDisposed and record['form'].IsDisposed
    deferral.Complete.assert_called_once()
    initialized(record['web'],SimpleNamespace(IsSuccess=True))
    assert args.NewWindow is None
    record['form'].Show.assert_not_called()
    pending[0](None,None)
    assert b.stopping
