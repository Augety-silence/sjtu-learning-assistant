"""实际 Wiki/MD/工具循环回归；模型响应受控，检索与指纹校验不替换。"""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from sjtu_learning_assistant.agent_runtime import AgentLoop, AgentPreset, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.knowledge_route import KnowledgeRoute
from sjtu_learning_assistant.agent_runtime.tools import AgentToolError, _bounded_payload
from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from sjtu_learning_assistant.knowledge_wiki import CourseWiki

TOOLS = ('browse_knowledge_wiki', 'read_compiled_knowledge', 'search_compiled_knowledge')


class Client:
    def __init__(self, responses):
        self.responses, self.requests = iter(responses), []

    def chat_completion(self, messages, **kwargs):
        self.requests.append(json.loads(json.dumps(messages)))
        return next(self.responses)


def call(name, **args):
    return {'content': '', 'tool_calls': [{'id': name, 'type': 'function',
            'function': {'name': name, 'arguments': json.dumps(args)}}]}


@pytest.fixture
def corpus(tmp_path):
    archive = tmp_path / '中文 空格课程'
    target = archive / 'Knowledge Markdown'
    state = {'version': 1, 'source_root': str(archive), 'items': {}}
    metadata = {}
    for term, course, name, body, status in [
        ('秋', 'DB1', '关系.pdf', '# 关系代数\n选择运算按条件过滤行。', 'completed'),
        ('秋', 'DB1', 'SQL.pdf', '# SQL\nWHERE 条件对应选择运算。', 'completed'),
        ('秋', 'DB1', '未完成.pdf', '# 未完成\n尚未审校内容。', 'pending'),
        ('春', 'DB2', '事务.pdf', '# 事务\n事务具有原子性。', 'completed'),
    ]:
        relative = f'{term}/数据库/{name}'
        original = archive / relative
        original.parent.mkdir(parents=True, exist_ok=True)
        original.write_bytes(b'original')
        md = target / 'Courses' / (relative + '.md')
        md.parent.mkdir(parents=True, exist_ok=True)
        md.write_bytes(body.encode('utf-8'))  # 明确字节口径，Windows 不隐式转 CRLF。
        state['items'][relative] = {'text_ready': True, 'status': status, 'contract': 'course-summary-v1'}
        metadata[relative] = dict(term_id='term:30' if term == '秋' else 'term:27', course_id=course,
                                  term_name=term, course_name='数据库')
    marker = target / '99_System/Course-Sync.json'
    marker.parent.mkdir(parents=True)
    marker.write_bytes(json.dumps(state).encode())
    knowledge = CompiledKnowledge(lambda: SimpleNamespace(archive_root=str(archive)), tmp_path / 'projects.json', metadata=lambda: metadata)

    def runner(model, system, content):
        sources = json.loads(content)['sources']
        ids = [s['id'] for s in sources]
        if 'draft' in json.loads(content):
            return json.dumps(dict(approved=True, covered_documents=ids, issues=[]))
        return json.dumps(dict(title='课程知识地图', overview='过滤与查询 ' + f'[source:{ids[0]}]',
                              covered_documents=ids, concepts=[dict(name='选择运算', aliases=['只留下符合要求的记录'],
                              markdown='按条件过滤行与 WHERE 对应。 ' + ' '.join(f'[source:{i}]' for i in ids),
                              source_ids=ids)], relations=[]), ensure_ascii=False)
    wiki = CourseWiki(knowledge, runner)
    knowledge.wiki = wiki.browse
    wiki._persist(dict(version=1, contract="course-wiki-v1", courses={g["id"]: dict(batches=wiki._plan_batches(g, {})) for g in wiki.snapshot()}))
    wiki.refresh()
    return knowledge, wiki, archive


def catalog(wiki):
    return wiki.browse(term_id='term:30', course_id='DB1')['items'][0]


