"""通用配置、新旧技能兼容、引用隔离及工具闭环；全部凭据为合成值。"""
import json
from pathlib import Path
from unittest.mock import patch
import pytest
from sqlalchemy import create_engine
from sjtu_learning_assistant.external_mcp import ExternalMCP, MCPClientError
from sjtu_learning_assistant.skill_packages import SkillPackages, SkillPackageError
from sjtu_learning_assistant.local_credential_store import LocalCredentialStore
from sjtu_learning_assistant.unified_keychain import UnifiedKeychain
from sjtu_learning_assistant.sensitive_config import SensitiveConfigVault, MaskedAIClient, SensitiveConfigError
from sjtu_learning_assistant.mcp_config_assistant import MCPConfigAssistant, config_intent, skill_prompt, _doc_url, read_doc
from sjtu_learning_assistant.agent_runtime.tools import ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.presets import PresetLoader
from sjtu_learning_assistant.agent_runtime.loop import AgentLoop

ROOT=Path(__file__).resolve().parents[1]
SECRET='isolated-app-' + 'secret-not-a-real-account-718'

@pytest.fixture
def setup(tmp_path):
    backend=UnifiedKeychain(native=LocalCredentialStore(tmp_path/'profile'))
    with patch('sjtu_learning_assistant.unified_keychain.unified_backend',return_value=backend):
        manager=ExternalMCP(tmp_path/'mcp.json');vault=SensitiveConfigVault()
        yield manager,vault,MCPConfigAssistant(manager,vault,'new-session'),tmp_path
        vault.close()

@pytest.mark.parametrize('text',['接入飞书','帮我配置腾讯文档','连接腾讯文档','帮我配置MCP服务','添加 Notion MCP','配置 GitHub 连接器','配置任意品牌 MCP 服务'])
def test_generic_service_intent(text):
    assert config_intent(text)

@pytest.mark.parametrize('text',['飞书文档帮我总结','腾讯文档怎么写论文','GitHub是什么','总结这个服务的MCP原理'])
def test_content_request_does_not_become_configuration(text):
    assert not config_intent(text)

@pytest.mark.parametrize('args',[['-s',SECRET],['--app-secret='+SECRET],['--api-key',SECRET]])
def test_argument_credentials_are_masked_restored_and_encrypted(setup,args):
    manager,vault,assistant,tmp=setup
    data={'mcpServers':{'generic':{'command':'npx','args':['-y','fixture-mcp',*args]}}}
    message=vault.safe('new-session','请配置 MCP '+json.dumps(data),trusted=True)
    assert SECRET not in message
    safe=json.loads(message[message.index('{'):]);assistant.save({'config':safe})
    config=manager.load()['generic']['config']
    assert SECRET not in json.dumps(config)
    assert manager._request_config(config)['args']==data['mcpServers']['generic']['args']
    assert SECRET not in json.dumps(assistant.get({}))
    backend=UnifiedKeychain(native=LocalCredentialStore(tmp/'profile'))
    with patch('sjtu_learning_assistant.unified_keychain.unified_backend',return_value=backend):
        assert ExternalMCP(manager.path)._request_config(config)['args']==data['mcpServers']['generic']['args']
    assert SECRET.encode() not in (tmp/'profile/local-config/credentials-v1.bin').read_bytes()

def test_generic_headers_and_empty_templates(setup):
    manager,vault,assistant,_=setup
    data={'mcpServers':{'tencent-docs':{'type':'http','url':'https://docs.qq.com/openapi/mcp','headers':{'Authorization':''}},
                        'feishu':{'command':'npx','args':['-y','@larksuiteoapi/lark-mcp','mcp'],'env':{'APP_ID':'cli_fixture','APP_SECRET':''}}}}
    assistant.save({'config':data})
    for service in ('feishu','tencent-docs'):
        assert assistant.verify({'id':service})['status']=='needs_credentials'
    safe=vault.safe('new-session',{'mcpServers':{'remote':{'url':'https://public.example/mcp','headers':{'X-Custom-Auth':SECRET}}}},trusted=True)
    assert SECRET not in json.dumps(safe)
    assistant.save({'config':safe})
    assert manager._request_config(manager.load()['remote']['config'])['headers']['X-Custom-Auth']==SECRET
    assert 'tavily_template' not in assistant.get({})

def test_old_session_refs_cannot_be_reused_in_new_session(setup):
    _,vault,assistant,_=setup
    ref=vault.seal('old-session',SECRET)
    with pytest.raises(SensitiveConfigError):
        assistant.save({'config':{'mcpServers':{'feishu':{'command':'npx','env':{'APP_SECRET':ref}}}}})

def test_credential_mask_preserves_tool_json_schema(setup):
    _,vault,_,_=setup
    schema={'properties':{'headers':{'type':'object','additionalProperties':{'type':'string'}},'args':{'type':'array'}}}
    assert vault.safe('new-session',schema)==schema
    assert vault.safe('new-session',{'properties':{'headers':{'type':'string'}}})=={'properties':{'headers':{'type':'string'}}}

def test_five_workflow_skills_and_legacy_aliases(tmp_path):
    packages=SkillPackages(tmp_path/'skills.json',ROOT)
    assert [s['name'] for s in packages.list()]==['课程与资料','学习与待办','文件编辑','交大问卷','MCP-connect']
    selected=packages.selected(['builtin-course-navigator','builtin-material-manager','builtin-course-summarizer'])
    assert [s['id'] for s in selected]==['builtin-course-knowledge']
    packages.update('builtin-material-manager',enabled=False)
    assert not packages.get('builtin-course-navigator')['enabled']
    packages.path.write_text(json.dumps({'builtin_states':{'deadline-coach':False,'review-planner':False,'learning-diagnostics':False,'message-analyst':False}}))
    assert not packages.get('builtin-study-planning')['enabled']

