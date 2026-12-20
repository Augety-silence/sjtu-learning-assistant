"""已读分页、实际引文、预算和工具次序的独立行为回归。"""
import json
import threading
import time
from types import SimpleNamespace

import pytest

from sjtu_learning_assistant.agent_runtime import AgentLoop, AgentPreset, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.knowledge_evidence import KnowledgeEvidence
from sjtu_learning_assistant.agent_runtime.knowledge_route import KnowledgeRoute
from test_wiki_retrieval_route import corpus, call, Client, run, catalog
from test_chat_request_interrupt_20261124 import endpoint


BODY = ('# 原 MD\n## 第 23 页\n关系操作可以通过关系运算进行表示。本质上是一种形式化的关系查询语言。\n'
        '## 第 24 页\n关系代数是一种过程化查询语言，通过描述对关系的运算来表达查询、获取数据。\n'
        '## 第 25 页\nSQL是一种非过程化查询语言。\n## 第 46 页\n这里讲1:1关系映射。\n')
ANSWER = ('第24页指出“关系操作可以通过关系运算进行表示……本质上是一种形式化的关系查询语言”；'
          '第25页明确“关系代数是一种过程化查询语言，通过描述对关系的运算来表达查询、获取数据”。')


def exam_route(body, *, complete=True):
    route = KnowledgeRoute(('browse_knowledge_wiki', 'read_compiled_knowledge'))
    route.observe('read_compiled_knowledge', dict(document_id='deque'), dict(id='deque',
        read_status='ready', text=body, offset=0, total_chars=len(body) + (0 if complete else 10),
        next_offset=None if complete else len(body), content_sha256='a' * 64))
    return route


@pytest.mark.parametrize('answer', [
    '课程资料讲到双端队列定义和练习，但不能确认是否会考。',
    '双端队列允许两端操作，无法确认会考。',
    '双端队列在习题中出现，未必考。',
    '资料有双端队列内容，不能判断不考。',
    '资料有双端队列内容，没有说必考。',
    '资料有双端队列内容，并非必考。',
    '资料有双端队列内容，必考不代表老师已确认。',
])
def test_exam_guard_keeps_concept_facts_and_explicit_uncertainty(answer):
    route = exam_route('# 第33页\n双端队列允许首尾两端插入和删除。')
    result = route.ground_exam_answer(answer, '数据结构 双端队列考嘛')
    assert answer in result and '考试范围' in result


@pytest.mark.parametrize('assertion', ['双端队列必考', '双端队列会考', '双端队列不考', '双端队列肯定会考'])
def test_exam_guard_removes_only_unsupported_exam_clause(assertion):
    route = exam_route('# 第33页\n双端队列允许首尾两端插入和删除。')
    answer = '双端队列支持两端插入删除，' + assertion + '。'
    result = route.ground_exam_answer(answer, '数据结构 双端队列考嘛')
    assert '双端队列支持两端插入删除。' in result
    assert assertion not in result and '考试范围' in result


@pytest.mark.parametrize('extra', ['期末考试安排另行通知。', '考试范围尚未发布。', '考试范围：栈必考。',
    '双端队列要复习，栈必考。'])
def test_generic_exam_text_or_another_topic_does_not_support_target_assertion(extra):
    route = exam_route('# 第33页\n双端队列允许首尾两端插入和删除。\n' + extra)
    result = route.ground_exam_answer('双端队列必考。', '数据结构 双端队列考嘛')
    assert '双端队列必考' not in result and '考试范围' in result


@pytest.mark.parametrize('body,answer', [('老师明确说明：双端队列必考。', '双端队列必考。'),
    ('老师明确说明：双端队列不考。', '双端队列不考。')])
def test_exam_guard_only_accepts_matching_full_original_direction(body, answer):
    route = exam_route(body)
    assert route.ground_exam_answer(answer, '数据结构 双端队列考嘛') == answer
    partial = exam_route(body, complete=False)
    assert answer not in partial.ground_exam_answer(answer, '数据结构 双端队列考嘛')


def test_exam_guard_cannot_turn_negative_scope_evidence_into_positive_claim():
    route = exam_route('老师明确说明：双端队列不考。')
    result = route.ground_exam_answer('双端队列必考。', '数据结构 双端队列考嘛')
    assert '双端队列必考' not in result


