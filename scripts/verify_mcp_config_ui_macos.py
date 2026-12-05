"""真实组件在本机 WKWebView 中验证预填、返回对话与本地密钥引用；合成配置。"""
from pathlib import Path
import argparse
import json
import sys
import threading
import time
import traceback
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import webview
from sjtu_learning_assistant.sensitive_config import SensitiveConfigVault

class API:
    def __init__(self):
        self.vault=SensitiveConfigVault();self.actions=[]
        self.session=dict(id='mcp-ui-isolated',title='本地验收',model='auto',thinking_depth='standard',preset_id='general',messages=[],traces=[],created_at='2026-12-05T04:00:00Z',updated_at='2026-12-05T04:00:00Z')
    def invoke(self,action,payload=None):
        self.actions.append(action)
        payload=payload or {}
        data={}
        if action=='ai_presets':data={'default_preset_id':'general','items':[dict(id='general',name='综合助手',description='隔离验收',allowed_tools=['get_mcp_config','save_mcp_config'],is_default=True)],'skills':[]}
        elif action=='ai_workspace_status':data={'configured':False,'available':False,'name':None,'path':None,'reason':None}
        elif action=='ai_chat_sessions':data={'items':[self.session]}
        elif action=='ai_chat_new':data=dict(self.session,id='mcp-ui-new-session')
        elif action=='ai_chat_session':data=self.session
        elif action=='settings_status':data=dict(ai_chat_send_shortcut='enter',ai_reply_language='zh',ai_attachment_context_budget='balanced',ai_auto_open_activity=False,ai_code_line_numbers=False)
        elif action=='ai_mcp_list':data={'items':[]}
        elif action=='ai_config_input_mask':data={'text':self.vault.safe(payload['session_id'],payload['content'],trusted=True)}
        return {'ok':True,'data':data}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('html',type=Path);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--width',type=int,default=1100);args=parser.parse_args()
    api=API();window=webview.create_window('MCP 本机界面隔离验收',args.html.resolve().as_uri(),width=args.width,height=820,js_api=api)
    report={'ok':False,'native':'WKWebView','production_credentials_accessed':False,'width':args.width}
    def ev(code):return window.evaluate_js(code)
    def wait(code):
        end=time.monotonic()+20
        while not ev(code):
            if time.monotonic()>end:raise RuntimeError('UI wait timeout')
            threading.Event().wait(.1)
    def check():
        try:
            wait("Boolean(document.querySelector('.ai-composer-input')) && !document.body.textContent.includes('正在准备本地')")
            wait("localStorage.getItem('ai-chat-last-active')==='mcp-ui-isolated'")
            # Preserve existing draft when switching from the MCP panel.
            ev("(() => {const e=document.querySelector('.ai-composer-input');Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(e,'保留我的补充要求');e.dispatchEvent(new Event('input',{bubbles:true}))})()")
            ev("[...document.querySelectorAll('button')].find(e=>e.textContent.trim()==='MCP 服务').click()")
            wait("Boolean(document.querySelector('.extension-toolbar button'))")
            ev("document.querySelector('.extension-toolbar button').click()")
            wait("Boolean(document.querySelector('[aria-label=\"MCP JSON 配置\"]'))")
            report['no_template_buttons']=ev("![...document.querySelector('.mcp-add-dialog').querySelectorAll('button')].some(e=>e.textContent.includes('模板'))")
            report['manual_import_collapsed']=ev("!document.querySelector('.mcp-manual-import').open && document.querySelector('[aria-label=\"MCP JSON 配置\"]').value===''")
            report['layout']=ev("(() => {const m=document.querySelector('.mcp-add-dialog'),b=document.querySelector('.mcp-assistant-entry'),s=b.querySelector('svg');return {dialog:m.getBoundingClientRect().toJSON(),button:b.getBoundingClientRect().toJSON(),icon:s.getBoundingClientRect().toJSON(),display:getComputedStyle(b).display,padding:getComputedStyle(m.querySelector('.extension-modal-body')).padding}})()")
            report['compact_dialog']=ev("(() => {const m=document.querySelector('.mcp-add-dialog').getBoundingClientRect(),b=document.querySelector('.mcp-assistant-entry').getBoundingClientRect(),svg=document.querySelector('.mcp-assistant-entry>svg').getBoundingClientRect();return m.width<=542&&m.height<=300&&b.left>=m.left+16&&svg.height===22&&Math.abs((svg.top+svg.bottom)/2-(b.top+b.bottom)/2)<2})()")
            ev("document.querySelector('.mcp-manual-import summary').click()")
            wait("document.querySelector('.mcp-manual-import').open")
            report['manual_form_inside_dialog']=ev("(() => {const m=document.querySelector('.mcp-add-dialog').getBoundingClientRect();return [...document.querySelector('.mcp-add-dialog').querySelectorAll('textarea,.extension-import-actions button')].every(e=>{const r=e.getBoundingClientRect();return r.left>=m.left&&r.right<=m.right&&r.top>=m.top&&r.bottom<=m.bottom})})()")
            synthetic='synthetic-local-ui-credential-1188'
            data=json.dumps({'mcpServers':{'tavily':{'command':'npx','args':['-y','tavily-mcp'],'env':{'TAVILY_API_KEY':synthetic}}}})
            ev("(() => {const e=document.querySelector('[aria-label=\"MCP JSON 配置\"]');Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(e,"+json.dumps(data)+");e.dispatchEvent(new Event('input',{bubbles:true}))})()")
            ev("document.querySelector('[aria-label=\"AI 辅助配置\"]').click()")
            wait("!document.querySelector('.ui2-config-page') && Boolean(document.querySelector('.ai-composer-input')) && document.querySelector('.ai-composer-input').value.includes('MCP-connect')")
            draft=ev("document.querySelector('.ai-composer-input').value")
            report['new_configuration_session']=ev("localStorage.getItem('ai-chat-last-active')==='mcp-ui-new-session'")
            report['old_draft_preserved']=ev("window.__composerDrafts.get('mcp-ui-isolated')?.draft==='保留我的补充要求'")
            report['old_draft_not_in_new_composer']='保留我的补充要求' not in draft
            report['prefilled']=draft.endswith('补充信息：') and 'get_mcp_config' not in draft
            report['raw_secret_not_in_composer']=synthetic not in draft and '[masked_config_' in draft
            report['local_secret_retained']=any(api.vault._open(row)==synthetic for row in api.vault.entries.values())
            report['no_auto_send']=not any(action in ('ai_chat_stream_start','ai_chat_send') for action in api.actions)
            report['overflow_free']=ev('document.documentElement.scrollWidth<=innerWidth+1')
            report['js_errors_empty']=ev('window.__mcpErrors.length===0')
            report['ok']=all(v for k,v in report.items() if k not in ('ok','native','width','production_credentials_accessed','layout'))
        except Exception:
            report.update(error='native_mcp_ui_check_failed',traceback=traceback.format_exc())
        finally:window.destroy()
    webview.start(check,gui='cocoa',private_mode=True)
    api.vault.close();args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps(report,ensure_ascii=False));return 0 if report['ok'] else 1
if __name__=='__main__':raise SystemExit(main())
