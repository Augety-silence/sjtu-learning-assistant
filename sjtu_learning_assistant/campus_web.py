"""校内网页实验：专用进程、共享会话与有限的本地控制消息。"""
from __future__ import annotations

import json
from contextlib import contextmanager
import os
import platform
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

SITES = {
    'canvas': ('Canvas', 'https://oc.sjtu.edu.cn/'),
    'mail': ('交大邮箱', 'https://mail.sjtu.edu.cn/'),
    'drive': ('交大云盘', 'https://pan.sjtu.edu.cn/'),
    'portal': ('交我办', 'https://my.sjtu.edu.cn/'),
    'teaching': ('教学信息服务网', 'https://i.sjtu.edu.cn/'),
    'questionnaire': ('交大问卷', 'https://wj.sjtu.edu.cn/questionnaire/list'),
    'community': ('水源社区', 'https://shuiyuan.sjtu.edu.cn/'),
    'transcribe': ('交大转录', 'https://translate.sjtu.edu.cn/ai/ui/transcribe'),
    'library': ('图书馆馆藏', 'https://www.lib.sjtu.edu.cn/'),
    'library_seat': ('图书馆座位', 'https://libseat.sjtu.edu.cn/'),
    'library_space': ('图书馆空间', 'https://libspace.sjtu.edu.cn/'),
    'meeting': ('学生中心会议室', 'https://scseat.sjtu.edu.cn/'),
    'web': ('网页', 'https://example.com/'),
}
BACKGROUND_FACILITY_SITES = frozenset({'library_seat', 'library_space', 'meeting'})
PROFILES = {'default': '默认账户', 'secondary': '备用账户'}
PHASES = frozenset({'opening', 'loaded', 'needs_login', 'failed', 'blocked', 'clearing', 'cleared', 'closed', 'authenticating'})

CANVAS_PROBE_FAILURE_STAGES = frozenset({'none', 'existing_probe', 'exchange',
    'session_probe', 'settings_probe', 'session_timeout', 'settings_timeout',
    'cancelled', 'exchange_rejected', 'native_error', 'navigation_changed'})


def sanitize_canvas_probe(value):
    if type(value) is not dict: return None
    booleans = ('loaded', 'https', 'at_account_settings', 'has_query',
        'has_fragment', 'mounted', 'visible')
    if any(type(value.get(key)) is not bool for key in booleans): return None
    if value.get('probe') is not None and type(value.get('probe')) is not bool: return None
    if value.get('host') not in {'canvas', 'jaccount', 'other'}: return None
    if value.get('failure_stage') not in CANVAS_PROBE_FAILURE_STAGES: return None
    return dict({key: value[key] for key in booleans}, probe=value.get('probe'),
        host=value['host'], failure_stage=value['failure_stage'])


class CampusWebError(ValueError):
    def __init__(self, message, *, category='execution', retryable=False):
        super().__init__(message)
        self.category = category
        self.retryable = retryable


BROWSER_TAB_RE = re.compile(r'^tab_[a-z0-9]{1,16}$')
MAX_BROWSER_TABS = 12


def is_browser_tab(site: object) -> bool:
    return type(site) is str and bool(BROWSER_TAB_RE.fullmatch(site))


def site_label(site: str) -> str:
    return SITES[site][0] if site in SITES else '内置浏览器'


def validate_site(site: object) -> str:
    if type(site) is not str or site not in SITES:
        raise CampusWebError('请选择已提供的校内网页。')
    return site


def validate_context(site: object) -> str:
    if type(site) is str and (site in SITES or is_browser_tab(site)):
        return site
    raise CampusWebError('请选择已提供的校内网页。')

def validate_profile(profile: object) -> str:
    if type(profile) is not str or profile not in PROFILES:
        raise CampusWebError('请选择默认账户或备用账户。')
    return profile

def navigation_kind(url: str) -> str:
    """浏览器接受HTTP/HTTPS网址，不接收本地文件或脚本协议。"""
    if url == 'about:blank':
        return 'blank'
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or '').lower()
        valid = (parsed.scheme in {'http', 'https'} and bool(host)
                 and (parsed.port is None or 0 < parsed.port <= 65535)
                 and not any(c.isspace() or ord(c) < 32 for c in url) and '\\' not in url)
    except (ValueError, AttributeError):
        return 'blocked'
    if not valid or parsed.username is not None or parsed.password is not None:
        return 'blocked'
    return 'campus' if host == 'sjtu.edu.cn' or host.endswith('.sjtu.edu.cn') else 'external'


def address_target(value, site):
    if type(value) is not str or not value.strip() or len(value) > 2048 or any(ord(c) < 32 or c.isspace() for c in value.strip()) or '\\' in value:
        raise CampusWebError('请输入有效的网页地址。')
    url = value.strip()
    if '://' not in url:
        url = 'https://' + url
    if navigation_kind(url) not in {'campus', 'external'}:
        raise CampusWebError('请输入 HTTP 或 HTTPS 网页地址。')
    host = urlsplit(url).hostname
    target = next((key for key, (_, start) in SITES.items() if key != 'web' and urlsplit(start).hostname == host), 'web')
    if host == 'jaccount.sjtu.edu.cn':
        target = site
    if target == 'questionnaire' and (host == 'jaccount.sjtu.edu.cn'
            or any(segment in {'login', 'signin', 'sign-in'} for segment in urlsplit(url).path.lower().split('/'))):
        # 工具发起登录必须从业务入口创建认证上下文；平台自动重定向不经过此函数。
        url = SITES['questionnaire'][1]
    return url, target

def store_identifier(support_root: Path, profile: str, *, context=None) -> str:
    validate_profile(profile)
    suffix = '' if context is None else '/context/' + validate_site(context)
    return str(uuid.uuid5(uuid.NAMESPACE_URL, support_root.resolve().as_uri() + '/campus-web/' + profile + suffix))

def available() -> bool:
    try:
        return sys.platform == 'win32' or (sys.platform == 'darwin' and int(platform.mac_ver()[0].split('.')[0]) >= 14)
    except (ValueError, IndexError):
        return False

