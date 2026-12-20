"""验证预检索真实执行、结构化精简以及整轮上下文硬上限。"""
from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from sjtu_learning_assistant.agent_runtime.loop import AgentLoop, CONTEXT_CHAR_BUDGET, SYSTEM_MESSAGE_CHAR_BUDGET
from sjtu_learning_assistant.agent_runtime.presets import AgentPreset
from sjtu_learning_assistant.agent_runtime.prefetch_budget import PREFETCH_PREFIX, fit_prefetch_result
from sjtu_learning_assistant.agent_runtime.tools import AgentToolError, _bounded_payload
from sjtu_learning_assistant.agent_runtime.knowledge_route import KnowledgeRoute


def course(index=0, **fields):
    return {"course_id": f"course-{index}", "name": f"课程{index}", "course_code": "CS101",
            "term": "2026秋", "term_id": "2026-fall", **fields}


class RecordingTools:
    def __init__(self, results, *, rejected=()):
        self.results = results
        self.names = frozenset(results)
        self.rejected = set(rejected)
        self.calls = []
        self.now_provider = lambda: datetime(2026, 12, 19, tzinfo=timezone.utc)

    def execute(self, name, arguments, allowed):
        assert name in allowed
        self.calls.append((name, deepcopy(arguments)))
        if name in self.rejected:
            raise AgentToolError("当前工具未授权。", category="authorization")
        result = deepcopy(self.results[name])
        return SimpleNamespace(name=name, result=result, arguments_summary=deepcopy(arguments),
                               result_summary={"status": "ok", "count": result.get("count", 1)})

    def definitions(self, allowed):
        return [{"type": "function", "function": {"name": name, "description": "测试只读工具",
                "parameters": {"type": "object", "properties": {}}}} for name in allowed if name in self.names]


class RecordingClient:
    def __init__(self):
        self.requests = []

    def chat_completion(self, messages, **kwargs):
        self.requests.append((deepcopy(messages), kwargs))
        return {"content": "已依据本轮数据回答。", "tool_calls": []}


def loop_for(results, *, allowed=None, rejected=()):
    tools = RecordingTools(results, rejected=rejected)
    selected = tuple(results) if allowed is None else tuple(allowed)
    preset = AgentPreset("budget", "预算测试", "测试", selected, "依据真实工具结果回答。")
    client = RecordingClient()
    return AgentLoop(client, tools, preset), tools, client


def payloads(messages):
    return [json.loads(item["content"][len(PREFETCH_PREFIX):]) for item in messages]


def assert_budget(messages, budget):
    assert sum(len(item["content"]) + 2 for item in messages) <= budget
    for item in messages:
        json.loads(item["content"][len(PREFETCH_PREFIX):])


def test_huge_wiki_and_mixed_tools_preserve_courses_and_share_budget():
    results = {
        "browse_knowledge_wiki": {"items": [{"term_id": "2026-fall", "course_id": "course-0",
            "page_id": "a" * 32, "topics": [{"id": "b" * 32, "ref": "topic:0", "title": "主题" * 3000}] * 100,
            "documents": [{"id": "c" * 32, "title": "课件" * 3000}] * 100}], "count": 1},
        "get_material_tree": {"root": {"children": [{"name": "资料" * 3000}] * 300}},
        "get_deadlines": {"items": [{"title": "作业" * 3000, "due_at": "2026-12-20"}] * 30, "count": 30},
        "search_messages": {"items": [{"title": "通知" * 3000}] * 20, "count": 20},
        "list_courses": {"items": [course()], "count": 1, "next_offset": None},
    }
    loop, tools, _ = loop_for(results)
    messages, runs = loop._prefetch("课程0有哪些课程资料和作业截止日期？", char_budget=6000)
    assert tools.calls[0][0] == "list_courses"
    assert {name for name, _ in tools.calls} == set(results)
    assert all(run["status"] == "ok" for run in runs)
    by_tool = {item["tool"]: item for item in payloads(messages)}
    assert by_tool["list_courses"]["result"]["items"][0]["course_id"] == "course-0"
    assert by_tool["browse_knowledge_wiki"]["arguments"]["course_id"] == "course-0"
    assert any(run["result_summary"]["context_truncated"] for run in runs)
    assert_budget(messages, 6000)


