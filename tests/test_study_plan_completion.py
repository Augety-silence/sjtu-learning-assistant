"""复习计划原话保持完整每日安排，考点查证仍以本轮原文为准。"""
import pytest

from sjtu_learning_assistant.agent_runtime import AgentLoop, AgentPreset, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.knowledge_route import KnowledgeRoute, study_plan_requested

REQUEST = '规划数据结构复习计划，下周三考试了'
PLAN = ('数据结构复习计划（12/21–12/30）\n\n'
        '考试日期按你给定的下周三安排，以下是建议复习节奏。\n\n'
        '| 日期 | 复习任务 | 当天目标 |\n| --- | --- | --- |\n' +
        ''.join(f'| 12/{day} | 复习第{day-20}章，整理概念并练习实现 | 完成两道题，记录错题与复杂度 |\n'
                for day in range(21, 30)) +
        '\n考前检查：回顾错题，重新实现线性表与树的常用操作，保证睡眠。\n'
        '上述安排按现有课程目录与用户给定日期制定，属于复习建议。')


def route(body=None, complete=True):
    result = KnowledgeRoute(('browse_knowledge_wiki', 'read_compiled_knowledge'))
    result.bind_planning(REQUEST)
    if body is not None:
        result.observe('read_compiled_knowledge', dict(document_id='chapter'), dict(
            id='chapter', read_status='ready', text=body, offset=0,
            total_chars=len(body) + (0 if complete else 100), next_offset=None if complete else len(body),
            content_sha256='a' * 64))
    return result


@pytest.mark.parametrize('question', [REQUEST, '下周考试，帮我安排数据结构复习',
    '数据结构复习计划', '制定数据结构备考计划，明天考试', '考试快到了，复习时间表帮我写一下'])
def test_pure_study_plan_is_classified_without_demanding_all_original_chapters(question):
    assert study_plan_requested(question)


@pytest.mark.parametrize('question', ['数据结构 双端队列考嘛', '双端队列会不会考，帮我制定复习计划',
    '复习计划并核实双端队列必考', '数据结构考试范围和复习计划', '确认课件考点并规划复习',
    '复习计划，并解释双端队列定义', '制定复习计划并讲解双端队列实现',
    '规划复习，并核实二叉树性质', '复习计划和快速排序怎么实现',
    '数据结构双端队列怎么实现', '查看课程目录'])
def test_exam_scope_or_concept_verification_still_requires_original_evidence(question):
    assert not study_plan_requested(question)
    result = KnowledgeRoute(('browse_knowledge_wiki', 'read_compiled_knowledge'))
    result.bind_target(question)
    assert '尚未读取' in result.missing()


@pytest.mark.parametrize('body,complete', [(None, False), ('第1章介绍数据结构。', False),
                                          ('第1章介绍数据结构。', True)])
def test_daily_plan_keeps_every_row_and_user_exam_date_with_no_or_partial_original(body, complete):
    result = route(body, complete)
    assert not result.missing()
    assert result.ground_exam_answer(PLAN, REQUEST) == PLAN
    assert len(PLAN) > 500 and all(f'12/{day}' in PLAN for day in range(21, 31))


@pytest.mark.parametrize('claim', ['双端队列必考。', '图不考。', '栈肯定会考。'])
@pytest.mark.parametrize('body,complete', [(None, False), ('双端队列允许两端操作。', True),
                                          ('老师说明双端队列必考。', False)])
def test_plan_removes_unsupported_exam_claim_but_preserves_daily_schedule(claim, body, complete):
    result = route(body, complete).ground_exam_answer(claim + '\n' + PLAN, REQUEST)
    assert claim not in result and '建议' in result
    assert all(f'| 12/{day} |' in result for day in range(21, 30))
    assert '下周三' in result and '这个知识点是否会考' not in result


@pytest.mark.parametrize('conflict', ['fingerprint', 'course', 'invalid'])
def test_planning_does_not_admit_actual_source_conflicts(conflict):
    result = route('第1章介绍数据结构。')
    result.sources['chapter'] = (('秋', 'DS'), 'a' * 64)
    if conflict == 'fingerprint':
        result.reads['chapter']['content_sha256'] = 'b' * 64
    elif conflict == 'course':
        result.reads['chapter'].update(term_id='春', course_id='other')
    else:
        result.evidence.invalid.add('chapter')
    assert result.missing()


def test_switching_from_plan_to_exam_question_restores_missing_original_gate():
    result = route()
    assert not result.missing()
    result.bind_planning('数据结构 双端队列考嘛')
    result.bind_target('数据结构 双端队列考嘛')
    assert '尚未读取' in result.missing()


@pytest.mark.parametrize('unsupported', [False, True])
def test_recording_request_completes_real_loop_without_reset_or_chapter_retry(unsupported):
    class Client:
        def __init__(self):
            self.calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            assert self.calls == 1, '每日计划不应因为没有逐章正文被重置并要求继续检索'
            assert any('本轮用户要求复习计划' in str(row.get('content')) for row in messages)
            return dict(content=('双端队列必考。\n' if unsupported else '') + PLAN)
    client = Client(); events = []
    result = AgentLoop(client, ReadOnlyToolRegistry(None), AgentPreset('plan', '复习计划', '', (), '')).run(
        [dict(role='user', content=REQUEST)], user_text=REQUEST, max_tokens=1800, temperature=0,
        event_callback=lambda event, payload: events.append(event))
    assert result.status == 'completed' and client.calls == 1
    assert all(f'| 12/{day} |' in result.content for day in range(21, 30))
    assert '双端队列必考' not in result.content
    assert 'response_reset' not in events and not result.tool_runs
