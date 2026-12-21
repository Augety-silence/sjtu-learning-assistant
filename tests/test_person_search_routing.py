"""人物公开搜索的机构尾文、指定来源接续和有界结果验收。"""
from dataclasses import replace
from datetime import datetime, timezone
import json

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.official_intent import official_query_plan
from sjtu_learning_assistant.agent_runtime.turn_scope import resolve_turn_scope
from sjtu_learning_assistant.external_mcp import ExternalMCP


QUESTION = '魏煊是谁，上海交大的'
NOW = datetime(2026, 12, 21, tzinfo=timezone.utc)
PRIVATE_TOOLS = {'campus_api_query', 'list_courses', 'browse_knowledge_wiki',
                 'read_compiled_knowledge', 'search_messages', 'get_message_detail'}


@pytest.fixture
def search_runtime(tmp_path, monkeypatch):
    manager = ExternalMCP(tmp_path / 'search.json')
    manager.import_config({'mcpServers': {'tavily': {'command': 'npx', 'args': ['tavily-mcp']},
                                         'bing': {'command': 'npx', 'args': ['bing-mcp']}}})
    observed = []
    sources = [dict(title=f'上海交通大学 魏煊 · 公开资料 {index}',
                    url=f'https://www.sjtu.edu.cn/person-search-fixture/{index}',
                    content='魏煊出现在这条公开活动资料；此测试资料未说明其岗位。')
               for index in range(10)]
    def request(config, method, arguments=None):
        if method == 'list':
            return [dict(name='bing_search' if 'bing-mcp' in config['args'] else 'tavily_search', description='Search public web pages.',
                inputSchema={'type': 'object', 'properties': {'query': {'type': 'string'},
                    'exact_phrase': {'type': 'string'}}, 'required': ['query']})]
        observed.append((method, arguments))
        return {'structuredContent': {'results': sources}}
    monkeypatch.setattr(manager, 'request', request)
    for service in ('tavily', 'bing'):
        manager.connect(service); manager.update(service, permission='all')
    engine = create_engine('sqlite://')
    registry = ReadOnlyToolRegistry(engine, external_mcp=manager, now_provider=lambda: NOW)
    for name in PRIVATE_TOOLS:
        registry._handlers[name] = lambda raw, tool=name: pytest.fail('公开人物检索不得调用私有或课程工具：' + tool)
    preset = PresetLoader().get('general')
    preset = replace(preset, allowed_tools=(*preset.allowed_tools, *registry.web_tool_names))
    name = next(name for name in registry.web_tool_names if name.endswith('_tavily_search'))
    yield registry, preset, name, observed, sources
    engine.dispose()


class Model:
    def __init__(self, responses): self.responses = iter(responses); self.requests = []
    def chat_completion(self, messages, **kwargs):
        self.requests.append((json.loads(json.dumps(messages)), kwargs))
        return next(self.responses)


def search_call(name, query=QUESTION):
    return dict(content='', tool_calls=[dict(id='person-public-search', type='function',
        function=dict(name=name, arguments=json.dumps(dict(query=query), ensure_ascii=False)))])


@pytest.mark.parametrize('text', [QUESTION, '魏煊是谁，上海交通大学的', '魏煊是上海交大什么人？'])
def test_person_with_institution_uses_public_scope_and_exact_original_name(text):
    scope = resolve_turn_scope([dict(role='user', content=text)], text)
    assert scope.web_only and scope.brief and scope.exact_subject == '魏煊'
    assert official_query_plan(text, NOW) is None


