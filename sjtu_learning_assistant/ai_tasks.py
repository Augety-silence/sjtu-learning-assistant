"""Persistent AI task execution, budget admission and provider usage ledger."""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from sqlalchemy import Engine, cast, func, inspect, null, select, true, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from sjtu_learning_assistant.ai_capabilities import ai_task_catalog
from sjtu_learning_assistant.backup_checkpoint import _process_alive
from sjtu_learning_assistant.transcript_service import _process_start_marker
from sjtu_learning_assistant.ai_classifier import extract_token_usage
from sjtu_learning_assistant.ai_limits import MAX_OUTPUT_TOKENS_PER_CALL
from sjtu_learning_assistant.models import AITask, AITaskEvent, AIUsageRecord

TERMINAL_STATUSES = frozenset({"completed", "failed", "cancelled"})
_ACTIVE_STATUSES = frozenset({"queued", "running"})
_CALL_RESERVATION = "model_call_reserved"
_MIN_OUTPUT_TOKENS = 256  # Both OpenAI-compatible request paths enforce this floor.
PAGE_CONTEXT_KEYS = frozenset({"page_id", "source", "title", "entity_ids", "selection"})
# Event sequence = max()+1 inside a deferred transaction: a concurrent writer (worker
# deltas vs. UI cancel) can make SQLite WAL return SQLITE_BUSY_SNAPSHOT or PostgreSQL
# violate uq_ai_task_events_sequence. Re-running the whole transaction is safe.
_WRITE_RETRY_DELAYS = (0.05, 0.1, 0.2)
_ACTIVE_EXECUTIONS: set[str] = set()
_EXECUTION_LOCK = threading.Lock()
_PROCESS_INSTANCE = uuid.uuid4().hex


def _reset_execution_registry_after_fork() -> None:
    global _EXECUTION_LOCK, _PROCESS_INSTANCE
    # The parent's lock may have been held by a thread absent in the child.
    _EXECUTION_LOCK = threading.Lock()
    _ACTIVE_EXECUTIONS.clear()
    _PROCESS_INSTANCE = uuid.uuid4().hex


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_reset_execution_registry_after_fork)


def _retry_write(operation: Callable[[], Any]) -> Any:
    for delay in (*_WRITE_RETRY_DELAYS, None):
        try:
            return operation()
        except (OperationalError, IntegrityError):
            if delay is None:
                raise
            time.sleep(delay)
    return None


class AITaskError(RuntimeError):
    """Safe task or budget failure that can be rendered to the user."""


class AITaskCancelled(AITaskError):
    pass


class AIBudgetExceeded(AITaskError):
    pass


def _json_scalar(value: object) -> str | int | float | bool | None:
    if value is None or type(value) in {str, int, float, bool}:
        return value  # type: ignore[return-value]
    raise AITaskError("页面上下文包含不支持的值。")


def normalize_page_context(value: object | None) -> dict[str, Any]:
    """Accept only bounded, renderer-safe context selectors; never raw page data."""
    if value is None:
        return {"page_id": "ai-chat", "source": "assistant"}
    if not isinstance(value, Mapping) or set(value) - PAGE_CONTEXT_KEYS:
        raise AITaskError("页面上下文格式无效。")
    page_id = value.get("page_id")
    valid_pages = {item["page_id"] for item in ai_task_catalog()["tasks"]}
    if type(page_id) is not str or page_id not in valid_pages:
        raise AITaskError("页面上下文来源无效。")
    result: dict[str, Any] = {"page_id": page_id}
    for key, limit in (("source", 80), ("title", 160)):
        field = value.get(key)
        if field is not None:
            if type(field) is not str or not field.strip() or len(field) > limit:
                raise AITaskError("页面上下文文字无效。")
            result[key] = field.strip()
    entity_ids = value.get("entity_ids", [])
    if type(entity_ids) is not list or len(entity_ids) > 50:
        raise AITaskError("页面上下文对象范围过大。")
    normalized_ids: list[str] = []
    for item in entity_ids:
        if type(item) not in {str, int}:
            raise AITaskError("页面上下文对象标识无效。")
        text = str(item).strip()
        if not text or len(text) > 128:
            raise AITaskError("页面上下文对象标识无效。")
        if text not in normalized_ids:
            normalized_ids.append(text)
    if normalized_ids:
        result["entity_ids"] = normalized_ids
    selection = value.get("selection", {})
    if not isinstance(selection, Mapping) or len(selection) > 20:
        raise AITaskError("页面选择范围无效。")
    clean_selection: dict[str, Any] = {}
    for raw_key, raw_value in selection.items():
        if type(raw_key) is not str or not raw_key or len(raw_key) > 64:
            raise AITaskError("页面选择字段无效。")
        if type(raw_value) is list:
            if len(raw_value) > 20:
                raise AITaskError("页面选择范围过大。")
            clean_selection[raw_key] = [_json_scalar(item) for item in raw_value]
        else:
            clean_selection[raw_key] = _json_scalar(raw_value)
    if clean_selection:
        result["selection"] = clean_selection
    if len(json.dumps(result, ensure_ascii=False)) > 8_000:
        raise AITaskError("页面上下文过长。")
    return result