def test_exam_guard_never_invents_a_concept_fact_when_model_only_asserts_exam():
    route = exam_route('# 第33页\n队列允许先进先出。')
    result = route.ground_exam_answer('双端队列必考。', '数据结构 双端队列考嘛')
    assert '双端队列' not in result and '考试范围' in result
    assert route.ground_exam_answer('双端队列必考。', '双端队列怎么实现') == '双端队列必考。'


def read(evidence, text, *, identity='one', offset=0, total=None, fingerprint='version-1', section='文档开头'):
    result = dict(id=identity, text=text, offset=offset, total_chars=len(text) if total is None else total,
                  content_sha256=fingerprint, citation='中文 空格课程/原文.md', section=section,
                  read_status='ready', term_name='秋', course_name='数据库')
    evidence.record(result)
    return result


@pytest.mark.parametrize('newline', ['\n', '\r\n'])
def test_unique_direct_quotes_use_actual_md_pages_and_earlier_chunks(newline):
    evidence = KnowledgeEvidence()
    body = BODY.replace('\n', newline)
    split = body.index('这里讲')
    read(evidence, body[:split], total=len(body))
    assert not evidence.complete('one')
    read(evidence, body[split:], offset=split, total=len(body), section='## 第 46 页')
    content, corrections, issues = evidence.verify_answer(ANSWER)
    assert not issues
    assert [item['verified_page'] for item in corrections] == [23, 24]
    assert '第23页指出' in content and '第24页明确' in content
    assert evidence.complete('one')
    assert evidence.citations()[0]['section'] == '已核验引文：第 23、24 页'
    assert '46' not in evidence.citations()[0]['section']


def test_last_chunk_never_counts_as_full_document_or_early_quote_evidence():
    evidence = KnowledgeEvidence()
    read(evidence, BODY[-20:], offset=len(BODY)-20, total=len(BODY), section='## 第 46 页')
    assert not evidence.complete('one')
    assert evidence.next_offset('one') == 0
    assert evidence.citations()[0]['section'] == '已读原 MD 片段'
    assert evidence.verify_answer(ANSWER)[2]


def test_fingerprint_change_discards_earlier_page_evidence():
    evidence = KnowledgeEvidence()
    read(evidence, BODY)
    read(evidence, '## 第 46 页\n来源已经修改。', fingerprint='version-2')
    content, corrections, issues = evidence.verify_answer(ANSWER)
    assert content == ANSWER and not corrections and len(issues) == 2


def test_ambiguous_quote_does_not_guess_a_page_or_source():
    evidence = KnowledgeEvidence()
    phrase = '关系代数是一种过程化查询语言。'
    read(evidence, '## 第 23 页\n' + phrase, identity='one')
    read(evidence, '## 第 24 页\n' + phrase, identity='two')
    wrong = '第25页指出“' + phrase + '”'
    assert evidence.verify_answer(wrong) == (wrong, [], [dict(category='citation_ambiguous', claimed_page=25)])
    correct = '第23页指出“' + phrase + '”'
    assert evidence.verify_answer(correct)[2] == []


def test_unread_gap_cannot_be_stitched_into_a_quote():
    evidence = KnowledgeEvidence()
    left = '## 第 2 页\n关系代数是一种'
    right = '过程化查询语言。'
    total = len(left) + 15 + len(right)
    read(evidence, left, total=total)
    read(evidence, right, offset=len(left)+15, total=total, section='## 第 2 页')
    assert not evidence.complete('one')
    assert evidence.verify_answer('第2页指出“关系代数是一种过程化查询语言。”')[2]


def test_overlap_conflict_blocks_source_and_fenced_code_is_not_a_claim():
    evidence = KnowledgeEvidence()
    read(evidence, BODY)
    read(evidence, '不同正文', offset=0, total=len(BODY))
    assert 'one' in evidence.invalid and not evidence.complete('one')
    evidence = KnowledgeEvidence()
    read(evidence, BODY)
    code = '```text\n第25页指出“完全没有读过的原文内容”。\n```'
    assert evidence.verify_answer(code) == (code, [], [])


def test_inline_reviewed_md_annotation_resolves_where_to_page_three():
    evidence = KnowledgeEvidence()
    read(evidence, '**SELECT语法** [课件 p.2]\nSELECT * FROM T;\n'
         '- WHERE在分组前筛选行，GROUP BY按列分组。 [课件 p.3]\n')
    content, corrections, issues = evidence.verify_answer('第2页指出“WHERE在分组前筛选行，GROUP BY按列分组。”')
    assert not issues and '第3页指出' in content and corrections[0]['verified_page'] == 3


