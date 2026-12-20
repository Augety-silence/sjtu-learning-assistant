"""Immutable untimed ASR sources can enter Wiki only through independent review."""
import hashlib
import json
from types import SimpleNamespace

import pytest

from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from sjtu_learning_assistant.knowledge_wiki import CourseWiki


@pytest.fixture
def source(tmp_path):
    archive = tmp_path / "archive"
    recording_root = tmp_path / "recording-asr" / "v1"
    recording_root.mkdir(parents=True)
    (recording_root / "manifest.json").write_text(json.dumps({"version": 1, "consent": True, "paused": True}))
    identity = "sjtu-video:100501:20"
    job_root = recording_root / "jobs" / hashlib.sha256(identity.encode()).hexdigest()[:16]
    job_root.mkdir(parents=True)
    relative = "Recordings ASR/2026秋/数据库/课堂.md"
    path = archive / "Knowledge Markdown" / relative
    path.parent.mkdir(parents=True)
    raw = "---\ntimed: false\ntimestamps: none\n---\n# 原始机器转写\n\n选择运算按条件筛选关系中的行，WHERE 条件对应选择运算。"
    path.write_text(raw, encoding="utf-8")
    job = {"source_id": identity, "course_id": "100501", "course_name": "数据库", "term_name": "2026 秋",
           "title": "课堂", "state": "completed", "model": "ASR/model", "markdown_relative": relative,
           "markdown_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "text_chars": len(raw)}
    marker = job_root / "job.json"
    marker.write_text(json.dumps(job))
    knowledge = CompiledKnowledge(lambda: SimpleNamespace(archive_root=str(archive)), tmp_path / "projects.json",
        recording_asr_root=recording_root, transcript_metadata=lambda: {"100501": {
            "course_name": "数据库", "term_id": "term:26", "term_name": "2026 秋"}})
    return knowledge, path, marker, raw


def runner(calls, *, approve=True, position=""):
    def run(model, system, content):
        data = json.loads(content)
        calls.append((model, data))
        ids = [item["id"] for item in data["sources"]]
        if "draft" in data:
            return json.dumps({"approved": approve, "covered_documents": ids,
                               "issues": [] if approve else ["来源没有支持该说法。"]})
        return json.dumps({"title": "关系查询", "overview": f"选择运算筛选行。 [source:{ids[0]}]",
            "covered_documents": ids, "concepts": [{"name": "选择运算", "aliases": ["行过滤"],
                "markdown": f"{position}选择运算按条件筛选行，WHERE 对应选择运算。 [source:{ids[0]}]",
                "source_ids": ids}], "relations": []})
    return run


def test_asr_wiki_independent_review_retains_raw_provenance(source):
    knowledge, path, marker, raw = source
    calls = []
    wiki = CourseWiki(knowledge, runner(calls))
    group = wiki.snapshot()[0]
    assert group["ready"][0]["input_mode"] == "raw-unreviewed"
    assert group["ready"][0]["provenance"] == "machine-transcript-untimed"
    assert wiki.refresh()["built"] == 1
    assert [item[0] for item in calls] == ["deepseek-chat", "qwen3.8-27b"]
    assert all(item[1]["sources"][0]["provenance"] == "machine-transcript-untimed" for item in calls)
    page = wiki.browse()["items"][0]
    assert page["published_count"] == 1
    text = wiki.browse(page_id=page["page_id"])["text"]
    assert "机器转写、无时间戳、未经人工校对" in text
    entry = knowledge.search()["items"][0]
    assert entry["review_status"] == "unreviewed"
    assert entry["timed"] is False and entry["timestamps"] == "none"
    assert path.read_text() == raw
    assert json.loads(marker.read_text())["state"] == "completed"
    assert wiki.refresh()["cached"] == 1
    assert len(calls) == 2


def test_asr_wiki_review_rejection_does_not_publish(source):
    knowledge, path, marker, raw = source
    calls = []
    wiki = CourseWiki(knowledge, runner(calls, approve=False))
    assert wiki.refresh()["failed"] == 1
    assert len(calls) == 2
    assert wiki.browse()["items"][0]["page_id"] is None
    assert path.read_text() == raw


def test_asr_wiki_rejects_invented_timestamp_even_if_model_approves(source):
    knowledge, path, marker, raw = source
    calls = []
    wiki = CourseWiki(knowledge, runner(calls, position="在 10:30，"))
    result = wiki.refresh()
    assert result["failed"] == 1
    assert any("不存在的时间定位" in issue for issue in result["issues"])
    assert wiki.browse()["items"][0]["page_id"] is None
    assert path.read_text() == raw


def test_asr_wiki_preserves_modified_source_without_model_call(source):
    knowledge, path, marker, raw = source
    path.write_text(raw + "\n人工修订", encoding="utf-8")
    calls = []
    wiki = CourseWiki(knowledge, runner(calls))
    group = wiki.snapshot()[0]
    assert group["ready"] == []
    assert group["documents"][0]["input_status"] == "user-modified"
    wiki.refresh()
    assert calls == []
    assert path.read_text().endswith("人工修订")


def test_asr_wiki_preserves_edited_published_page(source):
    knowledge, path, marker, raw = source
    calls = []
    wiki = CourseWiki(knowledge, runner(calls))
    assert wiki.refresh()["built"] == 1
    page = wiki._state()["courses"][wiki.snapshot()[0]["id"]]["pages"][0]
    target = wiki.root / page["relative_path"]
    revised = target.read_text() + "\n人工注释"
    target.write_text(revised, encoding="utf-8")
    assert wiki.refresh()["failed"] == 1
    assert len(calls) == 2
    assert target.read_text() == revised


def test_asr_wiki_verifies_source_hash_after_snapshot(source, monkeypatch):
    knowledge, path, marker, raw = source
    catalog = knowledge._catalog()
    path.write_text(raw + "\n并发修改", encoding="utf-8")
    monkeypatch.setattr(knowledge, "_catalog", lambda: catalog)
    wiki = CourseWiki(knowledge, runner([]))
    group = wiki.snapshot()[0]
    assert group["ready"] == []
    assert group["documents"][0]["input_status"] == "unverified"
    assert path.read_text().endswith("并发修改")
