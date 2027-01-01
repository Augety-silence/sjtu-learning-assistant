from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
from office_fixtures import build_pptx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from desktop_app import DesktopBridge
from sjtu_learning_assistant.agent_runtime import (
    AgentLoop,
    AgentPreset,
    AgentToolError,
    PresetError,
    PresetLoader,
    ReadOnlyToolRegistry,
)
from sjtu_learning_assistant.agent_runtime.loop import SYSTEM_MESSAGE_CHAR_BUDGET
from sjtu_learning_assistant.agent_runtime.tools import _clip, _hide_cut_url_tail, _redact_body
from sjtu_learning_assistant.ai_classifier import AIClassificationError, AIToolsUnsupportedError, OpenAIClassificationClient
from sjtu_learning_assistant.ai_attachments import AIManagedFileService
from sjtu_learning_assistant.database import create_database_engine, default_sqlite_url
from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
from sjtu_learning_assistant.local_settings import SettingsStore
from sjtu_learning_assistant.models import (
    AIAgentTrace,
    AIChatMessage,
    Announcement,
    Assignment,
    Course,
    CourseFile,
    Email,
    UnifiedItem,
)


ALL_TOOLS = (
    "list_courses",
    "search_course_files",
    "list_course_files",
    "get_deadlines",
    "search_messages",
    "get_message_detail",
    "get_material_tree",
)


def preset(*tools: str) -> AgentPreset:
    return AgentPreset("test", "测试", "测试", tuple(tools), "仅依据工具事实回答。")


class ScriptedClient:
    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    def chat_completion(self, messages, **kwargs):
        self.requests.append((messages, kwargs))
        return self.replies.pop(0)


class AgentRuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.engine = create_database_engine(default_sqlite_url(self.root / "app.db"))
        bootstrap_sqlite(self.engine)
        now = datetime.now(timezone.utc)
        with Session(self.engine) as session, session.begin():
            course = Course(source_id="course-1", name="安全课程", course_code="CS001", term_name="2026秋", raw_data={})
            session.add(course)
            session.flush()
            file = CourseFile(
                source_id="file-1",
                course_id=course.id,
                display_name="lecture.pdf",
                filename="lecture.pdf",
                size=100,
                local_path="/Users/private/archive/lecture.pdf",
                download_status="downloaded",
                is_active=True,
                last_seen_at=now,
                raw_data={},
            )
            assignment = Assignment(
                source_id="assignment-1",
                course_id=course.id,
                name="作业一",
                due_at=now + timedelta(days=2),
                is_active=True,
                last_seen_at=now,
                raw_data={"description": "完成习题"},
            )
            announcement = Announcement(
                source_id="announcement-1",
                course_id=course.id,
                title="考试公告",
                body="下周考试",
                posted_at=now,
                is_active=True,
                last_seen_at=now,
                raw_data={},
            )
            email = Email(
                source_id="mail:secret-account:1",
                subject="课程提醒",
                sender_name="teacher@example.com",
                sender_address="teacher@example.com",
                sent_at=now,
                body_preview="Bearer abc-secret",
                body_text="资料在 /Users/private/secret.txt token=top-secret",
                is_unread=True,
                raw_data={},
            )
            session.add_all((file, assignment, announcement, email))
            session.flush()
            session.add_all(
                (
                    UnifiedItem(source="canvas", item_type="assignment", source_id=assignment.source_id, course_id=course.id, assignment_id=assignment.id, title=assignment.name, occurred_at=now, due_at=assignment.due_at, is_active=True, raw_data={}),
                    UnifiedItem(source="canvas", item_type="announcement", source_id=announcement.source_id, course_id=course.id, announcement_id=announcement.id, title=announcement.title, occurred_at=now, is_active=True, raw_data={}),
                    UnifiedItem(source="email", item_type="email", source_id=email.source_id, email_id=email.id, title=email.subject, occurred_at=now, is_active=True, raw_data={}),
                )
            )
        self.registry = ReadOnlyToolRegistry(self.engine)

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temporary.cleanup()

    def _library_finish_case(self, action='reserve', *, receipt_changes=None, question=None,
                             extra_calls=None, steering=None, on_write=None, configuration_wait=None):
        calls = []
        receipt = dict(status='verified', verified=True, booking_id='5047981', date='2030-01-02',
                       start_time='10:00', end_time='10:30', seat='TEST-A-001',
                       source='library_platform_api', **{('reserved' if action == 'reserve' else 'cancelled'): True})
        receipt.update(receipt_changes or {})
        class Campus:
            def call(inner, operation, arguments, scope):
                calls.append(operation)
                if operation == 'library_query':
                    return dict(status='ready', verified=True, items=[], date='2030-01-02', complete_verified=True)
                self.assertEqual('library_' + action, operation)
                if on_write is not None:
                    on_write()
                return dict(proposal_id='web-fixture', target='campus_web', status='pending' if configuration_wait else 'applied',
                            execution={} if configuration_wait else receipt)
        tool = 'propose_campus_library_' + action
        args = dict(date='2030-01-02', start_time='10:00', end_time='10:30', seat='TEST-A-001') if action == 'reserve' else dict(booking_id='5047981')
        call = dict(id='write-1', type='function', function=dict(name=tool, arguments=json.dumps(args)))
        client = ScriptedClient([dict(content='正在处理预约。', tool_calls=[call, *(extra_calls or [])]),
                                 *[dict(content='模型后续摘要。', tool_calls=[]) for _ in range(6)]])
        registry = ReadOnlyToolRegistry(self.engine, campus_web=Campus(), config_scope='fixture-session')
        question = question or ('请帮我预约图书馆座位2030-01-02 10:00到10:30 TEST-A-001' if action == 'reserve'
                                else '请帮我取消图书馆座位预约5047981')
        result = AgentLoop(client, registry, preset('campus_library_query', tool)).run(
            [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0,
            steering_control=steering, configuration_wait=configuration_wait)
        return result, client, calls

    def test_verified_library_write_finishes_from_actual_receipt_without_second_model_request(self):
        for action in ('reserve', 'cancel'):
            with self.subTest(action=action):
                result, client, calls = self._library_finish_case(action)
                self.assertEqual('completed', result.status)
                self.assertEqual(1, len(client.requests))
                self.assertEqual(['library_' + action], calls)
                self.assertEqual(1, result.steps)
                for value in ('5047981', '2030-01-02', '10:00', '10:30', 'TEST-A-001'):
                    self.assertIn(value, result.content)
                self.assertLess(len(result.content), 120)
                self.assertNotIn('模型后续摘要', result.content)
                self.assertEqual('write-1', result.tool_runs[0]['call_id'])
                self.assertTrue(result.tool_runs[0]['result_summary']['verified'])
                self.assertTrue(result.tool_runs[0]['result_summary']['reserved' if action == 'reserve' else 'cancelled'])

    def test_library_short_finish_executes_remaining_same_round_read_and_keeps_both_runs(self):
        read = dict(id='read-1', type='function', function=dict(name='campus_library_query',
                    arguments=json.dumps(dict(action='bookings', date='2030-01-02'))))
        result, client, calls = self._library_finish_case(extra_calls=[read], question=(
            '帮我预约2030-01-02 10:00–10:30的图书馆座位TEST-A-001。'
            '先查我的预约，再核实这个座位是否可约。已授权这次预约，'
            '请直接完成并告诉我结果，保留原有预约。'))
        self.assertEqual(['library_reserve', 'library_query'], calls)
        self.assertEqual(1, len(client.requests))
        self.assertEqual(['write-1', 'read-1'], [row['call_id'] for row in result.tool_runs])
        self.assertEqual('completed', result.status)

    def test_library_confirmed_card_can_finish_from_returned_actual_execution(self):
        def accept(proposal):
            self.assertEqual('pending', proposal['status'])
            return dict(proposal, status='applied', execution=dict(status='verified', verified=True, reserved=True,
                booking_id='5047981', date='2030-01-02', start_time='10:00', end_time='10:30', seat='TEST-A-001'))
        result, client, _ = self._library_finish_case(configuration_wait=accept)
        self.assertEqual('completed', result.status)
        self.assertEqual(1, len(client.requests))
        self.assertTrue(result.tool_runs[0]['result_summary']['reserved'])

    def test_library_unverified_failed_or_awaiting_review_never_uses_short_success_finish(self):
        for change in (dict(status='unknown', verified=False, reserved=False),
                       dict(status='failed', verified=False, reserved=False),
                       dict(status='unknown', verified=True, reserved=True),
                       dict(status='verified', verified=True, reserved=False, submitted=True, business_status='awaiting_review'),
                       dict(status='verified', verified=True, reserved=True, business_status='awaiting_review')):
            with self.subTest(change=change):
                result, client, _ = self._library_finish_case(receipt_changes=change)
                self.assertGreater(len(client.requests), 1)
                self.assertFalse(result.content.startswith('已预约 '))

    def test_library_multiple_requested_targets_need_original_loop_to_continue(self):
        for question in ('请帮我预约图书馆两个座位',
                         '请帮我预约图书馆座位10:00到10:30以及11:00到11:30',
                         '请帮我预约图书馆TEST-A-001和TEST-A-002',
                         '请帮我预约图书馆座位并查询我的其他预约'):
            with self.subTest(question=question):
                _, client, _ = self._library_finish_case(question=question)
                self.assertGreater(len(client.requests), 1)

    def test_library_pending_supplement_after_success_is_applied_before_original_loop_finishes(self):
        from sjtu_learning_assistant.chat_steering import ChatSteeringInterrupt
        class Control:
            def __init__(inner):
                inner.pending = []; inner.applied = []; inner.sealed = False
            def has_pending(inner): return bool(inner.pending)
            def take_pending(inner):
                changes, inner.pending = inner.pending, []
                inner.applied.extend(changes)
                return changes
            def check_request(inner):
                if inner.pending: raise ChatSteeringInterrupt('补充已到达')
            def record_response(inner, response): pass
            def seal_if_idle(inner):
                if inner.pending: return False
                inner.sealed = True; return True
            def finish_pending(inner):
                inner.sealed = True
                return inner.take_pending()
        control = Control()
        def supplement():
            control.pending.append(dict(content='查看图书馆座位预约记录', request_id='supplement-1'))
        _, client, calls = self._library_finish_case(steering=control, on_write=supplement)
        self.assertEqual(1, calls.count('library_reserve'))
        self.assertGreater(len(client.requests), 1)
        self.assertEqual('supplement-1', control.applied[0]['request_id'])
        self.assertTrue(control.sealed)

    def test_library_supplement_at_sealing_boundary_prevents_early_finish(self):
        class Control:
            def __init__(inner): inner.pending=[]; inner.applied=[]; inner.first_seal=True
            def has_pending(inner): return bool(inner.pending)
            def take_pending(inner):
                changes,inner.pending=inner.pending,[];inner.applied.extend(changes);return changes
            def check_request(inner): pass
            def record_response(inner,response): pass
            def seal_if_idle(inner):
                if inner.first_seal:
                    inner.first_seal=False
                    inner.pending.append(dict(content='查看图书馆座位预约记录',request_id='late-supplement'))
                    return False
                return not inner.pending
            def finish_pending(inner): return inner.take_pending()
        control=Control()
        _,client,calls=self._library_finish_case(steering=control)
        self.assertEqual(1,calls.count('library_reserve'))
        self.assertGreater(len(client.requests),1)
        self.assertEqual('late-supplement',control.applied[0]['request_id'])

    def test_manifest_rejects_path_traversal_and_illegal_tools(self) -> None:
        preset_root = self.root / "manifest-case" / "agent_presets"
        (preset_root / "skills").mkdir(parents=True)
        (preset_root / "skills" / "ok.md").write_text("ok", encoding="utf-8")
        base = {"version": 1, "default_preset": "bad", "presets": [{"id": "bad", "name": "bad", "description": "bad", "skill": "../outside.md", "allowed_tools": []}]}
        (preset_root / "manifest.json").write_text(json.dumps(base), encoding="utf-8")
        with self.assertRaises(PresetError):
            PresetLoader(self.root / "manifest-case").load()
        base["presets"][0]["skill"] = "skills/ok.md"
        base["presets"][0]["allowed_tools"] = ["drop_database"]
        (preset_root / "manifest.json").write_text(json.dumps(base), encoding="utf-8")
        with self.assertRaisesRegex(PresetError, "非法工具"):
            PresetLoader(self.root / "manifest-case").load()

    def test_fixed_read_only_queries_validate_and_redact(self) -> None:
        courses = self.registry.execute("list_courses", {"limit": 5}, ALL_TOOLS).result
        self.assertEqual("course-1", courses["items"][0]["course_id"])
        files = self.registry.execute("search_course_files", {"query": "lecture", "limit": 5}, ALL_TOOLS).result
        encoded = json.dumps(files, ensure_ascii=False)
        self.assertIn("lecture.pdf", encoded)
        self.assertNotIn("/Users/", encoded)
        self.assertEqual("metadata_only", files["search_scope"])
        self.assertFalse(files["body_searched"])
        messages = self.registry.execute("search_messages", {"query": "课程", "kind": "email"}, ALL_TOOLS).result
        recent = self.registry.execute("search_messages", {"kind": "all", "limit": 10}, ALL_TOOLS).result
        self.assertGreaterEqual(recent["count"], 3)
        ref = messages["items"][0]["ref"]
        self.assertNotIn("secret-account", json.dumps(messages, ensure_ascii=False))
        detail = self.registry.execute("get_message_detail", {"kind": "email", "ref": ref}, ALL_TOOLS).result
        detail_text = json.dumps(detail, ensure_ascii=False)
        self.assertNotIn("abc-secret", detail_text)
        self.assertNotIn("top-secret", detail_text)
        self.assertNotIn("/Users/", detail_text)
        with self.assertRaises(AgentToolError) as invalid_tool_args:
            self.registry.execute("get_deadlines", {"limit": 999}, ALL_TOOLS)
        self.assertEqual("invalid_params", invalid_tool_args.exception.category)
        self.assertFalse(invalid_tool_args.exception.retryable)
        self.assertEqual(0, self.registry.execute("list_courses", {"query": "%"}, ALL_TOOLS).result["count"])

    def _body_registry(self):
        archive = self.root / "archive"
        original = archive / "term/course/lecture.pptx"
        original.parent.mkdir(parents=True, exist_ok=True)
        original.write_bytes(b"source")
        md = archive / "Knowledge Markdown/Courses/term/course/lecture.pptx.md"
        md.parent.mkdir(parents=True, exist_ok=True)
        md.write_text("# 目录\n评分说明见第26页\n" + "背景材料\n" * 3000 + "# 第26页\n评分：作业20%，期末55%\ntoken=DoNotExposeSecret\n", encoding="utf-8")
        marker = archive / "Knowledge Markdown/99_System/Course-Sync.json"
        marker.parent.mkdir(exist_ok=True)
        marker.write_text(json.dumps({"version":1,"source_root":str(archive),"items":{"term/course/lecture.pptx":{"status":"failed","text_ready":True}}}), encoding="utf-8")
        service = CompiledKnowledge(lambda: SimpleNamespace(archive_root=str(archive)), self.root / "projects.json",
                                    metadata=lambda: {"term/course/lecture.pptx":{"course_id":"course-1", "term_id":"term:30"}})
        return ReadOnlyToolRegistry(self.engine, compiled_knowledge=service)

    def test_filename_miss_in_followup_reads_scoped_md_late_body_with_trace(self):
        registry = self._body_registry()
        call = {"content":"", "tool_calls":[{"id":"metadata","type":"function","function":{"name":"search_course_files", "arguments":json.dumps({"query":"评分", "course_id":"course-1"})}}]}
        client = ScriptedClient([call, {"content":"已核验评分正文"}])
        selected = preset("search_course_files", "search_compiled_knowledge", "read_compiled_knowledge")
        events = []
        result = AgentLoop(client, registry, selected).run([
            {"role":"user","content":"中宏评分细则是咋样的"}, {"role":"assistant","content":"没有评分文件"}, {"role":"user","content":"再查查"}],
            user_text="再查查", max_tokens=500, temperature=0, event_callback=lambda kind, value: events.append((kind,value)))
        self.assertEqual("completed", result.status)
        self.assertEqual(["search_course_files", "search_compiled_knowledge", "read_compiled_knowledge", "read_compiled_knowledge"], [run["tool_name"] for run in result.tool_runs])
        requests = client.requests[-1][0]
        body = "\n".join(message.get("content", "") for message in requests if message["role"] == "tool")
        self.assertIn("期末55%", body)
        self.assertIn('"status":"failed"', body)
        self.assertNotIn("DoNotExposeSecret", body)
        calls = [call["id"] for m in requests for call in m.get("tool_calls", [])]
        self.assertEqual(calls, [m["tool_call_id"] for m in requests if m["role"] == "tool"])
        self.assertEqual(len(result.tool_runs), sum(kind == "tool" for kind, _ in events))

    def test_body_fallback_respects_permissions_and_does_not_expand_unscoped_query(self):
        for scope, allowed in (({"course_id":"course-1"}, ("search_course_files",)), ({}, ("search_course_files", "search_compiled_knowledge", "read_compiled_knowledge"))):
            with self.subTest(scope=scope):
                call = {"content":"", "tool_calls":[{"id":"metadata","type":"function","function":{"name":"search_course_files", "arguments":json.dumps({"query":"评分", **scope})}}]}
                result = AgentLoop(ScriptedClient([call, {"content":"边界明确"}]), self._body_registry(), preset(*allowed)).run([{ "role":"user", "content":"评分"}], user_text="评分", max_tokens=500, temperature=0)
                self.assertEqual(["search_course_files"], [run["tool_name"] for run in result.tool_runs])

    def test_scoped_body_tool_search_also_reads_real_context(self):
        call = {"content":"", "tool_calls":[{"id":"body","type":"function","function":{"name":"search_compiled_knowledge", "arguments":json.dumps({"query":"评分", "course_id":"course-1", "term_id":"term:30"})}}]}
        result = AgentLoop(ScriptedClient([call, {"content":"正文已读"}]), self._body_registry(), preset("search_compiled_knowledge", "read_compiled_knowledge")).run([{ "role":"user", "content":"评分"}], user_text="评分", max_tokens=500, temperature=0)
        self.assertEqual(["search_compiled_knowledge", "read_compiled_knowledge", "read_compiled_knowledge"], [run["tool_name"] for run in result.tool_runs])

    def test_followup_context_comes_from_user_not_previous_assistant_claim(self):
        messages = [{"role":"user", "content":"课程评分怎么构成"}, {"role":"assistant","content":"未经核验的错误结论"}, {"role":"user","content":"再查查"}]
        effective = AgentLoop._followup_question(messages, "再查查")
        self.assertIn("课程评分怎么构成", effective)
        self.assertNotIn("错误结论", effective)
        self.assertEqual("另一门课程", AgentLoop._followup_question(messages, "另一门课程"))

    def test_old_md_body_fallback_corresponds_to_original_page_and_keeps_read_status(self):
        registry = self._body_registry()
        registry.compiled_knowledge.metadata = lambda: {"term/course/lecture.pptx":{"course_id":"course-1", "course_file_source_id":"file-1"}}
        md = self.root / "archive/Knowledge Markdown/Courses/term/course/lecture.pptx.md"
        md.write_text("# 目录\n评分见原页\n" + "背景\n" * 1000 + "# 第 1 页\n评分：作业20%，期末55%\n",encoding="utf-8")
        original = self.root / "archive/term/course/lecture.pptx"
        build_pptx(original, extra={"ppt/slides/slide2.xml": '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>评分：作业20%，期末55%</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>'})
        with Session(self.engine) as session, session.begin():
            file = session.scalar(select(CourseFile).where(CourseFile.source_id == "file-1"))
            file.filename = file.display_name = "lecture.pptx"
            file.local_path = str(original)
        registry = ReadOnlyToolRegistry(self.engine, compiled_knowledge=registry.compiled_knowledge, course_file_resolver=lambda source_id: original)
        call = {"content":"", "tool_calls":[{"id":"body","type":"function","function":{"name":"search_compiled_knowledge", "arguments":json.dumps({"query":"评分 考核 成绩", "course_id":"course-1"})}}]}
        client = ScriptedClient([call, {"content":"已根据原课件核验"}])
        result = AgentLoop(client, registry, preset("search_compiled_knowledge", "read_compiled_knowledge", "read_course_file_text")).run([{ "role":"user", "content":"评分"}],user_text="评分",max_tokens=500,temperature=0)
        original_run = next(run for run in result.tool_runs if run["tool_name"] == "read_course_file_text")
        self.assertEqual("ready", original_run["result_summary"]["content_status"])
        self.assertEqual(1, original_run["result_summary"]["preview"]["version"])
        self.assertTrue(original_run["result_summary"]["preview"]["text"])
        self.assertEqual(1, original_run["result_summary"]["start_page"])
        read_run = next(run for run in result.tool_runs if run["tool_name"] == "read_compiled_knowledge")
        self.assertEqual("ok", read_run["result_summary"]["status"])
        self.assertEqual("ready", read_run["result_summary"]["read_status"])
        self.assertEqual("failed", read_run["result_summary"]["compilation_status"])

    def test_last_turn_reserves_grounded_answer_instead_of_endless_continuation(self):
        registry = self._body_registry()
        identity = registry.compiled_knowledge.search()["items"][0]["id"]
        call = {"content":"", "tool_calls":[{"id":"read","type":"function","function":{"name":"read_compiled_knowledge", "arguments":json.dumps({"document_id":identity})}}]}
        client = ScriptedClient([call, {"content":"仅根据已读部分回答"}])
        result = AgentLoop(client, registry, preset("read_compiled_knowledge"), max_steps=2).run([{ "role":"user", "content":"概括已读部分"}],user_text="概括已读部分",max_tokens=500,temperature=0)
        self.assertEqual("completed",result.status)
        self.assertEqual([], client.requests[-1][1]["tools"])
        self.assertIn("没有查证", client.requests[-1][0][-1]["content"])

    def test_body_fallback_deduplicates_queries_and_respects_context_message_and_time_budgets(self):
        registry = self._body_registry()
        loop = AgentLoop(ScriptedClient([]), registry, preset("search_course_files", "search_compiled_knowledge", "read_compiled_knowledge"), clock=lambda:10)
        requests = [("search_course_files", {"query":"评分","course_id":"course-1"}, {})] * 2
        state = {"calls":0,"queries":set(),"reads":[],"originals":set()}
        conversation, runs = [], []
        loop._knowledge_fallback(requests, conversation, runs, state, 10, None)
        self.assertEqual(1, sum(run["tool_name"] == "search_compiled_knowledge" for run in runs))
        from sjtu_learning_assistant.agent_runtime.loop import CONTEXT_CHAR_BUDGET
        for conversation, started in (([{"role":"user","content":"x" * CONTEXT_CHAR_BUDGET}],10), ([{"role":"user","content":"x"}] * 64,10), ([], -1000)):
            state = {"calls":0,"queries":set(),"reads":[],"originals":set()}
            runs = []
            loop._knowledge_fallback(requests, conversation, runs, state, started, None)
            self.assertEqual([],runs)

    def test_quoted_json_credentials_are_redacted_with_adjacent_chinese(self) -> None:
        text = '{"password":"two word secret","api_key":"key-secret"}密码：相邻秘密'
        clipped = _clip(text, 500)
        for secret in ("two word secret", "key-secret", "相邻秘密"):
            self.assertNotIn(secret, clipped)
        self.assertGreaterEqual(clipped.count("[已隐藏]"), 3)

    def test_url_credentials_with_long_password_are_redacted(self) -> None:
        secret = "s" * 2048
        source = f"https://student:{secret}@example.edu/private"

        self.assertEqual("[已隐藏]", _clip(source, 5000))
        body, truncated = _redact_body(source, 5000)
        self.assertEqual("[已隐藏]", body)
        self.assertFalse(truncated)

    def test_url_credentials_cover_empty_user_and_clipped_tail(self) -> None:
        self.assertEqual(
            "[已隐藏]",
            _clip("https://:secret" + chr(64) + "host.test/private", 500),
        )
        self.assertEqual(
            "预览 [已隐藏]",
            _hide_cut_url_tail("预览 https://student:secret"),
        )

    def test_email_detail_rejects_inactive_unified_item(self) -> None:
        result = self.registry.execute("search_messages", {"kind": "email"}, ALL_TOOLS).result
        ref = result["items"][0]["ref"]
        with Session(self.engine) as session, session.begin():
            row = session.scalar(select(UnifiedItem).where(UnifiedItem.email_id.is_not(None)))
            row.is_active = False
        with self.assertRaisesRegex(AgentToolError, "消息不存在"):
            self.registry.execute("get_message_detail", {"kind": "email", "ref": ref}, ALL_TOOLS)

    def test_attachment_tools_search_first_read_by_id_and_enforce_scope(self) -> None:
        first_source = self.root / "first.txt"
        first_source.write_text('{"password":"attachment-secret"} 量子计算课程重点 ' + "细节" * 3000, encoding="utf-8")
        second_source = self.root / "second.txt"
        second_source.write_text("不应越权读取", encoding="utf-8")
        files = AIManagedFileService(self.engine, archive_root=self.root / "archive")
        first = files.ingest(first_source)
        second = files.ingest(second_source)
        registry = ReadOnlyToolRegistry(
            self.engine,
            ai_file_service=files,
            attachment_ids=[first["id"]],
        )
        allowed = ("search_ai_attachments", "read_ai_attachment_text")

        definitions = registry.definitions(allowed)
        self.assertEqual(
            {"search_ai_attachments", "read_ai_attachment_text"},
            {item["function"]["name"] for item in definitions},
        )
        search = registry.execute(
            "search_ai_attachments", {"query": "量子计算"}, allowed
        ).result
        self.assertEqual([first["id"]], [item["id"] for item in search["items"]])
        self.assertNotIn("text", search["items"][0])
        read = registry.execute(
            "read_ai_attachment_text",
            {"attachment_id": first["id"], "max_chars": 100},
            allowed,
        ).result
        self.assertLessEqual(len(read["text"]), 100)
        self.assertTrue(read["truncated"])
        self.assertNotIn("attachment-secret", read["text"])
        with self.assertRaisesRegex(AgentToolError, "不属于本轮消息"):
            registry.execute(
                "read_ai_attachment_text", {"attachment_id": second["id"]}, allowed
            )
        with self.assertRaises(AgentToolError):
            registry.execute(
                "read_ai_attachment_text",
                {"attachment_id": first["id"], "path": "/tmp/private"},
                allowed,
            )

    def _course_pptx(self, source_id: str, *, local: bool = True) -> Path:
        path = build_pptx(
            self.root / f"{source_id}.pptx",
            extra={
                "ppt/slides/slide2.xml": (
                    '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree>'
                    "<p:sp><p:txBody><a:p><a:r><a:t>封面 token=slide-secret 资料在 /Users/private/a.txt</a:t></a:r></a:p>"
                    + "".join(f"<a:p><a:r><a:t>要点{index:03d}" + "甲" * 40 + "</a:t></a:r></a:p>" for index in range(30))
                    + "</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
                )
            },
        )
        with Session(self.engine) as session, session.begin():
            course = session.scalar(select(Course).where(Course.source_id == "course-1"))
            session.add(
                CourseFile(
                    source_id=source_id,
                    course_id=course.id,
                    display_name="第一章 导论.pptx",
                    filename="chapter1.pptx",
                    size=path.stat().st_size,
                    local_path=str(path) if local else None,
                    download_status="downloaded" if local else "pending",
                    is_active=True,
                    last_seen_at=datetime.now(timezone.utc),
                    raw_data={},
                )
            )
        return path

    def test_missing_course_file_is_downloaded_by_application_loader_and_cached(self) -> None:
        path = self._course_pptx("ppt-on-demand", local=False)
        downloads: list[str] = []

        def loader(source_id: str) -> Path:
            downloads.append(source_id)
            with Session(self.engine) as session, session.begin():
                file = session.scalar(select(CourseFile).where(CourseFile.source_id == source_id))
                file.local_path = str(path)
                file.download_status = "downloaded"
            return path

        registry = ReadOnlyToolRegistry(self.engine, course_file_loader=loader)
        allowed = ("read_course_file_text",)
        for page in (1, 2):
            result = registry.execute("read_course_file_text",
                                      {"source_id": "ppt-on-demand", "start_page": page}, allowed).result
            self.assertEqual("ready", result["status"])
            self.assertTrue(result["text"])
            self.assertNotIn(str(path), json.dumps(result, ensure_ascii=False))
        self.assertEqual(["ppt-on-demand"], downloads)
        with self.assertRaises(AgentToolError):
            registry.execute("read_course_file_text", {"source_id": "ppt-on-demand"}, ())
        with self.assertRaises(AgentToolError):
            registry.execute("read_course_file_text", {"source_id": "missing"}, allowed)
        self.assertEqual(["ppt-on-demand"], downloads)

    def test_course_file_text_tool_pages_redacts_and_never_returns_paths(self) -> None:
        path = self._course_pptx("ppt-1")
        self._course_pptx("ppt-remote", local=False)
        resolved: list[str] = []

        def resolver(source_id: str) -> Path:
            resolved.append(source_id)
            return path

        registry = ReadOnlyToolRegistry(self.engine, course_file_resolver=resolver)
        allowed = ("search_course_files", "read_course_file_text")
        self.assertIn(
            "read_course_file_text",
            {item["function"]["name"] for item in registry.definitions(allowed)},
        )

        first = registry.execute(
            "read_course_file_text", {"source_id": "ppt-1", "max_chars": 1000}, allowed
        ).result
        self.assertEqual(("ready", "pptx", "页", 2), (first["status"], first["format"], first["unit_label"], first["unit_count"]))
        self.assertEqual((1, 1, 2), (first["start_page"], first["end_page"], first["next_page"]))
        self.assertTrue(first["page_text_clipped"])
        self.assertTrue(first["text"].startswith("【第 1 页 / 共 2 页】\n封面"))
        self.assertNotIn("slide-secret", first["text"])
        self.assertNotIn("/Users/private", first["text"])
        self.assertLessEqual(len(json.dumps(first["text"], ensure_ascii=False)), 1000)

        summary = registry.execute(
            "read_course_file_text", {"source_id": "ppt-1", "max_chars": 1000}, allowed
        ).result_summary
        # 安全摘要带页码范围，执行详情可显示“已读第 1 页 / 共 2 页”。
        self.assertEqual(
            {"content_status": "ready", "start_page": 1, "end_page": 1, "next_page": 2, "unit_count": 2, "unit_label": "页"},
            {key: summary[key] for key in ("content_status", "start_page", "end_page", "next_page", "unit_count", "unit_label")},
        )
        second = registry.execute(
            "read_course_file_text", {"source_id": "ppt-1", "start_page": 2}, allowed
        ).result
        self.assertEqual((2, None), (second["end_page"], second["next_page"]))
        self.assertIn("[表格]\n概念 | 定义", second["text"])
        self.assertIn("[演讲者备注]", second["text"])
        self.assertEqual(1, second["embedded_image_count"])
        self.assertIn("Qwen", second["image_note"])
        encoded = json.dumps([first, second], ensure_ascii=False)
        self.assertNotIn(str(self.root), encoded)
        # 同一轮内重复读取复用解析结果，不再次解析文件路径。
        self.assertEqual(["ppt-1"], resolved)

        beyond = registry.execute(
            "read_course_file_text", {"source_id": "ppt-1", "start_page": 9}, allowed
        ).result
        self.assertEqual("out_of_range", beyond["status"])
        remote = registry.execute(
            "read_course_file_text", {"source_id": "ppt-remote"}, allowed
        ).result
        self.assertEqual("unavailable", remote["status"])
        with self.assertRaisesRegex(AgentToolError, "未找到"):
            registry.execute("read_course_file_text", {"source_id": "missing"}, allowed)
        for bad in ({"source_id": "ppt-1", "path": "/etc/passwd"}, {"source_id": "ppt-1", "max_chars": 20_000}, {"source_id": "ppt-1", "start_page": 0}):
            with self.assertRaises(AgentToolError):
                registry.execute("read_course_file_text", bad, allowed)

    def test_course_file_text_tool_maps_resolver_and_format_failures(self) -> None:
        self._course_pptx("ppt-escape")

        def escaped(_source_id: str) -> Path:
            raise RuntimeError("/Users/private/outside.pptx is outside archive")

        registry = ReadOnlyToolRegistry(self.engine, course_file_resolver=escaped)
        result = registry.execute(
            "read_course_file_text", {"source_id": "ppt-escape"}, ("read_course_file_text",)
        ).result
        self.assertEqual("unavailable", result["status"])
        self.assertNotIn("/Users/private", json.dumps(result, ensure_ascii=False))

        legacy = self.root / "legacy.ppt"
        legacy.write_bytes(b"\xd0\xcf\x11\xe0 legacy binary")
        with Session(self.engine) as session, session.begin():
            file = session.scalar(select(CourseFile).where(CourseFile.source_id == "ppt-escape"))
            file.display_name = "旧版课件.ppt"
        unsupported = ReadOnlyToolRegistry(
            self.engine, course_file_resolver=lambda _source_id: legacy
        ).execute(
            "read_course_file_text", {"source_id": "ppt-escape"}, ("read_course_file_text",)
        ).result
        self.assertEqual("unsupported", unsupported["status"])

    def test_course_file_text_tool_is_absent_without_controlled_resolver(self) -> None:
        self.assertNotIn("read_course_file_text", self.registry.names)
        with self.assertRaisesRegex(AgentToolError, "未知工具"):
            self.registry.execute(
                "read_course_file_text", {"source_id": "file-1"}, ("read_course_file_text",)
            )

    def test_deterministic_course_file_prefetch_without_model_tools(self) -> None:
        client = ScriptedClient([{"content": "找到课件。", "reasoning_content": None}])
        result = AgentLoop(client, self.registry, preset(*ALL_TOOLS)).run(
            [{"role": "user", "content": "有哪些课程资料和课件？"}],
            user_text="有哪些课程资料和课件？",
            max_tokens=500,
            temperature=0.2,
        )
        self.assertEqual("completed", result.status)
        self.assertIn("get_material_tree", [run["tool_name"] for run in result.tool_runs])
        request_text = json.dumps(client.requests[0][0], ensure_ascii=False)
        self.assertIn("lecture.pdf", request_text)

    def test_material_tree_prefetch_does_not_close_compiled_markdown_read_tools(self) -> None:
        identity = "a" * 32
        knowledge = SimpleNamespace(read=lambda **args: {"id": args["document_id"], "text": "正文证据：WHERE 对行过滤。", "status": "completed", "next_offset": None})
        registry = ReadOnlyToolRegistry(self.engine, compiled_knowledge=knowledge)
        call = {"content": "", "tool_calls": [{"id": "read-1", "type": "function", "function": {"name": "read_compiled_knowledge", "arguments": json.dumps({"document_id": identity})}}]}
        client = ScriptedClient([call, {"content": "已依据正文说明。", "tool_calls": []}])
        selected = preset("get_material_tree", "search_compiled_knowledge", "read_compiled_knowledge")
        result = AgentLoop(client, registry, selected).run([{"role": "user", "content": "这份课件里的 WHERE 是什么？"}], user_text="这份课件里的 WHERE 是什么？", max_tokens=500, temperature=0)
        names = {item["function"]["name"] for item in client.requests[0][1]["tools"]}
        self.assertIn("read_compiled_knowledge", names)
        self.assertIn("正文证据", json.dumps(client.requests[1][0], ensure_ascii=False))
        self.assertEqual(["get_material_tree", "read_compiled_knowledge"], [run["tool_name"] for run in result.tool_runs])

    def test_wiki_directory_does_not_count_as_concept_or_source_evidence(self) -> None:
        identity = "a" * 32
        knowledge = SimpleNamespace(
            wiki=lambda **args: {"items": [{"course": "数据库", "topics": [{"title": "选择运算", "aliases": ["过滤记录"]}], "documents": [{"id": identity, "title": "SQL.md"}]}], "count": 1, "truncated": False},
            read=lambda **args: {"id": args["document_id"], "text": "SQL 的 WHERE 从关系中选择满足条件的记录。", "status": "completed", "next_offset": None},
        )
        registry = ReadOnlyToolRegistry(self.engine, compiled_knowledge=knowledge)
        call = {"content": "", "tool_calls": [{"id": "read-1", "type": "function", "function": {"name": "read_compiled_knowledge", "arguments": json.dumps({"document_id": identity})}}]}
        client = ScriptedClient([call, {"content": "使用 WHERE。", "tool_calls": []}])
        selected = preset("browse_knowledge_wiki", "read_compiled_knowledge")
        result = AgentLoop(client, registry, selected, max_steps=2).run([{"role": "user", "content": "怎么只留下符合要求的记录？"}], user_text="怎么只留下符合要求的记录？", max_tokens=500, temperature=0)
        self.assertIn("过滤记录", json.dumps(client.requests[0][0], ensure_ascii=False))
        self.assertEqual("failed", result.status)
        self.assertIn("尚未读取原始 MD", result.content)
        self.assertNotIn("满足条件", json.dumps(client.requests[1][0], ensure_ascii=False))
        self.assertEqual(["browse_knowledge_wiki", "read_compiled_knowledge"], [run["tool_name"] for run in result.tool_runs])

    def test_unsupported_knowledge_tools_do_not_silently_answer_from_directory(self) -> None:
        class UnsupportedClient:
            def chat_completion(self, *args, **kwargs):
                raise AIToolsUnsupportedError("unsupported", category="unsupported_tools")
        registry = ReadOnlyToolRegistry(self.engine, compiled_knowledge=SimpleNamespace())
        with self.assertRaises(AIClassificationError) as raised:
            AgentLoop(UnsupportedClient(), registry, preset("read_compiled_knowledge", "search_compiled_knowledge")).run([{"role": "user", "content": "知识"}], user_text="知识", max_tokens=500, temperature=0)
        self.assertEqual("unsupported_tools", raised.exception.category)
        self.assertIn("本轮未", str(raised.exception))

    def test_custom_preset_all_tools_keeps_md_reading_within_client_limit(self) -> None:
        registry = ReadOnlyToolRegistry(self.engine, compiled_knowledge=SimpleNamespace(wiki=lambda **args: {"items": []}), workspace=SimpleNamespace(), course_file_resolver=lambda identity: self.root / identity)
        selected = preset(*sorted(registry.names))
        client = ScriptedClient([{"content": "未找到知识页。", "tool_calls": []}])
        AgentLoop(client, registry, selected).run([{"role": "user", "content": "知识"}], user_text="知识", max_tokens=500, temperature=0)
        sent = client.requests[0][1]["tools"]
        names = {item["function"]["name"] for item in sent}
        from sjtu_learning_assistant.ai_limits import MAX_CHAT_TOOL_DEFINITIONS
        self.assertLessEqual(len(sent), MAX_CHAT_TOOL_DEFINITIONS)
        self.assertIn("browse_knowledge_wiki", names)
        self.assertIn("read_compiled_knowledge", names)
        self.assertIn("list_compiled_knowledge", {item["function"]["name"] for item in registry.definitions(selected.allowed_tools)})

    def test_prefetch_uses_only_system_budget_left_after_caller_context(self) -> None:
        client = ScriptedClient([{"content": "已收到上下文。", "reasoning_content": None}])
        loop = AgentLoop(client, self.registry, preset(*ALL_TOOLS))
        base_system = loop.system_prompt + "\n\n" + loop._time_hint()
        caller_room = SYSTEM_MESSAGE_CHAR_BUDGET - len(base_system) - len("\n\n")
        caller_context = "CALLER_CONTEXT_SENTINEL " + "x" * (caller_room - 50 - 24)
        result = loop.run(
            [{"role": "system", "content": caller_context}, {"role": "user", "content": "有哪些课程？"}],
            user_text="有哪些课程？",
            max_tokens=500,
            temperature=0,
        )

        self.assertEqual("completed", result.status)
        request_messages = client.requests[0][0]
        system_messages = [item for item in request_messages if item["role"] == "system"]
        self.assertEqual(1, len(system_messages))
        system_content = system_messages[0]["content"]
        self.assertLessEqual(len(system_content), SYSTEM_MESSAGE_CHAR_BUDGET)
        self.assertTrue(system_content.endswith(caller_context))
        self.assertTrue(
            any(
                run["phase"] == "prefetch" and run["status"] == "ok"
                and run["result_summary"].get("context_included") is False
                for run in result.tool_runs
            )
        )
        self.assertTrue(
            client.requests[0][1]["tools"],
            "预取结果未收录时必须保留工具定义供模型补查",
        )

    def test_oversized_system_context_is_marked_and_bounded(self) -> None:
        client = ScriptedClient([{"content": "已收到上下文。", "reasoning_content": None}])
        result = AgentLoop(client, self.registry, preset("list_courses")).run(
            [
                {"role": "system", "content": "CALLER_CONTEXT_SENTINEL " + "x" * 15_000},
                {"role": "user", "content": "你好"},
            ],
            user_text="你好",
            max_tokens=500,
            temperature=0,
        )

        self.assertEqual("completed", result.status)
        system_messages = [item for item in client.requests[0][0] if item["role"] == "system"]
        self.assertEqual(1, len(system_messages))
        system_content = system_messages[0]["content"]
        self.assertLessEqual(len(system_content), SYSTEM_MESSAGE_CHAR_BUDGET)
        self.assertIn("上下文过长，已截断", system_content)

    def test_tool_runs_record_non_negative_duration_for_prefetch_and_model_calls(self) -> None:
        client = ScriptedClient(
            [
                {"content": "", "reasoning_content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "list_courses", "arguments": "{}"}}]},
                {"content": "完成。", "reasoning_content": None},
            ]
        )
        events: list[dict] = []
        result = AgentLoop(client, self.registry, preset(*ALL_TOOLS)).run(
            [{"role": "user", "content": "看看截止日期"}],
            user_text="看看截止日期",
            max_tokens=500,
            temperature=0.2,
            attachment_ids=[1],
            event_callback=lambda kind, payload: events.append(payload) if kind == "tool" else None,
        )
        self.assertTrue(result.tool_runs)
        for run in result.tool_runs:
            self.assertIsInstance(run["duration_ms"], int)
            self.assertGreaterEqual(run["duration_ms"], 0)
        self.assertEqual({"prefetch", "model"}, {run["phase"] for run in result.tool_runs})
        self.assertTrue(all("duration_ms" in event for event in events))

    def test_model_tool_calls_loop_and_reasoning(self) -> None:
        client = ScriptedClient(
            [
                {"content": "", "reasoning_content": "先查课程", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "list_courses", "arguments": "{\"limit\":2}"}}]},
                {"content": "共有一门课程。", "reasoning_content": "完成", "tool_calls": []},
            ]
        )
        result = AgentLoop(client, self.registry, preset("list_courses")).run(
            [{"role": "user", "content": "你好"}], user_text="你好", max_tokens=500, temperature=0
        )
        self.assertEqual(2, result.steps)
        self.assertEqual("共有一门课程。", result.content)
        self.assertIn("先查课程", result.reasoning_content or "")
        self.assertEqual("ok", result.tool_runs[0]["status"])
        self.assertTrue(any(message["role"] == "tool" for message in client.requests[1][0]))

    def test_tool_enabled_agent_uses_streaming_for_tool_and_final_answer(self) -> None:
        class StreamingClient:
            supports_streaming = True

            def __init__(inner_self):
                inner_self.requests = []
                inner_self.replies = [
                    {
                        "content": "",
                        "reasoning_content": None,
                        "tool_calls": [
                            {
                                "id": "c1",
                                "type": "function",
                                "function": {
                                    "name": "list_courses",
                                    "arguments": '{"limit":2}',
                                },
                            }
                        ],
                    },
                    {
                        "content": "共有一门课程。",
                        "reasoning_content": None,
                        "tool_calls": [],
                    },
                ]

            def chat_completion_stream(inner_self, messages, **kwargs):
                inner_self.requests.append((messages, kwargs))
                reply = inner_self.replies.pop(0)
                if reply["content"] and kwargs.get("on_delta"):
                    kwargs["on_delta"]("content", reply["content"])
                return reply

        client = StreamingClient()
        deltas = []
        result = AgentLoop(client, self.registry, preset("list_courses")).run(
            [{"role": "user", "content": "你好"}],
            user_text="你好",
            max_tokens=500,
            temperature=0,
            event_callback=lambda kind, payload: deltas.append((kind, payload)),
        )
        self.assertEqual("共有一门课程。", result.content)
        self.assertEqual(2, len(client.requests))
        self.assertTrue(client.requests[0][1]["tools"])
        self.assertEqual("auto", client.requests[0][1]["tool_choice"])
        self.assertIn(
            ("content_delta", {"delta": "共有一门课程。"}),
            deltas,
        )

    def test_public_progress_is_kept_between_tools_not_in_final_answer(self) -> None:
        class StreamingClient(ScriptedClient):
            supports_streaming = True

            def chat_completion_stream(inner_self, messages, **kwargs):
                reply = inner_self.chat_completion(messages, **kwargs)
                kwargs["on_delta"]("content", reply["content"])
                kwargs["on_delta"]("reasoning", "私有推理，不属于执行说明")
                return reply

        client = StreamingClient([
            {"content": "先读取课程列表。", "tool_calls": [{"id": "p1", "function": {"name": "list_courses", "arguments": '{"limit":2}'}}]},
            {"content": "再核对课程文件。", "tool_calls": [{"id": "p2", "function": {"name": "list_course_files", "arguments": '{"course_id":"course-1"}'}}]},
            {"content": "已找到一份课件。", "tool_calls": []},
        ])
        events = []
        result = AgentLoop(client, self.registry, preset("list_courses", "list_course_files")).run(
            [{"role": "user", "content": "你好"}], user_text="你好", max_tokens=500,
            temperature=0, event_callback=lambda kind, payload: events.append((kind, payload)),
        )
        self.assertEqual("已找到一份课件。", result.content)
        self.assertEqual(["先读取课程列表。", "再核对课程文件。"], [run["progress_text"] for run in result.tool_runs])
        self.assertEqual(["已找到一份课件。"], [payload["delta"] for kind, payload in events if kind == "content_delta"])
        self.assertNotIn("私有推理", json.dumps(result.tool_runs, ensure_ascii=False))
        final_start = next(index for index, event in enumerate(events) if event[0] == "answer_start")
        self.assertTrue(all(index < final_start for index, event in enumerate(events) if event[0] == "tool"))

    def test_identical_nonretryable_tool_failure_is_executed_only_once(self) -> None:
        from unittest.mock import patch

        client = ScriptedClient([
            {"content": "", "tool_calls": [{"id": str(index), "function": {"name": "list_courses", "arguments": '{"limit":2}'}}]}
            for index in range(2)
        ] + [{"content": "索引不可用，不能确认。", "tool_calls": []}])
        with patch.object(self.registry, "execute", side_effect=AgentToolError("索引不可用", category="knowledge_unavailable", retryable=False)) as execute:
            result = AgentLoop(client, self.registry, preset("list_courses")).run(
                [{"role": "user", "content": "你好"}], user_text="你好", max_tokens=500, temperature=0,
            )
        self.assertEqual(1, execute.call_count)
        self.assertEqual("duplicate_failure", result.tool_runs[1]["result_summary"]["category"])

    def test_multimodal_attachment_uses_non_streaming_completion(self) -> None:
        class MultimodalClient:
            supports_streaming = True

            def __init__(inner_self):
                inner_self.requests = []
                inner_self.stream_calls = 0

            def chat_completion(inner_self, messages, **kwargs):
                inner_self.requests.append((messages, kwargs))
                return {
                    "content": "图片内容已识别。",
                    "reasoning_content": None,
                    "tool_calls": [],
                }

            def chat_completion_stream(inner_self, messages, **kwargs):
                inner_self.stream_calls += 1
                raise AssertionError("图片请求不得使用交大接口不支持的 SSE 模式")

        client = MultimodalClient()
        result = AgentLoop(client, self.registry, preset("list_courses")).run(
            [
                {"role": "system", "content": "附件摘要"},
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": "data:image/jpeg;base64,YWJj"},
                        },
                        {"type": "text", "text": "描述图片"},
                    ],
                },
                {"role": "system", "content": "页面上下文"},
            ],
            user_text="描述图片",
            max_tokens=500,
            temperature=0,
            attachment_ids=[1],
        )
        self.assertEqual("图片内容已识别。", result.content)
        self.assertEqual(0, client.stream_calls)
        self.assertEqual(1, len(client.requests))
        request_messages = client.requests[0][0]
        self.assertEqual("system", request_messages[0]["role"])
        self.assertEqual(1, sum(item["role"] == "system" for item in request_messages))
        self.assertIn("附件摘要", request_messages[0]["content"])
        self.assertIn("页面上下文", request_messages[0]["content"])

    def test_text_attachment_can_keep_streaming_enabled(self) -> None:
        class TextAttachmentClient:
            supports_streaming = True

            def __init__(self):
                self.stream_calls = 0

            def chat_completion_stream(self, messages, **kwargs):
                self.stream_calls += 1
                return {"content": "文本附件已读取。", "tool_calls": []}

        client = TextAttachmentClient()
        result = AgentLoop(client, self.registry, preset("list_courses")).run(
            [{"role": "user", "content": "总结文本附件"}],
            user_text="总结文本附件",
            max_tokens=500,
            temperature=0,
            attachment_ids=[1],
        )
        self.assertEqual("文本附件已读取。", result.content)
        self.assertEqual(1, client.stream_calls)

    def test_truncated_answer_is_continued_automatically_and_joined(self) -> None:
        cut = {"tool_calls": [], "response_metadata": {"finish_reason": "length"}}
        client = ScriptedClient([
            {**cut, "content": "第一部分：背景"},
            {**cut, "content": "，第二部分：方法"},
            {"content": "，第三部分：结论。", "tool_calls": [], "response_metadata": {"finish_reason": "stop"}},
        ])
        events: list[tuple[str, dict]] = []
        result = AgentLoop(client, self.registry, preset("list_courses")).run(
            [{"role": "user", "content": "概览这份 PDF"}],
            user_text="概览这份 PDF",
            max_tokens=5,
            temperature=0,
            event_callback=lambda kind, payload: events.append((kind, payload)),
        )
        self.assertEqual("completed", result.status)
        self.assertEqual("第一部分：背景，第二部分：方法，第三部分：结论。", result.content)
        # 续写不占用工具步数。
        self.assertEqual(1, result.steps)
        self.assertEqual(3, len(client.requests))
        conversation = client.requests[-1][0]
        self.assertEqual(
            ["第一部分：背景", "，第二部分：方法"],
            [item["content"] for item in conversation if item["role"] == "assistant"],
        )
        prompts = [item for item in conversation if item["role"] == "user" and "从中断处直接接着写" in item["content"]]
        self.assertEqual(2, len(prompts))
        parts = [payload["part"] for kind, payload in events if kind == "status" and payload["state"] == "continuing"]
        self.assertEqual([2, 3], parts)

    def test_finish_reason_length_after_max_continuations_marks_answer_incomplete(self) -> None:
        cut = {"content": "段", "tool_calls": [], "response_metadata": {"finish_reason": "length"}}
        client = ScriptedClient([dict(cut) for _ in range(4)])
        result = AgentLoop(client, self.registry, preset("list_courses")).run(
            [{"role": "user", "content": "总结"}], user_text="总结", max_tokens=5, temperature=0
        )
        self.assertEqual("max_steps", result.status)
        self.assertTrue(result.content.startswith("段段段段"))
        self.assertIn("可以回复“继续”", result.content)
        self.assertEqual(4, len(client.requests))

    def test_truncated_tool_calls_are_not_executed_and_are_retried(self) -> None:
        cut = {
            "content": "准备写入",
            "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "list_courses", "arguments": "{}"}}],
            "response_metadata": {"finish_reason": "length"},
        }
        client = ScriptedClient([
            cut,
            {"content": "已精简完成。", "tool_calls": [], "response_metadata": {"finish_reason": "stop"}},
        ])
        result = AgentLoop(client, self.registry, preset("list_courses")).run(
            [{"role": "user", "content": "整理课程"}], user_text="整理课程", max_tokens=5, temperature=0
        )
        self.assertEqual("completed", result.status)
        self.assertEqual("准备写入已精简完成。", result.content)
        self.assertEqual([], [run for run in result.tool_runs if run.get("phase") == "model"])
        self.assertEqual(2, len(client.requests))
        second = client.requests[1][0]
        self.assertTrue(any("工具调用未执行" in str(m.get("content")) for m in second if m.get("role") == "user"))

    def test_truncated_empty_content_still_continues(self) -> None:
        cut = {"content": "", "tool_calls": [], "response_metadata": {"finish_reason": "length"}}
        client = ScriptedClient([
            cut,
            {"content": "精简答案。", "tool_calls": [], "response_metadata": {"finish_reason": "stop"}},
        ])
        result = AgentLoop(client, self.registry, preset("list_courses")).run(
            [{"role": "user", "content": "解释一下"}], user_text="解释一下", max_tokens=5, temperature=0
        )
        self.assertEqual("completed", result.status)
        self.assertEqual("精简答案。", result.content)
        self.assertEqual(2, len(client.requests))
        second = client.requests[1][0]
        self.assertTrue(any("没有返回正文" in str(m.get("content")) for m in second if m.get("role") == "user"))

    def test_tool_context_omission_is_reflected_in_trace(self) -> None:
        class LargeResultRegistry:
            def definitions(self, _allowed):
                return [{"type": "function", "function": {"name": "list_courses", "parameters": {"type": "object"}}}]

            def execute(self, name, arguments, allowed):
                from sjtu_learning_assistant.agent_runtime.tools import ToolExecution
                return ToolExecution(name, {"text": "课程"}, {}, {"status": "ok", "count": 1})

        call = {"content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "list_courses", "arguments": "{}"}}]}
        client = ScriptedClient([call, {"content": "已完成", "tool_calls": []}])
        history = [{"role": "user", "content": "甲" * 13_500} for _ in range(8)]
        result = AgentLoop(client, LargeResultRegistry(), preset("list_courses")).run(
            history, user_text="甲" * 13_500, max_tokens=100, temperature=0
        )
        self.assertEqual("max_steps", result.status)
        self.assertEqual((), result.tool_runs)
        self.assertEqual([], client.requests)

    def test_tool_exchange_never_exceeds_classifier_message_limit(self) -> None:
        calls = [{"id": f"c{i}", "type": "function", "function": {"name": "list_courses", "arguments": "{}"}} for i in range(16)]
        reply = {"content": "", "tool_calls": calls}
        client = ScriptedClient([reply, reply, {"content": "完成", "tool_calls": []}])
        history = [{"role": "user", "content": "历史消息"} for _ in range(40)]
        result = AgentLoop(client, self.registry, preset("list_courses")).run(
            history, user_text="现在查询", max_tokens=100, temperature=0
        )
        self.assertEqual("completed", result.status)
        self.assertLessEqual(max(len(request[0]) for request in client.requests), 64)
        self.assertTrue(any(run.get("result_summary", {}).get("category") == "context_limit" for run in result.tool_runs))

    def test_real_sse_client_streams_two_turn_tool_exchange_to_final_delta(self) -> None:
        requests = []
        first_response = "".join(
            [
                'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call-1",',
                '"type":"function","function":{"name":"list_courses","arguments":"{\\"limit\\":2}"}}]},',
                '"finish_reason":"tool_calls"}]}' + "\n\n",
                "data: [DONE]\n\n",
            ]
        )
        final_response = "".join(
            [
                'data: {"choices":[{"delta":{"content":"共有"},"finish_reason":null}]}\n\n',
                'data: {"choices":[{"delta":{"content":"一门课程。"},"finish_reason":"stop"}]}\n\n',
                "data: [DONE]\n\n",
            ]
        )

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(json.loads(request.content))
            body = first_response if len(requests) == 1 else final_response
            return httpx.Response(
                200,
                text=body,
                headers={"content-type": "text/event-stream"},
                request=request,
            )

        client = OpenAIClassificationClient(
            api_key="fake", model="qwen", transport=httpx.MockTransport(handler), limiter=lambda: None
        )
        deltas = []
        try:
            result = AgentLoop(client, self.registry, preset("list_courses")).run(
                [{"role": "user", "content": "你好"}],
                user_text="你好",
                max_tokens=500,
                temperature=0,
                event_callback=lambda kind, payload: deltas.append((kind, payload)),
            )
        finally:
            client.close()

        self.assertEqual("completed", result.status)
        self.assertEqual("共有一门课程。", result.content)
        self.assertEqual(2, len(requests))
        self.assertEqual("assistant", requests[1]["messages"][-2]["role"])
        self.assertEqual("call-1", requests[1]["messages"][-2]["tool_calls"][0]["id"])
        self.assertEqual("tool", requests[1]["messages"][-1]["role"])
        self.assertEqual("call-1", requests[1]["messages"][-1]["tool_call_id"])
        self.assertEqual("list_courses", requests[1]["messages"][-1]["name"])
        self.assertIn(("progress_delta", {"delta": "共有"}), deltas)
        self.assertIn(("answer_start", {}), deltas)
        self.assertIn(("content_delta", {"delta": "共有一门课程。"}), deltas)

    def test_stream_timeout_before_any_output_is_retried_with_status_events(self) -> None:
        attempts = []

        def handler(request: httpx.Request) -> httpx.Response:
            attempts.append(1)
            if len(attempts) == 1:
                # 网关建立连接后迟迟不返回任何数据 → 读超时。
                raise httpx.ReadTimeout("no data", request=request)
            return httpx.Response(
                200,
                text='data: {"choices":[{"delta":{"content":"概览完成。"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n',
                headers={"content-type": "text/event-stream"},
                request=request,
            )

        client = OpenAIClassificationClient(
            api_key="fake", model="qwen", transport=httpx.MockTransport(handler), limiter=lambda: None
        )
        events: list[tuple[str, dict]] = []
        sleeps: list[float] = []
        try:
            result = AgentLoop(
                client, self.registry, preset("list_courses"), sleeper=sleeps.append
            ).run(
                [{"role": "user", "content": "你好"}],
                user_text="你好",
                max_tokens=500,
                temperature=0,
                event_callback=lambda kind, payload: events.append((kind, payload)),
            )
        finally:
            client.close()
        self.assertEqual("completed", result.status)
        self.assertEqual("概览完成。", result.content)
        self.assertEqual(2, len(attempts))
        self.assertEqual([2.0], sleeps)
        statuses = [payload for kind, payload in events if kind == "status"]
        self.assertEqual(["model_call", "retrying", "model_call"], [item["state"] for item in statuses])
        self.assertEqual("模型长时间没有响应", statuses[1]["reason"])
        self.assertEqual((2, 3), (statuses[1]["attempt"], statuses[1]["max_attempts"]))

    def test_partial_stream_continues_from_anchor_without_replaying_prefix(self) -> None:
        anchor = '已经输出的背景与第一段结论。'
        class PartialClient:
            supports_streaming = True
            calls = 0
            def chat_completion_stream(inner, messages, **kwargs):
                inner.calls += 1
                if inner.calls == 1:
                    kwargs['on_delta']('content', anchor)
                    raise AIClassificationError('连接中断', category='network')
                self.assertFalse(kwargs['tools'])
                self.assertTrue(any(m['content'] == anchor for m in messages if m['role'] == 'assistant'))
                return dict(content=anchor+'以下是第二段。', tool_calls=[])
        client = PartialClient()
        result = AgentLoop(client, self.registry, preset('list_courses')).run(
            [{'role':'user','content':'你好'}], user_text='你好', max_tokens=500, temperature=0)
        self.assertEqual(('completed', anchor+'以下是第二段。', 2), (result.status, result.content, client.calls))

    def test_resumed_checkpoint_no_progress_never_executes_tools_or_loses_prefix(self):
        anchor = '第一阶段的结果已经明确。'
        for response, limit in ((dict(content=anchor, tool_calls=[]), 2),
                                (dict(content='', tool_calls=[{'function': {'name':'list_courses'}}]), 1)):
            checkpoints = []
            control = SimpleNamespace(output_resume={'text':anchor,'continuations':4},
                save_output_checkpoint=lambda text, **meta: checkpoints.append((text,meta['continuations'])),
                clear_output_checkpoint=lambda: checkpoints.append('cleared'),
                check_request=lambda:None)
            class GuardedClient(ScriptedClient):
                def chat_completion(self, *args, **kwargs):
                    # A process exiting inside the call must already see this attempt consumed.
                    self_test.assertEqual((anchor, 5 + len(self.requests)), checkpoints[-1])
                    return super().chat_completion(*args, **kwargs)
            self_test = self
            client = GuardedClient([response]*2)
            result = AgentLoop(client,self.registry,preset('list_courses')).run(
                [{'role':'user','content':'继续'}],user_text='继续',max_tokens=200,temperature=0,steering_control=control)
            self.assertEqual(limit, len(client.requests))
            self.assertFalse(any(options['tools'] for _,options in client.requests))
            self.assertEqual(1,result.content.count(anchor))
            self.assertNotEqual('completed',result.status)
            self.assertEqual((),result.tool_runs)
            self.assertEqual(bool(response['tool_calls']), checkpoints[-1] == 'cleared')

    def test_resumed_checkpoint_budget_refusal_returns_accumulated_answer(self):
        from sjtu_learning_assistant.ai_tasks import AIBudgetExceeded
        class NoBudget:
            def chat_completion(self,*args,**kwargs):
                raise AIBudgetExceeded('本任务已达到输出 Token 预算。')
        saved = []
        control = SimpleNamespace(output_resume={'text':'已接受的第一节。','continuations':3},
            save_output_checkpoint=lambda text, **meta: saved.append(text), check_request=lambda:None)
        result = AgentLoop(NoBudget(),self.registry,preset('list_courses')).run([],user_text='长篇解释',
            max_tokens=1000,temperature=0,steering_control=control)
        self.assertTrue(result.content.startswith('已接受的第一节。'))
        self.assertIn('预算',result.content)
        self.assertEqual('max_steps',result.status)

    def test_resumed_checkpoint_preserves_accepted_text_on_non_network_ai_error(self):
        anchor = '第一阶段已经确认的结论。'
        saved = []
        requests = []

        class RateLimitedClient:
            def chat_completion(self, messages, **kwargs):
                requests.append((messages, kwargs))
                raise AIClassificationError('AI 请求受限或配额不足，请稍后重试。', category='rate_limit_or_quota')

        control = SimpleNamespace(
            output_resume={'text': anchor, 'continuations': 2},
            save_output_checkpoint=lambda text, **meta: saved.append((text, meta['continuations'])),
            check_request=lambda: None,
        )
        result = AgentLoop(RateLimitedClient(), self.registry, preset('list_courses')).run(
            [{'role': 'user', 'content': '请详细解释课程要求'}],
            user_text='请详细解释课程要求',
            max_tokens=1000,
            temperature=0,
            steering_control=control,
        )
        self.assertTrue(result.content.startswith(anchor))
        self.assertIn('AI 请求受限', result.content)
        self.assertEqual('max_steps', result.status)
        self.assertEqual((), result.tool_runs)
        self.assertEqual(1, len(requests))
        self.assertFalse(requests[0][1]['tools'])
        self.assertEqual([(anchor, 3)], saved)

        empty_control = SimpleNamespace(
            output_resume={'text': '', 'continuations': 0,
                           'evidence': {'schema': 1, 'source': 'local_course_catalog', 'items': [{'name': 'CS001'}]}},
            save_output_checkpoint=lambda text, **meta: None,
            check_request=lambda: None,
        )
        with self.assertRaises(AIClassificationError):
            AgentLoop(RateLimitedClient(), self.registry, preset('list_courses')).run(
                [{'role': 'user', 'content': '列出课程'}],
                user_text='列出课程',
                max_tokens=1000,
                temperature=0,
                steering_control=empty_control,
            )

    def test_continuation_history_slice_trims_leading_assistant_messages(self):
        anchor = '这是已经生成的开头部分。'
        messages = []
        for i in range(4):
            messages.append({'role': 'user', 'content': f'用户问题 {i}'})
            messages.append({'role': 'assistant', 'content': f'助手回答 {i}'})
        messages.append({'role': 'user', 'content': '当前长篇问题'})
        client = ScriptedClient([{'content': anchor + '后续补充。', 'tool_calls': [],
                                  'response_metadata': {'finish_reason': 'stop'}}])
        control = SimpleNamespace(
            output_resume={'text': anchor, 'continuations': 1},
            save_output_checkpoint=lambda text, **meta: None,
            check_request=lambda: None,
        )
        result = AgentLoop(client, self.registry, preset('list_courses')).run(
            messages,
            user_text='当前长篇问题',
            max_tokens=500,
            temperature=0,
            steering_control=control,
        )
        self.assertEqual('completed', result.status)
        sent_messages = client.requests[0][0]
        self.assertEqual('system', sent_messages[0]['role'])
        self.assertEqual('user', sent_messages[1]['role'])
        self.assertEqual('用户问题 1', sent_messages[1]['content'])


    def test_non_retryable_and_exhausted_errors_surface_without_extra_calls(self) -> None:
        class FailingClient:
            supports_streaming = True

            def __init__(inner_self, category):
                inner_self.category = category
                inner_self.calls = 0

            def chat_completion_stream(inner_self, messages, **kwargs):
                inner_self.calls += 1
                raise AIClassificationError("失败", category=inner_self.category)

        auth = FailingClient("authentication")
        with self.assertRaises(AIClassificationError):
            AgentLoop(auth, self.registry, preset("list_courses"), sleeper=lambda _s: None).run(
                [{"role": "user", "content": "你好"}], user_text="你好", max_tokens=100, temperature=0
            )
        self.assertEqual(1, auth.calls)
        flaky = FailingClient("upstream_service")
        with self.assertRaises(AIClassificationError):
            AgentLoop(flaky, self.registry, preset("list_courses"), sleeper=lambda _s: None).run(
                [{"role": "user", "content": "你好"}], user_text="你好", max_tokens=100, temperature=0
            )
        self.assertEqual(3, flaky.calls)

    def test_unauthorized_tool_is_rejected(self) -> None:
        client = ScriptedClient(
            [
                {"content": "", "reasoning_content": None, "tool_calls": [{"id": "x", "type": "function", "function": {"name": "get_deadlines", "arguments": "{}"}}]},
                {"content": "无法调用未授权工具。", "reasoning_content": None, "tool_calls": []},
            ]
        )
        result = AgentLoop(client, self.registry, preset("list_courses")).run(
            [{"role": "user", "content": "你好"}], user_text="你好", max_tokens=500, temperature=0
        )
        self.assertEqual("rejected", result.tool_runs[0]["status"])
        self.assertIn("未授权", json.dumps(client.requests[1][0], ensure_ascii=False))

    def test_openai_client_sends_and_parses_tool_calls(self) -> None:
        seen = []

        def handler(request):
            seen.append(json.loads(request.content))
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": None, "reasoning_content": "查数据", "tool_calls": [{"id": "call-1", "type": "function", "function": {"name": "list_courses", "arguments": "{}"}}]}}]},
                request=request,
            )

        client = OpenAIClassificationClient(
            api_key="fake",
            model="qwen",
            transport=httpx.MockTransport(handler),
            limiter=lambda: None,
        )
        definitions = self.registry.definitions(("list_courses",))
        result = client.chat_completion(
            [{"role": "user", "content": "课程"}],
            tools=definitions,
            tool_choice="auto",
        )
        client.close()
        self.assertEqual("list_courses", result["tool_calls"][0]["function"]["name"])
        self.assertEqual("查数据", result["reasoning_content"])
        self.assertEqual(definitions, seen[0]["tools"])
        self.assertEqual("auto", seen[0]["tool_choice"])

    def test_long_thread_extends_when_each_round_makes_new_progress(self) -> None:
        with Session(self.engine) as session, session.begin():
            course_id = session.scalar(select(Course.id).where(Course.source_id == 'course-1'))
            for i in range(7):
                session.add(CourseFile(source_id=f'progress-{i}', course_id=course_id,
                                       display_name=f'主题{i}.pdf', is_active=True, raw_data={},
                                       last_seen_at=datetime.now(timezone.utc)))
        calls = [{"content": "", "reasoning_content": None, "tool_calls": [
            {"id": f"q{i}", "type": "function", "function": {
                "name": "search_course_files", "arguments": json.dumps({"query": f"主题{i}", "limit": 1})}}]}
            for i in range(7)]
        client = ScriptedClient([*calls, {"content": "已汇总七个主题。", "tool_calls": []}])
        events: list[tuple[str, dict]] = []
        result = AgentLoop(client, self.registry, preset("search_course_files")).run(
            [{"role": "user", "content": "依次检索全部主题并汇总"}], user_text="依次检索全部主题并汇总",
            max_tokens=500, temperature=0,
            event_callback=lambda kind, payload: events.append((kind, payload)),
        )
        self.assertEqual("completed", result.status)
        self.assertEqual("已汇总七个主题。", result.content)
        self.assertEqual(8, result.steps)
        self.assertEqual(8, len(client.requests))
        extended = [payload for kind, payload in events if kind == "status" and payload.get("state") == "long_thread"]
        self.assertTrue(extended and extended[0]["step_limit"] > 6)

    def test_long_thread_does_not_extend_on_distinct_empty_queries(self) -> None:
        calls = [{"content": "", "tool_calls": [{"id": f"empty{i}", "type": "function", "function": {
            "name": "search_course_files", "arguments": json.dumps({"query": f"没有这个标题{i}"})}}]}
            for i in range(5)]
        client = ScriptedClient([*calls, {"content": "未检索到资料。", "tool_calls": []}])
        events = []
        result = AgentLoop(client, self.registry, preset("search_course_files")).run(
            [{"role": "user", "content": "依次检索全部主题并汇总"}], user_text="依次检索全部主题并汇总",
            max_tokens=500, temperature=0, event_callback=lambda kind, payload: events.append((kind, payload)),
        )
        self.assertEqual(6, result.steps)
        self.assertFalse(any(payload.get('state') == 'long_thread' for kind, payload in events if kind == 'status'))

    def test_max_steps_is_bounded(self) -> None:
        call = {"content": "", "reasoning_content": None, "tool_calls": [{"id": "x", "type": "function", "function": {"name": "list_courses", "arguments": "{}"}}]}
        client = ScriptedClient([call for _ in range(6)])
        result = AgentLoop(client, self.registry, preset("list_courses")).run(
            [{"role": "user", "content": "你好"}], user_text="你好", max_tokens=500, temperature=0
        )
        self.assertEqual("max_steps", result.status)
        self.assertEqual(6, result.steps)
        self.assertEqual(6, len(client.requests))


