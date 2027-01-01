"""Read-only DOM observer for a real packaged WKWebView, not a DOM click driver.
The operator presses the actual production React button using native input. The
only synthetic read is a real, previously persisted obsolete revision, served
once to reproduce a long-lived stale window. The production POST is unmodified.
"""
from __future__ import annotations
from collections import Counter
import os, re, sys, threading, time
from pathlib import Path
from unittest.mock import patch
from .offline_batch_acceptance import A,B,C,check,load,make,reply,save,summary

PROBE = r'''(() => {
 const box=document.querySelector('section[aria-label="续写原回答"]');
 const button=box && [...box.querySelectorAll('button')].find(b=>b.textContent.trim()==='继续回答');
 if(!window.__sjtuBatchClicks){window.__sjtuBatchClicks=[];
   document.addEventListener('click',e=>{const b=e.target.closest?.('button');
    if(b && b.textContent.trim()==='继续回答' && b.closest('section[aria-label="续写原回答"]'))
     window.__sjtuBatchClicks.push({trusted:e.isTrusted, detail:e.detail});},true);}
 return {route:location.hash, ready:!!box&&box.innerText.includes('可继续')&&!!button&&!button.disabled,
    expired:document.body.innerText.includes('已失效'), canClick:!!button&&!button.disabled,
    done:document.body.innerText.includes('最后，将每一次复盘落实到明天的小行动。'),
    trusted:window.__sjtuBatchClicks.filter(e=>e.trusted).length,
    untrusted:window.__sjtuBatchClicks.filter(e=>!e.trusted).length,
    pageTitle:document.querySelector('h1')?.textContent||'', banner:box?.innerText||''}; })()'''


def _isolate_wkwebview_stores(profile):
    import Foundation
    import objc
    import webview.platforms.cocoa as cocoa

    real_webkit = sys.modules.get('WebKit')
    if real_webkit is None:
        import WebKit as real_webkit
    real_stores = real_webkit.WKWebsiteDataStore
    rule_store = real_webkit.WKContentRuleListStore.storeWithURL_(
        Foundation.NSURL.fileURLWithPath_(str(Path(profile) / 'rules'))
    )
    lookup = dict(done=False, value=None)

    def found(value, error):
        lookup.update(done=True, value=value if error is None else None)

    rule_store.lookUpContentRuleListForIdentifier_completionHandler_('sjtu-offline-startup', found)
    deadline = time.monotonic() + 10
    while not lookup.get('done') and time.monotonic() < deadline:
        Foundation.NSRunLoop.currentRunLoop().runUntilDate_(Foundation.NSDate.dateWithTimeIntervalSinceNow_(0.05))
    rule = lookup.get('value')
    check(rule is not None, 'Native content blocking rule missing')
    base = cocoa.BrowserView.WebKitHost
    pending = []

    def initWithFrame_(self, frame):
        config = real_webkit.WKWebViewConfiguration.new()
        store = real_stores.nonPersistentDataStore()
        pending.append(store)
        config.setWebsiteDataStore_(store)
        config.userContentController().addContentRuleList_(rule)
        return objc.super(base, self).initWithFrame_configuration_(frame, config)

    objc.classAddMethods(base, (objc.selector(initWithFrame_, signature=base.initWithFrame_.signature),))

    class PerWebViewStores:
        def defaultDataStore(self):
            return pending.pop(0) if pending else real_stores.nonPersistentDataStore()

        def __getattr__(self, name):
            return getattr(real_stores, name)

    class PerWebViewKit:
        WKWebsiteDataStore = PerWebViewStores()

        def __getattr__(self, name):
            return getattr(real_webkit, name)

    cocoa.WebKit = PerWebViewKit()