def test_ascii_trailing_page_range_and_source_ascribed_quotes():
    evidence = KnowledgeEvidence()
    read(evidence, BODY)
    quote = '关系代数是一种过程化查询语言，通过描述对关系的运算来表达查询、获取数据'
    content, corrections, issues = evidence.verify_answer('课件写明"' + quote + '"（第25–26页）。')
    assert not issues and '（第24页）' in content and corrections[0]['verified_page'] == 24
    assert evidence.verify_answer('课件写明"' + quote + '"（第23–25页）。')[2] == []
    assert evidence.verify_answer('课件写明"' + quote + '"。')[2] == []
    assert evidence.verify_answer('课件写明"没有实际读取到的完全虚构的内容"。')[2]


def test_inline_page_marker_in_sentence_is_not_a_new_page():
    evidence = KnowledgeEvidence()
    read(evidence, '## 第 2 页\n参考【第99页】只是正文中的引用。\n关系代数是一种过程化查询语言。')
    content, corrections, issues = evidence.verify_answer('第99页指出“关系代数是一种过程化查询语言。”')
    assert not issues and '第2页指出' in content and corrections[0]['verified_page'] == 2


def test_symbols_absent_from_md_are_marked_as_explanation():
    evidence = KnowledgeEvidence()
    read(evidence, BODY)
    assert 'σ' in evidence.explanatory_notes('对应选择运算 σ。')
    assert evidence.explanatory_notes('关系代数是一种过程化查询语言。') == ''


def test_chinese_sentence_pause_does_not_change_numbers_or_operators():
    evidence = KnowledgeEvidence()
    read(evidence, '## 第 25 页\n关系代数是SQL的理论基础\n执行查询需要经过优化。\n')
    quote = '第24页指出“关系代数是SQL的理论基础，执行查询需要经过优化。”'
    assert evidence.verify_answer(quote)[1][0]['verified_page'] == 25
    evidence = KnowledgeEvidence()
    read(evidence, '## 第 2 页\n该项计算值为1，5并且需要进一步核验。\n')
    assert evidence.verify_answer('第2页指出“该项计算值为15并且需要进一步核验。”')[2]


def test_mixed_quote_styles_correct_offsets_from_right_to_left():
    evidence = KnowledgeEvidence()
    read(evidence, BODY)
    content = ('课件写明"关系代数是一种过程化查询语言，通过描述对关系的运算来表达查询、获取数据"（第125页）。'
               '第124页指出“关系操作可以通过关系运算进行表示。本质上是一种形式化的关系查询语言。”')
    checked, corrections, issues = evidence.verify_answer(content)
    assert not issues and len(corrections) == 2
    assert '（第24页）' in checked and '第23页指出' in checked
    assert checked.endswith('关系查询语言。”')


def test_source_prefixed_page_and_failed_table_quote_give_targeted_repair():
    evidence = KnowledgeEvidence()
    read(evidence, BODY)
    quote = '课件原MD写道："关系代数是一种过程化查询语言，通过描述对关系的运算来表达查询、获取数据"（课件第25页）'
    checked, corrections, issues = evidence.verify_answer(quote)
    assert not issues and '课件第24页' in checked and corrections
    read(evidence, '## 第 6 页\n| 比较 | `=`, `>`, `<`, `>=`, `<=`, `!=`, `<>` |\n', identity='two')
    quote = '原MD指出"比较 `=`, `>`, `<`, `>=`, `<=`, `!=`, `<>`"（课件第6页）。'
    issues = evidence.verify_answer(quote, include_quotes=True)[2]
    assert issues[0]['claimed_page'] == 6 and issues[0]['quote_excerpt'].startswith('比较')
    assert issues[0]['category'] == 'citation_unverified'


@pytest.mark.parametrize('original,altered', [
    ('1.5*2', '1.52'), ('1**2', '12'), ('1 5', '15'), ('SELECT FROM', 'SELECTFROM')])
def test_quote_normalization_preserves_operators_and_ascii_token_boundaries(original, altered):
    evidence = KnowledgeEvidence()
    read(evidence, '## 第 2 页\n该项计算表达式为' + original + '并且需要进一步核验。')
    assert evidence.verify_answer('第2页指出“该项计算表达式为' + original + '并且需要进一步核验。”')[2] == []
    assert evidence.verify_answer('第2页指出“该项计算表达式为' + altered + '并且需要进一步核验。”')[2]


