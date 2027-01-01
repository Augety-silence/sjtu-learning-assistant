from __future__ import annotations

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from sjtu_learning_assistant.ai_classifier import AIClassificationError, OpenAIClassificationClient
from sjtu_learning_assistant.ai_tasks import (
    AIBudgetExceeded,
    AITaskError,
    AITaskLedger,
    BudgetedAIClient,
    normalize_page_context,
)
from sjtu_learning_assistant.models import AITask, AIUsageRecord, Base


def ledger() -> AITaskLedger:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    return AITaskLedger(engine)


def test_page_context_is_bounded_and_task_budget_is_persisted():
    value = normalize_page_context(
        {
            "page_id": "calendar",
            "source": "page-header",
            "title": "日程",
            "entity_ids": [1, "event-2", 1],
            "selection": {"week": "current"},
        }
    )
    assert value["entity_ids"] == ["1", "event-2"]
    store = ledger()
    created = store.create(value, model="deepseek-chat")
    task = created["task"]
    assert task["page_id"] == "calendar"
    assert task["budget"] == {
        "input_tokens": 4000,
        "output_tokens": 1000,
        "max_model_calls": 1,
    }
    store.start(task["id"])
    call_index, allowed = store.reserve_call(task["id"], 1400)
    assert (call_index, allowed) == (1, 1000)
    store.record_call(
        task["id"],
        call_index,
        model="deepseek-chat",
        requested_output_tokens=allowed,
        response={
            "usage": {"prompt_tokens": 31, "completion_tokens": 7, "total_tokens": 38},
            "response_metadata": {"finish_reason": "stop"},
        },
    )
    with pytest.raises(AIBudgetExceeded):
        store.reserve_call(task["id"], 1)
    snapshot = store.get(task["id"])
    assert snapshot["task"]["usage"]["total_tokens"] == 38
    assert [event["kind"] for event in snapshot["events"]] == [
        "queued",
        "running",
        "model_call_reserved",
        "usage",
    ]


def _small_budget_task(store, budget):
    task_id = store.create(None)["task"]["id"]
    with Session(store.engine) as db, db.begin():
        db.get(AITask, task_id).output_token_budget = budget
    store.start(task_id)
    return task_id


def test_budget_snapshot_uses_one_read_and_never_flushes_or_estimates():
    from sqlalchemy import event

    store = ledger()
    task_id = _small_budget_task(store, 1000)
    first, _ = store.reserve_call(task_id, 350)
    store.reserve_call(task_id, 300)
    store.record_call(task_id, first, model="fake", requested_output_tokens=350, response={
        "usage": {"prompt_tokens": 42, "completion_tokens": 25, "total_tokens": 67},
    })
    with Session(store.engine) as db:
        row = db.get(AITask, task_id)
        expected = store._remaining_output(db, row)
        # The helper must not flush unrelated caller changes or trust stale ORM values.
        row.prompt_tokens = 777
        row.charged_output_tokens = 777
        queries = []
        def collect(conn, cursor, statement, parameters, context, executemany):
            queries.append(statement.split()[0].upper())
        event.listen(store.engine, 'before_cursor_execute', collect)
        try:
            result = store.output_budget_snapshot(db, row)
        finally:
            event.remove(store.engine, 'before_cursor_execute', collect)
        assert queries == ['SELECT']
        assert result == {"output_limit": 1000, "output_charged": 25, "output_pending_reserved": 300,
                          "output_remaining": expected, "input_reported": 42, "input_estimate": None,
                          "input_estimate_basis": "仅累计供应商已上报的输入 Token；未上报用量未知，无下一次请求的输入估算。"}
        assert expected == 675
        db.rollback()


