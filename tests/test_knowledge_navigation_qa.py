"""同名学期来源与数字课件目录的用户可见回归。"""
from types import SimpleNamespace
from unittest.mock import Mock

from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge


def corpus(tmp_path, *, conflict=False):
    sources = [{"id": "automatic-courses", "name": "归档课件"},
               {"id": "current-term-md", "name": "临时下载"}]
    docs = []
    for index, (source, name) in enumerate([
        ("automatic-courses", "10.pdf.md"), ("current-term-md", "2.pdf.md"),
        ("automatic-courses", "1.pdf.md"), ("automatic-courses", "11.pdf.md"),
    ]):
        docs.append(dict(id=f"{index:032x}", source_id=source,
            source_name=next(x["name"] for x in sources if x["id"] == source),
            title=name, folder="2026-2027 Fall/数据库/课件",
            relative_path=name, term_id="term:30", course_id="102" if conflict and source == "current-term-md" else "101"))
    knowledge = CompiledKnowledge(lambda: SimpleNamespace(archive_root=str(tmp_path)), tmp_path / "projects.json")
    knowledge._catalog = Mock(return_value=(sources, docs, [], False))
    return knowledge, docs


def test_same_course_archive_and_temporary_markdown_share_one_term_folder(tmp_path):
    knowledge, docs = corpus(tmp_path)
    result = knowledge.search(limit=50)
    roots = [x for x in result["folders"] if x["path"] == "2026-2027 Fall"]
    assert len(roots) == 1
    assert roots[0]["count"] == 4
    assert set(roots[0]["source_names"]) == {"归档课件", "临时下载"}
    assert {x["id"] for x in result["items"]} == {x["id"] for x in docs}
    scoped = knowledge.search(source_id=roots[0]["source_id"], folder="2026-2027 Fall/数据库/课件", direct_children=True)
    assert scoped["count"] == 4
    assert knowledge.search(source_id="current-term-md")["count"] == 1


def test_conflicting_course_identity_keeps_sources_and_provenance_separate(tmp_path):
    knowledge, _ = corpus(tmp_path, conflict=True)
    roots = [x for x in knowledge.search()["folders"] if x["path"] == "2026-2027 Fall"]
    assert len(roots) == 2
    assert {x["source_id"] for x in roots} == {"automatic-courses", "current-term-md"}
    assert all(len(x["source_names"]) == 1 for x in roots)


def test_numeric_titles_are_naturally_sorted_before_pagination(tmp_path):
    knowledge, _ = corpus(tmp_path)
    first = knowledge.search(limit=2)
    second = knowledge.search(limit=2, offset=first["next_offset"])
    assert [x["title"] for x in first["items"] + second["items"]] == ["1.pdf.md", "2.pdf.md", "10.pdf.md", "11.pdf.md"]
    assert first["count"] == second["count"] == 4
    assert second["next_offset"] is None
