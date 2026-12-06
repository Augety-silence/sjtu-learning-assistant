"""MCP 重新发现保留当前权限选择；全部数据为合成值。"""
import threading
from unittest.mock import patch

import pytest

from sjtu_learning_assistant.external_mcp import ExternalMCP, MCPClientError


def discovery_tools(description='initial'):
    return [
        {'name': name, 'description': description, 'inputSchema': {'type': 'object'},
         'annotations': {'readOnlyHint': True}}
        for name in ('allowed', 'blocked')
    ]


@pytest.fixture
def manager(tmp_path):
    manager = ExternalMCP(tmp_path / 'mcp.json')
    manager.import_config({'mcpServers': {'sample': {'command': 'synthetic'}}})
    with patch.object(manager, 'request', return_value=discovery_tools()):
        manager.connect('sample')
    return manager


def test_reconnect_preserves_deselected_tools_and_refreshes_metadata(manager):
    manager.update('sample', tools=['allowed'], permission='all')
    with patch.object(manager, 'request', return_value=discovery_tools('refreshed')):
        manager.connect('sample')
    row = manager.load()['sample']
    assert row['permission'] == 'all' and row['enabled']
    assert [tool['name'] for tool in row['tools'] if tool['enabled']] == ['allowed']
    assert all(tool['description'] == 'refreshed' for tool in row['tools'])
    blocked = next(tool for tool in row['tools'] if tool['name'] == 'blocked')
    with patch.object(manager, 'request') as request:
        with pytest.raises(MCPClientError):
            manager.call(blocked['model_name'], {})
        request.assert_not_called()
    assert [item['function']['name'] for item in manager.definitions()] == [
        next(tool for tool in row['tools'] if tool['name'] == 'allowed')['model_name']
    ]


@pytest.mark.parametrize('change', ['selection', 'disable', 'config'])
def test_discovery_respects_concurrent_permission_and_config_changes(manager, change):
    entered, release = threading.Event(), threading.Event()
    errors = []

    def discover(config, method, arguments=None):
        assert method == 'list'
        entered.set()
        assert release.wait(3), 'test did not release discovery'
        return discovery_tools('refreshed')

    def reconnect():
        try:
            manager.connect('sample')
        except BaseException as error:
            errors.append(error)

    with patch.object(manager, 'request', side_effect=discover):
        worker = threading.Thread(target=reconnect)
        worker.start()
        try:
            assert entered.wait(3), 'discovery did not start'
            if change == 'selection':
                manager.update('sample', tools=['allowed'])
            elif change == 'disable':
                manager.update('sample', enabled=False)
            else:
                manager.import_config({'mcpServers': {'sample': {'command': 'changed-synthetic'}}})
        finally:
            release.set()
            worker.join(3)
        assert not worker.is_alive()
    row = manager.load()['sample']
    if change == 'selection':
        assert not errors
        assert [tool['name'] for tool in row['tools'] if tool['enabled']] == ['allowed']
        assert all(tool['description'] == 'refreshed' for tool in row['tools'])
    else:
        assert len(errors) == 1 and isinstance(errors[0], MCPClientError)
        assert not row['enabled']
        assert manager.definitions() == []


def test_first_discovery_still_enables_new_service(tmp_path):
    manager = ExternalMCP(tmp_path / 'mcp.json')
    manager.import_config({'mcpServers': {'sample': {'command': 'synthetic'}}})
    with patch.object(manager, 'request', return_value=discovery_tools()):
        manager.connect('sample')
    row = manager.load()['sample']
    assert row['enabled'] and all(tool['enabled'] for tool in row['tools'])
    assert len(manager.definitions()) == 2


def test_verification_does_not_probe_a_deselected_tool(manager):
    from sjtu_learning_assistant.mcp_config_assistant import MCPConfigAssistant
    from sjtu_learning_assistant.sensitive_config import SensitiveConfigVault

    manager.update('sample', tools=['allowed'])
    vault = SensitiveConfigVault()
    try:
        assistant = MCPConfigAssistant(manager, vault, 'synthetic-scope')
        def request_result(config, method, arguments=None):
            if method == 'list':
                return discovery_tools()
            return {'content': [], 'structuredContent': {'status': 'synthetic-probe'}}

        with patch.object(manager, 'request', side_effect=request_result) as request:
            receipt = assistant.verify({'id': 'sample', 'probe': True, 'tool': 'blocked'})
        assert receipt['status'] == 'probe_unsupported'
        assert receipt['available_tools'] == ['allowed']
        assert not receipt['verified']
        assert [call.args[1] for call in request.call_args_list] == ['list']
    finally:
        vault.close()
