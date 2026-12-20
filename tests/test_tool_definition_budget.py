"""真实provider校验、工具装载与校园放假查询的回归。"""
from contextlib import closing
from datetime import datetime, timezone, date, timedelta
import json
import unittest

import httpx
import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.ai_classifier import OpenAIClassificationClient, AIClassificationError
from sjtu_learning_assistant.agent_runtime.tool_budget import ToolCatalog, DISCOVER, fits
from sjtu_learning_assistant.agent_runtime.loop import AgentLoop
from sjtu_learning_assistant.agent_runtime.presets import AgentPreset
from sjtu_learning_assistant.agent_runtime.tools import ReadOnlyToolRegistry, AgentToolError, ToolExecution
from sjtu_learning_assistant.agent_runtime.official_intent import official_query_plan
from sjtu_learning_assistant.official_campus_queries import calendar_summary


def definition(name, description='', schema=None):
    return {'type': 'function', 'function': {'name': name, 'description': description,
        'parameters': schema or {'type': 'object', 'properties': {}, 'additionalProperties': False}}}


class ToolBudgetTests(unittest.TestCase):
    def test_full_schema_preserved_when_descriptions_exceed_budget(self):
        schema = {'type': 'object', 'properties': {'day': {'type': 'string', 'format': 'date'},
            'mode': {'type': 'string', 'enum': ['read', 'write']}}, 'required': ['day'], 'additionalProperties': False}
        original = [definition(f'tool_{i}', '长描述' * 1000, schema) for i in range(44)]
        catalog = ToolCatalog(original)
        self.assertTrue(fits(catalog.definitions))
        self.assertFalse(catalog.dynamic)
        self.assertEqual(44, len(catalog.definitions))
        self.assertEqual(schema, catalog.definitions[0]['function']['parameters'])
        self.assertEqual(3000, len(original[0]['function']['description']))

    def test_duplicates_and_conflicting_names(self):
        self.assertEqual(1, len(ToolCatalog([definition('same'), definition('same')]).definitions))
        with self.assertRaises(AgentToolError):
            ToolCatalog([definition('same'), definition('same', 'different')])

    def test_count_overflow_can_load_last_authorized_tool(self):
        catalog = ToolCatalog([definition(f'tool_{i}') for i in range(90)])
        self.assertTrue(catalog.dynamic)
        self.assertTrue(fits(catalog.definitions))
        result = catalog.discover({'names': ['tool_89']})
        self.assertIn('tool_89', result.result['loaded'])
        names = [d['function']['name'] for d in catalog.definitions]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(fits(catalog.definitions))
        with self.assertRaises(AgentToolError):
            catalog.discover({'names': ['not_authorized']})

    def test_oversized_single_schema_remains_unavailable_without_truncating(self):
        schema = {'type': 'object', 'properties': {'text': {'type': 'string', 'enum': ['a' * 33000]}}}
        catalog = ToolCatalog([definition('huge', schema=schema), definition('small')])
        self.assertTrue(catalog.dynamic)
        self.assertTrue(fits(catalog.definitions))
        result = catalog.discover({'names': ['huge']})
        self.assertEqual(['huge'], result.result['unavailable'])
        self.assertNotIn('huge', result.result['loaded'])
        self.assertEqual(schema, catalog.all['huge']['function']['parameters'])

    def test_stream_and_nonstream_provider_accept_packed_tools_and_reject_excess(self):
        requests = []
        def respond(request):
            body = json.loads(request.content)
            requests.append(body)
            self.assertTrue(fits(body['tools']))
            names = [d['function']['name'] for d in body['tools']]
            self.assertEqual(len(names), len(set(names)))
            if body.get('stream'):
                return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"可用"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n', headers={'content-type': 'text/event-stream'})
            return httpx.Response(200, json={'choices': [{'message': {'content': '可用'}, 'finish_reason': 'stop'}]})
        with closing(OpenAIClassificationClient(api_key='fake-key', transport=httpx.MockTransport(respond), limiter=lambda: None)) as client:
            tools = ToolCatalog([definition(f't_{i}', 'x' * 1000) for i in range(44)]).definitions
            messages = [{'role': 'user', 'content': '普通问题'}]
            for stream in (False, True):
                method = client.chat_completion_stream if stream else client.chat_completion
                kwargs = {'on_delta': lambda *_: None} if stream else {}
                self.assertEqual('可用', method(messages, tools=tools, **kwargs)['content'])
                for bad, message in (([definition(f't_{i}') for i in range(65)], '数量'),
                                     ([definition('large', 'x' * 33000)], '字符预算'),
                                     ([{'function': {'name': 'invalid'}}], '无效')):
                    with self.subTest(stream=stream, message=message), self.assertRaisesRegex(AIClassificationError, message):
                        method(messages, tools=bad, **kwargs)
        self.assertEqual(2, len(requests))

    def test_actual_agent_ordinary_question_and_dynamic_loading_reach_provider(self):
        class Registry:
            names = frozenset(f'tool_{i}' for i in range(80))
            now_provider = staticmethod(lambda: datetime(2026, 12, 3, tzinfo=timezone.utc))
            def definitions(self, _):
                return [definition(n) for n in sorted(self.names)]
            def execute(self, name, arguments, allowed):
                self.assert_name = name
                if name not in allowed:
                    raise AgentToolError('未授权')
                return ToolExecution(name, {'answer': '真实数据'}, {}, {})
        registry = Registry()
        requests = []
        def respond(request):
            body = json.loads(request.content)
            self.assertTrue(fits(body['tools']))
            names = [d['function']['name'] for d in body['tools']]
            self.assertEqual(len(names), len(set(names)))
            requests.append(body)
            if len(requests) == 1:
                message = {'tool_calls': [{'id':'discover-1','type':'function','function':{'name':DISCOVER, 'arguments':json.dumps({'names':['tool_79']})}}]}
            elif len(requests) == 2:
                self.assertIn('tool_79', [d['function']['name'] for d in body['tools']])
                message = {'tool_calls': [{'id':'use-1','type':'function','function':{'name':'tool_79', 'arguments':'{}'}}]}
            else:
                message = {'content': '根据真实数据回答'}
            if body.get('stream'):
                if message.get('tool_calls'):
                    message['tool_calls'][0]['index'] = 0
                return httpx.Response(200, text='data: ' + json.dumps({'choices':[{'index':0, 'delta':message, 'finish_reason':'stop'}]}) + '\n\ndata: [DONE]\n\n', headers={'content-type':'text/event-stream'})
            return httpx.Response(200, json={'choices':[{'message':message,'finish_reason':'stop'}]})
        preset = AgentPreset('general', '综合助手', '', tuple(registry.names), '')
        with closing(OpenAIClassificationClient(api_key='fake-key', transport=httpx.MockTransport(respond), limiter=lambda: None)) as client:
            result = AgentLoop(client, registry, preset).run([{'role':'user','content':'普通问题'}], user_text='普通问题', max_tokens=300, temperature=0)
        self.assertEqual('completed', result.status)
        self.assertEqual('tool_79', registry.assert_name)
        self.assertEqual([DISCOVER,'tool_79'], [r['tool_name'] for r in result.tool_runs])
        self.assertEqual(3, len(requests))


