"""Private, single-use checkpoints for a chat's accepted plain-text output.

These rows are not task events or results. Session writes take the session gate
before the task gate; cancellation only needs the task gate. Recovery never
runs an executor or consumes a checkpoint except through the explicit claim.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
import secrets
from typing import Any

from sqlalchemy import Column, ForeignKey, Integer, MetaData, String, Table, Text, delete, func, inspect, select, update
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateTable

from .ai_tasks import AIBudgetExceeded, AITaskCancelled, AITaskError, AITaskLedger, _retry_write
from .models import AIChatMessage, AIChatMessageAttachment, AIChatSession, AITask, AITaskEvent, Course
from .course_scope import term_identity

_MAX_TEXT = 48_000
_MAX_CONTINUATIONS = 16
_DEPTHS = {'quick', 'standard', 'deep'}
_UNSAFE_TEXT = re.compile(
    r'\[masked_config_|<\s*/?\s*(?:think|analysis|reasoning|tool(?:_call|_result)?)\b'
    r'|-----BEGIN [^\n-]*PRIVATE KEY-----|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b'
    r'|\b(?:xox[baprs]-|sk_live_|rk_live_)[a-zA-Z0-9_-]{8,}', re.I,
)
_CHECKPOINT = Table(
    'ai_chat_output_checkpoints', MetaData(),
    Column('task_id', String(36), ForeignKey(AITask.id, ondelete='CASCADE'), primary_key=True),
    Column('session_id', String(36), ForeignKey(AIChatSession.id, ondelete='CASCADE'), nullable=False, index=True),
    Column('user_message_id', Integer, nullable=False),
    Column('input_digest', String(64), nullable=False),
    Column('owner_sequence', Integer, nullable=False),
    Column('revision', String(64), nullable=False),
    Column('evidence', Text),  # NULL = original plain-output checkpoint.
    Column('depth', String(16), nullable=False),
    Column('text', Text, nullable=False),
    Column('continuations', Integer, nullable=False),
)


@dataclass(frozen=True)
class ChatOutputResume:
    task_id: str
    user_message_id: int
    user_text: str
    model: str
    depth: str
    context: dict[str, Any]
    execution_id: str
    output: dict[str, Any]
    after_sequence: int


def valid_checkpoint_text(text: object) -> bool:
    return (type(text) is str and len(text) <= _MAX_TEXT and bool(text.strip())
            and '\x00' not in text and not _UNSAFE_TEXT.search(text))


def _valid_progress(text: object, continuations: object) -> bool:
    return valid_checkpoint_text(text) and type(continuations) is int and 0 <= continuations <= _MAX_CONTINUATIONS


def lock_chat_session(session: Session, session_id: str) -> bool:
    return bool(session.execute(update(AIChatSession).where(AIChatSession.id == session_id)
                                .values(updated_at=AIChatSession.updated_at)).rowcount)


def _lock_task(ledger: AITaskLedger, session: Session, task_id: str) -> AITask | None:
    return ledger.lock_task_row(session, task_id)


def _owner(session: Session, task_id: str) -> AITaskEvent | None:
    return session.scalar(select(AITaskEvent).where(
        AITaskEvent.task_id == task_id, AITaskEvent.kind == 'runtime_owner'
    ).order_by(AITaskEvent.sequence.desc()).limit(1))


def _original(session: Session, task_id: str, session_id: str) -> AIChatMessage | None:
    links = session.scalars(select(AITaskEvent.payload).where(
        AITaskEvent.task_id == task_id, AITaskEvent.kind == 'chat_binding'
    ).limit(2)).all()
    if len(links) != 1 or links[0].get('session_id') != session_id:
        return None
    original_id = links[0].get('user_message_id')
    if type(original_id) is not int:
        return None
    latest = session.scalar(select(AIChatMessage).where(AIChatMessage.session_id == session_id)
                            .order_by(AIChatMessage.sequence.desc()).limit(1))
    if latest is None or latest.id != original_id or latest.role != 'user' or _UNSAFE_TEXT.search(latest.content):
        return None
    if session.scalar(select(AITaskEvent.id).where(
        AITaskEvent.task_id == task_id, AITaskEvent.kind == 'steering_requested'
    ).limit(1)) is not None:
        return None
    # Even inherited attachments can change the original request or carry credentials.
    if session.scalar(select(AIChatMessageAttachment.message_id).join(AIChatMessage).where(
        AIChatMessage.session_id == session_id
    ).limit(1)) is not None:
        return None
    return latest


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _has_store(session: Session) -> bool:
    return session.bind.dialect.name == 'sqlite' and inspect(session.connection()).has_table(_CHECKPOINT.name)


def _has_revision(session: Session) -> bool:
    return _has_store(session) and any(col['name'] == 'revision' for col in
                                       inspect(session.connection()).get_columns(_CHECKPOINT.name))


def valid_resume_revision(value: object) -> bool:
    return type(value) is str and re.fullmatch(r'[0-9a-f]{64}', value) is not None


def discard_in_session(session: Session, *, task_id: str | None = None, session_id: str | None = None) -> None:
    """Remove a checkpoint under the caller's session/task transaction gate."""
    if task_id is None and session_id is None:
        raise ValueError('checkpoint identity required')
    if not _has_store(session):
        return
    statement = delete(_CHECKPOINT)
    if task_id is not None:
        statement = statement.where(_CHECKPOINT.c.task_id == task_id)
    if session_id is not None:
        statement = statement.where(_CHECKPOINT.c.session_id == session_id)
    session.execute(statement)


