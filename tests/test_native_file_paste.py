from types import SimpleNamespace
import sys
import pytest
from sjtu_learning_assistant import native_file_paste as paste
from sjtu_learning_assistant.native_file_paste import pasteboard_files


def url(value):
    return SimpleNamespace(filePathURL=lambda:SimpleNamespace(absoluteString=lambda:value))


def test_finder_file_urls_are_decoded_deduplicated_and_directories_are_not_attachments(tmp_path):
    file=tmp_path/'中文 文件.txt';file.write_text('clipboard fixture')
    board=SimpleNamespace(readObjectsForClasses_options_=lambda classes, options:[url(file.as_uri()),url(file.as_uri()),url(tmp_path.as_uri()),url('https://example.com/x'),url('file://remote/tmp/file')])
    assert pasteboard_files(board,object(),'fileURLs')==(str(file),)


def test_plain_filename_and_missing_file_are_not_promoted_to_paths(tmp_path):
    assert pasteboard_files(SimpleNamespace(readObjectsForClasses_options_=lambda *_:[]),object(),'fileURLs')==()
    assert pasteboard_files(SimpleNamespace(readObjectsForClasses_options_=lambda *_:[url((tmp_path/'absent.txt').as_uri())]),object(),'fileURLs')==()


@pytest.fixture
def native_bridge(monkeypatch):
    class View:
        pass
    class WKView(View):
        def paste_(self, sender):
            self.native_calls += 1
            if self.native_error:
                raise RuntimeError('synthetic native error')
    class Host(WKView):
        def __init__(self):
            self.native_calls = 0
            self.native_error = False
            self.scripts = []
        def evaluateJavaScript_completionHandler_(self, script, callback):
            self.scripts.append((script, callback))
    appkit = SimpleNamespace(NSView=View, NSURL=object(),
        NSPasteboard=SimpleNamespace(generalPasteboard=lambda: object()),
        NSPasteboardURLReadingFileURLsOnlyKey='files',
        NSEventModifierFlagCommand=1, NSEventModifierFlagControl=2,
        NSEventModifierFlagOption=4, NSEventModifierFlagShift=8, NSEventMaskKeyDown=16,
        NSEvent=SimpleNamespace(addLocalMonitorForEventsMatchingMask_handler_=lambda mask, handler: object()))
    monkeypatch.setitem(sys.modules, 'AppKit', appkit)
    monkeypatch.setitem(sys.modules, 'WebKit', SimpleNamespace(WKWebView=WKView))
    monkeypatch.setitem(sys.modules, 'objc', SimpleNamespace(signature=lambda signature: lambda fn: fn, super=super))
    monkeypatch.setitem(sys.modules, 'webview.platforms.cocoa', SimpleNamespace(BrowserView=SimpleNamespace(WebKitHost=Host)))
    monkeypatch.setattr(sys, 'platform', 'darwin')
    monkeypatch.setattr(paste, '_installed', False)
    monkeypatch.setattr(paste, '_monitor', None)
    monkeypatch.setattr(paste, '_handler', None)
    monkeypatch.setattr(paste, 'pasteboard_files', lambda *args: ())
    return Host


def key_event(host):
    return SimpleNamespace(modifierFlags=lambda: 1, charactersIgnoringModifiers=lambda: 'v',
        window=lambda: SimpleNamespace(firstResponder=lambda: host))


def test_plain_text_keeps_native_paste_implementation_without_file_javascript(native_bridge):
    original = native_bridge.paste_
    assert paste.install_macos_file_paste(lambda paths: [])
    assert native_bridge.paste_ is original
    host = native_bridge()
    event = key_event(host)
    assert paste._handler(event) is event
    host.paste_(None)
    host.paste_(None)
    assert host.native_calls == 2
    assert host.scripts == []


@pytest.mark.parametrize('handled,error,native_count', [(True,None,0),(False,None,1),(None,object(),1)])
def test_file_callback_falls_back_without_reentering_override(native_bridge, monkeypatch, handled, error, native_count):
    monkeypatch.setattr(paste, 'pasteboard_files', lambda *args: ('/synthetic/file.txt',))
    assert paste.install_macos_file_paste(lambda paths: [])
    host = native_bridge()
    assert paste._handler(key_event(host)) is None
    assert len(host.scripts) == 1
    host.scripts[0][1](handled, error)
    assert host.native_calls == native_count
    assert len(host.scripts) == 1


def test_native_and_authorization_errors_do_not_escape_cocoa_callbacks(native_bridge, monkeypatch):
    monkeypatch.setattr(paste, 'pasteboard_files', lambda *args: ('/synthetic/file.txt',))
    def refused(paths):
        raise ValueError('synthetic authorization failure')
    assert paste.install_macos_file_paste(refused)
    host = native_bridge()
    host.native_error = True
    event = key_event(host)
    assert paste._handler(event) is event
    assert host.scripts == []
    assert paste._handler(object()) is not None


def test_file_fallback_native_error_does_not_escape_completion(native_bridge, monkeypatch):
    monkeypatch.setattr(paste, 'pasteboard_files', lambda *args: ('/synthetic/file.txt',))
    assert paste.install_macos_file_paste(lambda paths: [])
    host = native_bridge()
    host.native_error = True
    assert paste._handler(key_event(host)) is None
    host.scripts[0][1](False, None)
    assert host.native_calls == 1