def run(corpus, responses, max_steps=6):
    knowledge, _, _ = corpus
    registry = ReadOnlyToolRegistry(None, compiled_knowledge=knowledge)
    client = Client(responses)
    selected = AgentPreset('test', '测试', '', TOOLS, '按本轮真实资料回答。')
    result = AgentLoop(client, registry, selected, max_steps=max_steps).run(
        [{'role': 'user', 'content': '秋季数据库：怎么只留下符合要求的记录？'}],
        user_text='秋季数据库：怎么只留下符合要求的记录？', max_tokens=500, temperature=0)
    return result, client


def test_semantic_cross_file_route_reads_map_concept_and_each_source(corpus):
    _, wiki, archive = corpus
    item = catalog(wiki)
    before = {str(p): p.read_bytes() for p in archive.rglob('*') if p.is_file()}
    result, client = run(corpus, [
        call('browse_knowledge_wiki', term_id='term:30', course_id='DB1'),
        call('browse_knowledge_wiki', page_id=item['topics'][0]['id']),
        {'content': 'WHERE 对记录按条件过滤。'},
    ])
    assert result.status == 'completed'
    names = [r['tool_name'] for r in result.tool_runs]
    assert names == ['browse_knowledge_wiki'] * 4 + ['read_compiled_knowledge'] * 2
    assert all(r.get('reason') == 'wiki_source_verification' for r in result.tool_runs[-2:])
    assert '选择运算按条件过滤行' in json.dumps(client.requests[-1], ensure_ascii=False)
    assert 'WHERE 条件对应选择运算' in json.dumps(client.requests[-1], ensure_ascii=False)
    assert '关系.pdf.md' in result.content and 'SQL.pdf.md' in result.content
    assert before == {str(p): p.read_bytes() for p in archive.rglob('*') if p.is_file()}


def test_scoped_short_references_read_actual_map_concept_and_originals(corpus):
    _, wiki, _ = corpus
    scope = dict(term_id='term:30', course_id='DB1')
    result, client = run(corpus, [call('browse_knowledge_wiki', **scope),
                                call('browse_knowledge_wiki', page_id='topic:1', **scope),
                                {'content': 'WHERE 按条件过滤行。'}])
    assert result.status == 'completed'
    pages = [r for r in result.tool_runs if r['result_summary'].get('requested_page')]
    assert [r['result_summary']['requested_page'] for r in pages] == ['map', 'topic:1']
    assert pages[0]['result_summary']['id'] == catalog(wiki)['page_id']
    assert len([r for r in result.tool_runs if r['tool_name'] == 'read_compiled_knowledge']) == 2
    from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledgeError
    with pytest.raises(CompiledKnowledgeError, match='必须指定'):
        wiki.browse(page_id='map')
    with pytest.raises(CompiledKnowledgeError):
        wiki.browse(page_id='topic:999', **scope)


def test_course_beyond_first_page_automatically_reads_map_then_verifies_selected_concept(corpus):
    knowledge, _, _ = corpus
    registry = ReadOnlyToolRegistry(None, compiled_knowledge=knowledge)
    offsets = []
    def courses(args):
        offset = args.get('offset', 0)
        offsets.append(offset)
        if offset == 0:
            items = [dict(name='其他课程', term='冬', term_id='term:99', course_id='other')]
        else:
            items = [dict(name='数据库', term='秋', term_id='term:30', course_id='DB1')]
        return dict(items=items, next_offset=50 if offset == 0 else None), dict(offset=offset)
    registry._handlers['list_courses'] = courses
    client = Client([call('browse_knowledge_wiki', term_id='term:30', course_id='DB1', page_id='topic:1'),
                     dict(content='WHERE 按条件过滤行。')])
    selected = AgentPreset('test', '测试', '', (*TOOLS, 'list_courses'), '')
    question = '秋季数据库课程：怎么只留下符合要求的记录？'
    result = AgentLoop(client, registry, selected).run([dict(role='user', content=question)],
                                                      user_text=question, max_tokens=500, temperature=0)
    assert result.status == 'completed'
    assert offsets == [0, 50]
    assert '课程知识地图' in json.dumps(client.requests[0], ensure_ascii=False)
    evidence = [r for r in result.tool_runs if r['result_summary'].get('requested_page')]
    assert [r['result_summary']['requested_page'] for r in evidence] == ['map', 'topic:1']
    assert len([r for r in result.tool_runs if r['tool_name'] == 'read_compiled_knowledge']) == 2
    assert not any(r['tool_name'] == 'search_compiled_knowledge' for r in result.tool_runs)


