"""图书馆冷启动认证等待及只读恢复：不把未就绪误报为空，不重发预约写入。"""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from sjtu_learning_assistant import campus_library
from sjtu_learning_assistant.campus_library import LibraryService
from sjtu_learning_assistant.campus_web import CampusWebError


class Clock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        assert 0 < seconds <= .5
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def clock(monkeypatch):
    value = Clock()
    monkeypatch.setattr(campus_library, 'time', value, raising=False)
    return value


def state(profile='default', **changes):
    value = dict(profile=profile, site='library_seat', phase='loaded',
                 host='libseat.sjtu.edu.cn', auth='signed_in')
    value.update(changes)
    return value


def browser(tmp_path, clock, states, response=None):
    calls, opened = [], []
    web = SimpleNamespace(
        status=lambda: dict(states=deepcopy(states())),
        open=lambda site, profile: opened.append((site, profile)),
    )

    def rpc(site, profile, command, **kwargs):
        calls.append(dict(site=site, profile=profile, command=deepcopy(command),
                          at=clock.now, states=web.status()['states'], kwargs=kwargs))
        output = (response(len(calls), web) if callable(response) else response)
        if isinstance(output, Exception):
            raise output
        return deepcopy(output if output is not None else
                        dict(status='ready', verified=True, auth_verified=True, items=[]))

    web.rpc = rpc
    return LibraryService(tmp_path, lambda: web), web, calls, opened


def assert_read_failure(adapter, category, **kwargs):
    """就绪失败须作为能力失败暴露，不能输出已核验的空预约。"""
    try:
        output = adapter.query(**kwargs)
    except CampusWebError as error:
        assert error.category == category
        return error
    assert output['category'] == category
    assert output['status'] not in {'ready', 'verified'}
    assert output.get('verified') is not True
    assert output.get('absence_verified') is not True
    return SimpleNamespace(retryable=output.get('retryable') is True)


@pytest.mark.parametrize('initial_phase', ['opening', 'loaded', 'authenticating'])
@pytest.mark.parametrize('initial_auth', ['unknown', 'needs_login'])
def test_cold_query_waits_for_same_profile_sso_before_first_request(
        tmp_path, clock, initial_phase, initial_auth):
    def states():
        if clock.now < .4:
            return [state(phase=initial_phase, auth=initial_auth)]
        return [state()]

    adapter, _, calls, opened = browser(tmp_path, clock, states)
    output = adapter.query(date='2026-12-20', page=2, limit=10)
    assert output['status'] == 'ready' and output['verified']
    assert len(calls) == 1 and calls[0]['at'] >= .4
    assert calls[0]['states'][0]['auth'] == 'signed_in'
    assert calls[0]['command'] == dict(operation='library_request', action='bookings',
                                     date='2026-12-20', page=2, limit=10)
    assert opened == ([('library_seat', 'default')]
                      if initial_phase == 'loaded' else [])


def test_ready_query_and_legacy_facade_do_not_wait(tmp_path, clock):
    legacy = state()
    legacy.pop('auth')
    adapter, _, calls, _ = browser(tmp_path, clock, lambda: [legacy])
    assert adapter.query()['status'] == 'ready'
    assert len(calls) == 1 and not clock.sleeps


def test_initial_open_without_auth_waits_through_load_and_sso_before_first_rpc(tmp_path, clock):
    def states():
        if clock.now < .2:
            initial = state(phase='opening', host='')
            initial.pop('auth')
            return [initial]
        if clock.now < .4:
            return [state(auth='unknown')]
        return [state()]

    adapter, _, calls, opened = browser(tmp_path, clock, states)
    output = adapter.query(date='2026-12-20')
    assert output['status'] == 'ready' and output['verified']
    assert len(calls) == 1 and calls[0]['at'] >= .4
    assert calls[0]['states'][0]['phase'] == 'loaded'
    assert calls[0]['states'][0]['auth'] == 'signed_in'
    assert opened == [('library_seat', 'default')]


def test_authenticated_session_still_waits_until_reload_has_finished(tmp_path, clock):
    adapter, _, calls, opened = browser(tmp_path, clock, lambda: [
        state(phase='opening' if clock.now < .3 else 'loaded', auth='signed_in')])
    assert adapter.query(date='2026-12-20')['status'] == 'ready'
    assert len(calls) == 1 and calls[0]['at'] >= .3
    assert calls[0]['states'][0]['phase'] == 'loaded'
    assert not opened


