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
