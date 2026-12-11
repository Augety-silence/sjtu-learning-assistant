"""Bounded independent Wiki tasks with caller-thread checkpoint persistence.

Workers own their mutable batch records and evidence paths. They run the existing
model runner unchanged, so its request limiter, reservations and timeouts remain
effective. This executor neither calls models nor edits course manifests.
"""
from __future__ import annotations

import copy
import queue
import threading
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from .ai_runtime import cancellation_scope

BatchId = int | str


@dataclass(frozen=True)
class BatchOutcome:
    task_id: BatchId
    status: str
    value: Any = None
    error: Exception | None = None
    started: bool = True


@dataclass(frozen=True)
class BatchCallbackError:
    task_id: BatchId | None
    event: str
    error: Exception


@dataclass(frozen=True)
class BatchExecutionResult:
    outcomes: tuple[BatchOutcome, ...]
    pending_task_ids: tuple[BatchId, ...]
    cancelled: bool
    callback_errors: tuple[BatchCallbackError, ...] = ()


@dataclass
class _Checkpoint:
    task_id: BatchId
    value: Any
    acknowledged: threading.Event
    error: Exception | None = None


def _order(identity: BatchId):
    return (0, identity) if type(identity) is int else (1, identity)


def run_bounded_batches(
    tasks: Iterable[tuple[BatchId, Any]],
    worker: Callable[[Any, Callable[[Any], None]], Any],
    *,
    cancelled: Callable[[], bool] = lambda: False,
    on_checkpoint: Callable[[BatchId, Any], None] | None = None,
    on_result: Callable[[BatchOutcome], None] | None = None,
    max_workers: int = 1,
) -> BatchExecutionResult:
    """Execute at most three independent tasks and collect all started results.

    Input order controls dispatch; stable IDs control returned result order.
    A worker's checkpoint waits for the caller-thread persistence callback before
    continuing. Ordinary task failures are isolated. Cancellation stops new
    dispatch and skips submitted work which has not started, while completed
    values and checkpoints remain available. Callback persistence failures stop
    dispatch, are reported separately, and do not discard other inflight results.

    Callbacks run exclusively on the thread calling this function. Source and
    manifest dictionaries must not be shared between workers; pass independent
    batch copies and let these callbacks update the overall manifest.
    """
    if type(max_workers) is not int or not 1 <= max_workers <= 3:
        raise ValueError("Batch worker count must be an integer from one to three.")
    items = list(tasks)
    identities = set()
    for item in items:
        if type(item) not in (tuple, list) or len(item) != 2:
            raise ValueError("Each batch task requires a stable ID and an independent value.")
        identity = item[0]
        if type(identity) not in (int, str) or (type(identity) is str and not identity):
            raise ValueError("Batch IDs must be nonempty strings or integers.")
        if identity in identities:
            raise ValueError("Batch IDs must be unique.")
        identities.add(identity)

    events: queue.Queue = queue.Queue()
    closing = threading.Event()
    futures: dict[Future, BatchId] = {}
    outcomes: dict[BatchId, BatchOutcome] = {}
    callback_errors = []
    next_index = 0
    stopped = False
    was_cancelled = False

    def observe_cancellation():
        nonlocal stopped, was_cancelled
        if stopped:
            return
        try:
            if cancelled():
                stopped, was_cancelled = True, True
        except Exception as exc:
            callback_errors.append(BatchCallbackError(None, "cancellation", exc))
            stopped = True

    observe_cancellation()
    if not items or stopped:
        return BatchExecutionResult((), tuple(sorted(identities, key=_order)),
                                    was_cancelled, tuple(callback_errors))

    def invoke(identity, task):
        started = False
        try:
            if cancelled():
                return BatchOutcome(identity, "cancelled", started=False)
            started = True
            def checkpoint(value):
                # The caller receives a snapshot, never a concurrently mutated
                # reference to the worker's repair status or source metadata.
                event = _Checkpoint(identity, copy.deepcopy(value), threading.Event())
                events.put(("checkpoint", event))
                while not event.acknowledged.wait(0.05):
                    if closing.is_set():
                        raise RuntimeError("Batch executor stopped before checkpoint acknowledgement.")
                if event.error is not None:
                    raise event.error
            with cancellation_scope(cancelled):
                value = worker(task, checkpoint)
            # A cancellation arriving after an independently reviewed result
            # must not turn that completed result into a missing batch.
            return BatchOutcome(identity, "succeeded", value=value)
        except Exception as exc:
            return BatchOutcome(identity, "failed", error=exc, started=started)

    pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="wiki-batch")
    try:
        def submit_available():
            nonlocal next_index
            observe_cancellation()
            while not stopped and next_index < len(items) and len(futures) < max_workers:
                observe_cancellation()
                if stopped:
                    break
                identity, task = items[next_index]
                next_index += 1
                future = pool.submit(invoke, identity, task)
                futures[future] = identity
                future.add_done_callback(lambda done: events.put(("result", done)))

        submit_available()
        while futures:
            observe_cancellation()
            if stopped:
                for future in futures:
                    future.cancel()
            try:
                kind, event = events.get(timeout=0.05)
            except queue.Empty:
                continue
            if kind == "checkpoint":
                try:
                    if on_checkpoint is not None:
                        on_checkpoint(event.task_id, event.value)
                except Exception as exc:
                    event.error = exc
                    callback_errors.append(BatchCallbackError(event.task_id, "checkpoint", exc))
                    stopped = True
                finally:
                    event.acknowledged.set()
                continue
            identity = futures.pop(event)
            try:
                outcome = event.result()
            except CancelledError:
                outcome = BatchOutcome(identity, "cancelled", started=False)
            outcomes[identity] = outcome
            if outcome.status == "cancelled":
                stopped, was_cancelled = True, True
            try:
                if on_result is not None:
                    on_result(outcome)
            except Exception as exc:
                callback_errors.append(BatchCallbackError(identity, "result", exc))
                stopped = True
            submit_available()
    finally:
        # If the caller is interrupted, unblock any worker awaiting a checkpoint
        # before joining its thread; a checkpoint must not deadlock shutdown.
        closing.set()
        pool.shutdown(wait=True, cancel_futures=True)

    pending = identities - {identity for identity, outcome in outcomes.items() if outcome.started}
    return BatchExecutionResult(
        tuple(outcomes[identity] for identity in sorted(outcomes, key=_order)),
        tuple(sorted(pending, key=_order)),
        was_cancelled,
        tuple(callback_errors),
    )
