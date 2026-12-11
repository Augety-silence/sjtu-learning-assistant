"""Behavioral tests for bounded Wiki batch execution; no network or settings."""
from __future__ import annotations

import threading
import unittest

from sjtu_learning_assistant.ai_runtime import current_cancellation_check
from sjtu_learning_assistant.wiki_batch_executor import run_bounded_batches


class WikiBatchExecutorTests(unittest.TestCase):
    def test_three_workers_overlap_without_exceeding_the_bound(self):
        lock, release, first_wave = threading.Lock(), threading.Event(), threading.Event()
        active = 0
        peak = 0
        started = []
        caller = threading.get_ident()
        callback_threads = []
        def worker(task, checkpoint):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
                started.append(task)
                if len(started) == 3:
                    first_wave.set()
            try:
                self.assertTrue(release.wait(2))
                checkpoint({"reviewed": task})
                return task * 10
            finally:
                with lock:
                    active -= 1
        def unlock():
            self.assertTrue(first_wave.wait(2))
            release.set()
        coordinator = threading.Thread(target=unlock)
        coordinator.start()
        result = run_bounded_batches([(i, i) for i in (5, 4, 3, 2, 1, 0)], worker,
            max_workers=3,
            on_checkpoint=lambda *_: callback_threads.append(threading.get_ident()),
            on_result=lambda *_: callback_threads.append(threading.get_ident()))
        coordinator.join(2)
        self.assertFalse(coordinator.is_alive())
        self.assertEqual(3, peak)
        self.assertEqual([0, 1, 2, 3, 4, 5], [row.task_id for row in result.outcomes])
        self.assertEqual([0, 10, 20, 30, 40, 50], [row.value for row in result.outcomes])
        self.assertTrue(all(row.status == "succeeded" for row in result.outcomes))
        self.assertEqual({caller}, set(callback_threads))
        self.assertEqual((), result.pending_task_ids)

    def test_single_task_failure_preserves_other_successful_results(self):
        failure = RuntimeError("synthetic task failure")
        def worker(task, checkpoint):
            if task == "bad":
                raise failure
            return "reviewed " + task
        result = run_bounded_batches([("z", "good"), ("a", "bad"), ("m", "other")],
                                     worker, max_workers=2)
        self.assertEqual(["a", "m", "z"], [row.task_id for row in result.outcomes])
        self.assertIs(failure, result.outcomes[0].error)
        self.assertEqual("failed", result.outcomes[0].status)
        self.assertEqual(["reviewed other", "reviewed good"],
                         [row.value for row in result.outcomes[1:]])
        self.assertEqual((), result.pending_task_ids)

    def test_cancellation_before_execution_starts_no_task(self):
        calls = []
        result = run_bounded_batches([(0, "a"), (1, "b")],
            lambda task, _: calls.append(task), cancelled=lambda: True, max_workers=3)
        self.assertEqual([], calls)
        self.assertEqual((), result.outcomes)
        self.assertEqual((0, 1), result.pending_task_ids)
        self.assertTrue(result.cancelled)

    def test_cancellation_after_one_result_does_not_submit_the_next_batch(self):
        cancelled, calls = threading.Event(), []
        def worker(task, checkpoint):
            calls.append(task)
            cancelled.set()
            return {"reviewed": task}
        result = run_bounded_batches([(i, i) for i in range(5)], worker,
                                     cancelled=cancelled.is_set, max_workers=1)
        self.assertEqual([0], calls)
        self.assertEqual(1, len(result.outcomes))
        self.assertEqual({"reviewed": 0}, result.outcomes[0].value)
        self.assertEqual("succeeded", result.outcomes[0].status)
        self.assertEqual((1, 2, 3, 4), result.pending_task_ids)
        self.assertTrue(result.cancelled)

    def test_cancellation_keeps_both_inflight_successes_and_stops_new_batches(self):
        lock, both_started, cancelled = threading.Lock(), threading.Event(), threading.Event()
        started = []
        def worker(task, checkpoint):
            with lock:
                started.append(task)
                if len(started) == 2:
                    both_started.set()
            self.assertTrue(both_started.wait(2))
            if task == 1:
                cancelled.set()
            self.assertTrue(cancelled.wait(2))
            return {"reviewed": task}
        result = run_bounded_batches([(i, i) for i in range(6)], worker,
                                     cancelled=cancelled.is_set, max_workers=2)
        self.assertEqual([0, 1], sorted(started))
        self.assertEqual([0, 1], [row.task_id for row in result.outcomes])
        self.assertTrue(all(row.status == "succeeded" for row in result.outcomes))
        self.assertEqual((2, 3, 4, 5), result.pending_task_ids)

    def test_checkpoint_is_persisted_on_caller_thread_before_repair_continues(self):
        caller = threading.get_ident()
        persisted = threading.Event()
        saved = []
        stages = []
        def checkpoint_callback(task_id, value):
            self.assertEqual(caller, threading.get_ident())
            self.assertEqual("batch", task_id)
            saved.append(value)
            persisted.set()
        def worker(task, checkpoint):
            stages.append("draft")
            metadata = {"repair_status": "pending", "nested": {"attempt": 1}}
            checkpoint(metadata)
            self.assertTrue(persisted.is_set())
            metadata["nested"]["attempt"] = 2
            stages.extend(["repair", "review"])
            checkpoint({"repair_status": "completed"})
            return {"approved": True}
        result = run_bounded_batches([("batch", {})], worker,
                                     on_checkpoint=checkpoint_callback)
        self.assertEqual(["draft", "repair", "review"], stages)
        self.assertEqual(1, saved[0]["nested"]["attempt"])
        self.assertEqual("completed", saved[1]["repair_status"])
        self.assertTrue(result.outcomes[0].value["approved"])

    def test_worker_inherits_explicit_cancellation_scope(self):
        cancelled = threading.Event()
        check = cancelled.is_set
        def worker(task, checkpoint):
            self.assertIs(check, current_cancellation_check())
            self.assertFalse(current_cancellation_check()())
            cancelled.set()
            self.assertTrue(current_cancellation_check()())
            return "completed"
        result = run_bounded_batches([(0, None)], worker, cancelled=check)
        self.assertEqual("completed", result.outcomes[0].value)
        self.assertFalse(current_cancellation_check()())

    def test_checkpoint_failure_is_reported_and_other_started_task_is_collected(self):
        both_started, lock = threading.Event(), threading.Lock()
        persistence_failed = threading.Event()
        count = 0
        failure = OSError("synthetic checkpoint persistence failure")
        def worker(task, checkpoint):
            nonlocal count
            with lock:
                count += 1
                if count == 2:
                    both_started.set()
            self.assertTrue(both_started.wait(2))
            if task == 0:
                checkpoint({"stage": "pending"})
                self.fail("repair cannot continue after checkpoint failure")
            self.assertTrue(persistence_failed.wait(2))
            return "other reviewed batch"
        def on_checkpoint(*_):
            persistence_failed.set()
            raise failure
        result = run_bounded_batches([(i, i) for i in range(3)], worker,
                                     on_checkpoint=on_checkpoint, max_workers=2)
        self.assertIs(failure, result.outcomes[0].error)
        self.assertEqual("other reviewed batch", result.outcomes[1].value)
        self.assertEqual(1, len(result.callback_errors))
        self.assertIs(failure, result.callback_errors[0].error)
        self.assertEqual((2,), result.pending_task_ids)

    def test_result_callback_failure_does_not_lose_inflight_results(self):
        both_started, lock = threading.Event(), threading.Lock()
        persistence_failed = threading.Event()
        count = 0
        failure = OSError("synthetic result persistence failure")
        def worker(task, checkpoint):
            nonlocal count
            with lock:
                count += 1
                if count == 2:
                    both_started.set()
            self.assertTrue(both_started.wait(2))
            if task == 1:
                self.assertTrue(persistence_failed.wait(2))
            return task
        def on_result(outcome):
            if outcome.task_id == 0:
                persistence_failed.set()
                raise failure
        result = run_bounded_batches([(i, i) for i in range(3)], worker,
                                     on_result=on_result, max_workers=2)
        self.assertEqual([0, 1], [row.value for row in result.outcomes])
        self.assertEqual(1, len(result.callback_errors))
        self.assertEqual("result", result.callback_errors[0].event)
        self.assertEqual((2,), result.pending_task_ids)

    def test_ids_are_stable_and_numeric_ids_are_sorted_numerically(self):
        result = run_bounded_batches([("z", "z"), (10, 10), (2, 2), ("a", "a")],
                                     lambda task, _: task, max_workers=2)
        self.assertEqual([2, 10, "a", "z"], [row.task_id for row in result.outcomes])

    def test_invalid_or_duplicate_ids_and_invalid_bounds_start_no_worker(self):
        cases = [
            ([(0, None), (0, None)], 1),
            ([(False, None)], 1),
            ([("", None)], 1),
            ([(0, None)], 0),
            ([(0, None)], 4),
            ([(0, None)], True),
        ]
        for tasks, bound in cases:
            with self.subTest(tasks=tasks, bound=bound):
                calls = []
                with self.assertRaises(ValueError):
                    run_bounded_batches(tasks, lambda task, _: calls.append(task),
                                         max_workers=bound)
                self.assertEqual([], calls)

    def test_empty_tasks_do_not_create_callbacks(self):
        calls = []
        result = run_bounded_batches([], lambda *_: self.fail("no task"),
                                     on_result=calls.append)
        self.assertEqual((), result.outcomes)
        self.assertEqual((), result.pending_task_ids)
        self.assertEqual([], calls)

    def test_cancellation_during_review_checkpoint_keeps_later_checkpoints_and_result(self):
        cancelled, saved, results = threading.Event(), [], []
        def checkpoint_callback(task_id, value):
            saved.append((task_id, value))
            cancelled.set()
        def worker(task, checkpoint):
            checkpoint({"reviewed": True})
            checkpoint({"cached": True})
            return {"approved": True}
        result = run_bounded_batches([(0, None), (1, None)], worker,
            cancelled=cancelled.is_set, on_checkpoint=checkpoint_callback,
            on_result=results.append, max_workers=1)
        self.assertEqual([(0, {"reviewed": True}), (0, {"cached": True})], saved)
        self.assertEqual(1, len(results))
        self.assertTrue(results[0].value["approved"])
        self.assertEqual("succeeded", result.outcomes[0].status)
        self.assertEqual((1,), result.pending_task_ids)
        self.assertTrue(result.cancelled)

    def test_cancellation_checker_failure_is_reported_once_and_keeps_finished_work(self):
        entered, caller = threading.Event(), threading.get_ident()
        failure = RuntimeError("synthetic cancellation checker failure")
        def check():
            if threading.get_ident() == caller and entered.is_set():
                raise failure
            return False
        def worker(task, checkpoint):
            entered.set()
            return "reviewed"
        result = run_bounded_batches([(0, None), (1, None)], worker,
                                     cancelled=check, max_workers=1)
        self.assertEqual("reviewed", result.outcomes[0].value)
        self.assertEqual(1, len(result.callback_errors))
        self.assertEqual("cancellation", result.callback_errors[0].event)
        self.assertIs(failure, result.callback_errors[0].error)
        self.assertEqual((1,), result.pending_task_ids)


if __name__ == "__main__":
    unittest.main()
