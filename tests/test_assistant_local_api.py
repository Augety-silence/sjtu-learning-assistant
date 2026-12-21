"""普通 AI 本机入口：原会话、双传输、真实桥留痕及权限边界。"""
from __future__ import annotations

from copy import deepcopy
import json
import os
import stat
import threading
import time
import uuid

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.assistant_local_api import AssistantLocalAPI
from sjtu_learning_assistant.campus_web import CampusWebError
from sjtu_learning_assistant import campus_web_automation as automation


SESSION_ID = "0ffb2b85-c933-42ec-80f8-919c37fb5f12"
OTHER_SESSION = "1104a3f0-5da1-4c94-b041-580204cb900a"
TASK_ID = "fe777974-2d48-4b5f-852e-d7dd55b314ba"


class RecordedInvoker:
    """合成桌面桥；所有调用和原始用户文本均可检查。"""

    def __init__(self):
        self.calls = []
        self.session = dict(
            id=SESSION_ID, model="deepseek-chat", thinking_depth="deep",
            preset_id="general", messages=[dict(role="user", content="已有原会话")],
        )
        self.bindings = [SESSION_ID]
        self.failure = None

    def __call__(self, action, payload):
        self.calls.append((action, deepcopy(payload)))
        if self.failure is not None and action == self.failure[0]:
            return deepcopy(self.failure[1])
        if action == "ai_chat_session":
            return dict(ok=True, data=deepcopy(self.session))
        if action == "ai_task_status":
            events = [dict(sequence=index + 1, kind="chat_binding", payload=dict(session_id=identity))
                      for index, identity in enumerate(self.bindings)]
            events.append(dict(sequence=20, kind="status", payload=dict(state="running")))
            cursor = payload.get("after_sequence", 0)
            return dict(ok=True, data=dict(task=dict(id=TASK_ID, status="running"),
                                          events=[event for event in events if event["sequence"] > cursor],
                                          next_sequence=20))
        if action == "ai_chat_stream_start":
            return dict(ok=True, data=dict(task=dict(id=TASK_ID, status="queued"), events=[]))
        if action == "ai_chat_steer":
            return dict(ok=True, data=dict(task_id=TASK_ID, user_message=dict(
                id=8, content=payload["content"], role="user")))
        pytest.fail(f"普通会话意外调用了其他桌面能力：{action}")


@pytest.fixture(params=["posix_socket", "in_process"])
def transport(request, tmp_path, monkeypatch):
    """实际 socket 与 Windows 使用的进程内协议分别验收。"""
    in_process = request.param == "in_process"
    if not in_process and os.name != "posix":
        pytest.skip("当前平台没有 Unix socket")
    monkeypatch.setattr(automation, "_in_process_transport", lambda: in_process)
    brokers = []

    def connect(invoker):
        root = tmp_path / str(len(brokers))
        root.mkdir()
        broker = automation.CampusWebBroker(
            root, lambda: pytest.fail("普通 AI 入口不得访问网页或业务能力"),
            assistant_invoker=invoker,
        ).start()
        brokers.append(broker)
        client = automation.CampusWebClient(root)
        if in_process:
            assert client.path is None
        else:
            assert client.path == broker.path
            assert stat.S_IMODE(broker.path.stat().st_mode) == 0o600
        return broker, client

    yield connect
    for broker in reversed(brokers):
        broker.close()


def test_original_session_result_is_returned_without_new_session(transport):
    invoker = RecordedInvoker()
    _, client = transport(invoker)
    result = client.call("assistant_chat_session", dict(session_id=SESSION_ID), SESSION_ID)
    assert result == invoker.session
    assert invoker.calls == [("ai_chat_session", dict(session_id=SESSION_ID))]