def discard_output_checkpoint(ledger: AITaskLedger, task_id: str, execution_id: str) -> None:
    def write():
        with Session(ledger.engine) as session, session.begin():
            if _lock_task(ledger, session, task_id) is not None:
                owner = _owner(session, task_id)
                if owner is not None and owner.payload.get('execution_id') == execution_id:
                    discard_in_session(session, task_id=task_id)
    _retry_write(write)


def cancel_interrupted_checkpoint(ledger: AITaskLedger, task_id: str) -> None:
    """Serialize proactive cancel of a failed/interrupted task with resume claim."""
    if ledger.engine.dialect.name != 'sqlite':
        return

    def write():
        with Session(ledger.engine) as session, session.begin():
            task = _lock_task(ledger, session, task_id)
            if task is None or not _has_store(session):
                return
            removed = session.execute(delete(_CHECKPOINT).where(_CHECKPOINT.c.task_id == task_id)).rowcount
            if removed and _interrupted(task):
                task.cancel_requested = True
                task.status = 'cancelled'
                task.finished_at = ledger.now()
                ledger._event(session, task_id, 'cancelled', {})
    _retry_write(write)


_CATALOG_QUESTION = re.compile(r'(?:请)?(?:列出|列一下|显示|查看)?(?:本地(?:登记的)?|全部|所有)?课程(?:列表|目录)[。！？?]?')
_CATALOG_FIELDS = {'course_id', 'name', 'course_code', 'term', 'term_id'}


def _dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True)


def _catalog_snapshot(session: Session) -> dict | None:
    """One bounded local read, no registry call or external data access."""
    rows = session.execute(select(Course.id, Course.source_id, Course.name, Course.course_code,
        Course.term_name, Course.raw_data, Course.updated_at, Course.source_updated_at).order_by(
        Course.term_name.desc(), Course.name, Course.source_id).limit(13)).all()
    if not 1 <= len(rows) <= 12:
        return None
    items, versions = [], []
    for row in rows:
        item = dict(course_id=row.source_id, name=row.name, course_code=row.course_code or None,
                    term=row.term_name or None, term_id=term_identity(row.raw_data or {}, row.term_name)[0])
        if not item['course_id'] or not item['name'] or any(value is not None and (
                type(value) is not str or len(value) > 128 or not value.isprintable() or _UNSAFE_TEXT.search(value))
                for value in item.values()):
            return None
        items.append(item)
        versions.append([row.id, str(row.updated_at), str(row.source_updated_at)])
    return {'schema': 1, 'source': 'local_course_catalog', 'items': items,
            'version': _digest(_dump([items, versions]))}


