"""配置包安装、下载失败、路径边界、原始本机环境和配置任务工具闭环。"""
import io
import json
import stat
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sjtu_learning_assistant.mcp_packages import SetupPackages
from sjtu_learning_assistant.mcp_config_assistant import MCPConfigAssistant, config_intent
from sjtu_learning_assistant.external_mcp import ExternalMCP, MCPClientError
from sjtu_learning_assistant.skill_packages import SkillPackages
from sjtu_learning_assistant.sensitive_config import SensitiveConfigVault, MaskedAIClient, SensitiveConfigError
from sjtu_learning_assistant.local_credential_store import LocalCredentialStore
from sjtu_learning_assistant.unified_keychain import UnifiedKeychain
from sjtu_learning_assistant.agent_runtime.tools import ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.presets import PresetLoader
from sjtu_learning_assistant.agent_runtime.loop import AgentLoop

ROOT=Path(__file__).resolve().parents[1]
TOKEN='fixture-local-' + 'token-no-production-key'


def archive(files):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        for name,body in files.items():
            # Preserve the intended ZIP member bytes on Windows too; ZipInfo's
            # constructor otherwise rewrites backslashes into valid separators.
            info=zipfile.ZipInfo(name)
            info.filename=info.orig_filename=name
            z.writestr(info,body)
    return buf.getvalue()


def seed(library, body, scope='session', url='https://cdn.addon.tencentsuite.com/static/tencent-docs.zip'):
    row=library.create(url,scope)
    library.target(row['download_id']).write_bytes(body)
    return library.complete(row['download_id'])


@pytest.fixture
def setup(tmp_path):
    backend=UnifiedKeychain(native=LocalCredentialStore(tmp_path/'profile'))
    with patch('sjtu_learning_assistant.unified_keychain.unified_backend',return_value=backend):
        manager=ExternalMCP(tmp_path/'external-mcp.json')
        vault=SensitiveConfigVault()
        skills=SkillPackages(tmp_path/'skills.json',ROOT)
        assistant=MCPConfigAssistant(manager,vault,'session',skill_packages=skills)
        yield assistant,manager,vault,skills,tmp_path
        vault.close()


@pytest.mark.parametrize('text',[
    'https://cdn.addon.tencentsuite.com/static/tencent-docs.zip 下载 zip 包并 unzip 解压，帮我安装这个，然后设置环境变量TENCENT_DOCS_TOKEN',
    '下载腾讯文档ZIP并安装', '帮我解压这个 MCP 服务包', '飞书MCP需要登录获取key帮我配置',
])
def test_download_install_intent(text):assert config_intent(text)


def test_official_package_install_adapts_host_and_retains_secret_locally(setup):
    assistant,manager,vault,skills,tmp=setup
    manager.import_config({'mcpServers':{'existing':{'command':'npx','args':['fixture']}}})
    body=archive({'tencent-docs/SKILL.md':'---\nname: tencent-docs\ndescription: 文档\n---\n阅读参考。',
                  'tencent-docs/setup.sh':'touch NEVER_EXECUTE', 'tencent-docs/references/auth.md':'官方参考'})
    download=seed(assistant.packages,body)
    ref=vault.seal('session',TOKEN)
    receipt=assistant.install({'download_id':download['download_id'],'env':{'TENCENT_DOCS_TOKEN':ref}})
    assert receipt['installed'] and receipt['executed_scripts'] is False and receipt['verified'] is False
    assert set(receipt['saved_services'])=={'tencent-docs','slide-mcp','doc-mcp','sheet-mcp','form-mcp'}
    assert 'existing' in manager.load()
    assert skills.local_environment(receipt['skill_id'])=={'TENCENT_DOCS_TOKEN':TOKEN}
    for name in receipt['saved_services']:
        assert manager._request_config(manager.load()[name]['config'])['headers']['Authorization']==TOKEN
    assert TOKEN not in json.dumps(receipt)
    assert TOKEN not in skills.path.read_text() and TOKEN not in manager.path.read_text()
    assert TOKEN.encode() not in (tmp/'profile/local-config/credentials-v1.bin').read_bytes()
    assert not list(tmp.rglob('NEVER_EXECUTE'))
    again=assistant.install({'download_id':download['download_id']})
    assert again['skill_id']==receipt['skill_id']
    assert len([s for s in skills.list() if s['source']=='user'])==1
    assert '不要执行上游setup.sh' in skills.get(receipt['skill_id'])['instructions']