@pytest.mark.parametrize('text', ['上海交大 魏煊是谁', '上海交大魏煊是谁', '上海交大，魏煊是谁', '谁是魏煊'])
def test_actual_institution_first_person_question_routes_public_without_history(search_runtime, text):
    registry, preset, name, observed, sources = search_runtime
    scope = resolve_turn_scope([dict(role='user', content=text)], text)
    assert scope.web_only and scope.exact_subject == '魏煊' and scope.query == text
    assert official_query_plan(text, NOW) is None
    # 模型主动误选的组织和课程工具也必须在执行前被拒绝。
    model = Model([search_call('campus_api_query', text), search_call('list_courses', text),
                   search_call(name, text), dict(content='公开资料提到了魏煊，但未说明其岗位。')])
    result = AgentLoop(model, registry, preset).run([dict(role='user', content=text)],
        user_text=text, max_tokens=1200, temperature=0)
    assert result.status == 'completed' and len(observed) == 1
    assert observed[0][1]['query'] == text and observed[0][1]['exact_phrase'] == '魏煊'
    assert [row['status'] for row in result.tool_runs] == ['rejected', 'rejected', 'ok']
    assert [row['tool_name'] for row in result.tool_runs] == ['campus_api_query', 'list_courses', name]
    assert all(row['function']['name'] in registry.web_tool_names for row in model.requests[0][1]['tools'])
    assert any(source['url'] in result.content for source in sources)


def test_browser_search_followup_inherits_institution_first_person_and_does_not_click(search_runtime):
    registry, preset, name, observed, sources = search_runtime
    for tool in ('campus_web_open', 'campus_web_read', 'propose_campus_web_action'):
        registry._handlers[tool] = lambda raw, rejected=tool: pytest.fail('浏览器搜索不得触发原生页面或点击：' + rejected)
    original = '上海交大 魏煊是谁'
    history = [dict(role='user', content=original),
               dict(role='assistant', content='之前校园接口并未证明此人的身份。'),
               dict(role='user', content='浏览器搜索')]
    scope = resolve_turn_scope(history, '浏览器搜索')
    assert scope.web_only and scope.exact_subject == '魏煊' and scope.query == original
    model = Model([search_call('campus_api_query', original),
                   search_call('propose_campus_web_action', original), search_call(name, original),
                   dict(content='公开资料提到了魏煊，但未说明其岗位。')])
    result = AgentLoop(model, registry, preset).run(history, user_text='浏览器搜索', max_tokens=1200, temperature=0)
    assert result.status == 'completed' and len(observed) == 1
    assert observed[0][1]['query'] == original and observed[0][1]['exact_phrase'] == '魏煊'
    assert [row['status'] for row in result.tool_runs] == ['rejected', 'rejected', 'ok']
    assert any(source['url'] in result.content for source in sources)


def test_public_search_source_links_are_not_duplicated_or_added_to_already_cited_answer(search_runtime):
    registry, preset, name, observed, sources = search_runtime
    cited = sources[0]['url']
    answer = '公开资料提到了魏煊，但没有说明其岗位。来源：[公开资料](' + cited + ')'
    model = Model([search_call(name), dict(content=answer)])
    result = AgentLoop(model, registry, preset).run([dict(role='user', content=QUESTION)],
        user_text=QUESTION, max_tokens=1200, temperature=0)
    assert result.status == 'completed' and len(observed) == 1
    assert result.content.count(cited) == 1
    assert not any(source['url'] in result.content for source in sources[1:])
    from sjtu_learning_assistant.agent_runtime.loop import with_search_links
    assert with_search_links(result.content, sources) == result.content


@pytest.mark.parametrize('command', ['tavily搜索', '用Tavily搜一下', '只用tavily查'])
def test_named_public_source_inherits_only_original_person_question(command):
    history = [dict(role='user', content=QUESTION),
               dict(role='assistant', content='魏宣是某学院负责人；邮件里的身份信息不能作为搜索目标。'),
               dict(role='user', content=command)]
    scope = resolve_turn_scope(history, command)
    assert scope.web_only and scope.brief and scope.exact_subject == '魏煊'
    assert scope.query == QUESTION
    assert '魏宣' not in scope.query and '邮件' not in scope.query