def test_later_page_same_name_course_requires_term_before_any_map_read(corpus):
    knowledge, _, _ = corpus
    registry = ReadOnlyToolRegistry(None, compiled_knowledge=knowledge)
    def courses(args):
        later = args.get('offset', 0) > 0
        item = dict(name='数据库', term='春' if later else '秋', term_id='term:27' if later else 'term:30',
                    course_id='DB2' if later else 'DB1')
        return dict(items=[item], next_offset=None if later else 50), {}
    registry._handlers['list_courses'] = courses
    client = Client([])
    selected = AgentPreset('test', '测试', '', (*TOOLS, 'list_courses'), '')
    question = '数据库课程如何过滤记录？'
    result = AgentLoop(client, registry, selected).run([dict(role='user', content=question)],
                                                      user_text=question, max_tokens=500, temperature=0)
    assert '多个学期' in result.content
    assert not client.requests
    assert not any(r['result_summary'].get('requested_page') for r in result.tool_runs)


@pytest.mark.parametrize('change, reason', [('missing', 'wiki_pending'), ('source', 'wiki_stale'), ('page', 'wiki_unreadable')])
def test_unavailable_wiki_has_explicit_keyword_fallback(corpus, change, reason):
    _, wiki, archive = corpus
    if change == 'missing':
        wiki.marker.unlink()
    elif change == 'source':
        (archive / 'Knowledge Markdown/Courses/秋/数据库/SQL.pdf.md').write_bytes('# SQL\nWHERE 条件对应选择运算，保留符合条件的行。'.encode())
    else:
        p = wiki.root / wiki._state()['courses'][catalog(wiki)['id']]['pages'][0]['relative_path']
        p.write_bytes(b'changed')
    item = catalog(wiki)
    assert item['fallback_reason'] == reason
    result, _ = run(corpus, [call('browse_knowledge_wiki', term_id='term:30', course_id='DB1'),
                            call('search_compiled_knowledge', query='WHERE', term_id='term:30', course_id='DB1'),
                            {'content': '依据已读 SQL，WHERE 按条件过滤。'}])
    assert result.status == 'completed'
    search = next(r for r in result.tool_runs if r['tool_name'] == 'search_compiled_knowledge')
    assert search['arguments_summary']['fallback_reason'] == reason
    assert reason in result.content
    assert 'SQL.pdf.md' in result.content


def test_healthy_wiki_blocks_keyword_shortcut(corpus):
    result, _ = run(corpus, [call('browse_knowledge_wiki', term_id='term:30', course_id='DB1'),
                            call('search_compiled_knowledge', query='WHERE', term_id='term:30', course_id='DB1'),
                            {'content': '根据目录已经查证。'}], max_steps=3)
    assert result.status == 'failed'
    assert result.tool_runs[-1]['status'] == 'rejected'
    assert result.tool_runs[-1]['result_summary']['category'] == 'knowledge_route'


