"""独立的macOS校内网页窗口；WebKit页面没有本地业务桥接。"""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit

import AppKit
import Foundation
import WebKit
import objc
from PyObjCTools import AppHelper
from sjtu_learning_assistant.campus_web import SITES, PROFILES, navigation_kind, store_identifier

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

class CampusWebDelegate(Foundation.NSObject, protocols=[objc.protocolNamed('WKNavigationDelegate'), objc.protocolNamed('WKUIDelegate'), objc.protocolNamed('NSWindowDelegate'), objc.protocolNamed('WKDownloadDelegate')]):
    def back_(self, sender): self.owner.web.goBack()
    def forward_(self, sender): self.owner.web.goForward()
    def reload_(self, sender): self.owner.web.reload()
    def selectSite_(self, sender): self.owner.open_site(tuple(SITES)[sender.indexOfSelectedItem()])
    def quit_(self, sender): self.owner.shutdown()
    def external_(self, sender):
        view = next((v for v,item in self.owner.views.items() if item[0] == sender.window()), self.owner.web)
        url = view.URL()
        if url: self.owner.external(str(url.absoluteString()))

    def windowWillClose_(self, notification): self.owner.window_closed(notification.object())
    def webViewDidClose_(self, view):
        item = self.owner.views.get(view)
        if item: item[0].close()

    def webView_decidePolicyForNavigationAction_decisionHandler_(self, view, action, decide):
        url = str(action.request().URL().absoluteString())
        kind = navigation_kind(url)
        top = action.targetFrame() is None or action.targetFrame().isMainFrame()
        if kind == 'blocked':
            self.owner.emit('blocked', view)
            _policy(decide, WebKit.WKNavigationActionPolicyCancel)
        elif kind == 'external' and top:
            self.owner.external(url)
            _policy(decide, WebKit.WKNavigationActionPolicyCancel)
        else:
            download = action.shouldPerformDownload()
            _policy(decide, WebKit.WKNavigationActionPolicyDownload if download else WebKit.WKNavigationActionPolicyAllow)

    def webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(self, view, config, action, features):
        url = str(action.request().URL().absoluteString())
        kind = navigation_kind(url)
        if kind == 'external': self.owner.external(url); return None
        if kind not in {'campus', 'blank'}: self.owner.emit('blocked', view); return None
        return self.owner.create_window(config=config, popup=True)

    def webView_didStartProvisionalNavigation_(self, view, navigation): self.owner.emit('opening', view)
    def webView_didFinishNavigation_(self, view, navigation): self.owner.emit('loaded', view)
    def webView_didFailProvisionalNavigation_withError_(self, view, navigation, error):
        if error.code() != -999: self.owner.emit('failed', view)
    def webView_didFailNavigation_withError_(self, view, navigation, error):
        if error.code() != -999: self.owner.emit('failed', view)

    def webView_decidePolicyForNavigationResponse_decisionHandler_(self, view, response, decide):
        _policy(decide, WebKit.WKNavigationResponsePolicyAllow if response.canShowMIMEType() else WebKit.WKNavigationResponsePolicyDownload)
    def webView_navigationAction_didBecomeDownload_(self, view, action, download): download.setDelegate_(self)
    def webView_navigationResponse_didBecomeDownload_(self, view, response, download): download.setDelegate_(self)
    def download_decideDestinationUsingResponse_suggestedFilename_completionHandler_(self, download, response, filename, complete):
        panel = AppKit.NSSavePanel.savePanel()
        panel.setNameFieldStringValue_(Path(str(filename)).name[:120] or '下载文件')
        _object(complete, panel.URL() if panel.runModal() == AppKit.NSModalResponseOK else None)
    def download_didFailWithError_resumeData_(self, download, error, resume): self.owner.emit('failed', self.owner.web)

    def webView_runJavaScriptAlertPanelWithMessage_initiatedByFrame_completionHandler_(self, view, message, frame, complete):
        self.owner.alert(str(message)); _done(complete)
    def webView_runJavaScriptConfirmPanelWithMessage_initiatedByFrame_completionHandler_(self, view, message, frame, complete):
        _boolean(complete, self.owner.alert(str(message), confirm=True))
    def webView_runOpenPanelWithParameters_initiatedByFrame_completionHandler_(self, view, parameters, frame, complete):
        panel = AppKit.NSOpenPanel.openPanel(); panel.setCanChooseDirectories_(False)
        panel.setAllowsMultipleSelection_(parameters.allowsMultipleSelection())
        _object(complete, panel.URLs() if panel.runModal() == AppKit.NSModalResponseOK else None)