class TraceAndBridgeTests(unittest.TestCase):
    class Client:
        def __init__(self, **_kwargs):
            pass

        def chat_completion(self, _messages, **_kwargs):
            return {"content": "已根据本地资料回答。", "reasoning_content": "安全推理", "tool_calls": []}

        def close(self):
            pass

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        self.engine = create_database_engine(default_sqlite_url(root / "app.db"))
        bootstrap_sqlite(self.engine)
        settings = SettingsStore(root / "settings.json")
        settings.update({"ai_key_saved": True})
        self.service = DashboardService(self.engine, archive_root=root / "archive", settings_store=settings, ai_key_loader=lambda: "key", ai_client_factory=self.Client)

    def tearDown(self) -> None:
        self.service.close()
        self.engine.dispose()
        self.temporary.cleanup()

    def test_trace_persistence_history_and_cascade(self) -> None:
        chat = self.service.ai_chat_new("auto", "standard", "general")
        sent = self.service.ai_chat_send(chat["id"], "请列出课程资料", preset_id="general")
        self.assertEqual(sent["trace"]["id"], sent["assistant_message"]["trace_id"])
        restored = self.service.ai_chat_session(chat["id"])
        self.assertEqual("general", restored["preset_id"])
        self.assertEqual(1, len(restored["traces"]))
        self.assertEqual(restored["traces"][0]["tool_runs"], restored["messages"][1]["tool_runs"])
        self.service.ai_chat_delete(chat["id"])
        with Session(self.engine) as session:
            self.assertEqual(0, session.scalar(select(func.count(AIAgentTrace.id))))
            self.assertEqual(0, session.scalar(select(func.count(AIChatMessage.id))))

    def test_bridge_preset_payload_contract(self) -> None:
        class Service:
            def ai_presets(self):
                return {"default_preset_id": "general", "items": []}

            def ai_chat_new(self, model, depth, preset_id):
                return {"model": model, "depth": depth, "preset_id": preset_id}

            def ai_chat_send(self, session_id, content, model, depth, preset_id):
                return {"session_id": session_id, "content": content, "model": model, "depth": depth, "preset_id": preset_id}

        bridge = DesktopBridge(Service())
        self.assertTrue(bridge.invoke("ai_presets", {})["ok"])
        payload = {"session_id": "12345678-1234-1234-1234-123456789012", "content": "你好", "model": "auto", "thinking_depth": "deep", "preset_id": "review-planner"}
        response = bridge.invoke("ai_chat_send", payload)
        self.assertTrue(response["ok"])
        self.assertEqual("review-planner", response["data"]["preset_id"])
        self.assertFalse(bridge.invoke("ai_chat_send", {**payload, "preset_id": "../bad"})["ok"])

    def test_bridge_accepts_attachment_ids_and_rejects_extra_or_invalid_fields(self) -> None:
        class Service:
            def ai_chat_send(self, session_id, content, model, depth, preset_id, attachment_ids):
                return {
                    "session_id": session_id,
                    "content": content,
                    "model": model,
                    "depth": depth,
                    "preset_id": preset_id,
                    "attachment_ids": attachment_ids,
                }

        bridge = DesktopBridge(Service())
        payload = {
            "session_id": "12345678-1234-1234-1234-123456789012",
            "content": "读取附件",
            "attachment_ids": [3, 3, 5],
        }
        response = bridge.invoke("ai_chat_send", payload)
        self.assertTrue(response["ok"])
        self.assertEqual([3, 5], response["data"]["attachment_ids"])
        self.assertFalse(bridge.invoke("ai_chat_send", {**payload, "attachment_ids": [True]})["ok"])
        self.assertFalse(bridge.invoke("ai_chat_send", {**payload, "path": "/tmp/a"})["ok"])


if __name__ == "__main__":
    unittest.main()