@pytest.mark.parametrize("entries,charged,held,remaining", [
    ("empty", 0, 0, 1000), ("inflight", 0, 300, 700), ("unknown", 300, 0, 700),
    ("legacy_gap", 0, None, 0), ("overrun", 600, None, 0),
    ("invalid_reservation", 0, None, 0), ("legacy_reported", 40, 0, 960),
])
def test_budget_snapshot_agrees_with_admission_including_frozen_ledgers(entries, charged, held, remaining):
    store = ledger()
    identity = _small_budget_task(store, 1000)
    if entries in {"inflight", "unknown", "overrun"}:
        first, cap = store.reserve_call(identity, 300)
        if entries != "inflight":
            store.record_call(identity, first, model="fake", requested_output_tokens=cap, response=(
                {"usage": {"prompt_tokens": 10, "completion_tokens": 600}}
                if entries == "overrun" else None
            ))
    elif entries in {"legacy_gap", "legacy_reported"}:
        with Session(store.engine) as db, db.begin():
            row = db.get(AITask, identity)
            row.model_calls = 1
            if entries == "legacy_reported":
                row.charged_output_tokens, row.prompt_tokens = 40, 15
                db.add(AIUsageRecord(task_id=identity, call_index=1, model="fake", charged_output_tokens=40,
                                     usage_status="reported", completion_tokens=40, prompt_tokens=15))
    elif entries == "invalid_reservation":
        store.append_event(identity, "model_call_reserved", {"call_index": 3, "output_tokens": 300})
    with Session(store.engine) as db:
        row = db.get(AITask, identity)
        snapshot = store.output_budget_snapshot(db, row)
        assert (snapshot["output_charged"], snapshot["output_pending_reserved"],
                snapshot["output_remaining"]) == (charged, held, remaining)
        assert snapshot["input_estimate"] is None
        assert snapshot["input_reported"] == (10 if entries == "overrun" else 15 if entries == "legacy_reported" else 0)
        if held is None:
            with pytest.raises(AIBudgetExceeded):
                store._remaining_output(db, row)
        else:
            assert store._remaining_output(db, row) == remaining


def test_concurrent_agents_and_reopen_cannot_reuse_outstanding_output(tmp_path):
    url = f"sqlite+pysqlite:///{tmp_path / 'output-ledger.sqlite'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    store = AITaskLedger(engine)
    identity = _small_budget_task(store, 800)
    barrier = Barrier(4)

    def reserve(_):
        worker = create_engine(url)  # independent connection pool per agent
        try:
            barrier.wait(timeout=10)
            try:
                return AITaskLedger(worker).reserve_call(identity, 400)
            except AIBudgetExceeded:
                return None
        finally:
            worker.dispose()

    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            winners = [reservation for reservation in pool.map(reserve, range(4)) if reservation]
        assert sorted(winners) == [(1, 400), (2, 400)]
    finally:
        engine.dispose()

    # No usage was written: simulate workers lost after a committed reservation.
    engine = create_engine(url)
    store = AITaskLedger(engine)
    try:
        with pytest.raises(AIBudgetExceeded):
            store.reserve_call(identity, 256)
        observed = {"prompt_tokens": 12, "completion_tokens": 25, "total_tokens": 37}
        assert store.record_call(identity, 2, model="fake", requested_output_tokens=1,
                                 response={"usage": observed}) == observed
        assert store.record_call(identity, 2, model="fake", requested_output_tokens=400,
                                 response=None) == observed
        assert store.reserve_call(identity, 500) == (3, 375)
        task = store.get(identity)
        assert task["task"]["usage"]["charged_output_tokens"] == 25
        assert [e["kind"] for e in task["events"]].count("usage") == 1
    finally:
        engine.dispose()


def test_process_exit_leaves_committed_reservation_charged_to_remaining_budget(tmp_path):
    url = f"sqlite+pysqlite:///{tmp_path / 'crash-ledger.sqlite'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    identity = _small_budget_task(AITaskLedger(engine), 600)
    engine.dispose()

    child = """
import os
import sys
from sqlalchemy import create_engine
from sjtu_learning_assistant.ai_tasks import AITaskLedger
ledger = AITaskLedger(create_engine(sys.argv[1]))
assert ledger.reserve_call(sys.argv[2], 300) == (1, 300)
os._exit(23)
"""
    process = subprocess.run([sys.executable, "-B", "-c", child, url, identity],
                             capture_output=True, text=True, timeout=20)
    assert process.returncode == 23, process.stderr
    engine = create_engine(url)
    try:
        store = AITaskLedger(engine)
        assert store.reserve_call(identity, 600) == (2, 300)
        with pytest.raises(AIBudgetExceeded):
            store.reserve_call(identity, 256)
    finally:
        engine.dispose()


@pytest.mark.parametrize("stream", [False, True])
def test_real_transport_output_floor_is_reserved_and_never_reaches_next_request(stream):
    store = ledger()
    identity = _small_budget_task(store, 511)
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        if stream:
            return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n',
                                  headers={"content-type": "text/event-stream"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]})

    raw = OpenAIClassificationClient(api_key="fake", transport=httpx.MockTransport(handler), limiter=lambda: None)
    client = BudgetedAIClient(raw, store, identity)
    call = client.chat_completion_stream if stream else client.chat_completion
    messages = [{"role": "user", "content": "synthetic"}]
    try:
        assert call(messages, max_tokens=5)["content"] == "ok"
        with pytest.raises(AIBudgetExceeded):
            call(messages, max_tokens=5)
    finally:
        raw.close()
    assert [body["max_tokens"] for body in sent] == [256]
    assert store.get(identity)["task"]["usage"]["charged_output_tokens"] == 256


