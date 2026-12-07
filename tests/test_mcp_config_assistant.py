import json
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.external_mcp import ExternalMCP, MCPClientError
from sjtu_learning_assistant.local_credential_store import LocalCredentialStore
from sjtu_learning_assistant.unified_keychain import UnifiedKeychain
from sjtu_learning_assistant.sensitive_config import SensitiveConfigVault, MaskedAIClient, SensitiveConfigError, is_system_config_change
from sjtu_learning_assistant.mcp_config_assistant import MCPConfigAssistant, TAVILY, config_intent, _doc_url
from sjtu_learning_assistant.agent_runtime.tools import ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.loop import AgentLoop
from sjtu_learning_assistant.agent_runtime.presets import PresetLoader

SYNTHETIC = 'synthetic-tavily-credential-not-real-281'

@pytest.fixture
def setup(tmp_path):
    backend = UnifiedKeychain(native=LocalCredentialStore(tmp_path / 'profile'))
    with patch('sjtu_learning_assistant.unified_keychain.unified_backend', return_value=backend):
        manager = ExternalMCP(tmp_path / 'external-mcp.json')
        vault = SensitiveConfigVault()
        yield manager, vault, MCPConfigAssistant(manager, vault, 'session'), tmp_path
        vault.close()


def test_input_boundary_model_references_and_persistent_mcp_auth(setup):
    manager, vault, assistant, root = setup
    original = {'mcpServers': {'tavily': {'command': 'npx', 'args': ['-y', 'tavily-mcp'], 'env': {'TAVILY_API_KEY': SYNTHETIC, 'DEFAULT_PARAMETERS': '{"max_results":1}'}}}}
    masked = vault.safe('session', original, trusted=True)
    ref = masked['mcpServers']['tavily']['env']['TAVILY_API_KEY']
    assert ref.startswith('[masked_config_') and SYNTHETIC not in json.dumps(masked)
    result = assistant.save({'config': masked})
    assert result['saved'] and not result['verified']
    assert SYNTHETIC not in json.dumps(result)
    assert manager._request_config(manager.load()['tavily']['config'])['env']['TAVILY_API_KEY'] == SYNTHETIC
    assert SYNTHETIC not in ''.join(p.read_text() for p in root.glob('*.json'))
    assert SYNTHETIC.encode() not in (root/'profile/local-config/credentials-v1.bin').read_bytes()
    vault.close()
    # Both vault and encrypted store restart independently; no keychain and no network.
    backend = UnifiedKeychain(native=LocalCredentialStore(root/'profile'))
    with patch('sjtu_learning_assistant.unified_keychain.unified_backend', return_value=backend):
        restarted = ExternalMCP(manager.path)
        assert restarted._request_config(restarted.load()['tavily']['config'])['env']['TAVILY_API_KEY'] == SYNTHETIC
        public = MCPConfigAssistant(restarted, SensitiveConfigVault(), 'new').get({})
        assert SYNTHETIC not in json.dumps(public)


def test_pasted_json_inside_request_masks_env_without_losing_plain_config(setup):
    manager, vault, assistant, root = setup
    text = '请配置 MCP 服务 '+json.dumps({'mcpServers': {'tavily': {'command': 'npx', 'args': ['-y','tavily-mcp'], 'env': {'TAVILY_API_KEY': SYNTHETIC}}}})
    masked = vault.safe('session', text, trusted=True)
    assert SYNTHETIC not in masked and 'npx' in masked and 'tavily-mcp' in masked
    config = json.loads(masked[masked.index('{'):])
    assistant.save({'config': config})
    assert manager._request_config(manager.load()['tavily']['config'])['env']['TAVILY_API_KEY'] == SYNTHETIC
    assert not is_system_config_change(masked) and config_intent(masked)


def test_empty_template_then_key_preserves_other_services_and_environment(setup):
    manager, vault, assistant, root = setup
    manager.import_config({'mcpServers': {'other': {'command':'python3', 'args':[]}}})
    manager.ensure_defaults()
    other = manager.load()['other']
    assistant.save({'config': TAVILY})
    assert assistant.verify({'id':'tavily','probe':True})['status']=='needs_credentials'
    ref=vault.seal('session', SYNTHETIC)
    assistant.save({'config': {'mcpServers': {'tavily': {'command':'npx','args':['-y','tavily-mcp'],'env':{'TAVILY_API_KEY':ref}}}}})
    assert manager.load()['other']==other
    manager.update('tavily',delete=True)
    manager.ensure_defaults()
    assert 'tavily' not in manager.load()


