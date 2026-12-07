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


@pytest.mark.parametrize('timeout', [True, None, '45', 0, -1, float('nan'), float('inf')])
def test_import_rejects_invalid_timeouts_before_persisting(tmp_path, timeout):
    manager = ExternalMCP(tmp_path / 'mcp.json')
    with pytest.raises(MCPClientError, match='timeout'):
        manager.import_config({'mcpServers': {'sample': {'command': 'synthetic', 'timeout': timeout}}})
    assert not manager.path.exists()


def test_request_obeys_custom_timeout_and_cancels_transport(tmp_path):
    import asyncio
    manager = ExternalMCP(tmp_path / 'mcp.json')
    cancelled = threading.Event()
    async def delayed(config, method, arguments=None):
        try:
            await asyncio.sleep(.1)
            return 'too late'
        finally:
            cancelled.set()
    with patch.object(manager, '_request', side_effect=delayed):
        with pytest.raises(MCPClientError, match='TimeoutError'):
            manager.request({'type': 'stdio', 'command': 'synthetic', 'timeout': .01}, 'list')
    assert cancelled.is_set()


def test_equivalent_manual_import_preserves_authorization_and_tool_choices(manager):
    manager.update('sample', tools=['allowed'], permission='all')
    before = manager.load()['sample']
    manager.import_config({'mcpServers': {'sample': {'command': 'synthetic', 'transport': 'stdio', 'env': {}, 'headers': {}, 'args': []}}})
    assert manager.load()['sample'] == before
    assert len(manager.definitions()) == 1


def test_equivalent_manual_import_preserves_encrypted_reference(manager):
    from sjtu_learning_assistant.external_mcp import write_json
    manager.update('sample', tools=['allowed'], permission='all')
    data = manager.load()
    data['sample']['config']['_credential_ref'] = 'synthetic-reference'
    data['sample']['config']['env'] = {'TOKEN': ''}
    write_json(manager.path, data)
    before = manager.load()['sample']
    actual = {**before['config'], 'env': {'TOKEN': 'synthetic-value'}}
    with patch.object(manager, '_request_config', return_value=actual), patch.object(manager, '_protect_config', return_value=before['config']) as protect:
        manager.import_config({'mcpServers': {'sample': {'command': 'synthetic', 'env': {'TOKEN': 'synthetic-value'}}}})
    assert manager.load()['sample'] == before
    protect.assert_not_called()


@pytest.mark.parametrize('failure', ['credential', 'legacy_timeout'])
def test_manual_import_can_recover_unreadable_or_invalid_previous_config(manager, failure):
    from sjtu_learning_assistant.external_mcp import write_json
    if failure == 'legacy_timeout':
        data = manager.load()
        data['sample']['config']['timeout'] = 'legacy-invalid'
        write_json(manager.path, data)
        manager.import_config({'mcpServers': {'sample': {'command': 'synthetic'}}})
    else:
        with patch.object(manager, '_request_config', side_effect=MCPClientError('synthetic missing credential')):
            manager.import_config({'mcpServers': {'sample': {'command': 'synthetic'}}})
    row = manager.load()['sample']
    assert not row['enabled'] and row['tools'] == []
    assert row['permission'] == 'read_only'
    assert 'timeout' not in row['config']


def test_request_default_timeout_is_preserved(tmp_path):
    import asyncio
    manager = ExternalMCP(tmp_path / 'mcp.json')
    async def result(config, method, arguments=None):
        return 'ready'
    wait_for = asyncio.wait_for
    with patch.object(manager, '_request', side_effect=result), patch('asyncio.wait_for', wraps=wait_for) as bounded:
        assert manager.request({'type': 'stdio', 'command': 'synthetic'}, 'list') == 'ready'
    assert bounded.call_args.kwargs['timeout'] == 45


@pytest.mark.parametrize('timeout', [301, 3600, 3600.5])
def test_long_timeout_preserves_legacy_configuration_and_request_behavior(tmp_path, timeout):
    import asyncio
    manager = ExternalMCP(tmp_path / 'mcp.json')
    manager.import_config({'mcpServers': {'sample': {'command': 'synthetic', 'timeout': timeout}}})
    config = manager.load()['sample']['config']
    assert config['timeout'] == timeout
    async def result(config, method, arguments=None):
        return 'ready'
    wait_for = asyncio.wait_for
    with patch.object(manager, '_request', side_effect=result), patch('asyncio.wait_for', wraps=wait_for) as bounded:
        assert manager.request(config, 'list') == 'ready'
    assert bounded.call_args.kwargs['timeout'] == timeout


@pytest.mark.parametrize('transport', [[], {}, 1, None])
def test_invalid_transport_returns_safe_error_without_changing_saved_services(manager, transport):
    before = manager.path.read_bytes()
    with pytest.raises(MCPClientError, match='支持'):
        manager.import_config({'mcpServers': {'broken': {'command': 'synthetic', 'type': transport}}})
    assert manager.path.read_bytes() == before


@pytest.mark.parametrize('url', ['https://[broken/', 'https://example.com:invalid/mcp'])
def test_invalid_remote_url_returns_safe_error_without_changing_saved_services(manager, url):
    before = manager.path.read_bytes()
    with pytest.raises(MCPClientError, match='地址'):
        manager.import_config({'mcpServers': {'broken': {'url': url}}})
    assert manager.path.read_bytes() == before


@pytest.mark.parametrize('selection', [[{}], [[]], [1]])
def test_invalid_tool_selection_returns_safe_error_without_changing_permissions(manager, selection):
    before = manager.path.read_bytes()
    with pytest.raises(MCPClientError, match='工具选择'):
        manager.update('sample', permission='all', tools=selection)
    assert manager.path.read_bytes() == before
