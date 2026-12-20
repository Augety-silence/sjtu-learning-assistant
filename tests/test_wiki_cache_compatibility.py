"""Freeze pre-ASR prompt/cache identities and retain already paid publications."""
import hashlib
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from sjtu_learning_assistant.knowledge_wiki import CourseWiki, WIKI_PROMPT, REPAIR_PROMPT, REVIEW_PROMPT


# Captured from the pre-ASR baseline, before the bridge changes.
PROMPT_SHA256 = (
    "4956f3af9d8174905cb4e82e008de8cf3a9e78f522b0ae43272f670547f875de",
    "a2ef1a82bfead116b0175e6ff810b6680f003513e024d1990843d5a8ed320173",
    "a1b439896dbe78eeac9c6fb2359153f6ef6b7d33eb70907163341485d34a19ba",
)


@pytest.fixture
def historical(tmp_path):
    archive = tmp_path / "archive"
    target = archive / "Knowledge Markdown"
    items = {}
    def add(index):
        relative = f"秋/数据库/lesson-{index}.pdf"
        original = archive / relative
        original.parent.mkdir(parents=True, exist_ok=True)
        original.write_bytes(b"source")
        md = target / "Courses" / (relative + ".md")
        md.parent.mkdir(parents=True, exist_ok=True)
        md.write_text(f"选择运算按条件筛选行。 第{index}份。", encoding="utf-8")
        items[relative] = {"text_ready": True, "status": "completed", "contract": "course-summary-v1"}
        marker = target / "99_System" / "Course-Sync.json"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(json.dumps({"version": 1, "source_root": str(archive), "items": items}))
    for index in range(7):
        add(index)
    knowledge = CompiledKnowledge(lambda: SimpleNamespace(archive_root=str(archive)), tmp_path / "projects.json")
    return knowledge, add


def test_existing_prompt_hashes_stay_compatible_with_paid_batch_keys():
    assert tuple(hashlib.sha256(text.encode()).hexdigest() for text in
                 (WIKI_PROMPT, REPAIR_PROMPT, REVIEW_PROMPT)) == PROMPT_SHA256


def test_non_asr_snapshot_and_batch_identity_match_pre_bridge_baseline(historical):
    knowledge, add = historical
    wiki = CourseWiki(knowledge)
    group = wiki.snapshot()[0]
    assert group["fingerprint"] == "d5e3e97b994b9b8939dd9c97cf0e805658db8e318fda450a144cc66557be6ec7"
    assert wiki._batch_key(group, [item["id"] for item in group["ready"][:6]]) == \
        "cfc880c25c8f7148071a6188291f6868e7345c2438a119d1b59c0b1caafa558b"
    data, references = wiki._model_sources(group)
    assert set(data) == {"term", "course", "sources"}
    assert "input_policy" not in data


def test_existing_batches_recover_after_new_source_without_model_requests(historical):
    knowledge, add = historical
    calls = []
    def runner(model, system, content):
        data = json.loads(content)
        calls.append(model)
        ids = [item["id"] for item in data["sources"]]
        if "draft" in data:
            return json.dumps({"approved": True, "covered_documents": ids, "issues": []})
        body = "选择运算筛选行。 " + " ".join(f"[source:{identity}]" for identity in ids)
        return json.dumps({"title": "关系查询", "overview": body, "covered_documents": ids,
            "concepts": [{"name": "选择运算", "aliases": [], "markdown": body, "source_ids": ids}],
            "relations": []})
    wiki = CourseWiki(knowledge, runner)
    assert wiki.refresh()["built"] == 1
    assert len(calls) == 4
    before = {path: path.read_bytes() for path in (wiki.root / "Wiki").rglob("*") if path.is_file()}
    wiki.runner = Mock(side_effect=AssertionError("Recovery must reuse paid evidence"))
    add(7)
    restored = wiki.recover_publications()
    assert restored["recovered"] == 1 and restored["covered_sources"] == 7
    published = wiki.browse()["items"][0]
    assert published["published_count"] == 7 and published["document_count"] == 8
    assert published["status"] == "partial"
    wiki.runner.assert_not_called()
    assert all(path.read_bytes() == content for path, content in before.items())