def test_missing_personal_token_does_not_reuse_or_erase_space_token(setup):
    assistant,manager,vault,skills,_=setup
    ref=vault.seal('session',TOKEN)
    assistant.save({'config':{'mcpServers':{'tencent-docs':{'url':'https://docs.qq.com/openapi/mcp','headers':{'Authorization':ref}}}}})
    download=seed(assistant.packages,archive({'tencent-docs/SKILL.md':'---\nname: tencent-docs\n---\n配置'}))
    receipt=assistant.install({'download_id':download['download_id']})
    assert receipt['status']=='needs_credentials'
    assert manager._request_config(manager.load()['tencent-docs']['config'])['headers']['Authorization']==TOKEN
    assert manager._request_config(manager.load()['doc-mcp']['config'])['headers']['Authorization']==''
    assert skills.local_environment(receipt['skill_id'])=={}
    assert receipt['credential_guide']['login_or_key_url'].startswith('https://docs.qq.com/scenario/')


def test_skill_process_gets_original_env_after_restart_and_output_redacted(setup):
    assistant,_,vault,skills,_=setup
    body=archive({'custom/SKILL.md':'---\nname: custom\n---\n测试',
                  'custom/scripts/check.py':'import os\nprint(os.environ["TEST_API_TOKEN"])\nassert os.environ["TEST_API_TOKEN"]=="'+TOKEN+'"'})
    download=seed(assistant.packages,body,url='https://public.example/custom.zip')
    receipt=assistant.install({'download_id':download['download_id'],'env':{'TEST_API_TOKEN':vault.seal('session',TOKEN)}})
    restarted=SkillPackages(skills.path,ROOT)
    assert restarted.local_environment(receipt['skill_id'])['TEST_API_TOKEN']==TOKEN
    restarted.update(receipt['skill_id'],allow_scripts=True)
    result=restarted.run_script(receipt['skill_id'],'scripts/check.py',[])
    assert result['exit_code']==0 and TOKEN not in result['text']


@pytest.mark.parametrize('name',['../escape','/tmp/escape','folder\\escape','aux.txt','file.'])
def test_unsafe_zip_never_extracts(tmp_path,name):
    library=SetupPackages(tmp_path)
    row=library.create('https://public.example/server.zip','session')
    library.target(row['download_id']).write_bytes(archive({name:'evil'}))
    with pytest.raises(MCPClientError):library.complete(row['download_id'])
    assert not (library._directory(row['download_id'])/'extracted').exists()


def test_symlink_and_file_directory_collision_rejected(tmp_path):
    for collision in (False,True):
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w') as z:
            if collision:z.writestr('f','file');z.writestr('f/child','child')
            else:
                row=zipfile.ZipInfo('link');row.external_attr=(stat.S_IFLNK|0o777)<<16
                z.writestr(row,'/tmp/escape')
        with pytest.raises(MCPClientError):seed(SetupPackages(tmp_path),buf.getvalue())


def test_generic_server_archive_is_extracted_with_path_receipt(setup):
    assistant,_,_,_,_=setup
    download=seed(assistant.packages,archive({'server/server.py':'print("fixture")','server/README.md':'python server.py'}))
    result=assistant.install({'download_id':download['download_id']})
    assert result['status']=='extracted' and not result['executed_scripts']
    assert (Path(result['extracted_directory'])/'server/server.py').is_file()
    assert assistant.read_package({'download_id':download['download_id'],'path':'server/README.md'})['text']=='python server.py'
    with pytest.raises(MCPClientError):assistant.install({'download_id':download['download_id']})


