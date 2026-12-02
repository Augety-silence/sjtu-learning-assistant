"""把Finder文件剪贴板交给当前应用附件输入区，文本仍由WebKit粘贴。"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

_installed = False
_monitor = None
_handler = None
LOGGER = logging.getLogger(__name__)


def pasteboard_files(pasteboard, url_class, file_urls_key):
    """只读取OS剪贴板中的文件URL；文件名文本不当成本地路径。"""
    try:
        urls = pasteboard.readObjectsForClasses_options_([url_class], {file_urls_key: True}) or []
    except (AttributeError, RuntimeError):
        return ()
    paths = []
    for url in urls[:20]:
        try:
            parsed = urlsplit(str(url.filePathURL().absoluteString()))
            if parsed.scheme != 'file' or parsed.netloc not in {'', 'localhost'}:
                continue
            path = Path(url2pathname(parsed.path)).resolve()
            if path.is_file() and str(path) not in paths:
                paths.append(str(path))
        except (OSError, ValueError, RuntimeError, AttributeError):
            continue
    return tuple(paths)


def paste_script(paths, files):
    detail = json.dumps({'source': 'paste', 'paths': list(paths), 'files': files}, ensure_ascii=False)
    return """(()=>{
      const focus=document.activeElement;
      let target=focus?.closest('[data-native-file-paste]');
      if(!target&&(focus===document.body||!focus)){
        const visible=[...document.querySelectorAll('[data-native-file-paste]')]
          .filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0);
        if(visible.length===1)target=visible[0];
      }
      if(!target||!target.getClientRects().length)return false;
      const detail=PASTE_DETAIL;detail.target=target.dataset.nativeFilePaste;
      window.dispatchEvent(new CustomEvent('sjtu-native-file-drop',{detail}));
      return true;
    })()""".replace('PASTE_DETAIL', detail)


def install_macos_file_paste(authorize):
    global _installed, _monitor, _handler
    if sys.platform != 'darwin':
        return False
    if _installed:
        return True
    try:
        import AppKit
        import WebKit
        from webview.platforms.cocoa import BrowserView
        host_class = BrowserView.WebKitHost
        def native_paste(host, sender):
            try:
                host.paste_(sender)
            except Exception as exc:
                LOGGER.warning('原生文本粘贴失败；exception_type=%s', type(exc).__name__)
        # Keep WebKit's paste: implementation untouched. Replacing an inherited
        # PyObjC selector can also replace its superclass IMP and recurse even
        # when invoked through objc.super. Only intercept file keyboard events.
        def key_paste(event):
            flags=event.modifierFlags()
            if (not flags & (AppKit.NSEventModifierFlagCommand | AppKit.NSEventModifierFlagControl)
                    or flags & (AppKit.NSEventModifierFlagOption | AppKit.NSEventModifierFlagShift)
                    or str(event.charactersIgnoringModifiers()).lower() != 'v'):
                return event
            window=event.window()
            if window is None:return event
            responder=window.firstResponder()
            view=responder
            while view is not None and isinstance(view, AppKit.NSView):
                if isinstance(view, WebKit.WKWebView):break
                view=view.superview()
            # WKContentView通常直接处理粘贴，不会调用外层WKWebView.paste:。
            # 只拦截主应用WebKitHost；远程网站的输入保留WebKit原生行为。
            if not isinstance(view, host_class):return event
            paths=pasteboard_files(AppKit.NSPasteboard.generalPasteboard(),AppKit.NSURL,
                                   AppKit.NSPasteboardURLReadingFileURLsOnlyKey)
            if not paths:return event
            def completed(handled,error):
                if error is not None or not handled:
                    native_paste(view,None)
            view.evaluateJavaScript_completionHandler_(paste_script(paths,authorize(paths)),completed)
            return None
        def safe_key_paste(event):
            try:
                return key_paste(event)
            except Exception as exc:
                LOGGER.warning('文件粘贴按键接管失败；exception_type=%s', type(exc).__name__)
                return event
        _handler=safe_key_paste
        _monitor=AppKit.NSEvent.addLocalMonitorForEventsMatchingMask_handler_(AppKit.NSEventMaskKeyDown,_handler)
        _installed = True
        return True
    except (ImportError, AttributeError, RuntimeError, TypeError):
        return False