def test_wiki_without_original_read_permission_cannot_complete(corpus):
    knowledge, wiki, _ = corpus
    item = catalog(wiki)
    client = Client([call('browse_knowledge_wiki', term_id='term:30', course_id='DB1'),
                     call('browse_knowledge_wiki', page_id=item['page_id']),
                     call('browse_knowledge_wiki', page_id=item['topics'][0]['id']),
                     {'content': 'Wiki 综合内容已经核验。'}])
    selected = AgentPreset('test', '测试', '', ('browse_knowledge_wiki',), '')
    result = AgentLoop(client, ReadOnlyToolRegistry(None, compiled_knowledge=knowledge), selected, max_steps=4).run(
        [{'role': 'user', 'content': '秋季数据库课程如何过滤记录？'}],
        user_text='秋季数据库课程如何过滤记录？', max_tokens=500, temperature=0)
    assert result.status == 'failed'
    assert '没有原始 MD 读取权限' in result.content
    assert not any(r['tool_name'] == 'read_compiled_knowledge' for r in result.tool_runs)


def test_page_failure_refreshes_catalog_before_classifying_fallback(corpus):
    knowledge, wiki, _ = corpus
    route = KnowledgeRoute(TOOLS)
    args = dict(term_id='term:30', course_id='DB1')
    item = catalog(wiki)
    route.observe('browse_knowledge_wiki', args, wiki.browse(**args))
    page = wiki._state()['courses'][item['id']]['pages'][0]
    (wiki.root / page['relative_path']).write_bytes(b'changed after catalog')
    registry = ReadOnlyToolRegistry(None, compiled_knowledge=knowledge)
    with pytest.raises(AgentToolError):
        registry.execute('browse_knowledge_wiki', dict(args, page_id=item['page_id']), TOOLS)
    route.observe('browse_knowledge_wiki', args, dict(error='页面不可用', category='knowledge_unavailable'))
    with pytest.raises(AgentToolError, match='重新浏览目录'):
        route.guard('search_compiled_knowledge', dict(args, query='WHERE'))
    route.observe('browse_knowledge_wiki', args, wiki.browse(**args))
    search = dict(args, query='WHERE')
    route.guard('search_compiled_knowledge', search)
    assert search['fallback_reason'] == 'wiki_unreadable'


def test_course_knowledge_ui_help_uses_guide_without_requiring_course_evidence(corpus):
    knowledge, _, _ = corpus
    client = Client([{'content': '打开课程知识库页面，再选择课程。'}])
    selected = AgentPreset('test', '测试', '', (*TOOLS, 'get_app_guide'), '')
    question = '这个软件的课程知识库怎么使用？'
    result = AgentLoop(client, ReadOnlyToolRegistry(None, compiled_knowledge=knowledge), selected).run(
        [{'role': 'user', 'content': question}], user_text=question, max_tokens=500, temperature=0)
    assert result.status == 'completed'
    assert result.tool_runs[0]['tool_name'] == 'get_app_guide'
    assert not any(r['tool_name'] == 'read_compiled_knowledge' for r in result.tool_runs)


def test_unreadable_original_does_not_complete_from_wiki(corpus):
    knowledge, wiki, _ = corpus
    item = catalog(wiki)
    real_read = knowledge.read
    def unreadable(**args):
        if args['document_id'] == wiki.browse(page_id=item['topics'][0]['id'])['source_ids'][0]:
            from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledgeError
            raise CompiledKnowledgeError('原 MD 不可读。')
        return real_read(**args)
    with patch.object(knowledge, 'read', unreadable):
        result, _ = run(corpus, [call('browse_knowledge_wiki', term_id='term:30', course_id='DB1'),
                                call('browse_knowledge_wiki', page_id=item['page_id']),
                                call('browse_knowledge_wiki', page_id=item['topics'][0]['id']),
                                {'content': '所有原文已查证。'}], max_steps=4)
    assert result.status == 'failed'
    assert '尚未读取原始 MD' in result.content