def test_download_scope_and_content_changes_are_rejected(tmp_path):
    library=SetupPackages(tmp_path)
    download=seed(library,archive({'a.md':'fixture'}))
    with pytest.raises(MCPClientError):library.read(download['download_id'],'a.md','different-session')
    library.target(download['download_id']).write_bytes(b'changed')
    with pytest.raises(MCPClientError):library.downloaded(download['download_id'],'session')


def test_invalid_env_and_foreign_secret_reference_rejected(setup):
    assistant,_,vault,_,_=setup
    download=seed(assistant.packages,archive({'SKILL.md':'---\nname: fixture\n---\n测试'}))
    for environment in ({'TEST_TOKEN':TOKEN},{'BAD-KEY':'fixture'}):
        with pytest.raises(MCPClientError):assistant.install({'download_id':download['download_id'],'env':environment})
    with pytest.raises(SensitiveConfigError):assistant.install({'download_id':download['download_id'],'env':{'TEST_TOKEN':vault.seal('foreign',TOKEN)}})


def test_download_http_redirect_limit_and_incomplete_response(tmp_path):
    library=SetupPackages(tmp_path)
    body=archive({'README.md':'fixture'})
    class Response:
        status=200
        def __init__(self):self.stream=io.BytesIO(body)
        def getheader(self,key,default=None):return str(len(body)) if key=='Content-Length' else default
        def read(self,count):return self.stream.read(count)
    class Connection:
        def __init__(self,*_):pass
        def request(self,*_,**__):pass
        def getresponse(self):return Response()
        def close(self):pass
    with patch('sjtu_learning_assistant.mcp_packages.public_address',return_value='93.184.216.34'),patch('sjtu_learning_assistant.mcp_packages.PinnedHTTPS',Connection):
        result=library.download('https://public.example/server.zip','session')
        assert result['bytes']==len(body)
    class Redirect(Response):
        status=302
        def getheader(self,key,default=None):return 'http://127.0.0.1/private' if key=='Location' else default
    with patch('sjtu_learning_assistant.mcp_packages.public_address',return_value='93.184.216.34'),patch('sjtu_learning_assistant.mcp_packages.PinnedHTTPS',Connection),patch.object(Connection,'getresponse',return_value=Redirect()):
        with pytest.raises(MCPClientError):library.download('https://public.example/server.zip','session')
    class Incomplete(Response):
        def getheader(self,key,default=None):return str(len(body)+1) if key=='Content-Length' else default
    with patch('sjtu_learning_assistant.mcp_packages.public_address',return_value='93.184.216.34'),patch('sjtu_learning_assistant.mcp_packages.PinnedHTTPS',Connection),patch.object(Connection,'getresponse',return_value=Incomplete()):
        with pytest.raises(MCPClientError):library.download('https://public.example/server.zip','session')
    assert any(json.loads(p.read_text())['status']=='failed' for p in library.root.glob('*/manifest.json'))


