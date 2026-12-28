"""Idle desktop transports and native window visibility."""
from __future__ import annotations

import logging
import selectors
import socket
import threading


class BlockingServerLoop:
    """Wake only for incoming connections or an explicit close request."""

    def __init__(self, server):
        self.server = server
        self.reader, self.writer = socket.socketpair()
        self.thread = threading.Thread(target=self._serve, name="CampusWebBroker", daemon=True)
        self.thread.start()

    def _serve(self):
        with selectors.DefaultSelector() as selector:
            selector.register(self.reader, selectors.EVENT_READ)
            selector.register(self.server, selectors.EVENT_READ)
            while True:
                ready = selector.select()
                if any(key.fileobj is self.reader for key, _ in ready):
                    return
                if ready:
                    # BaseServer.handle_request() would perform a second blocking select.
                    self.server._handle_request_noblock()

    def close(self):
        self.writer.close()  # EOF also works when shutdown precedes selector registration.
        self.thread.join()
        self.reader.close()
        self.server.server_close()


def observe_occlusion(window, native, view, kit, call_after):
    """Called on the AppKit thread. Keep service workers independent of the UI."""
    center = kit.NSNotificationCenter.defaultCenter()
    tokens = []
    previous = None

    def update(notification=None):
        nonlocal previous
        if not tokens:
            return
        hidden = bool(native.isMiniaturized() or not (
            native.occlusionState() & kit.NSWindowOcclusionStateVisible
        ))
        if notification is not None and previous == hidden:
            return
        # Only the WK surface is hidden. NSWindow must still receive reveal events.
        view.setHidden_(hidden)
        flag = "true" if hidden else "false"
        view.evaluateJavaScript_completionHandler_(
            f'window.__sjtuOccluded={flag};window.dispatchEvent(new Event("sjtu-window-occlusion"))',
            None,
        )
        previous = hidden

    def dispose(_notification):
        while tokens:
            center.removeObserver_(tokens.pop())
        window.events.loaded -= replay

    def replay():
        # A page reload discards JS globals even when the native state is unchanged.
        call_after(update)

    for event in (kit.NSWindowDidChangeOcclusionStateNotification,
                  kit.NSWindowDidMiniaturizeNotification,
                  kit.NSWindowDidDeminiaturizeNotification,
                  kit.NSWindowWillCloseNotification):
        callback = dispose if event == kit.NSWindowWillCloseNotification else update
        tokens.append(center.addObserverForName_object_queue_usingBlock_(event, native, None, callback))
    window.events.loaded += replay
    update()


def install_macos_occlusion(window):
    try:
        from PyObjCTools import AppHelper
    except ImportError:
        # Tests may simulate darwin on hosts without PyObjC; never break startup.
        logging.getLogger(__name__).warning("无法监听窗口可见性", exc_info=True)
        return

    def install():
        try:
            import AppKit
            from webview.platforms.cocoa import BrowserView

            native = window.native
            instance = BrowserView.get_instance("window", native)
            if instance is not None:
                observe_occlusion(window, native, instance.webview, AppKit, AppHelper.callAfter)
        except (ImportError, AttributeError, RuntimeError, TypeError):
            logging.getLogger(__name__).warning("无法监听窗口可见性", exc_info=True)

    AppHelper.callAfter(install)
