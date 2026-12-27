from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge, CompiledKnowledgeError
from sjtu_learning_assistant.knowledge_wiki import CourseWiki, validate_wiki


class KnowledgeWikiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.archive = self.root / "archive"
        self.target = self.archive / "Knowledge Markdown"
        self.state = {"version": 1, "source_root": str(self.archive), "items": {}}
        self.marker = self.target / "99_System/Course-Sync.json"
        self.marker.parent.mkdir(parents=True)
        self.add("秋/数据库/课件/一.pdf", "# 关系代数\n\n选择运算对行按条件过滤。")
        self.add("秋/数据库/课件/二.pdf", "# SQL\n\nWHERE 条件对应选择运算。")
        self.add("秋/数据库/课件/未完成.pdf", "# 待处理原文", "pending")
        self.add("春/数据库/课件/一.pdf", "# 事务\n事务具有原子性。")
        self.knowledge = CompiledKnowledge(lambda: SimpleNamespace(archive_root=str(self.archive)), self.root / "projects.json")
        self.calls = []
        self.wiki = CourseWiki(self.knowledge, self.runner)
        self.group = next(group for group in self.wiki.snapshot() if group["term"] == "秋")

    def tearDown(self):
        self.temp.cleanup()

    def add(self, relative, text, status="completed"):
        original = self.archive / relative
        original.parent.mkdir(parents=True, exist_ok=True)
        original.write_bytes(b"source")
        mirror = self.target / "Courses" / (relative + ".md")
        mirror.parent.mkdir(parents=True, exist_ok=True)
        mirror.write_text(text, encoding="utf-8")
        self.state["items"][relative] = {"text_ready": True, "status": status, "contract": "course-summary-v1"}
        self.marker.write_text(json.dumps(self.state), encoding="utf-8")

    def runner(self, model, system, content):
        data = json.loads(content)
        ids = [source["id"] for source in data["sources"]]
        self.calls.append((model, data))
        if "draft" in data:
            return json.dumps({"approved": True, "covered_documents": ids, "issues": []})
        return json.dumps({"title": "数据库知识地图", "overview": "过滤与查询的关系 " + f"[source:{ids[0]}]",
            "covered_documents": ids,
            "concepts": [{"name": "选择运算", "aliases": ["行过滤", "Selection"],
                          "markdown": "选择运算与 WHERE 条件的联系。 " + " ".join(f"[source:{identity}]" for identity in ids),
                          "source_ids": ids}], "relations": []}, ensure_ascii=False)

    def test_canvas_path_migration_keeps_document_ids_and_reuses_wiki_without_model_calls(self):
        from sjtu_learning_assistant.course_path_migration import sync_course_path_changes
        from sjtu_learning_assistant.knowledge_documents import digest
        from urllib.parse import unquote
        import re
        old='秋/数据库/课件/二.pdf'
        original=self.archive/old
        original.write_bytes(b'unique source one')
        mirror=self.target/'Courses'/(old+'.md')
        body='---\nsource: '+json.dumps(old,ensure_ascii=False)+'\nsource_sha256: '+digest(original.read_bytes())+'\n---\n'+mirror.read_text(encoding="utf-8")
        mirror.write_text(body, encoding="utf-8", newline="\n")
        self.state['items'][old].update(source_hash=digest(original.read_bytes()),mirror_hash=digest(body.encode()))
        self.marker.write_text(json.dumps(self.state))
        group=next(g for g in self.wiki.snapshot() if g['term']=='秋')
        self.wiki.refresh(only=group['id'])
        old_ids={entry['id'] for entry in group['ready']}
        old_pages=self.wiki._state()['courses'][group['id']]['pages']
        old_bytes={p['relative_path']:(self.target/p['relative_path']).read_bytes() for p in old_pages}
        new=self.archive/'秋/数据库/Week 1/Deep/二.pdf'
        new.parent.mkdir(parents=True); original.rename(new)
        result=sync_course_path_changes(self.archive,[new])
        self.assertEqual(1,result['migrated'])
        current=next(g for g in self.wiki.snapshot() if g['term']=='秋')
        self.assertEqual(group['fingerprint'],current['fingerprint'])
        self.assertEqual(old_ids,{entry['id'] for entry in current['ready']})
        self.assertEqual(1,CourseWiki(self.knowledge,None).refresh_existing_paths()['updated'])
        self.assertEqual(2,len(self.calls))
        self.assertEqual(1,self.wiki.refresh(only=group['id'])['cached'])
        self.assertEqual(2,len(self.calls))
        pages=self.wiki._state()['courses'][group['id']]['pages']
        for page in pages:
            path=self.target/page['relative_path']
            for link in re.findall(r'\]\(([^)]+)\)',path.read_text(encoding="utf-8")):
                self.assertTrue((path.parent/unquote(link)).is_file(),link)
        self.assertTrue(all((self.target/p).read_bytes()==data for p,data in old_bytes.items()))
        for identity in old_ids: self.assertTrue(self.knowledge.read(identity)['text'])
        # 兼容已有迁移记录：老版本仅保存 layout root，原审校证据未移动。
        state = self.wiki._state()
        state['courses'][group['id']].pop('review_path', None)
        self.wiki._persist(state)
        self.assertTrue(self.wiki.browse(page_id=pages[0]['id'])['text'])

    def test_build_cross_document_concept_and_read_full_page_without_exact_query(self):
        before = {str(path): path.read_bytes() for path in (self.target / "Courses").rglob("*.md")}
        result = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, result["built"])
        self.assertEqual(2, len(self.calls))
        self.assertEqual(2, len(self.calls[0][1]["sources"]))
        index = next(item for item in self.wiki.browse()["items"] if item["term"] == "秋")
        self.assertEqual(3, index["document_count"])
        self.assertEqual(2, index["compiled_count"])
        self.assertEqual(["行过滤", "Selection"], index["topics"][0]["aliases"])
        map_page = self.wiki.browse(page_id=index["page_id"])
        self.assertEqual(index["topics"][0]["id"], map_page["topics"][0]["id"])
        self.assertEqual(2, len(map_page["topics"][0]["source_ids"]))
        concept = self.wiki.browse(page_id=index["topics"][0]["id"])
        self.assertIn("WHERE", concept["text"])
        self.assertEqual(2, len(concept["source_ids"]))
        for identity in concept["source_ids"]:
            self.assertTrue(self.knowledge.read(identity)["text"])
        self.assertEqual(before, {str(path): path.read_bytes() for path in (self.target / "Courses").rglob("*.md")})
        self.assertEqual(1, self.wiki.refresh(only=self.group["id"])["cached"])
        self.assertEqual(2, len(self.calls))

    def test_previous_page_becomes_unavailable_when_source_changes_or_disappears(self):
        self.wiki.refresh(only=self.group["id"])
        page_id = next(x for x in self.wiki.browse()["items"] if x["term"] == "秋")["page_id"]
        path = self.target / "Courses/秋/数据库/课件/一.pdf.md"
        path.write_text("# 新的定义\n不能混用旧知识。", encoding="utf-8")
        with self.assertRaises(CompiledKnowledgeError):
            self.wiki.browse(page_id=page_id)
        self.assertEqual(1, self.wiki.refresh(only=self.group["id"])["built"])
        self.assertGreater(len(list((self.target / "Wiki").rglob("index.md"))), 1)
        (self.archive / "秋/数据库/课件/一.pdf").unlink()
        self.assertEqual("pending", next(x for x in self.wiki.browse()["items"] if x["term"] == "秋")["status"])

    def test_manual_wiki_edits_are_not_overwritten_and_not_served_as_verified(self):
        self.wiki.refresh(only=self.group["id"])
        path = next((self.target / "Wiki").rglob("index.md"))
        path.write_text("# 我的人工笔记", encoding="utf-8")
        self.assertEqual(1, self.wiki.refresh(only=self.group["id"])["failed"])
        self.assertEqual(2, len(self.calls))
        self.assertEqual("# 我的人工笔记", path.read_text(encoding="utf-8"))
        self.assertEqual("pending", next(x for x in self.wiki.browse()["items"] if x["term"] == "秋")["status"])

    def test_rejected_review_does_not_publish_and_same_day_failure_does_not_loop(self):
        def rejected(model, system, content):
            if "draft" in json.loads(content):
                return json.dumps({"approved": False, "covered_documents": [], "issues": ["证据不足"]})
            return self.runner(model, system, content)
        self.wiki.runner = rejected
        self.assertEqual(1, self.wiki.refresh(only=self.group["id"])["failed"])
        self.assertFalse((self.target / "Wiki").exists())
        retry = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, retry["failed"])
        self.assertTrue(retry["issues"])
        self.assertEqual(1, len(self.calls))

    def test_cancelled_draft_never_publishes_or_requests_review(self):
        cancelled = False
        def runner(*args):
            nonlocal cancelled
            cancelled = True
            return self.runner(*args)
        self.wiki.runner = runner
        self.wiki.refresh(only=self.group["id"], cancelled=lambda: cancelled)
        self.assertFalse((self.target / "Wiki").exists())
        self.assertEqual(1, len(self.calls))

    def test_unknown_citations_missing_coverage_and_unsafe_labels_fail_closed(self):
        ids = {item["id"] for item in self.group["ready"]}
        draft = json.loads(self.runner("deepseek-chat", "", json.dumps({"sources": self.group["ready"]})))
        for mutation in ("unknown", "missing", "unsafe", "unhashable"):
            bad = copy.deepcopy(draft)
            if mutation == "unknown":
                bad["concepts"][0]["markdown"] = "未知 [source:" + "f" * 32 + "]"
            elif mutation == "missing":
                bad["concepts"][0]["source_ids"] = []
            elif mutation == "unsafe":
                bad["concepts"][0]["name"] = "[坏链接](file)"
            else:
                bad["relations"] = [{"from": [], "to": "选择运算", "reason": "不安全"}]
            with self.subTest(mutation=mutation), self.assertRaises(CompiledKnowledgeError):
                validate_wiki(bad, ids)

    def test_wiki_scope_never_combines_same_named_courses_in_different_terms(self):
        self.wiki.refresh()
        groups = self.wiki.browse()["items"]
        self.assertEqual(2, len(groups))
        self.assertEqual({1, 2}, {group["compiled_count"] for group in groups})
        for model, request in self.calls:
            if "draft" not in request:
                self.assertEqual(1, len({source["citation"].split("/")[1] for source in request["sources"]}))

    def test_wiki_rejects_arbitrary_path_and_invalid_scope(self):
        for arguments in ({"page_id": "../../etc/private"}, {"course_id": []}, {"offset": True}):
            with self.subTest(arguments=arguments), self.assertRaises(CompiledKnowledgeError):
                self.wiki.browse(**arguments)

    def test_directory_query_filters_full_metadata_and_readable_sources_before_pagination(self):
        self.wiki.refresh(only=self.group["id"])
        # 同名课程跨学期匹配，分页计数基于搜索后的完整范围。
        first = self.wiki.browse(query="数据库", limit=1)
        second = self.wiki.browse(query="数据库", offset=1, limit=1)
        self.assertEqual(2, first["count"])
        self.assertEqual(1, first["next_offset"])
        self.assertNotEqual(first["items"][0]["id"], second["items"][0]["id"])
        # 搜索主题别名以及原始可读正文，未命中课程不能混入结果。
        self.assertEqual(["秋"], [x["term"] for x in self.wiki.browse(query="sElEcTiOn")["items"]])
        self.assertEqual(["春"], [x["term"] for x in self.wiki.browse(query="原子性")["items"]])
        self.assertEqual(0, self.wiki.browse(query="不存在的内容")["count"])
        self.assertEqual(2, self.wiki.browse(query="原子性 WHERE")["count"])

    def test_directory_query_accepts_frontend_empty_query_and_validates_input(self):
        self.assertEqual(self.wiki.browse(), self.knowledge.wiki(query=""))
        for query in ([], True, "a" * 161, "bad\x00query", " ".join(str(i) for i in range(11))):
            with self.subTest(query=query), self.assertRaises(CompiledKnowledgeError):
                self.wiki.browse(query=query)

    def test_corrupt_source_index_does_not_leave_readable_unverified_pages(self):
        self.wiki.refresh(only=self.group["id"])
        state = self.wiki._state()
        page = state["courses"][self.group["id"]]["pages"][0]
        identity = page["id"]
        page["source_ids"] = ["f" * 32]
        self.wiki._persist(state)
        course = next(item for item in self.wiki.browse()["items"] if item["id"] == self.group["id"])
        self.assertIsNone(course["page_id"])
        self.assertEqual([], course["topics"])
        with self.assertRaises(CompiledKnowledgeError):
            self.wiki.browse(page_id=identity)

    def test_isolated_api_validation_storage_links_to_real_readonly_md(self):
        from urllib.parse import unquote
        import re
        output = self.root / "isolated-wiki"
        wiki = CourseWiki(self.knowledge, self.runner, output_root=output)
        self.assertEqual(1, wiki.refresh(only=self.group["id"])["built"])
        self.assertFalse((self.target / "Wiki").exists())
        for note in output.rglob("*.md"):
            body = note.read_text(encoding="utf-8")
            for relative in re.findall(r"\]\(([^)]+\.md)\)", body):
                self.assertTrue((note.parent / unquote(relative)).resolve().is_file())

    def test_partial_catalog_can_publish_verified_subset_without_claiming_complete(self):
        from unittest.mock import patch
        catalog = self.knowledge._catalog()
        damaged = (catalog[0], catalog[1], ["部分课堂资料索引无效，已跳过。"], False)
        with patch.object(self.knowledge, "_catalog", return_value=damaged):
            result = self.wiki.browse()
            self.assertFalse(result["catalog_complete"])
            self.assertTrue(result["items"])
            self.assertTrue(all(group["coverage"] == "partial" for group in result["items"]))
            self.assertTrue(all(group["page_id"] is None for group in result["items"]))
            identity = result["items"][0]["documents"][0]["id"]
            self.assertTrue(self.knowledge.read(identity)["text"])
            built = self.wiki.refresh()
            self.assertEqual(2, built["built"])
            self.assertEqual("partial", built["status"])
            self.assertFalse(built["catalog_complete"])
            result = self.wiki.browse()
            self.assertTrue(all(group["page_id"] for group in result["items"]))
            self.assertTrue(all(group["coverage"] == "partial" for group in result["items"]))

    def test_publication_status_counts_each_course_from_one_verification(self):
        from unittest.mock import patch
        self.wiki.refresh()
        with patch.object(self.wiki, "_verified_publication", wraps=self.wiki._verified_publication) as verify:
            result = self.wiki.publication_status()
        self.assertEqual(2, result["total_courses"])
        self.assertEqual(2, verify.call_count)
        self.assertEqual({"completed": 1, "partial": 1, "failed": 0, "pending": 0}, result["courses_by_status"])
        self.assertEqual(3, result["covered_sources"])

    def test_compilation_status_counts_pending_and_failed_without_model_calls(self):
        self.state["items"]["秋/数据库/待重试.pdf"] = {"text_ready": False, "status": "failed"}
        self.marker.write_text(json.dumps(self.state), encoding="utf-8")
        result = self.knowledge.compilation_status()
        self.assertEqual({"total": 5, "text_ready": 4, "summarized": 3, "failed": 1, "pending": 1, "other": 0}, result["course_files"])
        self.assertEqual([], self.calls)


    def test_transcript_sources_publish_real_links_and_readable_concept_names(self):
        from unittest.mock import patch
        from urllib.parse import unquote
        import re
        catalog = self.knowledge._catalog()
        root = self.root / "transcript-videos"
        root.mkdir()
        note = root / "lesson.md"
        note.write_text("## 当堂老师讲了什么\n课堂中的选择运算。\n## 原始字幕\n完整字幕", encoding="utf-8")
        source = {"id": "automatic-transcripts", "name": "课堂字幕与总结", "root": str(root)}
        doc = self.knowledge._entry(source, "lesson.md", "completed")
        doc.update(contract="classroom-notes-v1", term_name="秋", course_name="数据库")
        mixed = (catalog[0] + [source], catalog[1] + [doc], [], False)
        with patch.object(self.knowledge, "_catalog", return_value=mixed):
            result = self.wiki.refresh(only=self.group["id"])
            self.assertEqual(1, result["built"], result)
            pages = self.wiki._state()["courses"][self.group["id"]]["pages"]
            self.assertIn("选择运算", Path(pages[1]["relative_path"]).name)
            self.assertIn(doc["id"], pages[1]["source_ids"])
            for page in pages:
                path = self.target / page["relative_path"]
                for link in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
                    self.assertTrue((path.parent / unquote(link)).is_file(), link)
            item = next(x for x in self.wiki.browse()["items"] if x["id"] == self.group["id"])
            self.assertEqual(3, item["published_count"])
            self.assertEqual("partial", item["coverage"])

    def test_ready_markdown_is_not_claimed_as_published_wiki(self):
        item = next(x for x in self.wiki.browse()["items"] if x["term"] == "春")
        self.assertEqual(1, item["compiled_count"])
        self.assertEqual(0, item["published_count"])
        self.assertEqual("partial", item["coverage"])
        result = self.wiki.refresh()
        self.assertEqual(4, result["total_sources"])
        self.assertEqual(3, result["covered_sources"])
        self.assertEqual(1, result["pending_sources"])
        self.assertEqual("partial", result["status"])

    def test_truncated_catalog_never_publishes_or_serves_verified_pages(self):
        from unittest.mock import patch
        self.wiki.refresh()
        sources, docs, issues, _ = self.knowledge._catalog()
        with patch.object(self.knowledge, "_catalog", return_value=(sources, docs, issues, True)):
            with self.assertRaises(CompiledKnowledgeError):
                self.wiki.refresh()
            self.assertTrue(all(x["page_id"] is None for x in self.wiki.browse()["items"]))

    def test_old_failed_build_retries_after_pipeline_fix_without_repeating_new_failures(self):
        from datetime import date
        state = self.wiki._state()
        state["courses"][self.group["id"]] = {"status": "failed", "fingerprint": self.group["fingerprint"], "attempt": date.today().isoformat()}
        self.wiki._persist(state)
        self.assertEqual(1, self.wiki.refresh(only=self.group["id"])["built"])
        self.assertEqual(2, len(self.calls))
        self.assertEqual(1, self.wiki.refresh(only=self.group["id"])["cached"])

    def test_readable_layout_migration_preserves_legacy_pages_and_ids_without_model(self):
        self.wiki.refresh(only=self.group["id"])
        state = self.wiki._state()
        record = state["courses"][self.group["id"]]
        topic = record["pages"][1]
        readable = self.target / topic["relative_path"]
        legacy = readable.with_name(topic["id"] + ".md")
        readable.rename(legacy)
        topic["relative_path"] = legacy.relative_to(self.target).as_posix()
        index = record["pages"][0]
        index_path = self.target / index["relative_path"]
        from urllib.parse import quote
        from sjtu_learning_assistant.knowledge_wiki import _hash
        body = index_path.read_text(encoding="utf-8").replace(quote(readable.name), legacy.name)
        index_path.write_text(body, encoding="utf-8", newline="\n")
        index["sha256"] = _hash(body)
        self.wiki._persist(state)
        before = {p: p.read_bytes() for p in (legacy, index_path)}
        result = CourseWiki(self.knowledge).refresh_existing_paths()
        self.assertEqual(1, result["updated"])
        self.assertEqual(2, len(self.calls))
        migrated = self.wiki._state()["courses"][self.group["id"]]["pages"][1]
        self.assertEqual(topic["id"], migrated["id"])
        self.assertIn("选择运算", Path(migrated["relative_path"]).name)
        self.assertTrue(all(p.read_bytes() == data for p, data in before.items()))


    def test_cancellation_during_page_write_does_not_register_published_wiki(self):
        from unittest.mock import patch
        cancelled = False
        publish = self.wiki._publish
        def late_cancel(*args):
            nonlocal cancelled
            pages = publish(*args)
            cancelled = True
            return pages
        with patch.object(self.wiki, "_publish", side_effect=late_cancel):
            result = self.wiki.refresh(only=self.group["id"], cancelled=lambda: cancelled)
        self.assertEqual("paused", result["status"])
        self.assertEqual(0, result["built"])
        self.assertEqual(0, result["covered_sources"])
        self.assertEqual("pending", self.wiki._state()["courses"][self.group["id"]]["status"])
        self.assertIsNone(next(x for x in self.wiki.browse()["items"] if x["id"] == self.group["id"])["page_id"])
        self.add("秋/数据库/课件/后来待处理.pdf", "原始正文", "pending")
        resumed = self.wiki.refresh(only=self.group["id"])
        self.assertEqual(1, resumed["built"], resumed)
        self.assertEqual(2, resumed["covered_sources"])
        self.assertEqual(4, resumed["total_sources"])

    def test_cached_page_does_not_claim_current_coverage_after_pending_source_added(self):
        from sjtu_learning_assistant.knowledge_wiki import _hash
        group = next(x for x in self.wiki.snapshot() if x["term"] == "春")
        self.wiki.refresh(only=group["id"])
        state = self.wiki._state()
        page = state["courses"][group["id"]]["pages"][0]
        path = self.target / page["relative_path"]
        legacy = path.read_text(encoding="utf-8").replace("本版本发布时覆盖：", "当前 Wiki 发布来源：")
        path.write_text(legacy, encoding="utf-8", newline="\n")
        page["sha256"] = _hash(legacy)
        self.wiki._persist(state)
        self.add("春/数据库/课件/待处理.pdf", "原始正文", "pending")
        result = self.wiki.refresh(only=group["id"])
        self.assertEqual(1, result["cached"])
        self.assertEqual(2, len(self.calls))
        self.assertEqual(1, result["covered_sources"])
        self.assertEqual(2, result["total_sources"])
        self.assertEqual("partial", result["status"])
        current = self.wiki._state()["courses"][group["id"]]["pages"][0]
        self.assertIn("本版本发布时覆盖：", (self.target / current["relative_path"]).read_text(encoding="utf-8"))
        self.assertNotIn("当前 Wiki 发布来源：", (self.target / current["relative_path"]).read_text(encoding="utf-8"))
        self.assertEqual(legacy, path.read_text(encoding="utf-8"))



if __name__ == "__main__":
    unittest.main()
