"""macOS校内网页：同一页面可切换侧栏与独立窗口，网页无本地业务桥接。"""
from __future__ import annotations

import json
import hashlib
import os
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import AppKit
import Foundation
import WebKit
import objc
from PyObjCTools import AppHelper
from sjtu_learning_assistant.campus_web import SITES, PROFILES, navigation_kind, store_identifier, address_target, validate_profile, validate_site, validate_context, is_browser_tab, site_label
from sjtu_learning_assistant.campus_web_layout import clipped_scaled_rect, fit_page_surface, OFFICIAL_PAGE_WIDTH_SCRIPT, CANVAS_ACCESS_SECTION_SCRIPT

# 新系统提供的WebKit block可能缺少PyObjC签名；由专用Objective-C库
# 调用固定类型的completion，避免Python解释block或依赖PyObjC私有符号。
import ctypes

_native_path = Path(sys._MEIPASS) / 'native/campus_web_callbacks.dylib' if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[1] / 'build/native/campus_web_callbacks.dylib'
_native = ctypes.CDLL(str(_native_path))
for name, types in (
    ('sjtu_web_policy', (ctypes.c_void_p, ctypes.c_long)),
    ('sjtu_web_boolean', (ctypes.c_void_p, ctypes.c_bool)),
    ('sjtu_web_object', (ctypes.c_void_p, ctypes.c_void_p)),
    ('sjtu_web_done', (ctypes.c_void_p,)),
):
    function = getattr(_native, name)
    function.argtypes = types
    function.restype = None

def _policy(block, value): _native.sjtu_web_policy(objc.pyobjc_id(block), value)
def _boolean(block, value): _native.sjtu_web_boolean(objc.pyobjc_id(block), value)
def _object(block, value): _native.sjtu_web_object(objc.pyobjc_id(block), objc.pyobjc_id(value) if value is not None else None)
def _done(block): _native.sjtu_web_done(objc.pyobjc_id(block))

class CampusScrollView(AppKit.NSScrollView):
    """外层水平裁剪，内层WebKit保持桌面宽度及自身垂直滚动。"""
    def resizeSubviewsWithOldSize_(self, old):
        objc.super(CampusScrollView,self).resizeSubviewsWithOldSize_(old)
        document=self.documentView()
        if document is not None:
            clip=self.contentView();offset=clip.bounds().origin.x
            size=self.contentSize()
            fitting=getattr(self,'fit_content',False)
            zoom,width,overflow=fit_page_surface(max(1,size.width),getattr(self,'fit_reference_width',1060)) if fitting else (1,max(1024,size.width),True)
            if bool(self.hasHorizontalScroller()) != overflow:self.setHasHorizontalScroller_(overflow)
            document.setFrame_(Foundation.NSMakeRect(0,0,width,max(1,size.height)))
            if abs(float(document.pageZoom())-zoom)>.001:document.setPageZoom_(zoom)
            clip.scrollToPoint_(Foundation.NSMakePoint(min(offset,max(0,document.frame().size.width-size.width)),0))
            self.reflectScrolledClipView_(clip)

    @objc.python_method
    def route_wheel(self, event):
        # WebKit会先消费横向手势；在事件分发前将它交给外层桌面宽度裁剪。
        if self.isHidden() or self.window() is None or event.window()!=self.window():return event
        point=self.convertPoint_fromView_(event.locationInWindow(),None)
        if not Foundation.NSPointInRect(point,self.bounds()):return event
        dx=float(event.scrollingDeltaX());dy=float(event.scrollingDeltaY())
        shifted=bool(event.modifierFlags() & AppKit.NSEventModifierFlagShift)
        if not shifted and (not dx or abs(dx)<abs(dy)):return event
        delta=dx if dx else dy
        if not event.hasPreciseScrollingDeltas():delta*=24
        clip=self.contentView();maximum=max(0,self.documentView().frame().size.width-self.contentSize().width)
        x=max(0,min(maximum,clip.bounds().origin.x-delta))
        clip.scrollToPoint_(Foundation.NSMakePoint(x,0));self.reflectScrolledClipView_(clip)
        return None

    @objc.python_method
    def install_wheel_monitor(self):
        self.wheel_handler=lambda event:self.route_wheel(event)
        self.wheel_monitor=AppKit.NSEvent.addLocalMonitorForEventsMatchingMask_handler_(AppKit.NSEventMaskScrollWheel,self.wheel_handler)

    @objc.python_method
    def remove_wheel_monitor(self):
        monitor=getattr(self,'wheel_monitor',None)
        if monitor is not None:
            AppKit.NSEvent.removeMonitor_(monitor);self.wheel_monitor=None;self.wheel_handler=None

def campus_scroll_surface(view, frame):
    scroll=CampusScrollView.alloc().initWithFrame_(frame)
    scroll.setBorderType_(AppKit.NSNoBorder)
    scroll.setHasHorizontalScroller_(True);scroll.setHasVerticalScroller_(False)
    scroll.setScrollerStyle_(AppKit.NSScrollerStyleOverlay)
    scroll.setAutohidesScrollers_(True)
    scroll.setHorizontalScrollElasticity_(AppKit.NSScrollElasticityNone)
    view.setAutoresizingMask_(0);scroll.setDocumentView_(view)
    scroll.resizeSubviewsWithOldSize_(scroll.frame().size)
    scroll.install_wheel_monitor()
    return scroll

class CampusWebDelegate(Foundation.NSObject, protocols=[objc.protocolNamed('WKNavigationDelegate'), objc.protocolNamed('WKUIDelegate'), objc.protocolNamed('NSWindowDelegate'), objc.protocolNamed('WKDownloadDelegate'), objc.protocolNamed('NSApplicationDelegate')]):
    def back_(self, sender):
        self.owner.cancel_canvas_connection(); self.owner.web.goBack()
    def forward_(self, sender):
        self.owner.cancel_canvas_connection(); self.owner.web.goForward()
    def reload_(self, sender):
        self.owner.cancel_canvas_connection(); self.owner.web.reload()
    def selectSite_(self, sender): self.owner.open_site(tuple(SITES)[sender.indexOfSelectedItem()])
    def quit_(self, sender):
        if self.owner.controlled:
            self.owner.cancel_canvas_connection(); self.owner.hide_primary()
        else: self.owner.shutdown()
    @objc.signature(b"B@:@")
    def windowShouldClose_(self, window):
        if self.owner.controlled and window == self.owner.window and not self.owner.stopping:
            self.owner.cancel_canvas_connection(); self.owner.hide_primary()
            return False
        return True
    @objc.signature(b"B@:@B")
    def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible):
        if not self.owner.stopping:
            self.owner.show_primary()
        return True
    def closeWindow_(self, sender):
        window=sender.window()
        if self.owner.controlled and window==self.owner.window:self.owner.hide_primary()
        else:window.performClose_(None)

    def external_(self, sender):
        view = next((v for v,item in self.owner.views.items() if item[0] == sender.window()), self.owner.web)
        url = view.URL()
        if url: self.owner.external(str(url.absoluteString()))

    def windowWillClose_(self, notification): self.owner.window_closed(notification.object())
    def webViewDidClose_(self, view):
        item = self.owner.views.get(view)
        if view == self.owner.web and self.owner.controlled: self.owner.hide_primary()
        elif item and item[0] is not None: item[0].close()
        elif view == self.owner.web: self.owner.hide_primary()

    def webView_decidePolicyForNavigationAction_decisionHandler_(self, view, action, decide):
        url = str(action.request().URL().absoluteString())
        kind = navigation_kind(url)
        top = action.targetFrame() is None or action.targetFrame().isMainFrame()
        accept = getattr(self.owner, 'accept_oauth_callback', None)
        if top and accept and accept(url):
            _policy(decide, WebKit.WKNavigationActionPolicyCancel)
            return
        blob_base = SITES[self.owner.site][1] if self.owner.site in SITES else None
        blob_download = (
            action.shouldPerformDownload()
            and (
                (blob_base is not None and url.startswith('blob:' + blob_base))
                or (getattr(self.owner, 'is_tab', False) and url.startswith('blob:https://'))
            )
        )
        if blob_download:
            _policy(decide, WebKit.WKNavigationActionPolicyDownload)
            return
        if kind == 'blocked':
            self.owner.emit('blocked', view)
            _policy(decide, WebKit.WKNavigationActionPolicyCancel)
        else:
            download = action.shouldPerformDownload()
            _policy(decide, WebKit.WKNavigationActionPolicyDownload if download else WebKit.WKNavigationActionPolicyAllow)

    def webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(self, view, config, action, features):
        url = str(action.request().URL().absoluteString())
        kind = navigation_kind(url)
        if kind not in {'campus', 'external', 'blank'}: self.owner.emit('blocked', view); return None
        # WebKit限制无用户激活的脚本弹窗；后台隐藏页面也不能唤起新窗口。
        if not self.owner.popup_source_visible(view): return None
        if (getattr(self.owner, 'is_tab', False)
                and getattr(self.owner, 'surface_mode', 'embedded') == 'embedded'
                and kind in {'campus', 'external'}
                and action.navigationType() == getattr(WebKit, 'WKNavigationTypeLinkActivated', 0)):
            self.owner.emit_new_tab(url)
            return None
        return self.owner.create_window(config=config, popup=True)

    def webView_didStartProvisionalNavigation_(self, view, navigation):
        if view==self.owner.web:
            self.owner.navigation_generation=getattr(self.owner,'navigation_generation',0)+1
            self.owner.library_auth_probe_url=None
            from .campus_web_session import start_library_reload
            start_library_reload(self.owner, view, navigation)
        self.owner.emit('opening', view)
    def webView_didFinishNavigation_(self, view, navigation):
        self.owner.finish_navigation(view)
    def webView_didFailProvisionalNavigation_withError_(self, view, navigation, error):
        if error.code() != -999:
            if view == self.owner.web:self.owner.library_reload_proof = None
            self.owner.emit('failed', view)
    def webView_didFailNavigation_withError_(self, view, navigation, error):
        if error.code() != -999:
            if view == self.owner.web:self.owner.library_reload_proof = None
            self.owner.emit('failed', view)

    def webView_decidePolicyForNavigationResponse_decisionHandler_(self, view, response, decide):
        _policy(decide, WebKit.WKNavigationResponsePolicyAllow if response.canShowMIMEType() else WebKit.WKNavigationResponsePolicyDownload)
    def webView_navigationAction_didBecomeDownload_(self, view, action, download): download.setDelegate_(self)
    def webView_navigationResponse_didBecomeDownload_(self, view, response, download): download.setDelegate_(self)
    def download_willPerformHTTPRedirection_newRequest_decisionHandler_(self, download, response, request, decide):
        allowed=download not in self.owner.downloads.items or self.owner.downloads.redirect_allowed(request)
        _policy(decide,WebKit.WKDownloadRedirectPolicyAllow if allowed else WebKit.WKDownloadRedirectPolicyCancel)
    def download_decideDestinationUsingResponse_suggestedFilename_completionHandler_(self, download, response, filename, complete):
        if download in self.owner.downloads.items:
            try:target=self.owner.downloads.destination(download,response)
            except Exception:target=None
            _object(complete,target)
            return
        panel = AppKit.NSSavePanel.savePanel()
        panel.setNameFieldStringValue_(Path(str(filename)).name[:120] or '下载文件')
        url = panel.URL() if panel.runModal() == AppKit.NSModalResponseOK else None
        if url is not None: self.owner.download_paths[download] = str(url.path())
        _object(complete, url)
    def downloadDidFinish_(self, download):
        if self.owner.downloads.finished(download):return
        path = self.owner.download_paths.pop(download, None)
        if path: self.owner.exports.completed(path)

    def download_didFailWithError_resumeData_(self, download, error, resume):
        if not self.owner.downloads.failed(download):self.owner.emit('failed', self.owner.web)

    def webView_runJavaScriptAlertPanelWithMessage_initiatedByFrame_completionHandler_(self, view, message, frame, complete):
        self.owner.alert(str(message)); _done(complete)
    def webView_runJavaScriptConfirmPanelWithMessage_initiatedByFrame_completionHandler_(self, view, message, frame, complete):
        _boolean(complete, self.owner.alert(str(message), confirm=True))
    def webView_runOpenPanelWithParameters_initiatedByFrame_completionHandler_(self, view, parameters, frame, complete):
        panel = AppKit.NSOpenPanel.openPanel(); panel.setCanChooseDirectories_(False)
        panel.setAllowsMultipleSelection_(parameters.allowsMultipleSelection())
        _object(complete, panel.URLs() if panel.runModal() == AppKit.NSModalResponseOK else None)

