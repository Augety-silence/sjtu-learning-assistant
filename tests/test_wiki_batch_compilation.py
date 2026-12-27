"""大课程分批编译、审校缓存与当前进度；仅隔离合成响应。"""
import json
import unittest
import threading
from unittest.mock import patch
from datetime import date, datetime, timedelta, timezone
import test_knowledge_wiki as fixtures
from sjtu_learning_assistant.knowledge_compiler import KnowledgeAPIError

class WikiBatchCompilationTests(unittest.TestCase):
    setUp = fixtures.KnowledgeWikiTests.setUp
    tearDown = fixtures.KnowledgeWikiTests.tearDown
    add = fixtures.KnowledgeWikiTests.add
    runner = fixtures.KnowledgeWikiTests.runner

    def expand(self, count=36):
        for n in range(3, count + 1):
            self.add(f"秋/数据库/课件/分批{n:02d}.pdf", f"# 资料{n}\n独立学习内容{n}。")
        self.group = next(g for g in self.wiki.snapshot() if g["term"] == "秋")
        self.assertEqual(count, len(self.group["ready"]))

    def response(self, model, system, content):
        data = json.loads(content)
        self.calls.append((model, data))
        ids = [s["id"] for s in data["sources"]]
        self.assertLessEqual(len(ids), 6, "不得再次整课请求。")
        if "draft" in data:
            return json.dumps(dict(approved=True, covered_documents=ids, issues=[]))
        concepts = [dict(name=f"主题{i}", aliases=[], markdown=f"独立内容 [source:{sid}]",
                         source_ids=[sid]) for i, sid in enumerate(ids, 1)]
        return json.dumps(dict(title="知识地图", overview=f"主线 [source:{ids[0]}]",
                               covered_documents=ids, concepts=concepts, relations=[]), ensure_ascii=False)

    def test_paid_candidate_can_resume_before_new_long_queue(self):
        self.expand(12)
        batches = self.wiki._plan_batches(self.group, {})
        data, refs = self.wiki._model_sources(self.wiki._batch_group(self.group, batches[1]))
        draft = json.loads(self.response("model", "", json.dumps(data)))
        self.wiki._save_review_candidate(self.group, batches[1], draft)
        batches[1].update(status="failed", attempts=5, error_category="timeout",
                          retry_at=(datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat())
        initial = self.wiki._state()
        initial["courses"][self.group["id"]] = dict(batches=batches)
        self.wiki._persist(initial)
        self.calls.clear()
        self.wiki.runner = self.response
        self.wiki.batches_per_cycle = 1
        self.wiki.refresh(only=self.group["id"])
        after = self.wiki._state()["courses"][self.group["id"]]
        self.assertEqual(["pending", "completed"], [b["status"] for b in after["batches"]])
        self.assertEqual(1, len(self.calls))
        self.assertIn("draft", self.calls[0][1])

    def test_reapproved_edition_preserves_original_and_checks_digest(self):
        import copy
        from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledgeError
        self.expand(8)
        self.wiki.runner = self.response
        self.wiki.refresh(only=self.group["id"])
        old = self.wiki._state()["courses"][self.group["id"]]["batches"][0]
        draft, review = self.wiki._verified_batch(self.group, old)
        new = copy.deepcopy(old)
        new["status"] = "pending"
        revised = {**draft, "title": "再次审校的知识地图"}
        self.wiki._cache_batch(self.group, new, revised, review)
        self.assertNotEqual(old["evidence_path"], new["evidence_path"])
        self.assertEqual(draft, self.wiki._verified_batch(self.group, old)[0])
        self.assertEqual(revised, self.wiki._verified_batch(self.group, new)[0])
        new["edition"] = "../escape"
        with self.assertRaises(CompiledKnowledgeError):
            self.wiki._verified_batch(self.group, new)

    def manual_candidate(self):
        from hashlib import sha256
        batch = self.wiki._plan_batches(self.group, {})[0]
        data, refs = self.wiki._model_sources(self.wiki._batch_group(self.group, batch))
        draft = json.loads(self.response("deepseek-chat", "", json.dumps(data)))
        batch.update(manual_review_budget=1, manual_review_attempted=False,
                     manual_review_input_sha256=sha256(json.dumps({**data, "draft": draft}, ensure_ascii=False).encode()).hexdigest())
        self.calls.clear()
        return batch, data, refs, draft

    def test_manual_review_checkpoint_precedes_request_and_network_does_not_restore_budget(self):
        from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledgeError
        batch, data, refs, draft = self.manual_candidate()
        checkpoints = []
        def request(*args):
            self.assertTrue(checkpoints[-1]["manual_review_attempted"])
            self.calls.append(args)
            raise KnowledgeAPIError("network failed", category="network")
        self.wiki.runner = request
        import copy
        checkpoint = lambda b: checkpoints.append(copy.deepcopy(b))
        with self.assertRaises(KnowledgeAPIError):
            self.wiki._review_with_semantic_repair(self.group, batch, draft, data, refs, lambda: False, checkpoint)
        with self.assertRaises(CompiledKnowledgeError):
            self.wiki._review_with_semantic_repair(self.group, batch, draft, data, refs, lambda: False, checkpoint)
        self.assertEqual(1, len(self.calls))

    def test_manual_review_returned_artifact_recovers_without_second_model_request(self):
        batch, data, refs, draft = self.manual_candidate()
        self.wiki.runner = self.response
        first = self.wiki._review_with_semantic_repair(self.group, batch, draft, data, refs, lambda: False, lambda b: None)
        second = self.wiki._review_with_semantic_repair(self.group, batch, draft, data, refs, lambda: False, lambda b: None)
        self.assertEqual(first, second)
        self.assertEqual(1, len(self.calls))
        self.assertEqual("approved", batch["manual_review_status"])

    def test_manual_raw_response_recovers_after_crash_before_completion_checkpoint(self):
        import copy
        batch, data, refs, draft = self.manual_candidate()
        self.wiki.runner = self.response
        snapshots = []
        checkpoint = lambda b: snapshots.append(copy.deepcopy(b))
        save = self.wiki._save_manual_review_response
        def crash(group, batch, raw):
            save(group, batch, raw)
            raise RuntimeError("crash after atomic response")
        self.wiki._save_manual_review_response = crash
        with self.assertRaises(RuntimeError):
            self.wiki._review_with_semantic_repair(self.group, batch, draft, data, refs, lambda: False, checkpoint)
        recovered = snapshots[-1]
        self.assertTrue(recovered["manual_review_attempted"])
        self.assertNotIn("manual_review_result_path", recovered)
        self.assertNotIn("manual_review_response_sha256", recovered)
        self.wiki._save_manual_review_response = save
        answer = self.wiki._review_with_semantic_repair(self.group, recovered, draft, data, refs, lambda: False, checkpoint)
        self.assertTrue(answer[1]["approved"])
        self.assertEqual(1, len(self.calls))

    def test_manual_changed_raw_response_blocks_resume_without_request(self):
        from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledgeError
        batch, data, refs, draft = self.manual_candidate()
        self.wiki.runner = self.response
        self.wiki._review_with_semantic_repair(self.group, batch, draft, data, refs, lambda: False, lambda b: None)
        path = self.target / batch["manual_review_response_path"]
        path.write_text("人工改动审校原响应")
        with self.assertRaises(CompiledKnowledgeError):
            self.wiki._review_with_semantic_repair(self.group, batch, draft, data, refs, lambda: False, lambda b: None)
        self.assertEqual(1, len(self.calls))

    def test_manual_review_changed_payload_has_no_request(self):
        from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledgeError
        batch, data, refs, draft = self.manual_candidate()
        draft["overview"] += "发生变更"
        self.wiki.runner = self.response
        with self.assertRaises(CompiledKnowledgeError):
            self.wiki._review_with_semantic_repair(self.group, batch, draft, data, refs, lambda: False, lambda b: None)
        self.assertFalse(self.calls)

    def test_fresh_raw_batches_use_actual_json_budget_and_keep_history(self):
        import copy
        group = copy.deepcopy(self.group)
        row = group["ready"][0]
        group["ready"] = [{**row, "id": f"{n:032x}", "text": "原" * 30000, "sha256": f"{n:064x}",
                           "input_mode": "raw-unreviewed"} for n in range(1, 7)]
        batches = self.wiki._plan_batches(group, {})
        self.assertEqual([2, 2, 2], [len(batch["source_ids"]) for batch in batches])
        for batch in batches:
            data, _ = self.wiki._model_sources(self.wiki._batch_group(group, batch))
            self.assertLessEqual(len(json.dumps(data, ensure_ascii=False)), 80000)
        historical = {"source_ids": [item["id"] for item in group["ready"]], "status": "completed"}
        historical["cache_key"] = self.wiki._batch_key(group, historical["source_ids"])
        historical["manual_review_attempted"] = True
        self.assertEqual([historical], self.wiki._plan_batches(group, {"batches": [historical]}))

    def test_growing_sources_split_only_the_invalidated_batch(self):
        self.expand(12)
        self.wiki.runner = self.response
        self.wiki.refresh(only=self.group["id"])
        before = self.wiki._state()["courses"][self.group["id"]]["batches"]
        paths = self.wiki._source_paths()
        for identity in before[0]["source_ids"]:
            paths[identity].write_text('内容"原文"' * 600, encoding="utf-8")
        self.calls.clear()
        with patch("sjtu_learning_assistant.knowledge_wiki.MAX_FRESH_SOURCE_INPUT_CHARS", 11000), \
             patch("sjtu_learning_assistant.knowledge_wiki.MAX_INPUT_CHARS", 16000):
            result = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(12, result["covered_sources"], result)
        batches = self.wiki._state()["courses"][self.group["id"]]["batches"]
        self.assertEqual(before[1], batches[-1])
        self.assertEqual(before[0]["source_ids"], [sid for b in batches[:-1] for sid in b["source_ids"]])
        requests = [data for _, data in self.calls if "draft" not in data]
        self.assertEqual([2, 2, 2], [len(data["sources"]) for data in requests])
        self.assertTrue(all(len(json.dumps(data, ensure_ascii=False)) <= 11000 for data in requests))

    def test_plan_overflow_preserves_reviewed_manifest_for_later_resume(self):
        self.expand(12)
        self.wiki.runner = self.response
        self.wiki.refresh(only=self.group["id"])
        before = self.wiki.marker.read_bytes()
        self.add("秋/数据库/课件/新增.pdf", "新资料")
        self.calls.clear()
        with patch("sjtu_learning_assistant.knowledge_wiki.MAX_BATCHES", 2):
            recovery = self.wiki.recover_publications(only=self.group["id"])
            self.assertEqual(0, recovery["recovered"])
            self.assertIn("超过可审校批次数", recovery["issues"][0])
            result = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, result["failed"])
        self.assertEqual(12, result["covered_sources"])
        self.assertEqual(1, result["partial_courses"])
        self.assertEqual(2, result["pending_sources"])  # 已有未完成原文和新增课件
        self.assertFalse(self.calls)
        self.assertEqual(before, self.wiki.marker.read_bytes())
        self.assertEqual(13, self.wiki.refresh(only=self.group["id"])["covered_sources"])
        self.assertEqual([1, 1], [len(data["sources"]) for _, data in self.calls])

    def test_recovered_batch_count_matches_new_plan(self):
        self.expand(12)
        self.wiki.runner = self.response
        self.wiki.refresh(only=self.group["id"])
        self.add("秋/数据库/课件/新增.pdf", "新资料")
        self.calls.clear()
        self.assertEqual(12, self.wiki.recover_publications(only=self.group["id"])["covered_sources"])
        record = self.wiki._state()["courses"][self.group["id"]]
        self.assertEqual(3, record["batch_count"])
        self.assertEqual(3, len(record["batches"]))
        self.assertFalse(self.calls)

    def test_previous_input_overflow_can_be_replanned_without_resetting_other_failures(self):
        self.expand(12)
        batches = self.wiki._plan_batches(self.group, {})
        batches[0].update(status="failed", error="Wiki 单批输入超过范围，完整来源未截断。")
        batches[1].update(status="failed", error="Wiki 模型连接失败，等待自动重试。",
                          retry_at="2099-01-01T00:00:00+00:00", attempts=2)
        with patch("sjtu_learning_assistant.knowledge_wiki.MAX_FRESH_SOURCE_INPUT_CHARS", 500):
            plan = self.wiki._plan_batches(self.group, {"batches": batches})
        self.assertGreater(len(plan), 2)
        self.assertEqual(batches[1], plan[-1])
        self.assertTrue(all(batch["status"] == "pending" for batch in plan[:-1]))
        self.assertEqual(batches[0]["source_ids"], [sid for b in plan[:-1] for sid in b["source_ids"]])

    def test_refresh_without_progress_only_collects_final_stats(self):
        self.expand(12)
        self.wiki.runner = self.response
        with patch.object(self.wiki, "_batch_stats", wraps=self.wiki._batch_stats) as stats:
            result = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(12, result["reviewed_sources"])
        self.assertEqual(1, stats.call_count)

    def scaled_approved_record(self, name_extra=""):
        self.expand(44)
        ordered = sorted(self.group["ready"], key=lambda row: row["id"])
        sizes = [6, 6, 6, 6, 6, 6, 2, 3, 3]
        concept_counts = [14, 11, 8, 12, 16, 9, 20, 15]
        relation_counts = [9, 9, 7, 6, 12, 7, 18, 9]
        batches, offset, serial = [], 0, 0
        for number, count in enumerate(sizes):
            members = [row["id"] for row in ordered[offset:offset + count]]
            offset += count
            batch = dict(source_ids=members, cache_key=self.wiki._batch_key(self.group, members), status="failed")
            if number < 8:
                concepts = []
                for index in range(concept_counts[number]):
                    serial += 1
                    sid = members[index % len(members)]
                    concepts.append(dict(name=f"宏观专题{serial:03d}经济增长" + name_extra, aliases=[],
                                         markdown=f"来源中的条件与范围 [source:{sid}]", source_ids=[sid]))
                relations = [dict(from_=concepts[index % len(concepts)]["name"],
                                  to=concepts[(index + 1) % len(concepts)]["name"],
                                  reason="课程资料说明模型成立的条件与适用范围。" * 3 + f" [source:{members[index % len(members)]}]")
                             for index in range(relation_counts[number])]
                relations = [{"from": row.pop("from_"), **row} for row in relations]
                draft = dict(title="课程知识地图", overview="资料记录研究问题的前提与条件。" * 20 + f" [source:{members[0]}]",
                             covered_documents=members, concepts=concepts, relations=relations)
                review = dict(approved=True, covered_documents=members, issues=[])
                self.wiki._cache_batch(self.group, batch, draft, review)
            batches.append(batch)
        return dict(fingerprint=self.group["fingerprint"], status="failed", build_status="failed",
                    batch_count=9, batches=batches)

    def test_105_concepts_77_relations_publish_41_sources_from_cache_and_read_entire_index(self):
        from urllib.parse import unquote
        import re
        record = self.scaled_approved_record()
        self.wiki.runner = lambda *args: self.fail("扩大发布只能读取已批准缓存")
        for number in (3, 6, 7):
            record["batches"][number]["status"] = "pending"
        self.assertTrue(self.wiki._publish_approved_subsets(self.group, record, True))
        self.assertEqual(30, len(record["source_ids"]))
        old_pages = {p["relative_path"]: (self.target / p["relative_path"]).read_bytes() for p in record["pages"]}
        for number in (3, 6, 7):
            record["batches"][number]["status"] = "completed"
        keys = [batch["cache_key"] for batch in record["batches"]]
        self.assertTrue(self.wiki._publish_approved_subsets(self.group, record, True))
        self.assertEqual(41, len(record["source_ids"]))
        self.assertEqual(106, len(record["pages"]))
        self.assertEqual(keys, [batch["cache_key"] for batch in record["batches"]])
        index = self.target / record["pages"][0]["relative_path"]
        body = index.read_text()
        self.assertGreater(len(body.encode()), 60000)
        self.assertLessEqual(len(body.encode()), 180000)
        self.assertLessEqual(len(body), 60000)
        self.assertEqual(77, len(re.findall(r"^-.+ → ", body, re.M)))
        self.assertTrue(all((index.parent / unquote(link)).is_file() for link in re.findall(r"\]\(([^)]+)\)", body)))
        self.assertEqual(old_pages, {name: (self.target / name).read_bytes() for name in old_pages})
        state = self.wiki._state()
        state["courses"][self.group["id"]] = record
        self.wiki._persist(state)
        self.assertEqual(41, self.wiki._publication_counts([self.group], state, True)["covered_sources"])
        offset, parts = 0, []
        while True:
            page = self.wiki.browse(page_id=record["pages"][0]["id"], offset=offset, max_chars=12000)
            self.assertLessEqual(len(page["text"]), 12000)
            parts.append(page["text"])
            if page["next_offset"] is None:
                break
            offset = page["next_offset"]
            self.assertLessEqual(offset, 60000)
        self.assertEqual(body, "".join(parts))

    def test_large_aggregate_paginates_beyond_legacy_offset_without_truncation(self):
        from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledgeError
        record = self.scaled_approved_record("经济增长与一般均衡模型的条件范围" * 2)
        self.wiki.runner = lambda *args: self.fail("聚合容量检查不能调用模型")
        self.assertTrue(self.wiki._publish_approved_subsets(self.group, record, True))
        state = self.wiki._state()
        state["courses"][self.group["id"]] = record
        self.wiki._persist(state)
        index = record["pages"][0]
        body = (self.target / index["relative_path"]).read_text()
        self.assertGreater(len(body), 60000)
        offset, text = 0, ""
        while offset is not None:
            page = self.wiki.browse(page_id=index["id"], offset=offset, max_chars=4000)
            self.assertLessEqual(len(page["text"]), 4000)
            text += page["text"]
            offset = page["next_offset"]
        self.assertEqual(body, text)
        self.assertEqual(41, self.wiki._batch_stats(self.group, record)["reviewed_sources"])

    def test_36_sources_merge_more_than_20_concepts(self):
        self.expand()
        progress = []
        self.wiki.runner = self.response
        result = self.wiki.refresh(only=self.group["id"], on_progress=progress.append)
        self.assertEqual(1, result["built"], result)
        self.assertEqual(36, result["covered_sources"])
        self.assertEqual(12, len(self.calls))
        record = self.wiki._state()["courses"][self.group["id"]]
        self.assertEqual(6, len(record["batches"]))
        self.assertEqual(37, len(self.wiki._verified_pages(record)))
        self.assertEqual(36, len({p["title"] for p in record["pages"][1:]}))
        self.assertEqual({s["id"] for s in self.group["ready"]}, set(record["source_ids"]))
        self.assertTrue(any(p["completed_batches"] == 1 and p["covered_sources"] == 0 for p in progress))
        self.assertEqual(36, progress[-1]["reviewed_sources"])
        self.assertEqual(6, progress[-1]["completed_batches"])
        self.assertEqual(1, self.wiki.refresh(only=self.group["id"])["cached"])
        self.assertEqual(12, len(self.calls))

    def paused(self):
        stopped = False
        def request(model, system, content):
            nonlocal stopped
            answer = self.response(model, system, content)
            if model == "qwen3.8-27b":
                stopped = True
            return answer
        self.wiki.runner = request
        return self.wiki.refresh(only=self.group["id"], cancelled=lambda: stopped)

    def test_pause_keeps_reviewed_batch_and_resume_only_requests_remaining(self):
        self.expand(12)
        result = self.paused()
        self.assertEqual("paused", result["status"])
        self.assertEqual(0, result["covered_sources"])
        self.assertEqual(2, len(self.calls))
        record = self.wiki._state()["courses"][self.group["id"]]
        self.assertEqual("completed", record["batches"][0]["status"])
        self.assertFalse(record.get("pages"))
        self.wiki.runner = self.response
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["built"], done)
        self.assertEqual(4, len(self.calls))

    def test_added_source_retains_historical_members_and_only_requests_new_source(self):
        self.expand(12)
        self.wiki.runner = self.response
        self.wiki.refresh(only=self.group["id"])
        before = self.wiki._state()["courses"][self.group["id"]]["batches"]
        self.add("秋/数据库/课件/中间新增.pdf", "# 新增来源\n独立来源。")
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["built"], done)
        self.assertEqual(6, len(self.calls))
        after = self.wiki._state()["courses"][self.group["id"]]["batches"]
        self.assertEqual([b["cache_key"] for b in before], [b["cache_key"] for b in after[:2]])
        self.assertEqual([1, 1], [len(d["sources"]) for _, d in self.calls[-2:]])
        self.assertEqual(13, done["covered_sources"])

    def test_source_edit_only_rebuilds_affected_batch(self):
        self.expand(12)
        self.wiki.runner = self.response
        self.wiki.refresh(only=self.group["id"])
        before = self.wiki._state()["courses"][self.group["id"]]["batches"]
        identity = before[0]["source_ids"][0]
        self.wiki._source_paths()[identity].write_text("# 改动定义\n新资料内容。", encoding="utf-8")
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["built"], done)
        self.assertEqual(6, len(self.calls))
        after = self.wiki._state()["courses"][self.group["id"]]["batches"]
        self.assertNotEqual(before[0]["cache_key"], after[0]["cache_key"])
        self.assertEqual(before[1]["cache_key"], after[1]["cache_key"])

    def test_network_failure_keeps_reviewed_batch_and_resumes_after_cooldown(self):
        self.expand(12)
        def request(model, system, content):
            if len(self.calls) == 2:
                self.calls.append((model, json.loads(content)))
                raise KnowledgeAPIError("PRIVATE_NETWORK", category="network")
            return self.response(model, system, content)
        self.wiki.runner = request
        failed = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, failed["failed"])
        self.assertEqual(6, failed["reviewed_sources"])
        self.assertEqual(6, failed["covered_sources"])
        self.wiki.refresh(only=self.group["id"])
        self.assertEqual(3, len(self.calls))
        state = self.wiki._state()
        record = state["courses"][self.group["id"]]
        expired = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        record["retry_at"] = expired
        record["batches"][1]["retry_at"] = expired
        self.wiki._persist(state)
        self.wiki.runner = self.response
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["built"], done)
        self.assertEqual(5, len(self.calls))

    def test_manual_cached_markdown_edit_blocks_resume_without_calls(self):
        self.expand(12)
        self.paused()
        batch = self.wiki._state()["courses"][self.group["id"]]["batches"][0]
        page = self.target / batch["pages"][0]["relative_path"]
        page.write_text("# 我的人工批次笔记", encoding="utf-8")
        self.wiki.runner = self.response
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["failed"], done)
        self.assertEqual(0, done["covered_sources"])
        self.assertEqual(2, len(self.calls))
        self.assertEqual("# 我的人工批次笔记", page.read_text())

    def test_rejected_review_never_publishes_or_counts_reviewed(self):
        self.expand(12)
        def request(model, system, content):
            answer = self.response(model, system, content)
            if model == "qwen3.8-27b":
                data = json.loads(answer)
                data.update(approved=False, issues=["资料理解不一致"])
                return json.dumps(data)
            return answer
        self.wiki.runner = request
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["failed"], done)
        self.assertEqual(0, done["reviewed_sources"])
        self.assertEqual(0, done["covered_sources"])
        self.assertFalse(self.wiki._state()["courses"][self.group["id"]].get("pages"))


    def test_two_batch_workers_repair_independently_and_only_main_thread_persists(self):
        self.expand(12)
        self.wiki.batch_workers = 2
        barrier = threading.Barrier(2)
        persist = self.wiki._persist
        main_thread = threading.current_thread()
        saves = []
        def save(state):
            self.assertIs(main_thread, threading.current_thread())
            saves.append(len(state["courses"][self.group["id"]].get("batches", [])))
            persist(state)
        self.wiki._persist = save
        def request(model, system, content):
            data = json.loads(content)
            answer = json.loads(self.response(model, system, content))
            if model == "deepseek-chat" and "previous_response" not in data:
                barrier.wait(timeout=3)
                answer["concepts"].pop()
            if "previous_response" in data:
                self.assertEqual(["S006"], data["missing_source_ids"])
            return json.dumps(answer)
        self.wiki.runner = request
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["built"], done)
        self.assertEqual(6, len(self.calls))
        self.assertTrue(saves)
        record = self.wiki._state()["courses"][self.group["id"]]
        self.assertEqual(["completed", "completed"], [b["status"] for b in record["batches"]])
        self.assertTrue(all(b.get("repair_status") == "completed" for b in record["batches"]))

    def test_one_failed_batch_retains_other_reviewed_batch_for_later_resume(self):
        self.expand(12)
        self.wiki.batch_workers = 2
        ordered = sorted(self.group["ready"], key=lambda s: s["id"])
        failing_title = ordered[0]["title"]
        def request(model, system, content):
            data = json.loads(content)
            answer = json.loads(self.response(model, system, content))
            if model == "qwen3.8-27b" and data["sources"][0]["title"] == failing_title:
                raise KnowledgeAPIError("PRIVATE_REVIEW_AUTH", category="authentication")
            return json.dumps(answer)
        self.wiki.runner = request
        failed = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, failed["failed"])
        self.assertEqual(6, failed["reviewed_sources"])
        self.assertEqual(6, failed["covered_sources"])
        self.assertEqual(4, len(self.calls))
        state = self.wiki._state()
        record = state["courses"][self.group["id"]]
        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()
        record["attempt"] = yesterday
        for batch in record["batches"]:
            batch["attempt"] = yesterday
        self.wiki._persist(state)
        self.wiki.runner = self.response
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["built"], done)
        self.assertEqual(5, len(self.calls), "恢复只重做独立审校，不重复结构生成。")


    def test_legacy_published_course_does_not_count_new_source_as_reviewed(self):
        self.wiki.runner = self.response
        self.wiki.refresh(only=self.group["id"])
        self.add("秋/数据库/课件/新增.pdf", "# 新资料\n独立内容。")
        progress = []
        done = self.wiki.refresh(only=self.group["id"], on_progress=progress.append)
        self.assertEqual(1, done["built"], done)
        self.assertEqual(0, progress[0]["reviewed_sources"])
        self.assertEqual(0, progress[0]["covered_sources"])
        self.assertEqual(3, progress[-1]["reviewed_sources"])
        self.assertEqual(3, progress[-1]["covered_sources"])


    def test_validation_change_retries_failed_batch_without_invalidating_reviewed_cache(self):
        from sjtu_learning_assistant.knowledge_wiki import BUILD_REVISION
        self.expand(12)
        def response(model, system, content):
            answer = json.loads(self.response(model, system, content))
            if model == "deepseek-chat":
                answer["concepts"][0]["markdown"] += " 参数 <0 时，另一项 >0。"
            return json.dumps(answer)
        self.wiki.runner = response
        self.wiki.refresh(only=self.group["id"])
        state = self.wiki._state()
        record = state["courses"][self.group["id"]]
        keys = [b["cache_key"] for b in record["batches"]]
        record.update(status="failed", build_revision=BUILD_REVISION,
                      validation_revision="old-angle-validator", error_category="source_validation",
                      error="旧数学格式校验失败。")
        record.pop("pages")
        batch = record["batches"][0]
        batch.update(status="failed", validation_revision="old-angle-validator",
                     error_category="source_validation", error="旧数学格式校验失败。",
                     repair_attempted=True, repair_status="completed")
        for key in ("pages", "evidence_path", "evidence_sha256"):
            batch.pop(key, None)
        self.wiki._persist(state)
        self.calls.clear()
        self.wiki.runner = response
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["built"], done)
        self.assertEqual(1, len(self.calls), "只对失败批候选重验与独立审校。")
        current = self.wiki._state()["courses"][self.group["id"]]
        self.assertEqual(keys, [b["cache_key"] for b in current["batches"]])
        self.assertEqual(12, done["covered_sources"])


    def test_repair_derives_only_redundant_known_source_indexes_from_unchanged_body(self):
        self.expand(12)
        def response(model, system, content):
            data = json.loads(content)
            answer = json.loads(self.response(model, system, content))
            answer["concepts"][0]["source_ids"].append("S002")
            if "previous_response" not in data:
                answer["concepts"][0]["aliases"] = ["数学<标签>"]
            return json.dumps(answer)
        # Review checks exact body-derived indexes; no source statement is deleted or invented.
        def checked(model, system, content):
            data = json.loads(content)
            if model == "qwen3.8-27b":
                self.calls.append((model, data))
                for index, concept in enumerate(data["draft"]["concepts"], 1):
                    self.assertEqual([f"S{index:03d}"], concept["source_ids"])
                    self.assertEqual(f"独立内容 [source:S{index:03d}]", concept["markdown"])
                return json.dumps(dict(approved=True,
                                       covered_documents=[s["id"] for s in data["sources"]], issues=[]))
            return response(model, system, content)
        self.wiki.runner = checked
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["built"], done)
        self.assertEqual(12, done["covered_sources"])
        self.assertEqual(6, len(self.calls))
        record = self.wiki._state()["courses"][self.group["id"]]
        for batch in record["batches"]:
            self.assertTrue(batch["normalized_index_from_body"])
            evidence = json.loads((self.target / batch["evidence_path"]).read_text())
            self.assertEqual({"normalized_index_from_body": True, "concept_count": 1},
                             evidence["normalization"])

    def test_unknown_or_uncovered_source_indexes_cannot_be_canonicalized_as_valid(self):
        self.expand(12)
        for kind in ("unknown", "uncovered"):
            with self.subTest(kind=kind):
                def response(model, system, content):
                    data = json.loads(content)
                    self.assertNotEqual("qwen3.8-27b", model)
                    answer = json.loads(self.response(model, system, content))
                    if kind == "unknown":
                        answer["concepts"][0]["source_ids"].append("S999")
                    else:
                        answer["concepts"].pop()
                        answer["concepts"][0]["source_ids"].append("S006")
                    return json.dumps(answer)
                self.wiki.runner = response
                done = self.wiki.refresh(only=self.group["id"])
                self.assertEqual(1, done["failed"], done)
                self.assertEqual(0, done["covered_sources"])
                state = self.wiki._state()
                state["courses"].pop(self.group["id"])
                self.wiki._persist(state)


    def install_semantic_runner(self, *, mode="success", partial=False, cancel_response=False):
        ordered = sorted(self.group["ready"], key=lambda item: item["id"])
        failing_title = ordered[0]["title"]
        self.semantic_count = 0
        self.semantic_failed_once = False
        self.semantic_stop = False
        self.semantic_payloads = []
        def request(model, system, content):
            data = json.loads(content)
            answer = json.loads(self.response(model, system, content))
            failing = data["sources"][0]["title"] == failing_title
            ids = [item["id"] for item in data["sources"]]
            if model == "deepseek-chat":
                if "previous_draft" in data:
                    self.semantic_count += 1
                    self.semantic_payloads.append(data)
                    self.assertTrue(failing)
                    self.assertEqual("错误结论 [source:S001]",
                                     data["previous_draft"]["concepts"][0]["markdown"])
                    self.assertEqual(["主题1的错误结论无来源依据，应按S001原文修正。"],
                                     data["review_feedback"]["issues"])
                    self.assertEqual(6, len(data["sources"]))
                    if mode == "network" and not self.semantic_failed_once:
                        self.semantic_failed_once = True
                        raise KnowledgeAPIError("PRIVATE_SEMANTIC_NETWORK", category="network")
                    answer["concepts"][0]["markdown"] = (
                        "错误结论 [source:S001]" if mode == "rejected" else
                        "修订后的来源论述 [source:S001]")
                    if cancel_response:
                        self.semantic_stop = True
                elif failing:
                    answer["concepts"][0]["markdown"] = "错误结论 [source:S001]"
            elif failing:
                bad = data["draft"]["concepts"][0]["markdown"].startswith("错误结论")
                if bad:
                    answer = dict(approved=False,
                                  covered_documents=ids[:3] if partial else ids,
                                  issues=["主题1的错误结论无来源依据，应按S001原文修正。"])
                elif mode == "final_partial":
                    answer = dict(approved=True, covered_documents=ids[:-1], issues=[])
            return json.dumps(answer, ensure_ascii=False)
        self.wiki.runner = request

    def expire_semantic_retry(self):
        state = self.wiki._state()
        record = state["courses"][self.group["id"]]
        expired = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        record["retry_at"] = expired
        for batch in record["batches"]:
            if batch.get("retry_at") or batch.get("status") == "failed":
                batch["retry_at"] = expired
        self.wiki._persist(state)

    def test_review_rejection_has_one_semantic_rewrite_and_independent_second_review(self):
        self.expand(12)
        self.install_semantic_runner()
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["built"], done)
        self.assertEqual(12, done["covered_sources"])
        self.assertEqual(1, self.semantic_count)
        self.assertEqual(6, len(self.calls))
        batch = self.wiki._state()["courses"][self.group["id"]]["batches"][0]
        self.assertEqual("completed", batch["semantic_repair_status"])
        self.assertEqual("approved", batch["semantic_review_status"])
        self.assertTrue(batch["semantic_repair_attempted"])
        self.assertEqual(1, self.wiki.refresh(only=self.group["id"])["cached"])
        self.assertEqual(6, len(self.calls))

    def test_partial_known_first_review_can_revise_but_partial_final_approval_cannot_publish(self):
        self.expand(12)
        self.install_semantic_runner(partial=True)
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["built"], done)
        self.assertEqual(1, self.semantic_count)
        self.assertEqual(["S004", "S005", "S006"],
                         self.semantic_payloads[0]["review_feedback"]["missing_source_ids"])
        state = self.wiki._state()
        state["courses"].pop(self.group["id"])
        self.wiki._persist(state)
        # New fixture inputs avoid overwriting the already reviewed version.
        self.wiki._source_paths()[self.group["ready"][0]["id"]].write_text("# 新版本\n独立内容。")
        self.group = next(g for g in self.wiki.snapshot() if g["term"] == "秋")
        self.install_semantic_runner(mode="final_partial", partial=True)
        denied = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, denied["failed"], denied)
        self.assertEqual(6, denied["covered_sources"])
        self.assertEqual(1, self.semantic_count)

    def test_second_review_rejection_never_rewrites_again_even_after_next_day(self):
        self.expand(12)
        self.install_semantic_runner(mode="rejected")
        denied = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, denied["failed"], denied)
        self.assertEqual(6, denied["reviewed_sources"])
        self.assertEqual(6, denied["covered_sources"])
        self.assertEqual(1, self.semantic_count)
        before = len(self.calls)
        self.wiki.refresh(only=self.group["id"])
        self.assertEqual(before, len(self.calls))
        state = self.wiki._state()
        record = state["courses"][self.group["id"]]
        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()
        record["attempt"] = yesterday
        for batch in record["batches"]:
            batch["attempt"] = yesterday
        self.wiki._persist(state)
        self.wiki.refresh(only=self.group["id"])
        self.assertEqual(before, len(self.calls), "最终否决已有证据，不再付费重审或重写。")
        self.assertEqual(1, self.semantic_count)

    def test_semantic_network_retry_resumes_snapshot_without_repeating_structure_or_first_review(self):
        self.expand(12)
        self.install_semantic_runner(mode="network")
        denied = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, denied["failed"], denied)
        self.assertEqual(6, denied["reviewed_sources"])
        self.assertEqual(5, len(self.calls))
        batch = self.wiki._state()["courses"][self.group["id"]]["batches"][0]
        self.assertEqual("pending", batch["semantic_repair_status"])
        self.assertTrue(batch["review_candidate_path"])
        self.assertTrue(batch["semantic_feedback_path"])
        self.wiki.refresh(only=self.group["id"])
        self.assertEqual(5, len(self.calls))
        self.expire_semantic_retry()
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["built"], done)
        self.assertEqual(7, len(self.calls))
        self.assertEqual(2, self.semantic_count, "首次网络失败没有完成语义响应。")

    def test_cancel_after_semantic_response_caches_candidate_then_resumes_only_second_review(self):
        self.expand(12)
        self.install_semantic_runner(cancel_response=True)
        paused = self.wiki.refresh(only=self.group["id"], cancelled=lambda: self.semantic_stop)
        self.assertEqual("paused", paused["status"])
        self.assertEqual(0, paused["covered_sources"])
        self.assertEqual(3, len(self.calls))
        batch = self.wiki._state()["courses"][self.group["id"]]["batches"][0]
        self.assertEqual("completed", batch["semantic_repair_status"])
        self.assertTrue(batch["semantic_response_valid"])
        self.semantic_stop = False
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["built"], done)
        self.assertEqual(6, len(self.calls))
        self.assertEqual(1, self.semantic_count)

    def test_manual_review_candidate_edit_blocks_semantic_resume_without_model_calls(self):
        self.expand(12)
        self.install_semantic_runner(mode="network")
        self.wiki.refresh(only=self.group["id"])
        self.expire_semantic_retry()
        batch = self.wiki._state()["courses"][self.group["id"]]["batches"][0]
        path = self.target / batch["review_candidate_path"]
        path.write_text("# 人工修改的候选证据", encoding="utf-8")
        before = len(self.calls)
        denied = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, denied["failed"], denied)
        self.assertEqual(before, len(self.calls))
        self.assertEqual("# 人工修改的候选证据", path.read_text())

    def test_malformed_structural_draft_cannot_spend_semantic_budget(self):
        self.expand(12)
        def invalid(model, system, content):
            data = json.loads(content)
            self.calls.append((model, data))
            self.assertNotIn("previous_draft", data)
            self.assertEqual("deepseek-chat", model)
            return '{"concepts":'
        self.wiki.runner = invalid
        denied = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, denied["failed"], denied)
        self.assertEqual(0, denied["covered_sources"])
        self.assertTrue(all(not b.get("semantic_repair_attempted")
                            for b in self.wiki._state()["courses"][self.group["id"]]["batches"]))


    def test_completed_semantic_response_survives_candidate_failure_without_another_model_call(self):
        self.expand(12)
        self.install_semantic_runner()
        save = self.wiki._save_review_candidate
        broken = False
        def failing(group, batch, draft, review=None):
            nonlocal broken
            if (batch.get("semantic_repair_status") == "completed"
                    and not batch.get("semantic_response_valid") and not broken):
                broken = True
                raise RuntimeError("SIMULATED_CANDIDATE_WRITE_FAILURE")
            return save(group, batch, draft, review)
        self.wiki._save_review_candidate = failing
        denied = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, denied["failed"], denied)
        self.assertEqual(1, self.semantic_count)
        self.assertEqual(5, len(self.calls))
        batch = self.wiki._state()["courses"][self.group["id"]]["batches"][0]
        self.assertEqual("completed", batch["semantic_repair_status"])
        encoded = (self.target / batch["semantic_response_path"]).read_text()
        raw = json.loads(encoded)["raw_response"]
        from hashlib import sha256
        self.assertEqual(batch["semantic_response_sha256"], sha256(raw.encode()).hexdigest())
        self.assertEqual(batch["semantic_response_artifact_sha256"], sha256(encoded.encode()).hexdigest())
        self.expire_semantic_retry()
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["built"], done)
        self.assertEqual(6, len(self.calls), "恢复只做本地校验和独立终审。")
        self.assertEqual(1, self.semantic_count)


    def test_pending_checkpoint_recovers_already_written_raw_without_new_semantic_request(self):
        self.expand(12)
        self.install_semantic_runner()
        save = self.wiki._save_semantic_response
        checkpoint_before = None
        broken = False
        def failing(group, batch, raw, **kwargs):
            nonlocal broken, checkpoint_before
            if not broken:
                checkpoint_before = json.loads(json.dumps(self.wiki._state()["courses"][group["id"]]["batches"][0]))
                save(group, batch, raw, **kwargs)
                broken = True
                raise RuntimeError("SIMULATED_RAW_CHECKPOINT_CRASH")
            return save(group, batch, raw, **kwargs)
        self.wiki._save_semantic_response = failing
        self.wiki.refresh(only=self.group["id"])
        self.assertEqual("pending", checkpoint_before["semantic_repair_status"])
        self.assertNotIn("semantic_response_artifact_sha256", checkpoint_before)
        self.assertTrue((self.target / checkpoint_before["semantic_response_path"]).is_file())
        state = self.wiki._state()
        record = state["courses"][self.group["id"]]
        record["batches"][0] = checkpoint_before
        record["status"] = "pending"
        for key in ("error", "error_category", "retry_at"):
            record.pop(key, None)
        self.wiki._persist(state)
        before = len(self.calls)
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["built"], done)
        self.assertEqual(before + 1, len(self.calls), "只新增最终独立审校。")
        self.assertEqual(1, self.semantic_count)


    def prepare_pending_final_review(self):
        self.expand(12)
        self.install_semantic_runner()
        base = self.wiki.runner
        title = sorted(self.group["ready"], key=lambda item: item["id"])[0]["title"]
        def request(model, system, content):
            data = json.loads(content)
            raw = base(model, system, content)
            if (model == "qwen3.8-27b" and data["sources"][0]["title"] == title
                    and data["draft"]["concepts"][0]["markdown"].startswith("修订后")):
                raise KnowledgeAPIError("PRIVATE_FINAL_REVIEW_NETWORK", category="network")
            return raw
        self.wiki.runner = request
        denied = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, denied["failed"], denied)
        self.assertEqual(6, denied["reviewed_sources"])
        self.expire_semantic_retry()
        return self.wiki._state()["courses"][self.group["id"]]["batches"][0]

    def test_changed_semantic_raw_blocks_final_review_without_new_model_calls(self):
        batch = self.prepare_pending_final_review()
        self.assertTrue(batch["semantic_response_valid"])
        path = self.target / batch["semantic_response_path"]
        path.write_text("# 人工修改的语义原响应", encoding="utf-8")
        before = len(self.calls)
        denied = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, denied["failed"], denied)
        self.assertEqual(before, len(self.calls))
        self.assertEqual("# 人工修改的语义原响应", path.read_text())

    def test_changed_source_hash_rejects_semantic_raw_evidence_without_model_calls(self):
        from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledgeError
        batch = self.prepare_pending_final_review()
        identity = batch["source_ids"][0]
        self.wiki._source_paths()[identity].write_text("# 修改的来源\n新的知识。", encoding="utf-8")
        current = next(group for group in self.wiki.snapshot() if group["id"] == self.group["id"])
        before = len(self.calls)
        with self.assertRaises(CompiledKnowledgeError):
            self.wiki._read_semantic_response(current, batch)
        self.assertEqual(before, len(self.calls))


    def legacy_structural_state(self, *, coverage=False, completed_repairs=1):
        from sjtu_learning_assistant.knowledge_wiki import BUILD_REVISION, VALIDATION_REVISION, SEMANTIC_REVISION
        self.expand(12)
        if coverage:
            identity = sorted(self.group["ready"], key=lambda item: item["id"])[4]["id"]
            self.wiki._source_paths()[identity].write_text(
                "# 课堂情况说明\n本节仅分发试卷和点名，未记录教学内容。", encoding="utf-8")
            self.group = next(group for group in self.wiki.snapshot() if group["id"] == self.group["id"])
        state = self.wiki._state()
        batches = self.wiki._plan_batches(self.group, {})
        other = batches[1]
        data, references = self.wiki._model_sources(self.wiki._batch_group(self.group, other))
        draft = json.loads(self.response("deepseek-chat", "", json.dumps(data)))
        expanded = self.wiki._expand_references(draft, references)
        self.wiki._cache_batch(self.group, other, expanded,
                              dict(approved=True, covered_documents=sorted(references.values()), issues=[]))
        error = ("Wiki 未实质覆盖全部文档，未发布。" if coverage else
                 "Wiki 缺少有效引用或包含不安全内容，未发布。")
        # Only the repair prompt is legacy; this fixture does not migrate validation.
        batches[0].update(status="failed", validation_revision=VALIDATION_REVISION,
                          attempt=date.today().isoformat(),
                          attempts=1, repair_attempted=True, repair_status="completed",
                          repair_revision="legacy-prompt", repair_completed_count=completed_repairs,
                          error_category="source_validation", error=error)
        state["courses"][self.group["id"]] = dict(
            status="failed", fingerprint=self.group["fingerprint"], build_revision=BUILD_REVISION,
            validation_revision=VALIDATION_REVISION, semantic_revision=SEMANTIC_REVISION,
            attempt=date.today().isoformat(), attempts=1,
            error_category="source_validation", error=error, batches=batches, batch_count=2,
            repair_attempted=True, repair_status="completed", repair_revision="legacy-prompt",
            repair_completed_count=completed_repairs)
        self.wiki._persist(state)
        self.calls.clear()
        return [batch["cache_key"] for batch in batches]

    def test_legacy_overview_repair_migrates_once_and_preserves_approved_batch_key(self):
        from sjtu_learning_assistant.wiki_model_contract import REPAIR_REVISION
        keys = self.legacy_structural_state()
        def request(model, system, content):
            data = json.loads(content)
            answer = json.loads(self.response(model, system, content))
            if model == "deepseek-chat" and "previous_response" not in data:
                answer["overview"] = "课程复习主线没有引用"
            elif "previous_response" in data:
                self.assertIn("overview", system)
                self.assertTrue(any(issue["field"] == "overview" and issue["code"] == "missing_citation"
                                    for issue in data["validation_feedback"]["issues"]))
            return json.dumps(answer)
        self.wiki.runner = request
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["built"], done)
        self.assertEqual(3, len(self.calls))
        batches = self.wiki._state()["courses"][self.group["id"]]["batches"]
        self.assertEqual(keys, [batch["cache_key"] for batch in batches])
        self.assertEqual(2, batches[0]["repair_completed_count"])
        self.assertEqual(REPAIR_REVISION, batches[0]["repair_revision"])

    def test_legacy_missing_record_only_source_repair_uses_actual_scope_without_inventing_knowledge(self):
        keys = self.legacy_structural_state(coverage=True)
        def request(model, system, content):
            data = json.loads(content)
            answer = json.loads(self.response(model, system, content))
            if model == "deepseek-chat" and "previous_response" not in data:
                answer["concepts"].pop(4)
            elif "previous_response" in data:
                self.assertEqual(["S005"], data["missing_source_ids"])
                self.assertIn("课堂", system)
                self.assertIn("未记录教学内容", data["sources"][4]["text"])
                answer["concepts"][4].update(name="课堂记录范围", markdown=(
                    "本节仅分发试卷和点名，未记录教学内容。[source:S005]"))
            else:
                self.assertEqual("课堂记录范围", data["draft"]["concepts"][4]["name"])
                self.assertEqual("本节仅分发试卷和点名，未记录教学内容。[source:S005]",
                                 data["draft"]["concepts"][4]["markdown"])
            return json.dumps(answer)
        self.wiki.runner = request
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["built"], done)
        self.assertEqual(12, done["covered_sources"])
        self.assertEqual(3, len(self.calls))
        batches = self.wiki._state()["courses"][self.group["id"]]["batches"]
        self.assertEqual(keys, [batch["cache_key"] for batch in batches])
        self.assertEqual(2, batches[0]["repair_completed_count"])

    def test_legacy_fixture_uses_manifest_calendar_day_across_utc_midnight(self):
        from unittest.mock import patch
        actual_date, actual_datetime = date, datetime
        class LocalCalendar:
            @staticmethod
            def today():
                return actual_date(2026, 1, 2)
        class UTCClock:
            @staticmethod
            def now(tz=None):
                return actual_datetime(2026, 1, 1, 23, 30, tzinfo=timezone.utc)
        with patch(__name__ + '.date', LocalCalendar), patch(__name__ + '.datetime', UTCClock), \
                patch('sjtu_learning_assistant.knowledge_wiki.date', LocalCalendar):
            self.legacy_structural_state(completed_repairs=2)
            self.wiki.runner = self.response
            result = self.wiki.refresh(only=self.group['id'])
        self.assertEqual(0, len(self.calls), 'same manifest day cannot grant another request')
        self.assertEqual(6, result['covered_sources'])
        self.assertEqual('partial', result['status'])

    def test_two_completed_structural_repairs_or_unknown_sources_cannot_gain_migration_budget(self):
        for completed in (2, 1):
            with self.subTest(completed=completed):
                self.legacy_structural_state(completed_repairs=completed)
                def request(model, system, content):
                    self.assertNotIn("previous_response", json.loads(content))
                    answer = json.loads(self.response(model, system, content))
                    answer["overview"] = "未知来源 [source:S999]"
                    return json.dumps(answer)
                self.wiki.runner = request
                denied = self.wiki.refresh(only=self.group["id"])
                self.assertEqual(1, denied["failed"], denied)
                self.assertEqual(6, denied["covered_sources"])
                self.assertEqual(0 if completed == 2 else 1, len(self.calls))
                before = len(self.calls)
                self.wiki.refresh(only=self.group["id"])
                self.assertEqual(before, len(self.calls))
                record = self.wiki._state()["courses"][self.group["id"]]
                self.assertEqual(completed, record["batches"][0]["repair_completed_count"])


    def test_verified_cached_batches_publish_readable_partial_map_without_approving_failed_batch(self):
        keys = self.legacy_structural_state(completed_repairs=2)
        self.wiki.runner = lambda *args: self.fail("已用完修复的失败批不能再次请求模型")
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(6, done["reviewed_sources"])
        self.assertEqual(6, done["covered_sources"])
        self.assertEqual(13, done["total_sources"])
        self.assertEqual(1, done["published_courses"])
        self.assertEqual(0, done["completed_courses"])
        self.assertEqual(1, done["partial_courses"])
        self.assertEqual("partial", done["status"])
        record = self.wiki._state()["courses"][self.group["id"]]
        self.assertEqual("partial", record["status"])
        self.assertEqual(keys, [batch["cache_key"] for batch in record["batches"]])
        publication = self.wiki._verified_publication(self.group, record)
        self.assertEqual("partial", publication["status"])
        self.assertEqual(set(record["batches"][1]["source_ids"]), set(publication["source_ids"]))
        page = self.wiki.browse(page_id=publication["pages"][0]["id"])
        self.assertEqual("partial", page["status"])
        self.assertIn("6/13", page["text"])
        self.assertEqual(publication["pages"][0]["sha256"], page["content_sha256"])

    def test_partial_upgrade_preserves_old_pages_and_reuses_approved_batch(self):
        keys = self.legacy_structural_state(completed_repairs=2)
        (self.archive / "秋/数据库/课件/未完成.pdf").unlink()
        self.group = next(group for group in self.wiki.snapshot() if group["id"] == self.group["id"])
        self.wiki.refresh(only=self.group["id"])
        state = self.wiki._state()
        record = state["courses"][self.group["id"]]
        old_pages = {page["relative_path"]: (self.target / page["relative_path"]).read_bytes()
                     for page in record["pages"]}
        record.update(status="pending", build_status="pending")
        record["batches"][0]["status"] = "pending"
        self.wiki._persist(state)
        self.wiki.runner = self.response
        done = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, done["completed_courses"], done)
        self.assertEqual(0, done["partial_courses"])
        self.assertEqual(12, done["covered_sources"])
        self.assertEqual("complete", done["status"])
        self.assertEqual(2, len(self.calls))
        current = self.wiki._state()["courses"][self.group["id"]]
        self.assertEqual(keys, [batch["cache_key"] for batch in current["batches"]])
        self.assertTrue(all((self.target / path).read_bytes() == body for path, body in old_pages.items()))

    def test_partial_publication_keeps_manual_page_edits_and_cancellation_keeps_previous_coverage(self):
        self.legacy_structural_state(completed_repairs=2)
        self.wiki.refresh(only=self.group["id"])
        state = self.wiki._state()
        record = state["courses"][self.group["id"]]
        record.update(status="pending", build_status="pending")
        record["batches"][0]["status"] = "pending"
        self.wiki._persist(state)
        stopped = False
        def request(model, system, content):
            nonlocal stopped
            raw = self.response(model, system, content)
            stopped = True
            return raw
        self.wiki.runner = request
        paused = self.wiki.refresh(only=self.group["id"], cancelled=lambda: stopped)
        self.assertEqual("paused", paused["status"])
        self.assertEqual(6, paused["covered_sources"])
        current = self.wiki._state()["courses"][self.group["id"]]
        path = self.target / current["pages"][0]["relative_path"]
        path.write_text("# 人工编辑的部分知识地图", encoding="utf-8")
        stopped = False
        self.wiki.runner = lambda *args: self.fail("人工修改不得重建覆盖")
        changed = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(0, changed["covered_sources"])
        self.assertEqual("# 人工编辑的部分知识地图", path.read_text())