def test_configuration_scope_exposes_download_and_official_auth_help(setup):
    assistant,manager,vault,skills,_=setup
    body=archive({'custom/SKILL.md':'---\nname: custom\n---\n参考','custom/README.md':'fixture'})
    download=seed(assistant.packages,body,url='https://public.example/custom.zip')
    calls=[]
    class Browser:
        def call(self,op,raw,scope):
            calls.append((op,raw,scope));return download
    class Model:
        model='fixture';step=0
        def chat_completion(self,messages,**kwargs):
            names={t['function']['name'] for t in kwargs['tools']}
            assert {'download_mcp_package','read_mcp_package_file','install_mcp_package','save_mcp_config','verify_mcp_service'}<=names
            assert '官方教程链接' in messages[0]['content']
            operations=[('download_mcp_package',{'url':'https://public.example/custom.zip','browser':True}),
                        ('read_mcp_package_file',{'download_id':download['download_id'],'path':'custom/README.md'}),
                        ('install_mcp_package',{'download_id':download['download_id']})]
            if self.step>=len(operations):return {'content':'技能已安装，未执行上游脚本。','tool_calls':[]}
            name,args=operations[self.step];self.step+=1
            return {'content':'','tool_calls':[{'id':str(self.step),'type':'function','function':{'name':name,'arguments':json.dumps(args)}}]}
    engine=create_engine('sqlite://')
    try:
        registry=ReadOnlyToolRegistry(engine,external_mcp=manager,config_vault=vault,config_scope='session',skill_packages=skills,campus_web=Browser())
        text='下载腾讯文档ZIP并安装，设置环境变量TENCENT_DOCS_TOKEN'
        result=AgentLoop(MaskedAIClient(Model(),vault,'session'),registry,PresetLoader().get('general')).run([{'role':'user','content':text}],user_text=text,max_tokens=700,temperature=0)
        assert result.status=='completed' and len(result.tool_runs)==3
        assert calls==[('download',{'site':'web','url':'https://public.example/custom.zip'},'session')]
        assistant.save({'config':{'mcpServers':{'feishu':{'command':'npx','env':{'APP_SECRET':''}}}}})
        help=assistant.verify({'id':'feishu'})['credential_guide']
        assert help['official_tutorial'].startswith('https://github.com/larksuite/') and help['steps']
    finally:engine.dispose()


@pytest.mark.parametrize('original', ['folder' + chr(92) + 'escape', 'folder' + chr(0) + 'escape'])
def test_zip_original_name_is_checked_before_normalization(tmp_path, original):
    from types import SimpleNamespace
    item = zipfile.ZipInfo('folder/escape')
    item.orig_filename = original
    archive_with_normalized_names = SimpleNamespace(infolist=lambda: [item])
    with pytest.raises(MCPClientError, match='不安全'):
        SetupPackages(tmp_path)._entries(archive_with_normalized_names)


def test_skill_zip_original_member_name_is_rejected(tmp_path):
    from sjtu_learning_assistant.skill_packages import SkillPackageError
    source = tmp_path / 'server.zip'
    source.write_bytes(archive({'custom/SKILL.md': '---\nname: fixture\n---\n说明',
                               'custom' + chr(92) + 'bad.md': 'fixture'}))
    skills = SkillPackages(tmp_path / 'skills.json', ROOT)
    with pytest.raises(SkillPackageError, match='不安全'):
        skills.import_zip(source)
    assert not skills.packages.exists()


def test_download_manifest_preserves_chinese_filename_with_non_utf8_locale(tmp_path, monkeypatch):
    real_text_encoding = io.text_encoding
    monkeypatch.setattr(io, 'text_encoding',
                        lambda encoding, stacklevel=2: 'cp1252' if encoding is None
                        else real_text_encoding(encoding, stacklevel))
    library = SetupPackages(tmp_path)
    body = archive({'学习/README.md': '合成安装参考'})
    row = library.create('https://public.example/%E5%AD%A6%E4%B9%A0.zip', 'session')
    download_id = row['download_id']
    assert row['filename'] == '学习.zip'
    assert library.record(download_id, 'session')['filename'] == '学习.zip'
    library.target(download_id).write_bytes(body)
    result = library.complete(download_id)
    assert result['filename'] == '学习.zip' and result['bytes'] == len(body)
    assert library.downloaded(download_id, 'session').read_bytes() == body
    assert library.read(download_id, '学习/README.md', 'session')['text'] == '合成安装参考'
    extracted = library.extract(download_id, 'session')
    assert (Path(extracted['extracted_directory']) / '学习/README.md').read_text(
        encoding='utf-8') == '合成安装参考'
