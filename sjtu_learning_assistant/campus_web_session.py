"""校内 WebKit 会话的本机加密恢复；凭据不经过模型、状态或日志。"""
from __future__ import annotations
import hashlib
import json
import os
import stat
import threading
import time
import uuid
from pathlib import Path
from cryptography.fernet import Fernet

SESSION_SERVICE = 'SJTU Learning Assistant - Campus Web Session'
SESSION_MAX_AGE = 24 * 3600
MAX_BYTES = 1_048_576

# 固定官方入口；不读取密码、验证码或 Cookie，不执行任意网页脚本。
SSO_ENTRY_SCRIPT = r"""JSON.stringify((()=>{
    if(location.origin!=='https://wj.sjtu.edu.cn'||location.pathname!=='/user/login')return false;
    const items=[...document.querySelectorAll('a,button,[role=button],div,span')].filter(e=>{
        const rect=e.getBoundingClientRect(), style=getComputedStyle(e);
        return (e.innerText||'').replace(/\s/g,'')==='开始使用' && rect.width>0 && rect.height>0 &&
            style.visibility!=='hidden' && Number(style.opacity)>0 && !e.disabled &&
            (e.matches('a,button,[role=button]')||style.cursor==='pointer'||typeof e.onclick==='function');
    });
    const target=items.find(e=>!items.some(c=>c!==e&&e.contains(c)));
    if(!target)return false;target.click();return true;
})())"""



def campus_domain(domain):
    host = domain.lstrip('.').lower() if isinstance(domain, str) else ''
    return host == 'sjtu.edu.cn' or host.endswith('.sjtu.edu.cn')


def session_key(account):
    # 复用主应用已读取的统一授权；后台不弹出密码或逐站点授权窗口。
    from .unified_keychain import unified_backend
    backend = unified_backend()
    if backend.status()['state'] not in {'ready','migration_required'}:
        raise RuntimeError('统一授权尚未就绪')
    value = backend.get_password(SESSION_SERVICE, account)
    if value is None:
        value = Fernet.generate_key().decode('ascii')
        with backend._interaction(False):
            backend.set_password(SESSION_SERVICE, account, value)
    return value.encode('ascii')


def local_test_key(root, identity):
    directory=Path(root)/'campus-web-sessions';directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    info=directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or (os.name=='posix' and (info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o700)):raise ValueError('test cache directory')
    path=directory/(identity+'.key')
    try:
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0),0o600)
        with os.fdopen(fd,'wb') as stream:stream.write(Fernet.generate_key());stream.flush();os.fsync(stream.fileno())
    except FileExistsError:pass
    if path.is_symlink():raise ValueError('test key symlink')
    fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or (os.name=='posix' and (info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o600)) or info.st_size!=44:raise ValueError('test key metadata')
        return os.read(fd,44)
    finally:os.close(fd)


def local_test_enabled(root):
    path=Path(root)/'campus-web-local-test.json'
    try:
        value=json.loads(path.read_text())
        return value=={'session_cache':'local_test','web_access':'full'}
    except (OSError,ValueError):return False