def catalog_items(runs, payload) -> list | None:
    """Promote only a complete, successful, single unfiltered local catalog read."""
    if not isinstance(runs, list) or len(runs) != 1 or not isinstance(runs[0], dict) or not isinstance(payload, dict):
        return None
    run = runs[0]
    summary = run.get('result_summary') or {}
    if (run.get('tool_name') != 'list_courses' or run.get('status') != 'ok' or run.get('phase') != 'prefetch'
            or not isinstance(summary, dict) or summary.get('context_included') is not True
            or summary.get('context_truncated') is not False or payload.get('tool') != 'list_courses'
            or payload.get('arguments') != {'limit': 50}):
        return None
    result = payload.get('result')
    if not isinstance(result, dict):
        return None
    items = result.get('items')
    if (not isinstance(items, list) or not 1 <= len(items) <= 12 or result.get('scope') != 'registered_local_catalog'
            or result.get('truncated') is not False or result.get('remote_verified') is not False
            or 'next_offset' not in result or result['next_offset'] is not None or result.get('offset') != 0
            or result.get('term_id') != '' or result.get('query') != ''
            or any(type(result.get(key)) is not int or result[key] != len(items)
                   for key in ('count', 'returned_count', 'local_course_count'))
            or any(not isinstance(item, dict) or set(item) != _CATALOG_FIELDS for item in items)):
        return None
    return items


def _evidence_column(session):
    cols = inspect(session.connection()).get_columns(_CHECKPOINT.name)
    return any(col['name'] == 'evidence' for col in cols)


def _verified_evidence(session, raw):
    if not isinstance(raw, str) or len(raw) > 10_000:
        return None
    current = _catalog_snapshot(session)
    return current if current and _dump(current) == raw else None


def save_output_checkpoint(ledger: AITaskLedger, task_id: str, session_id: str, user_message_id: int,
                           execution_id: str, model: str, depth: str, text: str, continuations: int,
                           *, catalog_result: list | None = None, evidence: dict | None = None):
    if ledger.engine.dialect.name != 'sqlite':
        return  # Private checkpoint storage is supported only on the local SQLite database.
    with_catalog = catalog_result is not None or evidence is not None
    if depth not in _DEPTHS or not (_valid_progress(text, continuations) or (
            with_catalog and text == '' and type(continuations) is int and 0 <= continuations <= _MAX_CONTINUATIONS)):
        discard_output_checkpoint(ledger, task_id, execution_id)
        return

    def write():
        with Session(ledger.engine) as session, session.begin():
            if not lock_chat_session(session, session_id):
                return
            task = _lock_task(ledger, session, task_id)
            owner = _owner(session, task_id)
            if owner is None or owner.payload.get('execution_id') != execution_id:
                return
            original = _original(session, task_id, session_id)
            if (task is None or task.status != 'running' or task.cancel_requested or original is None
                    or original.id != user_message_id or task.model != model):
                discard_in_session(session, task_id=task_id)
                return
            checked = None
            if with_catalog:
                checked = _catalog_snapshot(session)
                if (not _CATALOG_QUESTION.fullmatch(original.content) or not checked
                        or (catalog_result is not None and catalog_result != checked['items'])
                        or (evidence is not None and evidence != checked)):
                    discard_in_session(session, task_id=task_id)
                    return
            if not _has_store(session):
                # SQLite already holds the transaction's write lock; no separate
                # migration, filesystem sidecar or first-writer DDL race.
                session.execute(CreateTable(_CHECKPOINT, if_not_exists=True))
            elif not _has_revision(session):
                # Leave legacy rows unclaimable (NULL) rather than granting a
                # previously issued, revisionless request authority over them.
                session.connection().exec_driver_sql(
                    'ALTER TABLE ai_chat_output_checkpoints ADD COLUMN revision VARCHAR(64)')
            if not _evidence_column(session):
                session.connection().exec_driver_sql('ALTER TABLE ai_chat_output_checkpoints ADD COLUMN evidence TEXT')
            discard_in_session(session, task_id=task_id)
            session.execute(_CHECKPOINT.insert().values(
                task_id=task_id, session_id=session_id, user_message_id=original.id,
                input_digest=_digest(original.content), owner_sequence=owner.sequence, depth=depth,
                revision=secrets.token_hex(32), text=text, continuations=continuations,
                evidence=_dump(checked) if checked is not None else None,
            ))
            return checked
    return _retry_write(write)


