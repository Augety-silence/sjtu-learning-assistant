"""Wiki 引用与一次有界修复；仅隔离来源和合成模型响应。"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone
import unittest

import test_knowledge_wiki as wiki_tests
from sjtu_learning_assistant.knowledge_compiler import KnowledgeAPIError, KnowledgeResponseError


class KnowledgeWikiRecoveryTests(unittest.TestCase):
    setUp = wiki_tests.KnowledgeWikiTests.setUp
    tearDown = wiki_tests.KnowledgeWikiTests.tearDown
    add = wiki_tests.KnowledgeWikiTests.add
    runner = wiki_tests.KnowledgeWikiTests.runner

    def valid(self, model, system, content):
        return wiki_tests.KnowledgeWikiTests.runner(self, model, system, content)

    def assert_unpublished(self):
        record = self.wiki._state()["courses"][self.group["id"]]
        self.assertEqual("failed", record["status"])
        self.assertFalse(record.get("pages"))
        self.assertFalse(list((self.target / "Wiki").rglob("index.md")))
        item = next(row for row in self.wiki.browse()["items"] if row["id"] == self.group["id"])
        self.assertEqual(0, item.get("published_count", 0))
        return record

    def foundation_catalog(self, body="完整本地课件文本"):
        sources, docs, issues, truncated = self.knowledge._catalog()
        source = dict(id="current-term-md", name="本学期临时下载 Markdown", root=str(self.archive / "foundation/Documents"))
        path = self.archive / "foundation/Documents/课程.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        doc = self.knowledge._entry(source, "课程.md", "compiled")
        doc.update(contract="local-foundation-md-v1", term_name="秋", course_name="数据库", course_file_source_id="new-file")
        return sources + [source], docs + [doc], issues, truncated

    def test_segment_checkpoints_publish_only_complete_sources_across_cycles(self):
        from test_wiki_batch_compilation import WikiBatchCompilationTests
        from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledgeError
        catalog = self.foundation_catalog("证" * 100001)
        self.knowledge._catalog = lambda: catalog
        group = next(g for g in self.wiki.snapshot() if g["term"] == "秋")
        identity = next(i["id"] for i in group["ready"] if i.get("segment_count"))
        self.wiki.runner = lambda *args: WikiBatchCompilationTests.response(self, *args)
        self.wiki.batches_per_cycle = 1
        for cycle in range(4):
            self.wiki.refresh(only=group["id"])
            record = self.wiki._state()["courses"][group["id"]]
            publication = self.wiki._verified_publication(group, record)
            self.assertEqual(cycle == 3, identity in publication["source_ids"])
            self.assertEqual(2 * (cycle + 1), len(self.calls))
        self.wiki.refresh(only=group["id"])
        self.assertEqual(8, len(self.calls))
        record["batches"].pop()
        with self.assertRaises(CompiledKnowledgeError):
            self.wiki._verified_publication(group, record)

    def test_foundation_full_text_is_unreviewed_input_and_published_only_after_independent_review(self):
        body = "完整课件正文" * 1600
        catalog = self.foundation_catalog(body)
        self.knowledge._catalog = lambda: catalog
        group = next(g for g in self.wiki.snapshot() if g["term"] == "秋")
        source = next(row for row in group["ready"] if row.get("provenance") == "current-term-foundation")
        self.assertEqual(body, source["text"])
        self.assertEqual("raw-unreviewed", source["input_mode"])
        self.assertEqual(0, self.wiki._publication_counts([group], self.wiki._state(), True)["covered_sources"])
        done = self.wiki.refresh(only=group["id"])
        self.assertEqual(3, done["covered_sources"])
        raw = next(row for row in self.calls[0][1]["sources"] if row.get("input_mode") == "raw-unreviewed")
        self.assertEqual(body, raw["text"])
        page = self.wiki._state()["courses"][group["id"]]["pages"][0]
        self.assertIn("文本范围", (self.target / page["relative_path"]).read_text())

    def test_foundation_deduplicates_reviewed_auto_and_oversize_segments_without_truncation(self):
        catalog = self.foundation_catalog("原" * 60001)
        catalog[1][0]["course_file_source_id"] = "new-file"
        group = next(g for g in self.wiki._snapshot(catalog) if g["term"] == "秋")
        self.assertEqual(3, len(group["documents"]))
        self.assertEqual(2, len(group["ready"]))
        del catalog[1][0]["course_file_source_id"]
        group = next(g for g in self.wiki._snapshot(catalog) if g["term"] == "秋")
        item = next(row for row in group["documents"] if row.get("provenance") == "current-term-foundation")
        self.assertEqual("segmented", item["input_status"])
        self.assertEqual(60001, item["input_characters"])
        self.assertEqual(3, len(group["ready"]))
        plan = self.wiki._plan_batches(group, {})
        parts = [b for b in plan if "segment" in b]
        self.assertEqual(2, len(parts))
        self.assertEqual("原"*60001, "".join(self.wiki._batch_group(group,b)["ready"][0]["text"] for b in parts))
        self.assertNotIn(item["id"], self.wiki._complete_sources(group, parts[:1]))
        self.assertIn(item["id"], self.wiki._complete_sources(group, parts))

    def test_raw_auto_requires_both_hashes_and_local_text_frontmatter_and_preserves_failed_state(self):
        from hashlib import sha256
        relative = "秋/数据库/课件/未完成.pdf"
        source_hash = sha256((self.archive / relative).read_bytes()).hexdigest()
        body = "---\nconverted_by: local-text\nsource_sha256: " + source_hash + "\n---\n" + "完整课件文本" * 2000
        mirror = self.target / "Courses" / (relative + ".md")
        mirror.write_text(body)
        item = self.state["items"][relative]
        item.update(status="failed", contract="course-lecture-v2", source_relative=relative,
                    source_hash=source_hash, mirror_hash=sha256(mirror.read_bytes()).hexdigest())
        self.marker.write_text(json.dumps(self.state))
        group = next(g for g in self.wiki.snapshot() if g["term"] == "秋")
        raw = next(row for row in group["ready"] if row.get("provenance") == "verified-local-course-text")
        self.assertEqual("failed", raw["status"])
        self.assertEqual("完整课件文本" * 2000, raw["text"])
        self.assertEqual("failed", json.loads(self.marker.read_text())["items"][relative]["status"])
        (self.archive / relative).write_bytes(b"modified original")
        self.assertEqual(2, len(next(g for g in self.wiki.snapshot() if g["term"] == "秋")["ready"]))
        (self.archive / relative).write_bytes(b"source")
        mirror.write_text(body.replace("local-text", "failed-model"))
        item["mirror_hash"] = sha256(mirror.read_bytes()).hexdigest()
        self.marker.write_text(json.dumps(self.state))
        self.assertEqual(2, len(next(g for g in self.wiki.snapshot() if g["term"] == "秋")["ready"]))

    def test_pending_transcript_cannot_enter_raw_input(self):
        sources, docs, issues, truncated = self.knowledge._catalog()
        source = dict(id="automatic-transcripts", name="自动字幕", root=str(self.archive))
        doc = dict(id="f" * 32, source_id="automatic-transcripts", title="字幕", source_name="自动字幕",
                   relative_path="秋/数据库/字幕.md", folder="数据库", status="pending", contract="classroom-notes-v1")
        group = next(g for g in self.wiki._snapshot((sources + [source], docs + [doc], issues, truncated)) if g["term"] == "秋")
        self.assertEqual(4, len(group["documents"]))
        self.assertEqual(2, len(group["ready"]))

    def test_short_model_references_map_back_to_real_ids_and_keep_full_sources(self):
        requests = []
        def request(model, system, content):
            data = json.loads(content)
            requests.append((model, data))
            self.assertEqual({"S001", "S002"}, {source["id"] for source in data["sources"]})
            self.assertEqual({source["text"] for source in self.group["ready"]},
                             {source["text"] for source in data["sources"]})
            if "draft" in data:
                self.assertEqual({"S001", "S002"}, set(data["draft"]["covered_documents"]))
            return self.valid(model, system, content)
        self.wiki.runner = request
        result = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, result["built"], result)
        self.assertEqual(["deepseek-chat", "qwen3.8-27b"], [row[0] for row in requests])
        self.assertEqual([row["id"] for row in requests[0][1]["sources"]],
                         [row["id"] for row in requests[1][1]["sources"]])
        real_ids = {source["id"] for source in self.group["ready"]}
        record = self.wiki._state()["courses"][self.group["id"]]
        self.assertEqual(real_ids, set(record["source_ids"]))
        self.assertNotIn("S001", json.dumps(record))
        for page in record["pages"]:
            self.assertLessEqual(set(page["source_ids"]), real_ids)
            body = (self.target / page["relative_path"]).read_text(encoding="utf-8")
            self.assertNotRegex(body, r"\[source:S\d+\]")
            self.assertTrue(set(re.findall(r"\[source:([^\]]+)\]", body)) <= real_ids)
        item = next(row for row in self.wiki.browse()["items"] if row["id"] == self.group["id"])
        concept = self.wiki.browse(page_id=item["topics"][0]["id"])
        self.assertEqual(real_ids, set(concept["source_ids"]))
        self.assertEqual(real_ids, set(self.wiki.browse(page_id=item["page_id"])["topics"][0]["source_ids"]))
        for identity in real_ids:
            self.assertTrue(self.knowledge.read(identity)["text"])
        self.assertEqual(1, self.wiki.refresh(only=self.group["id"])["cached"])
        self.assertEqual(2, len(requests))

    def test_unknown_reference_after_one_repair_never_publishes_or_repeats_same_day(self):
        requests = []
        def request(model, system, content):
            data = json.loads(content)
            requests.append((system, data))
            self.assertNotIn("draft", data, "未经验证的草稿不进入独立审校。")
            draft = json.loads(self.valid(model, system, content))
            draft["overview"] = "未知来源 [source:S999]"
            return json.dumps(draft, ensure_ascii=False)
        self.wiki.runner = request
        first = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, first["failed"])
        self.assertEqual(2, len(requests), "初稿和一次修复；不无限重试。")
        self.assertIn("修复", requests[1][0])
        self.assertTrue({"sources", "previous_response", "failure"} <= set(requests[1][1]))
        self.assertNotIn("missing_source_ids", requests[1][1], "未知引用不能成为受信任的覆盖诊断。")
        record = self.assert_unpublished()
        self.assertEqual("source_validation", record.get("error_category"))
        self.assertTrue(record.get("repair_attempted"))
        again = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, again["failed"])
        self.assertTrue(again["issues"])
        self.assertEqual(2, len(requests))

    def test_truncated_response_repairs_once_then_has_independent_short_reference_review(self):
        requests = []
        truncated = '{"title":"数据库","concepts":['
        def request(model, system, content):
            data = json.loads(content)
            requests.append((model, system, data))
            if len(requests) == 1:
                raise KnowledgeResponseError("模型响应截断。", content=truncated)
            if len(requests) == 2:
                self.assertIn("修复", system)
                self.assertEqual(truncated, data["previous_response"])
                self.assertNotIn("missing_source_ids", data, "无法解析的片段使用通用修复。")
                self.assertTrue({"sources", "previous_response", "failure"} <= set(data))
                self.assertEqual({"S001", "S002"}, {row["id"] for row in data["sources"]})
            else:
                self.assertEqual("qwen3.8-27b", model)
                self.assertIn("draft", data)
                self.assertEqual({"S001", "S002"}, set(data["draft"]["covered_documents"]))
            return self.valid(model, system, content)
        self.wiki.runner = request
        result = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, result["built"], result)
        self.assertEqual(3, len(requests))
        record = self.wiki._state()["courses"][self.group["id"]]
        self.assertEqual({row["id"] for row in self.group["ready"]}, set(record["source_ids"]))
        self.assertNotIn(truncated, json.dumps(record))
        self.assertEqual(1, self.wiki.refresh(only=self.group["id"])["cached"])
        self.assertEqual(3, len(requests))

    def test_failed_json_repair_is_bounded_and_not_sent_to_review(self):
        requests = []
        def request(model, system, content):
            requests.append((model, system, json.loads(content)))
            return '{"invalid":'
        self.wiki.runner = request
        result = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, result["failed"])
        self.assertEqual(2, len(requests))
        self.assertTrue(all(model == "deepseek-chat" for model, _, _ in requests))
        self.assert_unpublished()
        self.wiki.refresh(only=self.group["id"])
        self.assertEqual(2, len(requests))

    def test_api_failure_is_classified_safely_without_json_repair(self):
        requests = []
        def request(model, system, content):
            requests.append((model, system, json.loads(content)))
            raise KnowledgeAPIError("PRIVATE_MODEL_BODY", category="authentication")
        self.wiki.runner = request
        result = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, result["failed"])
        self.assertEqual(1, len(requests), "API 错误不触发结构修复请求。")
        record = self.assert_unpublished()
        self.assertEqual("authentication", record.get("error_category"))
        self.assertNotIn("PRIVATE_MODEL_BODY", json.dumps(record))
        self.assertNotIn("PRIVATE_MODEL_BODY", str(result))
        self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, len(requests))

    def test_network_retry_waits_until_due_without_spending_structural_repair(self):
        requests = []
        unavailable = True
        def request(model, system, content):
            requests.append((model, system, json.loads(content)))
            if unavailable:
                raise KnowledgeAPIError("PRIVATE_NETWORK_DETAIL", category="network")
            return self.valid(model, system, content)
        self.wiki.runner = request
        started_at = datetime.now(timezone.utc)
        result = self.wiki.refresh(only=self.group["id"])
        finished_at = datetime.now(timezone.utc)
        self.assertEqual(1, result["failed"])
        self.assertEqual(1, len(requests))
        record = self.assert_unpublished()
        self.assertEqual("network", record["error_category"])
        self.assertFalse(record.get("repair_attempted"))
        retry_at = datetime.fromisoformat(record["retry_at"])
        self.assertIsNotNone(retry_at.tzinfo)
        self.assertGreaterEqual(retry_at, started_at + timedelta(seconds=299))
        self.assertLessEqual(retry_at, finished_at + timedelta(seconds=301))
        self.assertNotIn("PRIVATE_NETWORK_DETAIL", str(result))
        waiting = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, waiting["failed"])
        self.assertTrue(waiting["issues"])
        self.assertEqual(1, len(requests))
        state = self.wiki._state()
        state["courses"][self.group["id"]]["retry_at"] = (
            datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        self.wiki._persist(state)
        unavailable = False
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["built"], done)
        self.assertEqual(3, len(requests), "到期后一次生成和独立审校。")
        self.assertNotIn("修复", requests[-1][1])

    def test_unknown_api_category_uses_safe_fallback(self):
        requests = []
        def request(model, system, content):
            requests.append(1)
            raise KnowledgeAPIError("PRIVATE_MODEL_DETAIL", category="PRIVATE_CATEGORY_DETAIL")
        self.wiki.runner = request
        result = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, result["failed"])
        self.assertEqual(1, len(requests))
        record = self.assert_unpublished()
        self.assertEqual("model_or_storage", record["error_category"])
        self.assertNotIn("PRIVATE_MODEL_DETAIL", json.dumps(record))
        self.assertNotIn("PRIVATE_CATEGORY_DETAIL", json.dumps(record))
        self.assertNotIn("PRIVATE_", str(result))
        self.assertFalse(record.get("repair_attempted"))

    def test_cross_day_future_retry_is_retained_until_due(self):
        from sjtu_learning_assistant.knowledge_wiki import BUILD_REVISION
        state = self.wiki._state()
        failed = dict(status="failed", fingerprint=self.group["fingerprint"],
                      build_revision=BUILD_REVISION, attempts=1,
                      attempt=(date.today() - timedelta(days=1)).isoformat(),
                      error_category="network", error="等待网络恢复。",
                      retry_at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat())
        state["courses"][self.group["id"]] = failed
        self.wiki._persist(state)
        before = self.wiki.marker.read_bytes()
        result = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, result["failed"])
        self.assertTrue(result["issues"])
        self.assertEqual([], self.calls, "跨日仍不能越过未来的绝对退避时间。")
        self.assertEqual(before, self.wiki.marker.read_bytes())
        state["courses"][self.group["id"]]["retry_at"] = (
            datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        self.wiki._persist(state)
        resumed = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, resumed["built"], resumed)
        self.assertEqual(2, len(self.calls))

    def assert_cancelled_failure_can_resume(self, kind):
        stopped = False
        requests = []
        originals = {path: path.read_bytes() for path in (self.target / "Courses").rglob("*.md")}
        def request(model, system, content):
            nonlocal stopped
            requests.append((model, system, json.loads(content)))
            stopped = True
            if kind == "truncated":
                raise KnowledgeResponseError("模型响应截断。", content='{"title":')
            if kind == "api":
                raise KnowledgeAPIError("PRIVATE_CANCELLED_NETWORK_DETAIL", category="network")
            return '{"invalid":'
        self.wiki.runner = request
        result = self.wiki.refresh(only=self.group["id"], cancelled=lambda: stopped)
        self.assertEqual("paused", result["status"])
        self.assertEqual(0, result["failed"], "取消不能登记为来源或API失败。")
        self.assertEqual(0, result["built"])
        self.assertEqual(1, len(requests), "取消后不启动结构修复或独立审校。")
        record = self.wiki._state()["courses"][self.group["id"]]
        self.assertEqual("pending", record["status"])
        self.assertNotIn("error_category", record)
        self.assertNotIn("retry_at", record)
        self.assertNotIn("error", record)
        self.assertFalse(record.get("pages"))
        self.assertEqual(originals, {path: path.read_bytes() for path in originals})
        stopped = False
        self.wiki.runner = self.valid
        resumed = self.wiki.refresh(only=self.group["id"], cancelled=lambda: stopped)
        self.assertEqual(1, resumed["built"], resumed)
        self.assertEqual(0, resumed["failed"])
        self.assertEqual(2, len(self.calls), "同日恢复仍可生成并独立审校。")

    def test_invalid_response_returned_during_cancellation_stays_resumable(self):
        self.assert_cancelled_failure_can_resume("invalid")

    def test_truncated_response_returned_during_cancellation_stays_resumable(self):
        self.assert_cancelled_failure_can_resume("truncated")

    def test_api_failure_returned_during_cancellation_stays_resumable(self):
        self.assert_cancelled_failure_can_resume("api")

    def test_repair_receives_exact_missing_sources_for_36_document_coverage(self):
        for number in range(3, 37):
            self.add(f"秋/数据库/课件/扩充{number:02d}.pdf",
                     f"# 来源{number}\n\n该份课程资料的独立学习内容。")
        self.group = next(group for group in self.wiki.snapshot() if group["term"] == "秋")
        self.assertEqual(36, len(self.group["ready"]))
        requests = []
        def draft(data, represented_count):
            ids = [source["id"] for source in data["sources"]]
            concepts = []
            for offset in range(0, represented_count, 6):
                cited = ids[offset:min(offset + 6, represented_count)]
                concepts.append(dict(name=f"主题{offset // 6 + 1}", aliases=[],
                                     markdown="这些课程资料解释相关学习内容。 " + " ".join(
                                         f"[source:{identity}]" for identity in cited),
                                     source_ids=cited))
            return json.dumps(dict(title="课程知识地图", overview=f"课程主线 [source:{ids[0]}]",
                                   covered_documents=ids, concepts=concepts, relations=[]),
                              ensure_ascii=False)
        def request(model, system, content):
            data = json.loads(content)
            requests.append((model, system, data))
            self.assertEqual(6, len(data["sources"]))
            if "draft" in data:
                self.assertEqual("qwen3.8-27b", model)
                return json.dumps(dict(approved=True,
                                       covered_documents=[row["id"] for row in data["sources"]],
                                       issues=[]))
            if "previous_response" not in data:
                return draft(data, 4)
            self.assertIn("修复", system)
            self.assertEqual(["S005", "S006"], data.get("missing_source_ids"))
            self.assertEqual(["S005", "S006"],
                             data["validation_feedback"]["missing_concept_source_ids"])
            self.assertIn("逐份", data["failure"])
            self.assertIn("概念", data["failure"])
            self.assertEqual(requests[-2][2]["sources"], data["sources"],
                             "修复保留当前批全部来源原文，不截断或重排。")
            return draft(data, 6)
        self.wiki.runner = request
        fingerprint = self.group["fingerprint"]
        result = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, result["built"], result)
        self.assertEqual(18, len(requests), "每批初稿、一次精确补全和独立审校。")
        self.assertEqual(36, result["covered_sources"])
        record = self.wiki._state()["courses"][self.group["id"]]
        self.assertEqual(fingerprint, record["fingerprint"])
        self.assertEqual({source["id"] for source in self.group["ready"]}, set(record["source_ids"]))
        self.assertEqual(1, self.wiki.refresh(only=self.group["id"])["cached"])
        self.assertEqual(18, len(requests))

    def test_private_draft_diagnoses_36_declared_but_only_24_cited_sources(self):
        """保留真实旧响应诊断，不让公有refresh再次整课请求。"""
        for number in range(3, 37):
            self.add(f"秋/数据库/课件/旧输入{number:02d}.pdf", f"# 来源{number}\n内容。")
        group = next(group for group in self.wiki.snapshot() if group["term"] == "秋")
        data, references = self.wiki._model_sources(group)
        requests = []
        def request(model, system, content):
            value = json.loads(content)
            requests.append(value)
            ids = [source["id"] for source in value["sources"]]
            if len(requests) == 2:
                self.assertEqual(ids[24:], value["missing_source_ids"])
                feedback = value["validation_feedback"]
                self.assertEqual(36, feedback["actual"]["covered_documents_count"])
                self.assertEqual(24, feedback["actual"]["concept_cited_source_count"])
                self.assertEqual(17, feedback["actual"]["concept_count"])
                represented = ids
            else:
                represented = ids[:24]
            concepts = [dict(name=f"主题{i}", aliases=[],
                             markdown=f"学习内容 [source:{identity}]", source_ids=[identity])
                        for i, identity in enumerate(represented[:16])]
            remaining = represented[16:]
            concepts.append(dict(name="综合主题", aliases=[],
                                 markdown="学习内容 " + " ".join(f"[source:{identity}]" for identity in remaining),
                                 source_ids=remaining))
            return json.dumps(dict(title="知识地图", overview=f"主线 [source:{ids[0]}]",
                                   covered_documents=ids, concepts=concepts, relations=[]), ensure_ascii=False)
        state = self.wiki._state()
        record = state["courses"].setdefault(group["id"], dict(status="pending"))
        self.wiki.runner = request
        result = self.wiki._draft(data, references, record, state, lambda: False)
        self.assertEqual(2, len(requests))
        self.assertEqual(set(references), {identity for concept in result["concepts"]
                                         for identity in concept["source_ids"]})

    def test_cancellation_after_repair_does_not_publish_or_start_review(self):
        stopped = False
        requests = []
        def request(model, system, content):
            nonlocal stopped
            requests.append((model, system, json.loads(content)))
            if len(requests) == 1:
                raise KnowledgeResponseError("模型响应截断。", content='{"title":')
            stopped = True
            return self.valid(model, system, content)
        self.wiki.runner = request
        result = self.wiki.refresh(only=self.group["id"], cancelled=lambda: stopped)
        self.assertEqual("paused", result["status"])
        self.assertEqual(2, len(requests))
        record = self.wiki._state()["courses"][self.group["id"]]
        self.assertNotEqual("completed", record["status"])
        self.assertFalse(record.get("pages"))
        self.assertFalse(list((self.target / "Wiki").rglob("index.md")))


if __name__ == "__main__":
    unittest.main()