@pytest.mark.parametrize("usage,status,charged", [
    ({}, "unknown", 400),
    ({"completion_tokens": 5}, "partial", 400),
    ({"prompt_tokens": 12, "completion_tokens": 0}, "partial", 400),
    ({"prompt_tokens": 12, "completion_tokens": 50, "reasoning_tokens": 49}, "reported", 50),
    ({"prompt_tokens": 12, "completion_tokens": 50, "reasoning_tokens": 410}, "partial", 410),
    ({"prompt_tokens": 12, "completion_tokens": 410, "reasoning_tokens": 390}, "reported", 410),
])
def test_settlement_uses_durable_cap_and_reasoning_is_not_double_counted(usage, status, charged):
    store = ledger()
    identity = _small_budget_task(store, 1500)
    index, _ = store.reserve_call(identity, 400)
    store.record_call(identity, index, model="fake", requested_output_tokens=1, response={"usage": usage})
    event = store.get(identity)["events"][-1]["payload"]
    assert (event["status"], event["charged_output_tokens"], event["output_cap_exceeded"]) == (
        status, charged, charged > 400,
    )
    if charged > 400:
        with pytest.raises(AIBudgetExceeded, match="超过本地预留"):
            store.reserve_call(identity, 256)
    else:
        assert store.reserve_call(identity, 1500) == (2, 1500 - charged)


def test_interrupted_client_does_not_refund_provisional_reported_counts():
    store = ledger()
    identity = _small_budget_task(store, 900)

    class InterruptedClient:
        model = "fake"

        def chat_completion(self, messages, **kwargs):
            exc = RuntimeError("synthetic interruption")
            exc.partial_response = {"usage": {"prompt_tokens": 11, "completion_tokens": 12, "total_tokens": 23}}
            raise exc

    with pytest.raises(RuntimeError, match="synthetic interruption"):
        BudgetedAIClient(InterruptedClient(), store, identity).chat_completion([], max_tokens=400)
    assert store.get(identity)["task"]["usage"]["charged_output_tokens"] == 400
    assert store.reserve_call(identity, 900) == (2, 500)


@pytest.mark.parametrize("legacy", ["reported", "missing", "unpriced", "priced_unknown"])
def test_existing_ledger_budget_never_resets(legacy):
    store = ledger()
    identity = _small_budget_task(store, 850)
    with Session(store.engine) as db, db.begin():
        task = db.get(AITask, identity)
        task.model_calls = 1
        if legacy != "missing":
            good = legacy == "reported"
            charge = 300 if legacy != "unpriced" else 5
            task.charged_output_tokens = charge
            db.add(AIUsageRecord(task_id=identity, call_index=1, model="fake", charged_output_tokens=charge,
                                 usage_status="reported" if good else "unknown",
                                 prompt_tokens=30 if good else None, completion_tokens=300 if good else None,
                                 total_tokens=330 if good else None))
    if legacy in {"missing", "unpriced"}:
        with pytest.raises(AIBudgetExceeded, match="历史模型用量"):
            store.reserve_call(identity, 850)
    else:
        assert store.reserve_call(identity, 850) == (2, 550)


def test_stale_owner_recovery_does_not_fail_replacement_and_honors_cancel(monkeypatch):
    store = ledger()
    identity = _small_budget_task(store, 800)
    store.append_event(identity, "runtime_owner", {"pid": 90000, "execution_id": "old"})

    def replace_owner(_):
        with store.register_execution(identity) as owner, Session(store.engine) as db, db.begin():
            assert store.lock_task_row(db, identity).status == "running"
            store._event(db, identity, "runtime_owner", owner)
        return False  # prior PID is dead, but the event inspected is stale

    with monkeypatch.context() as patch:
        patch.setattr(store, "_owner_alive", replace_owner)
        assert store.recover_interrupted(identity) == 0
    assert store.get(identity)["task"]["status"] == "running"
    store.release_execution(identity)
    store.cancel(identity)
    monkeypatch.setattr(store, "_owner_alive", lambda _: False)
    assert store.recover_interrupted(identity) == 1
    assert store.get(identity)["task"]["status"] == "cancelled"


def test_same_process_owner_release_is_independent_of_missing_marker(monkeypatch):
    monkeypatch.setattr("sjtu_learning_assistant.ai_tasks._process_start_marker", lambda _: None)
    store = ledger()
    identity = _small_budget_task(store, 800)
    observer = AITaskLedger(store.engine)
    store.claim_execution(identity)
    owner = observer.execution_owner(identity)
    assert owner["process_start"] is None and owner["process_instance"]
    assert observer.recover_interrupted(identity) == 0
    store.release_execution(identity)
    assert observer.recover_interrupted(identity) == 1
    assert observer.get(identity)["task"]["result"]["failure"]["category"] == "interrupted"


