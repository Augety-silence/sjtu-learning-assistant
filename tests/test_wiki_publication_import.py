"""独立审校发布导入：真实合成文件、当前来源核验及旧资料保留。"""
import copy
import json

import pytest

from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledgeError
from sjtu_learning_assistant.knowledge_wiki import CourseWiki
import test_knowledge_wiki as _fixtures


@pytest.fixture
def publication():
    fixture = _fixtures.KnowledgeWikiTests()
    fixture.setUp()
    try:
        catalog = fixture.knowledge._catalog()
        ids = {entry['id'] for entry in fixture.group['ready']}
        knowledge = copy.copy(fixture.knowledge)
        knowledge._catalog = lambda: (catalog[0], [d for d in catalog[1] if d['id'] in ids], [], False)
        def runner(model, system, content):
            data = json.loads(content)
            if 'draft' in data:
                return fixture.runner(model, system, content)
            ids = [s['id'] for s in data['sources']]
            return json.dumps(dict(title='跨文件知识地图', overview='两来源联系。' + f'[source:{ids[0]}]',
                covered_documents=ids,
                concepts=[dict(name='选择运算', aliases=['行过滤'], markdown='按条件保留记录。'+f'[source:{ids[0]}]', source_ids=[ids[0]]),
                          dict(name='WHERE条件', aliases=['筛选'], markdown='WHERE选择记录。'+f'[source:{ids[1]}]', source_ids=[ids[1]])],
                relations=[dict(from_='选择运算', to='WHERE条件', reason='条件筛选的对应。'+f'[source:{ids[0]}]'+f'[source:{ids[1]}]')]),
                ensure_ascii=False).replace('"from_":', '"from":')
        donor = CourseWiki(knowledge, runner, output_root=fixture.root / '中文 空格 已审校')
        assert donor.refresh()['built'] == 1
        fixture.calls.clear()
        fixture.wiki.runner = lambda *args: pytest.fail('导入不能调用模型')
        yield fixture, donor
    finally:
        fixture.tearDown()


def files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*') if p.is_file()}


def test_import_two_sources_as_partial_without_model_and_keeps_originals(publication):
    fixture, donor = publication
    old = files(fixture.target)
    reviewed = files(donor.root)
    result = fixture.wiki.adopt_reviewed_publication(donor, only=fixture.group['id'])
    assert result == dict(imported=1, cached=0, covered_sources=2, status='partial')
    assert not fixture.calls
    assert all((fixture.target / name).read_bytes() == body for name, body in old.items())
    assert files(donor.root) == reviewed
    item = next(row for row in fixture.wiki.browse()['items'] if row['id'] == fixture.group['id'])
    assert item['status'] == 'partial' and item['published_count'] == 2
    record = fixture.wiki._state()['courses'][fixture.group['id']]
    assert record['build_status'] == 'pending'
    assert fixture.wiki._verified_publication(fixture.group, record)['status'] == 'partial'
    draft, _ = fixture.wiki._verified_batch(fixture.group, record['batches'][0])
    assert draft['relations'][0]['from'] == '选择运算' and draft['relations'][0]['to'] == 'WHERE条件'
    assert draft['concepts'][0]['aliases'] == ['行过滤']
    cached = fixture.wiki.adopt_reviewed_publication(donor, only=fixture.group['id'])
    assert cached['cached'] == 1 and cached['imported'] == 0


def test_changed_md_cannot_import_old_independent_review(publication):
    fixture, donor = publication
    path = fixture.target / 'Courses/秋/数据库/课件/一.pdf.md'
    path.write_bytes(path.read_bytes() + '\n新条件'.encode())
    before = files(fixture.target)
    with pytest.raises(CompiledKnowledgeError):
        fixture.wiki.adopt_reviewed_publication(donor, only=fixture.group['id'])
    assert files(fixture.target) == before


@pytest.mark.parametrize('kind', ['review', 'concept', 'target'])
def test_modified_review_or_formal_page_does_not_overwrite(publication, kind):
    fixture, donor = publication
    source = donor
    if kind == 'target':
        fixture.wiki.adopt_reviewed_publication(donor, only=fixture.group['id'])
        source = fixture.wiki
    record = source._state()['courses'][fixture.group['id']]
    relative = record['review_path'] if kind == 'review' else record['pages'][1]['relative_path']
    path = source.root / relative
    path.write_bytes(path.read_bytes() + '\n人工修改'.encode())
    before = files(fixture.target)
    with pytest.raises(CompiledKnowledgeError):
        fixture.wiki.adopt_reviewed_publication(donor, only=fixture.group['id'])
    assert files(fixture.target) == before


def test_same_name_other_term_cannot_replace_scope(publication):
    fixture, donor = publication
    group = donor._building_snapshot()[0][0]
    donor._building_snapshot = lambda: ([{**group, 'term_id': 'term:999'}], True, [])
    before = files(fixture.target)
    with pytest.raises(CompiledKnowledgeError, match='学期课程不一致'):
        fixture.wiki.adopt_reviewed_publication(donor, only=fixture.group['id'])
    assert files(fixture.target) == before


def test_auto_rebuild_preserves_imported_batch_and_only_builds_new_sources(publication):
    fixture, donor = publication
    fixture.wiki.adopt_reviewed_publication(donor, only=fixture.group['id'])
    record = fixture.wiki._state()['courses'][fixture.group['id']]
    imported = copy.deepcopy(record['batches'][0])
    fixture.add('秋/数据库/课件/新增.pdf', '# 新来源\n新的独立条件。')
    current = next(g for g in fixture.wiki.snapshot() if g['id'] == fixture.group['id'])
    planned = fixture.wiki._plan_batches(current, record)
    assert planned[0] == imported
    assert {i for b in planned[1:] for i in b['source_ids']}.isdisjoint(imported['source_ids'])
    state = fixture.wiki._state()
    record.update(fingerprint=current['fingerprint'], batches=planned)
    state['courses'][current['id']] = record
    new_calls = []
    def request(model, system, content):
        data = json.loads(content)
        new_calls.append(data)
        # 模型短引用按本批独立编号，先核验新的输入来源标题不含旧来源。
        assert all(s['title'] != entry['title'] for s in data['sources'] for entry in fixture.group['ready'])
        return fixture.runner(model, system, content)
    fixture.wiki.runner = request
    result = fixture.wiki._compile_batches(current, record, state, lambda: False, lambda *args: None)
    assert result is not None and new_calls
    assert record['batches'][0] == imported


def test_md_change_invalidates_imported_publication_and_batch(publication):
    fixture, donor = publication
    fixture.wiki.adopt_reviewed_publication(donor, only=fixture.group['id'])
    record = fixture.wiki._state()['courses'][fixture.group['id']]
    path = fixture.target / 'Courses/秋/数据库/课件/一.pdf.md'
    path.write_bytes(path.read_bytes() + '\n新事实'.encode())
    current = next(g for g in fixture.wiki.snapshot() if g['id'] == fixture.group['id'])
    with pytest.raises(CompiledKnowledgeError):
        fixture.wiki._verified_publication(current, record)
    assert fixture.wiki._plan_batches(current, record)[0]['status'] == 'pending'
