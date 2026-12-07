from __future__ import annotations

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from sjtu_learning_assistant.ai_runtime import SharedAIRuntime, token_reservation

BODY = {"model": "deepseek-chat", "max_tokens": 256, "messages": [{"role": "user", "content": "合成问题"}]}


class RuntimeTests(unittest.TestCase):
    def test_shared_instances_enforce_rpm_tpm_and_preserve_unknown_usage(self):
        with tempfile.TemporaryDirectory() as temp:
            now = [1000.0]
            def sleep(seconds):
                now[0] += seconds
            options = dict(clock=lambda: now[0], sleeper=sleep, rpm=1)
            first = SharedAIRuntime(Path(temp) / "runtime.sqlite3", "scope", **options)
            second = SharedAIRuntime(first.path, "scope", **options)
            with first.request(BODY, {}):
                pass
            with second.request(BODY, {}):
                pass
            self.assertGreaterEqual(now[0], 1060)
            with closing(sqlite3.connect(first.path)) as db:
                rows = db.execute("SELECT input,output,cache,reserved FROM requests").fetchall()
                self.assertEqual(2, len(rows))
                self.assertTrue(all(r[:3] == (None, None, None) and r[3] > 0 for r in rows))

    def test_inflight_lease_blocks_other_process_and_rate_limit_cools_all(self):
        with tempfile.TemporaryDirectory() as temp:
            now = [1000.0]
            def sleep(seconds):
                now[0] += seconds
            runtime = SharedAIRuntime(Path(temp) / "runtime.sqlite3", "scope", clock=lambda: now[0], sleeper=sleep, max_inflight=1)
            identity = runtime.reserve(BODY)
            other = runtime.reserve(BODY)
            self.assertGreaterEqual(now[0], 1360)
            runtime.finish(other, {"total_tokens": 20}, "http_429", now[0], rate_limited=True)
            start = now[0]
            runtime.reserve(BODY)
            self.assertGreaterEqual(now[0] - start, 60)
            runtime.finish(identity, {}, "interrupted", 1000)

    def test_token_budget_blocks_and_journal_contains_no_content(self):
        with tempfile.TemporaryDirectory() as temp:
            now = [1000.0]
            runtime = SharedAIRuntime(Path(temp) / "runtime.sqlite3", "scope", clock=lambda: now[0], sleeper=lambda n: now.__setitem__(0, now[0] + n), tpm=token_reservation(BODY))
            with runtime.request(BODY, {}):
                pass
            with runtime.request(BODY, {}):
                pass
            self.assertGreaterEqual(now[0], 1060)
            with closing(sqlite3.connect(runtime.path)) as db:
                text = str(db.execute("SELECT * FROM requests").fetchall())
                self.assertNotIn("合成问题", text)
            with self.assertRaises(RuntimeError):
                runtime.reserve({**BODY, "max_tokens": 999999})


def test_cancellation_scope_exit_restores_callable_default_even_after_failure():
    from sjtu_learning_assistant.ai_runtime import cancellation_scope, current_cancellation_check
    import pytest
    with pytest.raises(RuntimeError):
        with cancellation_scope(lambda: True):
            assert current_cancellation_check()()
            raise RuntimeError('synthetic failure')
    assert callable(current_cancellation_check())
    assert current_cancellation_check()() is False


def test_nested_cancellation_scope_restores_outer_checker():
    from sjtu_learning_assistant.ai_runtime import cancellation_scope, current_cancellation_check
    outer = lambda: True
    with cancellation_scope(outer):
        with cancellation_scope(lambda: False):
            assert current_cancellation_check()() is False
        assert current_cancellation_check() is outer
    assert current_cancellation_check()() is False


def test_heartbeat_start_failure_releases_request_reservation(tmp_path):
    import pytest
    from unittest.mock import patch
    runtime = SharedAIRuntime(tmp_path / 'runtime.sqlite3', 'synthetic', max_inflight=1)
    with patch('sjtu_learning_assistant.ai_runtime.threading.Thread.start', side_effect=RuntimeError('synthetic thread unavailable')):
        with pytest.raises(RuntimeError, match='thread unavailable'):
            with runtime.request(BODY, {}):
                pytest.fail('request must not run without its renewal thread')
    with closing(sqlite3.connect(runtime.path)) as db:
        row = db.execute('SELECT ended,outcome FROM requests').fetchone()
        assert row[0] is not None
        assert row[1] == 'RuntimeError'
    # 下一条受控请求无需等待失效租约的360秒恢复窗口。
    with runtime.request(BODY, {}):
        pass
