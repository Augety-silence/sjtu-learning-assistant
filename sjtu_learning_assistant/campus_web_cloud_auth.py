"""将用户授权的云盘网页登录凭据直接注入本机连接；不传给模型。"""
from __future__ import annotations
import hashlib
import threading
import time
from .cloud_storage import SJTUCloudPanProvider,validate_user_token_value,CloudStorageError

class CloudWebBinding:
    def __init__(self, save, *, validator=None, clock=time.monotonic):
        self.save=save;self.validator=validator or self._validate;self.clock=clock
        self.lock=threading.RLock();self.closed=False;self.generation=0
        self.state='waiting_login';self.fingerprint=None;self.last_attempt=0
    @staticmethod
    def _validate(token):
        with SJTUCloudPanProvider(timeout=15) as provider:return provider.validate_token(token)
    def submit(self,profile,token):
        if profile!='default':return
        try:token=validate_user_token_value(token)
        except CloudStorageError:return
        digest=hashlib.sha256(token.encode()).digest()
        with self.lock:
            if self.closed or self.state=='checking':return
            if digest==self.fingerprint and (self.state=='connected' or self.clock()-self.last_attempt<60):return
            self.state='checking';self.fingerprint=digest;self.last_attempt=self.clock();generation=self.generation
        def work():
            try:
                if self.validator(token) is not True:raise ValueError('invalid credential')
                with self.lock:
                    if self.closed or self.generation!=generation:return
                    self.save(token);self.state='connected'
            except Exception:
                with self.lock:
                    if not self.closed and self.generation==generation:self.state='failed'
        threading.Thread(target=work,daemon=True).start()
    def status(self):
        with self.lock:return {'status':self.state,'profile':'default','automatic':True}
    def reset(self):
        with self.lock:self.generation+=1;self.state='waiting_login';self.fingerprint=None
    def close(self):
        with self.lock:self.closed=True;self.generation+=1