def test_giant_course_page_preserves_scope_ids_count_and_resume_offset():
    result = {"items": [course(index, name="课" * 180, term="学期" * 50,
                              term_id="t" * 140, course_id=f"{index}-" + "c" * 120) for index in range(50)],
              "count": 200, "next_offset": 50}
    loop, tools, _ = loop_for({"list_courses": result})
    messages, runs = loop._prefetch("有哪些课程？", char_budget=1800)
    compact = payloads(messages)[0]["result"]
    assert 0 < len(compact["items"]) < 50
    assert compact["count"] == 200
    assert compact["next_offset"] == len(compact["items"])
    assert compact["returned_count"] == len(compact["items"])
    assert compact["items"][0]["term_id"] == "t" * 140
    assert compact["items"][0]["course_id"] == "0-" + "c" * 120
    assert runs[0]["status"] == "ok"
    assert len(tools.calls) == 1
    assert_budget(messages, 1800)


def test_registry_then_prefetch_compaction_preserves_total_and_actual_page_size():
    raw = {"items": [course(i, name="课" * 180, course_code="C" * 80, term="学" * 100,
                            term_id="t" * 140, course_id=str(i) + "c" * 125) for i in range(50)],
           "count": 200, "next_offset": 55}
    bounded = _bounded_payload(raw, offset=5)
    assert bounded["count"] == 200 and bounded["returned_count"] < 50
    content, _ = fit_prefetch_result("list_courses", {"offset": 5, "limit": 50}, bounded, 1800)
    result = json.loads(content[len(PREFETCH_PREFIX):])["result"]
    assert result["count"] == 200
    assert 0 < result["returned_count"] < bounded["returned_count"]
    assert result["returned_count"] == len(result["items"])
    assert result["next_offset"] == 5 + result["returned_count"]


@pytest.mark.parametrize("budget", [1, 80, 200, 400])
def test_positive_tiny_budget_records_actual_course_execution(budget):
    loop, tools, _ = loop_for({"list_courses": {"items": [course()], "count": 1, "next_offset": None}})
    messages, runs = loop._prefetch("有哪些课程？", char_budget=budget)
    assert len(tools.calls) == 1
    assert runs[0]["status"] == "ok"
    assert "未执行" not in json.dumps(runs, ensure_ascii=False)
    assert runs[0]["result_summary"]["context_included"] == bool(messages)
    if budget >= 200:
        assert payloads(messages)[0]["result"]["count"] == 1
    assert_budget(messages, budget)


@pytest.mark.parametrize("budget", [0, -10])
def test_zero_budget_never_executes_tools(budget):
    loop, tools, _ = loop_for({"list_courses": {"items": [course()], "count": 1}})
    messages, runs = loop._prefetch("有哪些课程？", char_budget=budget)
    assert messages == [] and tools.calls == []
    assert runs[0]["status"] == "rejected"
    assert runs[0]["result_summary"]["category"] == "context_budget"
    assert runs[0]["result_summary"]["retryable"]


def test_preset_and_turn_scope_authorization_are_both_required():
    results = {"list_courses": {"items": [course()], "count": 1}, "get_deadlines": {"items": []}}
    loop, tools, _ = loop_for(results, allowed=["get_deadlines"])
    loop._prefetch("课程作业截止日期", char_budget=1000)
    assert [name for name, _ in tools.calls] == ["get_deadlines"]
    loop, tools, _ = loop_for(results)
    loop._prefetch("课程作业截止日期", char_budget=1000, allowed_tools=("get_deadlines",))
    assert [name for name, _ in tools.calls] == ["get_deadlines"]


def test_execution_rejection_remains_rejected_and_is_not_relabelled_as_budget():
    loop, tools, _ = loop_for({"list_courses": {"items": []}}, rejected=["list_courses"])
    messages, runs = loop._prefetch("课程", char_budget=1000)
    assert messages == [] and len(tools.calls) == 1
    assert runs[0]["status"] == "rejected"
    assert runs[0]["result_summary"]["category"] == "authorization"