class CampusBrowser:
    def __init__(self, support_root, profile, site, *, controlled=False):
        self.profile = profile; self.site = site; self.controlled = controlled
        identifier = Foundation.NSUUID.alloc().initWithUUIDString_(store_identifier(support_root, profile))
        self.store = WebKit.WKWebsiteDataStore.dataStoreForIdentifier_(identifier)
        self.delegate = CampusWebDelegate.alloc().init(); self.delegate.owner = self
        self.views = {}; self.window = None; self.web = None; self.clearing = False; self.stopping = False
        self.phase = 'opening'
        self.event_stream = (sys.stdout or os.fdopen(1,'w',encoding='utf-8',closefd=False)) if controlled else None

    def create_window(self, *, config=None, popup=False):
        config = config or WebKit.WKWebViewConfiguration.new()
        config.setWebsiteDataStore_(self.store)
        # 不注册脚本处理器或业务API；网页只能使用WebKit原生网页能力。
        view = WebKit.WKWebView.alloc().initWithFrame_configuration_(Foundation.NSMakeRect(0,0,1040,720), config)
        flags = AppKit.NSWindowStyleMaskTitled | AppKit.NSWindowStyleMaskClosable | AppKit.NSWindowStyleMaskResizable | AppKit.NSWindowStyleMaskMiniaturizable
        window = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(Foundation.NSMakeRect(160,140,1040,780),flags,AppKit.NSBackingStoreBuffered,False)
        window.setReleasedWhenClosed_(False); window.setMinSize_(Foundation.NSMakeSize(760,560)); window.setDelegate_(self.delegate)
        content = window.contentView(); content.addSubview_(view)
        view.setAutoresizingMask_(AppKit.NSViewWidthSizable | AppKit.NSViewHeightSizable)
        view.setNavigationDelegate_(self.delegate); view.setUIDelegate_(self.delegate)
        toolbar = AppKit.NSView.alloc().initWithFrame_(Foundation.NSMakeRect(0,720,1040,60))
        toolbar.setAutoresizingMask_(AppKit.NSViewWidthSizable | AppKit.NSViewMinYMargin);content.addSubview_(toolbar)
        def button(text, x, width, action):
            item=AppKit.NSButton.alloc().initWithFrame_(Foundation.NSMakeRect(x,17,width,28));item.setTitle_(text)
            item.setBezelStyle_(AppKit.NSBezelStyleRounded);item.setTarget_(self.delegate);item.setAction_(action);toolbar.addSubview_(item)
        if not popup:
            button('‹',12,30,'back:');button('›',45,30,'forward:');button('刷新',78,50,'reload:')
        picker=None
        if not popup:
            picker=AppKit.NSPopUpButton.alloc().initWithFrame_pullsDown_(Foundation.NSMakeRect(138,17,138,28),False)
            picker.addItemsWithTitles_([s[0] for s in SITES.values()]);picker.selectItemAtIndex_(tuple(SITES).index(self.site))
            picker.setTarget_(self.delegate);picker.setAction_('selectSite:');toolbar.addSubview_(picker)
        address=AppKit.NSTextField.labelWithString_('');address.setFrame_(Foundation.NSMakeRect(288,20,480,24));toolbar.addSubview_(address)
        address.setAutoresizingMask_(AppKit.NSViewWidthSizable)
        button('系统浏览器',870,140,'external:')
        toolbar.subviews()[-1].setAutoresizingMask_(AppKit.NSViewMinXMargin)
        address.setFrame_(Foundation.NSMakeRect(12 if popup else 288,20,846 if popup else 570,24))
        self.views[view]=(window,address,picker)
        if not popup: self.web=view;self.window=window
        window.center();window.makeKeyAndOrderFront_(None)
        return view

    def alert(self, message, *, confirm=False):
        alert=AppKit.NSAlert.alloc().init();alert.setMessageText_('校内网页');alert.setInformativeText_(message[:1200])
        alert.addButtonWithTitle_('继续' if confirm else '确定')
        if confirm: alert.addButtonWithTitle_('取消')
        return alert.runModal() == AppKit.NSAlertFirstButtonReturn

    def external(self, url):
        if navigation_kind(url) not in {'campus','external'}: return
        origin='https://' + (urlsplit(url).hostname or '')
        if self.alert('将通过系统浏览器访问 '+origin+'。系统浏览器使用独立的登录态。',confirm=True):
            AppKit.NSWorkspace.sharedWorkspace().openURL_(Foundation.NSURL.URLWithString_(url))

    def emit(self, phase, view):
        if self.clearing and phase != 'clearing': return
        url=view.URL() if view is not None else None
        host=(urlsplit(str(url.absoluteString())).hostname or '') if url else ''
        if host and navigation_kind('https://'+host+'/') != 'campus': host=''
        if phase == 'loaded' and host == 'jaccount.sjtu.edu.cn': phase='authenticating'
        if view == self.web: self.phase = phase
        if view in self.views:
            window,address,picker=self.views[view]
            address.setStringValue_('https://'+host if host else '校内网页')
            window.setTitle_('校内网页 · '+PROFILES[self.profile]+' · '+(host or SITES[self.site][0]))
        if self.controlled and view == self.web:
            print(json.dumps(dict(phase=phase,site=self.site,host=host)),file=self.event_stream,flush=True)

    def open_site(self, site):
        if self.clearing: return
        if self.site == site and self.web.URL() is not None and self.phase in {'opening','loaded','authenticating'}:
            self.window.makeKeyAndOrderFront_(None);AppKit.NSApp.activateIgnoringOtherApps_(True);self.emit(self.phase,self.web);return
        self.site=site
        for window,address,picker in self.views.values():
            if picker is not None: picker.selectItemAtIndex_(tuple(SITES).index(site))
        self.web.loadRequest_(Foundation.NSURLRequest.requestWithURL_(Foundation.NSURL.URLWithString_(SITES[site][1])))
        self.window.makeKeyAndOrderFront_(None);AppKit.NSApp.activateIgnoringOtherApps_(True)

    def clear(self):
        if self.clearing: return
        self.clearing=True;self.emit('clearing',self.web)
        for view in tuple(self.views): view.stopLoading();view.loadHTMLString_baseURL_('',None)
        def done():
            self.clearing=False;self.emit('cleared',self.web);self.shutdown()
        self.store.removeDataOfTypes_modifiedSince_completionHandler_(WebKit.WKWebsiteDataStore.allWebsiteDataTypes(),Foundation.NSDate.dateWithTimeIntervalSince1970_(0),done)

    def handle(self, value):
        if value.get('command') == 'open' and value.get('site') in SITES: self.open_site(value['site'])
        elif value.get('command') == 'clear': self.clear()

    def window_closed(self, window):
        for view,item in tuple(self.views.items()):
            if item[0] == window:
                view.stopLoading();view.setNavigationDelegate_(None);view.setUIDelegate_(None);del self.views[view]
        if window == self.window or not self.views: self.shutdown()

    def shutdown(self):
        if self.stopping: return
        self.stopping=True
        for window,_,_ in tuple(self.views.values()): window.close()
        AppHelper.stopEventLoop()

