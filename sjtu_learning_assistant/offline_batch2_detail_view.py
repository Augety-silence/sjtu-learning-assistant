"""Batch 2 only: observe real WK rendering for verified SQL evidence and independent material states.
No page injection or DOM event dispatch. The operator opens the production sync menu/details.
"""
from __future__ import annotations
import os,sys,time
from pathlib import Path
from .offline_batch_acceptance import check,make,load,save

VIEW = r'''(() => { const d=document.querySelector('[aria-label="本次续写的范围和用量"]');
const list=document.querySelector('[aria-label="资料双状态明细"]');
const detail=list?.closest('details');
if(!window.__batch2Input){window.__batch2Input={sync:0,details:0,untrusted:0};
 document.addEventListener('click',e=>{const b=e.target.closest?.('button,summary');if(!b)return;
 const n=b.getAttribute('aria-label')==='同步模块'?'sync':(b.tagName==='SUMMARY' && b.textContent.includes('逐项查看原件与 MD 状态')?'details':null);
 if(n){if(e.isTrusted)window.__batch2Input[n]++;else window.__batch2Input.untrusted++;}},true);}
const visible=e=>{
 if(!e||e.getClientRects().length===0)return false;
 const st=getComputedStyle(e);
 if(st.visibility==='hidden'||!(parseFloat(st.opacity||'1')>0))return false;
 const r=e.getBoundingClientRect();
 if(!(r.width>0&&r.height>0))return false;
 if(r.bottom<=0||r.top>=window.innerHeight||r.right<=0||r.left>=window.innerWidth)return false;
 for(let p=e.parentElement;p&&p!==document.documentElement;p=p.parentElement){
  const ps=getComputedStyle(p);
  if(ps.visibility==='hidden'||!(parseFloat(ps.opacity||'1')>0))return false;
  const oy=ps.overflowY||ps.overflow;
  if(oy==='auto'||oy==='scroll'){
   const pr=p.getBoundingClientRect();
   if(r.top<pr.top-1||r.bottom>pr.bottom+1||r.bottom<=pr.top||r.top>=pr.bottom)return false;
  }
  const ox=ps.overflowX||ps.overflow;
  if(ox==='auto'||ox==='scroll'){
   const pr=p.getBoundingClientRect();
   if(r.left<pr.left-1||r.right>pr.right+1||r.right<=pr.left||r.left>=pr.right)return false;
  }
 }
 return true;
};
const items=list?[...list.children].filter(n=>n.tagName==='LI'):[];
return {scope:visible(d)?d.innerText:'',materials:list&&detail?.open&&visible(list)&&items.length>0&&items.every(visible)?items.map(n=>n.innerText):[],
 syncAvailable:!!document.querySelector('button[aria-label="同步模块"]'),visibility:document.visibilityState,progress:document.querySelector('#markdown-sync-progress')?.innerText?.slice(0,180)||'',route:location.hash,input:{...window.__batch2Input}}; })()'''

class DetailWindow:
    def __init__(self,root,webview,index,fingerprint):
        DesktopBridge = getattr(sys.modules.get('__main__'), 'DesktopBridge', None)
        if DesktopBridge is None:
            from desktop_app import DesktopBridge
        from .frontend_self_test import RejectBridge
        self.root=root;self.proof=None;self.tools=0
        class Offline:
            def chat_completion(self,*a,**kw):raise RuntimeError('display phase must not request model')
            def close(self):pass
        self.service=make(root/'display',Offline()); self.target=load(root/'display-evidence-id.json'); session=self.target['session'];self.queue=load(root/'display-queue-snapshot.json'); real=DesktopBridge(self.service); shell=RejectBridge('offline'); self.progress_reads=0
        outer=self
        class Gate:
            def invoke(self, action,payload=None):
                if action=='ai_chat_sessions' or (action=='ai_chat_session' and payload=={'session_id':session}):return real.invoke(action,payload)
                if action=='ai_presets':return dict(ok=True,data={'items':[dict(id='general',name='学习 Agent',description='离线验证',allowed_tools=[])],'default_preset_id':'general','skills':[]})
                if action=='ai_workspace_status':return dict(ok=True,data={'ready':False})
                if action in ('settings','settings_status'):return dict(ok=True,data=dict(ai_key_saved=True,ai_enabled=True,theme_mode='system',ai_chat_send_shortcut='enter',first_run_completed=True))
                if action=='markdown_sync_progress':
                    outer.progress_reads+=1
                    empty=dict(total=0,completed=0,pending=0,failed=0,ai_completed=0,ai_failed=0,issues=[],truncated=False)
                    return dict(ok=True,data=dict(courses=empty,transcripts=empty,automatic=False,ai_ready=False,ai_model='',current={'status':'idle'},current_term_md=outer.queue,updated_at=None))
                return shell.invoke(action,payload)
        self.window=webview.create_window('SJTU · 离线验收 DETAILS',index.as_uri()+'?build='+fingerprint+'#/ai-chat',js_api=Gate(),width=1280,height=900,min_size=(900,650))

    def observe(self):
        try:return self.window.evaluate_js(VIEW) or {}
        except Exception:return {}

    def ready(self):
        data=self.observe();t=''.join(data.get('scope','').split())
        passed=(data.get('visibility')=='visible' and data.get('route')=='#/ai-chat'
                and all(x in t for x in ('已经重新验证的只读中间证据','已用90/上限1700','未回执预留500','可用余额1110','已上报10','输入估算未知')))
        if passed and self.proof is None:
            self.proof={'route':data['route'],'text':data['scope']};save(self.root/'detail-chat-observed.json',self.proof)
        return self.proof is not None

    def finalize(self):
        end=time.monotonic()+1200; last_diag=None; serial=0
        while time.monotonic()<end:
            data=self.observe(); rows=data.get('materials') or [];clicks=data.get('input') or {}; plain=[''.join(v.split()) for v in rows]
            diag=(data.get('route'),data.get('visibility'),bool(self.progress_reads),data.get('progress'),tuple(plain),str(clicks))
            if diag!=last_diag and serial<80:
                save(self.root/f'detail-view-{serial:02}.json',dict(route=diag[0],visibility=diag[1],progress_reads=self.progress_reads,progress=diag[3],rows=rows,clicks=clicks));serial+=1;last_diag=diag
            if self.proof is not None and len(rows)==2 and any('bad.txt' in r and '原件：本地已保留；MD：转换失败' in r and '内容不可读取' in r and '转换器更新' in r for r in plain) and any('healthy.txt' in r and '原件：本地已保留；MD：可阅读' in r for r in plain) and self.progress_reads and clicks.get('sync',0)>0 and clicks.get('details',0)>0 and clicks.get('untrusted')==0:
                return dict(verified=True, renderer='wkwebview',chat_route=self.proof['route'],materials_route=data['route'],usage_and_mode_visible=self.proof['text'],progress_bridge_calls=self.progress_reads,material_rows_visible=rows, trusted_open_sync=clicks['sync'], trusted_expand_details=clicks['details'],untrusted_clicks=0,
                     data_origin='Production chat session GET from isolated SQLite; current_term_md is the actual first scan DTO captured by packaged queue fixture, served inside an otherwise synthetic progress envelope.')
            time.sleep(.14)
        raise RuntimeError('DETAILS did not show actual read-only mode, ledger and expanded queue rows or missed native input')

    def close(self):
        try:self.window.destroy()
        except Exception:pass
        self.service.close();self.service.engine.dispose()