def test_existing_jaccount_login_waits_bounded_without_rpc_or_navigation(tmp_path, clock):
    adapter, _, calls, opened = browser(tmp_path, clock, lambda: [
        state(phase='authenticating', host='jaccount.sjtu.edu.cn', auth='needs_login')],
        dict(status='failed', verified=False, submitted=False, category='authentication'))
    assert_read_failure(adapter, 'not_ready')
    # 官方 SSO 页面本身不能证明登录失效；等待现有衔接，不发 RPC 或重开网页。
    assert not calls and not opened and clock.sleeps
    assert 24 <= clock.now < 25


def test_wait_timeout_is_retryable_and_does_not_claim_empty_bookings(tmp_path, clock):
    adapter, _, calls, _ = browser(tmp_path, clock, lambda: [state(auth='unknown')])
    failure = assert_read_failure(adapter, 'not_ready', date='2026-12-20')
    assert failure.retryable and not calls
    assert 24 <= clock.now < 25


def test_wait_cancellation_stops_before_business_rpc(tmp_path, clock):
    adapter, _, calls, _ = browser(tmp_path, clock, lambda: [state(auth='unknown')])
    assert_read_failure(adapter, 'cancelled', cancel_check=lambda: clock.now >= .2)
    assert not calls and .2 <= clock.now < 1


def test_secondary_profile_cannot_use_default_authenticated_session(tmp_path, clock):
    adapter, _, calls, opened = browser(tmp_path, clock, lambda: [
        state(), state('secondary', auth='unknown')])
    failure = assert_read_failure(adapter, 'not_ready', profile='secondary')
    assert failure.retryable and not calls and opened == [('library_seat', 'secondary')]
    assert 24 <= clock.now < 25


def test_secondary_recovery_uses_only_selected_profile(tmp_path, clock):
    adapter, _, calls, _ = browser(tmp_path, clock, lambda: [
        state(auth='unknown'), state('secondary', auth='unknown' if clock.now < .4 else 'signed_in')])
    assert adapter.query(profile='secondary')['status'] == 'ready'
    assert len(calls) == 1 and calls[0]['profile'] == 'secondary'
    assert calls[0]['at'] >= .4


def test_user_navigation_during_auth_wait_does_not_reopen_or_retry(tmp_path, clock):
    adapter, _, calls, opened = browser(tmp_path, clock, lambda: [
        state(auth='unknown') if clock.now < .2 else state(site='portal', auth='signed_in')],
        dict(status='failed', verified=False, submitted=False, category='cancelled'))
    assert_read_failure(adapter, 'cancelled')
    assert len(calls) == 1 and opened == [('library_seat', 'default')] and .2 <= clock.now < 1


@pytest.mark.parametrize('action', ['bookings', 'availability', 'reconcile'])
@pytest.mark.parametrize('first_kind', ['authentication', 'not_ready'])
def test_only_read_recovers_once_after_same_session_is_authenticated(
        tmp_path, clock, action, first_kind):
    failed = False

    def states():
        return [state(auth='needs_login' if failed and clock.now < .4 else 'signed_in')]

    def response(number, web):
        nonlocal failed
        if number == 1:
            failed = True
            return dict(status='failed', verified=False, submitted=False, category=first_kind)
        return dict(status='ready', verified=True, auth_verified=True,
                    items=[dict(booking_id='1234567', seat='SYN-01')])

    adapter, _, calls, _ = browser(tmp_path, clock, states, response)
    target = dict(date='2026-12-20', page=2, limit=10)
    output = adapter._call('default', action, target)
    assert output['status'] == 'ready' and output['verified']
    assert len(calls) == 2 and calls[1]['at'] >= .4
    assert calls[0]['command'] == calls[1]['command']
    assert calls[1]['states'][0]['auth'] == 'signed_in'


def test_auth_wait_and_recovery_do_not_hold_or_share_a_request_lease(tmp_path, clock, monkeypatch):
    from contextlib import contextmanager

    depth, entered = 0, []
    failed = False

    class Gate:
        def __init__(self, root):
            assert root == tmp_path

        @contextmanager
        def enter(self, profile, target, **kwargs):
            nonlocal depth
            assert depth == 0
            entered.append((profile, target))
            depth += 1
            try:
                yield
            finally:
                depth -= 1

        def succeeded(self, profile, target):
            assert depth == 1

    def states():
        auth = 'signed_in' if clock.now >= (.6 if failed else .2) else 'unknown'
        return [state(auth=auth)]

    def response(number, web):
        nonlocal failed
        assert depth == 1
        failed = True
        return (dict(status='failed', verified=False, category='authentication') if number == 1
                else dict(status='ready', verified=True, items=[]))

    sleep = clock.sleep

    def wait(seconds):
        assert depth == 0, '认证等待必须释放官方请求租约'
        sleep(seconds)

    clock.sleep = wait
    monkeypatch.setattr(campus_library, 'FacilityRequestGate', Gate)
    adapter, web, calls, _ = browser(tmp_path, clock, states, response)
    web.root = tmp_path
    assert adapter.query()['status'] == 'ready'
    assert len(calls) == 2 and entered == [('default', 'library_seat')] * 2
    assert depth == 0


