import io
import json
from types import SimpleNamespace
from unittest.mock import patch
from sjtu_learning_assistant.mcp_server import KNOWLEDGE_TOOLS, MCPServer, create_knowledge_stdio_registry
from sjtu_learning_assistant.agent_runtime.tools import ReadOnlyToolRegistry
from sjtu_learning_assistant.dashboard_service import DashboardService


def test_knowledge_config_has_distinct_read_only_source_and_frozen_modes():
    for frozen in (False, True):
        with patch('sjtu_learning_assistant.dashboard_service.sys.frozen', frozen, create=True):
            config = DashboardService.knowledge_mcp_config()
        assert config['read_only'] is True
        assert set(config['tools']) == set(KNOWLEDGE_TOOLS)
        assert '--knowledge-mcp-stdio' in config['args'] if frozen else '--knowledge-only' in config['args']
        assert '--mcp-stdio' not in config['args']


def test_knowledge_server_lists_only_five_read_tools_and_blocks_other_calls():
    knowledge = SimpleNamespace(search=lambda **kwargs: {'items': [{'title': '知识命中', 'excerpt': '模型与优化'}], 'count': 1})
    registry = ReadOnlyToolRegistry(None, compiled_knowledge=knowledge)
    server = MCPServer(registry, allowed_tools=KNOWLEDGE_TOOLS, server_name='sjtu-knowledge')
    messages = [dict(jsonrpc='2.0', id=1, method='initialize', params={}),
                dict(jsonrpc='2.0', id=2, method='tools/list'),
                dict(jsonrpc='2.0', id=3, method='tools/call', params=dict(name='search_compiled_knowledge', arguments=dict(query='模型')))]
    stream = io.StringIO('\n'.join(json.dumps(m) for m in messages) + '\n'); output = io.StringIO()
    server.serve(stream, output)
    responses = [json.loads(line) for line in output.getvalue().splitlines()]
    assert responses[0]['result']['serverInfo']['name'] == 'sjtu-knowledge'
    tools = responses[1]['result']['tools']
    assert set(t['name'] for t in tools) == set(KNOWLEDGE_TOOLS)
    assert all(t['annotations']['readOnlyHint'] for t in tools)
    assert responses[2]['result']['isError'] is False
    assert '知识命中' in json.dumps(responses[2], ensure_ascii=False)
    with patch.object(registry, 'execute', side_effect=AssertionError('不得进入其他工具执行')):
        for name in ('search_messages', 'native_calendar_save', 'propose_file_change', 'list_workspace_files'):
            response = server.handle_request(dict(jsonrpc='2.0', id=4, method='tools/call', params=dict(name=name, arguments={})))
            assert response['error']['code'] == -32602


def test_factory_does_not_initialize_calendar_workspace_or_resolve_credentials():
    with patch('sjtu_learning_assistant.mcp_server.native_calendar_service', side_effect=AssertionError('禁止日历')), patch('sjtu_learning_assistant.local_settings.SettingsStore.resolve', side_effect=AssertionError('禁止凭据')):
        registry = create_knowledge_stdio_registry(None)
    assert registry.native_calendar is None
    assert registry.workspace is None
    assert registry.mail_account is None
    assert not registry.web_tool_names
