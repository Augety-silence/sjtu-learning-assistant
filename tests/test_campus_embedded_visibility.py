"""执行Mac真实方法，核对显式窗口、侧栏租约与页面生命周期。"""
import ast
from pathlib import Path
from types import SimpleNamespace

from sjtu_learning_assistant.campus_web_layout import clipped_scaled_rect

SOURCE=Path(__file__).parents[1]/'sjtu_learning_assistant/campus_web_macos.py'

def method(cls, name, globals=None):
    tree=ast.parse(SOURCE.read_text())
    body=next(c for c in tree.body if isinstance(c,ast.ClassDef) and c.name==cls)
    fn=next(f for f in body.body if isinstance(f,ast.FunctionDef) and f.name==name)
    fn.decorator_list=[]
    module=ast.Module(body=[fn],type_ignores=[])
    env={'clipped_scaled_rect':clipped_scaled_rect,**(globals or {})}
    exec(compile(ast.fix_missing_locations(module),str(SOURCE),'exec'),env)
    return env[name]

class Window:
    def __init__(self):self.front_count=0;self.visible=False
    def orderOut_(self,_):self.visible=False
    def makeKeyAndOrderFront_(self,_):self.front_count+=1;self.visible=True
    def contentView(self):return self.content
    def isVisible(self):return self.visible
class Surface:
    def __init__(self,parent):self.parent=parent;self.hidden=True;self.rect=None
    def setHidden_(self,value):self.hidden=value
    def superview(self):return self.parent
    def removeFromSuperview(self):self.parent=None
    def setAutoresizingMask_(self,_):pass
    def setFrame_(self,value):self.rect=value
    def frame(self):return SimpleNamespace(size=SimpleNamespace(width=self.rect[2],height=self.rect[3]))
    def setHasHorizontalScroller_(self,value):self.horizontal=value
    def resizeSubviewsWithOldSize_(self,_):pass
class Parent:
    def bounds(self):return SimpleNamespace(size=SimpleNamespace(width=1200,height=800))
    def isFlipped(self):return False
    def addSubview_(self,view):view.parent=self

def browser():
    parent=Parent();surface=Surface(parent);window=Window()
    return SimpleNamespace(stopping=False,mount_lease_token=0,controlled=True,host_parent=parent,host_container=surface,window=window,
        phase='loaded',web='same-webview',placement='hidden',probe_started=True,emit=lambda *_:None)

def test_background_open_preserves_hidden_or_embedded_state_without_window():
    show=method('CampusBrowser','show_primary')
    b=browser();show(b)
    assert b.host_container.hidden and b.window.front_count==0
    b.host_container.hidden=False;b.placement='embedded';show(b)
    assert not b.host_container.hidden and b.placement=='embedded' and b.window.front_count==0

def test_old_detach_request_and_close_stay_in_host_without_new_window():
    mount=method('CampusBrowser','mount',{'Foundation':SimpleNamespace(NSMakeRect=lambda *args:args)})
    b=browser();rect={'x':600,'y':100,'width':400,'height':500}
    mount(b,rect,True,True)
    assert b.placement=='embedded' and b.host_container.parent is b.host_parent
    assert b.host_container.rect==(600,200,400,500) and not b.host_container.hidden
    mount(b,rect,False,True)
    assert b.placement=='hidden' and b.host_container.hidden and b.window.front_count==0
    method('CampusBrowser','show_primary')(b)
    assert b.host_container.hidden and b.web=='same-webview'