@pytest.mark.parametrize("instance", [{}, {"process_instance": "different-instance"}])
@pytest.mark.parametrize("marker", [None, "same-process-start"])
def test_owner_without_matching_instance_remains_conservative(monkeypatch, instance, marker):
    monkeypatch.setattr("sjtu_learning_assistant.ai_tasks._process_start_marker", lambda _: marker)
    store = ledger()
    identity = _small_budget_task(store, 800)
    store.append_event(identity, "runtime_owner", {
        "pid": os.getpid(), "execution_id": "not-in-memory", "process_start": marker, **instance,
    })
    assert store.recover_interrupted(identity) == 0
    assert store.get(identity)["task"]["status"] == "running"


@pytest.mark.skipif(not hasattr(os, "fork"), reason="fork unavailable")
def test_fork_has_fresh_instance_registry_and_can_register_inherited_ledger():
    child = """
import os
from sqlalchemy import create_engine
from sjtu_learning_assistant.ai_tasks import AITaskLedger
store = AITaskLedger(create_engine('sqlite+pysqlite:///:memory:'))
with store.register_execution('synthetic') as parent:
    child = os.fork()
    if child == 0:
        try:
            if store._owner_alive({**parent, 'pid': os.getpid(), 'execution_id': 'not-active', 'process_start': None}) is not True:
                os._exit(11)
            with store.register_execution('synthetic') as current:
                if current['process_instance'] == parent['process_instance'] or not store._owner_alive(current):
                    os._exit(12)
            store.release_execution('synthetic')
            os._exit(13 if store._owner_alive(current) else 0)
        except BaseException:
            os._exit(14)
    assert os.waitpid(child, 0) == (child, 0)
    assert store._owner_alive(parent)
"""
    result = subprocess.run([sys.executable, "-B", "-c", child], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_chat_launched_from_a_page_keeps_context_but_uses_chat_budget():
    store = ledger()
    context = normalize_page_context({"page_id": "overview", "source": "page-header", "title": "概览"})
    task = store.create(context, model="deepseek-chat", capability_page_id="ai-chat")["task"]
    # 上下文仍标注来自概览，但预算是学习对话的多步预算，而不是概览的单次调用。
    assert task["context"]["page_id"] == "overview"
    assert (task["page_id"], task["capability_id"]) == ("overview", "learning_chat")
    assert task["budget"]["max_model_calls"] >= 7
    store.start(task["id"])
    for _ in range(6):
        index, _allowed = store.reserve_call(task["id"], 1400)
        store.record_call(
            task["id"], index, model="deepseek-chat", requested_output_tokens=1400,
            response={"usage": {"prompt_tokens": 6000, "completion_tokens": 150, "total_tokens": 6150}},
        )
    # 6 步、每步 6k 输入的工具调用后仍有余量给最终回答。
    assert store.reserve_call(task["id"], 1400)[0] == 7


def test_task_timestamps_are_serialized_with_utc_offset():
    store = ledger()
    task_id = store.create(None, model="deepseek-chat")["task"]["id"]
    store.start(task_id)
    snapshot = store.get(task_id)
    # SQLite 读回无时区时间；必须带 +00:00，否则前端按本地时间解析会差 8 小时。
    for key in ("created_at", "started_at"):
        assert snapshot["task"][key].endswith("+00:00")
    assert all(event["created_at"].endswith("+00:00") for event in snapshot["events"])


@pytest.mark.parametrize("stream", [False, True])
def test_agent_context_capacity_is_shared_by_both_request_modes(stream):
    from sjtu_learning_assistant.ai_limits import MAX_AGENT_CONTEXT_CHARS, MAX_AGENT_TOOL_MESSAGE_CHARS, MAX_CHAT_MESSAGE_CHARS

    requests = []
    def handler(request):
        requests.append(json.loads(request.content))
        if stream:
            return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"完成"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n', headers={"content-type": "text/event-stream"}, request=request)
        return httpx.Response(200, json={"choices": [{"message": {"content": "完成"}}]}, request=request)

    messages = [{"role": "user", "content": "课程"}]
    for index in range(4):
        messages.extend([
            {"role": "assistant", "content": "", "tool_calls": [{"id": str(index), "type": "function", "function": {"name": "read_compiled_knowledge", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": str(index), "name": "read_compiled_knowledge", "content": "文" * 24000},
        ])
    client = OpenAIClassificationClient(api_key="fake", transport=httpx.MockTransport(handler), limiter=lambda: None)
    call = client.chat_completion_stream if stream else client.chat_completion
    try:
        assert call(messages, system_prompt=False)["content"] == "完成"
        assert len(requests) == 1
        # 本地检索容量增加，不放宽用户单条输入限制，也不取消总容量边界。
        for invalid in ([{**messages[0], "content": "文" * (MAX_CHAT_MESSAGE_CHARS + 1)}, *messages[1:]],
                        [*messages[:-1], {**messages[-1], "content": "文" * (MAX_AGENT_TOOL_MESSAGE_CHARS + 1)}],
                        [*messages, {"role": "tool", "tool_call_id": "extra", "content": "文" * 24000}, {"role": "tool", "tool_call_id": "extra2", "content": "文" * 24000}]):
            with pytest.raises(AIClassificationError):
                call(invalid, system_prompt=False)
        assert len(requests) == 1
        assert MAX_AGENT_CONTEXT_CHARS == 120000
    finally:
        client.close()


def test_execution_progress_buffer_flushes_before_tool_and_final_answer():
    import threading
    from types import SimpleNamespace
    from sjtu_learning_assistant.dashboard_service import DashboardService

    events = []
    fake_ledger = SimpleNamespace(
        start=lambda _: None, is_cancel_requested=lambda _: False,
        append_event=lambda _, kind, payload: events.append((kind, payload)),
        complete=lambda *_: None,
    )
    def send(*args, event_callback, **kwargs):
        for value in ["正在", "查课程"]:
            event_callback("progress_delta", {"delta": value})
        event_callback("tool", {"tool_name": "list_courses"})
        event_callback("progress_delta", {"delta": "候选答案"})
        event_callback("answer_start", {})
        event_callback("content_delta", {"delta": "最终结果"})
        return {}
    fake_service = SimpleNamespace(ai_tasks=fake_ledger, ai_chat_send=send, _ai_task_lock=threading.Lock(), _ai_task_threads={})
    DashboardService._run_ai_chat_task(fake_service, task_id="test", session_id="test", content="课程", model=None, depth=None, preset_id=None, attachment_ids=None, page_context={})
    assert events == [("progress_delta", {"delta": "正在查课程"}), ("tool", {"tool_name": "list_courses"}), ("progress_delta", {"delta": "候选答案"}), ("answer_start", {}), ("content_delta", {"delta": "最终结果"})]


def test_unknown_usage_is_not_reported_as_zero_and_consumes_reserved_output():
    store = ledger()
    task_id = store.create(None, model="deepseek-chat")["task"]["id"]
    store.start(task_id)

    class FailingClient:
        model = "deepseek-chat"

        def chat_completion(self, messages, **kwargs):
            raise RuntimeError("provider disconnected")

    client = BudgetedAIClient(FailingClient(), store, task_id)
    with pytest.raises(RuntimeError):
        client.chat_completion([{"role": "user", "content": "hi"}], max_tokens=800)
    usage = store.get(task_id)["task"]["usage"]
    assert usage["unknown_usage_calls"] == 1
    assert usage["completion_tokens"] == 0
    assert usage["charged_output_tokens"] == 800


def test_invalid_context_never_accepts_arbitrary_renderer_data():
    with pytest.raises(AITaskError):
        normalize_page_context({"page_id": "calendar", "raw_page": "secret"})
    with pytest.raises(AITaskError):
        normalize_page_context({"page_id": "unknown"})


def test_real_sse_parser_emits_deltas_and_preserves_provider_usage():
    body = "".join(
        [
            'data: {"choices":[{"delta":{"content":"你"},"finish_reason":null}]}\n\n',
            'data: {"choices":[{"delta":{"content":"好"},"finish_reason":"stop"}],',
            '"usage":{"prompt_tokens":5,"completion_tokens":2,"total_tokens":7}}\n\n',
            "data: [DONE]\n\n",
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["stream"] is True
        return httpx.Response(
            200,
            text=body,
            headers={"content-type": "text/event-stream"},
            request=request,
        )

    client = OpenAIClassificationClient(
        api_key="fake",
        transport=httpx.MockTransport(handler),
        limiter=lambda: None,
    )
    deltas: list[tuple[str, str]] = []
    try:
        result = client.chat_completion_stream(
            [{"role": "user", "content": "问候"}],
            on_delta=lambda kind, value: deltas.append((kind, value)),
        )
    finally:
        client.close()
    assert deltas == [("content", "你"), ("content", "好")]
    assert result["content"] == "你好"
    assert result["usage"] == {
        "prompt_tokens": 5,
        "completion_tokens": 2,
        "total_tokens": 7,
    }


def test_real_sse_parser_assembles_streamed_tool_call_fragments():
    body = "".join(
        [
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call-1",',
            '"type":"function","function":{"name":"list_","arguments":"{\\"li"}}]}}]}\n\n',
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,',
            '"function":{"name":"courses","arguments":"mit\\":2}"}}]},',
            '"finish_reason":"tool_calls"}]}\n\n',
            "data: [DONE]\n\n",
        ]
    )
    definitions = [
        {
            "type": "function",
            "function": {
                "name": "list_courses",
                "description": "列出课程",
                "parameters": {"type": "object", "properties": {}},
            },
        }
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["stream"] is True
        assert payload["tools"] == definitions
        assert payload["tool_choice"] == "auto"
        return httpx.Response(
            200,
            text=body,
            headers={"content-type": "text/event-stream"},
            request=request,
        )

    client = OpenAIClassificationClient(
        api_key="fake",
        transport=httpx.MockTransport(handler),
        limiter=lambda: None,
    )
    try:
        result = client.chat_completion_stream(
            [{"role": "user", "content": "课程"}],
            tools=definitions,
            tool_choice="auto",
        )
    finally:
        client.close()
    assert result["content"] == ""
    assert result["tool_calls"] == [
        {
            "id": "call-1",
            "type": "function",
            "function": {"name": "list_courses", "arguments": '{"limit":2}'},
        }
    ]


def test_stream_validates_assistant_tool_and_tool_result_messages_like_nonstream():
    definitions = [{
        "type": "function",
        "function": {"name": "list_courses", "description": "列出课程", "parameters": {"type": "object", "properties": {}}},
    }]
    messages = [
        {"role": "user", "content": "课程"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{
                "id": "call-1", "type": "function",
                "function": {"name": "list_courses", "arguments": "{}"},
            }],
        },
        {"role": "tool", "tool_call_id": "call-1", "name": "list_courses", "content": "[]"},
    ]
    accepted_requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        accepted_requests.append(json.loads(request.content))
        return httpx.Response(
            200,
            text='data: {"choices":[{"delta":{"content":"完成"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n',
            headers={"content-type": "text/event-stream"},
            request=request,
        )

    client = OpenAIClassificationClient(
        api_key="fake", transport=httpx.MockTransport(handler), limiter=lambda: None
    )
    try:
        result = client.chat_completion_stream(messages, tools=definitions, tool_choice="auto")
    finally:
        client.close()
    assert result["content"] == "完成"
    assert accepted_requests[0]["messages"][-2:] == messages[1:]
    assert accepted_requests[0]["tools"] == definitions

    invalid_messages = [
        [*messages[:-1], {**messages[-1], "extra": "reject"}],
        [*messages[:-1], {"role": "tool", "name": "list_courses", "content": "[]"}],
        [messages[0], {"role": "function", "content": "reject"}],
        [{**messages[0], "name": "not-a-tool"}],
        [{"role": "assistant", "content": "answer", "tool_call_id": "call-1"}],
        [messages[0], {**messages[2], "tool_calls": []}],
        [*messages[:-1], {**messages[-1], "tool_call_id": "x" * 129}],
        [*messages[:-1], {**messages[-1], "name": "x" * 81}],
    ]
    for invalid in invalid_messages:
        no_request = []

        def must_not_send(request: httpx.Request) -> httpx.Response:
            no_request.append(request)
            return handler(request)

        invalid_client = OpenAIClassificationClient(
            api_key="fake", transport=httpx.MockTransport(must_not_send), limiter=lambda: None
        )
        try:
            with pytest.raises(AIClassificationError):
                invalid_client.chat_completion_stream(invalid, tools=definitions)
            assert no_request == []
        finally:
            invalid_client.close()


def test_sse_parser_rejects_oversized_or_unknown_tool_delta_fields():
    import copy

    base_call = {
        "index": 0,
        "id": "call-1",
        "type": "function",
        "function": {"name": "list_courses", "arguments": "{}"},
    }
    invalid_calls = []
    for key, value in (("id", "x" * 129),):
        call = copy.deepcopy(base_call)
        call[key] = value
        invalid_calls.append(call)
    call = copy.deepcopy(base_call)
    call["function"]["name"] = "x" * 81
    invalid_calls.append(call)
    call = copy.deepcopy(base_call)
    # 写文件内容经工具参数传递，上限为 MAX_TOOL_ARGUMENT_CHARS（32_000）。
    call["function"]["arguments"] = "x" * 32_001
    invalid_calls.append(call)
    call = copy.deepcopy(base_call)
    call["unexpected"] = "reject"
    invalid_calls.append(call)

    for tool_call in invalid_calls:
        payload = {"choices": [{"delta": {"tool_calls": [tool_call]}, "finish_reason": "tool_calls"}]}
        body = "data: " + json.dumps(payload) + "\n\ndata: [DONE]\n\n"

        def handler(request: httpx.Request, *, response_body=body) -> httpx.Response:
            return httpx.Response(
                200,
                text=response_body,
                headers={"content-type": "text/event-stream"},
                request=request,
            )

        client = OpenAIClassificationClient(
            api_key="fake", transport=httpx.MockTransport(handler), limiter=lambda: None
        )
        try:
            with pytest.raises(AIClassificationError) as raised:
                client.chat_completion_stream([{"role": "user", "content": "课程"}])
            assert raised.value.category == "response_format"
        finally:
            client.close()


def test_stream_options_unsupported_falls_back_without_changing_tool_messages():
    requests = []
    definitions = [{
        "type": "function",
        "function": {"name": "list_courses", "description": "列出课程", "parameters": {"type": "object", "properties": {}}},
    }]
    messages = [
        {"role": "user", "content": "列出课程"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [{
                "id": "call-1", "type": "function",
                "function": {"name": "list_courses", "arguments": "{}"},
            }],
        },
        {"role": "tool", "tool_call_id": "call-1", "name": "list_courses", "content": "[]"},
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        requests.append(payload)
        if "stream_options" in payload:
            return httpx.Response(400, json={"error": "stream_options unsupported"}, request=request)
        return httpx.Response(
            200,
            text='data: {"choices":[{"delta":{"content":"fallback"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n',
            headers={"content-type": "text/event-stream"},
            request=request,
        )

    client = OpenAIClassificationClient(
        api_key="fake", transport=httpx.MockTransport(handler), limiter=lambda: None
    )
    try:
        result = client.chat_completion_stream(messages, tools=definitions, tool_choice="auto")
    finally:
        client.close()
    assert result["content"] == "fallback"
    assert len(requests) == 2
    assert "stream_options" in requests[0]
    assert "stream_options" not in requests[1]
    assert requests[0]["messages"] == requests[1]["messages"]
    assert requests[0]["messages"][-3:] == [
        messages[0],
        {**messages[1], "content": ""},
        messages[2],
    ]
    assert requests[0]["tools"] == requests[1]["tools"] == definitions


@pytest.mark.parametrize(
    ("body", "category"),
    [
        ('data: {"choices":[{"delta":{"content":"partial"}}]}\n\n', "response_format"),
        ('data: {"error":{"message":"secret"}}\n\ndata: [DONE]\n\n', "upstream_stream_error"),
    ],
)
def test_sse_requires_done_and_surfaces_provider_error_safely(body, category):
    def handler(request):
        return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"}, request=request)

    client = OpenAIClassificationClient(api_key="fake", transport=httpx.MockTransport(handler), limiter=lambda: None)
    try:
        with pytest.raises(AIClassificationError) as raised:
            client.chat_completion_stream([{"role": "user", "content": "问候"}])
        assert raised.value.category == category
        assert "secret" not in str(raised.value)
    finally:
        client.close()


def test_stream_unexpected_client_exception_is_safely_classified():
    def handler(_request):
        raise RuntimeError("secret payload")

    client = OpenAIClassificationClient(api_key="fake", transport=httpx.MockTransport(handler), limiter=lambda: None)
    try:
        with pytest.raises(AIClassificationError) as raised:
            client.chat_completion_stream([{"role": "user", "content": "问候"}])
        assert raised.value.category == "client_error"
        assert "secret payload" not in str(raised.value)
    finally:
        client.close()


def test_nonstream_tool_call_with_null_id_gets_generated_id():
    parsed = OpenAIClassificationClient._parse_tool_calls([{"id": None, "function": {"name": "list_courses", "arguments": "{}"}}])
    assert parsed[0]["id"] == "call-0"


def test_web_workflow_budget_is_bounded_and_keeps_usage():
    store=ledger()
    task=store.create({'page_id':'ai-chat'})['task'];tid=task['id']
    store.start(tid)
    store.reserve_call(tid,100)
    store.allow_campus_workflow(tid);store.allow_campus_workflow(tid)
    value=store.get(tid)
    assert value['task']['budget']['max_model_calls']==64
    assert value['task']['usage']['model_calls']==1
    assert len([e for e in value['events'] if e['kind']=='workflow_budget'])==1
    other=store.create({'page_id':'calendar'})['task'];store.allow_campus_workflow(other['id'])
    assert store.get(other['id'])['task']['budget']['max_model_calls']==1


def test_unfinished_trace_does_not_become_green_completed_task():
    store=ledger();tid=store.create({'page_id':'ai-chat'})['task']['id'];store.start(tid)
    result={'chat_result':{'trace':{'status':'failed'},'assistant_message':{'content':'还有题目未完成。'}}}
    store.complete(tid,result)
    value=store.get(tid)
    assert value['task']['status']=='failed'
    assert value['task']['result']['chat_result']==result['chat_result']
    assert value['events'][-1]['kind']=='failed'


@pytest.mark.parametrize('status', ['failed', 'timeout', 'max_steps'])
def test_unfinished_material_answer_keeps_text_and_does_not_claim_web_session_failure(status):
    store = ledger()
    tid = store.create({'page_id': 'ai-chat'})['task']['id']
    store.start(tid)
    content = '已读资料的未完成回答，正文和本轮来源仍保留。'
    result = {'chat_result': {'trace': {'status': status},
                             'assistant_message': {'content': content}}}
    store.complete(tid, result)
    task = store.get(tid)['task']
    assert task['status'] == 'failed'
    assert task['result']['chat_result']['assistant_message']['content'] == content
    assert '网页' not in task['error'] and '已保留' in task['error']
    assert task['result']['failure']['message'] == task['error']


def test_repeated_running_cancel_preserves_one_request_event():
    store = ledger()
    task_id = store.create(None)["task"]["id"]
    store.start(task_id)
    first = store.cancel(task_id)
    assert first["task"]["status"] == "running"
    assert first["task"]["cancel_requested"] is True
    for _ in range(3):
        assert store.cancel(task_id) == first
    store.finish_cancelled(task_id)
    finished = store.get(task_id)
    assert finished["task"]["status"] == "cancelled"
    assert [event["kind"] for event in finished["events"]] == [
        "queued", "running", "cancel_requested", "cancelled",
    ]


@pytest.mark.parametrize("terminal", ["completed", "failed", "cancelled"])
def test_late_cancel_preserves_terminal_task_and_event_cursor(terminal):
    store = ledger()
    task_id = store.create(None)["task"]["id"]
    store.start(task_id)
    if terminal == "completed":
        store.complete(task_id, {"answer": "finished"})
    elif terminal == "failed":
        store.fail(task_id, "controlled failure")
    else:
        store.finish_cancelled(task_id)
    first = store.get(task_id)
    for _ in range(3):
        assert store.cancel(task_id) == first


def test_repeated_queued_cancel_preserves_finish_time_and_cursor():
    store = ledger()
    task_id = store.create(None)["task"]["id"]
    first = store.cancel(task_id)
    assert first["task"]["status"] == "cancelled"
    assert first["task"]["finished_at"] is not None
    assert store.cancel(task_id) == first


def test_output_budget_snapshot_postgresql_casts_null_columns():
    from sqlalchemy import event
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.sql.sqltypes import NullType

    store = ledger()
    task_id = _small_budget_task(store, 1000)
    captured = []

    def capture(conn, clauseelement, multiparams, params, execution_options):
        captured.append(clauseelement)

    with Session(store.engine) as db:
        row = db.get(AITask, task_id)
        event.listen(store.engine, "before_execute", capture)
        try:
            store.output_budget_snapshot(db, row)
        finally:
            event.remove(store.engine, "before_execute", capture)

    assert len(captured) == 1
    compiled = captured[0].compile(dialect=postgresql.dialect())
    sql = str(compiled)
    assert "UNION ALL" in sql
    assert sql.count("CAST(NULL AS ") == 8
    assert "CAST(NULL AS BIGINT)" in sql
    assert "CAST(NULL AS JSONB)" in sql
    assert not any(isinstance(bind.type, NullType) for bind in compiled.binds.values())


@pytest.mark.parametrize("url,expected_trust_env", [
    ("http://127.0.0.1:8080/v1", False),
    ("http://localhost:8080/v1", False),
    ("http://[::1]:8080/v1", False),
    ("https://models.sjtu.edu.cn/api/v1", True),
])
def test_openai_client_disables_env_proxy_for_loopback_without_custom_transport(
    monkeypatch, url, expected_trust_env
):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:7890")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:7890")
    client = OpenAIClassificationClient(api_key="fake", base_url=url, limiter=lambda: None)
    try:
        assert client._client._trust_env is expected_trust_env
        assert bool(client._client._mounts) is expected_trust_env
    finally:
        client.close()
