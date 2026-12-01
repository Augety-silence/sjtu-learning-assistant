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
    def close(self):
        from PyObjCTools import AppHelper
        import Foundation
        if Foundation.NSThread.isMainThread():self.process.finish()
        else:AppHelper.callAfter(self.process.finish)

class NativeCampusProcess:
    def __init__(self,root,profile,site,view_provider):
        from PyObjCTools import AppHelper
        self.returncode=None;self.stdout=EventPipe();self.stdin=CommandPipe(self)
        self.browser=None;self.done=threading.Event();self.root=root;self.profile=profile;self.site=site;self.view_provider=view_provider
        AppHelper.callAfter(self.initialize)
    def initialize(self):
        try:
            from .campus_web_macos import CampusBrowser
            self.browser=CampusBrowser(self.root,self.profile,self.site,controlled=True)
            self.browser.event_stream=self.stdout
            self.browser.host_parent=self.view_provider()
            self.browser.on_host_shutdown=self.finish
            self.browser.create_window(show=False)
        except Exception:
            self.stdout.write(json.dumps({'phase':'failed','site':self.site,'host':''})+'\n');self.finish()
    def handle(self,value):
        if self.browser is not None and self.returncode is None:self.browser.handle(value)
    def finish(self):
        if self.returncode is not None:return
        self.returncode=0
        if self.browser is not None:self.browser.shutdown()
        self.stdout.close();self.done.set()
    def poll(self):return self.returncode
    def wait(self,timeout=None):
        if not self.done.wait(timeout):raise subprocess.TimeoutExpired('campus-native-host',timeout)
        return self.returncode
    def terminate(self):self.stdin.close()
    def kill(self):self.stdin.close()

def native_launcher(view_provider):
    def launch(args,**kwargs):
        profile=args[args.index('--profile')+1];site=args[args.index('--site')+1]
        return NativeCampusProcess(Path(kwargs['env']['SJTU_APP_SUPPORT_DIR']),profile,site,view_provider)
    return launch
