"""Automatic compilation error execution across CourseMarkdownSync, DocumentCompiler, SummaryCompiler and CourseWiki."""
from __future__ import annotations

import hashlib
import json
import tempfile
import threading
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from office_fixtures import build_pdf, knowledge_response
from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from sjtu_learning_assistant.course_markdown_sync import CourseMarkdownSync
from sjtu_learning_assistant.dashboard_service import DashboardError, DashboardService
from sjtu_learning_assistant.document_text import DocumentTextError
from sjtu_learning_assistant.knowledge_compiler import KnowledgeResponseError
from sjtu_learning_assistant.knowledge_documents import (
    CONTRACT,
    DocumentCompiler,
    VISION_MODEL,
    compilation_fingerprint,
    digest,
)
from sjtu_learning_assistant.knowledge_prompts import PAGE_PROMPT
from sjtu_learning_assistant.knowledge_summary import (
    CONCISE_REVIEW_PROMPT,
    SUMMARY_PROMPT,
    SummaryCompiler,
    validate_summary,
)
from sjtu_learning_assistant.knowledge_wiki import CourseWiki, REVIEW_PROMPT, WIKI_PROMPT
from sjtu_learning_assistant.local_settings import LocalSettings
from sjtu_learning_assistant.wiki_model_contract import SEMANTIC_REPAIR_PROMPT, STRUCTURAL_REPAIR_PROMPT
import test_knowledge_wiki as wiki_tests
import test_pptx_static as static_fixtures


class AutoExecuteDocumentSyncTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / "archive"
        self.source.mkdir()
        self.target = self.source / "Knowledge Markdown"
        self.marker = self.target / "99_System" / "Course-Sync.json"
        self.now = datetime(2026, 12, 26, 10, 0, tzinfo=timezone.utc)

    def _settings(self):
        return LocalSettings(
            archive_root=str(self.source),
            course_markdown_enabled=True,
            ai_enabled=True,
            ai_key_saved=True,
        )

    def _worker(self, paths, runner, **kwargs):
        defaults = dict(
            auto_recovery=True,
            static_pptx_policy=True,
            deterministic_diagnostics=True,
            auto_execute_errors=True,
            today=lambda: self.now.date().isoformat(),
            now_provider=lambda: self.now,
        )
        defaults.update(kwargs)
        return CourseMarkdownSync(self._settings, lambda: list(paths), runner, **defaults)

    def _seed_marker(self, items: dict):
        self.marker.parent.mkdir(parents=True, exist_ok=True)
        self.marker.write_text(
            json.dumps(
                {
                    "version": 1,
                    "source_root": str(self.source),
                    "items": items,
                    "quota": {"day": self.now.date().isoformat(), "used": 10},
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def test_cached_incomplete_multimodal_page_repairs_and_completes_automatically(self):
        path = build_pdf(self.source / "10-提示工程.pdf", ("提示工程原则与思维链适用条件。",))
        relative = path.name
        source_hash = digest(path.read_bytes())
        fp = compilation_fingerprint(source_hash)
        # Seed a previously stuck manifest + cached malformed vision page response.
        source_id = digest(relative.encode())[:16]
        revision = digest((source_hash + CONTRACT + VISION_MODEL).encode())[:16]
        doc_dir = self.target / "90_Inbox" / "Documents" / source_id / revision
        resp_name = f"responses/page-0001-{digest(PAGE_PROMPT.encode())[:12]}.json"
        bad_payload = json.dumps(
            {"page": 1, "source_hash": source_hash, "model": VISION_MODEL, "response": "只有一段没有五栏标题的输出"},
            ensure_ascii=False,
        )
        resp_path = doc_dir / resp_name
        resp_path.parent.mkdir(parents=True, exist_ok=True)
        resp_path.write_text(bad_payload, encoding="utf-8")
        (doc_dir / "manifest.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "contract": CONTRACT,
                    "model": VISION_MODEL,
                    "source": relative,
                    "source_hash": source_hash,
                    "pages": {},
                    "outputs": {resp_name: digest(bad_payload.encode())},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        self._seed_marker(
            {
                relative: {
                    "fingerprint": fp,
                    "source_hash": source_hash,
                    "source_relative": relative,
                    "attempts": 8,
                    "status": "failed",
                    "text_ready": True,
                    "contract": CONTRACT,
                    "error": "多模态页面响应结构不完整；未将其标为完成。",
                    "auto_paused": True,
                    "diagnostic_checks": 3,
                    "diagnosis": {
                        "code": "requires_authorized_segmented_repair",
                        "reason": "既有恢复预算已耗尽；需显式有界分段修复。",
                        "next_action": "authorize_segmented_repair",
                        "automatic_allowed": False,
                        "attempts": 8,
                        "diagnostic_checks": 3,
                    },
                }
            }
        )
        calls = []

        def runner(model, system, content):
            calls.append((model, system))
            return knowledge_response(model, system, content)

        worker = self._worker([path], runner)
        worker.run_once()
        saved = json.loads(self.marker.read_text(encoding="utf-8"))["items"][relative]
        self.assertEqual("completed", saved["status"])
        self.assertFalse(saved.get("auto_paused"))
        self.assertEqual(bad_payload, resp_path.read_text(encoding="utf-8"), "Original cached response must stay intact.")
        self.assertTrue(any("未通过结构校验" in system for _, system in calls))

        # Re-run should be a zero-call no-op.
        before = len(calls)
        worker.run_once()
        self.assertEqual(before, len(calls))

    def test_stubborn_broken_vision_page_falls_back_honestly_to_native_text(self):
        path = build_pdf(self.source / "stubborn.pdf", ("Core formula and boundary conditions from native text.",))
        vision_calls = []

        def runner(model, system, content):
            if isinstance(content, list):
                vision_calls.append(system)
                return "仍然缺少必需二级标题"
            return knowledge_response(model, system, content)

        compiler = DocumentCompiler(runner, threading.Event(), auto_recovery=True, auto_execute_errors=True)
        note = compiler.compile(self.source, path, self.target)
        self.assertTrue(note.is_file())
        self.assertEqual(3, len(vision_calls), "Initial vision call + 2 bounded structural repairs.")
        page_md = (note.parent / "pages" / "page-0001.md").read_text(encoding="utf-8")
        self.assertIn("视觉模型多次返回结构不完整", page_md)
        self.assertIn("Core formula and boundary conditions from native text.", page_md)

    def test_retry_fallback_local_only_resumes_but_user_local_only_and_zip_bomb_stay_isolated(self):
        retry_pdf = build_pdf(self.source / "第7章_递归.pdf", ("递归定义与栈帧分析。",))
        user_pdf = build_pdf(self.source / "用户保留原文.pdf", ("用户手动选择仅保留原文。",))
        bomb_pdf = build_pdf(self.source / "压缩比异常.pdf", ("异常媒体。",))

        def make_entry(p: Path, extra: dict):
            sh = digest(p.read_bytes())
            return {
                "fingerprint": compilation_fingerprint(sh),
                "source_hash": sh,
                "source_relative": p.name,
                "status": "source_only",
                "text_ready": True,
                "contract": CONTRACT,
                "local_only": True,
                "auto_paused": True,
                "attempts": 2,
                **extra,
            }

        self._seed_marker(
            {
                retry_pdf.name: make_entry(
                    retry_pdf,
                    {
                        "error": "已达到本次 API 调用上限；已完成页面保留，下次增量续编。",
                        "last_recovery": {"action": "retry", "status": "source_only"},
                    },
                ),
                user_pdf.name: make_entry(
                    user_pdf,
                    {
                        "last_recovery": {"action": "local_text", "status": "completed"},
                    },
                ),
                bomb_pdf.name: make_entry(
                    bomb_pdf,
                    {
                        "error": "已恢复逐页文字。媒体压缩比异常，未解压，视觉编译暂停。",
                    },
                ),
            }
        )
        worker = self._worker([retry_pdf, user_pdf, bomb_pdf], knowledge_response)
        worker.run_once()
        items = json.loads(self.marker.read_text(encoding="utf-8"))["items"]
        self.assertEqual("completed", items[retry_pdf.name]["status"])
        self.assertFalse(items[retry_pdf.name].get("local_only"))
        self.assertEqual("source_only", items[user_pdf.name]["status"])
        self.assertTrue(items[user_pdf.name]["local_only"])
        self.assertEqual("source_only", items[bomb_pdf.name]["status"])
        self.assertTrue(items[bomb_pdf.name]["local_only"])

    def test_timeout_and_dashboard_error_auto_execute_while_manual_edit_and_402_stay_blocked(self):
        ok_pdf = build_pdf(self.source / "timeout_case.pdf", ("对偶理论与弱对偶定理。",))
        manual_pdf = build_pdf(self.source / "manual_case.pdf", ("人工编辑资料。",))
        pay_pdf = build_pdf(self.source / "payment_case.pdf", ("欠费测试资料。",))

        manual_mirror = self.target / "Courses" / (manual_pdf.name + ".md")
        manual_mirror.parent.mkdir(parents=True, exist_ok=True)
        manual_mirror.write_text("这是用户手工修改的笔记", encoding="utf-8")

        def base_item(p: Path, error: str):
            sh = digest(p.read_bytes())
            return {
                "fingerprint": compilation_fingerprint(sh),
                "source_hash": sh,
                "source_relative": p.name,
                "status": "failed",
                "text_ready": True,
                "contract": CONTRACT,
                "attempts": 5,
                "diagnostic_checks": 3,
                "auto_paused": True,
                "error": error,
            }

        self._seed_marker(
            {
                ok_pdf.name: base_item(ok_pdf, "AI 请求超时，请检查网络或稍后重试。"),
                manual_pdf.name: {**base_item(manual_pdf, "timeout"), "mirror_hash": "0" * 64},
                pay_pdf.name: base_item(pay_pdf, "HTTP 402 账户余额不足"),
            }
        )

        # First call raises transient DashboardError, second succeeds via fallback/retry!
        attempts = {"count": 0}

        def flaky_runner(model, system, content):
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise DashboardError("上游网关临时不可用", retryable=True)
            return knowledge_response(model, system, content)

        with patch.object(threading.Event, "wait", return_value=False):
            worker = self._worker([ok_pdf, manual_pdf, pay_pdf], flaky_runner)
            worker.run_once()

        items = json.loads(self.marker.read_text(encoding="utf-8"))["items"]
        self.assertEqual("completed", items[ok_pdf.name]["status"])
        self.assertEqual("这是用户手工修改的笔记", manual_mirror.read_text(encoding="utf-8"))
        self.assertEqual("failed", items[manual_pdf.name]["status"])
        self.assertEqual("failed", items[pay_pdf.name]["status"])
        self.assertTrue(items[pay_pdf.name].get("auto_paused"))

    def test_non_retryable_dashboard_error_stops_immediately(self):
        path = build_pdf(self.source / "cred.pdf", ("凭据错误测试。",))
        calls = []

        def cred_error(model, system, content):
            calls.append(model)
            raise DashboardError("AI 凭据无法读取", category="credential", retryable=False)

        compiler = DocumentCompiler(cred_error, threading.Event(), auto_recovery=True, auto_execute_errors=True)
        with self.assertRaises(Exception) as ctx:
            compiler.compile(self.source, path, self.target)
        self.assertEqual(1, len(calls))
        self.assertEqual("credential", getattr(ctx.exception, "category", ""))

    def test_manual_retry_hitting_max_calls_keeps_pending_for_auto_sync_instead_of_local_only(self):
        path = build_pdf(self.source / "long_deck.pdf", tuple(f"Slide {i} derivation and core theorem." for i in range(1, 15)))
        sh = digest(path.read_bytes())
        self._seed_marker(
            {
                path.name: {
                    "fingerprint": compilation_fingerprint(sh),
                    "source_hash": sh,
                    "source_relative": path.name,
                    "status": "failed",
                    "text_ready": True,
                    "contract": CONTRACT,
                    "attempts": 1,
                    "error": "AI 请求超时",
                }
            }
        )
        worker = self._worker([path], knowledge_response)
        worker._set(issue_items=[{"source_id": digest(path.name.encode())[:16], "status": "failed"}])
        worker.request_recovery(digest(path.name.encode())[:16], "retry", "req-long-deck-1")
        with patch("sjtu_learning_assistant.knowledge_documents.text_only_pages", return_value=set()):
            worker.run_once()
        item = json.loads(self.marker.read_text(encoding="utf-8"))["items"][path.name]
        self.assertEqual("pending", item["status"])
        self.assertFalse(item.get("local_only"))
        self.assertTrue(worker.status()["has_runnable"])
        self.assertEqual(1, worker._wait_seconds())

    def test_course_markdown_sync_wakes_fast_when_wiki_has_more_batches(self):
        pdf = build_pdf(self.source / "测试.pdf", ("Relational algebra core concepts.",))
        wiki_calls = []

        def fake_wiki(runner, cancelled, *, on_progress=None):
            wiki_calls.append(1)
            return {
                "status": "partial",
                "built": 0,
                "cached": 0,
                "failed": 0,
                "total_courses": 1,
                "published_courses": 1,
                "completed_courses": 0,
                "partial_courses": 1,
                "total_sources": 2,
                "covered_sources": 1,
                "pending_sources": 1,
                "catalog_complete": True,
                "has_more_batches": True,
                "issues": [],
            }

        sync = self._worker(
            [pdf],
            knowledge_response,
            interval=60,
            wiki_rebuilder=fake_wiki,
            wiki_progress=True,
            max_documents_per_cycle=10,
        )
        sync.run_once()
        self.assertEqual(1, len(wiki_calls))
        self.assertTrue(sync.status()["has_runnable"])
        self.assertEqual(1, sync._wait_seconds())

    def test_dashboard_service_enables_auto_execute_errors_for_sync_and_wiki(self):
        service = DashboardService.__new__(DashboardService)
        service._effective_settings = self._settings
        service._course_markdown_paths = lambda: []
        service._run_knowledge_compiler_ai = Mock()
        service._rebuild_course_wiki = Mock()
        service._recover_course_wiki = Mock()
        service._local_foundation_ready = Mock(return_value=False)
        service._migrate_course_archive = Mock(return_value={"status": "completed", "issues": []})
        service.engine = Mock()
        with patch.object(CourseMarkdownSync, "start"):
            service.start_course_markdown_sync()
        self.assertTrue(service._course_markdown_instance.auto_execute_errors)

        captured = {}
        fake_wiki = Mock()
        fake_wiki.recover_publications.return_value = {"recovered": 0, "issues": []}
        fake_wiki.refresh.return_value = {"built": 0, "cached": 0, "failed": 0, "issues": []}

        def capture_wiki(*args, **kwargs):
            captured.update(kwargs)
            return fake_wiki

        service._compiled_knowledge_service = Mock()
        with patch("sjtu_learning_assistant.knowledge_wiki.CourseWiki", side_effect=capture_wiki):
            DashboardService._rebuild_course_wiki(service, Mock(), lambda: False)
        self.assertTrue(captured.get("auto_execute_errors"))

    def test_dashboard_error_on_summary_deepseek_fallback_persists_valid_manifest_and_resumes(self):
        pdf = build_pdf(self.source / "summary_fallback.pdf", ("对偶理论与互补松弛条件。",))
        state = {"failed_once": False}

        def runner(model, system, content):
            if model == "deepseek-chat" and not state["failed_once"]:
                state["failed_once"] = True
                # Real DashboardError defaults to category="application", retryable=True!
                raise DashboardError("上游网关临时不可用")
            return knowledge_response(model, system, content)

        from sjtu_learning_assistant.knowledge_documents import CompilationDeferred

        with patch.object(threading.Event, "wait", return_value=False):
            c1 = DocumentCompiler(runner, threading.Event(), slice_calls=3, auto_recovery=True, auto_execute_errors=True)
            try:
                c1.compile(self.source, pdf, self.target)
            except CompilationDeferred:
                pass
        # Reloading manifest on resume must NOT raise DocumentTextError("课件模型备用记录损坏")!
        c2 = DocumentCompiler(knowledge_response, threading.Event(), auto_recovery=True, auto_execute_errors=True)
        note = c2.compile(self.source, pdf, self.target)
        self.assertTrue(note.is_file())
        manifest = json.loads((note.parent / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual("upstream_service", manifest["model_fallbacks"][0]["category"])

    def test_local_scan_limited_does_not_hard_block_large_checkpoint_under_auto_execute(self):
        pdf = build_pdf(self.source / "large_deck.pdf", ("大课件检查点超过64MiB仍应续编。",))
        with patch(
            "sjtu_learning_assistant.compilation_diagnostics.diagnose_source",
            return_value={
                "code": "local_scan_limited",
                "reason": "检查点过大，本地诊断已达到有界读取上限。",
                "next_action": "inspect_large_checkpoint",
                "automatic_allowed": False,
                "attempts": 0,
                "diagnostic_checks": 0,
            },
        ):
            worker = self._worker([pdf], knowledge_response)
            worker.run_once()
        saved = json.loads(self.marker.read_text(encoding="utf-8"))["items"][pdf.name]
        self.assertEqual("completed", saved["status"])
        self.assertFalse(saved.get("auto_paused"))

    def test_retained_oversize_reference_with_auto_paused_is_not_mutated_by_wakeup(self):
        (self.source / "参考书").mkdir(parents=True, exist_ok=True)
        pdf = build_pdf(self.source / "参考书" / "big_book.pdf", ("超大参考书。",))
        sh = digest(pdf.read_bytes())
        fp = compilation_fingerprint(sh)
        relative = pdf.relative_to(self.source).as_posix()
        self._seed_marker(
            {
                relative: {
                    "fingerprint": fp,
                    "source_hash": sh,
                    "source_relative": relative,
                    "status": "retained",
                    "text_ready": True,
                    "contract": CONTRACT,
                    "auto_paused": True,
                    "skipped_parts": ["oversize_reference_over_pages"],
                    "quality_status": "source-only",
                }
            }
        )
        with patch("sjtu_learning_assistant.course_markdown_sync.skipped_active_content", return_value=["oversize_reference_over_pages"]):
            worker = self._worker([pdf], knowledge_response)
            worker.run_once()
        saved = json.loads(self.marker.read_text(encoding="utf-8"))["items"][relative]
        self.assertEqual("retained", saved["status"])
        self.assertTrue(saved.get("auto_paused"))
        self.assertNotIn("auto_execute_version", saved)

    def test_empty_native_text_stubborn_vision_page_fallback_passes_summary_compilation(self):
        path = build_pdf(self.source / "scanned_only.pdf", (" ",))

        def runner(model, system, content):
            if isinstance(content, list):
                return "格式坏掉的视觉输出"
            return knowledge_response(model, system, content)

        compiler = DocumentCompiler(runner, threading.Event(), auto_recovery=True, auto_execute_errors=True)
        note = compiler.compile(self.source, path, self.target)
        self.assertTrue(note.is_file())
        page_md = (note.parent / "pages" / "page-0001.md").read_text(encoding="utf-8")
        self.assertIn("本页未提供", page_md)
        self.assertIn("视觉模型多次返回结构不完整", page_md)


class StaticPptxValueErrorSurfacingTests(static_fixtures.StaticTests):
    def test_compile_static_surfaces_real_summary_error_instead_of_generic_value_error(self):
        def reject_review(model, prompt, content):
            if "来源审校员" in prompt:
                return json.dumps({"approved": False, "issues": ["静态来源结论不一致"]})
            return self.runner(model, prompt, content)

        with self.assertRaises(DocumentTextError) as ctx:
            DocumentCompiler(reject_review, threading.Event(), static_pptx=True).compile(self.source, self.path, self.target)
        self.assertIn("精炼总结来源审校未通过", str(ctx.exception))
        self.assertNotIn("课件处理失败（ValueError）", str(ctx.exception))

    def test_compile_static_reserves_caveat_and_link_chars_within_5000_limit(self):
        calls = {"writer": 0}

        def near_limit_runner(model, prompt, content):
            if "来源审校员" in prompt:
                return json.dumps({"approved": True, "issues": []})
            calls["writer"] += 1
            base = json.loads(self.runner(model, prompt, content))
            if calls["writer"] == 1:
                # 4890 chars passes raw 5000 limit, but +152 static caveat/footer would exceed 5000!
                filler = "数据库恢复技术与日志前滚回滚核心结论 [课件 p.1]。" * 200
                base["markdown"] = ("## 课程主线\n" + filler)[:4840]
                return json.dumps(base, ensure_ascii=False)
            return json.dumps(base, ensure_ascii=False)

        note = DocumentCompiler(
            near_limit_runner,
            threading.Event(),
            auto_recovery=True,
            auto_execute_errors=True,
            static_pptx=True,
        ).compile(self.source, self.path, self.target)
        self.assertTrue(note.is_file())
        body = note.read_text(encoding="utf-8").split("---\n\n", 1)[1]
        self.assertLessEqual(len(body), 5000)
        self.assertGreaterEqual(calls["writer"], 2)


class AutoExecuteSummaryCompilerTests(unittest.TestCase):
    def test_exhausted_content_recovery_uses_auto_exec_fallback_model(self):
        cache = {}
        data = {"pages": [{"page": 1, "source_text": "线性规划标准型与对偶条件。"}], "topic_ids": []}
        draft = json.loads(knowledge_response("deepseek-chat", SUMMARY_PROMPT, json.dumps(data)))
        broken = {**draft, "topics": []}
        # Pre-seed exhausted legacy + automatic-patch-v2 + content-recovery-20261124 checkpoints.
        identity = hashlib.sha256((SUMMARY_PROMPT + json.dumps(data, ensure_ascii=False, sort_keys=True)).encode()).hexdigest()
        compiler = SummaryCompiler(Mock(), cache.get, cache.update, auto_recovery=True, auto_execute_errors=True)
        cache[compiler.prefix + "part.json-resume-v1-" + identity[:12] + ".json"] = json.dumps(
            {"input": identity, "step": 4, "draft": json.dumps(broken), "error": "精炼总结缺少完整主题结构。"}
        )

        models_called = []

        def request(model, prompt, content):
            models_called.append(model)
            if model == "deepseek-chat":
                return json.dumps({"topics": []})
            return json.dumps(draft, ensure_ascii=False)

        compiler.request = request
        result = compiler._saved("part.json", SUMMARY_PROMPT, data, lambda v: validate_summary(v, [1]))
        self.assertEqual(draft["topics"], result["topics"])
        self.assertIn("qwen3.8-27b", models_called)

    def test_part_failure_splits_multi_page_batch_and_merges_with_independent_review(self):
        cache = {}
        entries = [
            {"page": 1, "source_text": "第一页：树与二叉树定义。", "text": "树与二叉树定义。"},
            {"page": 2, "source_text": "第二页：二叉搜索树性质与复杂度。", "text": "二叉搜索树性质与复杂度。"},
        ]

        def request(model, prompt, content):
            payload = json.loads(content)
            if prompt.startswith(CONCISE_REVIEW_PROMPT):
                # Reject any combined 2-page part draft; approve single-page parts and split-merge!
                if "pages" in payload and len(payload["pages"]) == 2:
                    return json.dumps({"approved": False, "issues": ["合并两页内容过多导致遗漏细节"]})
                return json.dumps({"approved": True, "issues": []})
            return knowledge_response(model, prompt, content)

        compiler = SummaryCompiler(request, cache.get, cache.update, auto_recovery=True, auto_execute_errors=True)
        body, plan, report = compiler.compile(entries)
        self.assertIn("课程主线", body)
        self.assertEqual([1, 2], report["covered_pages"])
        self.assertEqual([1, 2], plan["covered_pages"])

    def test_merge_review_rejection_recovers_via_auto_review_round(self):
        cache = {}
        data = {
            "kind": "concise_course_summary",
            "input_summaries": [
                json.loads(knowledge_response("deepseek-chat", SUMMARY_PROMPT, json.dumps({"pages": [{"page": 1, "source_text": "主题一"}], "topic_ids": []})))
            ],
            "topic_ids": ["0:0:0"],
            "source_budget": {"source_chars": 500, "target_chars": 300},
        }
        review_count = {"n": 0}
        seen_models = []

        def request(model, prompt, content):
            seen_models.append((model, prompt.startswith(CONCISE_REVIEW_PROMPT)))
            if prompt.startswith(CONCISE_REVIEW_PROMPT):
                review_count["n"] += 1
                # Reject initial + normal repair + auto round 1; approve auto round 2 (qwen3.8-27b writer)!
                if review_count["n"] <= 3:
                    return json.dumps({"approved": False, "issues": ["第1页：需更准确表述适用条件"]})
                return json.dumps({"approved": True, "issues": []})
            return knowledge_response(model, prompt, content)

        compiler = SummaryCompiler(request, cache.get, cache.update, auto_recovery=True, auto_execute_errors=True)
        draft, review = compiler._summary("merge-0-0", data, [1], ["0:0:0"], always_review=True)
        self.assertTrue(review["approved"])
        self.assertEqual(4, review_count["n"])
        self.assertIn(("qwen3.8-27b", False), seen_models)

    def test_auto_review_retry_attempt_does_not_replay_cached_rejection(self):
        cache = {}
        data = {"pages": [{"page": 1, "source_text": "对偶规划与灵敏度分析。"}], "topic_ids": []}
        calls = {"writer": 0, "review": 0}

        def request(model, prompt, content):
            if prompt.startswith(CONCISE_REVIEW_PROMPT):
                calls["review"] += 1
                return json.dumps({"approved": False, "issues": ["第1页：需补充适用条件"]})
            calls["writer"] += 1
            return knowledge_response(model, prompt, content)

        first = SummaryCompiler(request, cache.get, cache.update, auto_recovery=True, auto_execute_errors=True)
        with self.assertRaises(ValueError):
            first._summary("part-retry", data, [1], [])
        first_calls = (calls["writer"], calls["review"])

        second = SummaryCompiler(
            request, cache.get, cache.update, auto_recovery=True, auto_execute_errors=True, retry_attempt=1
        )
        with self.assertRaises(ValueError):
            second._summary("part-retry", data, [1], [])
        # 新的重试轮次必须重新调用写作与审校，而不是 0 次调用回放旧拒绝缓存。
        self.assertGreater(calls["writer"], first_calls[0])
        self.assertGreater(calls["review"], first_calls[1])

    def test_auto_execute_recover_step2_requests_full_json_and_works_without_auto_recovery_flag(self):
        cache = {}
        data = {"pages": [{"page": 1, "source_text": "对偶规划与灵敏度分析。"}], "topic_ids": []}
        draft = json.loads(knowledge_response("deepseek-chat", SUMMARY_PROMPT, json.dumps(data)))
        qwen_prompts = []

        def request(model, prompt, content):
            if model == "qwen3.8-27b":
                qwen_prompts.append(prompt)
                if len(qwen_prompts) == 1:
                    return "{}"  # force step 2!
                return json.dumps(draft, ensure_ascii=False)
            return json.dumps({**draft, "topics": []})

        # Even with auto_recovery=False, auto_execute_errors=True must still recover via fallback model.
        compiler = SummaryCompiler(request, cache.get, cache.update, auto_recovery=False, auto_execute_errors=True)
        result = compiler._saved("part.json", SUMMARY_PROMPT, data, lambda v: validate_summary(v, [1]))
        self.assertEqual(draft["topics"], result["topics"])
        self.assertEqual(2, len(qwen_prompts))
        self.assertIn("完整JSON", qwen_prompts[1])
        self.assertNotIn("补丁字段", qwen_prompts[1])

    def test_four_way_merge_failure_binary_splits_and_succeeds(self):
        cache = {}
        entries = [
            {"page": i, "source_text": f"第{i}页核心内容 " + ("定义与推导。" * 4500), "text": f"第{i}页解读 " + ("推导。" * 4500)}
            for i in range(1, 5)
        ]

        def request(model, prompt, content):
            payload = json.loads(content)
            if prompt.startswith(CONCISE_REVIEW_PROMPT):
                if "input_summaries" in payload and len(payload["input_summaries"]) >= 3:
                    return json.dumps({"approved": False, "issues": ["四路合并遗漏关键条件"]})
                return json.dumps({"approved": True, "issues": []})
            return knowledge_response(model, prompt, content)

        compiler = SummaryCompiler(request, cache.get, cache.update, auto_recovery=True, auto_execute_errors=True)
        body, plan, report = compiler.compile(entries)
        self.assertIn("课程主线", body)
        self.assertEqual([1, 2, 3, 4], report["covered_pages"])

    def test_auto_review_round1_validation_failure_still_attempts_round2_fallback_model(self):
        cache = {}
        data = {
            "kind": "concise_course_summary",
            "input_summaries": [
                json.loads(knowledge_response("deepseek-chat", SUMMARY_PROMPT, json.dumps({"pages": [{"page": 1, "source_text": "主题一"}], "topic_ids": []})))
            ],
            "topic_ids": ["0:0:0"],
            "source_budget": {"source_chars": 500, "target_chars": 300},
        }
        reviews = {"n": 0}
        round2_seen = {"yes": False}

        def request(model, prompt, content):
            if prompt.startswith(CONCISE_REVIEW_PROMPT):
                reviews["n"] += 1
                if reviews["n"] <= 2:
                    return json.dumps({"approved": False, "issues": ["第1页：公式条件不完整"]})
                return json.dumps({"approved": True, "issues": []})
            payload = json.loads(content)
            if payload.get("auto_review_round") == 1:
                return "{invalid json"  # exhaust round 1 completely
            if payload.get("auto_review_round") == 2 and model == "qwen3.8-27b":
                round2_seen["yes"] = True
            return knowledge_response(model, prompt, content)

        compiler = SummaryCompiler(request, cache.get, cache.update, auto_recovery=True, auto_execute_errors=True)
        draft, review = compiler._summary("merge-0-0", data, [1], ["0:0:0"], always_review=True)
        self.assertTrue(review["approved"])
        self.assertTrue(round2_seen["yes"])


class AutoExecuteCourseWikiTests(unittest.TestCase):
    setUp = wiki_tests.KnowledgeWikiTests.setUp
    tearDown = wiki_tests.KnowledgeWikiTests.tearDown
    add = wiki_tests.KnowledgeWikiTests.add
    runner = wiki_tests.KnowledgeWikiTests.runner

    def _valid_wiki_response(self, model, system, content):
        data = json.loads(content)
        refs = [row["id"] for row in data["sources"]]
        if "draft" in data:
            return json.dumps({"approved": True, "covered_documents": refs, "issues": []}, ensure_ascii=False)
        concepts = [
            {
                "name": f"概念-{ref}",
                "aliases": [],
                "markdown": f"依据来源正文总结关键概念与条件 [source:{ref}]。",
                "source_ids": [ref],
            }
            for ref in refs
        ]
        return json.dumps(
            {
                "title": "课程知识地图",
                "overview": "课程主线覆盖全部来源 " + " ".join(f"[source:{ref}]" for ref in refs),
                "covered_documents": refs,
                "concepts": concepts,
                "relations": [],
            },
            ensure_ascii=False,
        )

    def test_failed_multi_source_batch_splits_and_publishes_all_sources(self):
        for n in range(3, 7):
            self.add(f"秋/数据库/课件/第{n}章.md", f"第{n}章数据库核心内容与索引规则。")
        wiki = CourseWiki(self.knowledge, None, batch_workers=2, batches_per_cycle=6, auto_execute_errors=True)
        group = next(g for g in wiki.snapshot() if g["term"] == "秋")
        self.assertEqual(6, len(group["ready"]))

        # Simulate a multi-source batch that fails review whenever len(sources) > 2,
        # forcing automatic split 6 -> 3 + 3 -> 1 + 2 + 1 + 2 -> all approved!
        def runner(model, system, content):
            data = json.loads(content)
            refs = [row["id"] for row in data["sources"]]
            if "draft" in data and len(refs) > 2:
                return json.dumps({"approved": False, "covered_documents": refs, "issues": ["来源过多导致论述笼统"]}, ensure_ascii=False)
            return self._valid_wiki_response(model, system, content)

        wiki.runner = runner
        # Cycle 1: 6-source batch fails semantic review -> marks has_more_batches=True
        r1 = wiki.refresh(only=group["id"])
        self.assertTrue(r1["has_more_batches"])
        self.assertEqual(0, r1["covered_sources"])
        old_batch_key = wiki._state()["courses"][group["id"]]["batches"][0]["cache_key"]
        old_batch_dir = self.target / "99_System" / "Wiki-Batches" / group["id"] / old_batch_key
        self.assertTrue(old_batch_dir.is_dir())

        # Cycle 2: splits 6 -> 3 + 3, both 3-source batches fail -> still splittable
        r2 = wiki.refresh(only=group["id"])
        self.assertTrue(r2["has_more_batches"])
        self.assertTrue(old_batch_dir.is_dir(), "Historical failed batch evidence directory must be preserved.")

        # Cycle 3: splits 3+3 -> 1+2+1+2, all 6 ready sources pass independent review and publish!
        # (Course has 7 total documents because KnowledgeWikiTests.setUp includes 1 pending doc.)
        r3 = wiki.refresh(only=group["id"])
        self.assertEqual("partial", r3["status"])
        self.assertEqual(0, r3["failed"])
        self.assertEqual(6, r3["covered_sources"])
        self.assertFalse(r3["has_more_batches"])

    def test_single_source_invalid_semantic_response_repairs_and_publishes(self):
        # Use a 1-source course so it cannot be resolved by splitting.
        self.add("春/算法/课件/第1章.md", "动态规划状态转移方程与边界条件。")
        wiki = CourseWiki(self.knowledge, None, batch_workers=1, auto_execute_errors=True)
        group = next(g for g in wiki.snapshot() if g["term"] == "春")
        self.assertEqual(1, len(group["ready"]))

        state = {"reviews": 0, "semantic_writes": 0, "struct_repairs": 0}

        def runner(model, system, content):
            data = json.loads(content)
            refs = [row["id"] for row in data["sources"]]
            if "draft" in data:
                state["reviews"] += 1
                if state["reviews"] == 1:
                    return json.dumps({"approved": False, "covered_documents": refs, "issues": ["缺少边界条件说明"]}, ensure_ascii=False)
                return json.dumps({"approved": True, "covered_documents": refs, "issues": []}, ensure_ascii=False)
            if system == SEMANTIC_REPAIR_PROMPT:
                state["semantic_writes"] += 1
                # Return unsafe markup (<T>) so semantic_response_valid fails!
                bad = json.loads(self._valid_wiki_response(model, system, content))
                bad["concepts"][0]["markdown"] = f"使用泛型 <T> 实现状态表 [source:{refs[0]}]。"
                return json.dumps(bad, ensure_ascii=False)
            if system == STRUCTURAL_REPAIR_PROMPT:
                state["struct_repairs"] += 1
                self.assertIn("尖括号", data["failure"])
                return self._valid_wiki_response(model, system, content)
            return self._valid_wiki_response(model, system, content)

        wiki.runner = runner
        result = wiki.refresh(only=group["id"])
        self.assertEqual("complete", result["status"])
        self.assertEqual(1, result["covered_sources"])
        self.assertEqual(1, state["semantic_writes"])
        self.assertEqual(1, state["struct_repairs"])

    def test_single_source_rejected_semantic_review_recovers_with_bounded_rounds(self):
        self.add("春/编译原理/课件/第1章.md", "词法分析与正则文法推导。")
        wiki = CourseWiki(self.knowledge, None, batch_workers=1, auto_execute_errors=True)
        group = next(g for g in wiki.snapshot() if g["term"] == "春")
        reviews = {"n": 0}
        semantic_models = []

        def runner(model, system, content):
            data = json.loads(content)
            refs = [row["id"] for row in data["sources"]]
            if "draft" in data:
                reviews["n"] += 1
                # Reject 1st review, 2nd (standard semantic repair), 3rd (auto round 1), approve 4th (auto round 2)!
                if reviews["n"] <= 3:
                    return json.dumps({"approved": False, "covered_documents": refs, "issues": ["需修正正则文法表述"]}, ensure_ascii=False)
                return json.dumps({"approved": True, "covered_documents": refs, "issues": []}, ensure_ascii=False)
            if system == SEMANTIC_REPAIR_PROMPT:
                semantic_models.append(model)
            return self._valid_wiki_response(model, system, content)

        wiki.runner = runner
        result = wiki.refresh(only=group["id"])
        self.assertEqual("complete", result["status"])
        self.assertEqual(4, reviews["n"])
        self.assertEqual(["deepseek-chat", "deepseek-chat", "qwen3.8-27b"], semantic_models)

    def test_permanent_garbage_terminates_cleanly_and_never_fakes_publication(self):
        self.add("春/测试/课件/第1章.md", "测试源正文。")
        wiki = CourseWiki(self.knowledge, lambda m, s, c: "{not valid json", batch_workers=1, auto_execute_errors=True)
        group = next(g for g in wiki.snapshot() if g["term"] == "春")
        calls = {"n": 0}

        def bad_runner(model, system, content):
            calls["n"] += 1
            return "{not valid json"

        wiki.runner = bad_runner
        r1 = wiki.refresh(only=group["id"])
        self.assertEqual("failed", r1["status"])
        self.assertEqual(0, r1["covered_sources"])
        self.assertEqual(5, calls["n"], "1 initial draft + 4 bounded structural repairs.")
        # Subsequent same-day refresh must not spin infinitely once repair budget is exhausted!
        r2 = wiki.refresh(only=group["id"])
        self.assertEqual("failed", r2["status"])
        self.assertEqual(5, calls["n"])
        self.assertFalse(r2["has_more_batches"])

    def test_recover_publications_never_splits_failed_batches(self):
        for n in range(3, 7):
            self.add(f"秋/数据库/课件/第{n}章.md", f"第{n}章数据库。")
        wiki = CourseWiki(self.knowledge, self._valid_wiki_response, batch_workers=1, auto_execute_errors=True)
        group = next(g for g in wiki.snapshot() if g["term"] == "秋")
        members = [item["id"] for item in group["ready"]]
        state = wiki._state()
        state["courses"][group["id"]] = {
            "fingerprint": "stale",
            "status": "failed",
            "batches": [
                {
                    "source_ids": members,
                    "cache_key": wiki._batch_key(group, members),
                    "status": "failed",
                    "error_category": "source_validation",
                    "error": "Wiki 自动结构修复已使用，未发布；保留来源与原响应。",
                }
            ],
        }
        wiki._persist(state)
        wiki.recover_publications(only=group["id"])
        after = wiki._state()["courses"][group["id"]]
        self.assertEqual(1, len(after["batches"]))

    def test_plan_batches_does_not_double_count_segments_when_computing_spare_splits(self):
        wiki = CourseWiki(self.knowledge, None, batch_workers=1, auto_execute_errors=True)
        fake_group = {
            "id": "g-seg",
            "term": "秋",
            "course": "长教材课",
            "ready": [
                {"id": "s1", "title": "s1", "citation": "c/1", "text": "a", "sha256": "1" * 64},
                {"id": "s2", "title": "s2", "citation": "c/2", "text": "b", "sha256": "2" * 64},
                {"id": "segdoc", "title": "seg", "citation": "c/seg", "text": "x" * 1000, "sha256": "3" * 64, "segment_count": 130},
            ],
        }
        old_batches = [
            {
                "source_ids": ["s1", "s2"],
                "cache_key": wiki._batch_key(fake_group, ["s1", "s2"]),
                "status": "failed",
                "error_category": "source_validation",
                "error": "Wiki 概念结构无效，未发布。",
            },
            *[
                {
                    "source_ids": ["segdoc"],
                    "segment": i,
                    "cache_key": wiki._batch_key(fake_group, ["segdoc"], i),
                    "status": "completed",
                }
                for i in range(130)
            ],
        ]
        planned = wiki._plan_batches(fake_group, {"batches": old_batches}, allow_split=True)
        non_seg = [b for b in planned if "segment" not in b]
        self.assertEqual(2, len(non_seg))
        self.assertEqual(132, len(planned))

    def test_large_repair_artifact_over_60k_wrapper_resumes_cleanly(self):
        self.add("春/大响应/课件/第1章.md", "动态规划核心原理。")
        wiki = CourseWiki(self.knowledge, None, batch_workers=1, auto_execute_errors=True)
        group = next(g for g in wiki.snapshot() if g["term"] == "春")
        sid = group["ready"][0]["id"]
        batch = {"source_ids": [sid], "cache_key": wiki._batch_key(group, [sid]), "status": "pending"}
        data, refs = wiki._model_sources(wiki._batch_group(group, batch))
        # 45k chars with quotes expands to >60k chars inside the JSON envelope.
        big_raw = '"x"' * 15000
        wiki.runner = lambda m, s, c: big_raw
        with self.assertRaises(Exception):
            wiki._structurally_repair_raw(group, batch, "{bad", data, set(refs), lambda: False, lambda b: None, prefix="p", count_key="c", limit=1)
        # Simulating resume from disk before checkpoint: must decode wrapper via json.loads (not 60k _model_json).
        batch["c"] = 0
        wiki.runner = Mock(side_effect=AssertionError("Must reuse saved artifact without re-calling model"))
        with self.assertRaises(Exception) as ctx:
            wiki._structurally_repair_raw(group, batch, "{bad", data, set(refs), lambda: False, lambda b: None, prefix="p", count_key="c", limit=1)
        self.assertIn("不是有效 JSON", str(ctx.exception))

    def test_unactionable_review_feedback_and_transient_dashboard_error_auto_recover(self):
        self.add("春/反馈恢复/课件/第1章.md", "关系代数与投影选择运算。")
        wiki = CourseWiki(self.knowledge, None, batch_workers=1, auto_execute_errors=True)
        group = next(g for g in wiki.snapshot() if g["term"] == "春")
        reviews = {"n": 0}

        def runner(model, system, content):
            data = json.loads(content)
            refs = [row["id"] for row in data["sources"]]
            if "draft" in data:
                reviews["n"] += 1
                if reviews["n"] == 1:
                    # Unactionable because of external URL in reviewer issue text!
                    return json.dumps({"approved": False, "covered_documents": refs, "issues": ["见 https://example.com 缺少说明"]}, ensure_ascii=False)
                return json.dumps({"approved": True, "covered_documents": refs, "issues": []}, ensure_ascii=False)
            return self._valid_wiki_response(model, system, content)

        wiki.runner = runner
        result = wiki.refresh(only=group["id"])
        self.assertEqual("complete", result["status"])
        self.assertEqual(1, result["covered_sources"])

        cat, _ = CourseWiki._failure(DashboardError("临时上游异常", retryable=True))
        self.assertEqual("upstream_service", cat)
        cat_nr, _ = CourseWiki._failure(DashboardError("凭据错误", category="credential", retryable=False))
        self.assertEqual("credential", cat_nr)

    def test_mixed_published_and_failed_legacy_course_splits_preserves_published_and_recovers(self):
        for n in range(1, 9):
            self.add(f"秋/混合课/课件/第{n}章.md", f"第{n}章知识点与定理条件。")
        wiki = CourseWiki(self.knowledge, self._valid_wiki_response, batch_workers=2, batches_per_cycle=6, auto_execute_errors=True)
        group = next(g for g in wiki.snapshot() if g["term"] == "秋" and g["course"] == "混合课")
        all_ready = [item["id"] for item in group["ready"]]
        # Build first 2 sources as a valid published batch, leave remaining 6 as a failed multi-source batch.
        b0_ids, b1_ids = all_ready[:2], all_ready[2:]
        b0 = {"source_ids": b0_ids, "cache_key": wiki._batch_key(group, b0_ids), "status": "pending"}
        data0, refs0 = wiki._model_sources(wiki._batch_group(group, b0))
        draft0 = json.loads(self._valid_wiki_response("deepseek-chat", WIKI_PROMPT, json.dumps(data0)))
        expanded0 = wiki._expand_references(draft0, refs0)
        wiki._cache_batch(group, b0, expanded0, {"approved": True, "covered_documents": b0_ids, "issues": []})
        b1 = {
            "source_ids": b1_ids,
            "cache_key": wiki._batch_key(group, b1_ids),
            "status": "failed",
            "error_category": "source_validation",
            "error": "Wiki 自动结构修复已使用，未发布；保留来源与原响应。",
            "repair_attempted": True,
            "repair_status": "completed",
            "repair_completed_count": 2,
        }
        state = wiki._state()
        state["courses"][group["id"]] = {
            "fingerprint": group["fingerprint"],
            "attempt": datetime.now(timezone.utc).date().isoformat(),
            "status": "failed",
            "build_revision": "reviewed-six-source-batches-v4",
            "batches": [b0, b1],
            "batch_count": 2,
        }
        wiki._persist(state)
        r = wiki.refresh(only=group["id"])
        self.assertEqual(0, r["failed"])
        self.assertEqual(len(all_ready), r["covered_sources"])
        # Published batch b0 must remain untouched and verified; b1 split into two completed batches.
        saved_batches = wiki._state()["courses"][group["id"]]["batches"]
        self.assertEqual(3, len(saved_batches))
        self.assertEqual(b0["cache_key"], saved_batches[0]["cache_key"])
        self.assertTrue(all(b["status"] == "completed" for b in saved_batches))
        # recover_publications stays read-only and valid afterwards
        rec = wiki.recover_publications(only=group["id"])
        self.assertEqual([], rec["issues"])


if __name__ == "__main__":
    unittest.main()
