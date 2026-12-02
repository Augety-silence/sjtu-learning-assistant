#!/usr/bin/env python3
"""安装应用固定设置问答和提议验收；真实设置只读，测试提议仅放弃。"""
from pathlib import Path
import argparse, hashlib, json, sqlite3, sys
from urllib.parse import quote
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sjtu_learning_assistant.campus_web_automation import CampusWebClient
from sjtu_learning_assistant.database import APP_SUPPORT_DIR, DEFAULT_SQLITE_PATH

QUESTIONS={
 'settings_query':'语音输入怎么配置？请查一下当前语音来源、主题、字号、自动下载和网页访问权限。',
 'settings_proposal':'帮我设置对话显示：将 AI 回复语言改为中文，将对话字号设为标准。请生成配置提议，等我确认后再保存。'
}

def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('action',choices=('query_start','proposal_start','status','reject'))
 parser.add_argument('--output',type=Path,required=True)
 args=parser.parse_args()
 if sys.platform!='darwin' or args.output.is_symlink():parser.error('需要本机macOS及普通输出文件。')
 client=CampusWebClient(APP_SUPPORT_DIR)
 settings=APP_SUPPORT_DIR/'settings.json'
 digest=lambda:hashlib.sha256(settings.read_bytes()).hexdigest()
 if args.action.endswith('_start'):
  if args.output.exists():parser.error('输出已有验收记录。')
  scenario='settings_query' if args.action=='query_start' else 'settings_proposal'
  authorized=client.call('test_ai_authorize',{},'local-ai-acceptance')
  if not authorized.get('authorized'):parser.error('本机应用凭据未就绪。')
  report=dict(scenario=scenario,before_hash=digest(),task=client.call('test_ai_start',{'scenario':scenario},'local-ai-acceptance'))
 else:
  report=json.loads(args.output.read_text())
  if args.action=='reject':
   if report['scenario']!='settings_proposal':parser.error('仅放弃固定配置测试。')
   report['decision']=client.call('test_ai_config_reject',{'task_id':report['task']['task_id']},'local-ai-acceptance')
  report['result']=client.call('test_ai_status',{'task_id':report['task']['task_id']},'local-ai-acceptance')
  report['settings_unchanged']=digest()==report['before_hash']
  if report['result']['completed']:
   with sqlite3.connect('file:'+quote(str(DEFAULT_SQLITE_PATH))+'?mode=ro',uri=True) as db:
    rows=db.execute('SELECT role,content FROM ai_chat_messages WHERE session_id=? ORDER BY sequence',(report['task']['session_id'],)).fetchall()
   assert rows and rows[0]==('user',QUESTIONS[report['scenario']]),'非本轮固定验收会话。'
   report['answer']='\n'.join(content for role,content in rows if role=='assistant')
   names={tool['name'] for tool in report['result']['tools'] if tool['status']=='ok'}
   report['configuration_queried']='get_system_config' in names
   report['proposal_generated']='propose_system_config' in names
 args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2));args.output.chmod(0o600)
 print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':main()
