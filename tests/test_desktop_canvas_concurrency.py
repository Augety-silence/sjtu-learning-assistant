"""Deterministic bridge initialization tests; no real browser or credentials."""
import threading
from unittest.mock import Mock, patch

from desktop_app import DesktopBridge


def test_concurrent_campus_callers_share_one_service(tmp_path):
    bridge=DesktopBridge(Mock())
    barrier=threading.Barrier(3)
    first_constructor=threading.Event()
    second_constructor=threading.Event()
    release=threading.Event()
    counter_lock=threading.Lock()
    created=[];results=[];errors=[]
    def factory(*args,**kwargs):
        value=object()
        with counter_lock:
            created.append(value)
            first_constructor.set()
            if len(created)>1:second_constructor.set()
        assert release.wait(3), 'test must release the fake constructor'
        return value
    def caller():
        try:
            barrier.wait(timeout=3)
            results.append(bridge._campus_service())
        except BaseException as error:errors.append(error)
    threads=[threading.Thread(target=caller) for _ in range(2)]
    with patch('desktop_app.CampusWebService',side_effect=factory),patch('desktop_app.APP_SUPPORT_DIR',tmp_path):
        try:
            for thread in threads:thread.start()
            barrier.wait(timeout=3)
            assert first_constructor.wait(3)
            # Hold the first constructor until the simultaneous caller either
            # enters a duplicate constructor or blocks on the bridge lock.
            second_constructor.wait(.2)
        finally:
            release.set()
            for thread in threads:thread.join(timeout=3)
    assert not any(thread.is_alive() for thread in threads)
    assert errors==[]
    assert len(created)==1
    assert len(results)==2 and results[0] is results[1] is bridge._campus_browser


def test_failed_campus_constructor_can_retry_and_never_publishes_partial_service(tmp_path):
    bridge=DesktopBridge(Mock());ready=object()
    with patch('desktop_app.CampusWebService',side_effect=[RuntimeError('fake init'),ready]) as factory, \
            patch('desktop_app.APP_SUPPORT_DIR',tmp_path):
        try:bridge._campus_service()
        except RuntimeError:pass
        else:raise AssertionError('fake initialization must fail')
        assert bridge._campus_browser is None
        assert bridge._campus_service() is ready
        assert bridge._campus_service() is ready
        assert factory.call_count==2
