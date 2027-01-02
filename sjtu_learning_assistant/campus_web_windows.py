"""隔离 WebView2 校园网页及用户新页面；不安装应用 JavaScript 桥接。"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote, urlsplit

from .campus_web import SITES, address_target, is_browser_tab, navigation_kind, site_label, store_identifier, validate_context, validate_profile, validate_site

CORE_STARTUP_SECONDS = 20.0
SESSION_STARTUP_SECONDS = 12.0


def _load_dotnet():
    # pywebview 已分发并加载 WebView2 的托管 DLL 与平台 loader。
    from webview.platforms import edgechromium
    import System.Windows.Forms as forms
    from System import Action, Uri
    from System.Drawing import Color, Point, Size
    return SimpleNamespace(forms=forms, Action=Action, Uri=Uri, Color=Color,
        Point=Point, Size=Size, WebView2=edgechromium.WebView2,
        CreationProperties=edgechromium.CoreWebView2CreationProperties)


def scaled_rect(rect, viewport, client_width, client_height):
    """用主网页实际客户区换算 CSS 坐标，避免再次乘系统 DPI。"""
    from .campus_web_layout import clipped_scaled_rect
    fitted = clipped_scaled_rect(rect, viewport, client_width, client_height)
    if fitted is None: return None
    x, y, width, height = fitted
    left, top = round(x), round(y)
    right, bottom = min(round(client_width), round(x + width)), min(round(client_height), round(y + height))
    if right <= left or bottom <= top: return None
    return left, top, right - left, bottom - top


def main_client_origin(parent, main, point):
    """主WebView客户区原点转换到覆盖层父控件；Location仅适合同父控件。"""
    if callable(getattr(parent, 'PointToClient', None)) and callable(getattr(main, 'PointToScreen', None)):
        origin = parent.PointToClient(main.PointToScreen(point(0, 0)))
        return origin.X, origin.Y
    if getattr(main, 'Parent', parent) is not parent:
        raise ValueError('主网页客户区的父坐标无法确认')
    return main.Location.X, main.Location.Y


class WindowsCampusBrowser:
    def __init__(self, support_root, profile, site, *, controlled=False, session_cache=None, context=None):
        site = validate_context(site)
        if context is not None and validate_context(context) != site:
            raise ValueError('业务上下文与初始平台不一致。')
        self.is_tab = is_browser_tab(site)
        self.context = context
        from .campus_web_session import CampusSessionCache
        from .campus_web_exports import CampusExports
        self.support_root = Path(support_root)
        self.profile = validate_profile(profile)
        self.site = site
        self.controlled = controlled
        self.session_cache = session_cache or CampusSessionCache(self.support_root, profile)
        self.exports = CampusExports()
        self.session_generation = 0
        self.session_epoch = self.session_cache.account_epoch() if callable(getattr(self.session_cache, 'account_epoch', None)) else 0
        self.known_ja_auth_cookie = None
        self.session_sync_pending = False
        self.campus_login_generation = 0
        try:
            from .campus_sso import CampusSSOService
            sso = CampusSSOService(self.support_root)
            try: self.campus_login_generation = sso.generation()
            finally: sso.close()
        except Exception:
            pass
        self.host_parent = self.host_container = self.web = self.core = None
        self.event_stream = None
        self.on_host_shutdown = None
        self.phase = 'opening'
        self.auth = 'unknown'
        self.quality = {}
        self.placement = 'hidden'
        self.surface_mode = 'embedded'
        self.surface_window = None
        self._embedded_bounds = None
        self._popups = []
        self.stopping = self.clearing = self.session_ready = False
        self.session_pending = []
        self.mount_lease_token = 0
        self.navigation_generation = 0
        self.pending_navigation = None
        self.canvas_connection = None
        self.canvas_private_navigation = False
        self.canvas_probe_stage = 'none'
        self.latest_canvas_probe = None
        self.rpc_busy = False
        self.sso_attempts = {}
        self._timers = set()
        self._downloads = {}
        self._cdp_context = None
        self.automation_source = Path(__file__).with_name('campus_web_dom.js').read_text(encoding='utf-8')

    def _ui(self, callback):
        parent = self.host_parent
        if parent is None or parent.IsDisposed: return
        if parent.InvokeRequired: parent.BeginInvoke(self.net.Action(callback))
        else: callback()

    def schedule(self, delay, callback):
        def fired():
            self._timers.discard(timer)
            if not self.stopping: self._ui(callback)
        timer = threading.Timer(delay, fired)
        timer.daemon = True
        self._timers.add(timer)
        timer.start()

    def _continue(self, task, completed):
        def done():
            try:
                result, error = task.GetAwaiter().GetResult(), None
            except Exception:
                result, error = None, RuntimeError('原生网页请求未完成')
            self._ui(lambda: completed(result, error))
        if task.IsCompleted: done()
        else: task.GetAwaiter().OnCompleted(self.net.Action(done))

    def create_window(self, *, show=False, **_):
        if self.web is not None: return self.web
        if self.host_parent is None: raise RuntimeError('校园网页需要主窗口宿主')
        context = getattr(self, 'context', None)
        storage_context = 'web' if getattr(self, 'is_tab', False) else context
        identity = store_identifier(self.support_root, self.profile, context=storage_context)
        from .campus_web_storage_epoch import NativeStorageEpoch
        self.storage_epoch = NativeStorageEpoch(self.support_root, identity, self.session_cache)
        from .windows_browser_storage import prepare_browser_storage
        storage = prepare_browser_storage(self.support_root, purpose='campus', profile=self.profile, context=storage_context,
            preferred=self.support_root / 'campus-webview2' / identity)
        self.net = _load_dotnet()
        panel = self.net.forms.Panel()
        panel.Visible = False
        panel.AutoScroll = True
        panel.Size = self.net.Size(1040, 720)
        web = self.net.WebView2()
        properties = self.net.CreationProperties()
        properties.UserDataFolder = str(storage.path)
        # 独立目录已经隔离账户；正常运行保留 WebView2 原生存储。
        properties.IsInPrivateModeEnabled = False
        properties.AdditionalBrowserArguments = '--disable-features=ElasticOverscroll'
        web.CreationProperties = properties
        web.DefaultBackgroundColor = self.net.Color.White
        web.Location = self.net.Point(0, 0)
        web.Size = self.net.Size(1040, 720)
        panel.Controls.Add(web)
        self.host_parent.Controls.Add(panel)
        self.host_container, self.web = panel, web
        web.CoreWebView2InitializationCompleted += self._initialized
        web.NavigationStarting += self._navigation_starting
        web.NavigationCompleted += self._navigation_completed
        self._startup_stage = 'core'
        generation = self.session_generation
        self._core_initialization_started = time.monotonic()
        self.schedule(CORE_STARTUP_SECONDS, lambda: self._startup_timeout('core', generation))
        self._core_initialization_task = web.EnsureCoreWebView2Async(None)
        return web

    def _startup_timeout(self, stage=None, generation=None):
        if self.stopping or self.clearing: return
        if generation is not None and generation != self.session_generation: return
        if stage is not None and stage != getattr(self, '_startup_stage', stage): return
        if not self.session_ready and not self.stopping: self._fail_startup()

    def _fail_startup(self):
        if self.stopping or self.clearing: return
        pending, self.session_pending = self.session_pending, []
        for value in pending: self._command_failure(value)
        self.emit('failed')
        self.shutdown(failed=True)

    def _command_failure(self, value):
        identity, command = value.get('request_id'), value.get('command')
        if identity and self.pending_navigation == identity: self.pending_navigation = None
        if command == 'canvas_connect':
            self._write({'type': 'canvas_connection', 'request_id': identity,
                'result': {'status': 'invalid_response', 'site': 'canvas'}})
        elif command in {'school_model_cookies', 'transcription_cookies'}:
            self._write({'type': command, 'request_id': identity, 'cookies': []})
        else:
            self._reply(identity, {'error': '应用内网页请求未完成，请重新打开。', 'category': 'execution'})

    def _initialized(self, sender, args):
        if self.stopping or self.clearing: return
        if not args.IsSuccess:
            self._fail_startup()
            return
        try:
            self.core = self.web.CoreWebView2
            settings = self.core.Settings
            settings.IsWebMessageEnabled = False
            settings.AreHostObjectsAllowed = False
            settings.AreDevToolsEnabled = False
            settings.IsStatusBarEnabled = False
            settings.AreDefaultContextMenusEnabled = True
            self.core.NewWindowRequested += self._new_window
            self.core.SourceChanged += self._source_changed
            self.core.DownloadStarting += self._download_starting
            self._startup_stage = 'session'
            self._session_restore_started = time.monotonic()
            generation = self.session_generation
            self.schedule(SESSION_STARTUP_SECONDS, lambda: self._startup_timeout('session', generation))
            self._restore_session()
        except Exception:
            self._fail_startup()

    def _write(self, value):
        if self.event_stream is not None:
            print(json.dumps(value, ensure_ascii=False), file=self.event_stream, flush=True)

    def _reply(self, identity, result):
        if identity: self._write({'request_id': identity, 'result': result})

    def current_url(self):
        try: return str(self.web.Source) if self.web is not None and self.web.Source is not None else ''
        except Exception: return ''

    def emit(self, phase):
        if self.clearing and phase not in {'clearing', 'cleared', 'failed'}: return
        address = self.current_url()
        kind = navigation_kind(address)
        parts = urlsplit(address) if kind in {'campus', 'external'} else None
        host = parts.hostname if parts else ''
        if phase == 'loaded' and host == 'jaccount.sjtu.edu.cn': phase = 'authenticating'
        if phase == 'loaded' and parts and not self.canvas_private_navigation and getattr(self, 'context', None) is None:
            _, self.site = address_target(address, self.site)
        self.phase = phase
        if phase in {'opening', 'failed', 'blocked'}: self.auth, self.quality = 'unknown', {}
        if phase == 'authenticating': self.auth = 'needs_login'
        from .canvas_web_auth import safe_canvas_address
        safe = safe_canvas_address(address, private=self.canvas_private_navigation) if host else ''
        navigation = {'can_go_back': bool(self.core and self.core.CanGoBack),
                      'can_go_forward': bool(self.core and self.core.CanGoForward)}
        from .campus_web_session import sanitize_meeting_probe
        page_title = ' '.join(str(getattr(self.core, 'DocumentTitle', '') or '').split())[:120] if self.core is not None else ''
        form = getattr(self, 'surface_window', None)
        if form is not None and not form.IsDisposed and getattr(self, 'is_tab', False):
            fallback_title = SITES[self.site][0] if self.site in SITES else '内置浏览器'
            form.Text = page_title or host or fallback_title
        self._write(dict(phase=phase, site=self.site, host=host or '', url=safe,
            display_url=safe, auth=self.auth, quality=self.quality,
            session=dict(self.session_cache.status(), sso_attempts=sum(self.sso_attempts.values())),
            placement=self.placement, surface_mode=getattr(self, 'surface_mode', 'embedded'), navigation=navigation,
            visibility='visible' if self.placement in {'embedded', 'detached'} else 'hidden',
            **({'title': page_title} if page_title else {}),
            **({'meeting_probe': sanitize_meeting_probe(getattr(self, 'meeting_probe', None))} if self.site == 'meeting' else {})))
        if phase in {'loaded', 'authenticating', 'failed', 'blocked'} and self.pending_navigation:
            identity, self.pending_navigation = self.pending_navigation, None
            self._reply(identity, {'status': 'ready' if phase == 'loaded' else
                'needs_login' if phase == 'authenticating' else phase,
                'site': self.site, 'url': safe, 'navigation': navigation})

    def _navigation_starting(self, sender, args):
        if self.stopping or self.clearing:
            args.Cancel = True
            return
        target = str(args.Uri)
        pending_download = getattr(self, '_pending_download_url', None)
        if pending_download in self._downloads:
            from .mcp_setup_docs import public_doc_url, public_address
            try:
                public_doc_url(target)
                public_address(urlsplit(target).hostname)
            except Exception:
                args.Cancel = True
                self._finish_download(pending_download, '下载重定向地址无效。')
                self.emit('blocked')
                return
        if navigation_kind(target) not in {'campus', 'external', 'blank'}:
            args.Cancel = True
            self.emit('blocked')
            return
        self.navigation_generation += 1
        self._navigation_id = getattr(args, 'NavigationId', None)
        self._cdp_context = None
        self.emit('opening')

    def _navigation_completed(self, sender, args):
        if self.stopping or self.clearing: return
        navigation_id = getattr(args, 'NavigationId', None)
        if navigation_id is not None and navigation_id != getattr(self, '_navigation_id', navigation_id): return
        self.emit('loaded' if args.IsSuccess else 'failed')
        if args.IsSuccess:
            self.guided_prepared_url = None
            self.library_auth_probe_url = None
            self.prepare_guided_page()
            self.checkpoint_session()
            self.schedule(.25, self.resume_sso)
            self.schedule(.4, self.probe_status)

    def _source_changed(self, sender, args):
        if self.stopping or self.clearing: return
        # SPA 历史跳转不总触发 NavigationCompleted。
        if not bool(args.IsNewDocument): self.emit('loaded')

    def _new_window(self, sender, args):
        args.Handled = True
        if self.stopping or self.clearing: return
        target = str(args.Uri)
        kind = navigation_kind(target)
        features = getattr(args, 'WindowFeatures', None)
        if (getattr(self, 'is_tab', False)
                and getattr(self, 'surface_mode', 'embedded') == 'embedded'
                and bool(getattr(args, 'IsUserInitiated', False))
                and kind in {'campus', 'external'}
                and not bool(getattr(features, 'HasSize', False))):
            self._write({'type': 'new_tab_request', 'url': target, 'source_site': self.site})
            return
        # WebView2保留window.open的opener关系；不把临时表单覆盖到主页面。
        if (not bool(getattr(args, 'IsUserInitiated', False))
                or kind not in {'campus', 'external', 'blank'}
                or len(getattr(self, '_popups', ())) >= 3):
            return
        record = None
        try: deferral = args.GetDeferral()
        except Exception: return
        try:
            form = self.net.forms.Form()
            form.Text = '校内网页 · 新页面'
            form.ClientSize = self.net.Size(1060, 720)
            child = self.net.WebView2()
            child.CreationProperties = self.web.CreationProperties
            child.DefaultBackgroundColor = self.net.Color.White
            child.Dock = self.net.forms.DockStyle.Fill
            form.Controls.Add(child)
            record = dict(form=form, web=child, core=None, args=args, deferral=deferral,
                completed=False, ready=False, generation=self.session_generation)
            if not hasattr(self, '_popups'): self._popups = []
            self._popups.append(record)

            def close_requested(*_): form.Close()
            def closed(*_): self._dispose_popup(record, dispose_form=False)
            def navigation_starting(_, event):
                if (self.stopping or self.clearing or record not in self._popups
                        or navigation_kind(str(event.Uri)) not in {'campus', 'external', 'blank'}):
                    event.Cancel = True
            def initialized(_, event):
                if (not event.IsSuccess or self.stopping or self.clearing
                        or record not in self._popups
                        or record['generation'] != self.session_generation):
                    self._dispose_popup(record)
                    return
                try:
                    core = child.CoreWebView2
                    settings = core.Settings
                    settings.IsWebMessageEnabled = False
                    settings.AreHostObjectsAllowed = False
                    settings.AreDevToolsEnabled = False
                    settings.IsStatusBarEnabled = False
                    settings.AreDefaultContextMenusEnabled = True
                    record['core'] = core
                    core.NewWindowRequested += self._new_window
                    core.WindowCloseRequested += close_requested
                    child.NavigationStarting += navigation_starting
                    args.NewWindow = core
                    record['ready'] = True
                    self._complete_popup_request(record)
                    owner = getattr(self, 'surface_window', None)
                    if owner is None or owner.IsDisposed or not owner.Visible: owner = self.host_parent
                    form.Show(owner)
                except Exception:
                    self._dispose_popup(record)
            record.update(initialized=initialized, closed=closed,
                navigation_starting=navigation_starting, close_requested=close_requested)
            form.FormClosed += closed
            child.CoreWebView2InitializationCompleted += initialized
            # 相同Environment与CreationProperties保留同profile和账户session。
            child.EnsureCoreWebView2Async((sender or self.core).Environment)
            self.schedule(15, lambda: self._dispose_popup(record) if not record['ready'] else None)
        except Exception:
            if record is not None: self._dispose_popup(record)
            else: deferral.Complete()

    def _complete_popup_request(self, record):
        if record['completed']: return
        record['completed'] = True
        try: record['deferral'].Complete()
        finally: record['args'] = None

    def _dispose_popup(self, record, *, dispose_form=True):
        if record not in getattr(self, '_popups', ()): return
        self._popups.remove(record)
        try: self._complete_popup_request(record)
        except Exception: pass
        try:
            record['web'].CoreWebView2InitializationCompleted -= record['initialized']
            record['web'].NavigationStarting -= record['navigation_starting']
            record['form'].FormClosed -= record['closed']
            if record['core'] is not None:
                record['core'].NewWindowRequested -= self._new_window
                record['core'].WindowCloseRequested -= record['close_requested']
        except Exception: pass
        try: record['web'].Dispose()
        except Exception: pass
        if dispose_form:
            try: record['form'].Dispose()
            except Exception: pass

    def _resize_surface_window(self, *_):
        form = getattr(self, 'surface_window', None)
        if form is None or form.IsDisposed or getattr(self, 'surface_mode', 'embedded') != 'window': return
        client = form.ClientSize
        self.fit_width, self.fit_height = int(client.Width), int(client.Height)
        if self.fit_width > 0 and self.fit_height > 0: self.apply_page_fit()

    def _close_surface_window(self, _, args):
        if self.stopping: return
        reason = getattr(args, 'CloseReason', None)
        user_closing = getattr(getattr(self.net.forms, 'CloseReason', None), 'UserClosing', None)
        if reason is not None and user_closing is not None and reason != user_closing: return
        # 保留Form、原始WebView2和草稿；用户再次打开时恢复同一实例。
        args.Cancel = True
        self.hide_primary()
        self.emit(self.phase)

    def present_surface(self, mode):
        if mode not in {'window', 'embedded', 'hidden'}:
            raise ValueError('网页展示方式无效')
        if self.stopping or self.clearing: return
        self.mount_lease_token += 1
        panel = self.host_container
        if panel is None or self.host_parent is None: return
        if mode == 'hidden':
            self.surface_mode = mode
            self.hide_primary()
        elif mode == 'window':
            form = getattr(self, 'surface_window', None)
            if form is None or form.IsDisposed:
                form = self.net.forms.Form()
                form.Text = '校内网页'
                form.ClientSize = self.net.Size(1060, 720)
                form.Resize += self._resize_surface_window
                form.FormClosing += self._close_surface_window
                self.surface_window = form
            self.surface_mode = mode
            form.Controls.Add(panel)
            panel.Dock = self.net.forms.DockStyle.Fill
            self._resize_surface_window()
            panel.Visible = True
            self.placement = 'detached'
            if not form.Visible: form.Show(self.host_parent)
            form.Activate()
        else:
            self.surface_mode = mode
            form = getattr(self, 'surface_window', None)
            if form is not None and not form.IsDisposed: form.Hide()
            self.host_parent.Controls.Add(panel)
            panel.Dock = getattr(self.net.forms.DockStyle, 'None')
            self.placement = 'hidden'
            panel.Visible = False
            bounds = getattr(self, '_embedded_bounds', None)
            if bounds is not None:
                self.mount(**bounds)
                return
        self.emit(self.phase)

    def mount(self, rect, visible, detached=False, lease_ms=None, viewport=None, fit_content=False):
        if self.stopping: return
        # 显式独立/隐藏状态只有present可改变；迟到挂载和清理不能抢回表单。
        if getattr(self, 'surface_mode', 'embedded') != 'embedded': return
        self.mount_lease_token += 1
        token = self.mount_lease_token
        panel = self.host_container
        if not visible or self.host_parent is None:
            self.hide_primary()
        else:
            # 使用主网页实际客户区，兼容 Form 自动 DPI 缩放和页面缩放。
            main = getattr(self.host_parent, 'webview', None)
            if main is None: main = getattr(getattr(self.host_parent, 'browser', None), 'webview', None)
            try:
                client = main.ClientSize if main is not None else self.host_parent.ClientSize
                fitted = scaled_rect(rect, viewport, client.Width, client.Height)
            except Exception:
                fitted = None
            if fitted is None:
                self.hide_primary(); self.emit(self.phase); return
            x, y, width, height = fitted
            if main is not None:
                try:
                    origin_x, origin_y = main_client_origin(self.host_parent, main, self.net.Point)
                    parent_client = self.host_parent.ClientSize
                    fitted = scaled_rect(dict(x=x+origin_x, y=y+origin_y, width=width, height=height),
                        None, parent_client.Width, parent_client.Height)
                except Exception:
                    fitted = None
                if fitted is None:
                    self.hide_primary(); self.emit(self.phase); return
                x, y, width, height = fitted
            panel.Location = self.net.Point(x, y)
            panel.Size = self.net.Size(width, height)
            self._embedded_bounds = dict(rect=dict(rect), visible=True, viewport=dict(viewport) if viewport else None,
                fit_content=fit_content)
            self.fit_content = fit_content
            self.fit_width, self.fit_height = width, height
            self.apply_page_fit()
            panel.Visible = True
            panel.BringToFront()
            self.placement = 'embedded'
            if fit_content: self.prepare_guided_page()
            if lease_ms is not None: self.schedule(lease_ms / 1000, lambda: self.expire_mount_lease(token))
        self.emit(self.phase)

    def apply_page_fit(self):
        from .campus_web_layout import fit_page_surface
        width, height = self.fit_width, self.fit_height
        if getattr(self, 'surface_mode', 'embedded') == 'window':
            self.web.Size = self.net.Size(width, height)
            self.host_container.AutoScroll = False
            self.web.ZoomFactor = 1.0
            return
        if self.fit_content:
            zoom, surface, overflow = fit_page_surface(width, getattr(self, 'fit_reference_width', 1060))
        else: zoom, surface, overflow = 1.0, max(1060, width), True
        self.web.Size = self.net.Size(round(surface), height)
        self.host_container.AutoScroll = overflow
        self.web.ZoomFactor = zoom

    def prepare_guided_page(self):
        if not getattr(self, 'fit_content', False) or self.core is None or self.phase not in {'loaded', 'authenticating'}:
            return
        location = self.current_url()
        if not location or getattr(self, 'guided_prepared_url', None) == location: return
        self.guided_prepared_url = location
        self.fit_reference_width = 1060
        self.apply_page_fit()
        def measured(value, error):
            if self.stopping or self.clearing or error is not None or self.current_url() != location or not getattr(self, 'fit_content', False): return
            if self.placement != 'embedded': return
            try: reference = max(1060, float(value))
            except (TypeError, ValueError): return
            if not 1060 <= reference <= 10000: return
            self.fit_reference_width = reference
            self.apply_page_fit()
        from .campus_web_layout import OFFICIAL_PAGE_WIDTH_SCRIPT
        self.evaluate_fixed(OFFICIAL_PAGE_WIDTH_SCRIPT, {}, measured)

    def hide_primary(self):
        if self.host_container is not None: self.host_container.Visible = False
        form = getattr(self, 'surface_window', None)
        if form is not None and not form.IsDisposed: form.Hide()
        self.placement = 'hidden'

    def expire_mount_lease(self, token):
        if token == self.mount_lease_token and not self.stopping and self.placement == 'embedded':
            self.hide_primary()
            self.emit(self.phase)

    @staticmethod
    def cookie_rows(cookies):
        from .campus_web_session import campus_domain
        rows = []
        for cookie in cookies:
            if not campus_domain(str(cookie.Domain)): continue
            expires = None
            if not cookie.IsSession:
                # System.DateTime.ToUniversalTime().Ticks -> Unix seconds。
                expires = (int(cookie.Expires.ToUniversalTime().Ticks) - 621355968000000000) / 10000000
            rows.append(dict(name=str(cookie.Name), domain=str(cookie.Domain), path=str(cookie.Path),
                value=str(cookie.Value), secure=bool(cookie.IsSecure),
                http_only=bool(cookie.IsHttpOnly), expires=expires))
        return rows

    def _get_cookies(self, completed):
        if self.core is None:
            completed(None, RuntimeError('网页尚未就绪'))
            return
        # 空 URI 获取此独立 profile 的全部 Cookie，随后限定域。
        try: task = self.core.CookieManager.GetCookiesAsync('')
        except Exception:
            completed(None, RuntimeError('本机网页登录状态读取未完成'))
            return
        self._continue(task, completed)

    def live_cookie_rows(self, timeout=2.0):
        """仅后端使用；不导航、不把 Cookie 放进状态或模型结果。"""
        if self.stopping or self.clearing: return None
        generation = self.session_generation
        ready, result = threading.Event(), {}
        def received(cookies, error):
            try:
                if error is None and not self.stopping and not self.clearing and generation == self.session_generation:
                    result['rows'] = self.cookie_rows(cookies)
            except Exception: pass
            finally: ready.set()
        self._ui(lambda: self._get_cookies(received))
        if not self.host_parent.InvokeRequired:
            deadline = time.monotonic() + timeout
            while not ready.is_set() and time.monotonic() < deadline:
                self.net.forms.Application.DoEvents()
                ready.wait(.01)
        else: ready.wait(timeout)
        if not ready.is_set() or 'rows' not in result: raise RuntimeError('本机网页登录状态读取未完成')
        return result['rows']

    def _restore_session(self):
        generation = self.session_generation
        def work():
            guard=getattr(self,'storage_epoch',None)
            try:
                epoch=guard.account_epoch() if guard else 0
                reset_store=guard.needs_reset(epoch) if guard else False
                rows = self.session_cache.load()
            except Exception:
                self._ui(self._fail_startup)
                return
            from .campus_web_session import default_sso_blocked, is_sso_cookie_row, saved_sso_rows, merge_saved_sso_rows
            if self.profile == 'default':
                if default_sso_blocked(self.support_root, self.campus_login_generation):
                    rows = [r for r in rows if not is_sso_cookie_row(r)]
                    saved = []
                else:
                    saved = saved_sso_rows(self.support_root, self.profile, self.campus_login_generation)
            else:
                saved = self.session_cache.sso_rows() if callable(getattr(self.session_cache, 'sso_rows', None)) else []
            def apply():
                if self.stopping or self.clearing or generation != self.session_generation: return
                def existing(cookies, error):
                    if error is not None: self._fail_startup(); return
                    if self.stopping or self.clearing or generation != self.session_generation: return
                    if guard and not guard.stable(epoch):self._fail_startup();return
                    restore,replace=merge_saved_sso_rows(rows,self.cookie_rows(cookies),saved)
                    if replace:self.session_cache.invalidate_pending()
                    replace=replace or reset_store
                    if replace:
                        def cleared(_,error):
                            if error is not None:self._fail_startup();return
                            inject(restore,[])
                        try:
                            self.core.CookieManager.DeleteAllCookies()
                            self._continue(self.core.Profile.ClearBrowsingDataAsync(),cleared)
                        except Exception:self._fail_startup()
                    else:inject(restore,cookies)
                def inject(rows,cookies):
                    if self.stopping or self.clearing or generation!=self.session_generation:return
                    if guard and not guard.stable(epoch):self._fail_startup();return
                    if saved and saved_sso_rows(self.support_root,self.profile,self.campus_login_generation)!=saved:
                        self._fail_startup();return
                    try:
                        present = {(str(c.Domain).lstrip('.'), str(c.Path), str(c.Name)) for c in cookies}
                        manager = self.core.CookieManager
                        for row in rows:
                            if (row['domain'].lstrip('.'), row['path'], row['name']) in present: continue
                            c = manager.CreateCookie(row['name'], row['value'], row['domain'], row['path'])
                            c.IsSecure, c.IsHttpOnly = row['secure'], row['http_only']
                            if row.get('expires') is not None:
                                from System import DateTime, DateTimeKind
                                c.Expires = DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc).AddSeconds(row['expires'])
                            manager.AddOrUpdateCookie(c)
                    except Exception:
                        self._fail_startup()
                        return
                    if guard:
                        try:restored=guard.restored(epoch)
                        except (OSError,ValueError):restored=False
                        if not restored:self._fail_startup();return
                    from .campus_web_session import ja_auth_cookie_value
                    self.session_epoch = epoch
                    self.known_ja_auth_cookie = ja_auth_cookie_value(rows) or ja_auth_cookie_value(self.cookie_rows(cookies))
                    self._startup_stage = 'ready'
                    self.session_ready = True
                    pending, self.session_pending = self.session_pending, []
                    for value in pending:
                        try: self.handle(value)
                        except Exception: self._command_failure(value)
                    self.schedule(3, self._periodic_checkpoint)
                self._get_cookies(existing)
            self._ui(apply)
        threading.Thread(target=work, name='campus-webview2-session', daemon=True).start()

    def _periodic_checkpoint(self):
        if self.stopping or self.clearing: return
        self.checkpoint_session()
        self.schedule(3, self._periodic_checkpoint)

    def checkpoint_session(self, completion=None):
        if self.clearing: return
        generation = self.session_generation
        cache_generation = self.session_cache.generation
        login_generation = self.campus_login_generation
        expected_epoch = getattr(self, 'session_epoch', None)
        previous_ja = getattr(self, 'known_ja_auth_cookie', None)
        def received(cookies, error):
            if error is not None or self.clearing or generation != self.session_generation:
                if completion: completion()
                return
            rows = self.cookie_rows(cookies)
            def work():
                from .campus_web_session import ja_auth_cookie_value, shared_sso_rows
                try:
                    if expected_epoch is not None and callable(getattr(self.session_cache, 'account_epoch', None)):
                        if self.session_cache.account_epoch() != expected_epoch:
                            if completion: self._ui(completion)
                            return
                except Exception:
                    pass
                if self.campus_login_generation != login_generation or self.clearing or self.stopping:
                    if completion: self._ui(completion)
                    return
                live_ja = ja_auth_cookie_value(rows)
                shared = shared_sso_rows(self.support_root, self.profile, login_generation, cache=self.session_cache)
                shared_ja = ja_auth_cookie_value(shared)
                stale_sso = bool(shared_ja and live_ja != shared_ja and live_ja == previous_ja)
                fresh_sso = bool(live_ja and live_ja != previous_ja and not stale_sso)
                if stale_sso:
                    self.session_cache.save(rows, generation=cache_generation, preserve_existing_sso=True)
                else:
                    self.session_cache.save(rows, generation=cache_generation)
                    if (self.profile == 'default' and not self.clearing
                            and generation == self.session_generation
                            and self.campus_login_generation == login_generation):
                        try:
                            from .campus_sso import CampusSSOService
                            sso = CampusSSOService(self.support_root)
                            try: sso.capture(rows, generation=login_generation, allow_reenable=fresh_sso)
                            finally: sso.close()
                        except Exception: pass
                def after():
                    if not stale_sso and live_ja and not self.stopping and not self.clearing and self.campus_login_generation == login_generation:
                        self.known_ja_auth_cookie = live_ja
                    if fresh_sso and self.controlled and not self.stopping and not self.clearing:
                        self._write({'type': 'session_updated', 'site': self.site})
                    elif stale_sso and not self.stopping and not self.clearing:
                        self.sync_shared_session()
                    if completion: completion()
                self._ui(after)
            threading.Thread(target=work, name='campus-webview2-checkpoint', daemon=True).start()
            if self.profile == 'default':
                for row in rows:
                    if row['domain'].lstrip('.') == 'pan.sjtu.edu.cn' and row['name'] == 'USER_TOKEN':
                        self._write({'type': 'cloud_token', 'credential': unquote(row['value'])})
        self._get_cookies(received)

    def sync_shared_session(self):
        if self.stopping or self.clearing or getattr(self, 'session_sync_pending', False):
            return
        if not self.session_ready or self.core is None:
            return
        self.session_sync_pending = True
        generation = self.session_generation
        login_generation = self.campus_login_generation
        profile = self.profile
        def read():
            from .campus_web_session import shared_sso_rows
            try:
                rows = shared_sso_rows(self.support_root, profile, login_generation, cache=self.session_cache)
            except Exception:
                rows = []
            self._ui(lambda: apply(rows))
        def apply(rows):
            try:
                if (self.stopping or self.clearing or self.session_generation != generation
                        or self.campus_login_generation != login_generation or not rows or self.core is None):
                    return
                from .campus_web_session import ja_auth_cookie_value
                fresh_ja = ja_auth_cookie_value(rows)
                if not fresh_ja or fresh_ja == getattr(self, 'known_ja_auth_cookie', None):
                    return
                manager = self.core.CookieManager
                for row in rows:
                    c = manager.CreateCookie(row['name'], row['value'], row['domain'], row['path'])
                    c.IsSecure, c.IsHttpOnly = row['secure'], row['http_only']
                    manager.AddOrUpdateCookie(c)
                self.known_ja_auth_cookie = fresh_ja
                self._after_shared_session_sync()
            finally:
                self.session_sync_pending = False
        threading.Thread(target=read, name='campus-webview2-sync', daemon=True).start()

    def _after_shared_session_sync(self):
        if self.stopping or self.clearing or self.core is None or self.rpc_busy or self.canvas_private_navigation:
            return
        parts = urlsplit(self.current_url())
        host = parts.hostname or ''
        if self.site in {'library_seat', 'library_space', 'meeting'}:
            if host == 'jaccount.sjtu.edu.cn':
                self.sso_attempts.pop(self.site, None)
                self.library_auth_probe_url = None
                self.core.Navigate(SITES[self.site][1])
            elif self.auth == 'needs_login' and host == urlsplit(SITES[self.site][1]).hostname:
                self.sso_attempts.pop(self.site, None)
                self.library_auth_probe_url = None
                self.resume_sso(allow_login=True)
        elif (self.site == 'canvas' or getattr(self, 'is_tab', False)) and host == 'oc.sjtu.edu.cn' and parts.path in {'/login', '/login/canvas'}:
            self.sso_attempts.pop('canvas', None)
            self.resume_sso()
        elif self.site == 'questionnaire' and host == 'wj.sjtu.edu.cn' and parts.path == '/user/login':
            self.sso_attempts.pop('questionnaire', None)
            self.resume_sso()
        elif getattr(self, 'is_tab', False) and host == 'jaccount.sjtu.edu.cn':
            self.sso_attempts.pop('canvas', None)
            self.core.Reload()
        elif (self.phase == 'authenticating' or self.auth == 'needs_login') and host == 'jaccount.sjtu.edu.cn' and self.site in SITES:
            self.sso_attempts.pop(self.site, None)
            self.core.Navigate(SITES[self.site][1])

    def sync_login_generation(self, generation, *, clear_sso_cookies=False):
        if self.stopping or self.clearing or type(generation) is not int or generation < 0:
            return
        changed = generation != self.campus_login_generation
        self.campus_login_generation = generation
        if not changed and not clear_sso_cookies:
            return
        self.known_ja_auth_cookie = None
        self.sso_attempts.clear()
        if clear_sso_cookies and callable(getattr(self.session_cache, 'invalidate_pending', None)):
            self.session_cache.invalidate_pending()
        if clear_sso_cookies and self.core is not None:
            try:
                manager = self.core.CookieManager
                for name in ('JAAuthCookie', 'JATrustCookie'):
                    manager.DeleteCookiesWithDomainAndPath(name, 'jaccount.sjtu.edu.cn', '/')
            except Exception:
                pass

    def clear(self, *, clear_account_session=True):
        if self.clearing or self.stopping: return
        try: self.cancel_canvas_connection()
        except Exception: pass
        self.clearing = True
        for popup in tuple(getattr(self, '_popups', ())): self._dispose_popup(popup)
        self.session_generation += 1
        generation = self.session_generation
        self.navigation_generation += 1
        self._cdp_context = None
        self.emit('clearing')
        self.hide_primary()
        def done(_, error):
            if self.stopping or generation != self.session_generation: return
            if error is not None:
                self.emit('failed')
                self.shutdown(failed=True)
                return
            self.emit('cleared')
            self.shutdown()
        # Cookie 之外也清除站点 localStorage、IndexedDB 和缓存。
        try:
            if clear_account_session:self.session_cache.clear()
            self.core.Stop()
            self.core.CookieManager.DeleteAllCookies()
            self._continue(self.core.Profile.ClearBrowsingDataAsync(), done)
            self.schedule(12, lambda: done(None, RuntimeError('网页登录数据清除超时')))
        except Exception: done(None, RuntimeError('网页登录数据清除未完成'))

    def _cdp(self, method, parameters, completed):
        try:
            task = self.core.CallDevToolsProtocolMethodAsync(method, json.dumps(parameters, ensure_ascii=True))
        except Exception:
            completed(None, RuntimeError('隔离网页执行暂不可用'))
            return
        def received(raw, error):
            if error is not None: completed(None, error); return
            try:
                value = json.loads(str(raw))
                if type(value) is not dict: raise ValueError()
            except (TypeError, ValueError): completed(None, RuntimeError('网页执行返回格式无效')); return
            completed(value, None)
        self._continue(task, received)

    def evaluate_fixed(self, source, arguments, completed, *, async_body=False):
        """固定后端脚本在 CDP isolated world 执行；不接收模型脚本。"""
        generation, navigation, address = self.session_generation, self.navigation_generation, self.current_url()
        def current():
            return (not self.stopping and not self.clearing and generation == self.session_generation
                and navigation == self.navigation_generation and address == self.current_url())
        def execute(context):
            if not current(): completed(None, RuntimeError('网页已变化')); return
            expression = ('(async function(request){' + source + '\n})(' + json.dumps(arguments, ensure_ascii=True) + ')'
                if async_body else source)
            def evaluated(value, error):
                if not current(): completed(None, RuntimeError('网页已变化')); return
                if error is not None or value.get('exceptionDetails'):
                    completed(None, error or RuntimeError('网页执行失败')); return
                result = value.get('result', {})
                if result.get('subtype') == 'error': completed(None, RuntimeError('网页执行失败'))
                else: completed(result.get('value'), None)
            self._cdp('Runtime.evaluate', {'expression': expression, 'contextId': context,
                'awaitPromise': True, 'returnByValue': True}, evaluated)
        if self._cdp_context is not None:
            execute(self._cdp_context)
            return
        def tree(value, error):
            if error is not None: completed(None, error); return
            if not current(): completed(None, RuntimeError('网页已变化')); return
            try: frame = value['frameTree']['frame']['id']
            except (KeyError, TypeError): completed(None, RuntimeError('网页执行框架无效')); return
            def created(value, error):
                if error is not None: completed(None, error); return
                if not current(): completed(None, RuntimeError('网页已变化')); return
                context = value.get('executionContextId')
                if type(context) is not int: completed(None, RuntimeError('隔离上下文未创建')); return
                self._cdp_context = context
                execute(context)
            self._cdp('Page.createIsolatedWorld', {'frameId': frame,
                'worldName': 'SJTU Campus Automation', 'grantUniveralAccess': False}, created)
        self._cdp('Page.getFrameTree', {}, tree)

    def resume_sso(self, remaining=40, *, allow_login=None):
        parts = urlsplit(self.current_url())
        if self.site in {'library_seat','library_space','meeting'}:
            if self.stopping or self.clearing or parts.hostname!=urlsplit(SITES[self.site][1]).hostname:return
            location=self.current_url()
            if getattr(self,'library_auth_probe_url',None)==location:return
            generation=self.session_generation;navigation=self.navigation_generation
            probe=(generation,navigation,location)
            site=self.site;allow_login=self.sso_attempts.get(site,0)<1 if allow_login is None else allow_login
            if getattr(self,'library_sso_pending',None)==probe:
                if allow_login:self.library_sso_auto_pending=probe
                return
            from .campus_web_session import meeting_probe_due, begin_meeting_probe, finish_meeting_probe
            if site == 'meeting' and not allow_login and not meeting_probe_due(self) and getattr(self,'meeting_probe_page',None)==probe:return
            self.library_sso_pending=probe
            self.library_sso_auto_pending=None
            if site == 'meeting':self.meeting_probe_page=probe
            meeting_identity = begin_meeting_probe(self, allow_login) if site == 'meeting' else None
            if site == 'meeting':self.emit(self.phase)
            from .campus_web_session import LIBRARY_SSO_ENTRY_SCRIPT, MEETING_SSO_ENTRY_SCRIPT, meeting_sso_address
            sso_script = MEETING_SSO_ENTRY_SCRIPT if site == 'meeting' else LIBRARY_SSO_ENTRY_SCRIPT
            def checked(result,error,native_timeout=False):
                if getattr(self,'library_sso_pending',None)!=probe:return
                if site == 'meeting' and getattr(self,'meeting_probe_identity',None) is not meeting_identity:return
                self.library_sso_pending=None
                resume_auto=not allow_login and getattr(self,'library_sso_auto_pending',None)==probe
                self.library_sso_auto_pending=None
                if self.stopping or self.clearing or self.session_generation!=generation or self.navigation_generation!=navigation or self.site!=site or self.current_url()!=location:return
                output={}
                try:output=json.loads(result) if error is None else {};state=output.get('state')
                except (ValueError,TypeError,AttributeError):state=None
                if site == 'meeting':
                    finish_meeting_probe(self, meeting_identity, output if type(output) is dict else {}, error, native_timeout=native_timeout)
                    if native_timeout or error is not None or state not in {'signed_in','needs_login','continuing','browser_state_failed'}:
                        self.auth='unknown';self.emit(self.phase)
                        return
                if state=='browser_state_failed':
                    self.library_auth_probe_url=None;self.auth='unknown';self.emit('failed')
                    return
                if state=='signed_in' and output.get('browser_state_updated') is True:
                    key=(generation,site)
                    if getattr(self,'library_state_reload_key',None)!=key:
                        self.library_state_reload_key=key
                        self.library_auth_probe_url=None;self.auth='unknown'
                        try:self.core.Reload()
                        except Exception:self.emit('failed');return
                        self.emit('opening')
                        return
                if state=='continuing' and allow_login:
                    address=output.get('address');target=urlsplit(address) if type(address) is str else None
                    if (meeting_sso_address(address) if site == 'meeting' else target and target.scheme=='https' and target.hostname==parts.hostname and target.port in {None,443} and not target.username and not target.password and target.path=='/authcenter/toLoginPage'):
                        try:self.core.Navigate(address)
                        except Exception:return
                        self.sso_attempts[site]=1
                if state in {'signed_in','needs_login'}:
                    if state=='needs_login':self.library_state_reload_key=None
                    self.library_auth_probe_url=location if state=='signed_in' else None
                    self.auth=state;self.emit(self.phase)
                # 同页面的只读核验完成后，再串行执行被它挡住的自动续跳。
                if resume_auto and state!='signed_in' and self.sso_attempts.get(site,0)<1:
                    self.resume_sso(remaining,allow_login=True)
            if site == 'meeting':
                self.schedule(9,lambda:checked(None,None,True))
                try:self.evaluate_fixed(sso_script,{'allow_login':allow_login},checked,async_body=True)
                except Exception as error:checked(None,error)
            else:
                self.evaluate_fixed(sso_script,{'allow_login':allow_login},checked,async_body=True)
            return
        if (not self.stopping and not self.clearing
                and (self.site == 'canvas' or getattr(self, 'is_tab', False))
                and parts.hostname == 'oc.sjtu.edu.cn'
                and parts.path in {'/login', '/login/canvas'}
                and not getattr(self, 'canvas_private_navigation', False)
                and not getattr(getattr(self, 'canvas_connection', None), 'active', False)
                and self.sso_attempts.get('canvas', 0) < 1
                and getattr(self, 'known_ja_auth_cookie', None)):
            self.sso_attempts['canvas'] = 1
            try:
                self.core.Navigate('https://oc.sjtu.edu.cn/login/openid_connect')
            except Exception:
                pass
            return
        if self.stopping or self.clearing or self.site != 'questionnaire' or self.sso_attempts.get(self.site, 0): return
        if parts.hostname != 'wj.sjtu.edu.cn' or parts.path not in {'/', '/questionnaire/list', '/user/login'}: return
        if parts.path != '/user/login':
            if remaining: self.schedule(.5, lambda: self.resume_sso(remaining - 1))
            return
        from .campus_web_session import SSO_ENTRY_SCRIPT
        def completed(result, error):
            if error is None and result == 'true': self.sso_attempts['questionnaire'] = 1
            elif remaining: self.schedule(.5, lambda: self.resume_sso(remaining - 1))
        self.evaluate_fixed(SSO_ENTRY_SCRIPT, {}, completed)

    def probe_status(self):
        if self.stopping or self.clearing or self.phase not in {'loaded', 'authenticating'}: return
        if getattr(self, 'is_tab', False):
            self.emit(self.phase)
            return
        if self.site in {'library_seat','library_space','meeting'}:
            if not self.rpc_busy:self.resume_sso(allow_login=False)
            return
        if self.site == 'canvas':
            from .canvas_web_auth import CANVAS_SESSION_PROBE
            def completed(result, error):
                if error is None:
                    self.auth = 'signed_in' if result is True else 'needs_login' if result is False else 'unknown'
                    self.record_canvas_probe(result)
                    self.emit(self.phase)
            self.evaluate_fixed(CANVAS_SESSION_PROBE, {}, completed, async_body=True)
        else:
            source = self.automation_source.replace('CAMPUS_ARGS', json.dumps({'operation': 'status'}))
            def completed(result, error):
                if error is not None: return
                try:
                    value = json.loads(result)
                    self.auth, self.quality = value.get('auth', 'unknown'), value.get('quality', {})
                    self.emit(self.phase)
                except (TypeError, ValueError): pass
            self.evaluate_fixed(source, {}, completed)

    def record_canvas_probe(self, result):
        if self.profile != 'default': return
        parts = urlsplit(self.current_url())
        value = dict(probe=result if type(result) is bool else None,
            loaded=self.phase == 'loaded', https=parts.scheme == 'https',
            host='canvas' if parts.hostname == 'oc.sjtu.edu.cn' else
                'jaccount' if parts.hostname == 'jaccount.sjtu.edu.cn' else 'other',
            at_account_settings=parts.path == '/profile/settings', has_query=bool(parts.query),
            has_fragment=bool(parts.fragment), mounted=self.placement == 'embedded',
            visible=bool(self.host_container and self.host_container.Visible), failure_stage=self.canvas_probe_stage)
        if value != self.latest_canvas_probe:
            self.latest_canvas_probe = value
            self._write({'type': 'canvas_probe', 'probe': value})

    def cancel_canvas_connection(self):
        if self.canvas_connection is not None: self.canvas_connection.cancel()

    def connect_canvas(self, value):
        from .canvas_web_auth import (CANVAS_HOME, CANVAS_SESSION_PROBE, CanvasWebAuth,
            CanvasWebConnection, connection_result, validate_session_url)
        identity = value.get('request_id')
        if not self._valid_identity(identity): return
        def reply(result):
            status = result.get('status')
            self.canvas_private_navigation = status in {'opening', 'busy'} and self.canvas_private_navigation
            if status not in {'opening', 'busy'}:
                self.canvas_probe_stage = ('none' if status == 'signed_in' else 'cancelled' if status == 'cancelled'
                    else 'exchange_rejected' if self.canvas_probe_stage == 'exchange' else 'settings_timeout')
            if status == 'signed_in': self.auth = 'signed_in'
            self.record_canvas_probe(status == 'signed_in')
            self._write({'type': 'canvas_connection', 'request_id': identity,
                'result': connection_result(status, reused=result.get('reused'))})
            self.emit(self.phase)
        if self.profile != 'default': reply(connection_result('unsupported')); return
        if self.stopping or self.clearing: reply(connection_result('cancelled')); return
        if self.canvas_connection is not None and self.canvas_connection.active:
            reply(connection_result('busy')); return
        generation = self.session_generation
        self.site, self.canvas_probe_stage = 'canvas', 'existing_probe'
        connection = None
        def current():
            return (not self.stopping and not self.clearing and self.site == 'canvas'
                and self.session_generation == generation and self.canvas_connection is connection)
        def navigate(url, private):
            if not current(): return
            if private: validate_session_url(url)
            elif url != CANVAS_HOME: raise ValueError('Canvas 需要固定入口')
            self.canvas_private_navigation = private
            self.canvas_probe_stage = 'session_probe' if private else 'settings_probe'
            self.core.Navigate(url)
        def probe(completed):
            if not current() or self.phase != 'loaded': completed(None); return
            if urlsplit(self.current_url()).hostname != 'oc.sjtu.edu.cn': completed(False); return
            def received(result, error):
                if not current(): completed(None); return
                self.record_canvas_probe(result if error is None else None)
                parts = urlsplit(self.current_url())
                if error is None and result is True and (parts.path not in {'/', '/dashboard'} or parts.query or parts.fragment):
                    navigate(CANVAS_HOME, False)
                    completed(None)
                    return
                completed(result if error is None and type(result) is bool else None)
            self.evaluate_fixed(CANVAS_SESSION_PROBE, {}, received, async_body=True)
        def background(work, completed):
            self.canvas_probe_stage = 'exchange'
            def run():
                result = work()
                self._ui(lambda: completed(result))
            threading.Thread(target=run, name='campus-webview2-canvas', daemon=True).start()
        connection = CanvasWebConnection(auth=CanvasWebAuth(), probe=probe, navigate=navigate,
            schedule=self.schedule, background=background, current=current, publish=reply)
        self.canvas_connection = connection
        connection.start()

    @staticmethod
    def _valid_identity(identity):
        return type(identity) is str and len(identity) == 32 and all(c in '0123456789abcdef' for c in identity)

    def automation(self, value):
        identity, args = value.get('request_id'), value.get('arguments')
        if not self._valid_identity(identity) or type(args) is not dict: return
        owns_busy = replied = False
        def reply(result):
            nonlocal owns_busy, replied
            if replied:
                return
            replied = True
            if owns_busy:
                self.rpc_busy = False
                owns_busy = False
            self._reply(identity, result)
        from .canvas_web_auth import canvas_address_is_private
        if self.site == 'canvas' and (self.canvas_private_navigation or canvas_address_is_private(self.current_url())):
            reply({'status': 'needs_login', 'instruction': 'Canvas 登录连接尚未完成。'}); return
        if self.rpc_busy or self.clearing or value.get('site') != self.site or self.site not in SITES:
            reply({'error': '网页正在处理其他请求。', 'category': 'conflict'}); return
        host = urlsplit(self.current_url()).hostname
        generic = self.site == 'web' and navigation_kind(self.current_url()) in {'campus', 'external'}
        if self.phase != 'loaded':
            if self.phase == 'authenticating' and host == 'jaccount.sjtu.edu.cn':
                reply({'status': 'needs_login', 'instruction': '请在官方页面完成认证。'})
            else:
                reply({'error': '官方页面正在加载，稍后自动重试。', 'category': 'not_ready', 'retryable': True})
            return
        if not generic and host != urlsplit(SITES[self.site][1]).hostname:
            reply({'status': 'needs_login', 'instruction': '请在官方页面完成认证。'}); return
        operation = args.get('operation')
        if operation in {'survey_request', 'survey_view'} and self.site != 'questionnaire':
            reply({'error': '问卷接口只能在交大问卷平台执行。', 'category': 'invalid_params'}); return
        if operation == 'shuiyuan_request' and self.site != 'community':
            reply({'error': '水源接口只能在水源平台执行。', 'category': 'invalid_params'}); return
        if operation == 'transcription_request' and self.site != 'transcribe':
            reply({'error': '转录查询只能在交大转录平台执行。', 'category': 'invalid_params'}); return
        if operation in {'facilities_request', 'facilities_booking_request', 'library_request'} and (operation == 'library_request' and self.site != 'library_seat' or self.site not in {'library_seat', 'library_space', 'meeting'} or self.site == 'library_seat' and operation not in {'facilities_booking_request', 'library_request'}):
            reply({'error': '业务查询只能在对应官方平台执行。', 'category': 'invalid_params'}); return
        if operation == 'export':
            try: reply(self.exports.read(args.get('export_ref'), args.get('offset', 0)))
            except Exception: reply({'error': '导出文件无法读取。', 'category': 'execution'})
            return
        self.rpc_busy = True
        owns_busy = True
        if operation in {'survey_request', 'survey_view', 'shuiyuan_request', 'facilities_request', 'facilities_booking_request', 'library_request', 'transcription_request'}:
            name = 'sjtu_transcription_transport.js' if operation == 'transcription_request' else 'campus_library_transport.js' if operation == 'library_request' else 'campus_facilities_booking_transport.js' if operation == 'facilities_booking_request' else 'campus_facilities_transport.js' if operation == 'facilities_request' else 'shuiyuan_transport.js' if operation == 'shuiyuan_request' else 'campus_questionnaire_transport.js'
            source = Path(__file__).with_name(name).read_text(encoding='utf-8')
            generation = self.session_generation
            navigation = self.navigation_generation
            site = self.site
            request = dict(args, transport_request_id=identity) if operation in {'facilities_booking_request', 'library_request'} else dict(args, request_id=identity) if operation in {'shuiyuan_request', 'facilities_request', 'transcription_request'} else args
            if operation == 'survey_view':
                qid, surface = args.get('questionnaire_id'), args.get('surface')
                if type(qid) is not int or not 0 < qid < 2 ** 31 or surface not in {'edit', 'fill'}:
                    reply({'error': '问卷页面参数无效。', 'category': 'invalid_params'}); return
                if surface == 'edit':
                    self.core.Navigate('https://wj.sjtu.edu.cn/questionnaire/edit/' + str(qid))
                    reply({'status': 'dispatched'}); return
                request = {'action': 'metadata', 'questionnaire_id': qid}
            def completed(result, error):
                current_address = urlsplit(self.current_url())
                if (operation == 'facilities_request' and site == 'library_space'
                        and self.navigation_generation != navigation and not self.stopping and not self.clearing
                        and self.session_generation == generation and self.site == site
                        and current_address.scheme == 'https'
                        and current_address.hostname == urlsplit(SITES[site][1]).hostname):
                    reply({'error': '图书馆空间页面导航已变化，请重新读取。',
                           'category': 'navigation_changed', 'retryable': True}); return
                if operation in {'facilities_request', 'facilities_booking_request', 'library_request'} and (
                        self.stopping or self.clearing or self.session_generation != generation or
                        self.navigation_generation != navigation or self.site != site or
                        urlsplit(self.current_url()).hostname != urlsplit(SITES[site][1]).hostname):
                    reply({'error': '校园页面或会话已变化，稍后重试。', 'category': 'cancelled'}); return
                if operation == 'transcription_request':
                    current = urlsplit(self.current_url())
                    if (self.stopping or self.clearing or self.session_generation != generation or
                            self.navigation_generation != navigation or self.site != 'transcribe' or
                            current.scheme != 'https' or current.netloc != 'translate.sjtu.edu.cn'):
                        reply({'error': '转录页面或会话已变化，请重新查询。', 'category': 'cancelled'}); return
                if error is not None: reply({'error': '网页原生传输未完成。', 'category': 'execution'}); return
                try:
                    output = json.loads(result)
                    if operation == 'transcription_request' and type(output) is not dict:
                        raise ValueError()
                    if operation == 'survey_view':
                        import re
                        data = output['data']
                        if data.get('id') != qid or data.get('status') != 1 or not re.fullmatch(r'[A-Za-z0-9_-]+', data.get('alias', '')):
                            raise ValueError()
                        self.core.Navigate('https://wj.sjtu.edu.cn/q/' + data['alias'])
                        output = {'status': 'dispatched'}
                except (ValueError, TypeError, KeyError): output = {'error': '网页返回格式无效。', 'category': 'protocol'}
                if operation in {'facilities_request','facilities_booking_request','library_request'} and type(output) is dict and (output.get('status')=='needs_login' or output.get('category')=='authentication'):
                    self.auth='needs_login';self.library_auth_probe_url=None;self.emit(self.phase)
                elif operation in {'facilities_request','facilities_booking_request','library_request'} and type(output) is dict and output.get('auth_verified') is True:
                    self.auth='signed_in';self.library_auth_probe_url=self.current_url();self.emit(self.phase)
                if operation == 'transcription_request':
                    if output.get('status') == 'needs_login' or output.get('category') == 'authentication':
                        self.auth = 'needs_login'; self.emit(self.phase)
                    elif output.get('auth_verified') is True:
                        self.auth = 'signed_in'; self.emit(self.phase)
                reply(output)
            self.evaluate_fixed(source, request, completed, async_body=True)
            return
        source = self.automation_source.replace('CAMPUS_ARGS', json.dumps(args, ensure_ascii=True))
        def completed(result, error):
            if error is not None: reply({'error': '网页读取或操作未完成。', 'category': 'execution'}); return
            try: output = json.loads(result)
            except (ValueError, TypeError): output = {'error': '网页返回格式无效。', 'category': 'protocol'}
            output['exports'] = self.exports.list()
            reply(output)
        self.evaluate_fixed(source, {}, completed)

    def _begin_download(self, value):
        from .mcp_packages import SetupPackages
        from .mcp_setup_docs import public_doc_url, public_address
        identity, request = value.get('download_id'), value.get('request_id')
        try:
            library = SetupPackages(self.support_root)
            record = library.record(identity)
            url = public_doc_url(value.get('url'))
            public_address(urlsplit(url).hostname)
            if record['source_url'] != url or record['status'] != 'downloading': raise ValueError()
        except Exception:
            self._reply(request, {'error': '下载请求与登记记录不一致。', 'category': 'download'}); return
        # 原生下载使用同一 CoreWebView2 Cookie，保存目标由本机登记决定。
        self._downloads[url] = (library, identity, request)
        self._pending_download_url = url
        try: self.core.Navigate(url)
        except Exception: self._finish_download(url, '下载未启动。')
        self.schedule(60, lambda: self._finish_download(url, '下载超过时间限制。'))

    def _download_starting(self, sender, args):
        if self.stopping or self.clearing:
            args.Cancel = True
            return
        operation = args.DownloadOperation
        url = str(operation.Uri)
        if url not in self._downloads:
            url = getattr(self, '_pending_download_url', url)
        item = self._downloads.get(url)
        if item is None:
            # 未登记的页面下载留给用户原生保存 UI，不声称后台完成。
            return
        library, identity, _ = item[:3]
        from .mcp_setup_docs import public_doc_url, public_address
        from .mcp_packages import MAX_DOWNLOAD_BYTES
        try:
            actual = public_doc_url(str(operation.Uri))
            public_address(urlsplit(actual).hostname)
            if int(operation.TotalBytesToReceive) > MAX_DOWNLOAD_BYTES: raise ValueError()
        except Exception:
            args.Cancel = True
            self._finish_download(url, '下载目标或大小无效。')
            return
        args.Handled = True
        args.ResultFilePath = str(library.target(identity))
        def changed(sender, _):
            from .mcp_packages import MAX_DOWNLOAD_BYTES
            if int(operation.BytesReceived) > MAX_DOWNLOAD_BYTES:
                operation.Cancel()
                self._finish_download(url, '下载超过大小限制。')
            elif str(operation.State) == 'Completed': self._finish_download(url)
            elif str(operation.State) == 'Interrupted': self._finish_download(url, '下载被中断。')
        operation.StateChanged += changed
        operation.BytesReceivedChanged += changed
        self._downloads[url] = (*item, operation, changed)

    def _finish_download(self, url, error=None):
        item = self._downloads.pop(url, None)
        if item is None: return
        if getattr(self, '_pending_download_url', None) == url: self._pending_download_url = None
        library, identity, request = item[:3]
        if error:
            if len(item) > 3:
                try: item[3].Cancel()
                except Exception: pass
            library.fail(identity)
            self._reply(request, {'error': error, 'category': 'download'})
        else:
            try: result = library.complete(identity)
            except Exception: result = {'error': '下载文件校验未通过。', 'category': 'download'}
            self._reply(request, result)

    def handle(self, value):
        try: self._handle(value)
        except Exception:
            self._command_failure(value)
            if value.get('command') in {'open', 'mount', 'navigate', 'present'}: self.emit('failed')

    def accepts_context(self, value):
        context = getattr(self, 'context', None)
        if context is None: return True
        if value.get('site', context) != context: return False
        if value.get('command') == 'canvas_connect' and context != 'canvas': return False
        if value.get('command') == 'navigate' and value.get('action') == 'url':
            is_tab = context not in SITES
            try: _, target = address_target(value.get('url'), 'web' if is_tab else context)
            except ValueError: return False
            if context != 'web' and not is_tab and target != context: return False
        return True

    def _handle(self, value):
        if not self.accepts_context(value):
            self._reply(value.get('request_id'), {'status': 'failed', 'verified': False,
                'submitted': False, 'category': 'conflict', 'message': '业务请求不属于当前网页上下文。'})
            return
        command = value.get('command')
        if self.stopping: return
        if command == 'present':
            self.present_surface(value.get('mode'))
            return
        if command == 'mount':
            self.mount(value['rect'], value['visible'], value.get('detached', False),
                value.get('lease_ms'), value.get('viewport'), value.get('fit_content', False))
            if value['visible'] and self.placement == 'embedded' and not self.current_url() and value['site'] in SITES:
                self.handle({'command': 'open', 'site': value['site']})
            return
        if self.clearing: return
        if not self.session_ready:
            self.session_pending.append(dict(value))
            return
        if command in {'open', 'navigate', 'clear'}: self.cancel_canvas_connection()
        if command == 'open':
            site = value.get('site')
            if is_browser_tab(site):
                self.site = site
                self.emit(self.phase)
                return
            if site not in SITES: return
            if site == self.site and self.current_url():
                # 父进程已置 opening；同页打开也须回报当前状态，并只恢复一次过期会话。
                recover = (site in {'library_seat','library_space','meeting'} and self.phase == 'loaded'
                    and urlsplit(self.current_url()).hostname == urlsplit(SITES[site][1]).hostname)
                if recover:
                    self.sso_attempts.pop(site,None)
                    self.library_auth_probe_url=None
                    self.library_state_reload_key=None
                    self.auth='unknown'
                self.emit(self.phase)
                if recover:self.resume_sso()
                return
            self.site = site
            self.core.Navigate(SITES[site][1])
        elif command == 'navigate':
            identity = value.get('request_id')
            if self.pending_navigation: self._reply(self.pending_navigation, {'status': 'superseded', 'site': self.site})
            self.pending_navigation = identity
            action = value.get('action')
            if action in {'back', 'forward'} and not (self.core.CanGoBack if action == 'back' else self.core.CanGoForward):
                self.pending_navigation = None
                self._reply(identity, {'status': 'no_history', 'site': self.site})
            elif action == 'back': self.core.GoBack()
            elif action == 'forward': self.core.GoForward()
            elif action == 'reload': self.core.Reload()
            elif action == 'url':
                target, site = address_target(value.get('url'), 'web' if getattr(self, 'is_tab', False) else value.get('site', self.site))
                if getattr(self, 'context', None) is None:self.site = site
                self.core.Navigate(target)
        elif command == 'clear': self.clear(clear_account_session=value.get('clear_account_session', True) is not False)
        elif command == 'canvas_connect': self.connect_canvas(value)
        elif command == 'automation': self.automation(value)
        elif command == 'automation_cancel':
            identity = value.get('request_id')
            if self._valid_identity(identity):
                self.evaluate_fixed('globalThis.__sjtuShuiyuanReads?.get(request.request_id)?.abort(); globalThis.__sjtuFacilitiesReads?.get(request.request_id)?.abort();',
                    {'request_id': identity}, lambda *_: None, async_body=True)
        elif command in {'school_model_cookies', 'transcription_cookies'}:
            if command == 'school_model_cookies': from .school_model_protocol import COOKIE_DOMAINS
            else: from .sjtu_transcription import COOKIE_DOMAINS
            generation = self.session_generation
            def received(cookies, error):
                if error is not None or self.clearing or self.stopping or generation != self.session_generation: return
                rows = [row for row in self.cookie_rows(cookies) if row['domain'].lstrip('.') in COOKIE_DOMAINS]
                def emit_with_shared():
                    merged = {(r['domain'].lstrip('.').lower(), r['path'], r['name']): r for r in rows}
                    if 'jaccount.sjtu.edu.cn' in COOKIE_DOMAINS:
                        from .campus_web_session import shared_sso_rows
                        try:
                            for r in shared_sso_rows(self.support_root, self.profile, self.campus_login_generation, cache=self.session_cache):
                                if r['domain'].lstrip('.').lower() in COOKIE_DOMAINS:
                                    merged[(r['domain'].lstrip('.').lower(), r['path'], r['name'])] = r
                        except Exception:
                            pass
                    if not self.stopping and not self.clearing and generation == self.session_generation:
                        self._write({'type': command, 'request_id': value.get('request_id'), 'cookies': list(merged.values())})
                threading.Thread(target=emit_with_shared, name='campus-webview2-cookies', daemon=True).start()
            self._get_cookies(received)
        elif command == 'sync_session':
            self.sync_shared_session()
        elif command == 'sync_login_generation':
            self.sync_login_generation(value.get('generation'), clear_sso_cookies=bool(value.get('clear_sso_cookies')))
        elif command == 'download': self._begin_download(value)

    def shutdown(self, *, failed=False):
        if self.stopping: return
        try: self.cancel_canvas_connection()
        except Exception: pass
        self.stopping = True
        self.session_generation += 1
        for timer in tuple(self._timers): timer.cancel()
        self._timers.clear()
        for popup in tuple(getattr(self, '_popups', ())): self._dispose_popup(popup)
        for url in tuple(self._downloads):
            try: self._finish_download(url, '浏览器已关闭。')
            except Exception: pass
        try:
            if self.web is not None: self.web.Dispose()
        finally:
            try:
                if self.host_container is not None:
                    parent = getattr(self.host_container, 'Parent', None)
                    if parent is not None and not parent.IsDisposed: parent.Controls.Remove(self.host_container)
                    self.host_container.Dispose()
            finally:
                try:
                    form = getattr(self, 'surface_window', None)
                    if form is not None and not form.IsDisposed: form.Dispose()
                finally:
                    if self.on_host_shutdown:
                        if failed: self.on_host_shutdown(1)
                        else: self.on_host_shutdown()


CampusBrowser = WindowsCampusBrowser


def run_browser(root, profile, site, *, controlled=False, context=None):
    # 受控生产入口必须由主窗口 NativeCampusProcess 提供宿主。
    if controlled: return 2
    net = _load_dotnet()
    from System.Threading import Thread, ThreadStart, ApartmentState
    def run():
        net.forms.Application.EnableVisualStyles()
        form = net.forms.Form()
        form.Text = '校内网页'
        form.ClientSize = net.Size(1060, 720)
        browser = WindowsCampusBrowser(root, profile, site, context=context)
        browser.host_parent = form
        browser.create_window()
        def resize(*_):
            browser.mount({'x': 0, 'y': 0, 'width': form.ClientSize.Width,
                'height': form.ClientSize.Height}, True)
        form.Resize += resize
        form.FormClosed += lambda *_: browser.shutdown()
        resize()
        browser.handle({'command': 'open', 'site': site})
        net.forms.Application.Run(form)
    thread = Thread(ThreadStart(run))
    thread.SetApartmentState(ApartmentState.STA)
    thread.Start()
    thread.Join()
    return 0