def test_untrusted_expired_and_cross_session_refs_cannot_write(setup):
    manager,vault,assistant,_=setup
    for ref in (vault.safe('session',{'key':SYNTHETIC})['key'], vault.seal('another',SYNTHETIC),'[masked_config_'+'0'*32+']'):
        with pytest.raises(SensitiveConfigError):
            assistant.save({'config': {'mcpServers': {'tavily': {'command':'npx','env':{'TAVILY_API_KEY':ref}}}}})
    assert manager.load()=={}


def test_header_auth_uses_raw_value_at_local_transport_only(setup):
    manager,vault,assistant,_=setup
    ref=vault.seal('session',SYNTHETIC)
    assistant.save({'config':{'mcpServers':{'tavily':{'type':'streamable-http','url':'https://mcp.tavily.com/mcp/','headers':{'Authorization':'Bearer '+ref}}}}})
    config=manager._request_config(manager.load()['tavily']['config'])
    assert config['headers']['Authorization']=='Bearer '+SYNTHETIC
    assert SYNTHETIC not in json.dumps(assistant.get({}))
    with pytest.raises(MCPClientError):
        manager.import_config({'mcpServers':{'unsafe':{'url':'https://example.com/?apiKey=secret'}}})


@pytest.mark.parametrize('transport', ['stdio', 'http', 'streamableHttp', 'sse'])
def test_equivalent_save_preserves_connection_tools_permission_and_secret(setup, transport):
    manager, vault, assistant, _ = setup
    ref = vault.seal('session', SYNTHETIC)
    spec = ({'command':'synthetic', 'env':{'API_KEY':ref}} if transport == 'stdio' else
            {'transport':transport, 'url':'https://example.org/mcp', 'headers':{'Authorization':'Bearer '+ref}})
    config = {'mcpServers':{'sample':spec}}
    assistant.save({'config':config})
    tool = {'name':'synthetic_read', 'inputSchema':{'type':'object'}, 'annotations':{'readOnlyHint':True}}
    with patch.object(manager, 'request', return_value=[tool]):
        manager.connect('sample')
    manager.update('sample', permission='all')
    before = manager.load()['sample']
    canonical = manager.normalize_config(config)['sample']
    with patch.object(manager, 'import_config', wraps=manager.import_config) as save:
        assistant.save({'config':config})
        assistant.save({'config':{'mcpServers':{'sample':canonical}}})
        save.assert_not_called()
    assert manager.load()['sample'] == before
    local = manager._request_config(before['config'])
    assert SYNTHETIC in json.dumps(local)
    assert SYNTHETIC not in json.dumps(assistant.get({}))
    changed = dict(canonical, timeout=45)
    assistant.save({'config':{'mcpServers':{'sample':changed}}})
    after = manager.load()['sample']
    assert not after['enabled'] and not after['tools'] and after['permission'] == 'read_only'


def test_connection_and_real_search_receipts_distinguish_errors(setup):
    manager,vault,assistant,_=setup
    ref=vault.seal('session',SYNTHETIC)
    assistant.save({'config':{'mcpServers':{'tavily':{'command':'npx','env':{'TAVILY_API_KEY':ref}}}}})
    calls=[]
    def request(config, method, args=None):
        assert manager._request_config(config)['env']['TAVILY_API_KEY']==SYNTHETIC
        calls.append(method)
        if method=='list':return [{'name':'tavily_search','inputSchema':{'type':'object'},'annotations':{'readOnlyHint':True}}]
        return {'structuredContent':{'results':[{'title':'Tavily','url':'https://tavily.com'}]},'content':[]}
    with patch.object(manager,'request',side_effect=request):
        receipt=assistant.verify({'id':'tavily','probe':True})
        assert receipt['verified'] and receipt['status']=='ready'
        assert calls==['list','tavily_search'] and manager.load()['tavily']['permission']=='read_only'
    with patch.object(manager,'request',side_effect=MCPClientError('服务连接失败')):
        with pytest.raises(MCPClientError):assistant.verify({'id':'tavily'})


@pytest.mark.parametrize('url',['http://tavily.com/a','https://127.0.0.1/a','https://tavily.com/?key=hidden','https://tavily.com:444/a','https://user:pass@tavily.com/a'])
def test_config_doc_boundary(url):
    with pytest.raises(MCPClientError):_doc_url(url)