def run_browser(support_root, profile, site, *, controlled=False):
    app=AppKit.NSApplication.sharedApplication();app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyRegular)
    browser=CampusBrowser(support_root,profile,site,controlled=controlled);browser.create_window()
    menu=AppKit.NSMenu.alloc().init();app_item=AppKit.NSMenuItem.alloc().init();menu.addItem_(app_item)
    app_menu=AppKit.NSMenu.alloc().init();quit_item=AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_('退出校内网页','quit:','q')
    quit_item.setTarget_(browser.delegate);app_menu.addItem_(quit_item);app_item.setSubmenu_(app_menu)
    edit_item=AppKit.NSMenuItem.alloc().init();menu.addItem_(edit_item);edit_menu=AppKit.NSMenu.alloc().initWithTitle_('编辑')
    for title,action,key in (('撤销','undo:','z'),('剪切','cut:','x'),('复制','copy:','c'),('粘贴','paste:','v'),('全选','selectAll:','a')):
        edit_menu.addItem_(AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title,action,key))
    edit_item.setSubmenu_(edit_menu);app.setMainMenu_(menu)
    if controlled:
        def commands():
            for line in (sys.stdin or os.fdopen(0,'r',encoding='utf-8',closefd=False)):
                if len(line)>512: continue
                try:
                    value=json.loads(line)
                    if type(value) is dict: AppHelper.callAfter(browser.handle,value)
                except (ValueError,TypeError): pass
            AppHelper.callAfter(browser.shutdown)
        threading.Thread(target=commands,daemon=True).start()
    else: browser.open_site(site)
    app.activateIgnoringOtherApps_(True);AppHelper.runEventLoop();return 0
