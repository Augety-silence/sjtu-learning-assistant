"""运行原生可见性方法，核对后台执行不能打开独立浏览器。"""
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

def test_target_blank_uses_current_view_instead_of_popup():
    calls=[]
    owner=SimpleNamespace(controlled=True,external=lambda *_:None,emit=lambda *_:None,
        create_window=lambda **_:calls.append('popup'))
    delegate=SimpleNamespace(owner=owner)
    request=SimpleNamespace(URL=lambda:SimpleNamespace(absoluteString=lambda:'https://wj.sjtu.edu.cn/questionnaire'))
    action=SimpleNamespace(request=lambda:request)
    view=SimpleNamespace(loadRequest_=lambda value:calls.append(value))
    fn=method('CampusWebDelegate','webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_',{'navigation_kind':lambda _:'campus'})
    assert fn(delegate,view,None,action,None) is None and calls==[request]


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
    assert create(b,config=config,popup=True) is view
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
    owner=SimpleNamespace(web=view,views={view:(None,None,None)},hide_primary=Mock())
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