def test_same_name_courses_require_term_and_wrong_term_page_is_rejected(corpus):
    _, wiki, _ = corpus
    route = KnowledgeRoute((*TOOLS, 'list_courses'))
    route.observe('list_courses', {}, {'items': [dict(name='数据库', term='秋', term_id='term:30', course_id='DB1'),
                                              dict(name='数据库', term='春', term_id='term:27', course_id='DB2')]})
    assert '多个学期' in route.ambiguity('数据库怎么过滤记录')
    assert not route.ambiguity('秋数据库怎么过滤记录')
    args = dict(term_id='term:30', course_id='DB1')
    route.observe('browse_knowledge_wiki', args, wiki.browse(**args))
    with pytest.raises(AgentToolError, match='不一致'):
        route.guard('browse_knowledge_wiki', dict(page_id=catalog(wiki)['page_id'], term_id='term:27'))


def test_source_hash_change_rejects_old_wiki_evidence(corpus):
    knowledge, wiki, archive = corpus
    route = KnowledgeRoute(TOOLS)
    item = catalog(wiki)
    args = dict(term_id='term:30', course_id='DB1')
    route.observe('browse_knowledge_wiki', args, wiki.browse(**args))
    concept = wiki.browse(page_id=item['topics'][0]['id'])
    route.observe('browse_knowledge_wiki', dict(page_id=concept['id']), concept)
    for identity in concept['source_ids']:
        read = knowledge.read(identity)
        read['content_sha256'] = 'changed'
        route.observe('read_compiled_knowledge', dict(document_id=identity), read)
    assert '指纹不一致' in route.missing()


def test_context_clipping_preserves_exact_byte_text_offsets():
    result = _bounded_payload(dict(text='中\r\n' * 20000, offset=73, next_offset=99999))
    assert result['next_offset'] == 73 + len(result['text'])


def test_concept_directory_pages_without_skipping_topics(corpus, tmp_path):
    knowledge, _, _ = corpus
    def runner(model, system, content):
        data = json.loads(content)
        ids = [s['id'] for s in data['sources']]
        if 'draft' in data:
            return json.dumps(dict(approved=True, covered_documents=ids, issues=[]))
        cite = ' '.join(f'[source:{i}]' for i in ids)
        return json.dumps(dict(title='知识地图', overview='来源关系 ' + cite, covered_documents=ids,
                              concepts=[dict(name=f'{ids[0][:8]}-概念{i}', aliases=[], markdown='来源概念 ' + cite,
                                             source_ids=ids) for i in range(20)], relations=[]))
    wiki = CourseWiki(knowledge, runner, output_root=tmp_path / 'isolated')
    groups = wiki.snapshot()
    wiki._persist(dict(version=1, contract='course-wiki-v1', courses={g['id']: dict(batches=[
        dict(source_ids=[d['id']], cache_key=wiki._batch_key(g, [d['id']]), status='pending')
        for d in g['ready']]) for g in groups}))
    assert wiki.refresh()['built'] == 2
    page = catalog(wiki)['page_id']
    assert len(wiki.browse(page_id=page)['topics']) == 40  # Dashboard 的完整目录协议。
    registry = ReadOnlyToolRegistry(None, compiled_knowledge=knowledge)
    knowledge.wiki = wiki.browse
    assert len(registry.execute('browse_knowledge_wiki', dict(page_id=page), TOOLS).result['topics']) == 20
    route = KnowledgeRoute(TOOLS)
    scope = dict(term_id='term:30', course_id='DB1')
    route.observe('browse_knowledge_wiki', scope, wiki.browse(**scope))
    last = wiki.browse(page_id=page, offset=wiki.browse(page_id=page)['total_chars'] - 1, topic_offset=35, topic_limit=7)
    route.observe('browse_knowledge_wiki', dict(page_id=page), last)
    assert not route.map_complete(page)
    with pytest.raises(AgentToolError, match='先读取地图'):
        route.guard('search_compiled_knowledge', dict(scope, query='主题', fallback_reason='wiki_topic_missing'))
    topics, offset = [], 0
    while True:
        result = wiki.browse(page_id=page, topic_offset=offset, topic_limit=7, max_chars=12000)
        route.observe('browse_knowledge_wiki', dict(page_id=page), result)
        topics.extend(t['id'] for t in result['topics'])
        offset = result['next_topic_offset']
        if offset is None:
            break
    assert len(topics) == len(set(topics)) == 40
    assert route.map_complete(page)
    args = dict(scope, query='主题', fallback_reason='wiki_topic_missing')
    route.guard('search_compiled_knowledge', args)
    assert args['fallback_reason'] == 'wiki_topic_missing'


