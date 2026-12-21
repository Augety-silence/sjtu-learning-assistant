"""桌面 Wiki 入口与实际界面载荷的跨层回归。"""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from desktop_app import DesktopBridge
from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from sjtu_learning_assistant.knowledge_wiki import CourseWiki


@pytest.fixture
def published_wiki(tmp_path):
    archive = tmp_path / "archive"
    relative = "2026-2027 Fall/数据库/课件/SQL.pdf"
    original = archive / relative
    original.parent.mkdir(parents=True)
    original.write_bytes(b"source")
    target = archive / "Knowledge Markdown"
    mirror = target / "Courses" / (relative + ".md")
    mirror.parent.mkdir(parents=True)
    mirror.write_text("# SQL 数据查询\nSELECT 用于查询数据。", encoding="utf-8")
    marker = target / "99_System/Course-Sync.json"
    marker.parent.mkdir(parents=True)
    marker.write_text(json.dumps({"version": 1, "source_root": str(archive), "items": {
        relative: {"text_ready": True, "status": "completed", "contract": "course-summary-v1"}
    }}), encoding="utf-8")
    knowledge = CompiledKnowledge(lambda: SimpleNamespace(archive_root=str(archive)),
        tmp_path / "projects.json", metadata=lambda: {relative: {
            "course_id": "101", "course_name": "数据库", "term_id": "term:30",
            "term_name": "2026-2027 Fall"}})

    def runner(model, system, content):
        data = json.loads(content)
        ids = [source["id"] for source in data["sources"]]
        if "draft" in data:
            return json.dumps({"approved": True, "covered_documents": ids, "issues": []})
        return json.dumps({"title": "数据库知识地图", "overview": "SQL 查询 [source:" + ids[0] + "]",
            "covered_documents": ids, "concepts": [{"name": "SQL 查询", "aliases": ["SELECT"],
            "markdown": "SELECT 查询数据。 [source:" + ids[0] + "]", "source_ids": ids}],
            "relations": []}, ensure_ascii=False)

    assert CourseWiki(knowledge, runner).refresh()["built"] == 1
    return DesktopBridge(SimpleNamespace(compiled_knowledge_wiki=knowledge.wiki))


def test_actual_ui_catalog_payload_loads_topics_and_page(published_wiki):
    result = published_wiki.invoke("compiled_knowledge_wiki", {
        "query": "", "offset": 0, "limit": 20,
        "scope": "current_term", "include_topics": "all"})
    assert result["ok"], result
    courses = result["data"]["items"]
    assert len(courses) == 1
    assert courses[0]["topics"][0]["title"] == "SQL 查询"
    page = published_wiki.invoke("compiled_knowledge_wiki", {
        "page_id": courses[0]["topics"][0]["id"], "course_id": "101",
        "term_id": "term:30", "offset": 0, "max_chars": 12000})
    assert page["ok"], page
    assert "SELECT" in page["data"]["text"]


def test_supported_topic_pagination_and_all_scope_pass_bridge(published_wiki):
    result = published_wiki.invoke("compiled_knowledge_wiki", {
        "scope": "all", "include_topics": "all", "topic_offset": 0, "topic_limit": 20})
    assert result["ok"], result
    assert len(result["data"]["items"]) == 1


@pytest.mark.parametrize("payload", [
    {"scope": "current_term", "unknown_option": True},
    {"scope": "invalid"}, {"include_topics": "invalid"},
])
def test_unknown_or_invalid_options_still_fail(published_wiki, payload):
    result = published_wiki.invoke("compiled_knowledge_wiki", payload)
    assert not result["ok"]


def test_unknown_options_rejected_before_service():
    service = SimpleNamespace(compiled_knowledge_wiki=Mock())
    result = DesktopBridge(service).invoke("compiled_knowledge_wiki", {"unknown_option": True})
    assert not result["ok"]
    service.compiled_knowledge_wiki.assert_not_called()