def test_loading_exception_can_recover_for_read_only(tmp_path, clock):
    failed = False

    def response(number, web):
        nonlocal failed
        failed = True
        return (CampusWebError('官方页面正在加载。', category='not_ready', retryable=True)
                if number == 1 else dict(status='ready', verified=True, items=[]))

    adapter, _, calls, _ = browser(tmp_path, clock, lambda: [
        state(auth='unknown' if failed and clock.now < .4 else 'signed_in')], response)
    assert adapter.query(date='2026-12-20')['status'] == 'ready'
    assert len(calls) == 2 and calls[1]['at'] >= .4


def test_second_auth_failure_is_returned_without_a_third_request(tmp_path, clock):
    adapter, _, calls, _ = browser(tmp_path, clock, lambda: [state()],
                                  dict(status='failed', verified=False, submitted=False,
                                       category='authentication'))
    assert_read_failure(adapter, 'authentication', date='2026-12-20')
    assert len(calls) == 2 and not clock.sleeps


@pytest.mark.parametrize('category', ['rate_limited', 'network_error', 'invalid_response'])
def test_other_read_failures_do_not_trigger_auth_retry(tmp_path, clock, category):
    adapter, _, calls, _ = browser(tmp_path, clock, lambda: [state()],
                                  dict(status='failed', verified=False, submitted=False, category=category))
    assert_read_failure(adapter, category)
    assert len(calls) == 1 and not clock.sleeps


@pytest.mark.parametrize('action', ['reserve', 'cancel'])
@pytest.mark.parametrize('response', [
    dict(status='failed', verified=False, submitted=False, category='authentication'),
    CampusWebError('认证尚未完成。', category='not_ready', retryable=True),
])
def test_write_is_never_waited_or_replayed(tmp_path, clock, action, response):
    adapter, _, calls, _ = browser(tmp_path, clock, lambda: [state(auth='unknown')], response)
    output = adapter._call('default', action, dict(request_id='1' * 32, seat='SYN-01'))
    assert output['status'] in {'failed', 'unknown'} and output.get('verified') is not True
    assert len(calls) == 1 and calls[0]['command']['action'] == action
    assert not clock.sleeps


def test_expired_loaded_session_explicitly_resumes_once(tmp_path, clock):
    adapter, _, calls, opened = browser(tmp_path, clock, lambda: [
        state(auth='needs_login' if clock.now < .3 else 'signed_in')])
    assert adapter.query(date='2026-12-20')['verified']
    assert opened == [('library_seat', 'default')]
    assert len(calls) == 1 and calls[0]['at'] >= .3


def test_own_resumed_sso_may_pass_through_jaccount_boundedly(tmp_path, clock):
    def states():
        if clock.now == 0:
            return [state(auth='needs_login')]
        if clock.now < .3:
            return [state(phase='authenticating', host='jaccount.sjtu.edu.cn', auth='unknown')]
        return [state()]
    adapter, _, calls, opened = browser(tmp_path, clock, states)
    assert adapter.query()['verified']
    assert opened == [('library_seat', 'default')]
    assert len(calls) == 1 and calls[0]['at'] >= .3


def test_failed_explicit_resume_does_not_loop_or_claim_empty(tmp_path, clock):
    adapter, _, calls, opened = browser(tmp_path, clock, lambda: [state(auth='needs_login')])
    assert_read_failure(adapter, 'not_ready')
    assert opened == [('library_seat', 'default')]
    assert not calls and 24 <= clock.now < 25


def test_secondary_expired_resume_never_opens_default_account(tmp_path, clock):
    adapter, _, calls, opened = browser(tmp_path, clock, lambda: [
        state(), state('secondary', auth='needs_login' if clock.now < .3 else 'signed_in')])
    assert adapter.query(profile='secondary')['verified']
    assert opened == [('library_seat', 'secondary')]
    assert len(calls) == 1 and calls[0]['profile'] == 'secondary'