def test_compacted_text_keeps_json_valid_and_exact_next_offset():
    content, truncated = fit_prefetch_result("browse_knowledge_wiki", {"page_id": "map", "offset": 20},
        {"text": '引号"\\\n' * 10000, "offset": 20, "next_offset": 50000,
         "term_id": "2026-fall", "course_id": "course-0"}, 1200)
    result = json.loads(content[len(PREFETCH_PREFIX):])["result"]
    assert truncated and result["text"]
    assert result["next_offset"] == 20 + len(result["text"])
    assert len(content) + 2 <= 1200


def test_compacted_wiki_catalog_resumes_at_retained_item_not_original_page_end():
    content, truncated = fit_prefetch_result("browse_knowledge_wiki", {"offset": 5, "limit": 8},
        {"items": [{"course_id": f"course-{i}", "term_id": "2026-fall", "page_id": "a" * 32,
                    "topics": [{"id": "b" * 32, "ref": "topic:0", "title": "知识" * 100}]} for i in range(8)],
         "count": 30, "next_offset": 13}, 1300)
    result = json.loads(content[len(PREFETCH_PREFIX):])["result"]
    assert truncated and 0 < len(result["items"]) < 8
    assert result["next_offset"] == 5 + len(result["items"])
    assert result["count"] == 30


def test_last_text_page_remains_last_after_metadata_compaction():
    content, _ = fit_prefetch_result("browse_knowledge_wiki", {"page_id": "map"},
        {"text": "全部正文", "offset": 0, "next_offset": None, "description": "说明" * 5000}, 800)
    result = json.loads(content[len(PREFETCH_PREFIX):])["result"]
    assert result["text"] == "全部正文" and result["next_offset"] is None


def test_caller_context_keeps_priority_but_executed_result_is_not_rejected():
    loop, tools, client = loop_for({"list_courses": {"items": [course()], "count": 1}})
    base = loop.system_prompt + "\n\n" + loop._time_hint()
    room = SYSTEM_MESSAGE_CHAR_BUDGET - len(base) - 2
    caller = "CALLER_SENTINEL " + "x" * (room - 50 - len("CALLER_SENTINEL "))
    result = loop.run([{"role": "system", "content": caller}, {"role": "user", "content": "课程有哪些？"}],
                      user_text="课程有哪些？", max_tokens=300, temperature=0)
    assert len(tools.calls) == 1
    assert result.tool_runs[0]["status"] == "ok"
    assert not result.tool_runs[0]["result_summary"]["context_included"]
    system = client.requests[0][0][0]["content"]
    assert system.endswith(caller) and len(system) <= SYSTEM_MESSAGE_CHAR_BUDGET
    assert client.requests[0][1]["tools"]


def test_history_consumption_limits_prefetch_before_model_request():
    loop, tools, client = loop_for({"list_courses": {"items": [course(i) for i in range(50)], "count": 50}})
    question = "课程有哪些？"
    base = loop.system_prompt + "\n\n" + loop._time_hint()
    history_chars = CONTEXT_CHAR_BUDGET - len(base) - len(question) - 1300
    history = [{"role": "assistant", "content": "h" * min(12000, history_chars - offset)}
               for offset in range(0, history_chars, 12000)]
    result = loop.run([*history, {"role": "user", "content": question}], user_text=question, max_tokens=300, temperature=0)
    assert len(tools.calls) == 1 and result.tool_runs[0]["status"] == "ok"
    assert result.tool_runs[0]["result_summary"]["context_truncated"]
    assert len(client.requests) == 1
    assert sum(len(message["content"]) for message in client.requests[0][0]) <= CONTEXT_CHAR_BUDGET


def test_history_over_hard_limit_stops_without_model_or_prefetch_execution():
    loop, tools, client = loop_for({"list_courses": {"items": [course()], "count": 1}})
    history = [{"role": "assistant", "content": "h" * 12000} for _ in range(10)]
    result = loop.run([*history, {"role": "user", "content": "有哪些课程？"}],
                      user_text="有哪些课程？", max_tokens=300, temperature=0)
    assert result.status == "max_steps"
    assert not tools.calls and not client.requests


def test_facilities_request_keeps_existing_intent_without_course_prefetch():
    loop, tools, _ = loop_for({"campus_facilities_query": {"status": "ready"}, "list_courses": {"items": []}})
    assert loop._prefetch("图书馆位置在哪里？", char_budget=1000) == ([], [])
    assert tools.calls == []


