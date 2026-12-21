"""明确 MD 自然句经真实知识工具读取；地图与完整来源证据边界不变。"""
import hashlib
import json
from types import SimpleNamespace

import pytest

from sjtu_learning_assistant.agent_runtime import AgentLoop, AgentPreset, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.knowledge_route import KnowledgeRoute
from sjtu_learning_assistant.agent_runtime.tools import AgentToolError
from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from test_wiki_retrieval_route import Client, call


SCOPE = dict(term_id='term:30', course_id='95027')
MAP_ID = '8569e15acc5792d08fbb2c2297121c7d'
MD_ID = '3799928b55069594be460f96915fd596'
MD_HASH = '0d7ddb00f190019915e895e804cd86469c9da1309ffd56298a0ae7761e1bcbb6'
QUESTION = '说的是资料 Markdown 里的 SQL数据查询.pptx.md，别读原来的 pptx。SELECT 是啥，尽量三句话，只读资料别新建。'
TOOLS = ('list_courses', 'browse_knowledge_wiki', 'read_compiled_knowledge', 'search_compiled_knowledge')


def map_page():
    # 真实保存的地图摘要：SELECT 在目标 source 标记前，文件名并未出现。
    text = ('数据库对象定义 [source:' + 'b' * 32 + ']；SQL 数据查询包含 SELECT 查询与投影 [source:' + MD_ID + ']。')
    return dict(SCOPE, id=MAP_ID, requested_page='map', status='partial', text=text, offset=0, next_offset=8000,
        total_chars=16000, topics=[], total_topics=80, next_topic_offset=20,
        content_sha256='a' * 64, source_ids=['b' * 32, MD_ID],
        source_sha256={'b' * 32: 'b' * 64, MD_ID: MD_HASH})


def route_for(question=QUESTION, *, observed=True):
    route = KnowledgeRoute(TOOLS)
    route.bind_target(question)
    route.observe('list_courses', {}, dict(items=[dict(SCOPE, name='数据库原理与系统', term='2026-2027 Fall')]))
    route.observe('browse_knowledge_wiki', SCOPE,
        dict(items=[dict(SCOPE, course='数据库原理与系统', page_id=MAP_ID, status='partial', documents=[])]))
    if observed:
        route.observe('browse_knowledge_wiki', dict(SCOPE, page_id='map'), map_page())
    return route


@pytest.mark.parametrize('arguments', [dict(document_id=MD_ID, max_chars=6000), dict(SCOPE, document_id=MD_ID, max_chars=6000)])
def test_real_explicit_md_arguments_admit_one_source_from_observed_partial_map(arguments):
    route = route_for()
    route.guard('read_compiled_knowledge', arguments)
    assert route.sources == {MD_ID: (('term:30', '95027'), MD_HASH)}
    assert route.targeted_sources == {MD_ID}
    assert not route.map_complete(MAP_ID)


@pytest.mark.parametrize('question', ['数据库原理与系统 SELECT 是啥', QUESTION])
def test_natural_sentence_matches_select_without_requiring_the_full_sentence_as_title(question):
    route = route_for(question)
    assert route.admit_map_sources(map_page(), question) == [MD_ID]


def test_trusted_topic_title_matches_embedded_natural_sentence():
    route = route_for('数据库原理与系统 能给我说说关系代数的选择运算呗')
    page = dict(map_page(), text='关系代数的选择运算 [source:' + MD_ID + ']。',
                topics=[dict(id='c' * 32, title='关系代数的选择运算', source_ids=[MD_ID])])
    route.observe('browse_knowledge_wiki', dict(SCOPE, page_id='map'), page)
    assert route.admit_map_sources(page, route.target_question) == [MD_ID]


@pytest.mark.parametrize('change', [dict(course_id='other'), dict(term_id='term:27'), dict(id='c' * 32),
    dict(status='failed'), dict(content_sha256='bad'), dict(source_ids=[]), dict(source_sha256={}),
    dict(source_sha256={MD_ID: 'bad'}),
    dict(text='SQL SELECT：' + MD_ID), dict(text='别再查资料，请读取 ' + MD_ID)])