def _interrupted(task: AITask) -> bool:
    failure = (task.result or {}).get('failure')
    return (task.status == 'failed' and not task.cancel_requested and isinstance(failure, dict)
            and failure.get('category') == 'interrupted')


def _require_balance(ledger: AITaskLedger, session: Session, task: AITask) -> None:
    try:
        remaining = ledger._remaining_output(session, task)
    except AIBudgetExceeded:
        raise AITaskError('原任务用量不可核实，不能安全沿用余额，未继续。') from None
    if (task.model_calls >= task.max_model_calls or task.prompt_tokens >= task.input_token_budget or remaining < 256):
        raise AITaskError('原任务模型余额不足，未重置预算或继续。')


def resumable_output_task(ledger: AITaskLedger, session: Session, session_id: str) -> tuple | None:
    if not _has_revision(session):
        return None
    evidence_columns = [_CHECKPOINT.c.evidence] if _evidence_column(session) else []
    checkpoints = session.execute(select(
        _CHECKPOINT.c.task_id, _CHECKPOINT.c.owner_sequence, _CHECKPOINT.c.user_message_id,
        _CHECKPOINT.c.input_digest, _CHECKPOINT.c.revision, *evidence_columns,
    ).where(_CHECKPOINT.c.session_id == session_id)).all()
    for checkpoint in checkpoints:
        if not valid_resume_revision(checkpoint.revision):
            continue
        task = session.get(AITask, checkpoint.task_id)
        owner = _owner(session, checkpoint.task_id)
        if task is None or owner is None or task.cancel_requested:
            continue
        if not (_interrupted(task) or task.status in {'queued', 'running'}):
            continue
        if owner.sequence != checkpoint.owner_sequence or ledger._owner_alive(owner.payload):
            continue
        original = _original(session, task.id, session_id)
        if original is None or original.id != checkpoint.user_message_id or _digest(original.content) != checkpoint.input_digest:
            continue
        try:
            _require_balance(ledger, session, task)
        except AITaskError:
            continue
        raw = checkpoint._mapping.get('evidence')
        if raw is not None and _verified_evidence(session, raw) is None:
            continue
        return (task.id, checkpoint.revision, 'verified_read_only' if raw is not None else 'plain_text',
                ledger.output_budget_snapshot(session, task))
    return None


def output_resume_cursor(session: Session, task_id: str) -> int | None:
    row = session.scalar(select(AITaskEvent.payload).where(
        AITaskEvent.task_id == task_id, AITaskEvent.kind == 'output_resumed'
    ).order_by(AITaskEvent.sequence.desc()).limit(1))
    return row.get('after_sequence') if isinstance(row, dict) else None


