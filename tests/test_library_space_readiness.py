"""空间打开过程不提前查询，不读取其它业务和账户的就绪状态。"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from sjtu_learning_assistant.campus_facilities import CampusFacilitiesService
from sjtu_learning_assistant.campus_web import CampusWebError


def web(states):
    adapter = SimpleNamespace(supported=True, open=Mock(), rpc=Mock(return_value={"status": "ok", "items": []}))
    adapter.status = Mock(side_effect=[{"states": rows} for rows in states])
    return adapter


def state(phase, profile="default", site="library_space"):
    return {"profile": profile, "site": site, "phase": phase}


def test_open_waits_for_same_business_before_first_read(monkeypatch):
    adapter = web([[state("loaded", site="meeting")], [], [state("opening")], [state("loaded")]])
    monkeypatch.setattr("sjtu_learning_assistant.campus_facilities.time.sleep", lambda _: None)
    result = CampusFacilitiesService(lambda: adapter)._space_rpc(adapter, "default", {"action": "spaces"})
    assert result["status"] == "ok"
    adapter.open.assert_called_once_with("library_space", "default")
    adapter.rpc.assert_called_once_with("library_space", "default", {"action": "spaces", "operation": "facilities_request"})
    assert adapter.status.call_count == 4


def test_authenticating_is_not_reopened(monkeypatch):
    adapter = web([[state("authenticating")], [state("loaded")]])
    monkeypatch.setattr("sjtu_learning_assistant.campus_facilities.time.sleep", lambda _: None)
    CampusFacilitiesService(lambda: adapter)._space_rpc(adapter, "default", {"action": "spaces"})
    adapter.open.assert_not_called()
    assert adapter.rpc.call_count == 1


def test_other_profile_cannot_authorize_current_read(monkeypatch):
    adapter = web([[state("loaded", "secondary")], [state("opening")]])
    monkeypatch.setattr("sjtu_learning_assistant.campus_facilities.time.monotonic", Mock(side_effect=[0, 13]))
    with pytest.raises(CampusWebError) as error:
        CampusFacilitiesService(lambda: adapter)._space_rpc(adapter, "default", {"action": "spaces"})
    assert error.value.category == "not_ready"
    adapter.rpc.assert_not_called()


def test_cancel_and_failure_do_not_query():
    adapter = web([[state("error")]])
    with pytest.raises(CampusWebError) as error:
        CampusFacilitiesService(lambda: adapter)._space_rpc(adapter, "default", {"action": "spaces"})
    assert error.value.category == "not_ready"
    adapter.rpc.assert_not_called()
    with pytest.raises(CampusWebError) as error:
        CampusFacilitiesService(lambda: adapter)._space_rpc(adapter, "default", {"action": "spaces"}, lambda: True)
    assert error.value.category == "cancelled"
    adapter.open.assert_not_called()


def test_rpc_failure_is_not_repeated():
    adapter = web([[state("loaded")]])
    adapter.rpc.side_effect = CampusWebError("官网认证失败", category="authentication")
    with pytest.raises(CampusWebError):
        CampusFacilitiesService(lambda: adapter)._space_rpc(adapter, "default", {"action": "spaces"})
    assert adapter.rpc.call_count == 1


def authenticated(phase='loaded', auth='signed_in', **changes):
    return dict(state(phase), host='libspace.sjtu.edu.cn',
                url='https://libspace.sjtu.edu.cn/', auth=auth, **changes)


def test_native_unknown_identity_waits_for_existing_sso_before_one_read(monkeypatch):
    adapter = web([[authenticated(auth='unknown')],
                   [dict(state('authenticating'), host='jaccount.sjtu.edu.cn', auth='needs_login')],
                   [authenticated(auth='unknown')], [authenticated()]])
    monkeypatch.setattr('sjtu_learning_assistant.campus_facilities.time.sleep', lambda _: None)
    CampusFacilitiesService(lambda: adapter)._space_rpc(adapter, 'default', {'action': 'spaces'})
    adapter.open.assert_called_once_with('library_space', 'default')
    assert adapter.status.call_count == 4 and adapter.rpc.call_count == 1


@pytest.mark.parametrize('url', ['http://libspace.sjtu.edu.cn/', 'https://example.com/', None])
def test_native_signed_in_without_verified_https_origin_never_starts_read(monkeypatch, url):
    current = authenticated(); current['url'] = url
    adapter = web([[current]])
    monkeypatch.setattr('sjtu_learning_assistant.campus_facilities.time.monotonic', Mock(side_effect=[0, 13]))
    with pytest.raises(CampusWebError) as caught:
        CampusFacilitiesService(lambda: adapter)._space_rpc(adapter, 'default', {'action': 'spaces'})
    assert caught.value.category == 'not_ready'
    adapter.rpc.assert_not_called(); adapter.open.assert_not_called()


@pytest.mark.parametrize('action', ['spaces', 'library_bookings'])
def test_confirmed_same_context_navigation_requeries_once_with_original_parameters(monkeypatch, action):
    from contextlib import contextmanager
    leases = []
    @contextmanager
    def lease(profile, cancel_check=None):
        leases.append(('enter', profile, cancel_check))
        yield
        leases.append(('exit', profile, cancel_check))
    adapter = web([[authenticated()],
                   [dict(state('authenticating'), host='jaccount.sjtu.edu.cn', auth='needs_login')],
                   [authenticated(auth='unknown')], [authenticated()]])
    adapter.profile_lease = lease
    error = CampusWebError('同一空间页面导航代际已变化。', category='navigation_changed', retryable=True)
    adapter.rpc.side_effect = [error, {'status': 'ok', 'items': []}]
    monkeypatch.setattr('sjtu_learning_assistant.campus_facilities.time.sleep', lambda _: None)
    check = lambda: False
    command = {'action': action, 'date': '2026-12-22', 'campus': 'official-3'}
    result = CampusFacilitiesService(lambda: adapter)._space_rpc(adapter, 'default', command, check)
    assert result == {'status': 'ok', 'items': []}
    assert adapter.rpc.call_count == 2 and adapter.rpc.call_args_list[0] == adapter.rpc.call_args_list[1]
    adapter.open.assert_not_called()
    assert leases == [('enter', 'default', check), ('exit', 'default', check)]


@pytest.mark.parametrize('category', ['cancelled', 'authentication', 'network_error', 'timeout', 'conflict'])
def test_cancelled_or_unclassified_error_never_requeries_current_signed_in_page(category):
    adapter = web([[authenticated()]])
    error = CampusWebError('校园会话或页面已变化，请重新读取。', category=category)
    adapter.rpc.side_effect = error
    with pytest.raises(CampusWebError) as caught:
        CampusFacilitiesService(lambda: adapter)._space_rpc(adapter, 'default', {'action': 'spaces'})
    assert caught.value is error and adapter.rpc.call_count == 1
    assert adapter.status.call_count == 1
    adapter.open.assert_not_called()


@pytest.mark.parametrize('change', [
    dict(profile='secondary'), dict(site='meeting'), dict(phase='closed'), dict(phase='clearing'),
    dict(host='scseat.sjtu.edu.cn'), dict(url='http://libspace.sjtu.edu.cn/'),
    dict(url='https://example.com/'), dict(url='https://libspace.sjtu.edu.cn:443/'),
    dict(url='https://[bad'), dict(auth=None), dict(auth='restricted'),
])
def test_navigation_recovery_rejects_changed_account_site_host_or_missing_identity(change):
    current = authenticated(); current.update(change)
    adapter = web([[authenticated()], [current]])
    error = CampusWebError('同一空间页面导航代际已变化。', category='navigation_changed')
    adapter.rpc.side_effect = error
    with pytest.raises(CampusWebError) as caught:
        CampusFacilitiesService(lambda: adapter)._space_rpc(adapter, 'default', {'action': 'spaces'})
    assert caught.value is error and adapter.rpc.call_count == 1
    adapter.open.assert_not_called()


def test_second_navigation_error_does_not_create_a_third_read():
    adapter = web([[authenticated()], [authenticated()]])
    first = CampusWebError('导航已变化。', category='navigation_changed')
    second = CampusWebError('又一次导航已变化。', category='navigation_changed')
    adapter.rpc.side_effect = [first, second]
    with pytest.raises(CampusWebError) as caught:
        CampusFacilitiesService(lambda: adapter)._space_rpc(adapter, 'default', {'action': 'spaces'})
    assert caught.value is second and adapter.rpc.call_count == 2


def test_navigation_recovery_retains_original_deadline(monkeypatch):
    adapter = web([[authenticated()], [authenticated()]])
    error = CampusWebError('导航已变化。', category='navigation_changed')
    adapter.rpc.side_effect = error
    monkeypatch.setattr('sjtu_learning_assistant.campus_facilities.time.monotonic', Mock(side_effect=[0, 13]))
    with pytest.raises(CampusWebError) as caught:
        CampusFacilitiesService(lambda: adapter)._space_rpc(adapter, 'default', {'action': 'spaces'})
    assert caught.value is error and adapter.rpc.call_count == 1


def test_task_cancellation_after_navigation_error_prevents_second_read():
    adapter = web([[authenticated()]])
    adapter.rpc.side_effect = CampusWebError('导航已变化。', category='navigation_changed')
    check = Mock(side_effect=[False, True])
    with pytest.raises(CampusWebError) as caught:
        CampusFacilitiesService(lambda: adapter)._space_rpc(adapter, 'default', {'action': 'spaces'}, check)
    assert caught.value.category == 'cancelled' and adapter.rpc.call_count == 1


@pytest.mark.parametrize('action', ['reserve', 'cancel', 'rooms', None])
def test_navigation_recovery_is_limited_to_space_read_actions(action):
    adapter = web([[authenticated()]])
    error = CampusWebError('导航已变化。', category='navigation_changed')
    adapter.rpc.side_effect = error
    with pytest.raises(CampusWebError) as caught:
        CampusFacilitiesService(lambda: adapter)._space_rpc(adapter, 'default', {'action': action})
    assert caught.value is error and adapter.rpc.call_count == 1


class LocalClock:
    def __init__(self):
        self.value = 100.0
        self.sleeps = []
        self.on_sleep = None
    def now(self):
        return self.value
    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.value += seconds
        if self.on_sleep:
            self.on_sleep()


def local_spacing(monkeypatch, tmp_path):
    from sjtu_learning_assistant.campus_facilities import FacilityRequestGate
    clock = LocalClock()
    monkeypatch.setattr('sjtu_learning_assistant.campus_facilities.time.time', clock.now)
    monkeypatch.setattr('sjtu_learning_assistant.campus_facilities.time.monotonic', clock.now)
    monkeypatch.setattr('sjtu_learning_assistant.campus_facilities.time.sleep', clock.sleep)
    adapter = web([[authenticated()]])
    adapter.status.side_effect = None
    adapter.status.return_value = {'states': [authenticated()]}
    adapter.root = tmp_path
    service = CampusFacilitiesService(lambda: adapter)
    gate = FacilityRequestGate(tmp_path, clock=clock.now)
    return clock, adapter, service, gate


def test_actual_menu_then_list_loop_keeps_two_second_persistent_spacing(monkeypatch, tmp_path):
    from sqlalchemy import create_engine
    from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
    from test_library_space_query_scope import REQUEST, NOW, BASE, CAMPUSES, NoModel, menu, listing
    clock, adapter, service, gate = local_spacing(monkeypatch, tmp_path)
    times = []
    def rpc(site, profile, arguments):
        times.append(clock.now())
        assert site == 'library_space' and profile == 'default'
        return menu() if len(times) == 1 else listing()
    adapter.rpc.side_effect = rpc
    class Client:
        def call(self, operation, arguments, scope):
            assert operation == 'facilities_query'
            return service.dispatch(arguments['action'], arguments)
    engine = create_engine('sqlite://')
    try:
        registry = ReadOnlyToolRegistry(engine, campus_web=Client(), now_provider=lambda: NOW)
        result = AgentLoop(NoModel(), registry, PresetLoader().get('general')).run(
            [dict(role='user', content=REQUEST)], user_text=REQUEST, max_tokens=400, temperature=0)
        assert result.status == 'completed'
        assert [row['tool_name'] for row in result.tool_runs] == ['campus_facilities_query'] * 2
        assert all(row['status'] == 'ok' for row in result.tool_runs)
        assert len(times) == 2 and times[1] - times[0] >= 2
        assert sum(clock.sleeps) == pytest.approx(2) and max(clock.sleeps) <= .1
        with gate._db() as db:
            row = db.execute('SELECT owner,lease,next_read FROM gates WHERE scope=?', ('default:library_space',)).fetchone()
        assert row[0] is None and row[1] == 0 and row[2] == clock.now() + 2
        args = [call.args[2] for call in adapter.rpc.call_args_list]
        assert args == [dict(BASE, operation='facilities_request'),
                        dict(BASE, campus=CAMPUSES[0]['id'], operation='facilities_request')]
    finally:
        engine.dispose()


@pytest.mark.parametrize('action', ['spaces', 'library_bookings'])
def test_local_spacing_waits_before_first_send_for_space_reads(monkeypatch, tmp_path, action):
    clock, adapter, service, gate = local_spacing(monkeypatch, tmp_path)
    with gate.enter('default', 'library_space', interval=2):
        pass
    service.dispatch(action, {})
    assert sum(clock.sleeps) == pytest.approx(2) and adapter.rpc.call_count == 1


@pytest.mark.parametrize('field,value,category', [
    ('lease', 145, 'conflict'), ('cooldown', 160, 'rate_limited'), ('next_read', 103, 'conflict'),
])
def test_active_cooldown_or_over_two_seconds_is_not_waited_or_bypassed(monkeypatch, tmp_path, field, value, category):
    clock, adapter, service, gate = local_spacing(monkeypatch, tmp_path)
    with gate._db() as db:
        db.execute('INSERT INTO gates(scope,owner,lease,next_read,cooldown) VALUES (?,?,?,?,?)',
                   ('default:library_space', 'another-reader' if field == 'lease' else None,
                    value if field == 'lease' else 0, value if field == 'next_read' else 102,
                    value if field == 'cooldown' else 0))
    with pytest.raises(CampusWebError) as caught:
        service.dispatch('spaces', {})
    assert caught.value.category == category and not clock.sleeps
    adapter.rpc.assert_not_called()
    with gate._db() as db:
        if field == 'lease':
            assert db.execute('SELECT owner,lease FROM gates').fetchone() == ('another-reader', 145)


def test_spacing_cancellation_stops_before_send_and_leaves_gate_unclaimed(monkeypatch, tmp_path):
    clock, adapter, service, gate = local_spacing(monkeypatch, tmp_path)
    with gate.enter('default', 'library_space', interval=2):
        pass
    with pytest.raises(CampusWebError) as caught:
        service.dispatch('spaces', {}, cancel_check=lambda: bool(clock.sleeps))
    assert caught.value.category == 'cancelled' and sum(clock.sleeps) <= .1
    adapter.rpc.assert_not_called()
    with gate._db() as db:
        assert db.execute('SELECT owner,lease,next_read FROM gates').fetchone() == (None, 0, 102)


@pytest.mark.parametrize('field,value,category', [('lease', 145, 'conflict'), ('cooldown', 160, 'rate_limited')])
def test_new_active_lease_or_cooldown_during_spacing_is_rechecked_by_enter(monkeypatch, tmp_path, field, value, category):
    clock, adapter, service, gate = local_spacing(monkeypatch, tmp_path)
    with gate.enter('default', 'library_space', interval=2):
        pass
    def changed():
        with gate._db() as db:
            if field == 'lease':
                db.execute('UPDATE gates SET lease=?,owner=?', (value, 'another-reader'))
            else:
                db.execute('UPDATE gates SET cooldown=?', (value,))
    clock.on_sleep = changed
    with pytest.raises(CampusWebError) as caught:
        service.dispatch('spaces', {})
    assert caught.value.category == category and sum(clock.sleeps) == pytest.approx(2)
    adapter.rpc.assert_not_called()


def test_other_business_preserves_original_nonblocking_interval(monkeypatch, tmp_path):
    clock, adapter, service, gate = local_spacing(monkeypatch, tmp_path)
    with gate.enter('default', 'meeting', interval=2):
        pass
    with pytest.raises(CampusWebError) as caught:
        service.dispatch('rooms', {})
    assert caught.value.category == 'conflict' and not clock.sleeps
    adapter.rpc.assert_not_called()
