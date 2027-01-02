"""校内 WebKit 会话的本机加密恢复；凭据不经过模型、状态或日志。"""
from __future__ import annotations
from contextlib import contextmanager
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
_SESSION_DISK_LOCKS: dict[str, threading.RLock] = {}
_SESSION_DISK_LOCKS_GUARD = threading.Lock()


def _session_disk_lock(path):
    key = os.path.normcase(os.path.abspath(str(path)))
    with _SESSION_DISK_LOCKS_GUARD:
        lock = _SESSION_DISK_LOCKS.get(key)
        if lock is None:
            lock = _SESSION_DISK_LOCKS[key] = threading.RLock()
        return lock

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

# 官方当前前端的auth/address→同源authcenter→jAccount授权链；不代填或点击授权。
LIBRARY_SSO_ENTRY_SCRIPT = r"""
if (!['https://libseat.sjtu.edu.cn','https://libspace.sjtu.edu.cn'].includes(location.origin)) return JSON.stringify(false);
const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),8000);
let stage='identity_request',httpStatus=0,serviceCode;
const identityProbe={identity_token_present:false,identity_token_rejected:false,identity_cookie_attempted:false,stale_browser_state_cleared:false};
const outcome=(state,extra={})=>JSON.stringify({state,...extra,probe:{...identityProbe}});
const failed=(result,retry)=>JSON.stringify({state:'probe_failed',probe:{stage,result,http_status:httpStatus,
  ...identityProbe,
  ...(Number.isInteger(serviceCode)&&serviceCode>=0&&serviceCode<=9999?{service_code:serviceCode}:{}),
  ...(Number.isInteger(retry)?{retry_after_seconds:retry}:{})}});
try {
  const initialUrl=location.href;
  let token;
  try {const stored=JSON.parse(sessionStorage.getItem('userInfo')||'null');if(typeof stored?.token==='string'&&stored.token.length>0&&stored.token.length<10000)token=stored.token}catch{}
  identityProbe.identity_token_present=!!token;
  const read=async (path,omitToken=false)=>{
    const headers={Accept:'application/json',lan:'1'};
    if(token&&!omitToken)headers.token=token;
    const response=await fetch(path,{credentials:'same-origin',redirect:'error',cache:'no-store',signal:controller.signal,headers});
    httpStatus=response.status;
    if(response.status===429){const raw=Number(response.headers.get('retry-after'));throw {probeResult:'rate_limited',retry:Number.isFinite(raw)&&raw>0?Math.max(1,Math.min(3600,Math.ceil(raw))):60};}
    if([401,403].includes(response.status))return {code:response.status};
    if(!response.ok)throw {probeResult:'http_error'};
    if(!response.headers.get('content-type')?.includes('json'))throw {probeResult:'invalid_response'};
    const body=await response.text();if(body.length>65536)throw {probeResult:'invalid_response'};
    try{return JSON.parse(body)}catch{throw {probeResult:'invalid_response'}}
  };
  identityProbe.identity_cookie_attempted=!token;
  let user=await read('/ic-web/auth/userInfo');
  if(!token&&Number.isInteger(user?.code)&&user.code>=0&&user.code<=9999)identityProbe.identity_cookie_code=user.code;
  // 仅在明确认证失败时恢复Cookie会话；网络/格式失败不要求重新扫码。
  if(token&&[300,302,401,403].includes(user?.code)){
    identityProbe.identity_token_rejected=true;
    await new Promise(resolve=>setTimeout(resolve,1000));
    identityProbe.identity_cookie_attempted=true;
    user=await read('/ic-web/auth/userInfo',true);
    if(Number.isInteger(user?.code)&&user.code>=0&&user.code<=9999)identityProbe.identity_cookie_code=user.code;
  }
  stage='identity_response';serviceCode=user?.code;
  if([0,200].includes(user?.code)&&['number','string'].includes(typeof user.data?.accNo)&&String(user.data.accNo).trim().length>0){
    if(location.href!==initialUrl)return JSON.stringify(false);
    if(typeof user.data.token!=='string'||user.data.token.length===0||user.data.token.length>=10000)
      return outcome('browser_state_failed',{browser_state_updated:false,reason:'missing_token'});
    try {
      const fresh=JSON.stringify(user.data),previous=sessionStorage.getItem('userInfo'),previousLogin=sessionStorage.getItem('isLogin');
      const updated=previous!==fresh||previousLogin!=='true';
      if(previous!==fresh)sessionStorage.setItem('userInfo',fresh);
      if(previousLogin!=='true')sessionStorage.setItem('isLogin','true');
      return outcome('signed_in',{browser_state_updated:updated});
    } catch {return outcome('browser_state_failed',{browser_state_updated:false,reason:'storage_unavailable'})}
  }
  if(![300,302,401,403].includes(user?.code))return failed([0,200].includes(user?.code)?'missing_identity':'invalid_response');
  if(location.href!==initialUrl)return JSON.stringify(false);
  // 只有服务器明确拒绝 token 与 Cookie 身份后，清理本业务的失效登录标记。
  // 周期只读探测不改浏览器状态；网络/格式/限流失败也不清理。
  if(request?.allow_login===true){
    try {
      const present=sessionStorage.getItem('userInfo')!==null||sessionStorage.getItem('isLogin')!==null;
      if(present){sessionStorage.removeItem('userInfo');sessionStorage.removeItem('isLogin');identityProbe.stale_browser_state_cleared=true;}
      token=undefined;
    } catch {return outcome('browser_state_failed',{browser_state_updated:false,reason:'storage_unavailable'})}
  }
  if(request?.allow_login!==true)return outcome('needs_login');
  const params=new URLSearchParams({finalAddress:location.origin,manager:'false',consoleType:'16'});
  stage='login_address';
  const address=await read('/ic-web/auth/address?'+params,true);
  serviceCode=address?.code;
  if(address?.code!==0||typeof address.data!=='string')return failed('invalid_response');
  const target=new URL(address.data);
  if(target.origin!==location.origin||target.pathname!=='/authcenter/toLoginPage'||target.username||target.password)return failed('invalid_response');
  // 地址只交给当前原生回调；宿主核对页面代际后才导航，避免Promise因跳转取消。
  if(location.href!==initialUrl)return JSON.stringify(false);
  return outcome('continuing',{address:target.href});
} catch(error) {return failed(error?.probeResult||(error?.name==='AbortError'?'timeout':'network_error'),error?.retry)} finally {clearTimeout(timer)}
"""