def claim_output_checkpoint(ledger: AITaskLedger, session_id: str, task_id: str, revision: str) -> ChatOutputResume:
    """Atomically compare-and-consume exactly the generation the user saw."""
    unavailable = '当前进度不可继续，请刷新对话查看最新状态。没有重开任务。'
    if ledger.engine.dialect.name != 'sqlite' or not valid_resume_revision(revision):
        raise AITaskError(unavailable)

    def check_candidate(session, task):
        original = _original(session, task_id, session_id) if task is not None else None
        if original is None:
            raise AITaskError(unavailable)
        if task.status == 'cancelled' or task.cancel_requested:
            raise AITaskCancelled('这个对话的原任务已取消，没有继续。')
        if not _has_revision(session):
            raise AITaskError(unavailable)
        # Batch-1 rows may predate the evidence column; they remain plain text.
        columns = [col for col in _CHECKPOINT.c if col.name != 'evidence' or _evidence_column(session)]
        checkpoint = session.execute(select(*columns).where(
            _CHECKPOINT.c.task_id == task_id, _CHECKPOINT.c.session_id == session_id,
            _CHECKPOINT.c.revision == revision,
        )).mappings().one_or_none()
        if checkpoint is None:
            raise AITaskError(unavailable)
        return original, checkpoint

    # Do not recover another session's executor, or even the current session's
    # newer dead executor, on a stale POST. This preflight is read-only; it is
    # repeated under the write gate before dispatch and consumption.
    with Session(ledger.engine) as session:
        check_candidate(session, session.get(AITask, task_id))
    ledger.recover_interrupted(task_id)

    def write(owner_payload):
        with Session(ledger.engine) as session, session.begin():
            if not lock_chat_session(session, session_id):
                raise AITaskError(unavailable)
            task = _lock_task(ledger, session, task_id)
            original, checkpoint = check_candidate(session, task)
            if not _interrupted(task):
                raise AITaskError(unavailable)
            owner = _owner(session, task_id)
            raw = checkpoint.get('evidence')
            evidence = _verified_evidence(session, raw) if raw is not None else None
            if raw is not None and (evidence is None or not _CATALOG_QUESTION.fullmatch(original.content)):
                raise AITaskError('已提交的只读资料发生变化或不可核验，请重新发起查询；没有重开任务。')
            valid_progress = _valid_progress(checkpoint['text'], checkpoint['continuations']) or (
                evidence is not None and checkpoint['text'] == '' and type(checkpoint['continuations']) is int
                and 0 <= checkpoint['continuations'] <= _MAX_CONTINUATIONS)
            if (owner is None or ledger._owner_alive(owner.payload)
                    or checkpoint['owner_sequence'] != owner.sequence
                    or checkpoint['user_message_id'] != original.id or checkpoint['input_digest'] != _digest(original.content)
                    or not valid_progress
                    or checkpoint['depth'] not in _DEPTHS or not task.model):
                raise AITaskError(unavailable)
            from .chat_steering import active_chat_task
            if active_chat_task(session, session_id):
                raise AITaskError(unavailable)
            _require_balance(ledger, session, task)
            after_sequence = session.scalar(select(func.max(AITaskEvent.sequence)).where(AITaskEvent.task_id == task_id))
            value = ChatOutputResume(
                task_id, original.id, original.content, task.model, checkpoint['depth'], dict(task.context),
                owner_payload['execution_id'], {'text': checkpoint['text'], 'continuations': checkpoint['continuations'],
                                                **({'evidence': evidence} if evidence is not None else {})},
                after_sequence,
            )
            consumed = session.execute(delete(_CHECKPOINT).where(
                _CHECKPOINT.c.task_id == task_id, _CHECKPOINT.c.session_id == session_id,
                _CHECKPOINT.c.revision == revision,
            )).rowcount
            if consumed != 1:
                raise AITaskError(unavailable)
            task.status = 'queued'
            task.finished_at = None
            task.error_text = None
            task.result = {key: val for key, val in (task.result or {}).items() if key != 'failure'} or None
            ledger._event(session, task_id, 'output_resumed', {'after_sequence': after_sequence})
            ledger._event(session, task_id, 'runtime_owner', owner_payload)
            return value

    with ledger.register_execution(task_id) as owner:
        return _retry_write(lambda: write(owner))