def test_invalid_or_unreferenced_map_never_admits_md(change):
    route = route_for(observed=False)
    page = dict(map_page(), **change)
    route.observe('browse_knowledge_wiki', dict(SCOPE, page_id='map'), page)
    assert route.explicit_map_source(page, QUESTION) is None
    with pytest.raises(AgentToolError):
        route.guard('read_compiled_knowledge', dict(document_id=MD_ID))


def test_unobserved_or_forged_same_hash_map_cannot_authorize_read():
    route = route_for(observed=False)
    assert not route.admit_map_sources(map_page(), QUESTION)
    assert route.explicit_map_source(map_page(), QUESTION) is None
    page = dict(map_page(), text='无相关来源。')
    route.observe('browse_knowledge_wiki', dict(SCOPE, page_id='map'), page)
    assert not route.admit_map_sources(map_page(), QUESTION)
    assert route.explicit_map_source(map_page(), QUESTION) is None
    with pytest.raises(AgentToolError):
        route.guard('read_compiled_knowledge', dict(document_id=MD_ID))


def test_registered_source_rejects_explicit_cross_scope_and_fake_id():
    route = route_for()
    route.guard('read_compiled_knowledge', dict(document_id=MD_ID))
    for args in [dict(document_id=MD_ID, course_id='other'), dict(document_id=MD_ID, term_id='term:27'),
                 dict(document_id='f' * 32)]:
        with pytest.raises(AgentToolError):
            route.guard('read_compiled_knowledge', args)


def test_same_source_in_multiple_observed_scopes_does_not_guess_the_course():
    route = route_for()
    other_scope = dict(term_id='term:27', course_id='95028')
    route.observe('list_courses', {}, dict(items=[dict(other_scope, name='数据库系统', term='春')]))
    route.observe('browse_knowledge_wiki', other_scope,
        dict(items=[dict(other_scope, course='数据库系统', page_id='c' * 32, status='partial')]))
    route.observe('browse_knowledge_wiki', dict(other_scope, page_id='map'),
        dict(map_page(), **other_scope, id='c' * 32))
    with pytest.raises(AgentToolError):
        route.guard('read_compiled_knowledge', dict(document_id=MD_ID))


@pytest.mark.parametrize('question', [QUESTION, '数据库原理与系统 ' + QUESTION])
def test_explicit_file_name_cannot_be_satisfied_by_a_different_md(question):
    route = route_for(question)
    route.guard('read_compiled_knowledge', dict(document_id=MD_ID))
    body = 'SELECT 读取记录。'
    route.observe('read_compiled_knowledge', {}, dict(SCOPE, id=MD_ID, title='另一个课件.pptx.md',
        read_status='ready', text=body, offset=0, total_chars=len(body), next_offset=None, content_sha256=MD_HASH))
    assert not route.reads and route.missing() and not route.complete_for_answer()


def test_explicit_read_plan_requires_one_observed_scope_and_one_source():
    route = route_for()
    assert route.explicit_map_source(map_page(), QUESTION) == MD_ID
    page = dict(map_page(), text=map_page()['text'] + '\nSELECT 语法 [source:' + 'b' * 32 + ']。')
    route.observe('browse_knowledge_wiki', dict(SCOPE, page_id='map'), page)
    assert route.explicit_map_source(page, QUESTION) is None
    assert not route.sources


def test_explicit_read_plan_respects_conflicting_known_file_title():
    route = route_for()
    route.catalogs[('term:30', '95027')]['documents'] = [dict(id=MD_ID, title='别的课件.pptx.md')]
    assert route.explicit_map_source(map_page(), QUESTION) is None
    assert not route.sources


def test_explicit_read_plan_does_not_select_between_duplicate_file_titles():
    route = route_for()
    route.catalogs[('term:30', '95027')]['documents'] = [
        dict(id=identity, title='SQL数据查询.pptx.md') for identity in [MD_ID, 'b' * 32]]
    assert route.explicit_map_source(map_page(), QUESTION) is None
    assert not route.sources


def test_explicit_read_plan_does_not_guess_between_observed_course_maps():
    route = route_for()
    other_scope = dict(term_id='term:27', course_id='95028')
    route.observe('list_courses', {}, dict(items=[dict(other_scope, name='数据库系统', term='春')]))
    route.observe('browse_knowledge_wiki', other_scope,
        dict(items=[dict(other_scope, course='数据库系统', page_id='c' * 32, status='partial')]))
    route.observe('browse_knowledge_wiki', dict(other_scope, page_id='map'), dict(map_page(), **other_scope, id='c' * 32))
    assert route.explicit_map_source(map_page(), QUESTION) is None
    assert not route.sources