def meeting_sso_address(address):
    """仅接受当前官网签发的 jAccount code 授权及固定会议室回调。"""
    from urllib.parse import urlsplit, parse_qs
    if type(address) is not str or len(address) > 8000:
        return False
    try:
        target = urlsplit(address)
        query = parse_qs(target.query)
        return (target.scheme == 'https' and target.hostname == 'jaccount.sjtu.edu.cn'
                and target.port in {None, 443} and not target.username and not target.password
                and target.path == '/oauth2/authorize' and not target.fragment
                and query.get('response_type') == ['code']
                and query.get('redirect_uri') == ['https://scseat.sjtu.edu.cn/ssologin'])
    except ValueError:
        return False


# 当前 /assets/index-558d2dab.js：JSESSIONID 优先、getUserInfo 身份核验、
# getSsoLoginUrl → jAccount → 官方 /ssologin 回调。仅恢复本业务会话。
def sanitize_meeting_probe(value):
    """身份诊断仅含固定阶段、分类和有界数字，绝不透传错误文字或凭据。"""
    if type(value) is not dict:
        return {}
    result = {}
    enums = {
        'stage': {'native_pending', 'identity_request', 'identity_response', 'login_address',
                  'signed_in', 'needs_login', 'continuing', 'browser_state_failed',
                  'probe_failed', 'native_error', 'native_timeout', 'cooldown'},
        'result': {'pending', 'signed_in', 'needs_login', 'continuing', 'missing_identity',
                   'http_error', 'invalid_response', 'rate_limited', 'timeout', 'network_error',
                   'native_error', 'browser_state_failed'},
        'native_error_domain': {'WKErrorDomain', 'NSURLErrorDomain', 'other'},
        'shared_cookie_restore': {'pending', 'not_available', 'injected', 'failed', 'timeout'},
    }
    for key, allowed in enums.items():
        if type(value.get(key)) is str and value[key] in allowed:
            result[key] = value[key]
    for key, low, high in (('http_status', 0, 599), ('service_code', 0, 9999),
                           ('retry_after_seconds', 1, 3600), ('elapsed_ms', 0, 120000),
                           ('identity_cookie_code', 0, 9999),
                           ('native_error_code', -100000, 100000)):
        if type(value.get(key)) is int and low <= value[key] <= high:
            result[key] = value[key]
    for key in ('allow_login', 'callback_received', 'background_execution_enabled',
                'identity_token_present', 'identity_token_rejected', 'identity_cookie_attempted',
                'stale_browser_state_cleared'):
        if type(value.get(key)) is bool:
            result[key] = value[key]
    return result