class CampusSessionCache:
    def __init__(self, root, profile, *, key_provider=None, clock=time.time):
        from .campus_web import store_identifier
        self.identity=store_identifier(Path(root),profile)
        self.path=Path(root)/'campus-web-sessions'/(self.identity+'.bin')
        self.local_test=key_provider is None and local_test_enabled(root)
        self.key_provider=key_provider or (lambda account:local_test_key(root,account)) if self.local_test else key_provider or session_key
        self.clock=clock;self.lock=threading.RLock()
        self.cipher=None;self.key_failed=False;self.state='not_loaded';self.rows=[];self.digest=None;self.generation=0

    def _cipher(self):
        if self.key_failed:raise RuntimeError('会话缓存授权未就绪')
        if self.cipher is None:
            try:self.cipher=Fernet(self.key_provider(self.identity))
            except Exception:self.key_failed=True;raise
        return self.cipher

    def _rows(self, rows):
        now=self.clock();result=[]
        prior={(r['domain'],r['path'],r['name'],r['value']):r['captured_at'] for r in self.rows}
        for row in rows[:512]:
            if not isinstance(row,dict) or not campus_domain(row.get('domain')):continue
            if any(type(row.get(k)) is not str or not row[k] or len(row[k])>16384 for k in ('name','domain','path','value')):continue
            expires=row.get('expires');captured=row.get('captured_at',prior.get((row['domain'],row['path'],row['name'],row['value']),now))
            if type(captured) not in (float,int) or now<captured or (not self.local_test and now-captured>SESSION_MAX_AGE):continue
            if expires is not None and (type(expires) not in (float,int) or expires<=now):continue
            result.append({k:row[k] for k in ('name','domain','path','value')} | {'secure':bool(row.get('secure')), 'http_only':bool(row.get('http_only')), 'expires':expires, 'captured_at':captured})
        return sorted(result,key=lambda r:(r['domain'],r['path'],r['name']))

    def _directory_valid(self):
        info=self.path.parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or (os.name=='posix' and (info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o700)):raise ValueError('cache directory')

    def _read(self):
        self._directory_valid()
        if self.path.is_symlink():raise ValueError('cache symlink')
        fd=os.open(self.path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
        try:
            info=os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or (os.name=='posix' and (info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o600)) or info.st_size>MAX_BYTES:raise ValueError('cache metadata')
            with os.fdopen(fd,'rb',closefd=False) as stream:return stream.read(MAX_BYTES+1)
        finally:os.close(fd)

    def load(self):
        with self.lock:
            if not self.path.exists():self.state='empty';return []
            try:
                value=json.loads(self._cipher().decrypt(self._read()))
                if value.get('version')!=1 or value.get('identity')!=self.identity or not isinstance(value.get('cookies'),list):raise ValueError('cache identity')
                self.rows=self._rows(value['cookies']);self.state='restored';return [dict(r) for r in self.rows]
            except Exception:self.state='unavailable';return []

    def save(self, rows, *, generation=None):
        with self.lock:
            if generation is not None and generation!=self.generation:return False
            try:
                self.rows=self._rows(rows)
                encoded=json.dumps({'version':1,'identity':self.identity,'cookies':self.rows},ensure_ascii=False,separators=(',',':')).encode()
                if len(encoded)>MAX_BYTES:raise ValueError('cache size')
                digest=hashlib.sha256(encoded).digest()
                if digest==self.digest:return True
                encrypted=self._cipher().encrypt(encoded)
                directory=self.path.parent;directory.mkdir(mode=0o700,parents=True,exist_ok=True)
                info=directory.lstat()
                if not stat.S_ISDIR(info.st_mode) or (os.name=='posix' and (info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o700)):raise ValueError('cache directory')
                temp=directory/(uuid.uuid4().hex+'.tmp')
                try:
                    fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0),0o600)
                    with os.fdopen(fd,'wb') as stream:stream.write(encrypted);stream.flush();os.fsync(stream.fileno())
                    os.replace(temp,self.path)
                finally:temp.unlink(missing_ok=True)
                self.digest=digest;self.state='saved';return True
            except Exception:self.state='unavailable';return False

    def invalidate_pending(self):
        with self.lock:self.generation+=1

    def retry(self):
        with self.lock:self.key_failed=False;self.state='not_loaded'

    def clear(self):
        with self.lock:
            self.generation+=1
            if self.path.parent.exists():self._directory_valid();self.path.unlink(missing_ok=True)
            self.rows=[];self.digest=None;self.state='cleared'

    def status(self):
        with self.lock:return {'state':self.state,'cached_cookies':len(self.rows),'encrypted':True,'maximum_age_hours':None if self.local_test else 24,'key_storage':'local_test_file' if self.local_test else 'keychain'}
