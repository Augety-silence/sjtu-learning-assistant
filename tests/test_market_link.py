import json
from pathlib import Path
from unittest.mock import patch
import pytest
from sjtu_learning_assistant.external_mcp import ExternalMCP
from sjtu_learning_assistant.market_link import MarketLinkError, MarketSetup, enqueue, parse_link

def test_link_accepts_only_catalogue_identity():
    assert parse_link('sjtu-assistant://market/install?kind=mcp&id=mcp%2Fnotion') == {'kind':'mcp','id':'mcp/notion'}
    for value in ('https://augety.top/market', 'sjtu-assistant://market/install?kind=mcp&id=skills/a', 'sjtu-assistant://market/install?kind=mcp&id=mcp/a&command=sh', 'sjtu-assistant://market/install?kind=mcp&id=mcp/a&id=mcp/b', 'sjtu-assistant://market/install?kind=skill&id=skills/../a'):
        with pytest.raises((MarketLinkError, ValueError)): parse_link(value)

class Service:
    def __init__(self, root): self.manager=ExternalMCP(root/'mcp.json')
    def _external_mcp(self): return self.manager

def test_queue_preview_confirm_and_existing_config_are_separate(tmp_path):
    service=Service(tmp_path); setup=MarketSetup(service,tmp_path)
    enqueue(tmp_path,'sjtu-assistant://market/install?kind=mcp&id=mcp/notion')
    request=setup.pending()['request']; assert setup.pending()['request'] is None
    item={'id':'mcp/notion','type':'MCP','name':'Notion','auth':{'method':'oauth'},'connection':{'transport':'streamable-http','url':'https://mcp.notion.com/mcp'}}
    with patch('sjtu_learning_assistant.market_link._read_catalogue',return_value=[item]):
        draft=setup.prepare(request)
        with pytest.raises(MarketLinkError): setup.prepare({'kind':'mcp','id':'mcp/missing'})
    assert service.manager.load()=={}
    with pytest.raises(MarketLinkError): setup.confirm({'draftId':draft['draftId'],'fields':{}})
    result=setup.confirm({'draftId':draft['draftId'],'fields':{},'confirmed':True})
    assert result['status']=='saved' and result['oauth']
    assert service.manager.load()['market-notion']['enabled'] is False
    with pytest.raises(MarketLinkError):setup.confirm({'draftId':draft['draftId'],'fields':{},'confirmed':True})
    assert service.manager.path.with_suffix('.oauth.json').exists()

def test_local_values_remain_in_application_and_missing_fields_fail(tmp_path):
    setup=MarketSetup(Service(tmp_path),tmp_path)
    item={'id':'mcp/filesystem','type':'MCP','name':'Filesystem','auth':{'method':'local','credentialFields':[{'name':'DIRECTORY','label':'目录','required':True}]},'connection':{'transport':'stdio','command':'npx','args':['-y','server-filesystem','${DIRECTORY}']}}
    with patch('sjtu_learning_assistant.market_link._read_catalogue',return_value=[item]):draft=setup.prepare({'kind':'mcp','id':'mcp/filesystem'})
    value=setup._draft({'draftId':draft['draftId']})
    with pytest.raises(MarketLinkError):setup._config(value,{})
    identity,config=setup._config(value,{'DIRECTORY':'/selected/path'})
    assert identity=='market-filesystem' and config['args'][-1]=='/selected/path'
    assert item['connection']['args'][-1]=='${DIRECTORY}'

def test_skill_bad_download_is_rejected_before_network(tmp_path):
    setup=MarketSetup(Service(tmp_path),tmp_path)
    with pytest.raises(MarketLinkError): setup._install_skill({'item':{'download':'https://example.com/evil.zip'}})

def test_discovery_preserves_disabled_tools_and_caps_default_enablement(tmp_path):
    manager=ExternalMCP(tmp_path/'mcp.json')
    manager.import_config({'mcpServers':{'service':{'url':'https://example.com/mcp'}}})
    tools=[{'name':'tool-'+str(n),'inputSchema':{'type':'object'},'annotations':{'readOnlyHint':True}} for n in range(50)]
    with patch.object(manager,'request',return_value=tools):manager.connect('service')
    row=manager.load()['service']; assert len(row['tools'])==50 and sum(t['enabled'] for t in row['tools'])==36
    manager.update('service',tools=['tool-49'])
    with patch.object(manager,'request',return_value=tools):manager.connect('service')
    assert [t['name'] for t in manager.load()['service']['tools'] if t['enabled']]==['tool-49']