def meeting_probe_due(owner, *, prefix='meeting'):
    return time.monotonic() >= getattr(owner, prefix + '_probe_next_at', 0)


def begin_meeting_probe(owner, allow_login, *, prefix='meeting'):
    identity = object()
    setattr(owner, prefix + '_probe_identity', identity)
    setattr(owner, prefix + '_probe_started_at', time.monotonic())
    setattr(owner, prefix + '_probe', sanitize_meeting_probe(dict(stage='native_pending', result='pending',
        allow_login=allow_login, callback_received=False,
        **({'shared_cookie_restore':getattr(owner,'library_shared_cookie_restore',None)} if prefix=='library' else {}),
        background_execution_enabled=getattr(owner, 'meeting_background_execution', False))))
    return identity


def finish_meeting_probe(owner, identity, output, error, *, native_timeout=False, prefix='meeting'):
    if getattr(owner, prefix + '_probe_identity', None) is not identity:
        return False
    state = output.get('state') if type(output) is dict else None
    value = dict(output.get('probe') or {}) if type(output) is dict and type(output.get('probe')) is dict else {}
    if native_timeout:
        value.update(stage='native_timeout', result='timeout')
    elif error is not None:
        value.update(stage='native_error', result='native_error')
        for key in ('domain', 'code'):
            try:
                field = getattr(error, key, None)
                field = field() if callable(field) else field
            except Exception:
                field = None
            if key == 'domain':
                value['native_error_domain'] = field if type(field) is str and field in {'WKErrorDomain', 'NSURLErrorDomain'} else 'other'
            elif type(field) is int:
                value['native_error_code'] = field
    elif state in {'signed_in', 'needs_login', 'continuing', 'browser_state_failed'}:
        value.update(stage=state, result=state)
    elif state != 'probe_failed':
        value.update(stage='probe_failed', result='invalid_response')
    value.update(allow_login=getattr(owner, prefix + '_probe', {}).get('allow_login') is True,
        callback_received=not native_timeout,
        elapsed_ms=min(120000, max(0, int((time.monotonic() - getattr(owner, prefix + '_probe_started_at')) * 1000))),
        background_execution_enabled=getattr(owner, 'meeting_background_execution', False))
    if prefix=='library' and getattr(owner,'library_shared_cookie_restore',None) is not None:
        value['shared_cookie_restore']=owner.library_shared_cookie_restore
    clean = sanitize_meeting_probe(value)
    setattr(owner, prefix + '_probe', clean)
    delay = clean.get('retry_after_seconds', 5)
    setattr(owner, prefix + '_probe_next_at', time.monotonic() + delay
            if state in {'probe_failed', 'needs_login'} or error is not None or native_timeout else 0)
    return True


def library_reload_proof(owner, view, url):
    """仅由服务器身份成功的原生回调创建；不保存 token 或 Cookie。"""
    return dict(view=view, site=owner.site, url=url, profile=getattr(owner, 'profile', None),
                session=owner.session_generation, revision=owner.sso_revision,
                before=getattr(owner, 'navigation_generation', 0), navigation=None, started=None)


def _same_library_reload(owner, view, proof):
    return (type(proof) is dict and proof.get('view') == view and view == owner.web
            and not owner.stopping and not owner.clearing
            and owner.site in {'library_seat', 'library_space'} and proof.get('site') == owner.site
            and proof.get('profile') == getattr(owner, 'profile', None)
            and proof.get('session') == owner.session_generation
            and proof.get('revision') == owner.sso_revision)


