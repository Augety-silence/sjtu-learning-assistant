"""真实线程核验同账户跨站导航与结构化图书馆调用互斥；不访问学校。"""
import io
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from sjtu_learning_assistant.campus_library import LibraryService
from sjtu_learning_assistant.campus_web import CampusWebError, CampusWebService, SITES


class NativeFixture:
    def __init__(self, tmp_path):
        self.service = CampusWebService(tmp_path, supported=True)
        self.events = []
        self.entered = dict(default=threading.Event(), secondary=threading.Event())
        self.release = dict(default=threading.Event(), secondary=threading.Event())
        self.errors = {}
        self.service._send = self.send
        for profile in ('default', 'secondary'):
            process = SimpleNamespace(poll=lambda: None, stdin=io.StringIO())
            process.wait = lambda timeout, p=profile, obj=process: self.service._fail_pending(p, obj, cancelled=True)
            self.service.processes[profile] = process
            self.set_site(profile, 'transcribe')

    def set_site(self, profile, site):
        self.service.states[profile] = dict(site=site, phase='loaded',
            host=urlsplit(SITES[site][1]).hostname, auth='signed_in')

    def send(self, profile, command, site, payload=None):
        self.events.append((profile, command, site))
        if command in {'open', 'navigate'}:
            self.set_site(profile, site)
            return
        if command == 'clear':
            for process, ready, response in tuple(self.service.pending.values()):
                if process is self.service.processes[profile]:
                    response['result'] = dict(error='校园会话已清除。', category='cancelled')
                    ready.set()
            return
        if command == 'automation_cancel':
            return
        assert command == 'automation'
        identity = payload['request_id']
        self.entered[profile].set()

        def reply():
            assert self.release[profile].wait(3), 'fixture release timeout'
            with self.service.lock:
                pending = self.service.pending.get(identity)
                if pending is None or pending[1].is_set():
                    return
                _, ready, response = pending
                actual = self.service.states[profile]['site']
                self.events.append((profile, 'native_result', actual))
                if actual != site:
                    result = dict(error='校园会话或页面已变化。', category='cancelled')
                elif self.errors.get(profile):
                    result = dict(error='传输失败。', category=self.errors[profile])
                else:
                    result = dict(status='ready', verified=True, auth_verified=True, items=[],
                        action=payload['arguments']['action'])
                response['result'] = result
                ready.set()

        threading.Thread(target=reply, daemon=True).start()


@pytest.mark.parametrize('hold_before_rpc', [False, True])
@pytest.mark.parametrize('navigation', ['open', 'navigate'])
def test_library_lease_keeps_site_from_open_through_auth_wait_and_rpc(tmp_path, hold_before_rpc, navigation):
    fixture = NativeFixture(tmp_path)
    service = fixture.service
    auth_entered, auth_release = threading.Event(), threading.Event()

    class Library(LibraryService):
        def _wait_for_read_auth(self, web, profile, cancel_check=None):
            result = super()._wait_for_read_auth(web, profile, cancel_check)
            if hold_before_rpc:
                auth_entered.set()
                assert auth_release.wait(3)
            return result

    library = Library(tmp_path, lambda: service)
    attempted, navigated = threading.Event(), threading.Event()

    def switch():
        attempted.set()
        result = (service.open('transcribe', 'default') if navigation == 'open' else
            service.navigate('transcribe', 'default', 'url', SITES['transcribe'][1]))
        navigated.set()
        return result

    with ThreadPoolExecutor(max_workers=2) as executor:
        querying = executor.submit(library.query, date='2030-01-02')
        try:
            assert (auth_entered if hold_before_rpc else fixture.entered['default']).wait(2)
            switching = executor.submit(switch)
            assert attempted.wait(2)
            assert not navigated.wait(.1)
            # 等待profile租约的线程没有占用状态锁，原生回执和clear仍可前进。
            assert service.status()['states'][0]['site'] == 'library_seat'
            auth_release.set()
            assert fixture.entered['default'].wait(2)
            assert not navigated.is_set()
        finally:
            auth_release.set()
            fixture.release['default'].set()
        assert querying.result(timeout=2)['verified'] is True
        switching.result(timeout=2)
    native = fixture.events.index(('default', 'native_result', 'library_seat'))
    opened = fixture.events.index(('default', navigation, 'transcribe'))
    assert native < opened and service.states['default']['site'] == 'transcribe'


