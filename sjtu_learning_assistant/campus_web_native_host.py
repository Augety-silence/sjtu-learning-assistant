"""将隔离的校内WKWebView挂在桌面窗口内；页面不注册业务桥接。"""
from __future__ import annotations
import json
import queue
import threading
import subprocess
import sys
from pathlib import Path

class EventPipe:
    def __init__(self): self.queue=queue.Queue(); self.buffer=''; self.closed=False; self.presentation_id=None
    def write(self,text):
        if self.closed:return
        self.buffer+=text
        while '\n' in self.buffer:
            line,self.buffer=self.buffer.split('\n',1)
            if self.presentation_id:
                try:
                    value=json.loads(line)
                    if isinstance(value,dict) and 'phase' in value and 'request_id' not in value and 'type' not in value:
                        value['presentation_id']=self.presentation_id
                        line=json.dumps(value,ensure_ascii=False)
                except (ValueError,TypeError):pass
            self.queue.put(line+'\n')
    def flush(self): pass
    def __iter__(self):
        while True:
            line=self.queue.get()
            if line is None:return
            yield line
    def close(self):
        if not self.closed:self.closed=True;self.queue.put(None)

class CommandPipe:
    def __init__(self,process): self.process=process;self.buffer=''
    def write(self,text):
        if sys.platform == 'win32' and self.process.poll() is not None:raise OSError('校园网页已关闭')
        self.buffer+=text
    def flush(self):
        try:
            for line in self.buffer.splitlines():self.process.dispatch(self.process.handle,json.loads(line))
        except Exception:
            if sys.platform == 'win32':raise OSError('校园网页请求未发送') from None
            raise
        self.buffer=''
    def close(self, *, force=False):
        if sys.platform == 'win32':
            if self.process.poll() is not None:return
            try:
                if self.process.view_provider().IsDisposed:
                    self.process.complete()
                    return
            except Exception:
                self.process.complete()
                return
            self.process.dispatch(lambda: self.process.finish(force=force))
            return
        from PyObjCTools import AppHelper
        import Foundation
        if Foundation.NSThread.isMainThread():self.process.finish(force=force)
        else:AppHelper.callAfter(self.process.finish, force=force)

