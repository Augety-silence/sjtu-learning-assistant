"""Windows拖放初始化恢复：只用受控宿主，不启动真实窗口或文件选择。"""
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import desktop_app as app


def window():
    loaded=threading.Event(); loaded.set()
    return SimpleNamespace(events=SimpleNamespace(loaded=loaded),evaluate_js=Mock())


def start(value):
    worker=app._WindowsNativeDropWorker(value)
    value._sjtu_native_drop_worker=worker
    worker.start()
    return worker


def test_missing_trusted_native_queue_does_not_register_drop_listener(monkeypatch):
    class Drop:
        def __init__(self):
            self.calls = []

        def __iadd__(self, handler):
            self.calls.append(handler)
            return self

    value = window()
    drop = Drop()
    value.dom = SimpleNamespace(document=SimpleNamespace(events=SimpleNamespace(drop=drop)))
    monkeypatch.setattr(app, '_REQUIRE_NATIVE_DROP_RECORD', True)
    monkeypatch.setattr(app, '_install_trusted_native_drop_queue', lambda: None)
    assert app._install_native_file_drop_bridge(value) is False
    assert not drop.calls
    assert not hasattr(value, '_sjtu_drop_handler')
    script = value.evaluate_js.call_args.args[0]
    assert '__sjtuNativeDropGuard' in script
    assert 'CustomEvent' not in script


def test_transient_initialization_failure_recovers_in_same_worker_without_sync_bridge(monkeypatch):
    recovered=threading.Event(); calls=[]
    def initialize(value):
        calls.append(value)
        if len(calls)==1: raise RuntimeError('synthetic host not ready')
        recovered.set(); return True
    monkeypatch.setattr(app,'_install_native_file_drop_bridge',initialize)
    value=window(); worker=start(value)
    try:
        assert recovered.wait(2)
        assert worker.initialized and worker.initialization_attempts==2
        assert worker.thread.is_alive()
        assert calls==[value,value]
    finally:
        worker.close()
    assert not worker.thread.is_alive()
    value.evaluate_js.assert_not_called()


def test_failed_initialization_is_bounded_and_preserves_file_picker_fallback(monkeypatch):
    complete=threading.Event(); calls=[]
    def initialize(value):
        calls.append(value)
        if len(calls)==3: complete.set()
        return False
    monkeypatch.setattr(app,'_install_native_file_drop_bridge',initialize)
    value=window(); worker=start(value)
    try:
        assert complete.wait(2)
        assert worker.initialization_attempts==3 and not worker.initialized
        assert worker.thread.is_alive() and not worker.closed.is_set()
        assert len(calls)==3
    finally:
        worker.close()
    value.evaluate_js.assert_not_called()


@pytest.mark.parametrize('reason',['not_loaded','partial_listener','closed'])
def test_unready_closed_or_partial_registration_is_not_retried(monkeypatch,reason):
    called=threading.Event(); value=window()
    if reason=='not_loaded': value.events.loaded.clear()
    if reason=='partial_listener': value._sjtu_drop_handler=object()
    def initialize(_):
        if reason=='closed': value._sjtu_native_drop_worker.close()
        called.set(); return False
    installer=Mock(side_effect=initialize)
    monkeypatch.setattr(app,'_install_native_file_drop_bridge',installer)
    worker=start(value)
    try:
        assert called.wait(2)
    finally:
        worker.close()
    installer.assert_called_once_with(value)
    assert not worker.thread.is_alive()
