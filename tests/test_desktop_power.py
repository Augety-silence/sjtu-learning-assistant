import selectors
import socket
import socketserver
import threading
from types import SimpleNamespace
from unittest.mock import Mock

from sjtu_learning_assistant.desktop_power import BlockingServerLoop, observe_occlusion


def test_broker_blocks_without_a_poll_timeout_and_stops(monkeypatch):
    calls = []
    started = threading.Event()

    class Selector(selectors.DefaultSelector):
        def select(self, timeout=None):
            calls.append(timeout)
            started.set()
            return super().select(timeout)

    class Echo(socketserver.BaseRequestHandler):
        def handle(self):
            self.request.sendall(b"ok")

    monkeypatch.setattr(selectors, "DefaultSelector", Selector)
    loop = BlockingServerLoop(socketserver.ThreadingTCPServer(("127.0.0.1", 0), Echo))
    try:
        assert started.wait(2)
        with socket.create_connection(loop.server.server_address, timeout=2) as client:
            assert client.recv(2) == b"ok"
    finally:
        loop.close()
    assert not loop.thread.is_alive()
    assert calls and all(value is None for value in calls)
    assert loop.reader.fileno() == loop.writer.fileno() == -1


def test_native_occlusion_replay_and_cleanup():
    observers = {}
    center = Mock()
    def add(name, native, queue, callback):
        observers[name] = callback
        return name
    center.addObserverForName_object_queue_usingBlock_.side_effect = add
    center.removeObserver_.side_effect = observers.pop
    kit = SimpleNamespace(NSNotificationCenter=SimpleNamespace(defaultCenter=lambda: center),
        NSWindowDidChangeOcclusionStateNotification="change",
        NSWindowDidMiniaturizeNotification="mini", NSWindowDidDeminiaturizeNotification="restore",
        NSWindowWillCloseNotification="close", NSWindowOcclusionStateVisible=2)
    class Event:
        def __iadd__(self, fn):
            self.fn = fn
            return self
        def __isub__(self, fn):
            assert fn == self.fn
            self.fn = None
            return self
    window = SimpleNamespace(events=SimpleNamespace(loaded=Event()))
    native, view = Mock(), Mock()
    native.occlusionState.return_value = 2
    native.isMiniaturized.return_value = False
    observe_occlusion(window, native, view, kit, lambda fn: fn())
    native.occlusionState.return_value = 0
    observers["change"](1)
    observers["change"](1)
    window.events.loaded.fn()
    native.occlusionState.return_value = 2
    native.isMiniaturized.return_value = True
    observers["mini"](1)
    native.isMiniaturized.return_value = False
    observers["restore"](1)
    assert [call.args[0] for call in view.setHidden_.call_args_list] == [False, True, True, False]
    assert "__sjtuOccluded=false" in view.evaluateJavaScript_completionHandler_.call_args.args[0]
    observers["close"](1)
    assert not observers and window.events.loaded.fn is None