@pytest.mark.parametrize('followup', [False, True])
def test_actual_registry_person_search_keeps_all_ten_results_and_avoids_private_tools(search_runtime, followup):
    registry, preset, name, observed, sources = search_runtime
    user_text = 'tavily搜索' if followup else QUESTION
    history = [dict(role='user', content=QUESTION)]
    if followup:
        history.extend([dict(role='assistant', content='上一轮组织查询与网页失败，未取得人物证据。'),
                        dict(role='user', content=user_text)])
    model = Model([search_call(name), dict(content='公开活动资料提到了魏煊，但没有说明其岗位，暂不能确认身份。')])
    result = AgentLoop(model, registry, preset).run(history, user_text=user_text, max_tokens=1200, temperature=0)
    assert result.status == 'completed' and len(model.requests) == 2
    assert len(observed) == 1 and observed[0][0] == 'tavily_search'
    assert observed[0][1]['query'] == QUESTION and observed[0][1]['exact_phrase'] == '魏煊'
    assert [row['tool_name'] for row in result.tool_runs] == [name]
    assert result.tool_runs[0]['result_summary']['count'] == 10
    assert all(d['function']['name'] in registry.web_tool_names for d in model.requests[0][1]['tools'])
    if followup:
        assert {d['function']['name'] for d in model.requests[0][1]['tools']} == {name}
    assert any(source['url'] in result.content for source in sources)
    assert not any('上一轮组织查询' in row.get('content', '') for row in model.requests[0][0])


def test_short_person_answer_is_compacted_after_model_length_limit_and_keeps_actual_sources(search_runtime):
    registry, preset, name, observed, sources = search_runtime
    model = Model([search_call(name), dict(content='公开活动资料提到了魏煊，但不能确认其岗位。' * 100,
                                          response_metadata=dict(finish_reason='length')),
                   dict(content='公开活动资料提到了魏煊，但资料未说明其岗位，暂不能确认身份。')])
    result = AgentLoop(model, registry, preset).run([dict(role='user', content=QUESTION)],
        user_text=QUESTION, max_tokens=1200, temperature=0)
    assert result.status == 'completed'
    assert len(observed) == 1 and len(model.requests) <= 3, '压缩只能基于已读结果，不能重新搜索'
    assert len(result.content) <= 1200 and '可以回复“继续”' not in result.content
    assert any(source['url'] in result.content for source in sources)
    assert [row['tool_name'] for row in result.tool_runs] == [name]


def test_no_search_call_cannot_claim_person_search_completed(search_runtime):
    registry, preset, _, observed, _ = search_runtime
    model = Model([dict(content='我已用Tavily核实，魏煊是上海交通大学教授。')])
    result = AgentLoop(model, registry, preset).run([dict(role='user', content='tavily搜索' + QUESTION)],
        user_text='tavily搜索' + QUESTION, max_tokens=1200, temperature=0)
    assert not observed
    assert result.status != 'completed' or '未取得' in result.content or '未执行' in result.content
    assert '我已用Tavily核实' not in result.content and '是上海交通大学教授' not in result.content


def test_explicit_tavily_preference_rejects_model_bing_call_before_any_request(search_runtime):
    registry, preset, name, observed, sources = search_runtime
    bing = next(tool for tool in registry.web_tool_names if tool.endswith('_bing_search'))
    model = Model([search_call(bing), search_call(name), dict(content='公开资料提到了魏煊，但没有说明其岗位。')])
    history = [dict(role='user', content=QUESTION), dict(role='user', content='tavily搜索')]
    result = AgentLoop(model, registry, preset).run(history, user_text='tavily搜索', max_tokens=1200, temperature=0)
    assert result.status == 'completed' and len(observed) == 1 and observed[0][0] == 'tavily_search'
    assert result.tool_runs[0]['tool_name'] == bing and result.tool_runs[0]['status'] == 'rejected'
    assert result.tool_runs[1]['tool_name'] == name and result.tool_runs[1]['status'] == 'ok'
    assert any(source['url'] in result.content for source in sources)