def test_builtin_references_scripts_and_disable(tmp_path):
    packages=SkillPackages(tmp_path/'skills.json',ROOT)
    row=packages.get('builtin-mcp-configurator')
    assert 'references/common-services.json' in row['files']
    assert 'scripts/make_config.py' in row['files']
    result=packages.run_script(row['id'],'scripts/make_config.py',['--example','feishu'])
    assert result['exit_code']==0
    assert json.loads(result['text'])['mcpServers']['feishu']['env']['APP_SECRET']==''
    check=packages.run_script(row['id'],'scripts/check_config.py',['--json',json.dumps({'mcpServers':{'x':{'url':'https://docs.qq.com/openapi/mcp','headers':{'Authorization':SECRET}}}})])
    assert SECRET not in check['text'] and check['exit_code']==0
    assert 'APP_ID' in packages.read(row['id'],'references/common-services.md')['text']
    packages.update(row['id'],enabled=False)
    assert skill_prompt(packages)==''
    with pytest.raises(SkillPackageError):packages.run_script(row['id'],'scripts/make_config.py',['--example','feishu'])

@pytest.mark.parametrize('url',['https://docs.qq.com/open/document/mcp/','https://open.feishu.cn/document/mcp?lang=zh','https://another-mcp.example/guide'])
def test_public_docs_are_not_limited_to_tavily(url):
    assert _doc_url(url)==url

def test_public_dns_and_redirect_validation():
    from sjtu_learning_assistant.mcp_setup_docs import public_address
    with patch('socket.getaddrinfo',return_value=[(2,1,6,'',('127.0.0.1',443))]):
        with pytest.raises(MCPClientError):public_address('another-mcp.example')
    class Response:
        status=302
        def getheader(self,name,*args):return 'https://127.0.0.1/private'
    class Connection:
        def __init__(self,host,address):assert host=='public-mcp.example' and address=='8.8.8.8'
        def request(self,*args,**kwargs):pass
        def getresponse(self):return Response()
        def close(self):pass
    with patch('sjtu_learning_assistant.mcp_setup_docs.public_address',return_value='8.8.8.8'),patch('sjtu_learning_assistant.mcp_setup_docs.PinnedHTTPS',Connection):
        with pytest.raises(MCPClientError):read_doc({'url':'https://public-mcp.example/docs'})

def test_auto_skill_resources_and_generic_read_only_probe(setup):
    manager,vault,assistant,tmp=setup
    packages=SkillPackages(tmp/'skills.json',ROOT)
    ref=vault.seal('new-session',SECRET)
    calls=[]
    def request(config,method,arguments=None):
        calls.append(method)
        assert manager._request_config(config)['env']['APP_SECRET']==SECRET
        if method=='list':
            return [{'name':'read_document','inputSchema':{'type':'object','properties':{'doc_id':{'type':'string'}},'required':['doc_id']},'annotations':{'readOnlyHint':True}}]
        assert arguments=={'doc_id':'isolated-document'}
        return {'structuredContent':{'title':'合成文档'},'content':[]}
    class Model:
        model='fixture';step=0
        def chat_completion(self,messages,**kwargs):
            assert SECRET not in json.dumps((messages,kwargs))
            assert 'MCP-connect' in messages[0]['content']
            names={t['function']['name'] for t in kwargs['tools']}
            assert {'list_skill_files','read_skill_file','run_skill_script','save_mcp_config','verify_mcp_service'}<=names
            operations=[('run_skill_script',{'skill_id':'builtin-mcp-configurator','path':'scripts/make_config.py','args':['--example','feishu']}),
                        ('save_mcp_config',{'config':{'mcpServers':{'feishu':{'command':'npx','args':['-y','@larksuiteoapi/lark-mcp','mcp'],'env':{'APP_ID':'cli_fixture','APP_SECRET':ref}}}}}),
                        ('verify_mcp_service',{'id':'feishu','probe':True,'tool':'read_document','arguments':{'doc_id':'isolated-document'}})]
            if self.step>=len(operations):return {'content':'保存和最小读取验证通过。','tool_calls':[]}
            name,data=operations[self.step];self.step+=1
            return {'content':'','tool_calls':[{'id':str(self.step),'type':'function','function':{'name':name,'arguments':json.dumps(data)}}]}
    engine=create_engine('sqlite://')
    try:
        registry=ReadOnlyToolRegistry(engine,external_mcp=manager,config_vault=vault,config_scope='new-session',skill_packages=packages,sanitizer=lambda value:vault.safe('new-session',value))
        text='帮我配置飞书 MCP，应用密钥 '+ref
        with patch.object(manager,'request',side_effect=request):
            result=AgentLoop(MaskedAIClient(Model(),vault,'new-session'),registry,PresetLoader().get('general')).run([{'role':'user','content':text}],user_text=text,max_tokens=800,temperature=0)
        assert result.status=='completed' and calls==['list','read_document']
        assert len(result.tool_runs)==3 and SECRET not in json.dumps(result.tool_runs)
        assert manager.load()['feishu']['permission']=='read_only'
    finally:engine.dispose()