@pytest.mark.parametrize("requested,registered_alias", [(DISCOVER, False), ("sjdu_discover_tools", False), ("sjdu_discover_tools", True)])
def test_catalogue_typo_recovery_is_limited_to_the_authorized_directory(requested, registered_alias):
    from copy import deepcopy

    class Registry:
        names = frozenset([*(f"tool_{i}" for i in range(70)), *([requested] if registered_alias else [])])
        def __init__(self):
            self.calls = []
        def definitions(self, allowed):
            return [definition(n) for n in sorted(self.names) if n in allowed]
        def execute(self, name, arguments, allowed):
            if name not in allowed:
                raise AgentToolError("未知或未授权工具。")
            self.calls.append(name)
            return ToolExecution(name, {"answer": "真实结果"}, {}, {})

    class Client:
        def __init__(self):
            self.requests = []
        def chat_completion(self, messages, **kwargs):
            self.requests.append(deepcopy(messages))
            if len(self.requests) < 3:
                name = requested if len(self.requests) == 1 else "tool_69"
                args = {"names": ["tool_69"]} if len(self.requests) == 1 else {}
                return {"tool_calls": [{"id": str(len(self.requests)), "type": "function",
                    "function": {"name": name, "arguments": json.dumps(args)}}]}
            return {"content": "已读取真实结果。", "tool_calls": []}

    registry, client = Registry(), Client()
    selected = AgentPreset("general", "综合助手", "", tuple(registry.names), "")
    result = AgentLoop(client, registry, selected).run([{"role": "user", "content": "执行查询"}],
            user_text="执行查询", max_tokens=300, temperature=0)
    expected = requested if registered_alias else DISCOVER
    assert result.status == "completed"
    assert all(run["status"] == "ok" for run in result.tool_runs)
    assert [run["tool_name"] for run in result.tool_runs] == [expected, "tool_69"]
    assert registry.calls == ([requested, "tool_69"] if registered_alias else ["tool_69"])
    assistant = next(message for message in client.requests[1] if message.get("tool_calls"))
    assert assistant["tool_calls"][0]["function"]["name"] == expected
    if requested != expected:
        assert result.tool_runs[0]["requested_tool_name"] == requested