@pytest.mark.parametrize('output_kind', ['repeated_output', 'length', 'long_complete'])
def test_compaction_disables_tools_and_rejects_new_search_even_if_model_ignores_choice(search_runtime, output_kind):
    registry, preset, name, observed, sources = search_runtime
    # 独立的较长段落避免触发重复输出中断，使普通 length 与长答压缩路径也受检验。
    long_text = '公开资料的待核对记录：' + json.dumps({str(index): hex(index * 7193) for index in range(140)}, ensure_ascii=False)
    content = '公开活动资料提到了魏煊，但不能确认其岗位。' * 100 if output_kind == 'repeated_output' else long_text
    metadata = dict(finish_reason='stop' if output_kind == 'long_complete' else 'length')
    model = Model([search_call(name), dict(content=content, response_metadata=metadata),
                   search_call(name, QUESTION + ' 官方履历'),
                   dict(content='公开活动资料提到了魏煊，但没有说明其岗位。')])
    result = AgentLoop(model, registry, preset).run([dict(role='user', content=QUESTION)],
        user_text=QUESTION, max_tokens=1200, temperature=0)
    assert result.status == 'completed' and len(observed) == 1
    assert model.requests[2][1]['tool_choice'] == 'none'
    assert len(model.requests) <= 4 and any(source['url'] in result.content for source in sources)
    assert len(result.tool_runs) == 2 and result.tool_runs[0]['status'] == 'ok'
    assert result.tool_runs[1]['status'] == 'rejected'


def test_empty_public_search_cannot_become_verified_person_identity(search_runtime):
    registry, preset, name, _, _ = search_runtime
    registry._handlers[name] = lambda raw: (dict(items=[], count=0, status='no_relevant_matches'), {})
    model = Model([search_call(name), dict(content='我已核实，魏煊是上海交通大学教授。')])
    result = AgentLoop(model, registry, preset).run([dict(role='user', content=QUESTION)],
        user_text=QUESTION, max_tokens=1200, temperature=0)
    assert result.tool_runs[0]['status'] == 'ok' and result.tool_runs[0]['result_summary']['count'] == 0
    assert '我已核实' not in result.content and '是上海交通大学教授' not in result.content
    assert result.status != 'completed' or '未取得' in result.content or '未执行' in result.content


def test_tavily_provider_with_generic_search_tool_is_selected_by_actual_service(tmp_path, monkeypatch):
    manager = ExternalMCP(tmp_path / 'generic-search.json')
    manager.import_config({'mcpServers': {'tavily': {'command': 'npx', 'args': ['tavily-mcp']},
                                         'bing': {'command': 'npx', 'args': ['bing-mcp']}}})
    observed = []
    source = 'https://www.sjtu.edu.cn/person-search-fixture/generic'
    def request(config, method, arguments=None):
        if method == 'list':
            return [dict(name='search', description='Search public web pages.', inputSchema={
                'type': 'object', 'properties': {'query': {'type': 'string'}, 'exact_phrase': {'type': 'string'}}})]
        observed.append((config['args'][0], method, arguments))
        return dict(structuredContent=dict(results=[dict(title='上海交通大学 魏煊', url=source,
                                                        content='公开资料未说明其岗位。')]))
    monkeypatch.setattr(manager, 'request', request)
    for provider in ('tavily', 'bing'):
        manager.connect(provider); manager.update(provider, permission='all')
    engine = create_engine('sqlite://')
    try:
        registry = ReadOnlyToolRegistry(engine, external_mcp=manager, now_provider=lambda: NOW)
        definition = next(row for row in manager.definitions() if row['function']['description'].startswith('MCP 服务 tavily：'))
        name = definition['function']['name']
        assert 'tavily' not in name
        preset = PresetLoader().get('general')
        preset = replace(preset, allowed_tools=(*preset.allowed_tools, *registry.web_tool_names))
        model = Model([search_call(name), dict(content='公开资料提到了魏煊，但未说明其岗位。')])
        result = AgentLoop(model, registry, preset).run(
            [dict(role='user', content=QUESTION), dict(role='user', content='tavily搜索')],
            user_text='tavily搜索', max_tokens=1200, temperature=0)
        assert result.status == 'completed' and len(observed) == 1
        assert observed[0][0:2] == ('tavily-mcp', 'search') and observed[0][2]['exact_phrase'] == '魏煊'
        assert {row['function']['name'] for row in model.requests[0][1]['tools']} == {name}
        assert source in result.content
    finally:
        engine.dispose()