def start_library_reload(owner, view, navigation):
    proof = getattr(owner, 'library_reload_proof', None)
    if proof is None or view != owner.web:
        return
    if (_same_library_reload(owner, view, proof) and proof.get('navigation') is not None
            and proof['navigation'] == navigation
            and proof.get('before', -2) + 1 == getattr(owner, 'navigation_generation', 0)):
        proof['started'] = owner.navigation_generation
    else:
        owner.library_reload_proof = None


def finish_library_reload(owner, view):
    proof = getattr(owner, 'library_reload_proof', None)
    if view != owner.web:
        return False
    owner.library_reload_proof = None
    if not _same_library_reload(owner, view, proof):
        return False
    url = view.URL()
    return (proof.get('started') is not None and proof['started'] == owner.navigation_generation
            and url is not None and str(url.absoluteString()) == proof.get('url')
            and not view.isLoading())


def expire_library_reload(owner, proof):
    if getattr(owner, 'library_reload_proof', None) is not proof:
        return
    owner.library_reload_proof = None
    if not _same_library_reload(owner, owner.web, proof):
        return
    owner.library_state_reload_key = None
    owner.library_auth_probe_url = None
    owner.auth = 'unknown'
    owner.library_probe = sanitize_meeting_probe(dict(stage='native_timeout', result='timeout',
        callback_received=False, background_execution_enabled=getattr(owner, 'meeting_background_execution', False)))
    owner.emit('failed', owner.web)


MEETING_SSO_ENTRY_SCRIPT = r"""
if(location.origin!=='https://scseat.sjtu.edu.cn')return JSON.stringify(false);
const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),8000);
let stage='identity_request',httpStatus=0,serviceCode;
const failed=(result,retry)=>JSON.stringify({state:'probe_failed',probe:{stage,result,http_status:httpStatus,
  ...(Number.isInteger(serviceCode)&&serviceCode>=0&&serviceCode<=9999?{service_code:serviceCode}:{}),
  ...(Number.isInteger(retry)?{retry_after_seconds:retry}:{})}});
try {
  const initialUrl=location.href;
  const validToken=x=>typeof x==='string'&&x.length>0&&x.length<10000;
  let cookieToken;
  try {const row=document.cookie.split(';').map(x=>x.trim()).find(x=>x.startsWith('JSESSIONID='));
    if(row)cookieToken=decodeURIComponent(row.slice('JSESSIONID='.length));} catch {}
  let token;
  try {token=validToken(cookieToken)?cookieToken:localStorage.getItem('token')||sessionStorage.getItem('token');}catch{}
  const read=async(path)=>{
    const headers={Accept:'application/json'};if(validToken(token))headers.Authorization='Bearer '+token;
    const response=await fetch(path,{credentials:'same-origin',redirect:'error',cache:'no-store',signal:controller.signal,headers});
    httpStatus=response.status;
    if(response.status===429){const raw=Number(response.headers.get('retry-after'));throw {probeResult:'rate_limited',retry:Number.isFinite(raw)&&raw>0?Math.max(1,Math.min(3600,Math.ceil(raw))):60};}
    if([401,403].includes(response.status))return {code:response.status};
    if(!response.ok)throw {probeResult:'http_error'};
    if(!response.headers.get('content-type')?.includes('json'))throw {probeResult:'invalid_response'};
    const text=await response.text();if(text.length>65536)throw {probeResult:'invalid_response'};
    try{return JSON.parse(text)}catch{throw {probeResult:'invalid_response'}}
  };
  const user=await read('/web/appt/index/getUserInfo');
  stage='identity_response';serviceCode=user?.code;
  if([0,200].includes(user?.code)&&[user.data?.code,user.data?.xgh].some(x=>['string','number'].includes(typeof x)&&String(x).trim().length>0)){
    if(location.href!==initialUrl)return JSON.stringify(false);
    let updated=false;
    try {if(validToken(token)){for(const storage of [localStorage,sessionStorage]){
      if(storage.getItem('token')!==token){storage.setItem('token',token);updated=true;}}}}
    catch{return JSON.stringify({state:'browser_state_failed'});}
    return JSON.stringify({state:'signed_in',browser_state_updated:updated});
  }
  if(![300,302,401,403].includes(user?.code))return failed([0,200].includes(user?.code)?'missing_identity':'invalid_response');
  if(request?.allow_login!==true)return JSON.stringify({state:'needs_login'});
  // 官方回调还在兑换 code 时只等待，不再次兑换或续跳。
  if(location.pathname==='/ssologin'&&new URL(location.href).searchParams.has('code'))return JSON.stringify({state:'needs_login'});
  stage='login_address';
  const login=await read('/web/sso/sjtuyy/getSsoLoginUrl?'+new URLSearchParams({url:location.origin}));
  serviceCode=login?.code;
  if(![0,200].includes(login?.code)||typeof login.data!=='string')return failed('invalid_response');
  const target=new URL(login.data);const query=target.searchParams;
  if(target.origin!=='https://jaccount.sjtu.edu.cn'||target.pathname!=='/oauth2/authorize'||target.username||target.password||target.hash||
      query.getAll('response_type').length!==1||query.get('response_type')!=='code'||
      query.getAll('redirect_uri').length!==1||query.get('redirect_uri')!=='https://scseat.sjtu.edu.cn/ssologin')return failed('invalid_response');
  if(location.href!==initialUrl)return JSON.stringify(false);
  // 仅明确失效的会议室 token；旧 JSESSIONID 会使官方回调错误地略过 code。
  try {localStorage.removeItem('token');sessionStorage.removeItem('token');
    document.cookie='JSESSIONID=; Max-Age=0; Path=/; Secure; SameSite=Lax';}catch{return JSON.stringify(false);}
  return JSON.stringify({state:'continuing',address:target.href});
} catch(error){return failed(error?.probeResult|| (controller.signal.aborted?'timeout':'network_error'),error?.retry);} finally{clearTimeout(timer);}
"""