class HolidayTests(unittest.TestCase):
    def test_original_question_queries_whole_current_year(self):
        plan = official_query_plan('今年几号放假', datetime(2026,12,3,tzinfo=timezone.utc))
        self.assertEqual('calendar', plan['capability'])
        self.assertEqual('2026-01-01', plan['from_date'])
        self.assertEqual('2026-12-31', plan['to_date'])
        for text in ('联网查今年几号放假','公司今年几号放假','打开交大校历网页'):
            self.assertIsNone(official_query_plan(text, datetime(2026,12,3,tzinfo=timezone.utc)))
        self.assertEqual('2027-01-01', official_query_plan('明年什么时候放假', datetime(2026,12,3,tzinfo=timezone.utc))['from_date'])

    def test_summary_uses_whole_range_and_distinguishes_weekends(self):
        start = date(2026,1,1)
        rows = [{'day': (start + timedelta(days=i)).isoformat(), 'type': 4 if 60 <= i <= 70 else 3 if i%7 in (0,1) else 1} for i in range(100)]
        result = calendar_summary(rows, {'from':'2026-01-01','to':'2026-04-10'})
        self.assertEqual(1, len(result['holiday_periods']))
        period = result['holiday_periods'][0]
        self.assertEqual('寒假', period['type_name'])
        self.assertTrue(period['start_confirmed'])
        self.assertFalse(period['end_confirmed'])
        self.assertTrue(result['coverage']['complete'])
        self.assertEqual('entire_requested_range', result['summary_scope'])

    def test_weekday_vacation_markers_bridge_only_known_nonworking_days(self):
        rows = [{'day':f'2026-01-{day:02d}', 'type':kind} for day,kind in
                ((1,1),(2,4),(3,3),(4,3),(5,4),(6,2),(7,4),(8,1),(9,4),(10,3))]
        result = calendar_summary(rows, {'from':'2026-01-01','to':'2026-01-10'})
        vacations = [p for p in result['holiday_periods'] if p['type']==4]
        self.assertEqual(2,len(vacations))
        self.assertEqual(('2026-01-02','2026-01-07'), (vacations[0]['from'],vacations[0]['to']))
        self.assertEqual(3,vacations[0]['marked_days'])
        self.assertTrue(vacations[0]['end_confirmed'])
        self.assertFalse(vacations[1]['end_confirmed'])

    def test_missing_days_or_year_boundary_not_claimed_as_full_holiday(self):
        rows = [{'day':'2026-01-01','type':4},{'day':'2026-01-03','type':4}]
        result = calendar_summary(rows, {'from':'2026-01-01','to':'2026-01-03'})
        self.assertFalse(result['coverage']['complete'])
        self.assertEqual(2, len(result['holiday_periods']))
        self.assertFalse(result['holiday_periods'][0]['start_confirmed'])
        self.assertFalse(result['holiday_periods'][-1]['end_confirmed'])

@pytest.mark.parametrize("failed_result", ["network", "empty"])
def test_dynamic_rediscovery_cannot_execute_failed_web_source_again(failed_result):
    names = tuple(f"web_{index:02d}_search" for index in range(80))
    failed_name = names[0]

    class Registry:
        web_tool_names = names
        now_provider = staticmethod(lambda: datetime(2026, 12, 8, tzinfo=timezone.utc))

        def __init__(self):
            self.names = frozenset(names)
            self.calls = []

        def definitions(self, allowed):
            return [definition(name, "网页搜索", {
                "type": "object", "properties": {"query": {"type": "string"}},
                "additionalProperties": False,
            }) for name in allowed]

        def execute(self, name, arguments, allowed):
            assert name in allowed
            self.calls.append((name, arguments))
            if failed_result == "network":
                raise AgentToolError("合成网络失败", category="execution", retryable=False)
            return ToolExecution(name, {"status": "empty", "items": []}, {}, {"status": "empty"})

    replies = [
        {"tool_calls": [{"id": "first", "function": {
            "name": failed_name, "arguments": {"query": "first"},
        }}]},
        {"tool_calls": [{"id": "reload", "function": {
            "name": DISCOVER, "arguments": {"names": [failed_name]},
        }}]},
        {"tool_calls": [{"id": "again", "function": {
            "name": failed_name, "arguments": {"query": "changed"},
        }}]},
        {"content": "本轮未取得有效证据。"},
    ]

    class Client:
        def __init__(self):
            self.requests = []

        def chat_completion(self, messages, **kwargs):
            if len(self.requests) == 2:
                # 目录仍可能显示该定义；执行层必须继续阻止同来源换词。
                assert failed_name in [item["function"]["name"] for item in kwargs["tools"]]
            self.requests.append(kwargs)
            return replies[len(self.requests) - 1]

    registry = Registry()
    client = Client()
    text = "联网查询合成关键词"
    result = AgentLoop(
        client, registry, AgentPreset("general", "测试", "", names, ""),
    ).run([{"role": "user", "content": text}], user_text=text, max_tokens=300, temperature=0)
    assert result.status == "completed"
    assert registry.calls == [(failed_name, {"query": "first"})]
    assert result.tool_runs[-1]["status"] == "rejected"
    assert result.tool_runs[-1]["result_summary"]["category"] == "duplicate_failure"