@pytest.mark.parametrize("caller", ["", "WORKSPACE_SENTINEL " + "附件摘要" * 600])
def test_fresh_task_with_long_instructions_reserves_actual_course_and_assignment_queries(caller):
    results = {
        "list_courses": {"items": [course(name="文本分析")], "count": 1, "next_offset": None},
        "browse_knowledge_wiki": {"items": [], "count": 0},
        "get_deadlines": {"items": [{"title": "大作业", "due_at": "2026-12-25"}], "count": 1},
        "search_messages": {"items": [{"title": "大作业提交方式", "content": "通过课程平台提交"}], "count": 1},
    }
    loop, tools, client = loop_for(results)
    loop.system_prompt = "综合助手的通用能力说明。" * 2500
    question = "文本分析有说过大作业提交方式吗"
    messages = ([{"role": "system", "content": caller}] if caller else [])
    result = loop.run([*messages, {"role": "user", "content": question}],
                      user_text=question, max_tokens=300, temperature=0)
    assert result.status == "completed"
    assert tools.calls[0][0] == "list_courses"
    assert {name for name, _ in tools.calls} == set(results)
    assert all(run["status"] == "ok" and run["result_summary"]["context_included"]
               for run in result.tool_runs)
    system = client.requests[0][0][0]["content"]
    assert len(system) <= SYSTEM_MESSAGE_CHAR_BUDGET
    assert loop._time_hint() in system
    if caller:
        assert system.endswith(caller)
    fetched = [json.JSONDecoder().raw_decode(part)[0]
               for part in system.split(PREFETCH_PREFIX)[1:]]
    courses = next(item for item in fetched if item["tool"] == "list_courses")
    assert courses["result"]["items"][0]["course_id"] == "course-0"
    submission = next(item for item in fetched if item['tool'] == 'search_messages')
    assert submission['result']['items'][0]['content'] == '通过课程平台提交'
    assert {'search_messages', 'get_deadlines'} <= {
        item['function']['name'] for item in client.requests[0][1]['tools']}
    assert sum(len(message["content"]) for message in client.requests[0][0]) <= CONTEXT_CHAR_BUDGET