def is_sso_cookie_row(row):
    return (isinstance(row, dict)
            and str(row.get('domain', '')).lstrip('.').lower() == 'jaccount.sjtu.edu.cn'
            and row.get('path') == '/'
            and row.get('name') in {'JAAuthCookie', 'JATrustCookie'})


def ja_auth_cookie_value(rows):
    if not isinstance(rows, (list, tuple)):
        return None
    for row in rows:
        if (isinstance(row, dict)
                and str(row.get('domain', '')).lstrip('.').lower() == 'jaccount.sjtu.edu.cn'
                and row.get('path') == '/'
                and row.get('name') == 'JAAuthCookie'
                and isinstance(row.get('value'), str) and row['value']):
            return row['value']
    return None


def default_sso_blocked(root, generation=None, *, service_factory=None):
    """默认账户已断开、已过期或代际已推进时，禁止再从浏览器缓存回注旧 SSO Cookie。"""
    try:
        from .campus_sso import CampusSSOService
        service = service_factory(root) if service_factory else CampusSSOService(root, client=object())
        try:
            data = service._read()
        finally:
            service.close()
    except Exception:
        return False
    if data.get('disabled') or data.get('needs_login'):
        return True
    if generation is not None and generation != data.get('generation', 0):
        return True
    return False


def shared_sso_rows(root, profile, generation, *, cache=None, service_factory=None):
    """读取同档案当前最新的共享 SSO Cookie；default 优先 CampusSSO，断开/过期后绝不回退缓存。"""
    if profile == 'default':
        if default_sso_blocked(root, generation, service_factory=service_factory):
            return []
        saved = saved_sso_rows(root, profile, generation, service_factory=service_factory)
        if saved:
            return saved
    if cache is not None and callable(getattr(cache, 'sso_rows', None)):
        return cache.sso_rows()
    return []


def saved_sso_rows(root, profile, generation, *, service_factory=None):
    """备用账户不读取或继承主账户；无网页SSO Cookie时不把OAuth当Cookie。"""
    if profile != 'default': return []
    try:
        from .campus_sso import CampusSSOService
        # 此路径只读取加密记录，不创建HTTP客户端、不验证或续期学校凭据。
        service = service_factory(root) if service_factory else CampusSSOService(root, client=object())
        try: return service._browser_session_rows(generation=generation)
        finally: service.close()
    except Exception: return []


