"""跟踪任务复用同账户图书馆认证；不触发真实网页或预约。"""
from contextlib import contextmanager
from copy import deepcopy
import datetime as dt
from types import SimpleNamespace

import pytest

from sjtu_learning_assistant import campus_library, campus_facilities_booking
from sjtu_learning_assistant.campus_facilities_booking import BookingService
from sjtu_learning_assistant.campus_web import CampusWebError
from sjtu_learning_assistant.facility_monitor import FacilityMonitorService, TZ
from tests.test_campus_library_auth_readiness import Clock, state
from tests.test_facilities_booking import candidate, plan


@pytest.fixture
def clock(monkeypatch):
    value = Clock()
    monkeypatch.setattr(campus_library, 'time', value)
    return value


def browser(clock, states, response=None):
    calls, opened = [], []
    lease_depth = 0

    @contextmanager
    def lease(profile, **kwargs):
        nonlocal lease_depth
        assert profile in {'default', 'secondary'} and lease_depth == 0
        lease_depth += 1
        try:
            yield
        finally:
            lease_depth -= 1

    def status():
        assert lease_depth == 1
        return dict(states=deepcopy(states()))

    def open_site(site, profile):
        assert lease_depth == 1
        opened.append((site, profile))

    def rpc(site, profile, arguments, **kwargs):
        assert lease_depth == 1 and site == 'library_seat'
        calls.append(dict(profile=profile, arguments=deepcopy(arguments), at=clock.now))
        output = response(len(calls)) if callable(response) else response
        if isinstance(output, Exception):
            raise output
        return deepcopy(output or dict(status='monitoring', available=False, scan_cursor=1, has_more=True))

    web = SimpleNamespace(status=status, open=open_site, rpc=rpc, profile_lease=lease)
    return BookingService(lambda: web), web, calls, opened


@pytest.mark.parametrize('phase', ['opening', 'loaded', 'authenticating'])
def test_tracker_waits_same_library_identity_before_first_rpc(clock, phase):
    adapter, _, calls, opened = browser(clock, lambda: [
        state(phase=phase, auth='unknown') if clock.now < .4 else state()])
    result = adapter.find_available(plan())
    assert result['status'] == 'monitoring' and result['scan_cursor'] == 1
    assert len(calls) == 1 and calls[0]['at'] >= .4
    assert calls[0]['arguments']['action'] == 'find'
    assert opened == ([('library_seat', 'default')] if phase == 'loaded' else [])


@pytest.mark.parametrize('failure', [
    dict(status='needs_login', needs_login=True),
    dict(error='正在恢复', category='not_ready'),
    CampusWebError('需认证', category='authentication'),
    CampusWebError('正在恢复', category='not_ready', retryable=True),
])
def test_tracker_only_retries_read_once_after_same_page_auth_recovers(clock, failure):
    failed = False

    def response(number):
        nonlocal failed
        failed = True
        return failure if number == 1 else dict(status='monitoring', available=False)

    adapter, _, calls, opened = browser(clock, lambda: [
        state(auth='unknown' if failed and clock.now < .4 else 'signed_in')], response)
    assert adapter.find_available(plan())['status'] == 'monitoring'
    assert len(calls) == 2 and calls[1]['at'] >= .4
    assert calls[0]['arguments'] == calls[1]['arguments']
    assert opened == [('library_seat', 'default')]


def test_auth_wait_releases_facility_request_gate_before_recovery(clock, monkeypatch, tmp_path):
    gate_depth = 0

    class Gate:
        def __init__(self, root):
            assert root == tmp_path

        @contextmanager
        def enter(self, profile, target, **kwargs):
            nonlocal gate_depth
            assert gate_depth == 0
            gate_depth += 1
            try:
                yield
            finally:
                gate_depth -= 1

        def succeeded(self, *args):
            assert gate_depth == 1

        def remaining(self, *args):
            return 0

    sleep = clock.sleep

    def wait(seconds):
        assert gate_depth == 0
        sleep(seconds)

    clock.sleep = wait
    monkeypatch.setattr(campus_facilities_booking, 'FacilityRequestGate', Gate)
    adapter, web, calls, _ = browser(clock, lambda: [state(auth='unknown' if clock.now < .3 else 'signed_in')])
    web.root = tmp_path
    assert adapter.find_available(plan())['status'] == 'monitoring'
    assert len(calls) == 1 and gate_depth == 0


