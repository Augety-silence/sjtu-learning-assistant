"""按实际 SQL 任务的二次引文核验失败保留可用答案，拒绝虚构引文。"""
import pytest

from sjtu_learning_assistant.agent_runtime import AgentLoop, AgentPreset, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.knowledge_evidence import KnowledgeEvidence
from test_knowledge_answer_evidence import BODY, read
from test_wiki_retrieval_route import corpus, catalog, Client, call, TOOLS


def test_mixed_valid_and_unverified_quotes_keep_verified_paragraph_and_correct_page():
    evidence = KnowledgeEvidence()
    read(evidence, BODY)
    correct = '第25页指出“关系代数是一种过程化查询语言，通过描述对关系的运算来表达查询、获取数据。”'
    wrong = '第99页写明“数据库可以无限复制所有用户数据而不需要任何授权”。'
    retained = evidence.retain_verified_paragraphs(correct + '\n\n' + wrong)
    assert retained is not None
    content, corrections, omitted = retained
    assert '第24页指出' in content and '关系代数是一种过程化查询语言' in content
    assert wrong not in content and '无限复制' not in content and '第99页' not in content
    assert '部分直接引文无法核验' in content and omitted == 1
    assert corrections[0]['verified_page'] == 24
    assert evidence.verify_answer(content)[2] == []


@pytest.mark.parametrize('prefix', ['', '# SQL 查询\n\n', '来源：已读课件\n\n'])
def test_all_invalid_quotes_never_become_an_answer_by_removing_quote_marks(prefix):
    evidence = KnowledgeEvidence()
    read(evidence, BODY)
    assert evidence.retain_verified_paragraphs(prefix + '第99页指出“完全不存在的虚构查询过程和结论”。') is None


def test_ambiguous_page_drops_whole_claim_and_preserves_other_verified_paragraph():
    evidence = KnowledgeEvidence()
    phrase = '关系代数是一种过程化查询语言。'
    read(evidence, '## 第 23 页\n' + phrase, identity='one')
    read(evidence, '## 第 24 页\n' + phrase, identity='two')
    content = '第23页指出“' + phrase + '”\n\n第25页指出“' + phrase + '”'
    retained = evidence.retain_verified_paragraphs(content)
    assert retained is not None and '第23页指出' in retained[0] and '第25页' not in retained[0]
    assert retained[2] == 1 and evidence.verify_answer(retained[0])[2] == []


def test_changed_source_or_incomplete_source_cannot_retain_old_claim_as_verified():
    evidence = KnowledgeEvidence()
    read(evidence, BODY, fingerprint='original')
    read(evidence, '## 第1页\n资料已更新，不能沿用旧引文。', fingerprint='changed')
    original = '第23页指出“关系操作可以通过关系运算进行表示。本质上是一种形式化的关系查询语言。”'
    assert evidence.retain_verified_paragraphs(original) is None
    evidence = KnowledgeEvidence()
    read(evidence, BODY, total=len(BODY) + 1)
    assert evidence.retain_verified_paragraphs(original + '\n\n第999页指出“虚构内容完全没有原文的任何依据”。') is None


def test_retention_never_rescues_source_with_overlap_conflict():
    evidence = KnowledgeEvidence()
    read(evidence, BODY)
    read(evidence, '不同正文', offset=0, total=len(BODY))
    assert evidence.retain_verified_paragraphs('真实回答。\n\n第99页指出“完全虚构的内容没有任何原文依据”。') is None


@pytest.mark.parametrize('has_usable_paragraph', [True, False])
def test_second_citation_failure_keeps_original_sources_and_never_rereads(corpus, has_usable_paragraph):
    knowledge, wiki, _ = corpus
    item = catalog(wiki)
    invalid = '第999页指出“数据库可以无限复制所有用户数据而不需要任何授权”。'
    answer = ('选择运算按条件过滤行，与 WHERE 查询对应。\n\n' if has_usable_paragraph else '') + invalid
    client = Client([call('browse_knowledge_wiki', term_id='term:30', course_id='DB1'),
        call('browse_knowledge_wiki', page_id=item['topics'][0]['id']),
        dict(content=answer), dict(content=answer)])
    events = []
    result = AgentLoop(client, ReadOnlyToolRegistry(None, compiled_knowledge=knowledge),
        AgentPreset('test', '测试', '', TOOLS, '')).run(
            [dict(role='user', content='解释选择运算')], user_text='解释选择运算',
            max_tokens=800, temperature=0, event_callback=lambda k, p: events.append((k, p)))
    assert len(client.requests) == 4
    assert len([row for row in result.tool_runs if row['tool_name'] == 'read_compiled_knowledge']) == 2
    assert invalid not in result.content and '无限复制' not in result.content
    if has_usable_paragraph:
        assert result.status == 'completed' and '选择运算按条件过滤行' in result.content
        assert '部分直接引文无法核验' in result.content
        assert '关系.pdf.md' in result.content and 'SQL.pdf.md' in result.content
        assert any(k == 'status' and p.get('state') == 'citation_omitted' for k, p in events)
    else:
        assert result.status == 'failed' and '引文无法核验' in result.content