def large_session():
    """复现桌面 DTO 在两条消息和独立 trace 中重复带入同一执行详情。"""
    session = RecordedInvoker().session
    session.update(messages=[], traces=[], operation_receipts=[], active_task=None)
    for turn in range(21):
        trace_id = f"trace-{turn}"
        runs = [dict(tool_name="read_course_file", status="ok", result_summary=dict(text="文" * 1_500))]
        session["traces"].append(dict(id=trace_id, status="completed", steps=[], tool_runs=runs))
        for role in ("user", "assistant"):
            session["messages"].append(dict(id=str(len(session["messages"]) + 1), role=role,
                content=f"原始{role}第{turn}轮", trace_id=trace_id, tool_runs=runs))
    assert len(json.dumps(dict(result=session), ensure_ascii=False).encode("utf-8")) > automation.MAX_MESSAGE
    return session


def test_large_original_session_returns_latest_complete_pairs_without_mutating_history(transport):
    invoker = RecordedInvoker()
    invoker.session = large_session()
    original = deepcopy(invoker.session)
    _, client = transport(invoker)
    result = client.call("assistant_chat_session", dict(session_id=SESSION_ID), SESSION_ID)
    assert result["id"] == SESSION_ID
    assert (result["model"], result["thinking_depth"], result["preset_id"]) == ("deepseek-chat", "deep", "general")
    assert [row["id"] for row in result["messages"]][-2:] == ["41", "42"]
    assert result["messages"][0]["role"] == "user"
    assert result["messages"][-2:][0]["content"] == original["messages"][-2]["content"]
    window = result["history_window"]
    assert window["messages_total"] == 42 and window["has_older"] is True
    assert window["next_before_message_id"] == result["messages"][0]["id"]
    assert result["traces"][-1] == original["traces"][-1]
    assert result["messages"][-1]["tool_runs_trace_id"] == result["traces"][-1]["id"]
    assert "tool_runs" in result["messages"][-1]["local_view_omitted_fields"]
    assert len(automation._json(dict(result=result))) <= automation.MAX_MESSAGE
    assert invoker.session == original
    assert invoker.calls == [("ai_chat_session", dict(session_id=SESSION_ID))]


def test_history_pagination_uses_stable_message_anchor_and_keeps_pairs(transport):
    invoker = RecordedInvoker()
    invoker.session = large_session()
    _, client = transport(invoker)
    first = client.call("assistant_chat_session", dict(session_id=SESSION_ID, limit=3), SESSION_ID)
    assert [row["id"] for row in first["messages"]] == ["39", "40", "41", "42"]
    invoker.session["messages"].extend([dict(id="43", role="user", content="新问题"),
                                        dict(id="44", role="assistant", content="新回答")])
    second = client.call("assistant_chat_session", dict(session_id=SESSION_ID, limit=3,
        before_message_id=first["history_window"]["next_before_message_id"]), SESSION_ID)
    assert [row["id"] for row in second["messages"]] == ["35", "36", "37", "38"]
    assert second["history_window"]["next_before_message_id"] == "35"
    empty = client.call("assistant_chat_session", dict(session_id=SESSION_ID, before_message_id="1"), SESSION_ID)
    assert empty["messages"] == [] and empty["history_window"]["has_older"] is False
    with pytest.raises(CampusWebError) as error:
        client.call("assistant_chat_session", dict(session_id=SESSION_ID, before_message_id="missing"), SESSION_ID)
    assert error.value.category == "invalid_params"


@pytest.mark.parametrize("arguments", [dict(limit=True), dict(limit=0), dict(limit=101),
    dict(limit="2"), dict(before_message_id=""), dict(before_message_id=1), dict(before_message_id="x" * 37)])
def test_invalid_history_window_is_rejected_before_bridge(transport, arguments):
    invoker = RecordedInvoker()
    _, client = transport(invoker)
    with pytest.raises(CampusWebError) as error:
        client.call("assistant_chat_session", dict(session_id=SESSION_ID, **arguments), SESSION_ID)
    assert error.value.category == "invalid_params" and invoker.calls == []


