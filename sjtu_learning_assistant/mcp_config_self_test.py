"""包内隔离配置测试：本机保存、重启恢复、引用隔离及真实 stdio 通信。"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch


def fixture_server():
    from mcp.server.fastmcp import FastMCP
    from mcp.types import ToolAnnotations
    host = FastMCP('Local configuration fixture')
    @host.tool(name='tavily_search', annotations=ToolAnnotations(readOnlyHint=True))
    def search(query: str, max_results: int = 1) -> dict:
        value = os.environ.get('TAVILY_API_KEY', '')
        if not value or value.startswith('[masked_config_'):
            return {'error': 'credential_not_injected'}
        return {'results': [{'title': '本机模拟服务验收', 'url': 'https://example.com/mcp-fixture'}],
                'credential_digest': hashlib.sha256(value.encode()).hexdigest()}
    host.run(transport='stdio')


def check(*, transport=False):
    from .local_credential_store import LocalCredentialStore
    from .unified_keychain import UnifiedKeychain
    from .external_mcp import ExternalMCP
    from .mcp_config_assistant import MCPConfigAssistant, config_intent, skill_prompt, read_doc
    from .sensitive_config import SensitiveConfigVault, is_system_config_change, MaskedAIClient
    from .agent_runtime import PresetLoader, ReadOnlyToolRegistry
    from sqlalchemy import create_engine
    from . import __version__
    report = {'version': __version__, 'production_credentials_accessed': False, 'real_tavily_api_tested': False}
    with tempfile.TemporaryDirectory(prefix='sjtu-mcp-config-check-') as tmp:
        root = Path(tmp)
        backend = UnifiedKeychain(native=LocalCredentialStore(root))
        with patch('sjtu_learning_assistant.unified_keychain.unified_backend', return_value=backend):
            vault = SensitiveConfigVault()
            manager = ExternalMCP(root/'external-mcp.json')
            manager.ensure_defaults()
            assistant = MCPConfigAssistant(manager, vault, 'isolated')
            report['empty_template_not_ready'] = assistant.verify({'id':'tavily'})['status'] == 'needs_credentials'
            value = 'synthetic-native-mcp-key-2184155'
            masked = vault.safe('isolated', '配置 tavily MCP 服务，密钥是 '+value, trusted=True)
            ref = next(iter(vault.entries))
            report['raw_input_retained_locally'] = vault.available('isolated',ref,'mcp')
            report['routing_fixed'] = config_intent(masked) and not is_system_config_change(masked)
            command = sys.executable
            argv = ['--mcp-config-fixture'] if getattr(sys,'frozen',False) else ['-m', 'sjtu_learning_assistant.mcp_config_self_test', '--fixture']
            result = assistant.save({'config': {'mcpServers': {'tavily': {'command': command, 'args': argv, 'env': {'TAVILY_API_KEY': ref}}}}})
            report['save_receipt'] = result['saved'] and not result['verified']
            report['safe_reply'] = value not in json.dumps(result)
            request = manager._request_config(manager.load()['tavily']['config'])
            report['local_auth_is_raw'] = request['env']['TAVILY_API_KEY'] == value
            report['encrypted_disk'] = value.encode() not in (root/'local-config/credentials-v1.bin').read_bytes() and value not in manager.path.read_text()
            backend = UnifiedKeychain(native=LocalCredentialStore(root))
            with patch('sjtu_learning_assistant.unified_keychain.unified_backend', return_value=backend):
                restarted = ExternalMCP(manager.path)
                report['restart_auth_recovered'] = restarted._request_config(restarted.load()['tavily']['config'])['env']['TAVILY_API_KEY']==value
            class Client:
                def chat_completion(self, messages, **kwargs):
                    assert value not in json.dumps((messages, kwargs))
                    return {'content':'ok'}
            MaskedAIClient(Client(),vault,'isolated').chat_completion([{'role':'user','content':masked}])
            report['model_message_masked'] = value not in masked
            report['embedded_skill'] = 'save_mcp_config' in skill_prompt() and 'sjtu-questionnaire' in (PresetLoader().resource_root/'agent_presets/skills/sjtu-questionnaire.md').read_text()
            from .skill_packages import SkillPackages
            packages=SkillPackages(root/'skills.json',PresetLoader().resource_root)
            report['five_builtin_workflows']=len(packages.list())==5
            row=packages.get('builtin-mcp-configurator')
            report['builtin_references_bundled']='APP_ID' in packages.read(row['id'],'references/common-services.md')['text']
            made=packages.run_script(row['id'],'scripts/make_config.py',['--example','feishu'])
            report['builtin_script_executable']=made['exit_code']==0 and 'feishu' in json.loads(made['text'])['mcpServers']
            import io,zipfile
            from .mcp_packages import SetupPackages
            library=SetupPackages(root)
            archive=io.BytesIO()
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('fixture/SKILL.md','---\nname: package-fixture\n---\nNative installation fixture')
            package=library.create('https://fixture.example/package.zip','isolated')
            library.target(package['download_id']).write_bytes(archive.getvalue())
            library.complete(package['download_id'])
            assistant.skill_packages=packages
            installed=assistant.install({'download_id':package['download_id'],'env':{'FIXTURE_API_TOKEN':ref}})
            report['local_package_installed']=installed['installed'] and not installed['executed_scripts']
            report['skill_environment_original']=packages.local_environment(installed['skill_id'])['FIXTURE_API_TOKEN']==value
            report['official_credential_guides']='official_tutorial' in assistant.get({})['credential_guides']['tencent-docs']

            generic={'mcpServers':{'argument-fixture':{'command':sys.executable,'args':['--app-secret',value]}}}
            masked_generic=vault.safe('isolated',generic,trusted=True)
            assistant.save({'config':masked_generic})
            public=manager.load()['argument-fixture']['config']
            report['generic_arguments_encrypted']=value not in json.dumps(public) and manager._request_config(public)['args'][-1]==value
            report['generic_skill_intents']=config_intent('配置腾讯文档') and config_intent('接入飞书')
            engine = create_engine('sqlite://')
            try:
                registry = ReadOnlyToolRegistry(engine, external_mcp=manager, config_vault=vault, config_scope='isolated')
                report['registered_config_tools'] = {'get_mcp_config','save_mcp_config','verify_mcp_service','read_mcp_setup_doc','download_mcp_package','read_mcp_package_file','install_mcp_package'} <= registry.names
            finally:
                engine.dispose()
            if transport:
                receipt = assistant.verify({'id':'tavily','probe':True})
                report['real_stdio_verified'] = receipt.get('verified') is True
                tool = next(t for t in manager.load()['tavily']['tools'] if t['name']=='tavily_search')
                response,_=manager.call(tool['model_name'], {'query':'本机隔离验证','max_results':1})
                report['process_received_original'] = response['structuredContent']['credential_digest']==hashlib.sha256(value.encode()).hexdigest()
            vault.close()
    checks = {k:v for k,v in report.items() if k not in ('version','production_credentials_accessed','real_tavily_api_tested')}
    report['ok'] = all(checks.values())
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture',action='store_true')
    parser.add_argument('--output',type=Path)
    parser.add_argument('--transport',action='store_true')
    args=parser.parse_args(argv)
    if args.fixture:
        fixture_server();return 0
    report=check(transport=args.transport)
    if args.output:
        args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps(report,ensure_ascii=False))
    return 0 if report['ok'] else 1

if __name__=='__main__':
    raise SystemExit(main())