class CampusBrowser:
    def accept_oauth_callback(self, url):
        """在原生导航前消费本轮回调，授权码不进入远端页面或网页状态。"""
        from .jaccount import JAccountService, JAccountError
        if getattr(self, 'profile', 'default') != 'default':
            return False
        service = None
        try:
            service = JAccountService(self.support_root)
            matched = service.browser_callback_matches(url)
        except Exception:
            # 原生 delegate 不允许 Python 异常逃出到 Objective-C 窗口层。
            matched = False
        if not matched:
            if service is not None:
                service.client.close()
            return False
        if getattr(self, 'oauth_callback_busy', False):
            service.client.close()
            return True
        self.oauth_callback_busy = True
        def exchange():
            try:
                service.complete_authorization(url)
            except JAccountError as error:
                service.record_result(authorization_error=str(error))
            finally:
                service.client.close()
                self.oauth_callback_busy = False
        threading.Thread(target=exchange, name='sjtu-jaccount-exchange', daemon=True).start()
        return True

    def __init__(self, support_root, profile, site, *, controlled=False, session_cache=None, context=None):
        from .campus_web import is_browser_tab as _is_tab, validate_context as _validate_context
        profile, site = validate_profile(profile), _validate_context(site)
        if context is not None and _validate_context(context) != site:
            raise ValueError('业务上下文与初始平台不一致。')
        self.is_tab = _is_tab(site)
        self.context = context
        self.support_root = Path(support_root)
        from .campus_sso import CampusSSOService
        campus_sso = CampusSSOService(self.support_root)
        try: self.campus_login_generation = campus_sso.generation()
        finally: campus_sso.close()
        self.profile = profile; self.site = site; self.controlled = controlled
        from .campus_web_session import CampusSessionCache
        self.session_cache=session_cache or CampusSessionCache(support_root,profile)
        self.session_ready=False;self.session_pending_site=None;self.session_generation=0
        self.session_epoch=self.session_cache.account_epoch() if callable(getattr(self.session_cache,'account_epoch',None)) else 0
        self.known_ja_auth_cookie=None;self.session_sync_pending=False
        self.navigation_generation=0
        self.sso_attempts={};self.sso_last_attempt={};self.sso_scan_pending=False;self.sso_revision=0
        storage_context = 'web' if self.is_tab else context
        identity = store_identifier(support_root, profile, context=storage_context)
        from .campus_web_storage_epoch import NativeStorageEpoch
        self.storage_epoch = NativeStorageEpoch(support_root, identity, self.session_cache)
        identifier = Foundation.NSUUID.alloc().initWithUUIDString_(identity)
        from .database import APP_SUPPORT_DIR
        # 真正的应用目录保留网页存储；隔离验收目录继续使用临时存储。
        # 保留旧缓存密钥和标记，已有交大会话仍按原方式恢复。
        isolate_storage=self.session_cache.local_test and Path(support_root).resolve()!=APP_SUPPORT_DIR.resolve()
        self.store = WebKit.WKWebsiteDataStore.nonPersistentDataStore() if isolate_storage else WebKit.WKWebsiteDataStore.dataStoreForIdentifier_(identifier)
        self.delegate = CampusWebDelegate.alloc().init(); self.delegate.owner = self
        self.views = {}; self.scroll_surfaces = {}; self.window = None; self.web = None; self.clearing = False; self.stopping = False
        self.host_parent = None; self.host_container = None; self.placement = 'hidden' if controlled else 'detached'
        self.phase = 'opening'; self.auth='unknown'; self.quality={}
        self.on_host_shutdown=None; self.probe_started=False
        self.automation_world = WebKit.WKContentWorld.worldWithName_('SJTU Campus Automation')
        self.automation_source = Path(__file__).with_name('campus_web_dom.js').read_text(encoding='utf-8')
        self.rpc_busy = False
        self.mount_lease_token = 0
        self.surface_mode = 'embedded' if controlled else 'window'
        self.popup_limit = 3
        self.canvas_connection = None; self.canvas_private_navigation = False
        self.latest_canvas_probe = None; self.canvas_probe_stage = 'none'
        from .campus_web_exports import CampusExports
        self.exports = CampusExports()
        self.download_paths = {}
        from .campus_web_downloads import BrowserDownloads
        self.downloads = BrowserDownloads(self)
        self.cloud_cookie_polling = False
        self.cloud_cookie_digest = None
        self.cloud_cookie_last_emit = 0
        self.event_stream = (sys.stdout or os.fdopen(1,'w',encoding='utf-8',closefd=False)) if controlled else None

    def create_window(self, *, config=None, popup=False, show=True):
        if self.controlled and self.web is not None and not popup:
            return self.web
        if popup and sum(view != self.web for view in self.views) >= self.popup_limit:
            return None
        config = config or WebKit.WKWebViewConfiguration.new()
        config.setWebsiteDataStore_(self.store)
        config.preferences().setJavaScriptCanOpenWindowsAutomatically_(False)
        if self.controlled and not popup:
            # macOS 14+ 的默认策略会挂起未挂到窗口的业务页，包括异步身份请求。
            setter = getattr(config.preferences(), 'setInactiveSchedulingPolicy_', None)
            self.meeting_background_execution = callable(setter)
            if callable(setter):
                setter(getattr(WebKit, 'WKInactiveSchedulingPolicyNone', 2))
        # 不注册脚本处理器或业务API；网页只能使用WebKit原生网页能力。
        view = WebKit.WKWebView.alloc().initWithFrame_configuration_(Foundation.NSMakeRect(0,0,1040,720), config)
        if self.controlled and not popup:
            # 受控主页面初始只保留页面和滚动容器，显式展示时再创建窗口。
            scroll = campus_scroll_surface(view, Foundation.NSMakeRect(0,0,1040,720))
            scroll.setHidden_(True)
            view.setNavigationDelegate_(self.delegate); view.setUIDelegate_(self.delegate)
            self.views[view] = (None,None,None)
            self.scroll_surfaces[view] = scroll
            self.web = view; self.host_container = scroll
            self.restore_session()
            # 隐藏业务窗口也要启动只读身份生命周期；不依赖后续展示或侧栏挂载。
            if (getattr(self,'site',None) in {'library_seat','library_space'}
                    and not getattr(self,'probe_started',False)):
                self.probe_started=True;AppHelper.callLater(1,self.probe_status)
            return view
        scroll = campus_scroll_surface(view, Foundation.NSMakeRect(0,0,1040,720))
        view.setNavigationDelegate_(self.delegate); view.setUIDelegate_(self.delegate)
        window,address,picker=self.attach_window(view,scroll,popup=popup)
        self.views[view]=(window,address,picker)
        self.scroll_surfaces[view]=scroll
        if not popup: self.web=view;self.window=window;self.host_container=scroll
        if show:window.makeKeyAndOrderFront_(None)
        if not popup:self.restore_session()
        return view

    def attach_window(self, view, scroll, *, popup=False):
        # 原有WebView直接移入系统窗口，页面铺满内容区；没有额外工具栏。
        flags = AppKit.NSWindowStyleMaskTitled | AppKit.NSWindowStyleMaskClosable | AppKit.NSWindowStyleMaskResizable | AppKit.NSWindowStyleMaskMiniaturizable
        window = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(Foundation.NSMakeRect(160,140,1040,780),flags,AppKit.NSBackingStoreBuffered,False)
        window.setReleasedWhenClosed_(False); window.setMinSize_(Foundation.NSMakeSize(760,560)); window.setDelegate_(self.delegate)
        window.setTitle_(SITES[self.site][0] if self.site in SITES else '内置浏览器')
        content = window.contentView()
        scroll.removeFromSuperview()
        scroll.fit_content=False
        scroll.setHasHorizontalScroller_(True)
        size=content.bounds().size
        scroll.setFrame_(Foundation.NSMakeRect(0,0,size.width,max(1,size.height)))
        content.addSubview_(scroll)
        scroll.resizeSubviewsWithOldSize_(scroll.frame().size)
        scroll.setHidden_(False)
        scroll.setAutoresizingMask_(AppKit.NSViewWidthSizable | AppKit.NSViewHeightSizable)
        window.center()
        return window,None,None


    def popup_source_visible(self, view):
        if self.stopping or self.clearing or view not in self.views:return False
        window,_,_=self.views[view]
        if window is not None and window.isVisible():return True
        return view == self.web and self.placement == 'embedded'

    def present_surface(self, mode):
        if self.stopping or mode not in {'window','embedded','hidden'}:return
        self.mount_lease_token+=1
        self.surface_mode=mode
        if mode == 'window':
            if self.window is None:
                self.window,address,picker=self.attach_window(self.web,self.host_container)
                self.views[self.web]=(self.window,address,picker)
            elif self.host_container.superview()!=self.window.contentView():
                self.host_container.removeFromSuperview()
                self.window.contentView().addSubview_(self.host_container)
            scroll=self.host_container
            scroll.fit_content=False
            scroll.setHasHorizontalScroller_(True)
            scroll.setAutoresizingMask_(AppKit.NSViewWidthSizable | AppKit.NSViewHeightSizable)
            size=self.window.contentView().bounds().size
            scroll.setFrame_(Foundation.NSMakeRect(0,0,size.width,max(1,size.height)))
            scroll.resizeSubviewsWithOldSize_(scroll.frame().size)
            scroll.setHidden_(False)
            self.placement='detached'
            self.window.makeKeyAndOrderFront_(None)
        else:
            self.hide_primary()
            if mode == 'embedded':self.host_container.removeFromSuperview()
        self.emit(self.phase,self.web)
        if not self.probe_started:self.probe_started=True;AppHelper.callLater(1,self.probe_status)

    def alert(self, message, *, confirm=False):
        alert=AppKit.NSAlert.alloc().init();alert.setMessageText_('校内网页');alert.setInformativeText_(message[:1200])
        alert.addButtonWithTitle_('继续' if confirm else '确定')
        if confirm: alert.addButtonWithTitle_('取消')
        return alert.runModal() == AppKit.NSAlertFirstButtonReturn

    def external(self, url):
        if self.controlled:
            self.emit('blocked', self.web)
            return
        if navigation_kind(url) not in {'campus','external'}: return
        origin='https://' + (urlsplit(url).hostname or '')
        if self.alert('将通过系统浏览器访问 '+origin+'。系统浏览器使用独立的登录态。',confirm=True):
            AppKit.NSWorkspace.sharedWorkspace().openURL_(Foundation.NSURL.URLWithString_(url))

    def emit_new_tab(self, url):
        if not self.controlled or self.stopping or self.clearing: return
        if navigation_kind(url) not in {'campus', 'external'}: return
        print(json.dumps({'type': 'new_tab_request', 'url': url, 'source_site': self.site}, ensure_ascii=False), file=self.event_stream, flush=True)

    def emit(self, phase, view):
        if self.clearing and phase != 'clearing': return
        url=view.URL() if view is not None else None
        host=(urlsplit(str(url.absoluteString())).hostname or '') if url else ''
        actual_url=str(url.absoluteString()) if url else ''
        kind=navigation_kind(actual_url)
        if kind not in {'campus','external'}:host=''
        elif view == self.web and phase == 'loaded' and getattr(self, 'context', None) is None:
            if host == 'oc.sjtu.edu.cn': self.site = 'canvas'
            elif not getattr(self, 'canvas_private_navigation', False):
                _,self.site=address_target(actual_url,self.site)
        if phase == 'loaded' and host == 'jaccount.sjtu.edu.cn': phase='authenticating'
        if view == self.web:
            self.phase = phase
            if phase in {'opening','failed','blocked'}:self.auth='unknown';self.quality={}
            if phase=='authenticating':self.auth='needs_login'
        if phase == 'loaded' and host == 'pan.sjtu.edu.cn' and self.profile == 'default' and self.controlled and not self.cloud_cookie_polling:
            self.cloud_cookie_polling = True
            AppHelper.callLater(1, self.poll_cloud_token)
        page_title = ' '.join(str((view.title() if hasattr(view, 'title') else '') or '').split())[:120] if view is not None else ''
        if view in self.views:
            window,address,picker=self.views[view]
            if address is not None:address.setStringValue_('https://'+host if host else '校内网页')
            if window is not None:
                fallback_title = SITES[self.site][0] if self.site in SITES else '内置浏览器'
                if getattr(self, 'is_tab', False):
                    title = page_title or host or fallback_title
                else:
                    title = fallback_title if view == self.web else page_title or fallback_title
                window.setTitle_(title)
        if self.controlled and view == self.web:
            if self.site == 'canvas' and getattr(self, 'latest_canvas_probe', None) is not None:
                previous = self.latest_canvas_probe.get('probe')
                self.record_canvas_probe(previous if phase == 'loaded' else None)
            parts=urlsplit(str(url.absoluteString())) if url else None
            from .canvas_web_auth import safe_canvas_address
            private = getattr(self, 'canvas_private_navigation', False)
            safe_url=safe_canvas_address(parts._replace(query='',fragment='').geturl(), private=private) if host and parts else ''
            display_url=safe_canvas_address(actual_url, private=private) if host else ''
            navigation={'can_go_back':bool(self.web.canGoBack()),'can_go_forward':bool(self.web.canGoForward())}
            from .campus_web_session import sanitize_meeting_probe
            probe_key = 'meeting_probe' if self.site == 'meeting' else 'library_probe' if self.site in {'library_seat','library_space'} else None
            probe = sanitize_meeting_probe(getattr(self, probe_key, None)) if probe_key else {}
            print(json.dumps(dict(phase=phase,site=self.site,host=host,url=safe_url,display_url=display_url,auth=self.auth,quality=self.quality,session=dict(self.session_cache.status(),sso_attempts=sum(self.sso_attempts.values())),placement=self.placement,surface_mode=getattr(self,'surface_mode','embedded'),navigation=navigation,visibility='visible' if self.placement=='embedded' or self.window and self.window.isVisible() else 'hidden',**({'title':page_title} if page_title else {}),**({probe_key:probe} if probe else {}))),file=self.event_stream,flush=True)
            if phase in {'loaded','authenticating','failed','blocked'} and getattr(self,'pending_navigation',None):
                identity=self.pending_navigation;self.pending_navigation=None
                print(json.dumps({'request_id':identity,'result':{'status':'ready' if phase=='loaded' else 'needs_login' if phase=='authenticating' else phase,'site':self.site,'url':safe_url,'navigation':navigation}},ensure_ascii=False),file=self.event_stream,flush=True)

    def restore_session(self):
        generation=self.session_generation
        def work():
            guard=getattr(self,'storage_epoch',None)
            try:
                epoch=guard.account_epoch() if guard else 0
                reset_store=guard.needs_reset(epoch) if guard else False
            except (OSError,ValueError):
                AppHelper.callAfter(self.emit,'failed',self.web);return
            rows=self.session_cache.load()
            from .campus_web_session import default_sso_blocked, is_sso_cookie_row, saved_sso_rows, merge_saved_sso_rows
            if self.profile == 'default':
                if default_sso_blocked(self.support_root, self.campus_login_generation):
                    rows = [r for r in rows if not is_sso_cookie_row(r)]
                    saved = []
                else:
                    saved = saved_sso_rows(self.support_root, self.profile, self.campus_login_generation)
            else:
                saved = self.session_cache.sso_rows() if callable(getattr(self.session_cache, 'sso_rows', None)) else []
            # 复用已有云盘连接凭据，免去重新复制UserToken；备用账户不覆盖默认连接。
            if self.profile=='default' and not any(r['domain'].lstrip('.')=='pan.sjtu.edu.cn' and r['name']=='USER_TOKEN' for r in rows):
                try:
                    from .unified_keychain import unified_backend
                    from .cloud_storage.sjtu_pan import load_user_token
                    backend=unified_backend()
                    token=load_user_token(keyring_module=backend) if backend.status()['state'] in {'ready','migration_required'} else None
                    if token:rows.append({'domain':'pan.sjtu.edu.cn','path':'/','name':'USER_TOKEN','value':token,'secure':True,'http_only':False,'expires':None})
                except Exception:pass
            def apply(current):
                if self.stopping or self.clearing or generation!=self.session_generation:return
                if guard and not guard.stable(epoch):self.emit('failed',self.web);return
                current_rows=self.cookie_rows(current)
                restore,replace=merge_saved_sso_rows(rows,current_rows,saved)
                if replace:self.session_cache.invalidate_pending()
                replace=replace or reset_store
                def inject(current):
                    if self.stopping or self.clearing or generation!=self.session_generation:return
                    if guard and not guard.stable(epoch):self.emit('failed',self.web);return
                    if saved and saved_sso_rows(self.support_root,self.profile,self.campus_login_generation)!=saved:
                        self.emit('failed',self.web);return
                    existing={(str(c.domain()).lstrip('.'),str(c.path()),str(c.name())) for c in current}
                    missing=[r for r in restore if (r['domain'].lstrip('.'),r['path'],r['name']) not in existing]
                    from .campus_web_session import ja_auth_cookie_value
                    restored_ja = ja_auth_cookie_value(restore) or ja_auth_cookie_value(self.cookie_rows(current))
                    restore_missing(missing, restored_ja)
                if replace:
                    # 默认共享会话变化：清掉旧隔离网页cookie和localStorage，防止混用旧图书馆token。
                    self.store.removeDataOfTypes_modifiedSince_completionHandler_(WebKit.WKWebsiteDataStore.allWebsiteDataTypes(),Foundation.NSDate.dateWithTimeIntervalSince1970_(0),lambda:inject([]))
                else:inject(current)
            def restore_missing(missing, restored_ja=None):
                pending=[len(missing)]
                def ready():
                    if self.stopping or self.clearing or generation!=self.session_generation:return
                    if guard:
                        try:restored=guard.restored(epoch)
                        except (OSError,ValueError):restored=False
                        if not restored:self.emit('failed',self.web);return
                    self.session_epoch=epoch
                    self.known_ja_auth_cookie=restored_ja
                    self.session_ready=True
                    site=self.session_pending_site;self.session_pending_site=None
                    navigation=getattr(self,'session_pending_navigation',None);self.session_pending_navigation=None
                    if navigation:self.handle(navigation)
                    elif site:self.open_site(site)
                    self.checkpoint_session()
                if not missing:ready();return
                def restored():
                    pending[0]-=1
                    if pending[0]==0:ready()
                for row in missing:
                    properties={Foundation.NSHTTPCookieDomain:row['domain'],Foundation.NSHTTPCookiePath:row['path'],Foundation.NSHTTPCookieName:row['name'],Foundation.NSHTTPCookieValue:row['value'],Foundation.NSHTTPCookieSecure:'TRUE' if row['secure'] else 'FALSE'}
                    if row.get('expires') is not None:properties[Foundation.NSHTTPCookieExpires]=Foundation.NSDate.dateWithTimeIntervalSince1970_(row['expires'])
                    if row.get('http_only'):properties['HttpOnly']='TRUE'
                    cookie=Foundation.NSHTTPCookie.cookieWithProperties_(properties)
                    if cookie is None:restored()
                    else:self.store.httpCookieStore().setCookie_completionHandler_(cookie,restored)
            AppHelper.callAfter(self.store.httpCookieStore().getAllCookies_,apply)
        threading.Thread(target=work,daemon=True).start()

    @staticmethod
    def cookie_rows(cookies):
        from .campus_web_session import campus_domain
        rows=[]
        for c in cookies:
            if not campus_domain(str(c.domain())):continue
            expires=c.expiresDate()
            rows.append({'name':str(c.name()),'domain':str(c.domain()),'path':str(c.path()),'value':str(c.value()),'secure':bool(c.isSecure()),'http_only':bool(c.isHTTPOnly()),'expires':float(expires.timeIntervalSince1970()) if expires is not None else None})
        return rows

    def checkpoint_session(self, completion=None):
        if self.stopping and completion is None:return
        if self.clearing:
            if completion:completion()
            return
        if completion:self.session_cache.invalidate_pending()
        generation=self.session_cache.generation
        login_generation=self.campus_login_generation
        expected_epoch=getattr(self,'session_epoch',None)
        previous_ja=getattr(self,'known_ja_auth_cookie',None)
        def received(cookies):
            rows=self.cookie_rows(cookies)
            def save():
                from .campus_web_session import ja_auth_cookie_value, shared_sso_rows
                try:
                    if expected_epoch is not None and callable(getattr(self.session_cache, 'account_epoch', None)):
                        if self.session_cache.account_epoch() != expected_epoch:
                            AppHelper.callAfter(lambda: completion() if completion else None)
                            return
                except Exception:
                    pass
                if self.campus_login_generation != login_generation or self.clearing or self.stopping:
                    AppHelper.callAfter(lambda: completion() if completion else None)
                    return
                live_ja = ja_auth_cookie_value(rows)
                shared = shared_sso_rows(self.support_root, self.profile, login_generation, cache=self.session_cache)
                shared_ja = ja_auth_cookie_value(shared)
                stale_sso = bool(shared_ja and live_ja != shared_ja and live_ja == previous_ja)
                fresh_sso = bool(live_ja and live_ja != previous_ja and not stale_sso)
                if stale_sso:
                    self.session_cache.save(rows, generation=generation, preserve_existing_sso=True)
                else:
                    self.session_cache.save(rows, generation=generation)
                    if (self.profile == 'default' and generation == self.session_cache.generation
                            and not self.clearing and self.campus_login_generation == login_generation):
                        try:
                            from .campus_sso import CampusSSOService
                            service = CampusSSOService(self.support_root)
                            try: service.capture(rows, generation=login_generation, allow_reenable=fresh_sso)
                            finally: service.close()
                        except Exception: pass
                def saved():
                    if not stale_sso and live_ja and not self.stopping and not self.clearing and self.campus_login_generation == login_generation:
                        self.known_ja_auth_cookie = live_ja
                    if fresh_sso and self.controlled and self.event_stream is not None and not self.stopping and not self.clearing:
                        try:
                            print(json.dumps({'type':'session_updated','site':self.site},ensure_ascii=False),file=self.event_stream,flush=True)
                        except Exception: pass
                    elif stale_sso and not self.stopping and not self.clearing:
                        self.sync_shared_session()
                    if completion:completion()
                    elif not self.stopping and not self.clearing:AppHelper.callLater(3,self.checkpoint_session)
                AppHelper.callAfter(saved)
            threading.Thread(target=save,daemon=True).start()
        self.store.httpCookieStore().getAllCookies_(received)

    def sync_shared_session(self):
        """将同档案其它上下文刚捕获的新 jAccount 会话注入当前隔离 WebView。"""
        if self.stopping or self.clearing or getattr(self, 'session_sync_pending', False):
            return
        if not getattr(self, 'session_ready', False) or self.store is None:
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
            AppHelper.callAfter(apply, rows)
        def finish():
            self.session_sync_pending = False
        def apply(rows):
            if (self.stopping or self.clearing or self.session_generation != generation
                    or self.campus_login_generation != login_generation or not rows):
                finish(); return
            from .campus_web_session import ja_auth_cookie_value
            fresh_ja = ja_auth_cookie_value(rows)
            if not fresh_ja or fresh_ja == getattr(self, 'known_ja_auth_cookie', None):
                finish(); return
            def replace(cookies):
                if (self.stopping or self.clearing or self.session_generation != generation
                        or self.campus_login_generation != login_generation):
                    finish(); return
                values = {row['name']: row['value'] for row in rows}
                matching = [c for c in cookies if str(c.domain()).lstrip('.').lower() == 'jaccount.sjtu.edu.cn'
                            and str(c.path()) == '/' and str(c.name()) in values]
                changed = {str(c.name()) for c in matching if str(c.value()) != values[str(c.name())]}
                prior = [c for c in matching if str(c.name()) in changed]
                def inject():
                    pending = [len(rows)]
                    def done_one():
                        pending[0] -= 1
                        if pending[0] == 0:
                            self.known_ja_auth_cookie = fresh_ja
                            finish()
                            self._after_shared_session_sync()
                    for row in rows:
                        properties = {
                            Foundation.NSHTTPCookieDomain: row['domain'],
                            Foundation.NSHTTPCookiePath: row['path'],
                            Foundation.NSHTTPCookieName: row['name'],
                            Foundation.NSHTTPCookieValue: row['value'],
                            Foundation.NSHTTPCookieSecure: 'TRUE',
                        }
                        if row.get('http_only'):
                            properties['HttpOnly'] = 'TRUE'
                        cookie = Foundation.NSHTTPCookie.cookieWithProperties_(properties)
                        if cookie is None:
                            done_one()
                        else:
                            self.store.httpCookieStore().setCookie_completionHandler_(cookie, done_one)
                if not prior:
                    inject(); return
                remaining = [len(prior)]
                def deleted():
                    remaining[0] -= 1
                    if remaining[0] == 0:
                        inject()
                for cookie in prior:
                    self.store.httpCookieStore().deleteCookie_completionHandler_(cookie, deleted)
            try:
                self.store.httpCookieStore().getAllCookies_(replace)
            except Exception:
                finish()
        threading.Thread(target=read, daemon=True).start()

    def _after_shared_session_sync(self):
        if self.stopping or self.clearing or self.web is None or self.rpc_busy or getattr(self, 'canvas_private_navigation', False):
            return
        if self.web.isLoading():
            return
        url = self.web.URL()
        parts = urlsplit(str(url.absoluteString())) if url else None
        host = (parts.hostname or '') if parts else ''
        if self.site in {'library_seat', 'library_space', 'meeting'}:
            if host == 'jaccount.sjtu.edu.cn':
                self.sso_attempts.pop(self.site, None)
                self.library_auth_probe_url = None
                self.library_identity_terminal = None
                self.web.loadRequest_(Foundation.NSURLRequest.requestWithURL_(Foundation.NSURL.URLWithString_(SITES[self.site][1])))
            elif self.auth == 'needs_login' and host == urlsplit(SITES[self.site][1]).hostname:
                self.sso_attempts.pop(self.site, None)
                self.library_auth_probe_url = None
                self.library_identity_terminal = None
                self.resume_sso(self.web, allow_login=True)
        elif (self.site == 'canvas' or getattr(self, 'is_tab', False)) and host == 'oc.sjtu.edu.cn' and parts and parts.path in {'/login', '/login/canvas'}:
            self.sso_attempts.pop('canvas', None)
            self.resume_sso(self.web)
        elif self.site == 'questionnaire' and host == 'wj.sjtu.edu.cn' and parts and parts.path == '/user/login':
            self.sso_attempts.pop('questionnaire', None)
            self.resume_sso(self.web)
        elif getattr(self, 'is_tab', False) and host == 'jaccount.sjtu.edu.cn':
            self.sso_attempts.pop('canvas', None)
            self.web.reload()
        elif (self.phase == 'authenticating' or self.auth == 'needs_login') and host == 'jaccount.sjtu.edu.cn' and self.site in SITES:
            self.sso_attempts.pop(self.site, None)
            self.web.loadRequest_(Foundation.NSURLRequest.requestWithURL_(Foundation.NSURL.URLWithString_(SITES[self.site][1])))

    def sync_login_generation(self, generation, *, clear_sso_cookies=False):
        if self.stopping or self.clearing or type(generation) is not int or generation < 0:
            return
        changed = generation != self.campus_login_generation
        self.campus_login_generation = generation
        if not changed and not clear_sso_cookies:
            return
        self.known_ja_auth_cookie = None
        self.sso_attempts.clear()
        if not clear_sso_cookies:
            return
        if callable(getattr(self.session_cache, 'invalidate_pending', None)):
            self.session_cache.invalidate_pending()
        if self.store is None:
            return
        def clear_old(cookies):
            if self.stopping or self.clearing:
                return
            targets = [c for c in cookies if str(c.domain()).lstrip('.').lower() == 'jaccount.sjtu.edu.cn'
                       and str(c.path()) == '/' and str(c.name()) in {'JAAuthCookie', 'JATrustCookie'}]
            for cookie in targets:
                self.store.httpCookieStore().deleteCookie_completionHandler_(cookie, lambda: None)
        try:
            self.store.httpCookieStore().getAllCookies_(clear_old)
        except Exception:
            pass

    def resume_sso(self, view, remaining=40, revision=None, *, allow_login=None):
        if revision is not None and revision!=self.sso_revision:return
        if view!=self.web or self.stopping or self.clearing:return
        if getattr(self,'library_sso_refresh_pending',None) is not None:return
        url=str(view.URL().absoluteString()) if view.URL() else ''
        parts=urlsplit(url)
        if self.site in {'library_seat','library_space','meeting'}:
            probe_prefix = 'meeting' if self.site == 'meeting' else 'library'
            if parts.hostname!=urlsplit(SITES[self.site][1]).hostname:return
            if getattr(self,probe_prefix+'_probe_view',view)!=view:
                self.library_auth_probe_url=None;self.auth='unknown'
            if (getattr(self,'library_auth_probe_url',None)==url
                    and getattr(self,probe_prefix+'_probe_view',view)==view):return
            site=self.site;generation=self.session_generation
            navigation=getattr(self,'navigation_generation',0);revision=self.sso_revision
            probe=(generation,navigation,revision,url)
            allow_login=self.sso_attempts.get(site,0)<1 if allow_login is None else allow_login
            terminal=getattr(self,'library_identity_terminal',None) if site!='meeting' else None
            if (not allow_login and type(terminal) is dict
                    and terminal.get('view')==view and terminal.get('page')==probe):return
            if (getattr(self,'library_sso_pending',None)==probe
                    and getattr(self,'library_sso_pending_view',view)==view):
                if allow_login:self.library_sso_auto_pending=probe
                return
            from .campus_web_session import meeting_probe_due, begin_meeting_probe, finish_meeting_probe
            if (not allow_login and not meeting_probe_due(self, prefix=probe_prefix)
                    and getattr(self,probe_prefix+'_probe_page',None)==probe
                    and getattr(self,probe_prefix+'_probe_view',view)==view):return
            self.library_sso_pending=probe
            self.library_sso_pending_view=view
            self.library_sso_auto_pending=None
            if site!='meeting':self.library_identity_terminal=None
            setattr(self,probe_prefix+'_probe_page',probe)
            setattr(self,probe_prefix+'_probe_view',view)
            probe_identity = begin_meeting_probe(self, allow_login, prefix=probe_prefix)
            if site=='meeting' or getattr(self,'probe_started',False):self.emit(self.phase,view)
            from .campus_web_session import LIBRARY_SSO_ENTRY_SCRIPT, MEETING_SSO_ENTRY_SCRIPT, meeting_sso_address
            sso_script = MEETING_SSO_ENTRY_SCRIPT if site == 'meeting' else LIBRARY_SSO_ENTRY_SCRIPT
            def library_checked(result,error,native_timeout=False):
                if getattr(self,'library_sso_pending',None)!=probe:return
                if getattr(self,probe_prefix+'_probe_identity',None) is not probe_identity:return
                self.library_sso_pending=None
                self.library_sso_pending_view=None
                resume_auto=not allow_login and getattr(self,'library_sso_auto_pending',None)==probe
                self.library_sso_auto_pending=None
                current=view.URL()
                if view!=self.web or self.stopping or self.clearing or self.session_generation!=generation or getattr(self,'navigation_generation',0)!=navigation or self.sso_revision!=revision or self.site!=site or not current or str(current.absoluteString())!=url:return
                output={}
                try:output=json.loads(str(result)) if error is None else {};state=output.get('state')
                except (ValueError,AttributeError):state=None
                finish_meeting_probe(self, probe_identity, output if type(output) is dict else {}, error,
                    native_timeout=native_timeout, prefix=probe_prefix)
                if native_timeout or error is not None or state not in {'signed_in','needs_login','continuing','browser_state_failed'}:
                    self.auth='unknown';self.emit(self.phase,view)
                    if site != 'meeting' and resume_auto and self.sso_attempts.get(site,0)<1:
                        self.resume_sso(view,remaining,revision,allow_login=True)
                    return
                if state=='browser_state_failed':
                    self.library_auth_probe_url=None;self.auth='unknown';self.emit('failed',view)
                    return
                if state=='signed_in' and output.get('browser_state_updated') is True:
                    key=(generation,site)
                    if getattr(self,'library_state_reload_key',None)!=key:
                        self.library_state_reload_key=key
                        self.library_auth_probe_url=None;self.auth='unknown'
                        from .campus_web_session import library_reload_proof, expire_library_reload
                        proof = library_reload_proof(self,view,url) if site != 'meeting' else None
                        if proof is not None:self.library_reload_proof = proof
                        try:
                            native_navigation=view.reload()
                            if proof is not None:
                                if native_navigation is None:
                                    self.library_reload_proof=None;self.library_state_reload_key=None
                                    self.emit('failed',view);return
                                proof['navigation']=native_navigation
                                AppHelper.callLater(9,expire_library_reload,self,proof)
                        except Exception:
                            if proof is not None:self.library_reload_proof=None;self.library_state_reload_key=None
                            self.emit('failed',view);return
                        self.emit('opening',view)
                        return
                if state=='continuing' and allow_login:
                    address=output.get('address');target=urlsplit(address) if type(address) is str else None
                    if (meeting_sso_address(address) if site == 'meeting' else target and target.scheme=='https' and target.hostname==parts.hostname and target.port in {None,443} and not target.username and not target.password and target.path=='/authcenter/toLoginPage'):
                        try:view.loadRequest_(Foundation.NSURLRequest.requestWithURL_(Foundation.NSURL.URLWithString_(address)))
                        except Exception:return
                        self.sso_attempts[site]=1
                if state in {'signed_in','needs_login'}:
                    if site!='meeting':self.library_identity_terminal=dict(view=view,page=probe)
                    if state=='needs_login':self.library_state_reload_key=None
                    self.library_auth_probe_url=url if state=='signed_in' else None
                    self.auth=state;self.emit(self.phase,view)
                # 同页面的只读核验完成后，再串行执行被它挡住的自动续跳。
                if resume_auto and state!='signed_in' and self.sso_attempts.get(site,0)<1:
                    self.resume_sso(view,remaining,revision,allow_login=True)
            AppHelper.callLater(9,library_checked,None,None,True)
            try:view.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_(sso_script,{'request':{'allow_login':allow_login}},None,self.automation_world,library_checked)
            except Exception as error:library_checked(None,error)
            return
        if ((self.site == 'canvas' or getattr(self, 'is_tab', False))
                and parts.hostname == 'oc.sjtu.edu.cn'
                and parts.path in {'/login', '/login/canvas'}
                and not getattr(self, 'canvas_private_navigation', False)
                and not getattr(getattr(self, 'canvas_connection', None), 'active', False)
                and self.sso_attempts.get('canvas', 0) < 1
                and getattr(self, 'known_ja_auth_cookie', None)):
            self.sso_attempts['canvas'] = 1
            self.sso_last_attempt['canvas'] = time.monotonic()
            try:
                view.loadRequest_(Foundation.NSURLRequest.requestWithURL_(
                    Foundation.NSURL.URLWithString_('https://oc.sjtu.edu.cn/login/openid_connect')))
            except Exception:
                pass
            return
        if self.site!='questionnaire':return
        if parts.hostname!='wj.sjtu.edu.cn' or parts.path not in {'/','/questionnaire/list','/user/login'} or self.sso_attempts.get(self.site,0)>=1:return
        if self.sso_scan_pending:return
        # SPA 路由和按钮可能晚于 didFinish；只有真正点击才消耗一次登录尝试。
        revision=self.sso_revision;self.sso_scan_pending=True
        def again():
            if revision!=self.sso_revision:return
            self.sso_scan_pending=False
            if remaining>0:AppHelper.callLater(.5,self.resume_sso,view,remaining-1,revision)
        if parts.path!='/user/login':again();return
        from .campus_web_session import SSO_ENTRY_SCRIPT
        def completed(clicked,error):
            if revision!=self.sso_revision:return
            self.sso_scan_pending=False
            if self.stopping or self.clearing:return
            if error is None and str(clicked)=='true':
                self.sso_attempts[self.site]=1;self.sso_last_attempt[self.site]=time.monotonic()
            elif remaining>0:AppHelper.callLater(.5,self.resume_sso,view,remaining-1,revision)
        view.evaluateJavaScript_inFrame_inContentWorld_completionHandler_(SSO_ENTRY_SCRIPT,None,self.automation_world,completed)

    def poll_cloud_token(self):
        if self.stopping or self.clearing: self.cloud_cookie_polling=False;return
        def received(cookies):
            if self.stopping or self.clearing:return
            for cookie in cookies:
                if str(cookie.name()) != 'USER_TOKEN' or str(cookie.domain()).lstrip('.') != 'pan.sjtu.edu.cn' or str(cookie.path()) != '/':continue
                from urllib.parse import unquote
                token=unquote(str(cookie.value()))
                if not token or len(token)>4096:continue
                digest=hashlib.sha256(token.encode()).digest()
                # 仅私有父子管道传递；不进入状态、工具结果、日志或网页脚本。
                if digest != self.cloud_cookie_digest or time.monotonic()-self.cloud_cookie_last_emit > 60:
                    self.cloud_cookie_digest=digest
                    self.cloud_cookie_last_emit=time.monotonic()
                    print(json.dumps({'type':'cloud_token','credential':token}),file=self.event_stream,flush=True)
            AppHelper.callLater(3,self.poll_cloud_token)
        self.store.httpCookieStore().getAllCookies_(received)

    def mount(self, rect, visible, detached, lease_ms=None, viewport=None, fit_content=False):
        # 旧客户端detached仍按嵌入处理；独立窗口不能被迟到的侧栏心跳覆盖。
        if self.stopping:return
        if getattr(self,'surface_mode','embedded') != 'embedded':return
        self.mount_lease_token += 1
        if self.window is not None:self.window.orderOut_(None)
        scroll=self.host_container
        parent=self.host_parent
        fitted=clipped_scaled_rect(rect,viewport,parent.bounds().size.width,parent.bounds().size.height) if visible and parent is not None else None
        if fitted is None:
            scroll.setHidden_(True);self.placement='hidden'
        else:
            if scroll.superview() != parent:
                scroll.removeFromSuperview();parent.addSubview_(scroll)
            else:
                subviews = parent.subviews() if hasattr(parent, 'subviews') else None
                if subviews and subviews[-1] != scroll:
                    parent.addSubview_(scroll)
            scroll.setAutoresizingMask_(0)
            height=parent.bounds().size.height
            x,top,width,view_height=fitted
            y=top if parent.isFlipped() else height-top-view_height
            scroll.fit_content=fit_content
            scroll.setHasHorizontalScroller_(not fit_content)
            scroll.setFrame_(Foundation.NSMakeRect(x,y,width,view_height))
            scroll.resizeSubviewsWithOldSize_(scroll.frame().size)
            scroll.setHidden_(False);self.placement='embedded'
            if fit_content and self.phase in {'loaded','authenticating'}:self.prepare_guided_page(self.web)
            if lease_ms is not None:
                AppHelper.callLater(lease_ms / 1000, self.expire_mount_lease, self.mount_lease_token)
        self.emit(self.phase,self.web)
        if not self.probe_started:self.probe_started=True;AppHelper.callLater(1,self.probe_status)

    def prepare_guided_page(self, view):
        scroll=getattr(self,'host_container',None)
        if view != self.web or scroll is None or not getattr(scroll,'fit_content',False):return
        current=view.URL();location=str(current.absoluteString()) if current else ''
        if self.phase not in {'loaded','authenticating'} or view.isLoading() or getattr(self,'guided_prepared_url',None)==location:return
        generation=self.session_generation
        self.guided_prepared_url=location
        scroll.fit_reference_width=1060
        scroll.resizeSubviewsWithOldSize_(scroll.frame().size)
        def measured(result,error):
            latest=view.URL()
            if self.stopping or self.clearing or self.session_generation!=generation or error is not None or latest is None or str(latest.absoluteString())!=location or not getattr(scroll,'fit_content',False):return
            try:reference=max(1060,float(result))
            except (TypeError,ValueError):return
            if not 1060<=reference<=10000:return
            scroll.fit_reference_width=reference
            scroll.resizeSubviewsWithOldSize_(scroll.frame().size)
            parts=urlsplit(location)
            if parts.hostname=='oc.sjtu.edu.cn' and parts.path=='/profile/settings' and parts.fragment=='access_tokens_holder':
                view.evaluateJavaScript_inFrame_inContentWorld_completionHandler_(CANVAS_ACCESS_SECTION_SCRIPT,None,self.automation_world,lambda result,error:None)
        view.evaluateJavaScript_inFrame_inContentWorld_completionHandler_(OFFICIAL_PAGE_WIDTH_SCRIPT,None,self.automation_world,measured)

    def expire_mount_lease(self, token):
        # 只隐藏失联侧栏；保留同一 WebKit、页面、草稿与登录态供重新挂载。
        if not self.stopping and token == self.mount_lease_token and self.placement == 'embedded':
            self.hide_primary()

    def probe_status(self):
        if self.stopping:return
        if getattr(self, 'is_tab', False):
            if not self.clearing and self.web is not None and self.phase in {'loaded', 'authenticating'}:
                self.emit(self.phase, self.web)
            AppHelper.callLater(2, self.probe_status); return
        if self.site in {'library_seat','library_space','meeting'}:
            if not self.clearing and not self.rpc_busy and self.phase in {'loaded','authenticating'}:self.resume_sso(self.web,allow_login=False)
            AppHelper.callLater(2,self.probe_status);return
        if self.site == 'canvas':
            from .canvas_web_auth import CANVAS_SESSION_PROBE
            url = self.web.URL()
            location = str(url.absoluteString()) if url else ''
            generation = self.session_generation
            def canvas_completed(result, error):
                if self.stopping:return
                latest = self.web.URL()
                stable = (not self.clearing and self.session_generation == generation and self.site == 'canvas'
                    and latest is not None and str(latest.absoluteString()) == location and not self.web.isLoading())
                if stable and error is None:
                    self.record_canvas_probe(result)
                    self.auth = 'signed_in' if result is True else 'needs_login' if result is False else 'unknown'
                    self.emit(self.phase, self.web)
                AppHelper.callLater(2, self.probe_status)
            if self.phase != 'loaded' or self.web.isLoading() or urlsplit(location).hostname != 'oc.sjtu.edu.cn':
                self.record_canvas_probe(None)
                AppHelper.callLater(2, self.probe_status); return
            self.web.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_(
                CANVAS_SESSION_PROBE, {}, None, self.automation_world, canvas_completed)
            return
        def completed(result,error):
            if self.stopping:return
            if error is None:
                try:
                    value=json.loads(str(result));self.auth=value.get('auth','unknown');self.quality=value.get('quality',{});self.emit(self.phase,self.web)
                except (ValueError,TypeError):pass
            AppHelper.callLater(2,self.probe_status)
        if self.phase=='authenticating':self.auth='needs_login';self.emit(self.phase,self.web)
        source=self.automation_source.replace('CAMPUS_ARGS',json.dumps({'operation':'status'}))
        self.web.evaluateJavaScript_inFrame_inContentWorld_completionHandler_(source,None,self.automation_world,completed)

    def hide_primary(self):
        # 关闭受主应用管理的窗口仅隐藏，保留WebKit页面、草稿与会话Cookie。
        if self.window is not None:self.window.orderOut_(None)
        self.mount_lease_token += 1
        if self.host_container:self.host_container.setHidden_(True)
        self.placement="hidden"
        self.emit(self.phase, self.web)

    def show_primary(self):
        if self.controlled:
            # 后台打开、SSO恢复与API任务不抢占用户界面，也不重新显示已关闭的侧栏。
            self.emit(self.phase,self.web)
            return
        if self.host_container:self.host_container.setHidden_(False)
        self.placement='detached'
        self.window.makeKeyAndOrderFront_(None)
        AppKit.NSApp.activateIgnoringOtherApps_(True)
        self.emit(self.phase,self.web)

    def refresh_library_sso(self, view):
        """显式恢复前只注入仍在有效期内的共享主账户 Cookie；不续期或清业务数据。"""
        if getattr(self,'library_sso_refresh_pending',None) is not None:return
        from .campus_web_session import saved_sso_rows
        identity=object();self.library_sso_refresh_pending=identity
        self.library_shared_cookie_restore='pending'
        generation=self.session_generation;navigation=self.navigation_generation;revision=self.sso_revision
        site=self.site;profile=self.profile;login_generation=self.campus_login_generation
        url=str(view.URL().absoluteString())
        def current():
            active=view.URL()
            return (self.library_sso_refresh_pending is identity and not self.stopping and not self.clearing
                and view==self.web and self.session_generation==generation and self.navigation_generation==navigation
                and self.sso_revision==revision and self.site==site and self.profile==profile
                and self.campus_login_generation==login_generation and active and str(active.absoluteString())==url)
        def finished(result):
            if self.library_sso_refresh_pending is not identity:return
            valid=current();self.library_sso_refresh_pending=None
            if not valid:return
            self.library_shared_cookie_restore=result
            self.resume_sso(view)
        def apply(rows):
            if not current():finished('failed');return
            if not rows:finished('not_available');return
            # 读取期间改号/清登录/替换中央记录时，旧任务不能覆盖新账户。
            if saved_sso_rows(self.support_root,profile,login_generation)!=rows:
                finished('failed');return
            def inject():
                pending=[len(rows)]
                def injected():
                    pending[0]-=1
                    if pending[0]==0:finished('injected')
                try:
                    for row in rows:
                        if not current():finished('failed');return
                        properties={Foundation.NSHTTPCookieDomain:row['domain'],Foundation.NSHTTPCookiePath:row['path'],
                            Foundation.NSHTTPCookieName:row['name'],Foundation.NSHTTPCookieValue:row['value'],
                            Foundation.NSHTTPCookieSecure:'TRUE'}
                        if row.get('http_only'):properties['HttpOnly']='TRUE'
                        cookie=Foundation.NSHTTPCookie.cookieWithProperties_(properties)
                        if cookie is None:finished('failed');return
                        self.store.httpCookieStore().setCookie_completionHandler_(cookie,injected)
                except Exception:finished('failed')
            def replace(cookies):
                if not current() or saved_sso_rows(self.support_root,profile,login_generation)!=rows:
                    finished('failed');return
                # host-only 与带点 domain Cookie 可能并存；只删除将被同名新 SSO Cookie 替代的旧行。
                values={row['name']:row['value'] for row in rows}
                matching=[cookie for cookie in cookies if str(cookie.domain()).lstrip('.')=='jaccount.sjtu.edu.cn'
                    and str(cookie.path())=='/' and str(cookie.name()) in values]
                changed={str(cookie.name()) for cookie in matching if str(cookie.value())!=values[str(cookie.name())]}
                prior=[cookie for cookie in matching if str(cookie.name()) in changed]
                remaining=[len(prior)]
                def deleted():
                    remaining[0]-=1
                    if remaining[0]==0:inject()
                try:
                    if not prior:inject();return
                    for cookie in prior:
                        if not current():finished('failed');return
                        self.store.httpCookieStore().deleteCookie_completionHandler_(cookie,deleted)
                except Exception:finished('failed')
            try:self.store.httpCookieStore().getAllCookies_(replace)
            except Exception:finished('failed')
        def read():
            try:rows=saved_sso_rows(self.support_root,profile,login_generation)
            except Exception:rows=[]
            AppHelper.callAfter(apply,rows)
        AppHelper.callLater(5,finished,'timeout')
        try:threading.Thread(target=read,daemon=True).start()
        except Exception:finished('failed')

    def open_site(self, site):
        if getattr(self, 'context', None) is not None and site != self.context:
            self.emit(self.phase, self.web)
            return
        self.cancel_canvas_connection()
        if self.clearing: return
        if not self.session_ready:
            self.session_pending_site=site
            if self.phase in {'closed', 'failed'}: self.phase='opening'
            self.show_primary();return
        if site not in SITES:
            from .campus_web import is_browser_tab as _is_tab
            if _is_tab(site):
                self.site = site
                self.show_primary()
            return
        if self.site == site and self.web.URL() is not None and self.phase in {'opening','loaded','authenticating'}:
            # 显式打开同一业务允许恢复后来过期的会话；周期探测仍只读，不循环续跳。
            recover = (site in {'library_seat','library_space','meeting'} and self.phase == 'loaded'
                and urlsplit(str(self.web.URL().absoluteString())).hostname == urlsplit(SITES[site][1]).hostname)
            if recover:
                self.sso_attempts.pop(site,None)
                self.library_auth_probe_url=None
                self.library_state_reload_key=None
                self.library_reload_proof=None
                self.library_identity_terminal=None
                self.auth='unknown'
            self.show_primary()
            if recover:
                if (site in {'library_seat','library_space'} and getattr(self,'profile',None)=='default'
                        and getattr(self,'support_root',None) is not None):
                    # 同页一次恢复重新读取中央会话，已过期记录仍由 saved_sso_rows 拒绝。
                    if getattr(self,'library_sso_refresh_pending',None) is None:
                        self.sso_revision+=1
                    self.refresh_library_sso(self.web)
                else:self.resume_sso(self.web)
            return
        self.site=site
        self.phase='opening'
        self.library_reload_proof=None
        self.sso_revision+=1;self.sso_scan_pending=False
        self.sso_attempts.pop(site,None)
        for window,address,picker in self.views.values():
            if picker is not None: picker.selectItemAtIndex_(tuple(SITES).index(site))
        self.web.loadRequest_(Foundation.NSURLRequest.requestWithURL_(Foundation.NSURL.URLWithString_(SITES[site][1])))
        self.show_primary()

    def record_canvas_probe(self, result):
        # This is a bounded projection, never an address, body, title or credential.
        if self.profile != 'default': return
        from .campus_web import CANVAS_PROBE_FAILURE_STAGES
        url = self.web.URL() if self.web is not None else None
        parts = urlsplit(str(url.absoluteString())) if url else None
        host = parts.hostname if parts else ''
        try:
            window = self.web.window() if self.web is not None else None
            visible = bool(window is not None and window.isVisible()
                and not self.web.isHiddenOrHasHiddenAncestor())
        except Exception: visible = False
        stage = getattr(self, 'canvas_probe_stage', 'none')
        if stage not in CANVAS_PROBE_FAILURE_STAGES: stage = 'native_error'
        value = dict(probe=result if type(result) is bool else None,
            loaded=bool(self.phase == 'loaded' and self.web is not None and not self.web.isLoading()),
            https=bool(parts is not None and parts.scheme == 'https'),
            host='canvas' if host == 'oc.sjtu.edu.cn' else 'jaccount' if host == 'jaccount.sjtu.edu.cn' else 'other',
            at_account_settings=bool(parts is not None and parts.path == '/profile/settings'),
            has_query=bool(parts is not None and parts.query),
            has_fragment=bool(parts is not None and parts.fragment),
            mounted=bool(self.placement == 'embedded'), visible=visible, failure_stage=stage)
        if value == getattr(self, 'latest_canvas_probe', None): return
        self.latest_canvas_probe = value
        if self.controlled:
            print(json.dumps({'type': 'canvas_probe', 'probe': value}), file=self.event_stream, flush=True)

    def cancel_canvas_connection(self):
        connection = getattr(self, 'canvas_connection', None)
        if connection is not None: connection.cancel()

    def connect_canvas(self, value):
        from .canvas_web_auth import (CANVAS_ORIGIN, CANVAS_HOME, CANVAS_SESSION_PROBE,
            CanvasWebAuth, CanvasWebConnection, connection_result, validate_session_url)
        identity = value.get('request_id')
        if type(identity) is not str or len(identity) != 32 or any(c not in '0123456789abcdef' for c in identity): return
        def reply(result):
            result = connection_result(result.get('status'), reused=result.get('reused'))
            stage = getattr(self, 'canvas_probe_stage', 'none')
            if result['status'] == 'signed_in': self.canvas_probe_stage = 'none'
            elif result['status'] == 'needs_login':
                self.canvas_probe_stage = 'settings_timeout' if stage == 'settings_probe' else 'session_timeout'
            elif result['status'] == 'cancelled': self.canvas_probe_stage = 'cancelled'
            elif result['status'] not in {'opening', 'busy'}:
                self.canvas_probe_stage = 'exchange_rejected' if stage == 'exchange' else 'native_error'
            if result['status'] not in {'opening', 'busy'}:
                self.canvas_private_navigation = False
            if result['status'] == 'signed_in':
                self.auth = 'signed_in'; self.canvas_private_navigation = False
            elif result['status'] not in {'opening', 'busy', 'cancelled'}: self.auth = 'needs_login'
            last_probe = getattr(self, 'latest_canvas_probe', None) or {}
            self.record_canvas_probe(True if result['status'] == 'signed_in' else last_probe.get('probe'))
            print(json.dumps({'type': 'canvas_connection', 'request_id': identity, 'result': result}),
                file=self.event_stream, flush=True)
            if not self.stopping and not self.clearing: self.emit(self.phase, self.web)
        if self.profile != 'default': reply(connection_result('unsupported')); return
        if self.stopping or self.clearing: reply(connection_result('cancelled')); return
        existing = getattr(self, 'canvas_connection', None)
        if existing is not None and existing.active: reply(connection_result('busy')); return
        self.site = 'canvas'; self.sso_revision += 1
        self.canvas_probe_stage = 'existing_probe'
        generation = self.session_generation
        connection = None
        def current():
            return (not self.stopping and not self.clearing and self.profile == 'default'
                and self.site == 'canvas' and self.session_generation == generation
                and connection is not None and self.canvas_connection is connection and not connection.finished)
        def navigate(url, private):
            if not current(): return
            if private: validate_session_url(url)
            elif url != CANVAS_HOME: raise ValueError('fixed Canvas target required')
            if private: self.canvas_probe_stage = 'session_probe'
            elif self.canvas_probe_stage != 'existing_probe': self.canvas_probe_stage = 'settings_probe'
            self.canvas_private_navigation = private
            self.phase = 'opening'; self.auth = 'unknown'
            self.web.loadRequest_(Foundation.NSURLRequest.requestWithURL_(Foundation.NSURL.URLWithString_(url)))
            self.record_canvas_probe(None)
            self.emit('opening', self.web)
        def probe(completed):
            if not current(): completed(None); return
            url = self.web.URL()
            parts = urlsplit(str(url.absoluteString())) if url else None
            if self.phase in {'opening', 'closed'} or self.web.isLoading():
                self.record_canvas_probe(None); completed(None); return
            if parts is None or parts.scheme != 'https' or parts.hostname != 'oc.sjtu.edu.cn':
                self.record_canvas_probe(False); completed(False); return
            if self.phase != 'loaded':
                self.record_canvas_probe(None); completed(None); return
            def verified(result, error):
                if not current(): completed(None); return
                latest = self.web.URL()
                latest_parts = urlsplit(str(latest.absoluteString())) if latest else None
                stable = current() and not self.web.isLoading() and latest_parts == parts
                self.record_canvas_probe(result if stable and error is None and type(result) is bool else None)
                if stable and error is None and result is True and (parts.path not in {'/', '/dashboard'} or parts.query or parts.fragment):
                    navigate(CANVAS_HOME, False)
                    completed(None)
                    return
                completed(result if stable and error is None and type(result) is bool else None)
            self.web.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_(
                CANVAS_SESSION_PROBE, {}, None, self.automation_world, verified)
        def background(work, completed):
            self.canvas_probe_stage = 'exchange'
            self.record_canvas_probe(None)
            def run():
                outcome = work()
                AppHelper.callAfter(completed, outcome)
            threading.Thread(target=run, name='sjtu-canvas-session', daemon=True).start()
        connection = CanvasWebConnection(auth=CanvasWebAuth(), probe=probe,
            navigate=navigate, schedule=AppHelper.callLater, background=background,
            current=current, publish=reply)
        self.canvas_connection = connection
        connection.start()

    def clear(self, *, clear_account_session=True):
        self.cancel_canvas_connection()
        if self.clearing: return
        self.clearing=True;self.sso_revision+=1;self.sso_scan_pending=False;self.session_generation+=1
        if clear_account_session:self.session_cache.clear()
        self.emit('clearing',self.web)
        for view in tuple(self.views): view.stopLoading();view.loadHTMLString_baseURL_('',None)
        def done():
            self.clearing=False;self.emit('cleared',self.web);self.shutdown()
        self.store.removeDataOfTypes_modifiedSince_completionHandler_(WebKit.WKWebsiteDataStore.allWebsiteDataTypes(),Foundation.NSDate.dateWithTimeIntervalSince1970_(0),done)

    def automation(self, value):
        identity = value.get('request_id'); arguments = value.get('arguments')
        if type(identity) is not str or len(identity) != 32 or type(arguments) is not dict: return
        owns_busy = replied = False
        def reply(result):
            nonlocal owns_busy, replied
            if replied:
                return
            replied = True
            if owns_busy:
                self.rpc_busy = False
                owns_busy = False
            print(json.dumps({'request_id':identity,'result':result},ensure_ascii=False),file=self.event_stream,flush=True)
        if self.site == 'canvas':
            from .canvas_web_auth import canvas_address_is_private
            current_url = self.web.URL()
            address = str(current_url.absoluteString()) if current_url else ''
            if getattr(self, 'canvas_private_navigation', False) or canvas_address_is_private(address):
                reply({'status': 'needs_login', 'instruction': 'Canvas 登录连接尚未完成，请等待账户设置页就绪。'})
                return
        if self.rpc_busy or self.clearing or value.get('site') != self.site or self.site not in SITES:
            reply({'error':'网页正在处理其他操作，请重新读取。','category':'conflict'});return
        url = self.web.URL()
        host = urlsplit(str(url.absoluteString())).hostname if url else ''
        allowed_host = urlsplit(SITES[self.site][1]).hostname
        generic=self.site=='web' and navigation_kind(str(url.absoluteString()) if url else '') in {'campus','external'}
        if self.phase != 'loaded':
            if self.phase == 'authenticating' and host == 'jaccount.sjtu.edu.cn':
                reply({'status':'needs_login','instruction':'请在官方登录页完成认证。'})
            else:
                reply({'error':'官方页面正在加载，稍后自动重试。','category':'not_ready','retryable':True})
            return
        if not generic and host != allowed_host:
            reply({'status':'needs_login','instruction':'请在官方登录页手动完成认证，再读取指定平台。'});return
        if self.site=='web' and arguments.get('operation') in {'survey_request','survey_view'}:
            reply({'error':'问卷API只在交大问卷平台执行。','category':'invalid_params'});return
        if arguments.get('operation') == 'transcription_request':
            if self.site != 'transcribe':
                reply({'error': '转录查询只能在交大转录平台执行。', 'category': 'invalid_params'}); return
            self.rpc_busy = True
            owns_busy = True
            generation, navigation = self.session_generation, self.navigation_generation
            source = Path(__file__).with_name('sjtu_transcription_transport.js').read_text(encoding='utf-8')
            def transcription_completed(result, error):
                current_url = self.web.URL()
                current = urlsplit(str(current_url.absoluteString())) if current_url else None
                if (self.stopping or self.clearing or self.session_generation != generation or
                        self.navigation_generation != navigation or self.site != 'transcribe' or
                        current is None or current.scheme != 'https' or current.netloc != 'translate.sjtu.edu.cn'):
                    reply({'error': '转录页面或会话已变化，请重新查询。', 'category': 'cancelled'}); return
                if error is not None:
                    reply({'error': '交大转录原生查询未完成。', 'category': 'network_error'}); return
                try:
                    output = json.loads(str(result))
                    if type(output) is not dict:
                        raise ValueError()
                except (TypeError, ValueError):
                    output = {'error': '交大转录返回格式无效。', 'category': 'invalid_response'}
                if output.get('status') == 'needs_login' or output.get('category') == 'authentication':
                    self.auth = 'needs_login'; self.emit(self.phase, self.web)
                elif output.get('auth_verified') is True:
                    self.auth = 'signed_in'; self.emit(self.phase, self.web)
                reply(output)
            self.web.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_(
                source, {'request': dict(arguments, request_id=identity)}, None, self.automation_world, transcription_completed)
            return
        if arguments.get('operation') in {'facilities_request', 'facilities_booking_request', 'library_request'}:
            if (arguments.get('operation') == 'library_request' and self.site != 'library_seat' or
                    self.site not in {'library_seat', 'library_space', 'meeting'} or self.site == 'library_seat' and arguments.get('operation') not in {'facilities_booking_request', 'library_request'}):
                reply({'error': '业务查询只能在对应官方平台执行。', 'category': 'invalid_params'}); return
            self.rpc_busy = True
            owns_busy = True
            generation = self.session_generation
            navigation = self.navigation_generation
            site = self.site
            source_name = ('campus_library_transport.js' if arguments.get('operation') == 'library_request' else
                           'campus_facilities_booking_transport.js' if arguments.get('operation') == 'facilities_booking_request' else 'campus_facilities_transport.js')
            source = Path(__file__).with_name(source_name).read_text(encoding='utf-8')
            def facilities_completed(result, error):
                current_url = self.web.URL()
                current_address = urlsplit(str(current_url.absoluteString())) if current_url else None
                current_host = current_address.hostname if current_address else ''
                if (arguments.get('operation') == 'facilities_request' and site == 'library_space'
                        and self.navigation_generation != navigation and not self.stopping and not self.clearing
                        and self.session_generation == generation and self.site == site
                        and current_address and current_address.scheme == 'https' and current_host == allowed_host):
                    reply({'error': '图书馆空间页面导航已变化，请重新读取。',
                           'category': 'navigation_changed', 'retryable': True}); return
                if self.stopping or self.clearing or self.session_generation != generation or self.navigation_generation != navigation or self.site != site or current_host != allowed_host:
                    reply({'error': '校园会话或页面已变化，请重新读取。', 'category': 'cancelled'}); return
                if error is not None:
                    reply({'error': '校园业务传输未完成。', 'category': 'network_error'}); return
                try: output = json.loads(str(result))
                except (TypeError, ValueError): output = {'error': '校园业务结果无效。', 'category': 'invalid_response'}
                if type(output) is dict and (output.get('status')=='needs_login' or output.get('category')=='authentication'):
                    self.auth='needs_login';self.library_auth_probe_url=None;self.emit(self.phase,self.web)
                elif type(output) is dict and output.get('auth_verified') is True:
                    self.auth='signed_in';self.library_auth_probe_url=str(current_url.absoluteString());self.emit(self.phase,self.web)
                reply(output)
            self.web.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_(
                source, {'request': dict(arguments, transport_request_id=identity) if arguments.get('operation') in {'facilities_booking_request', 'library_request'} else dict(arguments, request_id=identity)}, None, self.automation_world, facilities_completed)
            return
        if arguments.get('operation') == 'shuiyuan_request':
            if self.site != 'community':
                reply({'error': '水源API只在水源社区平台执行。', 'category': 'invalid_params'}); return
            self.rpc_busy = True
            owns_busy = True
            generation = self.session_generation
            source = Path(__file__).with_name('shuiyuan_transport.js').read_text(encoding='utf-8')
            def shuiyuan_completed(result, error):
                current_url = self.web.URL()
                current_host = urlsplit(str(current_url.absoluteString())).hostname if current_url else ''
                if self.stopping or self.clearing or self.session_generation != generation or self.site != 'community' or current_host != 'shuiyuan.sjtu.edu.cn':
                    reply({'error': '水源会话或页面已变化，请重新读取。', 'category': 'cancelled'}); return
                if error is not None:
                    reply({'error': '水源原生传输未完成。', 'category': 'network_error'}); return
                try: output = json.loads(str(result))
                except (TypeError, ValueError): output = {'error': '水源传输结果无效。', 'category': 'invalid_response'}
                reply(output)
            self.web.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_(
                source, {'request': dict(arguments, request_id=identity)}, None, self.automation_world, shuiyuan_completed)
            return
        if arguments.get('operation') == 'survey_view':
            qid=arguments.get('questionnaire_id');surface=arguments.get('surface')
            if self.site!='questionnaire' or type(qid) is not int or not 0<qid<2**31 or surface not in {'edit','fill'}:
                reply({'error':'问卷页面参数无效。','category':'invalid_params'});return
            # 填写地址由元数据回读确定，不接受模型或本机客户端提交任意网址。
            if surface=='edit':
                target='https://wj.sjtu.edu.cn/questionnaire/edit/'+str(qid)
                self.emit('opening',self.web)
                self.web.loadRequest_(Foundation.NSURLRequest.requestWithURL_(Foundation.NSURL.URLWithString_(target)))
                reply({'status':'dispatched'});return
            source=Path(__file__).with_name('campus_questionnaire_transport.js').read_text(encoding='utf-8')
            self.rpc_busy=True
            owns_busy=True
            def show_fill(result,error):
                import re
                try:
                    data=json.loads(str(result))['data'];alias=data['alias']
                    if data.get('id')!=qid or data.get('status')!=1 or not re.fullmatch(r'[A-Za-z0-9_-]+',alias):raise ValueError()
                    self.emit('opening',self.web)
                    self.web.loadRequest_(Foundation.NSURLRequest.requestWithURL_(Foundation.NSURL.URLWithString_('https://wj.sjtu.edu.cn/q/'+alias)))
                except Exception:reply({'error':'问卷填写链接尚未可用。','category':'verification'});return
                reply({'status':'dispatched'})
            self.web.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_(source,{'request':{'action':'metadata','questionnaire_id':qid}},None,self.automation_world,show_fill)
            return
        if arguments.get('operation') == 'export':
            try: reply(self.exports.read(arguments.get('export_ref'),arguments.get('offset',0)))
            except Exception: reply({'error':'导出文件无法读取，请检查格式或重新导出。'})
            return
        self.rpc_busy = True
        owns_busy = True
        if arguments.get('operation') == 'survey_request':
            source=Path(__file__).with_name('campus_questionnaire_transport.js').read_text(encoding='utf-8')
            def completed(result,error):
                if error is not None: reply({'error':'问卷原生传输未完成。','category':'execution'});return
                try:output=json.loads(str(result))
                except (TypeError,ValueError):output={'error':'问卷传输未返回结构化结果。','category':'protocol'}
                reply(output)
            self.web.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_(source,{'request':arguments},None,self.automation_world,completed)
            return
        source = self.automation_source.replace('CAMPUS_ARGS',json.dumps(arguments,ensure_ascii=True))
        def finished(result, error):
            if error is not None:
                reply({'error':'网页读取或操作失败，请重新读取页面。'});return
            try: output=json.loads(str(result))
            except (TypeError,ValueError): output={'error':'网页未返回结构化结果。'}
            output['exports'] = self.exports.list()
            reply(output)
        self.web.evaluateJavaScript_inFrame_inContentWorld_completionHandler_(source,None,self.automation_world,finished)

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

    def handle(self, value):
        if not self.accepts_context(value):
            identity = value.get('request_id')
            if identity:
                print(json.dumps({'request_id': identity, 'result': {'status': 'failed',
                    'verified': False, 'submitted': False, 'category': 'conflict',
                    'message': '业务请求不属于当前网页上下文。'}}, ensure_ascii=False), file=self.event_stream, flush=True)
            return
        if value.get('command') == 'canvas_connect':
            if self.stopping or self.clearing:
                self.connect_canvas(value); return
            if not self.session_ready:
                AppHelper.callLater(.2, self.handle, value); return
            self.connect_canvas(value); return
        if value.get('command') in {'open', 'navigate', 'clear'}:
            self.cancel_canvas_connection()
        if value.get('command') == 'automation_cancel':
            identity = value.get('request_id')
            if type(identity) is str and len(identity) == 32 and all(c in '0123456789abcdef' for c in identity):
                source = 'globalThis.__sjtuShuiyuanReads?.get(request_id)?.abort(); globalThis.__sjtuFacilitiesReads?.get(request_id)?.abort();'
                self.web.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_(
                    source, {'request_id': identity}, None, self.automation_world, lambda *_: None)
            return
        if value.get('command') == 'download':
            if not self.session_ready:
                AppHelper.callLater(.2,self.handle,value);return
            self.downloads.begin(value)
        elif value.get('command') in {'school_model_cookies', 'transcription_cookies'}:
            if not self.session_ready:
                AppHelper.callLater(.2, self.handle, value)
                return
            if self.stopping or self.clearing:return
            if value['command'] == 'transcription_cookies':
                from .sjtu_transcription import COOKIE_DOMAINS
            else:
                from .school_model_protocol import COOKIE_DOMAINS
            def received(cookies):
                if self.stopping or self.clearing:return
                rows = [r for r in self.cookie_rows(cookies) if r['domain'].lstrip('.') in COOKIE_DOMAINS]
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
                    if not self.stopping and not self.clearing:
                        print(json.dumps({'type': value['command'], 'request_id': value.get('request_id'), 'cookies': list(merged.values())}), file=self.event_stream, flush=True)
                threading.Thread(target=emit_with_shared, daemon=True).start()
            self.store.httpCookieStore().getAllCookies_(received)
        elif value.get('command') == 'sync_session':
            self.sync_shared_session()
        elif value.get('command') == 'sync_login_generation':
            self.sync_login_generation(value.get('generation'), clear_sso_cookies=bool(value.get('clear_sso_cookies')))
        elif value.get('command') == 'present':
            self.present_surface(value.get('mode'))
        elif value.get('command') == 'mount':
            self.mount(value['rect'],value['visible'],value['detached'],value.get('lease_ms'),value.get('viewport'),value.get('fit_content',False))
            if getattr(self,'surface_mode','embedded') == 'embedded' and value['visible'] and self.web.URL() is None and value['site'] in SITES:self.open_site(value['site'])
        elif value.get('command') == 'navigate':
            if not self.session_ready:
                previous_pending = getattr(self, 'session_pending_navigation', None)
                previous_id = previous_pending.get('request_id') if type(previous_pending) is dict else None
                if previous_id:
                    print(json.dumps({'request_id':previous_id,'result':{'status':'superseded','site':self.site}}),file=self.event_stream,flush=True)
                self.phase = 'opening'
                self.session_pending_navigation=value
                return
            action=value.get('action')
            identity=value.get('request_id')
            if getattr(self,'pending_navigation',None):
                print(json.dumps({'request_id':self.pending_navigation,'result':{'status':'superseded','site':self.site}}),file=self.event_stream,flush=True)
            self.pending_navigation=identity
            if action in {'back','forward'} and not (self.web.canGoBack() if action=='back' else self.web.canGoForward()):
                self.pending_navigation=None
                self.emit('loaded' if self.web.URL() else 'closed',self.web)
                if identity:print(json.dumps({'request_id':identity,'result':{'status':'no_history','site':self.site,'navigation':{'can_go_back':bool(self.web.canGoBack()),'can_go_forward':bool(self.web.canGoForward())},'instruction':'没有可用历史记录，可用url直接导航到已知网址。'}}),file=self.event_stream,flush=True)
                return
            same_document=False
            if action=='url':
                target,site=address_target(value.get('url'),'web' if getattr(self,'is_tab',False) else value.get('site',self.site))
                current=self.web.URL()
                before=str(current.absoluteString()) if current else ''
                same_document=(self.phase=='loaded' and bool(before) and not self.web.isLoading() and
                    urlsplit(before)._replace(fragment='')==urlsplit(target)._replace(fragment=''))
                if same_document:
                    # 片段导航可能没有 didStart/didFinish，先废止旧路由的异步身份和业务回调。
                    self.navigation_generation+=1
                    self.library_auth_probe_url=None
                    session=self.session_generation;navigation=self.navigation_generation
                if getattr(self, 'context', None) is None:self.site=site
            self.emit('opening',self.web)
            before_item=self.web.backForwardList().currentItem()
            target_item=self.web.backForwardList().backItem() if action=='back' else self.web.backForwardList().forwardItem() if action=='forward' else None
            if action=='back':self.web.goBack()
            elif action=='forward':self.web.goForward()
            elif action=='reload':self.web.reload()
            elif action=='url':
                self.web.loadRequest_(Foundation.NSURLRequest.requestWithURL_(Foundation.NSURL.URLWithString_(target)))
                if same_document:
                    AppHelper.callLater(.1,self.poll_same_document_navigation,identity,target,
                        session,navigation)
            if action in {'back','forward'}:
                # pushState/片段或缓存恢复不一定触发didFinish，按原生历史条目核对完成。
                self.poll_history_navigation(identity,before_item,target_item)
        elif value.get('command') == 'open' and (value.get('site') in SITES or getattr(self, 'is_tab', False)): self.open_site(value['site'])
        elif value.get('command') == 'clear': self.clear(clear_account_session=value.get('clear_account_session', True) is not False)
        elif value.get('command') == 'automation': self.automation(value)

    def finish_navigation(self, view):
        from .campus_web_session import finish_library_reload
        verified_reload=finish_library_reload(self,view)
        if verified_reload:
            self.auth='signed_in'
            self.library_auth_probe_url=str(view.URL().absoluteString())
        else:self.library_auth_probe_url=None
        self.emit('loaded',view)
        self.guided_prepared_url=None
        self.prepare_guided_page(view)
        if not verified_reload:AppHelper.callLater(.25,self.resume_sso,view)

    def poll_same_document_navigation(self, identity, target, session, navigation, attempts=0):
        if (self.stopping or self.clearing or self.web is None or self.phase!='opening' or
                self.session_generation!=session or self.navigation_generation!=navigation or
                getattr(self,'pending_navigation',None)!=identity):return
        current=self.web.URL()
        if current and str(current.absoluteString())==target and not self.web.isLoading():
            self.finish_navigation(self.web)
        elif attempts<150:
            AppHelper.callLater(.1,self.poll_same_document_navigation,identity,target,session,navigation,attempts+1)
        else:
            self.emit('failed',self.web)

    def poll_history_navigation(self, identity, before_item, target_item, attempts=0):
        if self.stopping or self.clearing:return
        if identity and getattr(self,'pending_navigation',None)!=identity:return
        current_item=self.web.backForwardList().currentItem()
        if not self.web.isLoading() and current_item!=before_item and current_item==target_item:
            self.emit('loaded',self.web)
            return
        if attempts<150:
            AppHelper.callLater(.1,self.poll_history_navigation,identity,before_item,target_item,attempts+1)

    def release_view(self, view):
        if view not in self.views:return
        surface=self.scroll_surfaces.pop(view,None)
        if surface is not None:
            surface.remove_wheel_monitor()
            surface.removeFromSuperview()
        view.stopLoading();view.setNavigationDelegate_(None);view.setUIDelegate_(None)
        del self.views[view]
        if view == self.web:self.web=None;self.window=None;self.host_container=None

    def window_closed(self, window):
        primary = window == self.window
        if primary and self.controlled and not self.stopping:
            self.hide_primary();return
        for view,item in tuple(self.views.items()):
            if item[0] == window:self.release_view(view)
        if primary or not self.views:self.shutdown()

    def shutdown(self):
        self.cancel_canvas_connection()
        if self.stopping: return
        self.stopping=True
        def finished():
            for view,(window,_,_) in tuple(self.views.items()):
                if window is not None:window.close()
                self.release_view(view)
            if self.on_host_shutdown:self.on_host_shutdown()
            else:AppHelper.stopEventLoop()
        self.checkpoint_session(finished)