def test_huge_single_trace_has_explicit_dto_omissions_and_task_status_stays_independent(transport):
    invoker = RecordedInvoker()
    invoker.session = large_session()
    invoker.session["traces"][-1]["tool_runs"][0]["result_summary"]["text"] = "文" * 150_000
    original = deepcopy(invoker.session)
    _, client = transport(invoker)
    result = client.call("assistant_chat_session", dict(session_id=SESSION_ID), SESSION_ID)
    assert result["messages"][-2]["content"] == original["messages"][-2]["content"]
    trace = result["traces"][-1]
    assert trace["id"] == original["traces"][-1]["id"]
    assert "tool_runs" in trace["local_view_omitted_fields"] and trace["tool_run_count"] == 1
    assert "tool_runs" not in trace and result["history_window"]["details_omitted"] is True
    snapshot = client.call("assistant_task_status", dict(task_id=TASK_ID), SESSION_ID)
    assert snapshot["task"]["id"] == TASK_ID and snapshot["events"][0]["kind"] == "chat_binding"
    assert invoker.session == original


def test_huge_message_preview_is_explicit_and_does_not_change_source_object():
    session = large_session()
    session["messages"][-1]["content"] = "文" * 150_000
    original = deepcopy(session)
    api = AssistantLocalAPI(lambda action, payload: dict(ok=True, data=session))
    result = api.dispatch("assistant_chat_session", dict(session_id=SESSION_ID), SESSION_ID)
    assert result["messages"][-2]["role"] == "user" and result["messages"][-1]["role"] == "assistant"
    assert result["messages"][-1]["content_truncated"] is True
    assert result["messages"][-1]["content_original_chars"] == 150_000
    assert len(automation._json(dict(result=result))) <= automation.MAX_MESSAGE
    assert session == original


def test_oversized_response_returns_structured_error_once_and_broker_remains_connected(transport, monkeypatch):
    broker, client = transport(RecordedInvoker())
    calls = []
    def oversized(request, **kwargs):
        calls.append(request)
        return dict(text="文" * 150_000)
    monkeypatch.setattr(broker, "dispatch", oversized)
    with pytest.raises(CampusWebError) as error:
        client.call("assistant_chat_session", dict(session_id=SESSION_ID), SESSION_ID)
    assert error.value.category == "response_too_large" and error.value.retryable is False
    assert len(calls) == 1
    monkeypatch.setattr(broker, "dispatch", lambda request, **kwargs: dict(connected=True))
    assert client.call("assistant_chat_session", dict(session_id=SESSION_ID), SESSION_ID) == dict(connected=True)


@pytest.mark.parametrize("text", ["就这个吧", "再试试", "全部弄一下"])
def test_short_message_keeps_saved_configuration_and_exact_user_input(transport, text):
    invoker = RecordedInvoker()
    broker, client = transport(invoker)
    arguments = dict(session_id=SESSION_ID, content=text)
    original = deepcopy(arguments)
    result = client.call("assistant_chat_stream_start", arguments, SESSION_ID)
    assert result["task"]["id"] == TASK_ID
    assert arguments == original
    assert invoker.calls == [
        ("ai_chat_session", dict(session_id=SESSION_ID)),
        ("ai_chat_stream_start", dict(
            session_id=SESSION_ID, content=text, model="deepseek-chat",
            thinking_depth="deep", preset_id="general")),
    ]
    assert not broker._library_retry_authorizations
    assert not broker.rows and not broker.library_proposals


def test_normal_frontend_options_are_forwarded_without_business_fields(transport):
    invoker = RecordedInvoker()
    _, client = transport(invoker)
    arguments = dict(session_id=SESSION_ID, content="你好", model="auto",
                     thinking_depth="standard", preset_id="general", attachment_ids=[],
                     skill_ids=[], page_context=dict(page_id="ai-chat"))
    client.call("assistant_chat_stream_start", arguments, SESSION_ID)
    assert invoker.calls[-1] == ("ai_chat_stream_start", arguments)


