from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

import httpx
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

from sjtu_learning_assistant.ai_classifier import OpenAIClassificationClient
from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
from sjtu_learning_assistant.models import Base, ProviderUsage
from sjtu_learning_assistant.provider_usage import ProviderUsageLedger


class ProviderUsageTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.ledger = ProviderUsageLedger(self.engine)

    def tearDown(self):
        self.engine.dispose()

    def test_cache_aliases_unknown_and_partial_do_not_double_add(self):
        self.ledger.record("deepseek-chat", dict(prompt_tokens=100, completion_tokens=10, total_tokens=110, prompt_cache_hit_tokens=60, cached_tokens=60))
        self.ledger.record("qwen", dict(prompt_tokens=0, completion_tokens=0, total_tokens=0))
        self.ledger.record("minimax", {})
        result = self.ledger.summary()["periods"]["all"]
        self.assertEqual(3, result["calls"])
        self.assertEqual(100, result["metrics"]["input"]["tokens"])
        self.assertEqual(110, result["metrics"]["total"]["tokens"])
        self.assertEqual(dict(tokens=60, reported_calls=1, missing_calls=2), result["metrics"]["cache"])

    def test_calendar_range_and_no_500_row_cap(self):
        now = datetime(2026, 11, 21, 9, tzinfo=timezone(timedelta(hours=8)))
        with Session(self.engine) as session, session.begin():
            for i in range(501):
                session.add(ProviderUsage(id=str(i), model="qwen", prompt_tokens=1, created_at=now.astimezone(timezone.utc)))
            session.add(ProviderUsage(id="yesterday", model="qwen", prompt_tokens=10, created_at=(now-timedelta(days=1)).astimezone(timezone.utc)))
            session.add(ProviderUsage(id="old", model="qwen", created_at=(now-timedelta(days=7)).astimezone(timezone.utc)))
        result = self.ledger.summary(now=now)["periods"]
        self.assertEqual(501, result["today"]["calls"])
        self.assertEqual(502, result["week"]["calls"])
        self.assertEqual(503, result["all"]["calls"])

    def test_nonstream_invalid_response_is_counted_and_secret_not_stored(self):
        def handler(request):
            return httpx.Response(200, json={"choices": [], "usage": {"prompt_tokens": 3, "api_key": "secret"}}, request=request)
        client = OpenAIClassificationClient(api_key="fake", transport=httpx.MockTransport(handler), limiter=lambda: None, usage_recorder=self.ledger.record)
        with self.assertRaises(Exception):
            client.chat_completion([dict(role="user", content="private-text")])
        client.close()
        result = self.ledger.summary()["periods"]["all"]
        self.assertEqual(1, result["calls"])
        self.assertEqual(3, result["metrics"]["input"]["tokens"])
        names = {column["name"] for column in inspect(self.engine).get_columns("provider_usage")}
        self.assertTrue(names.isdisjoint({"api_key", "content", "prompt", "base_url"}))

    def test_stream_fallback_counts_each_attempt_once(self):
        count = 0
        def handler(request):
            nonlocal count
            count += 1
            if count == 1:
                return httpx.Response(400, request=request)
            stream = ('data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}\n\n'
                      'data: {"choices":[],"usage":{"prompt_tokens":5,"completion_tokens":1,"total_tokens":6,"prompt_tokens_details":{"cached_tokens":2}}}\n\n'
                      'data: [DONE]\n\n')
            return httpx.Response(200, text=stream, request=request)
        client = OpenAIClassificationClient(api_key="fake", transport=httpx.MockTransport(handler), limiter=lambda: None, usage_recorder=self.ledger.record)
        client.chat_completion_stream([dict(role="user", content="test")], on_delta=lambda *a: None)
        client.close()
        result = self.ledger.summary()["periods"]["all"]
        self.assertEqual(2, result["calls"])
        self.assertEqual(dict(tokens=2, reported_calls=1, missing_calls=1), result["metrics"]["cache"])

    def test_meter_failure_does_not_retry_or_break_completion(self):
        def fail(*args):
            raise RuntimeError("secret exception")
        client = OpenAIClassificationClient(api_key="fake", usage_recorder=fail, limiter=lambda: None,
            transport=httpx.MockTransport(lambda r: httpx.Response(200, request=r, json={"choices":[{"message":{"content":"ok"}}]})))
        self.assertEqual("ok", client.chat_completion([dict(role="user", content="test")])["content"])
        client.close()

    def test_existing_0021_schema_upgrade_preserves_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = create_engine("sqlite:///" + str(Path(tmp)/"app.db"))
            bootstrap_sqlite(engine)
            with engine.begin() as conn:
                conn.exec_driver_sql("DROP TABLE provider_usage")
                conn.exec_driver_sql("UPDATE alembic_version SET version_num='0021'")
            self.assertEqual("0022", bootstrap_sqlite(engine))
            self.assertIn("provider_usage", inspect(engine).get_table_names())
            engine.dispose()

    def test_category_and_model_breakdown_with_usage_scope_and_system_log(self):
        from sjtu_learning_assistant.provider_usage import ScopedAIClient, usage_scope

        with self.assertLogs("sjtu_learning_assistant.provider_usage", level="INFO") as logs:
            with usage_scope("chat"):
                self.ledger.record("deepseek-chat", dict(prompt_tokens=800, completion_tokens=200, total_tokens=1000))
            with usage_scope("background_files"):
                self.ledger.record("deepseek-chat", dict(prompt_tokens=2000, completion_tokens=500, total_tokens=2500))
            with usage_scope("course_wiki"):
                with usage_scope("background_files", override=False):
                    self.ledger.record("qwen", dict(prompt_tokens=600, completion_tokens=150, total_tokens=750))
            # Explicit uncategorized call records under "other" with source="uncategorized".
            self.ledger.record("deepseek-chat", dict(prompt_tokens=100, completion_tokens=20, total_tokens=120))

            class DummyClient:
                def ping(self):
                    self.ledger_ref.record("deepseek-chat", dict(prompt_tokens=50, completion_tokens=10, total_tokens=60))
            dummy = DummyClient()
            dummy.ledger_ref = self.ledger
            ScopedAIClient(dummy, "classification").ping()

        self.assertTrue(any("provider_usage category=chat source=chat" in line for line in logs.output))
        self.assertTrue(any("provider_usage category=background_files source=classification" in line for line in logs.output))

        summary = self.ledger.summary()
        all_period = summary["periods"]["all"]
        self.assertEqual(5, all_period["calls"])
        by_cat = {item["id"]: item for item in all_period["by_category"]}
        self.assertEqual(1000, by_cat["chat"]["metrics"]["total"]["tokens"])
        # classification maps into top-level background_files while preserving source="classification" in DB & logs.
        self.assertEqual(2560, by_cat["background_files"]["metrics"]["total"]["tokens"])
        self.assertEqual(750, by_cat["course_wiki"]["metrics"]["total"]["tokens"])
        self.assertEqual(120, by_cat["other"]["metrics"]["total"]["tokens"])
        by_model = {item["model"]: item for item in all_period["by_model"]}
        self.assertEqual(3680, by_model["deepseek-chat"]["metrics"]["total"]["tokens"])
        self.assertEqual(750, by_model["qwen"]["metrics"]["total"]["tokens"])

    def test_additive_schema_and_historical_backfill_from_ai_usage_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = create_engine("sqlite:///" + str(Path(tmp) / "legacy.db"))
            with engine.begin() as conn:
                conn.exec_driver_sql(
                    "CREATE TABLE provider_usage ("
                    "id VARCHAR(32) PRIMARY KEY, model VARCHAR(64) NOT NULL, "
                    "prompt_tokens BIGINT, completion_tokens BIGINT, "
                    "total_tokens BIGINT, cached_tokens BIGINT, created_at DATETIME NOT NULL)"
                )
                conn.exec_driver_sql(
                    "CREATE TABLE ai_usage_records ("
                    "id INTEGER PRIMARY KEY, model VARCHAR(64) NOT NULL, "
                    "prompt_tokens BIGINT, completion_tokens BIGINT, "
                    "total_tokens BIGINT, created_at DATETIME NOT NULL)"
                )
                # Matching chat call
                conn.exec_driver_sql(
                    "INSERT INTO ai_usage_records (id, model, prompt_tokens, completion_tokens, total_tokens, created_at) "
                    "VALUES (1, 'deepseek-chat', 100, 20, 120, '2026-12-26 10:00:00')"
                )
                conn.exec_driver_sql(
                    "INSERT INTO provider_usage (id, model, prompt_tokens, completion_tokens, total_tokens, cached_tokens, created_at) "
                    "VALUES ('old_chat', 'deepseek-chat', 100, 20, 120, NULL, '2026-12-26 10:00:01')"
                )
                # Non-chat historical background compilation call
                conn.exec_driver_sql(
                    "INSERT INTO provider_usage (id, model, prompt_tokens, completion_tokens, total_tokens, cached_tokens, created_at) "
                    "VALUES ('old_bg', 'qwen3.8-27b', 2000, 300, 2300, NULL, '2026-12-26 11:00:00')"
                )
            ledger = ProviderUsageLedger(engine)
            ledger.record("deepseek-chat", dict(prompt_tokens=300, completion_tokens=50, total_tokens=350), category="chat")
            result = ledger.summary()["periods"]["all"]
            self.assertEqual(3, result["calls"])
            by_cat = {item["id"]: item for item in result["by_category"]}
            self.assertEqual(470, by_cat["chat"]["metrics"]["total"]["tokens"])
            self.assertEqual(2300, by_cat["background_files"]["metrics"]["total"]["tokens"])
            self.assertEqual(0, by_cat["other"]["calls"])
            with Session(engine) as session:
                sources = {row.id: row.source for row in session.scalars(select(ProviderUsage)).all()}
            self.assertEqual("backfill_ai_usage_records", sources["old_chat"])
            self.assertEqual("backfill_background", sources["old_bg"])
            engine.dispose()