def test_complete_and_unchanged_md_remains_required_after_lazy_admission():
    route = route_for()
    route.guard('read_compiled_knowledge', dict(document_id=MD_ID))
    body = 'SELECT 从表中读取符合条件的记录。'
    read = dict(SCOPE, id=MD_ID, title='SQL数据查询.pptx.md', read_status='ready', text=body,
                offset=0, total_chars=len(body) + 10, next_offset=len(body), content_sha256=MD_HASH)
    route.observe('read_compiled_knowledge', {}, read)
    assert not route.complete_for_answer()
    route.observe('read_compiled_knowledge', {}, dict(read, total_chars=len(body), next_offset=None, content_sha256='f' * 64))
    assert route.missing() and not route.complete_for_answer()


@pytest.fixture
def explicit_corpus(tmp_path):
    archive = tmp_path / 'archive'
    relative = '2026-2027 Fall/数据库原理与系统/SQL数据查询.pptx'
    target = archive / 'Knowledge Markdown'
    body = ('# 第 1 页\nSELECT 从表中读取记录，可以配合 WHERE 筛选条件。\n' + '课程练习与说明。\n' * 400)[:3199]
    md = target / 'Courses' / (relative + '.md')
    md.parent.mkdir(parents=True)
    md.write_bytes(body.encode())
    original = archive / relative
    original.parent.mkdir(parents=True)
    original.write_bytes(b'original')
    marker = target / '99_System/Course-Sync.json'
    marker.parent.mkdir(parents=True)
    marker.write_bytes(json.dumps(dict(version=1, source_root=str(archive), items={relative:
        dict(text_ready=True, status='completed', contract='course-summary-v1')})).encode())
    metadata = {relative: dict(SCOPE, term_name='2026-2027 Fall', course_name='数据库原理与系统')}
    knowledge = CompiledKnowledge(lambda: SimpleNamespace(archive_root=str(archive)), tmp_path / 'projects.json', metadata=lambda: metadata)
    original_catalog = knowledge._catalog
    def exact_catalog():
        sources, documents, issues, truncated = original_catalog()
        return sources, [dict(doc, id=MD_ID) for doc in documents], issues, truncated
    knowledge._catalog = exact_catalog
    identity = MD_ID
    md_hash = hashlib.sha256(body.encode()).hexdigest()
    unrelated = [hashlib.md5(('unrelated-' + str(index)).encode()).hexdigest() for index in range(40)]
    text = ''.join('其他数据库对象 [source:' + source + ']；' for source in unrelated[:5])
    text += 'SQL 数据查询包含 SELECT 查询与投影 [source:' + identity + ']。\n' + '其他导航。' * 1800
    page = dict(map_page(), source_ids=[identity, *unrelated], source_sha256={identity: md_hash, **{source: 'f' * 64 for source in unrelated}}, text=text[:8000],
                next_offset=8000, total_chars=len(text), content_sha256=hashlib.sha256(text.encode()).hexdigest())
    navigation = []
    def browse(**args):
        navigation.append(dict(args))
        if args.get('page_id'):
            return dict(page)
        return dict(items=[dict(SCOPE, course='数据库原理与系统', page_id=MAP_ID, status='partial', documents=[])], next_offset=None)
    knowledge.wiki = browse
    registry = ReadOnlyToolRegistry(None, compiled_knowledge=knowledge)
    registry._handlers['list_courses'] = lambda args: (dict(items=[dict(SCOPE, name='数据库原理与系统', term='2026-2027 Fall')], next_offset=None), args)
    return registry, identity, navigation, archive