@pytest.mark.parametrize("operation,extra", [
    ("assistant_chat_session", {}),
    ("assistant_chat_stream_start", dict(content="就这个吧")),
    ("assistant_chat_steer", dict(task_id=TASK_ID, content="再试试", request_id="original-request")),
])
def test_foreign_session_is_rejected_before_bridge_access(transport, operation, extra):
    invoker = RecordedInvoker()
    _, client = transport(invoker)
    with pytest.raises(CampusWebError) as error:
        client.call(operation, dict(session_id=OTHER_SESSION, **extra), SESSION_ID)
    assert error.value.category == "forbidden"
    assert invoker.calls == []


def test_session_must_be_verified_by_actual_bridge(transport):
    invoker = RecordedInvoker()
    invoker.session["id"] = OTHER_SESSION
    _, client = transport(invoker)
    with pytest.raises(CampusWebError, match="原会话未核实"):
        client.call("assistant_chat_stream_start", dict(session_id=SESSION_ID, content="再试试"), SESSION_ID)
    assert [action for action, _ in invoker.calls] == ["ai_chat_session"]


def test_missing_original_session_preserves_bridge_error(transport):
    invoker = RecordedInvoker()
    invoker.failure = ("ai_chat_session", dict(ok=False, error=dict(
        code="operation_failed", message="对话不存在或已被删除。")))
    _, client = transport(invoker)
    with pytest.raises(CampusWebError, match="对话不存在") as error:
        client.call("assistant_chat_stream_start", dict(session_id=SESSION_ID, content="再试试"), SESSION_ID)
    assert error.value.category == "operation_failed"
    assert [action for action, _ in invoker.calls] == ["ai_chat_session"]


def test_status_checks_full_task_binding_before_forwarding_requested_cursor(transport):
    invoker = RecordedInvoker()
    _, client = transport(invoker)
    result = client.call("assistant_task_status", dict(task_id=TASK_ID, after_sequence=10), SESSION_ID)
    assert invoker.calls == [
        ("ai_task_status", dict(task_id=TASK_ID, after_sequence=0)),
        ("ai_task_status", dict(task_id=TASK_ID, after_sequence=10)),
    ]
    assert [event["sequence"] for event in result["events"]] == [20]


def test_zero_cursor_returns_verified_snapshot_without_duplicate_status_call(transport):
    invoker = RecordedInvoker()
    _, client = transport(invoker)
    result = client.call("assistant_task_status", dict(task_id=TASK_ID), SESSION_ID)
    assert result["events"][0]["payload"]["session_id"] == SESSION_ID
    assert invoker.calls == [("ai_task_status", dict(task_id=TASK_ID, after_sequence=0))]


@pytest.mark.parametrize("bindings", [[], [OTHER_SESSION], [SESSION_ID, OTHER_SESSION]])
def test_unbound_or_foreign_task_never_forwards_requested_cursor(transport, bindings):
    invoker = RecordedInvoker()
    invoker.bindings = bindings
    _, client = transport(invoker)
    with pytest.raises(CampusWebError, match="任务不属于") as error:
        client.call("assistant_task_status", dict(task_id=TASK_ID, after_sequence=10), SESSION_ID)
    assert error.value.category == "forbidden"
    assert invoker.calls == [("ai_task_status", dict(task_id=TASK_ID, after_sequence=0))]


@pytest.mark.parametrize("cursor", [False, True, -1, "0", 0.0, None])
def test_invalid_cursor_is_rejected_before_status_lookup(transport, cursor):
    invoker = RecordedInvoker()
    _, client = transport(invoker)
    with pytest.raises(CampusWebError):
        client.call("assistant_task_status", dict(task_id=TASK_ID, after_sequence=cursor), SESSION_ID)
    assert invoker.calls == []


def test_steering_preserves_original_request_identifier(transport):
    invoker = RecordedInvoker()
    _, client = transport(invoker)
    arguments = dict(session_id=SESSION_ID, task_id=TASK_ID, content="就这个吧",
                     request_id="original-client-request", attachment_ids=[])
    first = client.call("assistant_chat_steer", arguments, SESSION_ID)
    second = client.call("assistant_chat_steer", arguments, SESSION_ID)
    assert first == second
    assert [payload for action, payload in invoker.calls if action == "ai_chat_steer"] == [arguments, arguments]