def test_partial_wiki_missing_topic_records_reason_and_retains_scope(corpus):
    _, wiki, _ = corpus
    item = catalog(wiki)
    assert item['status'] == 'partial'
    result, _ = run(corpus, [call('browse_knowledge_wiki', term_id='term:30', course_id='DB1'),
                            call('browse_knowledge_wiki', page_id=item['page_id'], max_chars=12000),
                            call('search_compiled_knowledge', query='尚未审校', term_id='term:30', course_id='DB1',
                                 fallback_reason='wiki_partial'),
                            {'content': '只依据已读取的待处理 MD，不声称独立审校完成。'}])
    assert result.status == 'completed'
    assert 'wiki_partial' in result.content
    assert '未完成.pdf.md' in result.content


def test_live_status_distinguishes_partial_pending_and_stale(corpus):
    knowledge, wiki, archive = corpus
    result = knowledge.compilation_status()['wiki']
    assert result['courses_by_status'] == dict(completed=1, partial=1, pending=0, failed=0)
    assert result['covered_sources'] == 3
    (archive / 'Knowledge Markdown/Courses/秋/数据库/SQL.pdf.md').write_bytes(b'# Changed\nNew source.')
    result = knowledge.compilation_status()['wiki']
    assert result['courses_by_status'] == dict(completed=1, partial=0, pending=1, failed=0)
    assert result['stale_courses'] == 1
    assert result['covered_sources'] == 1


def test_failed_wiki_has_failed_publication_state_and_reason(corpus):
    _, wiki, _ = corpus
    group = next(g for g in wiki.snapshot() if g['course_id'] == 'DB1')
    state = wiki._state()
    state['courses'][group['id']] = dict(fingerprint=group['fingerprint'], status='failed', build_status='failed',
                                       error_category='source_validation', error='来源审校未通过。')
    wiki._persist(state)
    item = catalog(wiki)
    assert item['status'] == item['build_status'] == 'failed'
    assert item['fallback_reason'] == 'wiki_failed'
    from scripts.verify_wiki_retrieval import inventory
    report = inventory(corpus[0], wiki)
    course = next(c for c in report['courses'] if c['course_id'] == 'DB1')
    assert course['current_status'] == course['build_status'] == 'failed'
    result, _ = run(corpus, [call('browse_knowledge_wiki', term_id='term:30', course_id='DB1'),
                            call('search_compiled_knowledge', query='WHERE', term_id='term:30', course_id='DB1'),
                            {'content': '基于已读原始 MD 的 SQL 段落回答。'}])
    assert result.status == 'completed'
    assert 'wiki_failed' in result.content


def test_zero_tool_course_answer_cannot_claim_directory_is_evidence(corpus):
    knowledge, _, _ = corpus
    client = Client([{'content': '根据目录已经查证 WHERE。'}, {'content': '已经查证。'}])
    selected = AgentPreset('test', '测试', '', TOOLS, '按真实资料回答。')
    result = AgentLoop(client, ReadOnlyToolRegistry(None, compiled_knowledge=knowledge), selected, max_steps=2).run(
        [{'role': 'user', 'content': '这门课程如何过滤记录？'}], user_text='这门课程如何过滤记录？', max_tokens=500, temperature=0)
    assert result.status == 'failed'
    assert '尚未读取原始 MD' in result.content