def test_bad_case_now_can_save_and_model_has_the_actual_tools(setup):
    manager,vault,assistant,_=setup
    engine=create_engine('sqlite://')
    class Model:
        model='synthetic'
        def chat_completion(self,messages,**kwargs):
            assert SYNTHETIC not in json.dumps(messages)
            names={t['function']['name'] for t in kwargs.get('tools',[])}
            assert 'save_mcp_config' in names and 'propose_system_config' not in names
            if not manager.load():
                config=json.loads(vault.safe('session',json.dumps({'mcpServers':{'tavily':{'command':'npx','env':{'TAVILY_API_KEY':SYNTHETIC}}}}),trusted=True))
                return {'content':'正在保存本机配置。','tool_calls':[{'id':'one','type':'function','function':{'name':'save_mcp_config','arguments':json.dumps({'config':config})}}]}
            return {'content':'已保存 Tavily 配置，尚未连接验证。','tool_calls':[]}
    try:
        registry=ReadOnlyToolRegistry(engine,external_mcp=manager,config_vault=vault,config_scope='session',sanitizer=lambda x:vault.safe('session',x))
        text=vault.safe('session','给我配置 tavily MCP 服务，我的密钥是 '+SYNTHETIC,trusted=True)
        result=AgentLoop(MaskedAIClient(Model(),vault,'session'),registry,PresetLoader().get('general')).run([{'role':'user','content':text}],user_text=text,max_tokens=800,temperature=0)
        assert result.status=='completed' and result.tool_runs[0]['tool_name']=='save_mcp_config'
        assert manager._request_config(manager.load()['tavily']['config'])['env']['TAVILY_API_KEY']==SYNTHETIC
        assert SYNTHETIC not in json.dumps(result.tool_runs)
    finally:engine.dispose()


def test_embedded_mcp_skill_fallback_is_loaded():
    from sjtu_learning_assistant.mcp_config_assistant import skill_prompt
    assert 'save_mcp_config' in skill_prompt() and 'read_mcp_setup_doc' in skill_prompt()


@pytest.mark.parametrize('config', [
    {'command':'npx','args':['-y','tavily-mcp@latest']},
    {'command':'/some/node/bin/npx','args':['-y','tavily-mcp']},
    {'type':'streamable-http','url':'https://mcp.tavily.com/mcp/'},
])
def test_official_tavily_query_tools_without_annotations_are_read_only(config):
    from sjtu_learning_assistant.external_mcp import read_only_tool
    assert read_only_tool(config,{'name':'tavily-search'})
    assert not read_only_tool(config,{'name':'delete_item'})

@pytest.mark.parametrize('config', [
    {'command':'python','args':['-y','tavily-mcp']},
    {'command':'npx','args':['-y','unrelated-package']},
    {'command':'npx','args':['-y','tavily-mcp','--other']},
    {'type':'streamable-http','url':'https://example.com/mcp/'},
])
def test_unknown_servers_do_not_gain_query_permissions(config):
    from sjtu_learning_assistant.external_mcp import read_only_tool
    assert not read_only_tool(config,{'name':'tavily-search'})


def test_empty_auth_prefix_in_skill_does_not_block_model_calls():
    vault=SensitiveConfigVault()
    assert vault.safe('session','headers.Authorization="Bearer "')=='headers.Authorization="Bearer "'


@pytest.mark.parametrize('failure', ('credential', 'legacy_timeout'))
def test_config_tool_recovers_service_from_complete_new_config(setup, failure):
    from sjtu_learning_assistant.external_mcp import write_json
    manager, vault, assistant, _ = setup
    manager.import_config({'mcpServers': {
        'sample': {'command': 'synthetic'},
        'other': {'command': 'unchanged-synthetic'}
    }})
    tool = {'name': 'synthetic_read', 'inputSchema': {'type': 'object'},
            'annotations': {'readOnlyHint': True}}
    with patch.object(manager, 'request', return_value=[tool]):
        manager.connect('sample')
        manager.connect('other')
    manager.update('sample', permission='all')
    manager.update('other', permission='all')
    data = manager.load()
    other = data['other']
    if failure == 'credential':
        data['sample']['config']['_credential_ref'] = 'synthetic-missing-reference'
        data['sample']['config']['env'] = {'API_KEY': ''}
    else:
        data['sample']['config']['timeout'] = 'legacy-invalid-timeout'
    write_json(manager.path, data)
    replacement = vault.seal('session', SYNTHETIC)
    result = assistant.save({'config': {'mcpServers': {
        'sample': {'command': 'synthetic', 'env': {'API_KEY': replacement}}
    }}})
    assert result['saved'] and result['saved_services'] == ['sample']
    assert SYNTHETIC not in json.dumps(result)
    repaired = manager.load()['sample']
    assert not repaired['enabled'] and repaired['tools'] == []
    assert repaired['permission'] == 'read_only'
    assert manager._request_config(repaired['config'])['env']['API_KEY'] == SYNTHETIC
    assert manager.load()['other'] == other