def test_tracker_selects_business_context_and_cannot_borrow_default_identity(clock):
    adapter, web, calls, opened = browser(clock, lambda: [
        state(), state('secondary', auth='unknown')])
    selected = []
    adapter.provider = lambda: SimpleNamespace(
        for_site=lambda site, profile: selected.append((site, profile)) or web,
        status=lambda: (_ for _ in ()).throw(AssertionError('不能使用前台其他业务的状态')))
    request = dict(plan(), profile='secondary')
    with pytest.raises(CampusWebError) as failure:
        adapter.find_available(request)
    assert failure.value.category == 'not_ready' and failure.value.retryable
    assert selected == [('library_seat', 'secondary')]
    assert opened == [('library_seat', 'secondary')] and not calls


def test_tracker_cancel_during_auth_wait_cannot_read_or_book(clock):
    adapter, _, calls, _ = browser(clock, lambda: [state(auth='unknown')])
    with pytest.raises(CampusWebError) as failure:
        adapter.find_available(plan(), cancel_check=lambda: clock.now >= .2)
    assert failure.value.category == 'cancelled' and not calls


@pytest.mark.parametrize('failure', [dict(status='needs_login', needs_login=True),
                                     dict(error='正在恢复', category='not_ready')])
def test_tracker_second_auth_failure_does_not_make_a_third_request(clock, failure):
    adapter, _, calls, _ = browser(clock, lambda: [state()], failure)
    result = adapter.find_available(plan())
    assert result['status'] in {'needs_login', 'failed'} and len(calls) == 2
    assert result.get('available') is not True


def test_same_read_recovery_preserves_real_gate_and_scan_interval(clock, tmp_path):
    adapter, web, calls, _ = browser(clock, lambda: [state()], lambda number:
        dict(status='needs_login', needs_login=True) if number == 1 else
        dict(status='monitoring', available=False, scan_cursor=1))
    web.root = tmp_path
    assert adapter.find_available(plan())['status'] == 'monitoring'
    assert len(calls) == 2
    # 同轮身份恢复允许只读重试，之后新的扫描仍须遵守既有查询间隔。
    result = adapter.find_available(plan())
    assert result['category'] == 'conflict' and len(calls) == 2


def test_reconcile_auth_recovery_does_not_clear_existing_submission(clock):
    adapter, _, calls, _ = browser(clock, lambda: [
        state(auth='unknown' if clock.now < .3 else 'signed_in')], dict(status='unknown'))
    request = dict(plan(), candidate=candidate())
    result = adapter.reconcile(request, 'a' * 32)
    assert result['status'] == 'unknown' and 'submitted' not in result
    assert len(calls) == 1 and calls[0]['at'] >= .3
    assert calls[0]['arguments']['action'] == 'reconcile'
    assert calls[0]['arguments']['request_id'] == 'a' * 32


def test_confirmed_expired_login_remains_login_required(clock):
    adapter, _, calls, _ = browser(clock, lambda: [state(auth='needs_login', library_probe=dict(
        stage='needs_login', callback_received=True))])
    with pytest.raises(CampusWebError) as failure:
        adapter.find_available(plan())
    assert failure.value.category == 'authentication' and not calls


def test_book_never_waits_or_replays_when_login_response_is_uncertain(clock):
    adapter, _, calls, opened = browser(clock, lambda: [state(auth='unknown')],
        CampusWebError('需认证', category='authentication'))
    result = adapter.book(plan(), candidate(), 'a' * 32)
    assert result['status'] == 'needs_login' and result['submitted'] is False
    assert len(calls) == 1 and calls[0]['arguments']['action'] == 'book'
    assert not clock.sleeps and not opened


def test_persisted_login_required_tracker_recovers_without_new_grant_or_write(clock, tmp_path):
    adapter, _, calls, _ = browser(clock, lambda: [state()])
    now = lambda: dt.datetime(2026, 12, 25, 8, tzinfo=TZ)
    monitor = FacilityMonitorService(tmp_path, adapter, adapter, now=now)
    request = dict(plan(), mode='notify', grant=False)
    request.pop('id')
    task = monitor.save(request)
    with monitor._db() as db:
        old = monitor._get(db, task['id'])
        old.update(state='needs_login', message='请完成登录')
        monitor._put(db, old)
    restarted = FacilityMonitorService(tmp_path, adapter, adapter, now=now)
    result = restarted.check(task['id'])
    assert result['state'] == 'monitoring' and result['grant'] is False
    assert result['profile'] == 'default' and result['preferences'] == request['preferences']
    assert result['scan_cursor'] == 1 and result['has_more'] is True
    assert len(calls) == 1 and calls[0]['arguments']['action'] == 'find'