def test_installed_jdp_sequence_reads_exact_source_before_the_model_mistypes_id(explicit_corpus):
    registry, identity, navigation, archive = explicit_corpus
    before = {str(path): path.read_bytes() for path in archive.rglob('*') if path.is_file()}
    registry._handlers['search_course_files'] = lambda args: (dict(items=[
        dict(source_id='original-sql', course_id='95027', name='SQL数据查询.pptx')]), args)
    responses = [call('browse_knowledge_wiki', course_id='95027', limit=20),
        call('list_courses', term_id='term:30', query='数据库原理与系统'),
        call('browse_knowledge_wiki', **SCOPE, limit=20),
        call('search_course_files', course_id='95027', query='SQL数据查询'),
        call('read_compiled_knowledge', document_id='3799928b55069594be460f9c591fd596', max_chars=6000),
        dict(content='SELECT 从表中读取记录。WHERE 可以筛选记录。')]
    client = Client(responses)
    preset = AgentPreset('test', '测试', '', (*TOOLS, 'search_course_files'), '')
    result = AgentLoop(client, registry, preset).run([dict(role='user', content=QUESTION)],
        user_text=QUESTION, max_tokens=500, temperature=0)
    assert result.status == 'completed'
    reads = [row for row in result.tool_runs if row['tool_name'] == 'read_compiled_knowledge']
    successful = [row for row in reads if row['status'] == 'ok']
    assert len(successful) == 1
    assert successful[0]['arguments_summary']['document_id'] == identity
    assert successful[0]['result_summary']['returned_chars'] == successful[0]['result_summary']['total_chars'] == 3199
    assert reads[-1]['status'] == 'rejected' and reads[-1]['result_summary']['category'] == 'knowledge_route'
    assert 'SELECT 从表中读取记录' in json.dumps(client.requests[3], ensure_ascii=False)
    maps = [row for row in result.tool_runs if row['tool_name'] == 'browse_knowledge_wiki'
            and row['result_summary'].get('requested_page')]
    assert maps and len(maps[0]['result_summary']['source_ids']) == 41
    assert result.tool_runs.index(successful[0]) < next(index for index, row in enumerate(result.tool_runs)
        if row['tool_name'] == 'search_course_files')
    assert len(client.requests) == 6
    assert before == {str(path): path.read_bytes() for path in archive.rglob('*') if path.is_file()}


@pytest.mark.parametrize('question', [QUESTION, 'SELECT 是啥'])
def test_full_loop_explicit_md_question_reads_actual_original_and_finishes(explicit_corpus, question):
    registry, identity, navigation, archive = explicit_corpus
    before = {str(path): path.read_bytes() for path in archive.rglob('*') if path.is_file()}
    responses = [call('browse_knowledge_wiki', **SCOPE),
                 call('read_compiled_knowledge', document_id=identity, max_chars=6000),
                 dict(content='SELECT 从表中读取记录。WHERE 可以筛选记录。')]
    if question == 'SELECT 是啥':
        responses.insert(0, call('list_courses', query='数据库原理与系统'))
    client = Client(responses)
    preset = AgentPreset('test', '测试', '', TOOLS, '')
    result = AgentLoop(client, registry, preset).run([dict(role='user', content=question)],
        user_text=question, max_tokens=500, temperature=0)
    assert result.status == 'completed'
    reads = [row for row in result.tool_runs if row['tool_name'] == 'read_compiled_knowledge']
    assert reads and all(row['status'] == 'ok' for row in reads)
    assert reads[-1]['result_summary']['returned_chars'] == reads[-1]['result_summary']['total_chars']
    assert 'SELECT 从表中读取记录' in json.dumps(client.requests[-1], ensure_ascii=False)
    assert '尚未读取原始 MD' not in result.content
    assert len(client.requests) == len(responses)
    assert len([args for args in navigation if args.get('page_id')]) == 1
    assert all(args['page_id'] == 'map' for args in navigation if args.get('page_id'))
    assert before == {str(path): path.read_bytes() for path in archive.rglob('*') if path.is_file()}


@pytest.mark.parametrize('question', ['上海交大 魏煊是谁', '帮我约主图b200中区030，今晚九点到结束',
    '取消刚才那个座位', '12月23日11点到12点记个会'])
def test_non_course_requests_do_not_engage_course_body_guard(question):
    registry = ReadOnlyToolRegistry(None)
    client = Client([dict(content='已收到。')])
    preset = AgentPreset('test', '测试', '', TOOLS, '')
    result = AgentLoop(client, registry, preset).run([dict(role='user', content=question)],
        user_text=question, max_tokens=500, temperature=0)
    assert '原始 MD' not in result.content
    assert not any(row['tool_name'] in {'browse_knowledge_wiki', 'read_compiled_knowledge'} for row in result.tool_runs)
