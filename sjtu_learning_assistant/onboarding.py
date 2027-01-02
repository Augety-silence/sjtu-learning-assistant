"""以真实只读连接证据完成引导；所有状态均绑定当前配置。"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

TARGETS = ('browser', 'canvas', 'ai')
STATUSES = frozenset({'not_configured', 'not_verified', 'checking', 'verified', 'changed',
    'failed', 'needs_login', 'invalid_token', 'forbidden', 'network_error',
    'invalid_response', 'credential_unavailable'})
LABELS = {'browser': '校园浏览器', 'canvas': 'Canvas API', 'ai': 'AI API'}


class OnboardingError(ValueError):
    def __init__(self, status='failed'):
        self.status = status if status in STATUSES else 'failed'
        super().__init__('连接验证未完成，请检查当前配置后重试。')


def message(target, status, source=None, details=None):
    label = LABELS[target]
    if target == 'canvas' and status == 'verified' and details and 'course_count_complete' in details:
        prefix = ('Canvas 网页会话已真实读取首批课程；API Token 尚未配置。'
                  if source == 'web_session' else 'Canvas API 首批课程读取验证通过。')
        return prefix + f"本次读取 {details['course_count']} 门课程。" + (
            '当前课程列表无后续页，课程资料可随后同步。' if details['course_count_complete']
            else '完整课程列表将在同步时读取。')
    if target == 'canvas' and status == 'verified' and source == 'web_session':
        return 'Canvas 网页会话已真实读取课程；API Token 尚未配置。'
    if status == 'verified': return label + '实际连接验证通过。'
    if status == 'not_configured': return '请先完成' + label + '配置。'
    if status == 'not_verified': return '请验证' + label + '的实际连接。'
    if status == 'checking': return '正在验证' + label + '…'
    if status == 'changed': return label + '身份或配置已改变，请重新验证。'
    if status == 'needs_login': return '校园登录已过期，请在应用内重新登录。'
    if status == 'invalid_token': return 'Canvas Token 无效或已过期，请重新保存。'
    if status == 'forbidden': return label + '没有访问权限，请检查授权。'
    if status == 'credential_unavailable': return label + '本机凭据无法读取，请检查配置。'
    if status == 'network_error': return label + '网络请求未完成，请稍后重试。'
    if status == 'invalid_response': return label + '未返回有效的验证结果，请重试。'
    return label + '连接未通过，请检查配置后重试。'


class OnboardingService:
    def __init__(self, root, *, identity, probe, clock=time.time):
        from .local_credential_store import validated_local_root
        self.root = validated_local_root(root)
        self.path = self.root / 'onboarding-verification.json'
        self.identity, self.probe, self.clock = identity, probe, clock
        self.lock = threading.RLock()
        self.verifying = {target: threading.Lock() for target in TARGETS}
        self.records = self._load()

    def _load(self):
        try:
            if self.path.is_symlink() or self.path.stat().st_size > 16384: return {}
            value = json.loads(self.path.read_text(encoding='utf-8'))
            if value.get('version') != 1: return {}
            result = {}
            for target, record in value.get('checks', {}).items():
                if target not in TARGETS or type(record) is not dict: continue
                fingerprint = record.get('fingerprint')
                stamp = record.get('checked_at')
                if (type(fingerprint) is not str or len(fingerprint) != 64
                        or any(c not in '0123456789abcdef' for c in fingerprint)
                        or type(stamp) is not str or len(stamp) > 40): continue
                datetime.fromisoformat(stamp)
                status = record.get('status')
                if status not in STATUSES: continue
                if status == 'checking': status = 'not_verified'
                details = self._details(target, record.get('details', {})) if status == 'verified' else {}
                source = record.get('source') if record.get('source') in {'token', 'web_session'} else None
                result[target] = dict(fingerprint=fingerprint, status=status, checked_at=stamp, details=details, source=source)
            return result
        except (OSError, ValueError, TypeError, AttributeError): return {}

    def _save(self):
        from .local_credential_store import validated_local_root
        if validated_local_root(self.root) != self.root: raise OnboardingError('credential_unavailable')
        if self.path.is_symlink(): raise OnboardingError('credential_unavailable')
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        payload = json.dumps(dict(version=1, checks=self.records), ensure_ascii=False).encode('utf-8')
        fd, temporary = tempfile.mkstemp(prefix='.onboarding-', dir=self.root)
        try:
            output = os.fdopen(fd, 'wb')
            fd = None  # 文件对象接管本次描述符；构造失败仍由 finally 回收。
            with output:
                output.write(payload)
                output.flush(); os.fsync(output.fileno())
            if self.path.is_symlink(): raise OnboardingError('credential_unavailable')
            os.replace(temporary, self.path)
        finally:
            if fd is not None: os.close(fd)
            Path(temporary).unlink(missing_ok=True)

    def _fingerprint(self, target):
        try:
            value = self.identity(target)
            if value is None: return None
            return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        except Exception: raise OnboardingError('credential_unavailable') from None

    @staticmethod
    def _details(target, details):
        if type(details) is not dict: raise OnboardingError('invalid_response')
        if target == 'canvas':
            count = details.get('course_count')
            if type(count) is not int or not 0 <= count <= 10000: raise OnboardingError('invalid_response')
            result = {'course_count': count}
            if 'course_count_complete' in details:
                if type(details['course_count_complete']) is not bool:
                    raise OnboardingError('invalid_response')
                result['course_count_complete'] = details['course_count_complete']
            return result
        if target == 'ai':
            model = details.get('model')
            if (details.get('text_verified') is not True or type(model) is not str or not 0 < len(model) <= 200
                    or any(ord(c) < 33 or ord(c) == 127 for c in model)):
                raise OnboardingError('invalid_response')
            return {'model': details['model'], 'text_verified': True}
        return {}

    def status(self):
        checks = {}
        with self.lock:
            changed = False
            for target in TARGETS:
                record = self.records.get(target)
                try:
                    current = self._fingerprint(target)
                    status = record['status'] if record else 'not_verified'
                    mismatch = record and record['fingerprint'] != (current or '0'*64)
                    if mismatch and not self.verifying[target].locked():
                        if status != 'changed':
                            record.update(status='changed', details={})
                            changed = True
                        status = 'changed'
                    if current is None and status not in {'changed', 'checking', 'needs_login', 'credential_unavailable'}:
                        status = 'not_configured'
                except OnboardingError:
                    status = 'credential_unavailable'
                    if record and record['status'] == 'verified':
                        record.update(status=status, details={}); changed = True
                checks[target] = dict(verified=status == 'verified', status=status,
                    message=message(target, status, record.get('source') if record else None,
                        record.get('details') if record else None), checked_at=record['checked_at'] if record else None,
                    details=dict(record['details']) if record and status == 'verified' else {})
            if changed: self._save()
        return {'checks': checks, 'all_required_verified': all(row['verified'] for row in checks.values())}

    def verify(self, payload):
        if type(payload) is not dict or set(payload) != {'target'} or payload.get('target') not in TARGETS:
            raise ValueError('请选择校园浏览器、Canvas API 或 AI API 进行验证。')
        target = payload['target']
        if not self.verifying[target].acquire(blocking=False): return self.status()
        source = None
        try:
            before = self._fingerprint(target)
            if before is None and target != 'browser': raise OnboardingError('not_configured')
            with self.lock:
                self.records[target] = dict(status='checking', fingerprint=before or '0'*64,
                    checked_at=datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(), details={})
            evidence = self.probe(target)
            if type(evidence) is not dict or evidence.get('verified') is not True:
                raise OnboardingError('invalid_response')
            details = self._details(target, evidence.get('details', {}))
            if target == 'canvas' and evidence.get('source') in {'token', 'web_session'}: source = evidence['source']
            after = self._fingerprint(target)
            if after is None or (before is not None and before != after): raise OnboardingError('changed')
            status = 'verified'
        except OnboardingError as error:
            status, details = error.status, {}
            try: after = self._fingerprint(target)
            except OnboardingError: after = None
        except Exception:
            status, details = 'failed', {}
            try: after = self._fingerprint(target)
            except OnboardingError: after = None
        finally:
            try:
                with self.lock:
                    self.records[target] = dict(status=status, fingerprint=after or '0'*64,
                        checked_at=datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(), details=details, source=source)
                    try: self._save()
                    except Exception:
                        self.records[target].update(status='credential_unavailable', details={})
                        raise OnboardingError('credential_unavailable') from None
            finally: self.verifying[target].release()
        return self.status()


def live_canvas_cookies(campus):
    """读取现有原生宿主 Cookie；不打开网页、不把 Cookie 返回界面。"""
    if campus is None or campus.closed: return None
    target = campus
    with campus.lock:
        if getattr(campus, 'multi_context', False):
            child = campus.contexts.get(('default', 'canvas'))
            if child is None or child.closed:
                return None
            target = child
        with target.lock:
            process = target.processes.get('default')
            browser = getattr(process, 'browser', None)
            if browser is None or browser.stopping or process.poll() is not None: return None
            generation = browser.session_generation
    if sys.platform == 'win32':
        try:
            rows = browser.live_cookie_rows(timeout=2.0)
        except Exception:
            raise OnboardingError('credential_unavailable') from None
        with target.lock:
            if (campus.closed or target.closed or target.processes.get('default') is not process
                    or browser.stopping or process.poll() is not None
                    or browser.session_generation != generation):
                return None
        if type(rows) is not list:
            raise OnboardingError('credential_unavailable')
        return rows
    from PyObjCTools import AppHelper
    import Foundation
    ready, rows = threading.Event(), []
    def read():
        def received(cookies):
            if not browser.stopping and browser.session_generation == generation:
                rows.extend(browser.cookie_rows(cookies))
            ready.set()
        browser.store.httpCookieStore().getAllCookies_(received)
    if Foundation.NSThread.isMainThread():
        read()
        deadline = time.monotonic() + 2
        while not ready.is_set() and time.monotonic() < deadline:
            Foundation.NSRunLoop.currentRunLoop().runMode_beforeDate_(Foundation.NSDefaultRunLoopMode,
                Foundation.NSDate.dateWithTimeIntervalSinceNow_(.03))
    else:
        AppHelper.callAfter(read); ready.wait(2)
    if not ready.is_set(): raise OnboardingError('credential_unavailable')
    return rows


class OnboardingRuntime:
    """仅从传入的应用根目录读取凭据，复用校园和 OpenAI 协议。"""
    def __init__(self, root, *, settings, canvas_factory=None, ai_factory=None, sso=None,
                 canvas_session_loader=None, canvas_session_factory=None, credential_root=None):
        from .local_credential_store import LocalCredentialStore, validated_local_root
        from .campus_secret_store import CampusSecretStore
        from .campus_sso import CampusSSOService
        from .canvas_client import CanvasClient
        from .ai_classifier import OpenAIClassificationClient
        self.root = validated_local_root(root)
        self.credential_root = validated_local_root(self.root if credential_root is None else credential_root)
        self.native = LocalCredentialStore(self.credential_root)
        if self.native.directory.parent != self.credential_root: raise OnboardingError('credential_unavailable')
        self.settings = settings
        self.sealed = CampusSecretStore(self.root, backend=self.native)
        self.sso = sso or CampusSSOService(self.root, store=self.sealed)
        self.canvas_factory = canvas_factory or CanvasClient
        self.ai_factory = ai_factory or OpenAIClassificationClient
        self.canvas_session_loader = canvas_session_loader
        self.canvas_session_factory = canvas_session_factory or self._cookie_client

    def _credential(self, target):
        from .credential_store import CANVAS_SERVICE, CANVAS_ACCOUNT
        from .ai_keychain import AI_KEYCHAIN_SERVICE, AI_KEYCHAIN_ACCOUNT
        service, account = (CANVAS_SERVICE, CANVAS_ACCOUNT) if target == 'canvas' else (AI_KEYCHAIN_SERVICE, AI_KEYCHAIN_ACCOUNT)
        return self._stored(service, account)

    def _stored(self, service, account):
        from .unified_keychain import SERVICE, ACCOUNT, decode_document, credential_id
        # 只读统一条目；不调用全局缓存或在状态查询中迁移旧配置。
        document = decode_document(self.native.get_password(SERVICE, ACCOUNT))
        identity = credential_id(service, account)
        if identity in document['entries']: return document['entries'][identity]['value']
        if identity in document['deleted']: return None
        return self.native.get_password(service, account)

    def _canvas_cookies(self):
        from .campus_web_session import CampusSessionCache, SESSION_SERVICE, local_test_enabled, local_test_key
        rows = self.canvas_session_loader() if self.canvas_session_loader is not None else None
        if rows is None:
            def key(account):
                if local_test_enabled(self.root): return local_test_key(self.root, account)
                value = self._stored(SESSION_SERVICE, account)
                if not value: raise OnboardingError('credential_unavailable')
                return value.encode('ascii')
            cache = CampusSessionCache(self.root, 'default', key_provider=key)
            if cache.path.parent.is_symlink() or cache.path.is_symlink():
                raise OnboardingError('credential_unavailable')
            # 状态查询没有既有缓存时保持空态，不创建目录、锁文件或密钥。
            rows = cache.load() if cache.path.exists() else []
        now = time.time()
        return sorted([{'domain': row['domain'], 'path': row['path'], 'name': row['name'], 'value': row['value']}
            for row in rows if type(row) is dict and row.get('domain', '').lstrip('.') == 'oc.sjtu.edu.cn'
            and all(type(row.get(k)) is str and row[k] for k in ('path', 'name', 'value'))
            and (row.get('expires') is None or row['expires'] > now)], key=lambda row: (row['domain'], row['path'], row['name']))

    @staticmethod
    def _cookie_client(rows):
        import httpx
        from .canvas_client import CanvasClient
        cookies = httpx.Cookies()
        for row in rows: cookies.set(row['name'], row['value'], domain=row['domain'], path=row['path'])
        http = httpx.Client(base_url='https://oc.sjtu.edu.cn', timeout=15,
            follow_redirects=False, cookies=cookies, headers={'Accept': 'application/json'})
        client = CanvasClient(client=http)
        client._owns_client = True
        return client

    def _browser_data(self):
        from .campus_sso import SERVICE, ACCOUNT
        from .campus_secret_store import PREFIX
        raw = self.native.get_password(SERVICE, ACCOUNT)
        if raw is None: return {}
        if raw.startswith(PREFIX): raw = self.sealed._unseal(SERVICE, ACCOUNT, raw)
        value = json.loads(raw)
        if type(value) is not dict or value.get('version') != 2: raise OnboardingError('credential_unavailable')
        return value

    def identity(self, target):
        if target == 'browser':
            data = self._browser_data()
            cookies = data.get('cookies', {})
            if data.get('disabled') or data.get('needs_login') or not cookies.get('JAAuthCookie'): return None
            return {'cookies': cookies, 'generation': data.get('generation', 0)}
        token = self._credential(target)
        if target == 'canvas':
            if token: return {'token': token, 'origin': 'https://oc.sjtu.edu.cn'}
            cookies = self._canvas_cookies()
            if not cookies: return None
            return {'token': token, 'cookies': cookies, 'origin': 'https://oc.sjtu.edu.cn'}
        if not token: return None
        settings = self.settings()
        if not settings.ai_key_saved: return None
        return {'key': token, 'base_url': settings.ai_base_url, 'model': settings.ai_model,
            'saved': settings.ai_key_saved}

    def probe(self, target):
        if target == 'browser': return self._browser()
        if target == 'canvas': return self._canvas()
        return self._ai()

    def _browser(self):
        from .campus_sso import CampusSSOError
        try:
            if not self.sso.has_login(): raise OnboardingError('needs_login')
            # 邮箱 GetInfo 只验证校园身份，不读取邮件或要求邮箱密码。
            self.sso.mail_account()
            return {'verified': True, 'details': {}}
        except CampusSSOError as error:
            raise OnboardingError('needs_login' if error.code == 'needs_login' else
                'credential_unavailable' if error.code == 'local_store' else
                'invalid_response' if error.code == 'invalid_response' else 'network_error') from None

    def _canvas(self):
        from .canvas_client import CanvasError, CanvasNetworkError, CanvasProtocolError
        token = self._credential('canvas')
        cookies = [] if token else self._canvas_cookies()
        if not token and not cookies: raise OnboardingError('not_configured')
        last = None
        sources = [('token', token)] if token else []
        if cookies: sources.append(('web_session', cookies))
        for source, value in sources:
            try:
                factory = self.canvas_factory(token=value, timeout=15) if source == 'token' else self.canvas_session_factory(value)
                return dict(self._read_canvas(factory), source=source)
            except OnboardingError as error: last = error
            except CanvasError: last = OnboardingError('invalid_response')
        raise last or OnboardingError('failed')

    @staticmethod
    def _read_canvas(factory):
        from .canvas_client import CanvasError, CanvasNetworkError, CanvasProtocolError
        try:
            with factory as client:
                # 课程接口真实授权读取已足以确认连接；不附加 profile scope，
                # 也不在新手验证中遍历最多 100 页课程。
                details = client.probe_course_access()
                return {'verified': True, 'details': OnboardingService._details('canvas', details)}
        except CanvasProtocolError: raise OnboardingError('invalid_response') from None
        except CanvasNetworkError: raise OnboardingError('network_error') from None
        except CanvasError as error:
            raise OnboardingError('invalid_token' if error.status_code == 401 else
                'forbidden' if error.status_code == 403 else 'network_error') from None

    def _ai(self):
        from .ai_classifier import AIClassificationError
        token = self._credential('ai')
        settings = self.settings()
        if not token or not settings.ai_key_saved: raise OnboardingError('not_configured')
        client = None
        try:
            # 一次最小无工具请求，不携带历史，也不使用全局生产运行目录。
            client = self.ai_factory(api_key=token, base_url=settings.ai_base_url, model=settings.ai_model,
                timeout=30, limiter=lambda: None)
            # 与设置页共用当前模型的短文本连通性检查及总期限。
            if type(client.test_connection()) is not str:
                raise OnboardingError('invalid_response')
            return {'verified': True, 'details': {'model': settings.ai_model, 'text_verified': True}}
        except AIClassificationError as error:
            raise OnboardingError('forbidden' if error.status_code in {401, 403} else
                'network_error' if error.category in {'timeout', 'network'} else 'failed') from None
        finally:
            if client is not None: client.close()

    def close(self):
        self.sso.close()