def run(root):
    import webview
    from .frontend_self_test import _secure_macos,RejectBridge
    from .frontend_startup import validate_frontend
    from .agent_runtime.tools import ReadOnlyToolRegistry
    DesktopBridge = getattr(sys.modules.get('__main__'), 'DesktopBridge', None)
    if DesktopBridge is None:
        from desktop_app import DesktopBridge
    check(sys.platform=='darwin' and getattr(sys,'frozen',False), 'native proof requires frozen macOS executable')
    index=Path(sys._MEIPASS)/'dashboard-web/dist/index.html';fingerprint=validate_frontend(index)
    identity=load(root/'identity.json');sid=identity['session'];tid=identity['task'];stale=load(root/'first-revision.json')['revision']
    profile=root/'native-profile';profile.mkdir(mode=0o700);_secure_macos(profile);_isolate_wkwebview_stores(profile)
    release=threading.Event(); started=threading.Event();requests=[]; responses=[]; guard=threading.Lock(); worker_errors=[]
    class Model:
        def chat_completion(self,messages,**kw):
            try:
                check(not kw.get('tools') and not kw.get('tool_choice'),'tools in recovered request')
                check(any(m.get('role')=='assistant' and m.get('content')==A+B for m in messages),'second recovered anchor mismatch')
                with guard: requests.append(kw['max_tokens'])
                started.set();check(release.wait(1200),'second window did not submit within fixture deadline');return reply(C,25,False)
            except BaseException as exc:
                with guard: worker_errors.append(exc)
                raise
        def close(self): pass
    model=Model(); services=[make(root,model) for _ in range(3)]
    origin=services[0].ai_chat_session(sid); revision=origin['resumable_output_revision']
    check(re.fullmatch('[0-9a-f]{64}',revision) and revision!=stale and origin['resumable_output_task_id']==tid,'fresh distinct revision not observed')
    services[0].ai_task_status(tid); preceding=summary(services[0],tid)
    check(preceding['calls']==4 and preceding['receipts']==[1,3] and preceding['claims']==1 and preceding['budget']==2600,'unexpected second crash ledger')
    check(preceding['reservations']==[[1,600],[2,600],[3,600],[4,600]] and preceding['charged']==125,'claims not actually held')
    class Gate:
        def __init__(self,svc,name):
            self._bridge=DesktopBridge(svc);self._shell=RejectBridge('offline');self._name=name;self._reads=0;self._rpc=Counter()
        def invoke(self,action,payload=None):
            with guard:self._rpc[action]+=1
            if action in ('ai_chat_session','ai_chat_sessions','ai_task_status','ai_chat_stream_start'):
                result=self._bridge.invoke(action,payload)
                if action=='ai_chat_session' and self._name=='OLD' and result.get('ok') and self._reads==0:
                    result=dict(result,data={**result['data'],'resumable_output_revision':stale});self._reads+=1
                if action=='ai_chat_stream_start':
                    d=payload if type(payload)is dict else {}; wanted=stale if self._name=='OLD' else revision
                    with guard:
                        responses.append(dict(window=self._name,valid_payload=d==dict(session_id=sid,content='继续',resume_task_id=tid,resume_revision=wanted),
                                              ok=result.get('ok') is True,code=(result.get('error') or {}).get('code'),
                                              same_task=result.get('data',{}).get('task',{}).get('id')==tid,
                                              cursor=result.get('data',{}).get('after_sequence')))
                return result
            if action in ('settings_status','settings'):
                return {'ok':True,'data':dict(theme_mode='system', ai_key_saved=True,ai_enabled=True,ai_chat_send_shortcut='enter',first_run_completed=True,recording_asr_enabled=False)}
            if action=='ai_presets':return dict(ok=True,data={'items':[dict(id='general',name='学习 Agent',description='离线验收',allowed_tools=[])],'default_preset_id':'general','skills':[]})
            if action=='ai_workspace_status':return dict(ok=True,data={'ready':False})
            return self._shell.invoke(action,payload)
    detail=None
    if (root/'verified-evidence-queue.json').is_file():
        from .offline_batch2_detail_view import DetailWindow
        detail=DetailWindow(root,webview,index,fingerprint)
    gates=dict(zip(('OLD','A','B'),[Gate(s,n) for s,n in zip(services,('OLD','A','B'))]))
    created={}
    for name in ('B','A','OLD'):
        created[name]=webview.create_window('SJTU · 离线验收 '+name,index.as_uri()+'?build='+fingerprint+'#/ai-chat',js_api=gates[name],width=1100,height=780,min_size=(900,650))
    windows={name:created[name] for name in ('OLD','A','B')}
    cases={};err=[];deadline=time.monotonic()+5400
    def wait_for(fn,label,timeout=1200):
        end=min(deadline,time.monotonic()+timeout)
        while time.monotonic()<end:
            with guard:
                if worker_errors:
                    raise worker_errors[0]
            value=fn()
            if value:return value
            time.sleep(.14)
        with guard:
            if worker_errors:
                raise worker_errors[0]
        raise RuntimeError(label)
    def observe(name):
        try:return windows[name].evaluate_js(PROBE) or {}
        except Exception:return {}
    def display(n):
        with guard:return [dict(x) for x in responses if x['window']==n]
    def step(name, window=None):
        payload={'step':name,'pid':os.getpid(),'required_input':'native click; no DOM event dispatch'}
        if window is not None:
            payload['window_title']=window.title
        save(root/(name+'.json'),payload)
    def monitor():
        try:
            for name in windows:
                wait_for(lambda n=name:observe(n).get('ready'), 'missing ready region in '+name,75)
            check(webview.renderer=='wkwebview','incorrect renderer')
            windows['OLD'].show();step('ready-click-OLD',windows['OLD'])
            wait_for(lambda:display('OLD'),'OLD did not submit');old_state=wait_for(lambda:(x if (x:=observe('OLD')).get('expired') else None),'known expired state not visible')
            check(old_state['trusted']==1 and old_state['untrusted']==0 and not old_state['canClick'],'expired UI not disabled after trusted click')
            time.sleep(.65);after_stale=summary(services[0],tid);old_rpc=display('OLD')
            check(len(old_rpc)==1 and not old_rpc[0]['ok'] and old_rpc[0]['valid_payload'] and after_stale==preceding and not requests and not tool_spy.call_count,'stale POST changed a ledger or model/tool request')
            cases['stale']=dict(real_wkwebview=True,click_trusted=old_state['trusted'],rejected_posts=1,known_expired_post_count_after_observation=len(display('OLD'))-len(old_rpc),known_expired_enabled_button=False,
                              error_code=old_rpc[0]['code'],model_requests=0,tool_calls=0,new_tasks=0,new_reservations=0,initial_stale_read='previous real revision served once by fixture')
            windows['A'].show();step('click-A',windows['A']);wait_for(lambda:started.is_set() and display('A'),'A did not win')
            windows['B'].show();step('click-B',windows['B'])
            wait_for(lambda:display('B'),'B did not submit');check(len(display('A'))==len(display('B'))==1,'duplicate requests')
            a,b=display('A')[0],display('B')[0];check(a['ok'] and a['same_task'] and not b['ok'] and a['valid_payload'] and b['valid_payload'],'second-generation claims mismatch')
            views=[observe(n) for n in ('A','B')];check(all(v.get('trusted')==1 and v.get('untrusted')==0 for v in views),'missing trusted WK click in race')
            checkpoint=services[2].ai_chat_session(sid)['active_task'];check(checkpoint['id']==tid and checkpoint['after_sequence']==a['cursor'],'reload cursor mismatch')
            cursor=a['cursor'];poll=services[2].ai_task_status(tid,cursor);check(all(e['sequence']>cursor for e in poll['events']),'poll leaked old events')
            release.set();wait_for(lambda:services[1].ai_task_status(tid)['task']['status']=='completed','final task did not complete',35)
            wait_for(lambda:observe('A').get('done'),'completed answer not rendered',35)
            ending=summary(services[0],tid);history=services[1].ai_chat_session(sid)['messages'];check([m['content'] for m in history]==['请写一段关于自律的原创短文，分两节。',A+B+C],'wrong final answer or duplicated request')
            check(requests==[1275] and tool_spy.call_count==0 and ending['task_rows']==1 and ending['receipts']==[1,3,5] and ending['reservations'][-1]==[5,1275] and ending['claims']==2,'held quota or final receipt mismatch')
            cases['two_windows']=dict(trusted_clicks_each=[v['trusted'] for v in views],untrusted_clicks_each=[v['untrusted'] for v in views],attempts=2,winners=1,same_id=True,original_budget=2600,charged_before=125,held_unreceipted=1200,allowed_final=1275,model_requests=len(requests),tool_calls=tool_spy.call_count,reloaded_cursor=cursor,receipt_indices=ending['receipts'],history_messages=len(history),joined_text_matches=True)
            if detail is not None:
                detail.window.show()
                wait_for(detail.ready,'missing native verified budget display',70)
                step('open-DETAILS-sync-and-materials',detail.window)
                cases['verified_scope_budget_and_material_states']=detail.finalize()
            save(root/'native-windows.json',dict(ok=True,renderer=webview.renderer,route='#/ai-chat',real_ui=True,input='trusted native UI clicks, not scripted DOM',frontend_fingerprint=fingerprint,synthetic='isolated settings and original model inputs, stale GET only',cases=cases))
        except Exception as e:
            err.append(str(e));save(root/'native-monitor-error.json',dict(ok=False,failure=str(e)[:220],ui={n:observe(n) for n in windows},posts=responses,rpc={n:dict(g._rpc) for n,g in gates.items()}))
        finally:
            release.set()
            if detail is not None:detail.close()
            for window in reversed(list(windows.values())):
                try:window.destroy()
                except Exception:pass
    def timeout():time.sleep(5460);os._exit(2)
    threading.Thread(target=timeout,daemon=True).start()
    with patch.object(ReadOnlyToolRegistry,'execute',side_effect=RuntimeError('unexpected execution')) as tool_spy:
        webview.start(monitor,debug=False,private_mode=True,storage_path=str(profile),http_server=False,gui='cocoa')
    for service in services:service.close();service.engine.dispose()
    return 0 if not err and (root/'native-windows.json').exists() else 2