def test_target_blank_creates_configured_popup_without_navigating_original():
    from unittest.mock import Mock
    view=Mock();popup=object();config=object()
    owner=SimpleNamespace(controlled=True,emit=Mock(),popup_source_visible=Mock(return_value=True),
        create_window=Mock(return_value=popup))
    delegate=SimpleNamespace(owner=owner)
    request=SimpleNamespace(URL=lambda:SimpleNamespace(absoluteString=lambda:'https://wj.sjtu.edu.cn/questionnaire'))
    action=SimpleNamespace(request=lambda:request)
    fn=method('CampusWebDelegate','webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_',{'navigation_kind':lambda _:'campus'})
    assert fn(delegate,view,config,action,None) is popup
    owner.create_window.assert_called_once_with(config=config,popup=True)
    view.loadRequest_.assert_not_called()
    owner.popup_source_visible.return_value=False
    assert fn(delegate,view,config,action,None) is None
    owner.create_window.assert_called_once()


def test_controlled_host_builds_webview_without_allocating_hidden_window():
    from unittest.mock import Mock
    view=Mock();surface=Mock();config=Mock()
    appkit=SimpleNamespace(NSWindow=Mock())
    webkit=SimpleNamespace(WKWebView=Mock())
    webkit.WKWebView.alloc.return_value.initWithFrame_configuration_.return_value=view
    make_surface=Mock(return_value=surface)
    create=method('CampusBrowser','create_window',dict(AppKit=appkit,WebKit=webkit,
        Foundation=SimpleNamespace(NSMakeRect=lambda x,y,w,h:(x,y,w,h)),campus_scroll_surface=make_surface))
    b=SimpleNamespace(controlled=True,web=None,window=None,store=object(),delegate=object(),views={},
        scroll_surfaces={},restore_session=Mock())
    assert create(b,config=config,show=False) is view
    assert b.window is None and b.host_container is surface
    assert b.views[view]==(None,None,None)
    appkit.NSWindow.alloc.assert_not_called()
    surface.setHidden_.assert_called_once_with(True)
    view.setNavigationDelegate_.assert_called_once_with(b.delegate)
    b.restore_session.assert_called_once()
    assert create(b,config=config) is view
    make_surface.assert_called_once()


def test_windowless_hide_remount_and_expired_lease_keep_same_page():
    from types import MethodType
    b=browser();b.window=None
    b.hide_primary=MethodType(method('CampusBrowser','hide_primary'),b)
    original=b.web
    mount=method('CampusBrowser','mount',dict(Foundation=SimpleNamespace(NSMakeRect=lambda x,y,w,h:(x,y,w,h))))
    rect=dict(x=600,y=100,width=400,height=500)
    mount(b,rect,True,False)
    assert b.placement=='embedded' and not b.host_container.hidden
    b.hide_primary()
    assert b.placement=='hidden' and b.host_container.hidden and b.web is original
    mount(b,rect,True,False)
    expire=method('CampusBrowser','expire_mount_lease')
    expire(b,b.mount_lease_token-1)
    assert b.placement=='embedded'
    expire(b,b.mount_lease_token)
    assert b.placement=='hidden' and b.web is original
    method('CampusBrowser','show_primary')(b)
    assert b.placement=='hidden'
    mount(b,rect,True,True)
    assert b.placement=='embedded' and b.web is original and b.window is None


def test_windowless_webview_close_hides_instead_of_stopping_session():
    from unittest.mock import Mock
    view=object()
    owner=SimpleNamespace(controlled=True,web=view,views={view:(None,None,None)},hide_primary=Mock())
    method('CampusWebDelegate','webViewDidClose_')(SimpleNamespace(owner=owner),view)
    owner.hide_primary.assert_called_once()


def test_windowless_shutdown_releases_surface_and_delegates_after_checkpoint():
    from types import MethodType
    from unittest.mock import Mock
    view=Mock();surface=Mock();pending=[]
    b=SimpleNamespace(stopping=False,web=view,window=None,host_container=surface,
        views={view:(None,None,None)},scroll_surfaces={view:surface},cancel_canvas_connection=Mock(),
        checkpoint_session=pending.append,on_host_shutdown=Mock())
    b.release_view=MethodType(method('CampusBrowser','release_view'),b)
    shutdown=method('CampusBrowser','shutdown')
    shutdown(b)
    assert b.stopping and len(pending)==1 and b.web is view
    shutdown(b)
    assert len(pending)==1
    pending[0]()
    assert b.web is None and b.window is None and b.host_container is None
    assert not b.views and not b.scroll_surfaces
    view.stopLoading.assert_called_once()
    view.setNavigationDelegate_.assert_called_once_with(None)
    view.setUIDelegate_.assert_called_once_with(None)
    surface.remove_wheel_monitor.assert_called_once()
    surface.removeFromSuperview.assert_called_once()
    b.on_host_shutdown.assert_called_once()
    b.release_view(view)
    view.stopLoading.assert_called_once()