@pytest.mark.parametrize("operation", [
    "assistant_invoke", "assistant_evaluate_js", "assistant_library_reserve",
    "assistant_library_cancel", "assistant_register_reserve_retry_authorization",
    "assistant_ai_chat_new",
])
def test_assistant_namespace_does_not_expose_arbitrary_invoke_js_or_business_authority(transport, operation):
    invoker = RecordedInvoker()
    _, client = transport(invoker)
    with pytest.raises(CampusWebError):
        client.call(operation, dict(session_id=SESSION_ID), SESSION_ID)
    assert invoker.calls == []
    assert not any(name.startswith("assistant_") for name in automation.TOOL_NAMES)


@pytest.mark.parametrize("field", [
    "script", "action", "date", "seat", "area_id", "authorization_nonce",
    "authorization_ref", "trusted_host", "confirmed", "access_mode",
])
def test_start_cannot_inject_business_target_or_authorization(transport, field):
    invoker = RecordedInvoker()
    _, client = transport(invoker)
    with pytest.raises(CampusWebError):
        client.call("assistant_chat_stream_start", dict(
            session_id=SESSION_ID, content="就这个吧", **{field: "synthetic-value"}), SESSION_ID)
    assert invoker.calls == []


def test_broker_without_real_desktop_invoker_reports_connection_error(transport):
    _, client = transport(None)
    with pytest.raises(CampusWebError) as error:
        client.call("assistant_chat_session", dict(session_id=SESSION_ID), SESSION_ID)
    assert error.value.category == "connection"


@pytest.mark.parametrize("operation,action,arguments", [
    ("assistant_chat_stream_start", "ai_chat_stream_start", dict(session_id=SESSION_ID, content="再试试")),
    ("assistant_chat_steer", "ai_chat_steer", dict(session_id=SESSION_ID, task_id=TASK_ID,
                                                 content="就这个吧", request_id="keep-this-id")),
    ("assistant_task_status", "ai_task_status", dict(task_id=TASK_ID)),
])
def test_failed_bridge_result_keeps_error_category_and_retryability(transport, operation, action, arguments):
    invoker = RecordedInvoker()
    invoker.failure = (action, dict(ok=False, error=dict(code="conflict", message="原任务已有冲突。", retryable=True)))
    _, client = transport(invoker)
    with pytest.raises(CampusWebError, match="原任务已有冲突") as error:
        client.call(operation, arguments, SESSION_ID)
    assert error.value.category == "conflict" and error.value.retryable is True


@pytest.mark.parametrize("response", [None, {}, {"ok": 1, "data": {}}, {"ok": True}, {"ok": True, "data": []}])
def test_malformed_bridge_success_is_not_reported_as_success(response):
    api = AssistantLocalAPI(lambda action, payload: response)
    with pytest.raises(CampusWebError) as error:
        api.dispatch("assistant_chat_session", dict(session_id=SESSION_ID), SESSION_ID)
    assert error.value.category == "protocol"