def merge_saved_sso_rows(cached, current, saved):
    """共享主会话变化时清掉旧隔离网页登录数据，再注入；不混用旧业务token。"""
    if not saved: return list(cached), False
    expected = next(row['value'] for row in saved if row['name']=='JAAuthCookie')
    conflicts = any(row.get('name')=='JAAuthCookie' and row.get('domain','').lstrip('.')=='jaccount.sjtu.edu.cn'
        and row.get('path')=='/' and row.get('value')!=expected for row in list(cached)+list(current))
    if conflicts: return [dict(row) for row in saved], True
    merged = {(row['domain'].lstrip('.'),row['path'],row['name']):dict(row) for row in cached}
    for row in saved: merged[(row['domain'].lstrip('.'),row['path'],row['name'])]=dict(row)
    return list(merged.values()), False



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
        self.epoch=self.account_epoch()

    def account_epoch(self):
        path=self.path.with_suffix('.epoch')
        if not path.exists():return 0
        self._directory_valid()
        if path.is_symlink():raise ValueError('cache epoch symlink')
        fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
        try:
            info=os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size>32 or (os.name=='posix' and (info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o600)):raise ValueError('cache epoch metadata')
            value=os.read(fd,33).decode('ascii')
            if not value.isdigit():raise ValueError('cache epoch value')
            return int(value)
        finally:os.close(fd)

    @contextmanager
    def _disk_lock(self):
        directory=self.path.parent;directory.mkdir(mode=0o700,parents=True,exist_ok=True)
        self._directory_valid()
        path=self.path.with_suffix('.lock')
        if path.is_symlink():raise ValueError('cache lock symlink')
        # Windows CRT byte locks do not serialize separate handles in one process.
        with _session_disk_lock(path):
            fd=os.open(path,os.O_RDWR|os.O_CREAT|getattr(os,'O_NOFOLLOW',0),0o600)
            try:
                info=os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or (os.name=='posix' and (info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o600)):raise ValueError('cache lock metadata')
                if os.name=='nt':
                    import msvcrt
                    if info.st_size==0:os.write(fd,b'0')
                    os.lseek(fd,0,os.SEEK_SET);msvcrt.locking(fd,msvcrt.LK_LOCK,1)
                else:
                    import fcntl
                    fcntl.flock(fd,fcntl.LOCK_EX)
                try:yield
                finally:
                    if os.name=='nt':os.lseek(fd,0,os.SEEK_SET);msvcrt.locking(fd,msvcrt.LK_UNLCK,1)
                    else:fcntl.flock(fd,fcntl.LOCK_UN)
            finally:os.close(fd)

    def _replace(self, path, data):
        temp=self.path.parent/(uuid.uuid4().hex+'.tmp')
        try:
            fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0),0o600)
            with os.fdopen(fd,'wb') as stream:stream.write(data);stream.flush();os.fsync(stream.fileno())
            os.replace(temp,path)
        finally:temp.unlink(missing_ok=True)

    def _decoded(self):
        value=json.loads(self._cipher().decrypt(self._read()))
        if value.get('version')!=1 or value.get('identity')!=self.identity or not isinstance(value.get('cookies'),list):raise ValueError('cache identity')
        return value['cookies']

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
            try:
                if self.path.parent.is_symlink() or self.path.is_symlink():
                    raise ValueError('cache symlink')
                if self.path.parent.exists():
                    self._directory_valid()
                if not self.path.exists():
                    epoch = self.account_epoch()
                    if epoch != self.epoch:
                        self.generation += 1
                    self.epoch = epoch
                    self.rows = []; self.digest = None; self.state = 'empty'
                    return []
                with self._disk_lock():
                    epoch=self.account_epoch()
                    if epoch!=self.epoch:
                        self.generation+=1;self.epoch=epoch;self.rows=[];self.digest=None
                    if not self.path.exists():self.state='empty';self.rows=[];return []
                    self.rows=self._rows(self._decoded());self.state='restored';return [dict(r) for r in self.rows]
            except Exception:self.state='unavailable';return []

    def sso_rows(self):
        with self.lock:
            try:
                if self.path.parent.is_symlink() or self.path.is_symlink():
                    return []
                if not self.path.exists():
                    return []
                with self._disk_lock():
                    if self.account_epoch() != self.epoch or not self.path.exists():
                        return []
                    rows = self._rows(self._decoded())
                selected = [dict(r) for r in rows if is_sso_cookie_row(r)]
                return selected if any(r['name'] == 'JAAuthCookie' for r in selected) else []
            except Exception:
                return []

    def save(self, rows, *, generation=None, preserve_existing_sso=False):
        with self.lock:
            if generation is not None and generation!=self.generation:return False
            try:
                with self._disk_lock():
                    if self.account_epoch()!=self.epoch:self.state='cleared';return False
                    existing=self._decoded() if self.path.exists() else []
                    prior=list(self.rows);self.rows=existing+prior
                    filtered_rows=[r for r in rows[:512] if not (preserve_existing_sso and is_sso_cookie_row(r))]
                    incoming=self._rows(filtered_rows)
                    merged={(r['domain'].lstrip('.').lower(),r['path'],r['name']):r for r in self._rows(existing)}
                    # 显式过期条目表示删除；快照中未出现的其它业务Cookie继续保留。
                    for row in filtered_rows:
                        if isinstance(row,dict) and campus_domain(row.get('domain')) and all(type(row.get(k)) is str for k in ('domain','path','name')):
                            merged.pop((row['domain'].lstrip('.').lower(),row['path'],row['name']),None)
                    merged.update({(r['domain'].lstrip('.').lower(),r['path'],r['name']):r for r in incoming})
                    self.rows=self._rows(list(merged.values()))
                    encoded=json.dumps({'version':1,'identity':self.identity,'cookies':self.rows},ensure_ascii=False,separators=(',',':')).encode()
                    if len(encoded)>MAX_BYTES:raise ValueError('cache size')
                    digest=hashlib.sha256(encoded).digest()
                    self._replace(self.path,self._cipher().encrypt(encoded))
                    self.digest=digest;self.state='saved';return True
            except Exception:self.state='unavailable';return False

    def invalidate_pending(self):
        with self.lock:self.generation+=1

    def retry(self):
        with self.lock:self.key_failed=False;self.state='not_loaded'

    def clear_sso_cookies(self):
        """断开统一校园登录时仅剥离缓存中的 jAccount SSO Cookie，防止旧凭据被回注。"""
        with self.lock:
            self.generation += 1
            try:
                if self.path.parent.is_symlink() or self.path.is_symlink():
                    return False
                if not self.path.exists():
                    self.rows = [r for r in self.rows if not is_sso_cookie_row(r)]
                    return True
                with self._disk_lock():
                    if self.account_epoch() != self.epoch or not self.path.exists():
                        self.rows = []
                        return True
                    remaining = [r for r in self._rows(self._decoded()) if not is_sso_cookie_row(r)]
                    self.rows = remaining
                    if not remaining:
                        self.path.unlink(missing_ok=True)
                        self.digest = None
                        self.state = 'empty'
                        return True
                    encoded = json.dumps({'version': 1, 'identity': self.identity, 'cookies': remaining},
                                         ensure_ascii=False, separators=(',', ':')).encode()
                    self._replace(self.path, self._cipher().encrypt(encoded))
                    self.digest = hashlib.sha256(encoded).digest()
                    self.state = 'saved'
                    return True
            except Exception:
                return False

    def clear(self):
        with self.lock:
            with self._disk_lock():
                epoch=self.account_epoch()+1
                self._replace(self.path.with_suffix('.epoch'),str(epoch).encode('ascii'))
                self.path.unlink(missing_ok=True)
                self.epoch=epoch;self.generation+=1
                self.rows=[];self.digest=None;self.state='cleared'

    def status(self):
        with self.lock:return {'state':self.state,'cached_cookies':len(self.rows),'encrypted':True,'maximum_age_hours':None if self.local_test else 24,'key_storage':'local_test_file' if self.local_test else 'keychain'}