class NativeCampusProcess:
    def __init__(self,root,profile,site,view_provider, *, context=None, session_cache=None):
        self.returncode=None;self.stdout=EventPipe();self.stdin=CommandPipe(self)
        self.browser=None;self.closing=False;self.done=threading.Event();self.root=root;self.profile=profile;self.site=site;self.view_provider=view_provider
        self.pending_commands=[]
        self.context=context;self.session_cache=session_cache
        try:self.dispatch(self.initialize)
        except Exception:
            if sys.platform != 'win32':raise
            self.stdout.write(json.dumps({'phase':'failed','site':self.site,'host':''})+'\n')
            self.complete(1)
    def dispatch(self, callback, *args):
        if sys.platform == 'win32':
            from System import Action
            parent=self.view_provider()
            if parent.IsDisposed:raise RuntimeError('主窗口已关闭')
            if parent.InvokeRequired:parent.BeginInvoke(Action(lambda: callback(*args)))
            else:callback(*args)
        else:
            from PyObjCTools import AppHelper
            AppHelper.callAfter(callback,*args)
    def initialize(self):
        if self.returncode is not None or getattr(self,'closing',False):return
        browser=None
        try:
            if sys.platform == 'win32':
                from .campus_web_windows import WindowsCampusBrowser as CampusBrowser
            else:
                from .campus_web_macos import CampusBrowser
            browser=CampusBrowser(self.root,self.profile,self.site,controlled=True,context=self.context,session_cache=self.session_cache)
            browser.event_stream=self.stdout
            browser.host_parent=self.view_provider()
            browser.on_host_shutdown=self.complete
            browser.create_window(show=False)
            if self.returncode is not None or getattr(self,'closing',False):
                browser.shutdown()
                return
            # 构建完成后才公开对象，后台状态读取不能拿到半初始化的WebView。
            self.browser=browser
            pending,self.pending_commands=getattr(self,'pending_commands',[]),[]
            for value in pending:self.handle(value)
        except Exception:
            if sys.platform == 'win32':
                self.stdout.write(json.dumps({'phase':'failed','site':self.site,'host':''})+'\n')
                if browser is not None:
                    try:browser.shutdown(failed=True)
                    except Exception:pass
                self.complete(1)
                return
            if browser is not None:
                try:browser.shutdown()
                except Exception:pass
            self.stdout.write(json.dumps({'phase':'failed','site':self.site,'host':''})+'\n');self.finish()
    def handle(self,value):
        if self.browser is None and self.returncode is None and not getattr(self,'closing',False):
            self.pending_commands.append(value)
            return
        if self.browser is not None and self.returncode is None:
            if value.get('command')=='present':
                self.stdout.presentation_id=value.get('presentation_id')
            if value.get('command')=='mount':
                revision=value.get('revision')
                if type(revision) is int:
                    if revision < getattr(self,'last_mount_revision',-1):return
                    self.last_mount_revision=revision
                # 侧栏可见性属于布局，后台跳转站点不能阻止当前布局的隐藏请求。
            self.browser.handle(value)
    def finish(self, *, force=False):
        if self.returncode is not None and not force:return
        if getattr(self,'closing',False):
            if force:self.complete()
            return
        self.closing=True
        try:
            if self.browser is not None:self.browser.shutdown()
            else:self.complete()
        except Exception:
            self.complete()
        finally:
            if force:self.complete()
    def complete(self, returncode=0):
        if self.returncode is not None:return
        self.returncode=returncode
        self.stdout.close();self.done.set()
    def poll(self):return self.returncode
    def wait(self,timeout=None):
        if self.done.is_set():return self.returncode
        if sys.platform == 'win32':
            import time
            parent=self.view_provider()
            if not parent.InvokeRequired:
                from System.Windows.Forms import Application
                deadline=time.monotonic()+timeout if timeout is not None else float('inf')
                while not self.done.is_set():
                    if time.monotonic()>=deadline:raise subprocess.TimeoutExpired('campus-native-host',timeout)
                    Application.DoEvents();self.done.wait(.01)
            elif not self.done.wait(timeout):raise subprocess.TimeoutExpired('campus-native-host',timeout)
            return self.returncode
        import Foundation,time
        if Foundation.NSThread.isMainThread():
            deadline=time.monotonic()+timeout if timeout is not None else float('inf')
            while not self.done.is_set():
                if time.monotonic()>=deadline:raise subprocess.TimeoutExpired('campus-native-host',timeout)
                Foundation.NSRunLoop.currentRunLoop().runMode_beforeDate_(Foundation.NSDefaultRunLoopMode,Foundation.NSDate.dateWithTimeIntervalSinceNow_(.03))
        elif not self.done.wait(timeout):raise subprocess.TimeoutExpired('campus-native-host',timeout)
        return self.returncode
    def terminate(self):
        try:self.stdin.close(force=True)
        finally:self.complete()
    def kill(self):self.terminate()

def native_launcher(view_provider):
    caches={};lock=threading.RLock()
    def launch(args,**kwargs):
        profile=args[args.index('--profile')+1];site=args[args.index('--site')+1]
        context=args[args.index('--context')+1] if '--context' in args else None
        root=Path(kwargs['env']['SJTU_APP_SUPPORT_DIR'])
        from .campus_web_session import CampusSessionCache
        with lock:
            key=(root.resolve(),profile)
            if key not in caches:caches[key]=CampusSessionCache(root,profile)
            cache=caches[key]
        return NativeCampusProcess(root,profile,site,view_provider,context=context,session_cache=cache)
    return launch