def run_browser(support_root, profile, site, *, controlled=False, context=None):
    app=AppKit.NSApplication.sharedApplication();app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyRegular)
    browser=CampusBrowser(support_root,profile,site,controlled=controlled,context=context);browser.create_window();app.setDelegate_(browser.delegate)
    menu=AppKit.NSMenu.alloc().init();app_item=AppKit.NSMenuItem.alloc().init();menu.addItem_(app_item)
    app_menu=AppKit.NSMenu.alloc().init();quit_item=AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_('隐藏校内网页' if controlled else '退出校内网页','quit:','q')
    quit_item.setTarget_(browser.delegate);app_menu.addItem_(quit_item);app_item.setSubmenu_(app_menu)
    edit_item=AppKit.NSMenuItem.alloc().init();menu.addItem_(edit_item);edit_menu=AppKit.NSMenu.alloc().initWithTitle_('编辑')
    for title,action,key in (('撤销','undo:','z'),('剪切','cut:','x'),('复制','copy:','c'),('粘贴','paste:','v'),('全选','selectAll:','a')):
        edit_menu.addItem_(AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title,action,key))
    edit_item.setSubmenu_(edit_menu);app.setMainMenu_(menu)
    if controlled:
        def commands():
            for line in (sys.stdin or os.fdopen(0,'r',encoding='utf-8',closefd=False)):
                if len(line.encode('utf-8'))>32_000: continue
                try:
                    value=json.loads(line)
                    if type(value) is dict: AppHelper.callAfter(browser.handle,value)
                except (ValueError,TypeError): pass
            AppHelper.callAfter(browser.shutdown)
        threading.Thread(target=commands,daemon=True).start()
    else: browser.open_site(site)
    app.activateIgnoringOtherApps_(True);AppHelper.runEventLoop();return 0
