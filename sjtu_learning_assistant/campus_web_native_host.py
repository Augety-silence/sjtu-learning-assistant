"""将隔离的校内WKWebView挂在桌面窗口内；页面不注册业务桥接。"""
from __future__ import annotations
import json
import queue
import threading
import subprocess
from pathlib import Path

class EventPipe:
    def __init__(self): self.queue=queue.Queue(); self.buffer=''; self.closed=False
    def write(self,text):
        if self.closed:return
        self.buffer+=text
        while '\n' in self.buffer:
            line,self.buffer=self.buffer.split('\n',1);self.queue.put(line+'\n')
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
    def write(self,text):self.buffer+=text
    def flush(self):
        from PyObjCTools import AppHelper
        for line in self.buffer.splitlines():AppHelper.callAfter(self.process.handle,json.loads(line))
        self.buffer=''
    def close(self, *, force=False):
        from PyObjCTools import AppHelper
        import Foundation
        if Foundation.NSThread.isMainThread():self.process.finish(force=force)
        else:AppHelper.callAfter(self.process.finish, force=force)

class NativeCampusProcess:
    def __init__(self,root,profile,site,view_provider):
        from PyObjCTools import AppHelper
        self.returncode=None;self.stdout=EventPipe();self.stdin=CommandPipe(self)
        self.browser=None;self.closing=False;self.done=threading.Event();self.root=root;self.profile=profile;self.site=site;self.view_provider=view_provider
        AppHelper.callAfter(self.initialize)
    def initialize(self):
        if self.returncode is not None or getattr(self,'closing',False):return
        browser=None
        try:
            from .campus_web_macos import CampusBrowser
            browser=CampusBrowser(self.root,self.profile,self.site,controlled=True)
            browser.event_stream=self.stdout
            browser.host_parent=self.view_provider()
            browser.on_host_shutdown=self.complete
            browser.create_window(show=False)
            if self.returncode is not None or getattr(self,'closing',False):
                browser.shutdown()
                return
            # 构建完成后才公开对象，后台状态读取不能拿到半初始化的WebView。
            self.browser=browser
        except Exception:
            if browser is not None:
                try:browser.shutdown()
                except Exception:pass
            self.stdout.write(json.dumps({'phase':'failed','site':self.site,'host':''})+'\n');self.finish()
    def handle(self,value):
        if self.browser is not None and self.returncode is None:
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
    def complete(self):
        if self.returncode is not None:return
        self.returncode=0
        self.stdout.close();self.done.set()
    def poll(self):return self.returncode
    def wait(self,timeout=None):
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
    def launch(args,**kwargs):
        profile=args[args.index('--profile')+1];site=args[args.index('--site')+1]
        return NativeCampusProcess(Path(kwargs['env']['SJTU_APP_SUPPORT_DIR']),profile,site,view_provider)
    return launch