def presentation_browser():
    from types import MethodType
    from unittest.mock import Mock
    b=browser();b.window=None;b.surface_mode='embedded';b.views={b.web:(None,None,None)}
    window=Window();window.content=Parent()
    def attach(view,scroll,**_):
        assert view is b.web and scroll is b.host_container
        scroll.removeFromSuperview();window.content.addSubview_(scroll)
        return window,None,None
    b.attach_window=Mock(side_effect=attach)
    b.hide_primary=MethodType(method('CampusBrowser','hide_primary'),b)
    b.present_surface=MethodType(method('CampusBrowser','present_surface',dict(
        AppKit=SimpleNamespace(NSViewWidthSizable=1,NSViewHeightSizable=2),
        Foundation=SimpleNamespace(NSMakeRect=lambda *args:args))),b)
    return b


def test_explicit_window_survives_late_sidebar_mount_and_expired_lease():
    b=presentation_browser();primary=b.web
    mount=method('CampusBrowser','mount',{'Foundation':SimpleNamespace(NSMakeRect=lambda *args:args)})
    rect=dict(x=600,y=100,width=400,height=500)
    mount(b,rect,True,False);old_lease=b.mount_lease_token
    b.present_surface('window')
    assert b.web is primary and b.placement=='detached' and b.window.visible
    assert b.host_container.parent is b.window.content and not b.host_container.hidden
    mount(b,rect,False,False)
    method('CampusBrowser','expire_mount_lease')(b,old_lease)
    method('CampusBrowser','show_primary')(b)
    assert b.placement=='detached' and b.window.visible and b.window.front_count==1
    assert b.views[primary][0] is b.window


def test_close_reopen_keeps_primary_and_requires_explicit_embed():
    b=presentation_browser();primary=b.web
    b.present_surface('window');window=b.window
    delegate=SimpleNamespace(owner=b);b.cancel_canvas_connection=lambda:None
    assert method('CampusWebDelegate','windowShouldClose_')(delegate,window) is False
    assert b.placement=='hidden' and b.surface_mode=='window' and b.web is primary
    mount=method('CampusBrowser','mount',{'Foundation':SimpleNamespace(NSMakeRect=lambda *args:args)})
    rect=dict(x=600,y=100,width=400,height=500)
    mount(b,rect,True,False)
    assert b.placement=='hidden' and not window.visible
    b.present_surface('window')
    assert b.window is window and b.attach_window.call_count==1 and b.web is primary
    b.present_surface('embedded');mount(b,rect,True,False)
    assert b.placement=='embedded' and b.host_container.parent is b.host_parent
    assert not window.visible and b.web is primary
    b.present_surface('hidden');mount(b,rect,True,False)
    assert b.surface_mode=='hidden' and b.placement=='hidden'


def test_popup_visibility_and_limit_are_bounded_to_visible_page():
    from unittest.mock import Mock
    b=presentation_browser();b.stopping=False;b.clearing=False
    visible=method('CampusBrowser','popup_source_visible')
    assert not visible(b,b.web)
    b.placement='embedded';assert visible(b,b.web)
    b.present_surface('window');assert visible(b,b.web)
    b.hide_primary();assert not visible(b,b.web)
    popup=Mock();window=Window();window.visible=True
    b.views[popup]=(window,None,None)
    assert visible(b,popup)
    b.clearing=True;assert not visible(b,popup)
    b.clearing=False;b.popup_limit=1
    create=method('CampusBrowser','create_window')
    assert create(b,popup=True) is None


