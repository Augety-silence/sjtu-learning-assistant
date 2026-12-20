"""Single-course Wiki generation and review share caller cancellation with runtime."""
import json
import sqlite3
import threading
from types import SimpleNamespace

import pytest

from sjtu_learning_assistant.ai_runtime import SharedAIRuntime, current_cancellation_check
from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from sjtu_learning_assistant.knowledge_wiki import CourseWiki, BUILD_REVISION, REPAIR_REVISION


@pytest.fixture
def knowledge(tmp_path):
    archive = tmp_path / "archive"
    target = archive / "Knowledge Markdown"
    relative = "秋/数据库/lecture.pdf"
    original = archive / relative
    original.parent.mkdir(parents=True)
    original.write_bytes(b"immutable source")
    md = target / "Courses" / (relative + ".md")
    md.parent.mkdir(parents=True)
    md.write_text("选择运算按条件筛选行。", encoding="utf-8")
    marker = target / "99_System" / "Course-Sync.json"
    marker.parent.mkdir(parents=True)
    marker.write_text(json.dumps({"version": 1, "source_root": str(archive), "items": {
        relative: {"text_ready": True, "status": "completed", "contract": "course-summary-v1"}}}))
    return CompiledKnowledge(lambda: SimpleNamespace(archive_root=str(archive)), tmp_path / "projects.json")


def response(data):
    ids = [item["id"] for item in data["sources"]]
    if "draft" in data:
        return json.dumps({"approved": True, "covered_documents": ids, "issues": []})
    return json.dumps({"title": "关系查询", "overview": f"选择运算筛选行。 [source:{ids[0]}]",
        "covered_documents": ids, "concepts": [{"name": "选择运算", "aliases": [],
            "markdown": f"选择运算按条件筛选行。 [source:{ids[0]}]", "source_ids": ids}], "relations": []})


@pytest.mark.parametrize("stage", ["generate", "review"])
def test_single_generation_and_review_inherit_cancellation_scope(knowledge, stage):
    stopped = threading.Event()
    check = stopped.is_set
    observed = []
    def runner(model, system, content):
        data = json.loads(content)
        assert current_cancellation_check() is check
        observed.append(model)
        if (stage == "review") == ("draft" in data):
            stopped.set()
        return response(data)
    wiki = CourseWiki(knowledge, runner)
    result = wiki.refresh(cancelled=check)
    record = wiki._state()["courses"][wiki.snapshot()[0]["id"]]
    assert result["status"] == "paused"
    assert result["failed"] == result["built"] == 0
    assert record["status"] == record["build_status"] == "pending"
    assert not record.get("pages")
    assert observed == (["deepseek-chat"] if stage == "generate" else ["deepseek-chat", "qwen3.8-27b"])
    assert not current_cancellation_check()()


@pytest.mark.parametrize("stage", ["generate", "review"])
def test_real_runtime_queue_cancels_promptly_preserving_paid_checkpoint(knowledge, tmp_path, stage):
    stopped = threading.Event()
    clock = [1000.0]
    waits = []
    def sleep(seconds):
        waits.append(seconds)
        clock[0] += seconds
        stopped.set()
    runtime = SharedAIRuntime(tmp_path / "runtime.sqlite3", "wiki", clock=lambda: clock[0],
        sleeper=sleep, max_inflight=1)
    blocker = runtime.reserve({"model": "held", "max_tokens": 10, "messages": []})
    entered_request = []
    def runner(model, system, content):
        data = json.loads(content)
        if (stage == "review") == ("draft" in data):
            with runtime.request({"model": model, "max_tokens": 10, "messages": [
                    {"role": "system", "content": system}, {"role": "user", "content": content}]}, {}):
                entered_request.append(model)
        return response(data)
    wiki = CourseWiki(knowledge, runner)
    group = wiki.snapshot()[0]
    state = wiki._state()
    state["courses"][group["id"]] = {"fingerprint": group["fingerprint"], "build_revision": BUILD_REVISION,
        "status": "pending", "repair_attempted": True, "repair_status": "completed",
        "repair_revision": REPAIR_REVISION, "repair_completed_count": 1}
    wiki._persist(state)
    result = wiki.refresh(cancelled=stopped.is_set)
    record = wiki._state()["courses"][group["id"]]
    assert result["status"] == "paused" and result["failed"] == result["built"] == 0
    assert record["status"] == record["build_status"] == "pending"
    assert record["repair_completed_count"] == 1
    assert record["repair_status"] == "completed" and record["repair_attempted"] is True
    assert entered_request == [] and waits == [0.5]
    with sqlite3.connect(runtime.path) as db:
        queued = db.execute("SELECT started,outcome FROM requests WHERE id<>?", (blocker,)).fetchall()
        held = db.execute("SELECT ended FROM requests WHERE id=?", (blocker,)).fetchone()
    assert queued == [(None, "cancelled")]
    assert held == (None,)


def test_cancellation_preserves_previous_wiki_pages_and_review_evidence(knowledge):
    wiki = CourseWiki(knowledge, lambda model, system, content: response(json.loads(content)))
    assert wiki.refresh()["built"] == 1
    previous = {path: path.read_bytes() for path in (wiki.root / "Wiki").rglob("*") if path.is_file()}
    md = next((wiki.root / "Courses").rglob("*.md"))
    md.write_text(md.read_text() + "\n新资料。", encoding="utf-8")
    stopped = threading.Event()
    def cancel_runner(model, system, content):
        stopped.set()
        raise RuntimeError("queued request stopped")
    wiki.runner = cancel_runner
    result = wiki.refresh(cancelled=stopped.is_set)
    assert result["status"] == "paused" and result["failed"] == result["built"] == 0
    assert all(path.read_bytes() == body for path, body in previous.items())
    record = wiki._state()["courses"][wiki.snapshot()[0]["id"]]
    assert record["status"] == record["build_status"] == "pending"
