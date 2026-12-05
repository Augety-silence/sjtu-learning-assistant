"""运行原生可见性方法，核对后台执行不能打开独立浏览器。"""
import ast
from pathlib import Path
from types import SimpleNamespace

SOURCE=Path(__file__).parents[1]/'sjtu_learning_assistant/campus_web_macos.py'

def method(cls, name, globals=None):
    tree=ast.parse(SOURCE.read_text())
    body=next(c for c in tree.body if isinstance(c,ast.ClassDef) and c.name==cls)
    fn=next(f for f in body.body if isinstance(f,ast.FunctionDef) and f.name==name)
    fn.decorator_list=[]
    module=ast.Module(body=[fn],type_ignores=[])
    env=globals or {};exec(compile(ast.fix_missing_locations(module),str(SOURCE),'exec'),env)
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
    def bounds(self):return SimpleNamespace(size=SimpleNamespace(height=800))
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
