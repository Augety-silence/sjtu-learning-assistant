"""冻结包内执行的隔离配置保护验收；不访问账号、网络或钥匙串。"""
import argparse
import json
import tempfile
from pathlib import Path

from .local_settings import LocalSettings
from .sensitive_config import SensitiveConfigVault, SensitiveConfigError, MaskedAIClient
from .system_config_changes import SystemConfigChanges


def main(argv=None):
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);args=parser.parse_args(argv)
    report={'ok':False}
    try:
        synthetic_value='synthetic-frozen-test-value'
        vault=SensitiveConfigVault()
        ref=vault.seal('synthetic-session',synthetic_value)
        report['encrypted_roundtrip']=vault.resolve('synthetic-session',ref,'ai')==synthetic_value and synthetic_value.encode() not in vault.entries[ref]['sealed']
        try:vault.resolve('other-session',ref,'ai')
        except SensitiveConfigError:report['scope_isolation']=True
        calls=[]
        class Client:
            def chat_completion(self,messages,**kwargs):
                report['masked_provider_body']=synthetic_value not in json.dumps(messages)
                return {'content':'隔离测试'}
        MaskedAIClient(Client(),vault,'synthetic-session').chat_completion([{'role':'user','content':'API Key: '+synthetic_value}])
        with tempfile.TemporaryDirectory(prefix='sjtu-config-test-') as temporary:
            school=SystemConfigChanges(temporary,vault,lambda:LocalSettings(asr_provider='sjtu'),lambda *args:None)
            speech=next(item for item in school.guide()['items'] if item['target']=='asr')
            report['active_speech_source']=speech['active_service']['provider']=='sjtu' and speech['active_service']['endpoint'].startswith('https://translate.sjtu.edu.cn/') and 'asr_endpoint' not in speech['values']
            report['independent_classroom_asr']=speech['classroom_recording_service']['endpoint']==LocalSettings().asr_endpoint
            report['preference_capabilities']=all(target in {item['target'] for item in school.guide()['items']} for target in ('appearance','sync','browser'))
            changes=SystemConfigChanges(temporary,vault,LocalSettings,lambda *args:calls.append(args))
            row=changes.propose('synthetic-session',dict(target='ai',changes={},credential_ref=ref))
            report['no_write_before_confirm']=not calls
            report['no_plaintext_on_disk']=synthetic_value not in ''.join(path.read_text() for path in Path(temporary).iterdir())
            report['confirmed_injection']=changes.act(row['proposal_id'],'synthetic-session','apply')['status']=='applied' and calls[0][2]==synthetic_value
            changes.act(row['proposal_id'],'synthetic-session','apply')
            report['idempotent_apply']=len(calls)==1
        vault.close()
        report['ok']=all(report[key] for key in report if key!='ok')
    except Exception:
        report['error']='isolated_config_verification_failed'
    if args.output.is_symlink():return 2
    args.output.write_text(json.dumps(report,ensure_ascii=False),encoding='utf-8')
    return 0 if report['ok'] else 1