@pytest.mark.parametrize('source_state', ['failed', 'missing_catalog'])
def test_project_original_unavailable_reads_actual_message_with_source_boundary(source_state):
    results = {
        'list_courses': {'items': [course(name='文本分析')], 'count': 1},
        'browse_knowledge_wiki': {'items': [], 'count': 0},
        'list_course_files': {'items': ([] if source_state == 'missing_catalog' else [dict(
            source_id='project-1', course_id='course-0', term_id='2026-fall', name='课程项目.pptx')])},
        'read_course_file_text': {'error': '本轮原文件无法下载', 'status': 'failed'},
        'search_messages': {'items': [dict(ref='assignment:1', kind='assignment', title='大作业提交要求',
            source_label='文本分析', preview='提交要求另见正文')], 'count': 1},
        'get_message_detail': dict(ref='assignment:1', kind='assignment', title='大作业提交要求',
            source_label='文本分析', body='本课程大作业通过课程平台提交。', next_offset=None,
            citation='#/messages?kind=assignment&ref=assignment:1'),
        'get_deadlines': {'items': [dict(title='第三次作业', due_at='2027-01-08')], 'count': 1},
    }
    loop, tools, _ = loop_for(results)
    class Client(RecordingClient):
        def chat_completion(self, messages, **kwargs):
            self.requests.append((deepcopy(messages), kwargs))
            if len(self.requests) == 1:
                return dict(content='', tool_calls=[dict(id='files', type='function', function=dict(
                    name='list_course_files', arguments=json.dumps({'course_id': 'course-0'})))])
            return dict(content='大作业通过课程平台提交。第三次作业2027-01-08截止，可能也是大作业截止。', tool_calls=[])
    loop.client = Client()
    question = '文本分析有说过大作业提交方式吗'
    result = loop.run([dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
    assert result.status == 'completed'
    assert '通过课程平台提交' in result.content and '依据本轮已读项目消息' in result.content
    assert '项目原课件尚未核验' in result.content and '2027-01-08' not in result.content
    assert '#/messages?kind=assignment&ref=assignment:1' in result.content
    names = [name for name, _ in tools.calls]
    assert names.count('search_messages') == names.count('get_message_detail') == 1
    assert names.count('read_course_file_text') == (source_state == 'failed')
    assert 'get_deadlines' not in names


def test_project_message_requires_current_course_project_and_complete_body():
    route = KnowledgeRoute({'list_courses', 'read_course_file_text', 'search_messages', 'get_message_detail'})
    route.bind_target('文本分析有说过大作业提交方式吗')
    route.observe('list_courses', {}, {'items': [course(name='文本分析')]})
    wrong = dict(ref='assignment:2', kind='assignment', title='第三次作业提交方式',
                 source_label='文本分析', body='发到另一个邮箱', next_offset=None)
    route.observe('get_message_detail', {}, wrong)
    assert not route.project_message_ready() and route.missing()
    wrong.update(title='大作业提交方式', source_label='数据结构')
    route.observe('get_message_detail', {}, wrong)
    assert not route.project_message_ready() and route.missing()
    current = dict(wrong, source_label='文本分析', next_offset=6, body='通过课程平台')
    route.observe('get_message_detail', {'offset': 0}, current)
    assert not route.project_message_ready() and route.missing()
    route.observe('get_message_detail', {'offset': 9}, dict(current, body='错误拼接', next_offset=None))
    assert not route.project_message_ready()
    route.observe('get_message_detail', {'offset': 6}, dict(current, body='提交。', next_offset=None))
    assert route.project_message_ready() and not route.missing()
    assert route.message_reads['assignment:2']['body'] == '通过课程平台提交。'
    assert not route.reads and not route.evidence.citations()


def test_original_fallback_keeps_real_fragment_offsets_when_remaining_context_is_small():
    identity = 'a' * 32
    page_id = 'b' * 32
    text = '中"\\\n' * 4000
    raw = dict(id=identity, text=text, offset=0, total_chars=len(text), next_offset=None,
               read_status='ready', content_sha256='c'*64, term_id='term:30', course_id='95038')
    loop, tools, _ = loop_for({'read_compiled_knowledge': raw, 'browse_knowledge_wiki': {}})
    route = KnowledgeRoute(tools.names)
    route.pages[page_id] = dict(id=page_id)
    route.sources[identity] = (('term:30', '95038'), 'c'*64)
    state = dict(route=route, calls=0, navigation_calls=0, queries=set(), reads=[], originals=set())
    conversation = [dict(role='system', content='已读资料' + 'x' * (CONTEXT_CHAR_BUDGET - 4504))]
    runs = []
    loop._knowledge_fallback([('browse_knowledge_wiki', dict(page_id=page_id),
                              dict(id=page_id, source_ids=[identity]))],
                             conversation, runs, state, loop.clock(), None)
    assert len(tools.calls) == 1 and tools.calls[0][0] == 'read_compiled_knowledge'
    assert tools.calls[0][1]['max_chars'] < 4500
    supplied = json.loads(next(item['content'] for item in conversation if item.get('role') == 'tool'))
    assert supplied['read_status'] == 'ready' and len(supplied['text']) >= 500
    assert supplied['text'] == text[:len(supplied['text'])]
    assert supplied['next_offset'] == len(supplied['text']) and supplied['content_sha256'] == raw['content_sha256']
    assert supplied['total_chars'] == len(text) and supplied['truncated'] is True
    assert route.reads[identity]['text'] == supplied['text']
    assert not route.evidence.complete(identity) and state['stop_reason'] == 'context_budget'
    assert runs[0]['status'] == 'ok' and runs[0]['result_summary'].get('status') != 'omitted'
    assert sum(len(item.get('content', '')) for item in conversation) <= CONTEXT_CHAR_BUDGET


def test_explicit_exam_course_does_not_scan_global_wiki_before_unique_course_scope():
    results = {'list_courses': dict(items=[course(name='数据结构'), course(1, name='数据结构')], next_offset=None),
               'browse_knowledge_wiki': dict(items=[])}
    loop, tools, _ = loop_for(results)
    loop._prefetch('数据结构 双端队列考嘛', char_budget=4000)
    assert tools.calls == [('list_courses', dict(limit=50, query='数据结构'))]