def _utc_iso(value: datetime | None) -> str | None:
    """SQLite 读回的是不带时区的 UTC 时间；补上 +00:00，避免前端按本地时间解析而差 8 小时。"""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def task_spec_for_context(
    context: Mapping[str, Any], *, capability_page_id: str | None = None
) -> dict[str, Any]:
    # 预算按“实际执行的能力”选取：从概览等页面带上下文进入对话时，
    # 上下文只限定证据范围，模型调用仍属于学习对话（learning_chat）。
    page_id = capability_page_id or str(context["page_id"])
    tasks = ai_task_catalog(page_id)["tasks"]
    if len(tasks) != 1:
        raise AITaskError("页面 AI 能力定义无效。")
    return dict(tasks[0])


class AITaskLedger:
    def __init__(
        self,
        engine: Engine,
        *,
        now_provider: Callable[[], datetime] | None = None,
    ) -> None:
        self.engine = engine
        self.now = now_provider or (lambda: datetime.now(timezone.utc))
        self._execution_ids: dict[str, str] = {}
        self._execution_instance = _PROCESS_INSTANCE

    def _refresh_execution_ids(self) -> None:
        # Called under _EXECUTION_LOCK; inherited ledger objects have no child workers.
        if self._execution_instance != _PROCESS_INSTANCE:
            self._execution_ids.clear()
            self._execution_instance = _PROCESS_INSTANCE

    @staticmethod
    def lock_task_row(session: Session, task_id: str) -> AITask | None:
        """Serialize task writers before reading any state in this transaction."""
        # A first-statement UPDATE takes SQLite's write lock and also acquires
        # the matching task's row lock on PostgreSQL. SELECT FOR UPDATE alone
        # is silently ignored by SQLite. Suppress the column's onupdate default.
        session.execute(update(AITask).where(AITask.id == task_id).values(updated_at=AITask.updated_at))
        return session.get(AITask, task_id, populate_existing=True)

    @contextmanager
    def register_execution(self, task_id: str):
        """Wrap the owner-writing transaction; keep its nonce until worker release."""
        execution_id = uuid.uuid4().hex
        with _EXECUTION_LOCK:
            self._refresh_execution_ids()
            if task_id in self._execution_ids:
                raise AITaskError("AI 任务已有执行线程。")
            self._execution_ids[task_id] = execution_id
            _ACTIVE_EXECUTIONS.add(execution_id)
        try:
            pid = os.getpid()
            yield {"pid": pid, "process_start": _process_start_marker(pid),
                   "process_instance": _PROCESS_INSTANCE, "execution_id": execution_id}
        except BaseException:
            self.release_execution(task_id)
            raise

    def claim_execution(self, task_id: str) -> None:
        """Persist the executor identity; another window must not interrupt it."""
        def write(owner):
            with Session(self.engine) as session, session.begin():
                task = self.lock_task_row(session, task_id)
                if task is None or task.status not in _ACTIVE_STATUSES:
                    raise AITaskError("AI 任务状态无效。")
                previous = self._latest_owner(session, task_id)
                if previous is not None and self._owner_alive(previous[1]):
                    raise AITaskError("AI 任务已有执行线程。")
                self._event(session, task_id, "runtime_owner", owner)

        with self.register_execution(task_id) as owner:
            _retry_write(lambda: write(owner))

    def release_execution(self, task_id: str) -> None:
        with _EXECUTION_LOCK:
            self._refresh_execution_ids()
            identity = self._execution_ids.pop(task_id, None)
            if identity is not None:
                _ACTIVE_EXECUTIONS.discard(identity)

    @staticmethod
    def _latest_owner(session: Session, task_id: str) -> tuple[int, dict[str, Any]] | None:
        event = session.execute(select(AITaskEvent.sequence, AITaskEvent.payload).where(
            AITaskEvent.task_id == task_id, AITaskEvent.kind == "runtime_owner"
        ).order_by(AITaskEvent.sequence.desc()).limit(1)).first()
        if event is None or not isinstance(event.payload, Mapping):
            return None
        return event.sequence, dict(event.payload)

    def execution_owner(self, task_id: str) -> dict[str, Any] | None:
        with Session(self.engine) as session:
            owner = self._latest_owner(session, task_id)
            return owner[1] if owner is not None else None

    @staticmethod
    def _owner_alive(owner: Mapping[str, Any]) -> bool:
        pid = owner.get("pid")
        if type(pid) is not int or pid <= 0:
            return True  # Unknown ownership is not proof of an interrupted task.
        if pid == os.getpid() and owner.get("process_instance") == _PROCESS_INSTANCE:
            execution_id = owner.get("execution_id")
            if type(execution_id) is not str or not execution_id:
                return True
            with _EXECUTION_LOCK:
                return execution_id in _ACTIVE_EXECUTIONS
        if pid != os.getpid() and not _process_alive(pid):
            return False
        marker = _process_start_marker(pid)
        expected = owner.get("process_start")
        return marker is None or not expected or marker == expected

    def recover_interrupted(self, task_id: str | None = None) -> int:
        """Finish proven dead executors, preserving live and legacy unknown owners."""
        with Session(self.engine) as session:
            query = select(AITask.id).where(AITask.status.in_(("queued", "running")))
            if task_id is not None:
                query = query.where(AITask.id == task_id)
            identities = tuple(session.scalars(query))
        recovered = 0
        for identity in identities:
            with Session(self.engine) as session:
                owner = self._latest_owner(session, identity)
            if owner is None or self._owner_alive(owner[1]):
                continue
            recovered += int(_retry_write(lambda: self._interrupt_owner_once(identity, owner)))
        return recovered

    def _interrupt_owner_once(self, task_id: str, expected_owner: tuple[int, dict[str, Any]]) -> bool:
        with Session(self.engine) as session, session.begin():
            row = self.lock_task_row(session, task_id)
            if row is None or row.status not in _ACTIVE_STATUSES:
                return False
            if self._latest_owner(session, task_id) != expected_owner:
                return False  # An executor claimed this task after the liveness check.
            self._finish_failure(session, row, {
                "message": "AI 执行连接已中断，原始输入和已记录结果保留；请继续发送。",
                "category": "interrupted", "retryable": True,
            })
            return True

    @staticmethod
    def _event(session: Session, task_id: str, kind: str, payload: Mapping[str, Any]) -> AITaskEvent:
        sequence = int(
            session.scalar(
                select(func.max(AITaskEvent.sequence)).where(AITaskEvent.task_id == task_id)
            )
            or 0
        ) + 1
        row = AITaskEvent(
            task_id=task_id,
            sequence=sequence,
            kind=kind,
            payload=dict(payload),
        )
        session.add(row)
        return row

    def create(
        self,
        context: object | None,
        *,
        model: str | None = None,
        capability_page_id: str | None = None,
    ) -> dict[str, Any]:
        normalized = normalize_page_context(context)
        spec = task_spec_for_context(normalized, capability_page_id=capability_page_id)
        task_id = str(uuid.uuid4())
        with Session(self.engine) as session, session.begin():
            row = AITask(
                id=task_id,
                # 用量仍记在发起页面（按页面统计），能力与预算取实际执行的能力。
                page_id=str(normalized["page_id"]),
                capability_id=str(spec["task_id"]),
                status="queued",
                model=model,
                context=normalized,
                input_token_budget=int(spec["max_input_tokens"]),
                output_token_budget=int(spec["max_output_tokens"]),
                max_model_calls=int(spec["max_model_calls"]),
            )
            session.add(row)
            self._event(session, task_id, "queued", {"page_id": row.page_id, "capability_id": row.capability_id})
        return self.get(task_id)

    def allow_campus_workflow(self, task_id: str) -> None:
        """仅本机识别的网页任务扩展回合数；Token总预算和计费累计不重置。"""
        def write():
            with Session(self.engine) as session, session.begin():
                row = session.get(AITask, task_id)
                if row is None or row.capability_id != 'learning_chat' or row.status not in {'queued','running'}: return
                if row.max_model_calls < 64:
                    row.max_model_calls = 64
                    self._event(session,task_id,'workflow_budget',{'kind':'campus_web','max_model_calls':64,'max_seconds':1200})
        _retry_write(write)

    def start(self, task_id: str) -> None:
        # Read-then-write like append_event: a concurrent cancel/sync writer can
        # make WAL return SQLITE_BUSY_SNAPSHOT; the rolled-back transaction is safe to rerun.
        _retry_write(lambda: self._start_once(task_id))

    def _start_once(self, task_id: str) -> None:
        with Session(self.engine) as session, session.begin():
            row = self.lock_task_row(session, task_id)
            if row is None:
                raise AITaskError("AI 任务不存在。")
            if row.cancel_requested:
                row.status = "cancelled"
                row.finished_at = self.now()
                self._event(session, task_id, "cancelled", {})
                raise AITaskCancelled("AI 任务已取消。")
            if row.status != "queued":
                raise AITaskError("AI 任务状态无效。")
            row.status = "running"
            row.started_at = self.now()
            self._event(session, task_id, "running", {})

    def append_event(self, task_id: str, kind: str, payload: Mapping[str, Any]) -> int:
        if type(kind) is not str or not kind or len(kind) > 32:
            raise AITaskError("AI 任务事件无效。")

        def write() -> int:
            with Session(self.engine) as session, session.begin():
                if session.get(AITask, task_id) is None:
                    raise AITaskError("AI 任务不存在。")
                event = self._event(session, task_id, kind, payload)
                session.flush()
                return event.sequence

        return int(_retry_write(write))

    def reserve_call(self, task_id: str, requested_output_tokens: int) -> tuple[int, int]:
        requested = max(_MIN_OUTPUT_TOKENS, min(int(requested_output_tokens), MAX_OUTPUT_TOKENS_PER_CALL))
        return _retry_write(lambda: self._reserve_call_once(task_id, requested))

    @staticmethod
    def _validated_reservations(events, model_calls: int) -> dict[int, int]:
        reservations: dict[int, int] = {}
        for event in events:
            index = event.get("call_index") if isinstance(event, Mapping) else None
            cap = event.get("output_tokens") if isinstance(event, Mapping) else None
            if (type(index) is not int or not 1 <= index <= model_calls or index in reservations
                    or type(cap) is not int or not _MIN_OUTPUT_TOKENS <= cap <= MAX_OUTPUT_TOKENS_PER_CALL):
                raise AIBudgetExceeded("本任务的输出 Token 预留记录无法核对，已停止新的模型调用。")
            reservations[index] = cap
        return reservations

    @classmethod
    def _call_reservations(cls, session: Session, row: AITask) -> dict[int, int]:
        return cls._validated_reservations(session.scalars(select(AITaskEvent.payload).where(
            AITaskEvent.task_id == row.id, AITaskEvent.kind == _CALL_RESERVATION,
        )), row.model_calls)

    @staticmethod
    def _validated_pending(model_calls: int, charged: int, reservations: dict[int, int], settled) -> int:
        if (any(not 1 <= index <= model_calls for index in settled)
                or len(set(reservations) | set(settled)) != model_calls
                or any(usage.charged_output_tokens < 0 for usage in settled.values())
                or sum(usage.charged_output_tokens for usage in settled.values()) > charged):
            # Older code committed a call count but not a reservation. If its
            # receipt is absent we cannot infer the cap or release any budget.
            raise AIBudgetExceeded("本任务的历史模型用量无法核对，已封存剩余输出 Token 预算。")
        for index, usage in settled.items():
            if index in reservations:
                if usage.charged_output_tokens > reservations[index]:
                    raise AIBudgetExceeded("供应商报告的输出用量超过本地预留，已停止新的模型调用。")
            elif (usage.completion_tokens is None and usage.charged_output_tokens < _MIN_OUTPUT_TOKENS
                  or usage.completion_tokens is not None and (
                      usage.usage_status != "reported" or usage.completion_tokens <= 0
                      or not usage.prompt_tokens or usage.charged_output_tokens < usage.completion_tokens
                      or (usage.total_tokens is not None
                          and usage.total_tokens != usage.prompt_tokens + usage.completion_tokens)
                  )):
                # Legacy partial usage, or missing usage charged below the
                # transport floor, does not prove the original cap was covered.
                raise AIBudgetExceeded("本任务的历史模型用量无法核对，已封存剩余输出 Token 预算。")
        return sum(cap for index, cap in reservations.items() if index not in settled)

    @classmethod
    def _remaining_output(cls, session: Session, row: AITask) -> int:
        reservations = cls._call_reservations(session, row)
        settled = {usage.call_index: usage for usage in session.scalars(
            select(AIUsageRecord).where(AIUsageRecord.task_id == row.id)
        )}
        held = cls._validated_pending(row.model_calls, row.charged_output_tokens, reservations, settled)
        return max(0, row.output_token_budget - row.charged_output_tokens - held)

    @classmethod
    def output_budget_snapshot(cls, session: Session, task: AITask) -> dict[str, Any]:
        """Read persisted facts in one SELECT; never reserve, refund or flush caller changes."""
        identity = inspect(task).identity
        if identity is None:
            raise AITaskError("AI 任务不存在。")
        task_id = identity[0]
        # One statement provides a coherent view on SQLite (even with legacy
        # transaction control) and PostgreSQL READ COMMITTED. UNION the two
        # receipt streams; joining them together would multiply rows per call.
        usage_columns = (AIUsageRecord.call_index, AIUsageRecord.charged_output_tokens,
                         AIUsageRecord.usage_status, AIUsageRecord.prompt_tokens,
                         AIUsageRecord.completion_tokens, AIUsageRecord.total_tokens)
        receipts = select(AITaskEvent.id.label('reservation_id'), AITaskEvent.payload,
                          *(cast(null(), col.type).label(col.key) for col in usage_columns)).where(
            AITaskEvent.task_id == task_id, AITaskEvent.kind == _CALL_RESERVATION,
        ).union_all(select(cast(null(), AITaskEvent.id.type), cast(null(), AITaskEvent.payload.type), *usage_columns).where(
            AIUsageRecord.task_id == task_id,
        )).subquery()
        stmt = select(AITask.output_token_budget, AITask.charged_output_tokens.label('task_charge'),
                      AITask.prompt_tokens.label('input_reported'), AITask.model_calls,
                      receipts.c.reservation_id, receipts.c.payload, receipts.c.call_index,
                      receipts.c.charged_output_tokens, receipts.c.usage_status,
                      receipts.c.prompt_tokens, receipts.c.completion_tokens, receipts.c.total_tokens
                      ).select_from(AITask).outerjoin(receipts, true()).where(AITask.id == task_id)
        with session.no_autoflush:
            lines = session.execute(stmt).all()
        if not lines:
            raise AITaskError("AI 任务不存在。")
        header = lines[0]
        settled = {line.call_index: line for line in lines if line.call_index is not None}
        pending = None
        remaining = 0
        try:
            reservations = cls._validated_reservations(
                (line.payload for line in lines if line.reservation_id is not None), header.model_calls,
            )
            pending = cls._validated_pending(header.model_calls, header.task_charge, reservations, settled)
            remaining = max(0, header.output_token_budget - header.task_charge - pending)
        except AIBudgetExceeded:
            pass  # A frozen ledger has no spendable output; do not invent a reservation size.
        return {"output_limit": header.output_token_budget, "output_charged": header.task_charge,
                "output_pending_reserved": pending, "output_remaining": remaining,
                "input_reported": header.input_reported, "input_estimate": None,
                "input_estimate_basis": "仅累计供应商已上报的输入 Token；未上报用量未知，无下一次请求的输入估算。"}

    def _reserve_call_once(self, task_id: str, requested: int) -> tuple[int, int]:
        with Session(self.engine) as session, session.begin():
            row = self.lock_task_row(session, task_id)
            if row is None:
                raise AITaskError("AI 任务不存在。")
            if row.cancel_requested:
                raise AITaskCancelled("AI 任务已取消。")
            if row.status != "running":
                raise AITaskError("AI 任务尚未运行或已经结束。")
            if row.model_calls >= row.max_model_calls:
                raise AIBudgetExceeded("本任务已达到模型调用次数上限。")
            if row.prompt_tokens >= row.input_token_budget and row.model_calls > 0:
                raise AIBudgetExceeded("本任务已达到输入 Token 预算。")
            remaining = self._remaining_output(session, row)
            if remaining < _MIN_OUTPUT_TOKENS:
                raise AIBudgetExceeded("本任务已达到输出 Token 预算。")
            allowed = min(requested, remaining)
            row.model_calls += 1
            self._event(session, task_id, _CALL_RESERVATION, {
                "call_index": row.model_calls, "output_tokens": allowed,
            })
            return row.model_calls, allowed

    def record_call(
        self,
        task_id: str,
        call_index: int,
        *,
        model: str,
        requested_output_tokens: int,
        response: object | None,
        interrupted: bool = False,
    ) -> dict[str, Any]:
        usage = extract_token_usage(response)
        metadata = response.get("response_metadata") if isinstance(response, Mapping) else None
        reason = metadata.get("finish_reason") if isinstance(metadata, Mapping) else None
        finish_reason = reason[:32] if type(reason) is str else None
        return _retry_write(lambda: self._record_call_once(
            task_id, call_index, model, usage, finish_reason,
            requested_output_tokens, interrupted or finish_reason == "interrupted",
        ))

    def _record_call_once(
        self,
        task_id: str,
        call_index: int,
        model: str,
        usage: dict[str, int],
        finish_reason: str | None,
        requested: int,
        interrupted: bool,
    ) -> dict[str, Any]:
        with Session(self.engine) as session, session.begin():
            row = self.lock_task_row(session, task_id)
            if row is None:
                raise AITaskError("AI 任务不存在。")
            if type(call_index) is not int or not 1 <= call_index <= row.model_calls:
                raise AITaskError("AI 用量记录不对应已登记的模型调用。")
            existing = session.scalar(select(AIUsageRecord).where(
                AIUsageRecord.task_id == task_id, AIUsageRecord.call_index == call_index,
            ))
            if existing is not None:
                # First settlement wins; retries never refund or double charge.
                prior = session.scalar(select(AITaskEvent.payload).where(
                    AITaskEvent.task_id == task_id, AITaskEvent.kind == "usage",
                    AITaskEvent.payload["call_index"].as_integer() == call_index,
                ))
                if isinstance(prior, Mapping) and isinstance(prior.get("provider_usage"), dict):
                    return dict(prior["provider_usage"])
                return {key: value for key in ("prompt_tokens", "completion_tokens", "total_tokens")
                        if (value := getattr(existing, key)) is not None}

            # A pre-upgrade in-flight caller can still settle its known index;
            # use its original cap, including the transport's implicit floor.
            reserved = self._call_reservations(session, row).get(call_index)
            cap = reserved if reserved is not None else max(
                _MIN_OUTPUT_TOKENS, min(int(requested), MAX_OUTPUT_TOKENS_PER_CALL),
            )
            prompt = usage.get("prompt_tokens")
            completion = usage.get("completion_tokens")
            total = usage.get("total_tokens")
            reasoning = usage.get("reasoning_tokens", 0)
            # OpenAI-compatible reasoning is a subset of completion tokens, not
            # additive. An inconsistent report cannot release any reservation.
            trustworthy = (not interrupted and prompt is not None and prompt > 0
                           and completion is not None and completion > 0
                           and reasoning <= completion
                           and (total is None or total == prompt + completion))
            observed_output = max(completion or 0, reasoning,
                                  total - prompt if total is not None and prompt is not None else 0)
            charged = observed_output if trustworthy else max(cap, observed_output)
            status = "reported" if trustworthy else "partial" if usage else "unknown"
            row.prompt_tokens += int(prompt or 0)
            row.completion_tokens += int(completion or 0)
            row.total_tokens += int(total or 0)
            row.charged_output_tokens += charged
            if status != "reported":
                row.unknown_usage_calls += 1
            session.add(
                AIUsageRecord(
                    task_id=task_id,
                    call_index=call_index,
                    model=model,
                    prompt_tokens=prompt,
                    completion_tokens=completion,
                    total_tokens=total,
                    charged_output_tokens=charged,
                    usage_status=status,
                    finish_reason=finish_reason,
                )
            )
            self._event(session, task_id, "usage", {
                "call_index": call_index,
                "status": status,
                "prompt_tokens": prompt,
                "completion_tokens": completion,
                "total_tokens": total,
                "charged_output_tokens": charged,
                "provider_usage": usage,
                "output_cap_exceeded": observed_output > cap,
            })
            return usage

    def complete(self, task_id: str, result: Mapping[str, Any]) -> None:
        _retry_write(lambda: self._complete_once(task_id, result))

    def _complete_once(self, task_id: str, result: Mapping[str, Any]) -> None:
        with Session(self.engine) as session, session.begin():
            row = self.lock_task_row(session, task_id)
            if row is None:
                raise AITaskError("AI 任务不存在。")
            if row.status in TERMINAL_STATUSES:
                return
            if row.cancel_requested:
                row.status = "cancelled"
                row.finished_at = self.now()
                self._event(session, task_id, "cancelled", {})
                return
            chat = result.get('chat_result',{})
            failed = chat.get('trace',{}).get('status') in {'failed','timeout','max_steps'}
            row.status = 'failed' if failed else 'completed'
            row.result = dict(result)
            if failed:
                row.error_text = {
                    'timeout': '本轮 AI 任务执行超时，已有结果已保留，请查看本轮执行记录后继续。',
                    'max_steps': '本轮 AI 任务达到执行上限，已有结果已保留，请查看本轮执行记录后继续。',
                }.get(chat.get('trace', {}).get('status'),
                      '本轮 AI 任务尚未完成，已有结果已保留，请查看本轮执行记录。')
                row.result['failure'] = {'message':row.error_text,'category':'execution','retryable':True}
            row.finished_at = self.now()
            self._event(session, task_id, row.status, row.result.get('failure',{}))

    def fail(
        self,
        task_id: str,
        message: str,
        *,
        category: str = "unknown",
        retryable: bool = True,
    ) -> None:
        safe = str(message).strip()[:500] or "AI 任务执行失败。"
        safe_category = str(category).strip()[:64] or "unknown"
        failure = {
            "message": safe,
            "category": safe_category,
            "retryable": bool(retryable),
        }
        _retry_write(lambda: self._fail_once(task_id, failure))

    def _fail_once(self, task_id: str, failure: dict[str, Any]) -> None:
        with Session(self.engine) as session, session.begin():
            row = self.lock_task_row(session, task_id)
            if row is None or row.status in TERMINAL_STATUSES:
                return
            self._finish_failure(session, row, failure)

    def _finish_failure(self, session: Session, row: AITask, failure: dict[str, Any]) -> None:
        row.finished_at = self.now()
        if row.cancel_requested:
            row.status = "cancelled"
            self._event(session, row.id, "cancelled", {})
            return
        row.status = "failed"
        row.error_text = failure["message"]
        row.result = {**dict(row.result or {}), "failure": failure}
        self._event(session, row.id, "failed", failure)

    def cancel(self, task_id: str) -> dict[str, Any]:
        def write() -> None:
            with Session(self.engine) as session, session.begin():
                row = self.lock_task_row(session, task_id)
                if row is None:
                    raise AITaskError("AI 任务不存在。")
                # 重试保留首次取消事件，晚到请求保留已提交的终态结果。
                if row.status in TERMINAL_STATUSES or row.cancel_requested:
                    return
                row.cancel_requested = True
                if row.status == "queued":
                    row.status = "cancelled"
                    row.finished_at = self.now()
                    self._event(session, task_id, "cancelled", {})
                elif row.status == "running":
                    self._event(session, task_id, "cancel_requested", {})

        _retry_write(write)
        return self.get(task_id)

    def finish_cancelled(self, task_id: str) -> None:
        _retry_write(lambda: self._finish_cancelled_once(task_id))

    def _finish_cancelled_once(self, task_id: str) -> None:
        with Session(self.engine) as session, session.begin():
            row = self.lock_task_row(session, task_id)
            if row is None or row.status in TERMINAL_STATUSES:
                return
            row.status = "cancelled"
            row.cancel_requested = True
            row.finished_at = self.now()
            self._event(session, task_id, "cancelled", {})

    def is_cancel_requested(self, task_id: str) -> bool:
        with Session(self.engine) as session:
            value = session.scalar(select(AITask.cancel_requested).where(AITask.id == task_id))
            if value is None:
                raise AITaskError("AI 任务不存在。")
            return bool(value)

    @staticmethod
    def _task_dto(row: AITask) -> dict[str, Any]:
        return {
            "id": row.id,
            "page_id": row.page_id,
            "capability_id": row.capability_id,
            "status": row.status,
            "model": row.model,
            "context": dict(row.context),
            "result": dict(row.result) if row.result else None,
            "error": row.error_text,
            "cancel_requested": row.cancel_requested,
            "budget": {
                "input_tokens": row.input_token_budget,
                "output_tokens": row.output_token_budget,
                "max_model_calls": row.max_model_calls,
            },
            "usage": {
                "model_calls": row.model_calls,
                "prompt_tokens": row.prompt_tokens,
                "completion_tokens": row.completion_tokens,
                "total_tokens": row.total_tokens,
                "charged_output_tokens": row.charged_output_tokens,
                "unknown_usage_calls": row.unknown_usage_calls,
                "status": "partial_or_unknown" if row.unknown_usage_calls else "reported",
            },
            "created_at": _utc_iso(row.created_at),
            "updated_at": _utc_iso(row.updated_at),
            "started_at": _utc_iso(row.started_at),
            "finished_at": _utc_iso(row.finished_at),
        }

    def get(self, task_id: str, *, after_sequence: int = 0) -> dict[str, Any]:
        if type(after_sequence) is not int or after_sequence < 0:
            raise AITaskError("AI 任务事件游标无效。")
        with Session(self.engine) as session:
            row = session.get(AITask, task_id)
            if row is None:
                raise AITaskError("AI 任务不存在。")
            events = session.scalars(
                select(AITaskEvent)
                .where(
                    AITaskEvent.task_id == task_id,
                    AITaskEvent.sequence > after_sequence,
                )
                .order_by(AITaskEvent.sequence.asc())
                .limit(500)
            ).all()
            return {
                "task": self._task_dto(row),
                "events": [
                    {
                        "sequence": event.sequence,
                        "kind": event.kind,
                        "payload": dict(event.payload),
                        "created_at": _utc_iso(event.created_at),
                    }
                    for event in events
                ],
                "next_sequence": events[-1].sequence if events else after_sequence,
            }

    def usage_summary(self, *, page_id: str | None = None) -> dict[str, Any]:
        with Session(self.engine) as session:
            statement = select(AITask)
            if page_id is not None:
                statement = statement.where(AITask.page_id == page_id)
            rows = session.scalars(statement.order_by(AITask.created_at.desc()).limit(500)).all()
        return {
            "page_id": page_id,
            "tasks": len(rows),
            "model_calls": sum(row.model_calls for row in rows),
            "prompt_tokens": sum(row.prompt_tokens for row in rows),
            "completion_tokens": sum(row.completion_tokens for row in rows),
            "total_tokens": sum(row.total_tokens for row in rows),
            "unknown_usage_calls": sum(row.unknown_usage_calls for row in rows),
        }