def test_popup_creation_uses_same_store_and_keeps_primary_identity():
    from unittest.mock import Mock
    b=presentation_browser();b.store=object();b.delegate=object();b.scroll_surfaces={};b.popup_limit=3
    primary=b.web;primary_window=b.window
    view=Mock();config=Mock();surface=Mock();window=Mock()
    webkit=SimpleNamespace(WKWebView=Mock())
    webkit.WKWebView.alloc.return_value.initWithFrame_configuration_.return_value=view
    b.attach_window=Mock(return_value=(window,None,None))
    create=method('CampusBrowser','create_window',dict(WebKit=webkit,
        Foundation=SimpleNamespace(NSMakeRect=lambda *args:args),campus_scroll_surface=Mock(return_value=surface)))
    assert create(b,config=config,popup=True) is view
    assert b.web is primary and b.window is primary_window
    config.setWebsiteDataStore_.assert_called_once_with(b.store)
    config.preferences().setJavaScriptCanOpenWindowsAutomatically_.assert_called_once_with(False)
    assert b.views[view][0] is window and b.scroll_surfaces[view] is surface
    window.makeKeyAndOrderFront_.assert_called_once_with(None)


def test_popup_close_releases_only_child_and_primary_web_close_hides():
    from types import MethodType
    from unittest.mock import Mock
    primary=Mock();child=Mock();primary_window=Mock();child_window=Mock();surface=Mock()
    b=SimpleNamespace(controlled=True,stopping=False,web=primary,window=primary_window,host_container=Mock(),
        scroll_surfaces={child:surface},views={primary:(primary_window,None,None),child:(child_window,None,None)},
        hide_primary=Mock(),shutdown=Mock())
    b.release_view=MethodType(method('CampusBrowser','release_view'),b)
    method('CampusBrowser','window_closed')(b,child_window)
    assert b.views=={primary:(primary_window,None,None)} and b.web is primary
    child.stopLoading.assert_called_once();surface.remove_wheel_monitor.assert_called_once();b.shutdown.assert_not_called()
    method('CampusWebDelegate','webViewDidClose_')(SimpleNamespace(owner=b),primary)
    b.hide_primary.assert_called_once();primary_window.close.assert_not_called()


def test_native_window_has_only_full_height_page_and_system_title():
    from unittest.mock import Mock
    window=Mock();content=window.contentView.return_value
    content.bounds.return_value=SimpleNamespace(size=SimpleNamespace(width=1040,height=780))
    appkit=SimpleNamespace(NSWindow=Mock(),NSWindowStyleMaskTitled=1,NSWindowStyleMaskClosable=2,
        NSWindowStyleMaskResizable=4,NSWindowStyleMaskMiniaturizable=8,NSBackingStoreBuffered=0,
        NSViewWidthSizable=16,NSViewHeightSizable=32)
    appkit.NSWindow.alloc.return_value.initWithContentRect_styleMask_backing_defer_.return_value=window
    attach=method('CampusBrowser','attach_window',dict(AppKit=appkit,SITES={'web':('网页','https://example.com/')},
        Foundation=SimpleNamespace(NSMakeRect=lambda *args:args,NSMakeSize=lambda *args:args)))
    surface=Mock();surface.frame.return_value=SimpleNamespace(size=SimpleNamespace(width=1040,height=780))
    b=SimpleNamespace(site='web',delegate=object(),controlled=True)
    assert attach(b,Mock(),surface,popup=True)==(window,None,None)
    surface.setFrame_.assert_called_once_with((0,0,1040,780))
    content.addSubview_.assert_called_once_with(surface)
    window.setTitle_.assert_called_once_with('网页')


def test_presented_page_fills_entire_content_height_without_toolbar_offset():
    b=presentation_browser();b.present_surface('window')
    assert b.host_container.rect==(0,0,1200,800)
