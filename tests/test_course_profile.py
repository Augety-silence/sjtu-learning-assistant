"""通用课程基础信息档案（CourseProfile）的提取、持久化、Wiki 联动、Agent 路由与 MCP 回归测试。"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from sjtu_learning_assistant.agent_runtime import AgentLoop, AgentPreset, ReadOnlyToolRegistry
from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge, CompiledKnowledgeError
from sjtu_learning_assistant.course_markdown_sync import CourseMarkdownSync
from sjtu_learning_assistant.course_profile import (
    PROFILE_CONTRACT,
    PROFILE_MANIFEST_PATH,
    CourseProfileStore,
    course_profile_question,
    course_profile_section,
)
from sjtu_learning_assistant.knowledge_wiki import CourseWiki
from sjtu_learning_assistant.mcp_server import KNOWLEDGE_TOOLS, MCPServer
from sjtu_learning_assistant.models import Announcement, Base, Course, TimetableCourse, TimetableSession


def _make_engine(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    return engine


def _seed_course_archive(tmp_path: Path, engine):
    """构造含原页提取、摘要 MD、噪音论文/教科书备注、课程公告与课表的隔离测试库。"""
    archive = tmp_path / "archive"
    km = archive / "Knowledge Markdown"

    with Session(engine) as session:
        c1 = Course(
            source_id="95026",
            name="市场调研分析",
            course_code="BUSS3530",
            term_name="2026-2027 Fall",
            raw_data={"term": {"id": 30, "name": "2026-2027 Fall"}},
        )
        c2 = Course(
            source_id="95040",
            name="文本分析与大模型",
            course_code="MGTS3605",
            term_name="2026-2027 Fall",
            raw_data={"term": {"id": 30, "name": "2026-2027 Fall"}},
        )
        c3 = Course(
            source_id="95027",
            name="数据库原理与系统",
            course_code="MGTS3501",
            term_name="2026-2027 Fall",
            raw_data={"term": {"id": 30, "name": "2026-2027 Fall"}},
        )
        session.add_all([c1, c2, c3])
        session.flush()
        session.add(Announcement(
            source_id="ann-db-room",
            course_id=c3.id,
            title="上课地点",
            body="<p>每周五的机房课上课地点：电信群楼4-204</p>",
            is_active=True,
            last_seen_at=datetime.now(timezone.utc),
            raw_data={},
        ))
        tt_course = TimetableCourse(
            source="test",
            source_id="tt-95027",
            course_code="MGTS3501",
            course_name="数据库原理与系统",
            term="2026-2027 Fall",
            mapping_status="mapped",
            raw_data={},
        )
        session.add(tt_course)
        session.flush()
        session.add(TimetableSession(
            timetable_course_id=tt_course.id,
            source_id="tts-1",
            week=1,
            day=3,
            period=1,
            duration=2,
            start_at=datetime(2026, 9, 16, 8, 0, tzinfo=timezone.utc),
            finish_at=datetime(2026, 9, 16, 9, 40, tzinfo=timezone.utc),
            classroom="上院 203",
            raw_data={},
        ))
        session.commit()

    # 1. 市场调研分析：摘要 MD 丢掉了邮箱，但 90_Inbox 原始页提取完整保留
    rel1 = "2026-2027 Fall/市场调研分析/Intro_En.pdf"
    (archive / rel1).parent.mkdir(parents=True, exist_ok=True)
    (archive / rel1).write_bytes(b"%PDF-1.4 dummy")
    mirror1 = km / "Courses" / (rel1 + ".md")
    mirror1.parent.mkdir(parents=True, exist_ok=True)
    mirror1.write_text(
        "---\n"
        "type: course-document\n"
        f'source: "{rel1}"\n'
        "converted_by: libreoffice-pdfium-qwen\n"
        "contract: course-summary-v1\n"
        "---\n\n"
        "# 市场营销研究课程导论\n\n"
        "课程由史正煜老师主讲，助教为任雯琦。微信群入群密码：2026，群昵称需改为真实姓名+SID [课件 p.5]。\n",
        encoding="utf-8",
    )
    doc1_dir = km / "90_Inbox/Documents/doc1/hash1"
    (doc1_dir / "pages").mkdir(parents=True, exist_ok=True)
    (doc1_dir / "document.md").write_text("# doc1\n", encoding="utf-8")
    (doc1_dir / "pages/page-0002.md").write_text(
        "---\ntype: slide\npage: 2\n---\n\n# 第 2 页\n\n## 原始提取\n"
        "Marketing Research\n"
        "•Instructor\n"
        "•Shi Zhengyu (May) 史正煜\n"
        "•Email: zyshi05@sjtu.edu.cn\n"
        "•Phone: 52301263\n"
        "•Address: Room B1408, Antai Building, Xuhui Campus\n"
        "•Teaching assistant:\n"
        "•Ren Wenqi 任雯琦 28461937yddbnj@sjtu.edu.cn\n\n"
        "## 逐页知识解读\n本页介绍教师信息。\n",
        encoding="utf-8",
    )
    (doc1_dir / "pages/page-0007.md").write_text(
        "---\ntype: slide\npage: 7\n---\n\n# 第 7 页\n\n## 原始提取\n"
        "Course Introduction - Grading\n"
        "•Individual evaluation 50%\n"
        "•Attendance: 5%\n"
        "•Participation: 20%\n"
        "•Individual assignment (3 份作业): 25%\n"
        "•Group assignment 50%\n",
        encoding="utf-8",
    )
    (doc1_dir / "pages/page-0012.md").write_text(
        "---\ntype: slide\npage: 12\n---\n\n# 第 12 页\n\n## 原始提取\n"
        "Office Hours\n"
        "• Office hours: Monday 9:00 AM – 12:00 AM\n"
        "• Email: zyshi05@sjtu.edu.cn\n"
        "• Send an email at least 2 days before meeting\n",
        encoding="utf-8",
    )
    (doc1_dir / "pages/page-0015.md").write_text(
        "---\ntype: slide\npage: 15\n---\n\n# 第 15 页\n\n## 原始提取\n"
        "Term Project Intro\n"
        "For each research problem, address each of the research questions with proper design.\n",
        encoding="utf-8",
    )

    # 2. 文本分析与大模型：康熙部首 + 教室 + 多位助教 + 迟交/抄袭规则 + SSH/示例邮箱噪音
    rel2 = "2026-2027 Fall/文本分析与大模型/1-课程介绍与说明.pdf"
    (archive / rel2).parent.mkdir(parents=True, exist_ok=True)
    (archive / rel2).write_bytes(b"%PDF-1.4 dummy")
    mirror2 = km / "Courses" / (rel2 + ".md")
    mirror2.parent.mkdir(parents=True, exist_ok=True)
    mirror2.write_text(
        "---\n"
        "type: course-document\n"
        f'source: "{rel2}"\n'
        "converted_by: local-text\n"
        "---\n\n"
        "## 第 3 页\n\n"
        "领域\n邮箱：weix@sjtu.edu.cn\n教师简介：魏煊\n\n"
        "## 第 4 页\n\n"
        "时间&地点：1-16周\n下午：周五6-8节，上院508\n"
        "助教：\n杨晨爚，博士二年级, yang.cy@sjtu.edu.cn\n"
        "姜博⽂，博士一年级, bowenjiang@sjtu.edu.cn\n"
        "答疑时间：每周课后时间 or 预约\n\n"
        "## 第 6 页\n\n"
        "1. 课堂表现与出勤：10%\n"
        "2. 平时个⼈作业：40%\n"
        "迟交作业按照⼀天80%的分数折扣，抄袭作业当次得分为0\n"
        "3. ⼩组项⽬：50%\n成绩\n\n"
        "## 第 9 页\n\n"
        "示例：ssh x@sydata.hpc.sjtu.edu.cn 或 zhangsan@example.com\n"
        "[演讲者备注]\nTO THE INSTRUCTOR: Copyright © Cengage. Contact rcronovich@carthage.edu\n",
        encoding="utf-8",
    )

    # 3. 数据库原理与系统：封面邮箱 + Ivey 商业案例噪音文件
    rel3 = "2026-2027 Fall/数据库原理与系统/第1章 数据库概述.pptx"
    (archive / rel3).parent.mkdir(parents=True, exist_ok=True)
    (archive / rel3).write_bytes(b"PK dummy")
    mirror3 = km / "Courses" / (rel3 + ".md")
    mirror3.parent.mkdir(parents=True, exist_ok=True)
    mirror3.write_text(
        "---\nconverted_by: local-text\n---\n\n## 第 1 页\n\n房思含\nEmail：sihanf@sjtu.edu.cn\n第1章 数据库概述\n",
        encoding="utf-8",
    )
    rel3_case = "2026-2027 Fall/数据库原理与系统/W34811_pcu.pdf"
    (archive / rel3_case).write_bytes(b"%PDF-1.4 case")
    mirror3_case = km / "Courses" / (rel3_case + ".md")
    mirror3_case.write_text(
        "---\nconverted_by: local-text\n---\n\n## 第 1 页\n\nIvey Publishing. Contact cases@ivey.ca or chinacases@ceibs.edu. All rights reserved.\n",
        encoding="utf-8",
    )

    sync_manifest = {
        "version": 1,
        "source_root": str(archive),
        "items": {
            rel1: {
                "text_ready": True,
                "status": "completed",
                "contract": "course-summary-v1",
                "document": "90_Inbox/Documents/doc1/hash1/document.md",
                "source_hash": "a" * 64,
                "mirror_hash": "b" * 64,
            },
            rel2: {
                "text_ready": True,
                "status": "completed",
                "contract": "course-summary-v1",
                "source_hash": "c" * 64,
                "mirror_hash": "d" * 64,
            },
            rel3: {
                "text_ready": True,
                "status": "completed",
                "contract": "course-summary-v1",
                "source_hash": "e" * 64,
                "mirror_hash": "f" * 64,
            },
            rel3_case: {
                "text_ready": True,
                "status": "completed",
                "contract": "course-summary-v1",
                "source_hash": "1" * 64,
                "mirror_hash": "2" * 64,
            },
        },
    }
    marker = km / "99_System/Course-Sync.json"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps(sync_manifest, ensure_ascii=False), encoding="utf-8")

    metadata = {
        rel1: {"course_id": "95026", "course_name": "市场调研分析", "term_id": "term:30", "term_name": "2026-2027 Fall"},
        rel2: {"course_id": "95040", "course_name": "文本分析与大模型", "term_id": "term:30", "term_name": "2026-2027 Fall"},
        rel3: {"course_id": "95027", "course_name": "数据库原理与系统", "term_id": "term:30", "term_name": "2026-2027 Fall"},
        rel3_case: {"course_id": "95027", "course_name": "数据库原理与系统", "term_id": "term:30", "term_name": "2026-2027 Fall"},
    }
    knowledge = CompiledKnowledge(
        lambda: SimpleNamespace(archive_root=str(archive)),
        tmp_path / "projects.json",
        metadata=lambda: metadata,
        engine=engine,
    )
    return archive, km, knowledge


def test_extracts_contacts_grading_classroom_rules_and_filters_noise(tmp_path):
    engine = _make_engine(tmp_path)
    archive, km, knowledge = _seed_course_archive(tmp_path, engine)
    store = CourseProfileStore(knowledge)

    # 只读查询不得落盘
    res = store.lookup(query="市场调研邮箱是什么")
    assert not (km / PROFILE_MANIFEST_PATH).exists()
    assert res["status"] == "ready"
    assert res["course"] == "市场调研分析"
    emails = {e for c in res["contacts"] for e in c["emails"]}
    assert emails == {"zyshi05@sjtu.edu.cn", "28461937yddbnj@sjtu.edu.cn"}
    instructor = next(c for c in res["contacts"] if c["role"] == "instructor")
    assert "史正煜" in instructor["name"]
    assert instructor["office"] == "Room B1408, Antai Building, Xuhui Campus"
    assert "Monday 9:00 AM" in instructor["office_hours"]
    assert instructor["phones"] == ["52301263"]
    assert all("each of the research" not in c.get("office", "") for c in res["contacts"])
    assert all("pdfium-qwen" not in c.get("office", "") for c in res["contacts"])
    assert any("Individual evaluation 50%" in g["summary"] for g in res["grading"])
    assert any("2026" in r["summary"] for r in res["rules"])

    # 文本分析与大模型：康熙部首归一化、教室、两位助教、迟交/抄袭，且无 SSH/example/publisher 噪音
    res2 = store.lookup(query="文本分析与大模型")
    assert res2["status"] == "ready"
    emails2 = {e for c in res2["contacts"] for e in c["emails"]}
    assert emails2 == {"weix@sjtu.edu.cn", "yang.cy@sjtu.edu.cn", "bowenjiang@sjtu.edu.cn"}
    ta_names = {c["name"] for c in res2["contacts"] if c["role"] == "ta"}
    assert "姜博文" in ta_names and "杨晨爚" in ta_names
    inst2 = next(c for c in res2["contacts"] if c["role"] == "instructor")
    assert inst2["name"] == "魏煊"
    assert any(s["classroom"] == "上院508" for s in res2["schedule_and_location"])
    assert any("平时个人作业" in g["summary"] and "小组项目" in g["summary"] for g in res2["grading"])
    assert any("迟交" in r["summary"] for r in res2["rules"])

    # 数据库原理与系统：融合课件邮箱 + 公告机房教室 + 课表教室，过滤 Ivey 商业案例邮箱
    res3 = store.lookup(term_id="term:30", course_id="95027")
    assert res3["status"] == "ready"
    emails3 = {e for c in res3["contacts"] for e in c["emails"]}
    assert emails3 == {"sihanf@sjtu.edu.cn"}
    rooms3 = {s["classroom"] for s in res3["schedule_and_location"] if s.get("classroom")}
    assert {"上院 203", "电信群楼4-204"} <= rooms3


def test_wiki_refresh_persists_profiles_and_protects_manual_edits(tmp_path):
    engine = _make_engine(tmp_path)
    _, km, knowledge = _seed_course_archive(tmp_path, engine)

    def runner(model, system, content):
        data = json.loads(content)
        ids = [source["id"] for source in data["sources"]]
        if "draft" in data:
            return json.dumps({"approved": True, "covered_documents": ids, "issues": []})
        return json.dumps({
            "title": data["course"] + "知识地图",
            "overview": "课程概览 [source:" + ids[0] + "]",
            "covered_documents": ids,
            "concepts": [{
                "name": "课程主题",
                "aliases": [],
                "markdown": "核心内容 [source:" + ids[0] + "]",
                "source_ids": ids,
            }],
            "relations": [],
        }, ensure_ascii=False)

    wiki = CourseWiki(knowledge, runner)
    refreshed = wiki.refresh()
    assert refreshed["built"] >= 1
    manifest_file = km / PROFILE_MANIFEST_PATH
    assert manifest_file.is_file()
    saved = json.loads(manifest_file.read_text("utf-8"))
    assert saved["contract"] == PROFILE_CONTRACT
    assert len(saved["courses"]) == 3

    # 校验 companion course-profile.md 落盘与人工编辑保护
    first_course = next(iter(saved["courses"].values()))
    md_path = km / first_course["markdown_path"]
    assert md_path.is_file()
    md_path.write_text("# 我的手工课程笔记\n请勿覆盖\n", encoding="utf-8")
    # 模拟源变化后刷新：仍不覆盖人工改过的 course-profile.md
    first_course["fingerprint"] = "stale-fp"
    manifest_file.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
    CourseProfileStore(knowledge).refresh_all()
    assert "请勿覆盖" in md_path.read_text("utf-8")

    # browse_knowledge_wiki 支持 page_id="profile" 及目录挂载 profile
    directory = wiki.browse(include_topics="all")
    market = next(item for item in directory["items"] if item["course_id"] == "95026")
    assert market["profile_ref"] == "profile"
    assert any("zyshi05@sjtu.edu.cn" in c["emails"] for c in market["profile"]["contacts"])

    profile_page = wiki.browse(page_id="profile", term_id="term:30", course_id="95026")
    assert profile_page["id"] == "profile"
    assert profile_page["page_kind"] == "course_profile"
    assert "zyshi05@sjtu.edu.cn" in profile_page["text"]
    assert "Room B1408" in profile_page["text"]


def test_course_markdown_sync_triggers_profile_builder_before_ai(tmp_path):
    archive = tmp_path / "archive"
    slide = archive / "2026-2027 Fall/测试课/intro.txt"
    slide.parent.mkdir(parents=True)
    slide.write_text("Instructor: 张老师\nEmail: zhang@sjtu.edu.cn\n", encoding="utf-8")
    called = []
    settings = SimpleNamespace(
        archive_root=str(archive),
        course_markdown_enabled=True,
        ai_enabled=False,
        ai_key_saved=False,
        ai_base_url="",
    )
    sync = CourseMarkdownSync(
        lambda: settings,
        lambda: [slide],
        lambda *args: (_ for _ in ()).throw(AssertionError("未开启 AI 不应调用模型")),
        profile_rebuilder=lambda **kwargs: called.append(kwargs),
    )
    sync.run_once()
    assert len(called) == 1
    assert sync.status()["status"] == "needs_ai"


def test_cross_term_same_name_course_returns_ambiguous(tmp_path):
    engine = _make_engine(tmp_path)
    archive = tmp_path / "archive"
    with Session(engine) as session:
        session.add_all([
            Course(
                source_id="80001", name="中级宏观经济学", course_code="ECON2403",
                term_name="2025-2026 Fall", raw_data={"term": {"id": 26, "name": "2025-2026 Fall"}},
            ),
            Course(
                source_id="94867", name="中级宏观经济学", course_code="ECON2403",
                term_name="2026-2027 Fall", raw_data={"term": {"id": 30, "name": "2026-2027 Fall"}},
            ),
        ])
        session.commit()
    knowledge = CompiledKnowledge(lambda: SimpleNamespace(archive_root=str(archive)), tmp_path / "p.json", engine=engine)
    store = CourseProfileStore(knowledge)
    ambiguous = store.lookup(query="中级宏观经济学邮箱是什么")
    assert ambiguous["status"] == "ambiguous"
    assert len(ambiguous["matches"]) == 2
    # 指定学期后唯一命中
    exact = store.lookup(query="中级宏观经济学邮箱是什么", term_id="term:30")
    assert exact["status"] == "ready"
    assert exact["course_id"] == "94867"


def test_course_profile_intent_and_section_classification():
    assert course_profile_question("市场调研邮箱是什么") is True
    assert course_profile_section("市场调研邮箱是什么") == "contacts"
    assert course_profile_question("文本分析与大模型上课教室在哪") is True
    assert course_profile_section("文本分析与大模型上课教室在哪") == "schedule"
    assert course_profile_question("建模与优化怎么考核？平时分占比多少") is True
    assert course_profile_section("建模与优化怎么考核？平时分占比多少") == "grading"
    assert course_profile_question("市场调研迟交作业有什么规则") is True
    assert course_profile_section("市场调研迟交作业有什么规则") == "rules"
    assert course_profile_question("市场调研老师邮箱和考核方式是什么") is True
    assert course_profile_section("市场调研老师邮箱和考核方式是什么") == "all"

    # 负例：绝不误劫持配置查询、邮件收件箱、知识点考不考、图书馆预约
    assert course_profile_question("我的邮箱设置填的是什么") is False
    assert course_profile_question("帮我查一下最近收到的邮件") is False
    assert course_profile_question("数据结构红黑树考不考") is False
    assert course_profile_question("今天下午图书馆还有空位吗") is False
    assert course_profile_question("帮我在线搜索史正煜主页") is False


def test_agent_loop_answers_course_email_in_one_turn_without_message_search(tmp_path):
    engine = _make_engine(tmp_path)
    _, _, knowledge = _seed_course_archive(tmp_path, engine)
    registry = ReadOnlyToolRegistry(engine, compiled_knowledge=knowledge)
    preset = AgentPreset(
        "general",
        "综合助手",
        "",
        ("list_courses", "get_course_profile", "browse_knowledge_wiki", "read_compiled_knowledge", "search_messages", "get_message_detail"),
        "",
    )
    seen_conversations = []

    class StubClient:
        supports_streaming = False

        def chat_completion(self, messages, **kwargs):
            seen_conversations.append(messages)
            system_text = messages[0]["content"]
            assert "zyshi05@sjtu.edu.cn" in system_text
            assert "28461937yddbnj@sjtu.edu.cn" in system_text
            return {
                "content": "市场调研分析的任课教师史正煜老师邮箱为 zyshi05@sjtu.edu.cn，助教任雯琦邮箱为 28461937yddbnj@sjtu.edu.cn（来源：Intro_En.pdf p.2）。",
                "tool_calls": [],
                "response_metadata": {"finish_reason": "stop"},
            }

    loop = AgentLoop(StubClient(), registry, preset)
    result = loop.run(
        [{"role": "user", "content": "市场调研邮箱是什么"}],
        user_text="市场调研邮箱是什么",
        max_tokens=1024,
        temperature=0.0,
    )
    assert result.status == "completed"
    assert result.steps == 1
    assert "zyshi05@sjtu.edu.cn" in result.content
    ran_tools = [row["tool_name"] for row in result.tool_runs]
    assert "get_course_profile" in ran_tools
    assert "search_messages" not in ran_tools
    assert "get_message_detail" not in ran_tools


def test_mcp_server_exposes_and_calls_get_course_profile(tmp_path):
    engine = _make_engine(tmp_path)
    _, _, knowledge = _seed_course_archive(tmp_path, engine)
    registry = ReadOnlyToolRegistry(engine, compiled_knowledge=knowledge)
    server = MCPServer(registry, allowed_tools=KNOWLEDGE_TOOLS, server_name="sjtu-knowledge")
    listed = server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    names = {t["name"]: t for t in listed["result"]["tools"]}
    assert "get_course_profile" in names
    assert names["get_course_profile"]["annotations"]["readOnlyHint"] is True
    called = server.handle_request({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": "get_course_profile", "arguments": {"query": "市场调研", "section": "contacts"}},
    })
    assert called["result"]["isError"] is False
    structured = called["result"]["structuredContent"]
    assert structured["status"] == "ready"
    assert any("zyshi05@sjtu.edu.cn" in c["emails"] for c in structured["contacts"])


def test_course_profile_validation_rejects_invalid_params(tmp_path):
    engine = _make_engine(tmp_path)
    _, _, knowledge = _seed_course_archive(tmp_path, engine)
    store = CourseProfileStore(knowledge)
    with pytest.raises(CompiledKnowledgeError):
        store.lookup(section="invalid")
    with pytest.raises(CompiledKnowledgeError):
        store.lookup(query="bad\x00query")
    not_found = store.lookup(query="不存在的课程XYZ")
    assert not_found["status"] == "not_found"


def test_unlinked_same_term_course_file_merges_without_false_ambiguity(tmp_path):
    engine = _make_engine(tmp_path)
    archive, km, knowledge = _seed_course_archive(tmp_path, engine)
    # 在同一学期同门课下新增一份没有 metadata term_id/course_id 的孤立文档
    rel_extra = "2026-2027 Fall/市场调研分析/extra_note.pdf"
    (archive / rel_extra).write_bytes(b"%PDF-1.4 extra")
    mirror_extra = km / "Courses" / (rel_extra + ".md")
    mirror_extra.write_text("---\nconverted_by: local-text\n---\n\n## 第 1 页\n\n补充说明。\n", encoding="utf-8")
    sync_path = km / "99_System/Course-Sync.json"
    sync = json.loads(sync_path.read_text("utf-8"))
    sync["items"][rel_extra] = {
        "text_ready": True, "status": "completed", "contract": "course-summary-v1",
        "source_hash": "9" * 64, "mirror_hash": "8" * 64,
    }
    sync_path.write_text(json.dumps(sync, ensure_ascii=False), encoding="utf-8")

    res = CourseProfileStore(knowledge).lookup(query="市场调研邮箱是什么", section="contacts")
    assert res["status"] == "ready"
    assert res["course_id"] == "95026"
    assert any("zyshi05@sjtu.edu.cn" in c["emails"] for c in res["contacts"])


def test_tight_prefetch_budget_preserves_course_profile_facts(tmp_path):
    from sjtu_learning_assistant.agent_runtime.prefetch_budget import fit_prefetch_result
    engine = _make_engine(tmp_path)
    _, _, knowledge = _seed_course_archive(tmp_path, engine)
    result = CourseProfileStore(knowledge).lookup(query="市场调研分析", section="all")
    content, truncated = fit_prefetch_result("get_course_profile", {"query": "市场调研分析"}, result, 1400)
    assert content is not None
    assert truncated is True
    assert "zyshi05@sjtu.edu.cn" in content
    assert "28461937yddbnj@sjtu.edu.cn" in content


def test_course_name_containing_model_not_hijacked_by_app_guide():
    from sjtu_learning_assistant.app_guide import is_app_guide_question
    assert is_app_guide_question("文本分析与大模型上课教室在哪") is False
    assert is_app_guide_question("大模型课程老师邮箱是什么") is False
    # 真正问应用设置仍保留在 app_guide
    assert is_app_guide_question("AI 模型配置入口在哪") is True


def test_adversarial_email_inbox_queries_not_hijacked_by_course_profile():
    # 真课程基础信息
    assert course_profile_question("帮我查一下市场调研老师邮箱是什么") is True
    assert course_profile_question("市场调研答疑时间是什么时候") is True
    assert course_profile_question("史正煜老师邮箱是什么") is True
    # 邮件收件箱/发送/总结/配置类查询绝不能误路由为课程档案
    for query in (
        "帮我查一下市场调研老师发来的邮件",
        "史老师发的邮件说了什么",
        "助教最近发的邮件",
        "帮我看看市场调研老师的邮件",
        "市场调研老师有没有发邮件",
        "帮我查一下邮箱里的邮件",
        "最近邮箱有新消息吗",
        "帮我总结一下今天邮箱里的邮件",
        "检查一下邮箱有没有市场调研的通知",
        "我收到一封来自 Canvas 的 email",
        "帮我给史老师发一封邮件",
    ):
        assert course_profile_question(query) is False, f"unexpectedly matched: {query}"


def test_hidden_slide_pipe_affiliation_and_lecture_rule_noise_filtering(tmp_path):
    engine = _make_engine(tmp_path)
    archive = tmp_path / "archive"
    km = archive / "Knowledge Markdown"
    with Session(engine) as session:
        session.add(Course(
            source_id="95038",
            name="数据结构",
            course_code="本-(2026-2027-1)-MGTS3401-02-数据结构",
            term_name="2026-2027 Fall",
            raw_data={"term": {"id": 30, "name": "2026-2027 Fall"}},
        ))
        session.commit()

    # 1. 第1章绪论：封面含 “邓琪 | 安 泰 经 济 与 管 理 学 院” 以及课堂判断表噪音
    rel1 = "2026-2027 Fall/数据结构/第1章_绪论.pdf"
    (archive / rel1).parent.mkdir(parents=True, exist_ok=True)
    (archive / rel1).write_bytes(b"%PDF-1.4")
    (km / "Courses" / (rel1 + ".md")).parent.mkdir(parents=True, exist_ok=True)
    (km / "Courses" / (rel1 + ".md")).write_text(
        f'---\ntype: course-document\nsource: "{rel1}"\nconverted_by: qwen\ncontract: course-summary-v1\n---\n\n# 绪论\n',
        encoding="utf-8",
    )
    d1 = km / "90_Inbox/Documents/ds1/h1"
    (d1 / "pages").mkdir(parents=True, exist_ok=True)
    (d1 / "document.md").write_text("# ds1\n", encoding="utf-8")
    (d1 / "pages/page-0001.md").write_text(
        "---\npage: 1\n---\n## 原始提取\n【第 1 页 / 共 20 页】\n数据结构\n"
        "邓琪 | 安 泰 经 济 与 管 理 学 院\nEmail：qdeng24@sjtu.edu.cn\n",
        encoding="utf-8",
    )
    (d1 / "pages/page-0002.md").write_text(
        "---\npage: 2\n---\n## 原始提取\n【第 2 页 / 共 20 页】\n"
        "纸质点名册 | 是 / 不是 / 不确定\n微信群聊天记录 | 是 / 不是 / 不确定\n"
        "作业迟交一天扣 20%\n",
        encoding="utf-8",
    )

    # 2. 第5章树：隐藏页含前任老师邮箱，且章节名“线性表”不能误作人名；正文含 SQL GROUP BY 不得渗入项目规则
    rel2 = "2026-2027 Fall/数据结构/第5章_树.pptx"
    (archive / rel2).write_bytes(b"PK")
    (km / "Courses" / (rel2 + ".md")).write_text(
        f'---\ntype: course-document\nsource: "{rel2}"\nconverted_by: qwen\ncontract: course-summary-v1\n---\n\n'
        "# 第5章\nGROUP BY子句：结果按照列名的值进行分组，通常每组作用聚集函数。\n",
        encoding="utf-8",
    )
    d2 = km / "90_Inbox/Documents/ds2/h2"
    (d2 / "pages").mkdir(parents=True, exist_ok=True)
    (d2 / "document.md").write_text("# ds2\n", encoding="utf-8")
    (d2 / "pages/page-0001.md").write_text(
        "---\npage: 1\n---\n## 原始提取\n【第 1 页 / 共 30 页】\n线性表\nEmail：qdeng24@sjtu.edu.cn\n",
        encoding="utf-8",
    )
    (d2 / "pages/page-0002.md").write_text(
        "---\npage: 2\n---\n## 原始提取\n【第 2 页 / 共 30 页，隐藏页】\n王凯 | 安泰经济与管理学院\nEmail：w.kai@sjtu.edu.cn\n",
        encoding="utf-8",
    )

    (km / "99_System").mkdir(parents=True, exist_ok=True)
    (km / "99_System/Course-Sync.json").write_text(
        json.dumps({
            "version": 1,
            "source_root": str(archive),
            "items": {
                rel1: {"text_ready": True, "status": "completed", "contract": "course-summary-v1", "document": "90_Inbox/Documents/ds1/h1/document.md", "source_hash": "1" * 64, "mirror_hash": "2" * 64},
                rel2: {"text_ready": True, "status": "completed", "contract": "course-summary-v1", "document": "90_Inbox/Documents/ds2/h2/document.md", "source_hash": "3" * 64, "mirror_hash": "4" * 64},
            },
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    metadata = {
        rel1: {"course_id": "95038", "course_name": "数据结构", "term_id": "term:30", "term_name": "2026-2027 Fall", "course_file_source_id": "f1"},
        rel2: {"course_id": "95038", "course_name": "数据结构", "term_id": "term:30", "term_name": "2026-2027 Fall", "course_file_source_id": "f2"},
    }
    knowledge = CompiledKnowledge(
        lambda: SimpleNamespace(archive_root=str(archive)),
        tmp_path / "p.json",
        metadata=lambda: metadata,
        engine=engine,
    )
    store = CourseProfileStore(knowledge)
    prof = store.lookup(query="数结老师邮箱是什么")
    assert prof["status"] == "ready"
    assert prof["course_id"] == "95038"
    assert len(prof["contacts"]) == 1
    assert prof["contacts"][0]["name"] == "邓琪"
    assert prof["contacts"][0]["emails"] == ["qdeng24@sjtu.edu.cn"]
    # 规则不含课堂判断表格与非导论章 SQL 定义
    rule_texts = [r["summary"] for r in prof["rules"]]
    assert any("迟交" in r for r in rule_texts)
    assert all("纸质点名册" not in r and "GROUP BY" not in r for r in rule_texts)


def test_matching_term_prefix_short_code_acronym_and_teacher_name_fallback(tmp_path):
    engine = _make_engine(tmp_path)
    _, _, knowledge = _seed_course_archive(tmp_path, engine)
    # 将市场调研的 course_code 设为真实交大长代码格式
    with Session(engine) as session:
        c1 = session.query(Course).filter_by(source_id="95026").one()
        c1.course_code = "本-(2026-2027-1)-BUSS3530-02-市场调研分析"
        session.commit()

    store = CourseProfileStore(knowledge)
    for query in (
        "2026-2027 Fall 市场调研邮箱是什么",
        "这学期市场调研邮箱是什么",
        "BUSS3530邮箱是什么",
        "市调邮箱是什么",
        "史正煜老师邮箱是什么",
    ):
        res = store.lookup(query=query)
        assert res["status"] == "ready", f"failed on {query}: {res}"
        assert res["course_id"] == "95026"
        assert any("zyshi05@sjtu.edu.cn" in c["emails"] for c in res["contacts"])


def test_timetable_term_isolation_and_profile_browse_requires_scope(tmp_path):
    engine = _make_engine(tmp_path)
    archive, _, knowledge = _seed_course_archive(tmp_path, engine)
    with Session(engine) as session:
        # 新增一门旧学期同名课，并导入仅属于旧学期的课表教室
        old_course = Course(
            source_id="85027",
            name="数据库原理与系统",
            course_code="本-(2025-2026-1)-MGTS3501-01-数据库原理与系统",
            term_name="2025-2026 Fall",
            raw_data={"term": {"id": 25, "name": "2025-2026 Fall"}},
        )
        session.add(old_course)
        tt_old = TimetableCourse(
            source="test",
            source_id="tt-old",
            course_code="MGTS3501",
            course_name="数据库原理与系统",
            term="2025-2026 Fall",
            mapping_status="mapped",
            raw_data={},
        )
        session.add(tt_old)
        session.flush()
        session.add(TimetableSession(
            timetable_course_id=tt_old.id,
            source_id="tts-old",
            week=1,
            day=1,
            period=1,
            duration=2,
            start_at=datetime(2025, 9, 15, 8, 0, tzinfo=timezone.utc),
            finish_at=datetime(2025, 9, 15, 9, 40, tzinfo=timezone.utc),
            classroom="旧学期东下院999",
            raw_data={},
        ))
        session.commit()

    store = CourseProfileStore(knowledge)
    cur = store.lookup(term_id="term:30", course_id="95027", section="schedule")
    assert cur["status"] == "ready"
    assert all("旧学期东下院999" not in s["summary"] for s in cur["schedule_and_location"])
    # get_profile_for_group 与 CourseWiki.browse(page_id="profile") 缺少范围时绝不回落首课
    assert store.get_profile_for_group() is None
    wiki = CourseWiki(knowledge)
    with pytest.raises(CompiledKnowledgeError):
        wiki.browse(page_id="profile")


def test_agent_loop_grading_exam_weight_and_inbox_non_hijack(tmp_path):
    engine = _make_engine(tmp_path)
    _, _, knowledge = _seed_course_archive(tmp_path, engine)
    registry = ReadOnlyToolRegistry(engine, compiled_knowledge=knowledge)
    preset = AgentPreset(
        "general",
        "综合助手",
        "",
        ("list_courses", "get_course_profile", "browse_knowledge_wiki", "read_compiled_knowledge", "search_messages", "get_message_detail"),
        "",
    )

    class StubClient:
        supports_streaming = False

        def chat_completion(self, messages, **kwargs):
            return {"content": "已核实并作答。", "tool_calls": [], "response_metadata": {"finish_reason": "stop"}}

    # 1. 含“考试”的纯成绩占比问句可一轮直出，不被 EXAM_QUESTION 阻断
    loop = AgentLoop(StubClient(), registry, preset)
    res_grade = loop.run(
        [{"role": "user", "content": "市场调研期末考试占比多少"}],
        user_text="市场调研期末考试占比多少",
        max_tokens=512,
        temperature=0.0,
    )
    assert res_grade.status == "completed"
    assert res_grade.steps == 1
    assert "get_course_profile" in [r["tool_name"] for r in res_grade.tool_runs]

    # 2. 查老师发来的邮件必须走 search_messages，不得被 get_course_profile 劫持
    loop2 = AgentLoop(StubClient(), registry, preset)
    res_mail = loop2.run(
        [{"role": "user", "content": "帮我查一下市场调研老师发来的邮件"}],
        user_text="帮我查一下市场调研老师发来的邮件",
        max_tokens=512,
        temperature=0.0,
    )
    mail_tools = [r["tool_name"] for r in res_mail.tool_runs]
    assert "search_messages" in mail_tools
    assert "get_course_profile" not in mail_tools


def test_cloud_backup_top_level_manifests_include_course_profiles():
    from sjtu_learning_assistant.knowledge_cloud_backup import TOP_LEVEL_MANIFESTS
    assert PROFILE_MANIFEST_PATH in TOP_LEVEL_MANIFESTS