class BudgetedAIClient:
    """Wrap an OpenAI-compatible client with persistent call admission and usage."""

    def __init__(self, client: Any, ledger: AITaskLedger, task_id: str) -> None:
        self._client = client
        self._ledger = ledger
        self._task_id = task_id
        self.model = str(getattr(client, "model", "unknown"))
        self.supports_streaming = callable(getattr(client, "chat_completion_stream", None))

    def _run(self, method: str, messages: list[dict[str, Any]], kwargs: dict[str, Any]) -> dict[str, Any]:
        requested = int(kwargs.get("max_tokens", 1200))
        call_index, allowed = self._ledger.reserve_call(self._task_id, requested)
        kwargs["max_tokens"] = allowed
        response: dict[str, Any] | None = None
        interrupted = True
        try:
            response = getattr(self._client, method)(messages, **kwargs)
            interrupted = False
            return response
        except BaseException as exc:
            # Keep provisional counters without treating them as a refund.
            partial = getattr(exc, 'partial_response', None)
            if type(partial) is dict:
                response = partial
            raise
        finally:
            self._ledger.record_call(
                self._task_id,
                call_index,
                model=self.model,
                requested_output_tokens=allowed,
                response=response,
                interrupted=interrupted,
            )

    def chat_completion(self, messages: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
        return self._run("chat_completion", messages, dict(kwargs))

    def chat_completion_stream(self, messages: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
        return self._run("chat_completion_stream", messages, dict(kwargs))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)