class CampusWebService:
    """只向无本地业务桥接的网页进程传递固定站点ID，不导出Cookie。"""
    def __init__(self, support_root: Path, *, launcher=subprocess.Popen, supported=None, cloud_token_handler=None, multi_context=False, context_id=None):
        self.root = support_root.resolve()
        self.launcher = launcher
        self.supported = available() if supported is None else supported
        self.lock = threading.RLock()
        self.processes = {}
        self.states = {}
        from .campus_web_cloud_auth import CloudWebBinding
        self.cloud_binding = CloudWebBinding(cloud_token_handler) if cloud_token_handler is not None else None
        self.closed = False
        self.pending = {}
        self.private_cookie_requests = {}
        self.canvas_connection = {'status': 'needs_login', 'site': 'canvas'}
        self.latest_canvas_probe = None
        self.rpc_locks = {p: threading.RLock() for p in PROFILES}
        self.multi_context = multi_context
        self.context_id = validate_context(context_id) if context_id is not None else None
        self.contexts = {}
        self.foreground = {}
        self.clearing_profiles = set()
        self.closing_contexts = set()
        self.user_activated_contexts = set()
        self.context_profile = None
        self.page_open_processes = {}
        self.pending_tabs = []
        self._on_session_updated = None

    def _reconcile_clearing_locked(self, profile):
        if profile not in self.clearing_profiles:
            return
        children = [child for (p, _), child in self.contexts.items() if p == profile]
        if not children:
            self.clearing_profiles.discard(profile)
            return
        finished = True
        for child in children:
            with child.lock:
                state = child.states.get(profile, {})
                process = child.processes.get(profile)
                phase = state.get('phase')
                exited = process is not None and process.poll() is not None
                if not exited and phase not in {'cleared', 'closed', 'failed'}:
                    finished = False
                    break
        if finished:
            self.clearing_profiles.discard(profile)

    def for_site(self, site, profile='default', *, allow_tab=False):
        site = validate_context(site) if allow_tab else validate_site(site)
        profile = validate_profile(profile)
        if not self.multi_context:
            if self.context_id is not None and self.context_id != site:
                raise CampusWebError('网页业务上下文不匹配。', category='conflict')
            return self
        with self.lock:
            self._reconcile_clearing_locked(profile)
            if self.closed or profile in self.clearing_profiles or (profile, site) in self.closing_contexts:
                raise CampusWebError('校园网页已关闭或账户正在清除。', category='cancelled')
            key = (profile, site)
            if key not in self.contexts:
                if is_browser_tab(site):
                    active_tabs = sum(1 for p, s in self.contexts if p == profile and is_browser_tab(s))
                    if active_tabs >= MAX_BROWSER_TABS:
                        raise CampusWebError(f'最多同时打开 {MAX_BROWSER_TABS} 个内置浏览器页面，请先关闭部分标签页。')
                child = CampusWebService(self.root, launcher=self.launcher, supported=self.supported, context_id=site)
                child.cloud_binding = self.cloud_binding
                child.context_profile = profile
                child._on_session_updated = lambda prof, src_site: self.sync_session(prof, exclude_site=src_site)
                self.contexts[key] = child
            return self.contexts[key]

    def all_processes(self):
        if not self.multi_context: return tuple(self.processes.values())
        with self.lock: children = tuple(self.contexts.values())
        return tuple(process for child in children for process in child.all_processes())

    def _refresh_foreground(self, profile):
        site = self.foreground.get(profile)
        child = self.contexts.get((profile, site))
        if child is not None:
            with child.lock:
                if profile in child.states: self.states[profile] = dict(child.states[profile])
                if profile in child.processes: self.processes[profile] = child.processes[profile]
        else:
            self.states.pop(profile, None); self.processes.pop(profile, None)

    def _hide_child(self, child, profile):
        with child.lock:
            state = child.states.get(profile, {})
            process = child.processes.get(profile)
            if process is not None and process.poll() is None and state.get('surface_mode') not in {'window', 'hidden'}:
                child._send(profile, 'mount', child.context_id, {'rect':{'x':0,'y':0,'width':0,'height':0}, 'visible':False, 'detached':False})
                child.states[profile] = dict(state, visibility='hidden', placement='hidden')

    def activate(self, site, profile='default'):
        site = validate_context(site); profile = validate_profile(profile)
        if not self.multi_context: return dict(status='active', site=site, profile=profile)
        child = self.for_site(site, profile, allow_tab=True)
        with self.lock:
            if self.closed or profile in self.clearing_profiles or (profile, site) in self.closing_contexts or self.contexts.get((profile, site)) is not child:
                raise CampusWebError('校园业务窗口正在关闭或清除。', category='cancelled')
            if is_browser_tab(site):
                for (p, s), other in tuple(self.contexts.items()):
                    if p == profile and other is not child and is_browser_tab(s):
                        self._hide_child(other, profile)
                return dict(status='active', site=site, context=site, profile=profile)
            previous = self.contexts.get((profile, self.foreground.get(profile)))
            if previous is not None and previous is not child:
                self._hide_child(previous, profile)
            self.user_activated_contexts.add((profile, site))
            self.foreground[profile] = site
            self._refresh_foreground(profile)
        return dict(status='active', site=site, context=site, profile=profile)

    def sync_session(self, profile='default', *, exclude_site=None):
        """将同一档案刚捕获的新 SSO 会话同步到其它已打开的隔离上下文。"""
        profile = validate_profile(profile)
        if self.multi_context:
            with self.lock:
                if self.closed or profile in self.clearing_profiles:
                    return dict(status='skipped', profile=profile, synced=0)
                targets = [
                    (s, child) for (p, s), child in self.contexts.items()
                    if p == profile and s != exclude_site and (p, s) not in self.closing_contexts
                ]
            synced = 0
            for target_site, child in targets:
                with child.lock:
                    process = child.processes.get(profile)
                    state = child.states.get(profile, {})
                    if (child.closed or process is None or process.poll() is not None
                            or state.get('phase') in {'clearing', 'cleared', 'closed', 'failed'}):
                        continue
                    try:
                        child._send(profile, 'sync_session', target_site)
                        synced += 1
                    except CampusWebError:
                        pass
            return dict(status='synced', profile=profile, synced=synced)
        with self.lock:
            process = self.processes.get(profile)
            state = self.states.get(profile, {})
            site = state.get('site', self.context_id or 'mail')
            if (self.closed or process is None or process.poll() is not None
                    or state.get('phase') in {'clearing', 'cleared', 'closed', 'failed'}):
                return dict(status='skipped', profile=profile, synced=0)
            try:
                self._send(profile, 'sync_session', site)
                return dict(status='synced', profile=profile, synced=1)
            except CampusWebError:
                return dict(status='skipped', profile=profile, synced=0)

    def sync_login_generation(self, profile='default', generation=None, *, clear_sso_cookies=False):
        """断开/重连校园登录时同步运行中原生宿主的代际，避免新登录被旧代际拒绝。"""
        profile = validate_profile(profile)
        if type(generation) is not int or generation < 0:
            return dict(status='skipped', profile=profile, updated=0)
        if self.multi_context:
            with self.lock:
                if self.closed:
                    return dict(status='skipped', profile=profile, updated=0)
                targets = [
                    (s, child) for (p, s), child in self.contexts.items()
                    if p == profile and (p, s) not in self.closing_contexts
                ]
            updated = 0
            for target_site, child in targets:
                res = child.sync_login_generation(profile, generation, clear_sso_cookies=clear_sso_cookies)
                updated += res.get('updated', 0)
            return dict(status='synced', profile=profile, updated=updated)
        with self.lock:
            process = self.processes.get(profile)
            state = self.states.get(profile, {})
            site = state.get('site', self.context_id or 'mail')
            if (self.closed or process is None or process.poll() is not None
                    or state.get('phase') in {'clearing', 'cleared', 'closed', 'failed'}):
                return dict(status='skipped', profile=profile, updated=0)
            try:
                self._send(profile, 'sync_login_generation', site, {
                    'generation': generation,
                    'clear_sso_cookies': bool(clear_sso_cookies),
                })
                return dict(status='synced', profile=profile, updated=1)
            except CampusWebError:
                return dict(status='skipped', profile=profile, updated=0)

    def close_context(self, site, profile='default'):
        site = validate_context(site); profile = validate_profile(profile)
        if not self.multi_context:
            self.close(); return dict(status='closed', site=site, profile=profile)
        with self.lock:
            key = (profile, site)
            if key in self.closing_contexts:
                return dict(status='closing', site=site, context=site, profile=profile)
            child = self.contexts.get(key)
            self.closing_contexts.add(key)
        try:
            if child is not None:
                child.cloud_binding = None
                child.close()
        finally:
            with self.lock:
                self.contexts.pop(key, None); self.closing_contexts.discard(key)
                self.user_activated_contexts.discard(key)
                if self.foreground.get(profile) == site:
                    replacement = next(
                        (s for p, s in self.contexts
                         if p == profile and not is_browser_tab(s)
                         and (p, s) in self.user_activated_contexts),
                        None,
                    )
                    if replacement is None:
                        replacement = next(
                            (s for p, s in self.contexts
                             if p == profile and not is_browser_tab(s)
                             and s not in BACKGROUND_FACILITY_SITES),
                            None,
                        )
                    if replacement is None: self.foreground.pop(profile, None)
                    else: self.foreground[profile] = replacement
                    self._refresh_foreground(profile)
        return dict(status='closed', site=site, context=site, profile=profile)

    def ack_pending_tabs(self, tab_ids):
        ids = set(tab_ids)
        if self.multi_context:
            with self.lock:
                children = tuple(self.contexts.values())
            for child in children:
                child.ack_pending_tabs(ids)
            return dict(status='acked', count=len(ids))
        with self.lock:
            self.pending_tabs = [row for row in self.pending_tabs if row.get('id') not in ids]
        return dict(status='acked', count=len(ids))

    @contextmanager
    def profile_lease(self, profile='default', *, cancel_check=None):
        """同账户的导航及业务步骤串行；先取租约，再取短时状态锁。"""
        profile = validate_profile(profile)
        lock = self.rpc_locks[profile]
        if cancel_check is None:
            lock.acquire()
        else:
            while not lock.acquire(timeout=.1):
                if cancel_check():
                    raise CampusWebError('校园业务已取消。', category='cancelled')
                with self.lock:
                    if self.closed:
                        raise CampusWebError('校园网页已关闭。', category='cancelled')
        try:
            if cancel_check and cancel_check():
                raise CampusWebError('校园业务已取消。', category='cancelled')
            with self.lock:
                if self.closed:
                    raise CampusWebError('校园网页已关闭。', category='cancelled')
                if self.states.get(profile, {}).get('phase') == 'clearing':
                    raise CampusWebError('校园会话正在清除。', category='cancelled')
            yield
        finally:
            lock.release()

    def status(self, *, include_address=False):
        if self.multi_context:
            with self.lock:
                children = tuple(self.contexts.items()); foreground = dict(self.foreground)
                activated = frozenset(self.user_activated_contexts)
            contexts = []
            browser_tabs = []
            pending_tabs = []
            canvas = dict(self.canvas_connection); probe = self.latest_canvas_probe
            for (profile, site), child in children:
                result = child.status(include_address=include_address)
                background_only = (
                    not is_browser_tab(site)
                    and site in BACKGROUND_FACILITY_SITES
                    and (profile, site) not in activated
                    and foreground.get(profile) != site
                )
                rows = [
                    dict(row, context=site, **({'background_only': True} if background_only else {}))
                    for row in result['states'] if row['profile'] == profile
                ]
                if is_browser_tab(site):
                    browser_tabs.extend(rows)
                    with child.lock:
                        pending_tabs.extend(dict(item) for item in child.pending_tabs)
                else:
                    contexts.extend(rows)
                if profile == 'default' and site == 'canvas':
                    canvas = result['canvas_connection']; probe = result['latest_canvas_probe']
            states = [dict(row) for row in contexts if foreground.get(row['profile']) == row['context']]
            all_rows = contexts + browser_tabs
            with self.lock:
                for profile in tuple(self.clearing_profiles):
                    relevant = [row for row in all_rows if row['profile'] == profile]
                    if not relevant or all(row['phase'] in {'cleared','closed','failed'} for row in relevant):
                        self.clearing_profiles.discard(profile)
                for profile in PROFILES: self._refresh_foreground(profile)
            return dict(supported=self.supported, profiles=[dict(id=k,label=v) for k,v in PROFILES.items()],
                sites=[dict(id=k,label=v[0],url=v[1]) for k,v in SITES.items()], states=states, contexts=contexts,
                browser_tabs=browser_tabs, pending_tabs=pending_tabs,
                foreground=foreground, cloud_connection=self.cloud_binding.status() if self.cloud_binding else {'status':'not_enabled'},
                canvas_connection=canvas, latest_canvas_probe=probe, platform_scope='macOS 14及以上或 Windows WebView2 应用内浏览器。')
        with self.lock:
            states = []
            for profile, state in self.states.items():
                process = self.processes.get(profile)
                if process is not None and process.poll() is not None:
                    state = dict(state, phase=('cleared' if state['phase'] == 'cleared' else 'closed') if process.returncode == 0 else 'failed', host='')
                state = dict(state, profile=profile)
                if not include_address:state.pop('display_url', None)
                states.append(state)
            return dict(supported=self.supported, profiles=[dict(id=k, label=v) for k,v in PROFILES.items()],
                        sites=[dict(id=k, label=v[0], url=v[1]) for k,v in SITES.items()], states=states,
                        cloud_connection=self.cloud_binding.status() if self.cloud_binding else {'status':'not_enabled'},
                        canvas_connection=dict(self.canvas_connection),
                        latest_canvas_probe=dict(self.latest_canvas_probe) if self.latest_canvas_probe is not None else None,
                        platform_scope='macOS 14及以上或 Windows WebView2 应用内浏览器。')

    def _fail_pending(self, profile, process, *, cancelled=False):
        """终止回执只作用于当前宿主，不重发请求或清除网页登录数据。"""
        with self.lock:
            if self.processes.get(profile) is not process: return False
            from .canvas_web_auth import connection_result
            status = 'cancelled' if cancelled else 'invalid_response'
            failure = dict(status=status, site=self.states.get(profile, {}).get('site', 'canvas'),
                error='应用内校园网页已关闭或加载失败，请重新打开官方页面。', category='execution')
            if profile == 'default' and self.canvas_connection.get('status') == 'opening':
                self.canvas_connection = connection_result(status)
            released = False
            for owner, ready, response in self.pending.values():
                if owner is process and not ready.is_set():
                    response['result'] = dict(failure)
                    ready.set()
                    released = True
            for owner, ready, response in self.private_cookie_requests.values():
                if owner is process and not ready.is_set():
                    response['cookies'] = []
                    ready.set()
                    released = True
            return released

    def _read_events(self, profile, process):
        try:
            for line in process.stdout:
                if len(line.encode('utf-8')) > 250_000:
                    continue
                try:
                    value = json.loads(line)
                    if isinstance(value, dict) and value.get('type') in {'school_model_cookies', 'transcription_cookies'}:
                        # 只交给确定性的学校API服务，不进入通用RPC、网页状态或Agent。
                        with self.lock:
                            pending = self.private_cookie_requests.get(value.get('request_id'))
                            if (pending and pending[0] is process and not pending[1].is_set() and profile == 'default' and
                                    not self.closed and self.states.get(profile, {}).get('phase') != 'clearing'):
                                pending[2]['cookies'] = value.get('cookies', [])
                                pending[1].set()
                        continue
                    if isinstance(value, dict) and value.get('type') == 'cloud_token':
                        with self.lock:
                            authorized = (profile == 'default' and self.cloud_binding is not None and not self.closed and self.processes.get(profile) is process and self.states.get(profile, {}).get('phase') != 'clearing')
                        if authorized: self.cloud_binding.submit(profile, value.get('credential'))
                        continue
                    if isinstance(value, dict) and value.get('type') == 'canvas_probe':
                        probe = sanitize_canvas_probe(value.get('probe'))
                        with self.lock:
                            if (probe is not None and profile == 'default' and not self.closed
                                    and self.processes.get(profile) is process
                                    and self.states.get(profile, {}).get('phase') not in {'clearing', 'cleared'}):
                                self.latest_canvas_probe = probe
                        continue
                    if isinstance(value, dict) and value.get('type') == 'canvas_connection':
                        from .canvas_web_auth import connection_result
                        raw = value.get('result')
                        if type(raw) is not dict: continue
                        result = connection_result(raw.get('status'), reused=raw.get('reused'))
                        with self.lock:
                            if profile != 'default' or self.closed or self.processes.get(profile) is not process:
                                continue
                            if self.states.get(profile, {}).get('phase') in {'failed', 'closed'}:
                                continue
                            pending = self.pending.get(value.get('request_id'))
                            if pending and pending[1].is_set():
                                continue
                            if (self.states.get(profile, {}).get('phase') in {'clearing', 'cleared'}
                                    and result['status'] != 'cancelled'):
                                continue
                            self.canvas_connection = result
                            if pending and pending[0] is process:
                                pending[2]['result'] = result
                                pending[1].set()
                        continue
                    if isinstance(value, dict) and value.get('type') == 'session_updated':
                        with self.lock:
                            callback = (
                                self._on_session_updated
                                if not self.closed and self.processes.get(profile) is process
                                and self.states.get(profile, {}).get('phase') != 'clearing'
                                else None
                            )
                            source_site = self.context_id or self.states.get(profile, {}).get('site')
                        if callable(callback):
                            try: callback(profile, source_site)
                            except Exception: pass
                        continue
                    if isinstance(value, dict) and value.get('type') == 'new_tab_request':
                        target_url = value.get('url')
                        if (is_browser_tab(self.context_id)
                                and type(target_url) is str and len(target_url) <= 2048
                                and navigation_kind(target_url) in {'campus', 'external'}):
                            with self.lock:
                                if (self.processes.get(profile) is process and not self.closed
                                        and self.states.get(profile, {}).get('phase') != 'clearing'):
                                    self.pending_tabs.append({
                                        'id': uuid.uuid4().hex,
                                        'url': target_url,
                                        'source_site': self.context_id,
                                        'profile': profile,
                                    })
                                    if len(self.pending_tabs) > 20:
                                        self.pending_tabs = self.pending_tabs[-20:]
                        continue
                    if isinstance(value, dict) and value.get('request_id'):
                        with self.lock:
                            pending = self.pending.get(value['request_id'])
                            if pending and pending[0] is process and not pending[1].is_set():
                                pending[2].update(value)
                                pending[1].set()
                        continue
                    phase, site, host = value.get('phase'), value.get('site'), value.get('host', '')
                    if phase not in PHASES or (site not in SITES and not is_browser_tab(site)) or type(host) is not str:
                        continue
                    if self.context_id is not None and site != self.context_id:
                        continue
                    if host and (len(host) > 253 or host != urlsplit('https://' + ('['+host+']' if ':' in host else host) + '/').hostname or any(c.isspace() or ord(c)<32 for c in host)):
                        continue
                    with self.lock:
                        if self.processes.get(profile) is process:
                            if self.states.get(profile, {}).get('phase') == 'clearing' and phase not in {'clearing', 'cleared', 'failed'}:
                                continue
                            previous=self.states.get(profile,{})
                            self.states[profile] = dict(phase=phase, site=site, host=host,
                                **{key:previous[key] for key in ('presentation_requested_id','presentation_id') if key in previous})
                            presentation=value.get('presentation_id')
                            if isinstance(presentation,str) and re.fullmatch(r'[a-f0-9]{32}',presentation):
                                self.states[profile]['presentation_id']=presentation
                            url=value.get('url')
                            if type(url) is str and len(url)<=2048 and navigation_kind(url) in {'campus','external'}:
                                parts=urlsplit(url)
                                from .canvas_web_auth import safe_canvas_address
                                self.states[profile]['url']=safe_canvas_address(parts._replace(query='',fragment='').geturl())
                            display_url=value.get('display_url')
                            if type(display_url) is str and len(display_url)<=2048 and navigation_kind(display_url) in {'campus','external'}:
                                from .canvas_web_auth import safe_canvas_address
                                self.states[profile]['display_url']=safe_canvas_address(display_url)
                            for key,allowed in (('auth',{'signed_in','needs_login','unknown'}),('placement',{'embedded','detached','hidden'}),('surface_mode',{'window','embedded','hidden'})):
                                if value.get(key) in allowed:self.states[profile][key]=value[key]
                            quality=value.get('quality')
                            if type(quality) is dict:
                                self.states[profile]['quality']={k:v for k,v in quality.items() if k in {'controls','has_text','missing_create_control'} and type(v) in (int,bool)}
                            session=value.get('session')
                            if isinstance(session,dict):
                                self.states[profile]['session']={k:v for k,v in session.items() if k in {'state','cached_cookies','encrypted','maximum_age_hours','sso_attempts','key_storage'} and type(v) in (str,int,bool)}
                            if site == 'meeting':
                                from .campus_web_session import sanitize_meeting_probe
                                probe = sanitize_meeting_probe(value.get('meeting_probe'))
                                if probe:self.states[profile]['meeting_probe'] = probe
                            elif site in {'library_seat', 'library_space'}:
                                from .campus_web_session import sanitize_meeting_probe
                                probe = sanitize_meeting_probe(value.get('library_probe'))
                                if probe:self.states[profile]['library_probe'] = probe
                            visibility = value.get('visibility')
                            if visibility in {'visible', 'hidden'}:
                                self.states[profile]['visibility'] = visibility
                            navigation = value.get('navigation')
                            if type(navigation) is dict:
                                self.states[profile]['navigation'] = {k:v for k,v in navigation.items() if k in {'can_go_back','can_go_forward'} and type(v) is bool}
                            title = value.get('title')
                            if type(title) is str:
                                cleaned_title = ' '.join(title.split())[:120]
                                if cleaned_title and not any(ord(c) < 32 for c in cleaned_title):
                                    self.states[profile]['title'] = cleaned_title
                            if phase in {'failed', 'closed'}:
                                self._fail_pending(profile, process, cancelled=phase == 'closed')
                except (ValueError, TypeError, AttributeError):
                    continue
        finally:
            process.stdout.close()
            with self.lock:
                if self.processes.get(profile) is process:
                    code = process.poll()
                    self._fail_pending(profile, process, cancelled=code == 0)
                    state = self.states.get(profile, {})
                    if state.get('phase') not in {'clearing', 'cleared', 'failed', 'closed'}:
                        self.states[profile] = dict(state, phase='closed' if code == 0 else 'failed',
                            site=state.get('site', 'canvas'), host='')

    def _send(self, profile, command, site, payload=None):
        if self.context_id is not None and site != self.context_id:
            raise CampusWebError('网页业务上下文不匹配。', category='conflict')
        if self.context_profile is not None and profile != self.context_profile:
            raise CampusWebError('网页账户上下文不匹配。', category='conflict')
        process = self.processes.get(profile)
        if process is None or process.poll() is not None:
            if getattr(sys, 'frozen', False):
                args = [sys.executable, '--campus-web', '--site', site, '--profile', profile, '--controlled']
            else:
                args = [sys.executable, '-m', 'sjtu_learning_assistant.campus_web', '--site', site, '--profile', profile, '--controlled']
            if self.context_id is not None: args.extend(['--context', self.context_id])
            env = dict(os.environ, SJTU_APP_SUPPORT_DIR=str(self.root))
            try:
                process = self.launcher(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, text=True, encoding='utf-8', env=env,
                                       cwd=str(Path(__file__).resolve().parents[1]))
            except OSError:
                self.states[profile] = dict(phase='failed', site=site, host='')
                raise CampusWebError('无法启动校内网页窗口，请重新打开应用后重试。') from None
            self.processes[profile] = process
            threading.Thread(target=self._read_events, args=(profile,process), daemon=True).start()
        try:
            process.stdin.write(json.dumps(dict(command=command, site=site, **(payload or {})), ensure_ascii=False) + '\n')
            process.stdin.flush()
        except (OSError, ValueError):
            self.states[profile] = dict(phase='failed', site=site, host='')
            raise CampusWebError('校内网页窗口已关闭，请重新打开。') from None

    def open(self, site, profile='default', *, activate=False):
        site = validate_context(site); profile = validate_profile(profile)
        if self.multi_context:
            child = self.for_site(site, profile, allow_tab=True)
            with child.lock:
                process = child.processes.get(profile); state = child.states.get(profile, {})
                page_started = (state.get('phase') in {'opening', 'loaded', 'needs_login', 'authenticating'}
                    and (child.page_open_processes.get(profile) is process or bool(state.get('host') or state.get('url'))))
                running = process is not None and process.poll() is None and state.get('site') == site and page_started
            result = dict(status=state.get('phase', 'opening'), site=site, profile=profile) if running else child.open(site, profile)
            if activate: self.activate(site, profile)
            return dict(result, context=site)
        with self.profile_lease(profile), self.lock:
            if self.closed or not self.supported:
                raise CampusWebError('当前系统不支持应用内校园浏览器。')
            if self.states.get(profile, {}).get('phase') == 'clearing':
                raise CampusWebError('正在清除这个账户的网页登录数据，请稍后再打开。')
            process = self.processes.get(profile)
            previous = self.states.get(profile, {})
            if previous.get('phase') in {'failed', 'closed'} and previous.get('surface_mode') != 'window' and process is not None and process.poll() is None:
                try:
                    process.terminate()
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    try:
                        process.kill()
                        process.wait(timeout=2)
                    except (OSError, ValueError, subprocess.TimeoutExpired):
                        raise CampusWebError('无法关闭失败的校园网页，请重新打开应用。') from None
                except (OSError, ValueError):
                    raise CampusWebError('无法关闭失败的校园网页，请重新打开应用。') from None
            self.states[profile] = dict(phase='opening', site=site, host='',
                **{key: previous[key] for key in ('surface_mode', 'placement', 'visibility') if key in previous})
            self._send(profile, 'open', site)
            self.page_open_processes[profile] = self.processes[profile]
        return dict(status='opening', site=site, profile=profile)

    def present(self, site, profile='default', mode='window'):
        """显式改变同一网页的展示位置，不导航或丢弃表单草稿。"""
        site = validate_context(site); profile = validate_profile(profile)
        if type(mode) is not str or mode not in {'window', 'embedded', 'hidden'}:
            raise CampusWebError('请选择独立窗口、侧栏或隐藏网页。')
        if self.multi_context:
            child = self.for_site(site, profile, allow_tab=True)
            result = child.present(site, profile, mode)
            if mode != 'hidden': self.activate(site, profile)
            return dict(result, context=site)
        with self.lock:
            if self.closed or not self.supported:
                raise CampusWebError('当前系统不支持应用内校园浏览器。')
            state = self.states.get(profile, {})
            if state.get('phase') in {'clearing', 'cleared'}:
                raise CampusWebError('正在清除这个账户的网页登录数据，请稍后再打开。')
            process = self.processes.get(profile)
            running = process is not None and process.poll() is None
            if running and state.get('site', site) != site:
                raise CampusWebError('当前网页已切换，请刷新网页状态后再打开窗口。', category='conflict', retryable=True)
            if mode == 'hidden' and not running:
                return dict(status='hidden', site=site, profile=profile, surface_mode='hidden', placement='hidden')
            presentation_id=uuid.uuid4().hex
            self._send(profile, 'present', site, {'mode': mode,'presentation_id':presentation_id})
            self.states[profile] = dict(state, phase=state.get('phase', 'opening') if running else 'opening',
                site=site, host=state.get('host', ''), surface_mode=mode,
                placement=state.get('placement', 'hidden') if mode == 'window' else 'hidden',
                visibility=state.get('visibility', 'hidden') if mode == 'window' else 'hidden',
                presentation_requested_id=presentation_id)
            return dict(status='dispatched', site=site, profile=profile,
                surface_mode=mode, placement='detached' if mode == 'window' else 'hidden',presentation_id=presentation_id)

    def connect_canvas(self):
        if self.multi_context: return self.for_site('canvas').connect_canvas()
        # Fixed empty-payload UI action; credentials and tickets stay in native code.
        from .canvas_web_auth import connection_result
        profile = 'default'
        if not self.rpc_locks[profile].acquire(blocking=False):
            return connection_result('busy')
        identity = uuid.uuid4().hex; ready = threading.Event(); response = {}
        try:
            with self.lock:
                if self.closed: return connection_result('cancelled')
                if not self.supported: return connection_result('unsupported')
                if self.states.get(profile, {}).get('phase') in {'clearing', 'cleared'}:
                    return connection_result('cancelled')
                self.canvas_connection = connection_result('opening')
                self.latest_canvas_probe = None
                self._send(profile, 'canvas_connect', 'canvas', {'request_id': identity})
                self.pending[identity] = (self.processes[profile], ready, response)
            if not ready.wait(42):
                with self.lock:
                    self.canvas_connection = connection_result('invalid_response')
                    return dict(self.canvas_connection)
            result = response.get('result', {})
            return connection_result(result.get('status'), reused=result.get('reused'))
        finally:
            with self.lock: self.pending.pop(identity, None)
            self.rpc_locks[profile].release()

    def download(self, site, profile, url, download_id):
        site=validate_site(site);profile=validate_profile(profile)
        if self.multi_context: return self.for_site(site, profile).download(site, profile, url, download_id)
        from .mcp_setup_docs import public_doc_url
        from .mcp_packages import SetupPackages
        from .external_mcp import MCPClientError
        try:
            url=public_doc_url(url);row=SetupPackages(self.root).record(download_id)
            if row['source_url']!=url:raise MCPClientError('下载地址与记录不一致。')
        except MCPClientError as error:raise CampusWebError(str(error),category='download') from None
        identity=uuid.uuid4().hex;ready=threading.Event();response={}
        with self.rpc_locks[profile]:
            try:
                with self.lock:
                    if self.closed or not self.supported:raise CampusWebError('当前系统不支持内置浏览器下载。',category='unsupported')
                    self._send(profile,'download',site,dict(url=url,download_id=download_id,request_id=identity))
                    self.pending[identity]=(self.processes[profile],ready,response)
                if not ready.wait(65):raise CampusWebError('浏览器下载尚未确认，请查看下载状态。',category='download')
                result=response.get('result',{})
                if result.get('error'):raise CampusWebError(result['error'],category='download')
                return result
            finally:
                with self.lock:self.pending.pop(identity,None)

    def mount(self, site, profile, rect, *, visible=True, detached=False, revision=None, lease_ms=None, viewport=None, fit_content=False):
        site=validate_context(site);profile=validate_profile(profile)
        if self.multi_context:
            child = self.for_site(site, profile, allow_tab=True)
            result = child.mount(site, profile, rect, visible=visible, detached=detached, revision=revision, lease_ms=lease_ms, viewport=viewport, fit_content=fit_content)
            if visible: self.activate(site, profile)
            return dict(result, context=site)
        if type(rect) is not dict or set(rect)!={'x','y','width','height'} or any(type(v) not in (int,float) or not 0 <= v <= 6000 for v in rect.values()):
            raise CampusWebError('网页面板位置无效。')
        if type(visible) is not bool or type(detached) is not bool:raise CampusWebError('网页面板显示参数无效。')
        if type(fit_content) is not bool:raise CampusWebError('网页面板缩放参数无效。')
        if viewport is not None and (type(viewport) is not dict or set(viewport)!={'width','height'} or any(type(v) not in (int,float) or not 1 <= v <= 6000 for v in viewport.values())):
            raise CampusWebError('网页窗口尺寸无效。')
        if rect['width'] == 0 or rect['height'] == 0 or viewport is not None and (rect['x'] >= viewport['width'] or rect['y'] >= viewport['height']):
            visible=False
        if revision is not None and (type(revision) is not int or not 0 <= revision <= 9007199254740991):raise CampusWebError('网页显示请求序号无效。')
        if lease_ms is not None and (type(lease_ms) is not int or not 250 <= lease_ms <= 60000):raise CampusWebError('网页面板续租时间无效。')
        with self.lock:
            if self.closed or not self.supported:raise CampusWebError('当前系统不支持内嵌校内网页。')
            if self.states.get(profile, {}).get('surface_mode') in {'window', 'hidden'}:
                return {'status': 'ignored', 'surface_mode': self.states[profile]['surface_mode']}
            process = self.processes.get(profile)
            if not visible and (process is None or process.poll() is not None
                    or self.states.get(profile, {}).get('phase') in {'failed', 'closed'}):return {'status':'hidden'}
            if visible and (self.states.get(profile, {}).get('phase') in {'failed', 'closed'}
                    or process is not None and process.poll() is not None):
                raise CampusWebError('应用内校园网页已关闭或加载失败，请重新打开官方页面。')
            if profile not in self.states:self.states[profile]={'phase':'opening','site':site,'host':''}
            self._send(profile,'mount',site,{'rect':rect,'visible':visible,'detached':detached,**({'revision':revision} if revision is not None else {}),**({'lease_ms':lease_ms} if lease_ms is not None else {}),**({'viewport':viewport} if viewport is not None else {}),**({'fit_content':True} if fit_content else {})})
        return {'status':'mounted' if visible else 'hidden'}

    def navigate(self, site, profile, action, url=None, *, wait=False):
        site=validate_context(site);profile=validate_profile(profile)
        if self.multi_context:
            if is_browser_tab(site):
                target = site
            else:
                target = address_target(url, site)[1] if action == 'url' else site
            result = self.for_site(target, profile, allow_tab=is_browser_tab(target)).navigate(target, profile, action, url, wait=wait)
            self.activate(target, profile)
            return dict(result, context=target)
        if action not in {'back','forward','reload','url'}:raise CampusWebError('不支持的网页导航。')
        payload={'action':action}
        if action == 'url':
            if is_browser_tab(site):
                url, _ = address_target(url, 'web')
            else:
                url, site = address_target(url, site)
            payload['url']=url
        elif url is not None:raise CampusWebError('该导航操作不接受网址。')
        # 模型导航串行等待原生加载回执；工具栏仍可异步响应。
        with self.profile_lease(profile):
            identity = uuid.uuid4().hex if wait else None
            ready = threading.Event(); response = {}
            try:
                with self.lock:
                    if self.closed or not self.supported:raise CampusWebError('当前系统不支持内嵌校内网页。')
                    state = self.states.get(profile, {})
                    if state.get('phase') == 'clearing':raise CampusWebError('正在清除网页登录数据，请稍后导航。')
                    if action != 'url' and profile not in self.processes:
                        return dict(status='no_history' if action != 'reload' else 'not_open', site=site, profile=profile, action=action)
                    self.states[profile] = dict(state, phase='opening', site=site)
                    if identity:
                        # _send可能首次启动进程，因此先发再登记；读取线程受同一锁保护。
                        self._send(profile,'navigate',site,dict(payload,request_id=identity))
                        self.pending[identity] = (self.processes[profile],ready,response)
                    else:self._send(profile,'navigate',site,payload)
                    self.page_open_processes[profile] = self.processes[profile]
                if not wait:return dict(status='dispatched',site=site,profile=profile,action=action)
                if not ready.wait(18):
                    with self.lock: actual = self.states.get(profile, {}).get('site',site)
                    return dict(status='loading',site=actual,profile=profile,action=action,instruction='导航尚未确认完成，读取当前页面等待就绪；不要操作旧引用。')
                result = response.get('result')
                if type(result) is not dict:raise CampusWebError('网页导航没有有效回执。')
                if result.get('error'):raise CampusWebError(result['error'],category=result.get('category','execution'))
                return dict(result,profile=profile,action=action)
            finally:
                if identity:
                    with self.lock:self.pending.pop(identity,None)

    def prepare_login(self, profile='default'):
        """清除结束后再开始新登录，避免请求落到正在退出的原生实例。"""
        profile = validate_profile(profile)
        if self.multi_context:
            with self.lock: children = tuple(child for (p,s), child in self.contexts.items() if p == profile)
            for child in children: child.prepare_login(profile)
            with self.lock: self.clearing_profiles.discard(profile)
            return
        with self.lock:
            process = self.processes.get(profile)
            clearing = self.states.get(profile, {}).get('phase') in {'clearing', 'cleared'}
        if clearing and process is not None:
            try:
                if process.poll() is None:
                    process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                raise CampusWebError('网页登录数据仍在清除，请稍后重新打开登录页面。', category='conflict', retryable=True) from None
            with self.lock:
                if self.processes.get(profile) is process and process.poll() is not None:
                    self.processes.pop(profile, None)
                    self.states[profile] = dict(phase='cleared', site=self.states.get(profile, {}).get('site', 'mail'), host='')

    def clear(self, profile='default', *, confirmed=False, clear_account_session=True):
        profile = validate_profile(profile)
        if confirmed is not True:
            raise CampusWebError('请先确认清除这个账户的网页登录数据。')
        if self.multi_context:
            with self.lock:
                if self.closed or not self.supported: raise CampusWebError('当前系统不支持应用内校园浏览器。')
                if profile in self.clearing_profiles: return dict(status='clearing', profile=profile)
                self.clearing_profiles.add(profile)
                children = tuple(child for (p,s),child in self.contexts.items() if p == profile)
            try:
                self._clear_account(profile)
                failures = []
                for child in children:
                    try: child.clear(profile, confirmed=True, clear_account_session=False)
                    except CampusWebError as error: failures.append(error)
                if failures: raise failures[0]
                if not children:
                    with self.lock: self.clearing_profiles.discard(profile)
                return dict(status='clearing' if children else 'cleared', profile=profile)
            except Exception:
                with self.lock: self.clearing_profiles.discard(profile)
                raise
        with self.lock:
            if self.closed or not self.supported:
                raise CampusWebError('当前系统不支持应用内校园浏览器。')
            if self.states.get(profile, {}).get('phase') == 'clearing':
                return dict(status='clearing', profile=profile)
            if clear_account_session: self._clear_account(profile)
            site = self.states.get(profile, {}).get('site', 'canvas')
            self.states[profile] = dict(phase='clearing', site=site, host='')
            if profile == 'default':
                self.canvas_connection = {'status': 'cancelled', 'site': 'canvas'}
                self.latest_canvas_probe = None
            self._send(profile, 'clear', site, {'clear_account_session':False} if not clear_account_session else None)
        return dict(status='clearing', profile=profile)

    def _clear_account(self, profile):
        if profile == 'default':
            from .campus_sso import CampusSSOService, CampusSSOError
            sso = CampusSSOService(self.root)
            try:
                sso.disconnect()
            except CampusSSOError:
                raise CampusWebError('校园会话清除未完成，原配置已保留。', category='local_store') from None
            finally:
                sso.close()
            from .jaccount import JAccountService, JAccountError
            oauth = JAccountService(self.root)
            try:
                oauth.disconnect()
            except JAccountError:
                raise CampusWebError('官方接口授权清除未完成，原配置已保留。', category='local_store') from None
            finally:
                oauth.client.close()
        from .campus_web_session import CampusSessionCache
        CampusSessionCache(self.root, profile).clear()
        if profile == 'default' and self.cloud_binding: self.cloud_binding.reset()
        if profile == 'default' and getattr(self, '_school_model_binding', None): self._school_model_binding.reset()
        if profile == 'default' and getattr(self, '_transcription_service', None): self._transcription_service.reset()

    def school_model_cookie_snapshot(self):
        """仅本机学校模型服务使用的固定Cookie域快照。"""
        from .school_model_protocol import COOKIE_DOMAINS, SchoolModelError
        if self.multi_context: return self.for_site('portal').school_model_cookie_snapshot()
        identity = uuid.uuid4().hex
        ready = threading.Event(); response = {}
        try:
            with self.lock:
                if self.closed or not self.supported:
                    raise SchoolModelError('自动获取需要本机应用内网页登录。')
                if self.states.get('default', {}).get('phase') == 'clearing':
                    raise SchoolModelError('正在清除登录数据，请稍后重新获取。', 'conflict')
                site = self.states.get('default', {}).get('site', 'portal')
                self._send('default', 'school_model_cookies', site, {'request_id': identity})
                self.private_cookie_requests[identity] = (self.processes['default'], ready, response)
            if not ready.wait(15):
                raise SchoolModelError('本机登录状态读取超时，请重新打开右侧官方页面。')
            rows = response.get('cookies')
            if not isinstance(rows, list):
                raise SchoolModelError('本机登录状态无效，请重新登录。', 'needs_login')
            return [r for r in rows if isinstance(r, dict) and r.get('domain', '').lstrip('.') in COOKIE_DOMAINS]
        finally:
            with self.lock: self.private_cookie_requests.pop(identity, None)

    def transcription_cookie_snapshot(self):
        from .sjtu_transcription import COOKIE_DOMAINS
        from .asr_service import ASRError
        if self.multi_context: return self.for_site('transcribe').transcription_cookie_snapshot()
        identity = uuid.uuid4().hex
        ready = threading.Event(); response = {}
        try:
            with self.lock:
                if self.closed or not self.supported:
                    raise ASRError('交大转录需要本机应用内登录。')
                if self.states.get('default', {}).get('phase') == 'clearing':
                    raise ASRError('正在清除登录数据，请稍后重新登录。')
                site = self.states.get('default', {}).get('site', 'transcribe')
                self._send('default', 'transcription_cookies', site, {'request_id': identity})
                self.private_cookie_requests[identity] = (self.processes['default'], ready, response)
            if not ready.wait(15):
                raise ASRError('交大转录登录读取超时，请在应用右侧重新登录。')
            rows = response.get('cookies')
            if not isinstance(rows, list):
                raise ASRError('交大转录登录状态无效。')
            return [r for r in rows if isinstance(r, dict) and r.get('domain', '').lstrip('.') in COOKIE_DOMAINS]
        finally:
            with self.lock:
                self.private_cookie_requests.pop(identity, None)

    @contextmanager
    def _rpc_guard(self, profile, bounded=False, cancel_check=None):
        lock = self.rpc_locks[profile]
        if not bounded:
            with lock: yield
            return
        deadline = time.monotonic() + 5
        while True:
            if cancel_check and cancel_check():
                raise CampusWebError('水源读取已取消。', category='cancelled')
            if time.monotonic() >= deadline:
                raise CampusWebError('水源正在读取其他请求，请稍后重试。', category='conflict', retryable=True)
            if lock.acquire(timeout=.1): break
        try: yield
        finally: lock.release()

    def rpc(self, site, profile, arguments, *, cancel_check=None):
        site = validate_site(site); profile = validate_profile(profile)
        if self.multi_context: return self.for_site(site, profile).rpc(site, profile, arguments, cancel_check=cancel_check)
        shuiyuan = (site == 'community' and arguments.get('operation') == 'shuiyuan_request' or
                    site == 'transcribe' and arguments.get('operation') == 'transcription_request' or
                    site in {'library_seat', 'library_space', 'meeting'} and arguments.get('operation') in {'facilities_request', 'facilities_booking_request', 'library_request'})
        with self._rpc_guard(profile, shuiyuan, cancel_check):
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                with self.lock:
                    state = self.states.get(profile, {})
                    loading = state.get('site') == site and state.get('phase') == 'opening'
                if cancel_check and cancel_check():
                    raise CampusWebError('水源读取已取消。', category='cancelled')
                if not loading: break
                time.sleep(.05)
            with self.lock:
                process = self.processes.get(profile)
                if self.closed or process is None or process.poll() is not None:
                    raise CampusWebError('请先打开此校内网页，并在官方页面完成登录。', category='unsupported' if not self.supported else 'not_open')
                state = self.states.get(profile, {})
                if state.get('site') != site or state.get('phase') not in {'loaded', 'authenticating'}:
                    raise CampusWebError('页面尚未就绪，请先打开指定平台并等待加载。', category='authentication' if state.get('phase') == 'needs_login' else 'not_ready')
                identity = uuid.uuid4().hex
                ready = threading.Event(); response = {}
                self.pending[identity] = (process, ready, response)
            try:
                with self.lock:
                    self._send(profile, 'automation', site, {'request_id':identity, 'arguments':arguments})
                if shuiyuan:
                    deadline = time.monotonic() + 25
                    while not ready.wait(.1):
                        if cancel_check and cancel_check():
                            raise CampusWebError('水源读取已取消。', category='cancelled')
                        if self.closed:
                            raise CampusWebError('水源读取已取消。', category='cancelled')
                        if time.monotonic() >= deadline:
                            raise CampusWebError('水源读取超时，请稍后重试。', category='timeout', retryable=True)
                elif not ready.wait(25):
                    raise CampusWebError('网页操作未在时限内确认，请回读页面；写操作不要自动重发。')
                result = response.get('result')
                if type(result) is not dict:
                    raise CampusWebError('网页操作没有有效结果。')
                if result.get('error'):
                    raise CampusWebError(result['error'], category=result.get('category', 'execution'), retryable=result.get('retryable') is True or result.get('category') == 'conflict')
                return result
            except CampusWebError as exc:
                if shuiyuan and exc.category in {'cancelled', 'timeout'}:
                    with self.lock:
                        if self.processes.get(profile) is process and process.poll() is None:
                            try: self._send(profile, 'automation_cancel', site, {'request_id': identity})
                            except CampusWebError: pass
                raise
            finally:
                with self.lock: self.pending.pop(identity, None)

    def close(self):
        if self.multi_context:
            with self.lock:
                self.closed = True; children = tuple(self.contexts.values())
            for child in children:
                child.cloud_binding = None
                try: child.close()
                except Exception:
                    import logging
                    logging.getLogger(__name__).warning('校园业务窗口关闭失败。')
            with self.lock: self.contexts.clear(); self.foreground.clear(); self.states.clear(); self.processes.clear()
        with self.lock:
            self.closed = True
            bindings = (self.cloud_binding, getattr(self, '_school_model_binding', None),
                        getattr(self, '_transcription_service', None))
            processes = tuple(self.processes.values())
        for binding in bindings:
            if binding is not None:
                try:
                    binding.close()
                except Exception:
                    import logging
                    logging.getLogger(__name__).warning('校园网页关联服务关闭失败。')
        for process in processes:
            try:
                process.stdin.close()
                process.wait(timeout=5)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill(); process.wait(timeout=2)

def main(argv=None):
    import argparse
    def cli_context(value):
        try:
            return validate_context(value)
        except CampusWebError as exc:
            raise argparse.ArgumentTypeError(str(exc)) from None
    parser = argparse.ArgumentParser(description='校内网页共享会话实验')
    parser.add_argument('--site', type=cli_context, default='drive')
    parser.add_argument('--profile', choices=tuple(PROFILES), default='default')
    parser.add_argument('--context', type=cli_context)
    parser.add_argument('--controlled', action='store_true')
    args = parser.parse_args(argv)
    if not available():
        return 2
    from sjtu_learning_assistant.database import APP_SUPPORT_DIR
    if sys.platform == 'win32':
        from sjtu_learning_assistant.campus_web_windows import run_browser
    else:
        from sjtu_learning_assistant.campus_web_macos import run_browser
    return run_browser(APP_SUPPORT_DIR, args.profile, args.site, controlled=args.controlled, context=args.context)

if __name__ == '__main__':
    raise SystemExit(main())