def test_library_profile_lease_keeps_secondary_account_independent(tmp_path):
    fixture = NativeFixture(tmp_path)
    library = LibraryService(tmp_path, lambda: fixture.service)
    fixture.release['secondary'].set()
    with ThreadPoolExecutor(max_workers=2) as executor:
        default = executor.submit(library.query, date='2030-01-02')
        try:
            assert fixture.entered['default'].wait(2)
            secondary = executor.submit(library.query, profile='secondary', date='2030-01-02')
            assert secondary.result(timeout=2)['verified'] is True
            fixture.service.open('transcribe', 'secondary')
            assert fixture.service.states['default']['site'] == 'library_seat'
            assert fixture.service.states['secondary']['site'] == 'transcribe'
        finally:
            fixture.release['default'].set()
        assert default.result(timeout=2)['verified'] is True


@pytest.mark.parametrize('action', ['bookings', 'reserve'])
def test_library_rpc_exception_releases_navigation_lease_without_replaying_write(tmp_path, action):
    fixture = NativeFixture(tmp_path)
    fixture.errors['default'] = 'network_error'
    fixture.release['default'].set()
    library = LibraryService(tmp_path, lambda: fixture.service)
    if action == 'bookings':
        with pytest.raises(CampusWebError, match='传输失败'):
            library._call('default', action, dict(date='2030-01-02'))
    else:
        result = library._call('default', action, dict(date='2030-01-02'))
        assert result['status'] == 'unknown' and result['verified'] is False
        assert 'submitted' not in result
    with ThreadPoolExecutor(max_workers=1) as executor:
        executor.submit(fixture.service.open, 'transcribe').result(timeout=2)
    assert len([event for event in fixture.events if event[1] == 'automation']) == 1


def test_waiting_profile_lease_is_cancellable_and_does_not_hold_state_lock(tmp_path):
    fixture = NativeFixture(tmp_path)
    cancelled, attempted = threading.Event(), threading.Event()

    def acquire():
        attempted.set()
        with fixture.service.profile_lease(cancel_check=cancelled.is_set):
            pytest.fail('cancelled waiter must not enter lease')

    with ThreadPoolExecutor(max_workers=1) as executor:
        with fixture.service.profile_lease():
            waiting = executor.submit(acquire)
            assert attempted.wait(2)
            assert fixture.service.status()['supported'] is True
            cancelled.set()
            with pytest.raises(CampusWebError) as error:
                waiting.result(timeout=2)
            assert error.value.category == 'cancelled'
        executor.submit(fixture.service.open, 'transcribe').result(timeout=2)


def test_clear_cancels_inflight_library_without_waiting_for_navigation_lease(tmp_path):
    fixture = NativeFixture(tmp_path)
    library = LibraryService(tmp_path, lambda: fixture.service)
    with ThreadPoolExecutor(max_workers=2) as executor:
        querying = executor.submit(library.query, profile='secondary', date='2030-01-02')
        try:
            assert fixture.entered['secondary'].wait(2)
            cleared = executor.submit(fixture.service.clear, 'secondary', confirmed=True)
            assert cleared.result(timeout=2)['status'] == 'clearing'
            with pytest.raises(CampusWebError) as error:
                querying.result(timeout=2)
            assert error.value.category == 'cancelled'
        finally:
            fixture.release['secondary'].set()
    assert fixture.service.states['secondary']['phase'] == 'clearing'


def test_close_does_not_wait_for_profile_lease_or_deadlock_with_rpc_completion(tmp_path):
    fixture = NativeFixture(tmp_path)
    library = LibraryService(tmp_path, lambda: fixture.service)
    with ThreadPoolExecutor(max_workers=2) as executor:
        querying = executor.submit(library.query, date='2030-01-02')
        try:
            assert fixture.entered['default'].wait(2)
            closing = executor.submit(fixture.service.close)
            closing.result(timeout=2)
            with pytest.raises(CampusWebError):
                querying.result(timeout=2)
        finally:
            fixture.release['default'].set()
    assert fixture.service.closed