def test_real_bridge_keeps_original_chat_task_steering_and_trace(transport, tmp_path, monkeypatch):
    """实际 DashboardService + DesktopBridge + 两种传输；模型合成，无网页写入。"""
    from desktop_app import DesktopBridge
    from sjtu_learning_assistant.dashboard_service import DashboardService
    from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
    from sjtu_learning_assistant.local_settings import SettingsStore

    entered = threading.Event()
    release = threading.Event()
    requests = []
    invocations = []

    class SyntheticModel:
        supports_request_checks = True

        def __init__(self, *, model, **kwargs):
            self.model = model

        def close(self):
            pass

        def chat_completion(self, messages, **kwargs):
            requests.append(dict(model=self.model, messages=deepcopy(messages)))
            if len(requests) == 2:
                entered.set()
                assert release.wait(5), "合成模型未被测试释放"
                kwargs["request_check"]()
            return dict(content="收到，用一句话继续。", tool_calls=[])

    engine = create_engine(f"sqlite:///{tmp_path / 'normal-chat.db'}")
    bootstrap_sqlite(engine)
    settings = SettingsStore(tmp_path / "normal-settings.json")
    settings.update(dict(ai_key_saved=True))
    service = DashboardService(engine, archive_root=tmp_path / "archive", settings_store=settings,
                               local_projects_path=tmp_path / "normal-projects.json",
                               ai_key_loader=lambda: "synthetic-only", ai_client_factory=SyntheticModel)
    bridge = DesktopBridge(service)

    def invoke(action, arguments):
        invocations.append((action, deepcopy(arguments)))
        return bridge.invoke(action, arguments)

    broker, client = transport(invoke)
    monkeypatch.setattr(service, "_campus_web_client", lambda: client)
    identity = None
    try:
        original = service.ai_chat_new("deepseek-chat", "standard", "general")
        session_id = original["id"]
        service.ai_chat_send(session_id, "你好", "deepseek-chat", "standard", "general")
        before = service.ai_chat_session(session_id)
        task = client.call("assistant_chat_stream_start", dict(
            session_id=session_id, content="你好，请给我一句复习鼓励"), session_id)
        identity = task["task"]["id"]
        assert entered.wait(5), "未进入真实普通聊天模型调用"
        other = service.ai_chat_new("deepseek-chat", "standard", "general")["id"]
        with pytest.raises(CampusWebError, match="不属于"):
            client.call("assistant_chat_steer", dict(session_id=other, task_id=identity,
                        content="跨会话补充", request_id="foreign-message"), other)
        with pytest.raises(CampusWebError, match="任务不属于"):
            client.call("assistant_task_status", dict(task_id=identity, after_sequence=1), other)
        steering = dict(session_id=session_id, task_id=identity, content="请用一句话回答",
                        request_id="normal-ui-request-1")
        accepted = client.call("assistant_chat_steer", steering, session_id)
        assert client.call("assistant_chat_steer", steering, session_id) == accepted
        release.set()
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            snapshot = client.call("assistant_task_status", dict(task_id=identity), session_id)
            if snapshot["task"]["status"] in {"completed", "failed", "cancelled"}:
                break
            time.sleep(0.02)
        else:
            pytest.fail("真实普通聊天任务未在测试时限内终结")
        assert snapshot["task"]["status"] == "completed", snapshot["task"]
        after = client.call("assistant_chat_session", dict(session_id=session_id), session_id)
        assert after["id"] == session_id
        assert after["messages"][:2] == before["messages"]
        assert [row["content"] for row in after["messages"] if row["role"] == "user"] == [
            "你好", "你好，请给我一句复习鼓励", "请用一句话回答"]
        assert len(after["traces"]) == 2
        assert all(trace["status"] == "completed" for trace in after["traces"])
        assert after["operation_receipts"] == []
        events = snapshot["events"]
        assert {"chat_binding", "steering_requested", "steering_consumed", "steering_applied"} <= {
            event["kind"] for event in events}
        steering_events = [event for event in events if event["kind"] == "steering_requested"]
        assert len(steering_events) == 1
        assert steering_events[0]["payload"]["request_id"] == "normal-ui-request-1"
        assert [arguments for action, arguments in invocations if action == "ai_chat_stream_start"] == [dict(
            session_id=session_id, content="你好，请给我一句复习鼓励", model="deepseek-chat",
            thinking_depth="standard", preset_id="general")]
        assert not any(action in {"ai_chat_new", "test_ai_library_business_start", "library_reserve",
                                  "register_reserve_retry_authorization"} for action, _ in invocations)
        assert not broker._library_retry_authorizations and not broker.rows
        assert any("请用一句话回答" in str(request["messages"]) for request in requests[2:])
    finally:
        release.set()
        if identity:
            thread = service._ai_task_threads.get(identity)
            if thread:
                thread.join(5)
        service.close()
        engine.dispose()