def test_multiturn_inherits_user_course_and_reads_fresh_sources(corpus):
    knowledge, wiki, _ = corpus
    item = catalog(wiki)
    client = Client([call('browse_knowledge_wiki', term_id='term:30', course_id='DB1'),
                     call('browse_knowledge_wiki', page_id=item['page_id']),
                     call('browse_knowledge_wiki', page_id=item['topics'][0]['id']),
                     {'content': 'WHERE 对输入关系按条件过滤。'}])
    selected = AgentPreset('test', '测试', '', TOOLS, '')
    result = AgentLoop(client, ReadOnlyToolRegistry(None, compiled_knowledge=knowledge), selected).run(
        [{'role': 'user', 'content': '秋季数据库课程如何过滤记录？'},
         {'role': 'assistant', 'content': '上一轮尚未核验的说法。'},
         {'role': 'user', 'content': '那为什么能过滤？'}],
        user_text='那为什么能过滤？', max_tokens=500, temperature=0)
    assert result.status == 'completed'
    assert '秋季数据库课程如何过滤记录' in json.dumps(client.requests[0], ensure_ascii=False)
    assert '秋季数据库课程如何过滤记录' in AgentLoop._followup_question([dict(role='user', content='秋季数据库课程如何过滤记录？'), dict(role='assistant', content='旧回答'), dict(role='user', content='那为什么能过滤？')], '那为什么能过滤？')
    reads = [r for r in result.tool_runs if r['tool_name'] == 'read_compiled_knowledge']
    assert len(reads) == 2
    assert all(r['result_summary']['term_id'] == 'term:30' for r in reads)


def test_source_addition_recovers_only_independently_reviewed_batches_without_model(corpus):
    knowledge, wiki, archive = corpus
    before = {str(p): p.read_bytes() for p in archive.rglob('*') if p.is_file()}
    group = next(g for g in wiki.snapshot() if g['course_id'] == 'DB1')
    marker = archive / 'Knowledge Markdown/99_System/Course-Sync.json'
    state = json.loads(marker.read_text())
    relative = '秋/数据库/新资料.pdf'
    original = archive / relative
    original.write_bytes(b'new original')
    md = archive / 'Knowledge Markdown/Courses' / (relative + '.md')
    md.write_bytes('# 新的主题\n新资料没有经过 Wiki 来源审校。'.encode())
    state['items'][relative] = dict(text_ready=True, status='completed', contract='course-summary-v1')
    marker.write_bytes(json.dumps(state).encode())
    old_metadata = knowledge.metadata()
    knowledge.metadata = lambda: {**old_metadata, relative: dict(term_id='term:30', course_id='DB1', term_name='秋', course_name='数据库')}
    assert catalog(wiki)['fallback_reason'] == 'wiki_stale'
    with patch.object(wiki, 'runner', side_effect=AssertionError('不能调用模型')):
        result = wiki.recover_publications(only=group['id'])
    assert result['recovered'] == 1
    assert result['covered_sources'] == 2
    current = catalog(wiki)
    assert current['status'] == 'partial'
    assert current['published_count'] == 2
    assert current['document_count'] == 4
    assert current['fallback_reason'] == ''
    assert current['build_status'] == 'pending'
    for path, payload in before.items():
        if Path(path) not in {marker, wiki.marker}:
            assert Path(path).read_bytes() == payload
    assert wiki.recover_publications(only=group['id'])['recovered'] == 0


def test_single_publication_requires_persisted_source_review(corpus, tmp_path):
    knowledge, original, _ = corpus
    wiki = CourseWiki(knowledge, original.runner, output_root=tmp_path / 'single')
    wiki.refresh()
    page = catalog(wiki)['page_id']
    record = wiki._state()['courses'][catalog(wiki)['id']]
    review = wiki.root / Path(record['pages'][0]['relative_path']).parent / 'review.json'
    review.unlink()
    assert catalog(wiki)['fallback_reason'] == 'wiki_unreadable'
    from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledgeError
    with pytest.raises(CompiledKnowledgeError):
        wiki.browse(page_id=page)