@pytest.mark.parametrize('text', ['等响应头', '等首 token'])
def test_real_http_deadline_without_steering_releases_request_and_reuses_client(endpoint, text):
    client, state = endpoint
    registry = SimpleNamespace(names=frozenset(), definitions=lambda allowed: [])
    selected = AgentPreset('test', '测试', '', (), '')
    before = set(threading.enumerate())
    started = time.monotonic()
    result = AgentLoop(client, registry, selected, timeout_seconds=1).run(
        [dict(role='user', content=text)], user_text=text, max_tokens=500, temperature=0)
    assert state.started.is_set() and result.status == 'timeout'
    assert time.monotonic() - started < 2.5
    assert len(state.connections) == 1  # 整轮超时不会重试，也不等待上游十秒空闲期限。
    assert not any(t.is_alive() and t.name == 'ai-request-interrupt' for t in set(threading.enumerate()) - before)
    assert client.chat_completion([dict(role='user', content='超时后继续')])['content'] == '独立回复'


def test_automatic_source_verification_pages_to_end_then_answers(corpus):
    knowledge, wiki, archive = corpus
    target = archive / 'Knowledge Markdown/Courses/秋/数据库/关系.pdf.md'
    # 正文继续满足当前精炼稿准入；长元信息验证 MD 分页，不能放宽 Wiki 长度限制。
    target.write_bytes(('---\nnotes: "' + '来源元信息。' * 2400 + '"\n---\n'
                        '# 关系代数\n## 第 23 页\n选择运算按条件过滤行。').encode('utf-8'))
    wiki.refresh()
    scope = dict(term_id='term:30', course_id='DB1')
    result, client = run(corpus, [call('browse_knowledge_wiki', **scope),
                                call('browse_knowledge_wiki', page_id='topic:1', **scope),
                                dict(content='WHERE按条件过滤行。')])
    assert result.status == 'completed'
    reads = [r for r in result.tool_runs if r['tool_name'] == 'read_compiled_knowledge']
    assert any(r['arguments_summary'].get('offset') == 12000 for r in reads)
    assert '选择运算按条件过滤行。' in json.dumps(client.requests[-1], ensure_ascii=False)
    assert '当前问题相关来源已通过已读 Wiki 引用准入并完整读取原 MD。' in client.requests[-1][-1]['content']
    assert '已读原 MD 全文' in result.content


def test_unverified_final_quote_does_not_complete(corpus):
    scope = dict(term_id='term:30', course_id='DB1')
    invalid = dict(content='第9页指出“数据库所有查询一定都自动正确执行”。')
    result, _ = run(corpus, [call('browse_knowledge_wiki', **scope),
                            call('browse_knowledge_wiki', page_id='topic:1', **scope),
                            invalid, invalid])
    assert result.status == 'failed'
    assert '引文无法核验' in result.content


def test_inflight_deadline_without_steering_stops_once_and_releases_client(corpus):
    knowledge, _, _ = corpus
    now, requests, released = [0.0], [], []
    class Streaming:
        supports_request_checks = True
        def chat_completion_stream(self, messages, *, request_check, **kwargs):
            requests.append(messages)
            try:
                now[0] = 3.0
                request_check()
            finally:
                released.append(True)
    registry = ReadOnlyToolRegistry(None, compiled_knowledge=knowledge)
    selected = AgentPreset('test', '测试', '', ('get_app_guide',), '')
    result = AgentLoop(Streaming(), registry, selected, timeout_seconds=2, clock=lambda: now[0]).run(
        [dict(role='user', content='软件怎么使用')], user_text='软件怎么使用', max_tokens=500, temperature=0)
    assert result.status == 'timeout' and len(requests) == 1 and released == [True]


def test_delayed_completed_response_never_bypasses_deadline(corpus):
    knowledge, _, _ = corpus
    now = [0.0]
    class Late:
        def chat_completion(self, messages, **kwargs):
            now[0] = 4.0
            return dict(content='已完成全部工作。')
    selected = AgentPreset('test', '测试', '', ('get_app_guide',), '')
    result = AgentLoop(Late(), ReadOnlyToolRegistry(None, compiled_knowledge=knowledge), selected,
                       timeout_seconds=2, clock=lambda: now[0]).run(
        [dict(role='user', content='软件怎么使用')], user_text='软件怎么使用', max_tokens=500, temperature=0)
    assert result.status == 'timeout' and '已完成全部工作' not in result.content
