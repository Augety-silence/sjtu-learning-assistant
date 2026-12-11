"""大课程分批编译、审校缓存与当前进度；仅隔离合成响应。"""
import json
import unittest
import threading
from datetime import datetime, timedelta, timezone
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
        self.assertEqual(0, failed["covered_sources"])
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
                answer.update(approved=False, issues=["前提不符"])
            return json.dumps(answer)
        self.wiki.runner = request
        failed = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, failed["failed"])
        self.assertEqual(6, failed["reviewed_sources"])
        self.assertEqual(0, failed["covered_sources"])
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
        self.assertEqual(6, len(self.calls))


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
        self.assertEqual(2, len(self.calls), "只对失败批重验与独立审校。")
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
