"""隔离的本机网页执行验收；只使用演示问卷，不访问真实账户。"""
from __future__ import annotations
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from .campus_web import CampusWebService,available
from .campus_web_automation import CampusWebBroker,CampusWebClient

HTML='''<!doctype html><meta charset="utf-8"><title>演示问卷</title><h1>演示问卷编辑</h1>
<label>问卷标题<input id="title" value="初始标题"></label><input type="password" value="synthetic-secret">
<input type="hidden" name="token" value="synthetic-hidden-secret"><p style="display:none">hidden-secret-text</p>
<button id="save" onclick="document.querySelector('#result').textContent=document.querySelector('#title').value+' 已保存'">保存草稿</button>
<div id="create" style="cursor:pointer"><span>创建问卷</span></div><script>document.getElementById("create").addEventListener("click",function(){document.getElementById("result").textContent="创建入口已打开";});</script><input type="search" aria-label="输入问卷标题" placeholder="搜索问卷"><p id="result">尚未保存</p><table><tr><th>分数</th></tr><tr><td>3</td></tr></table>'''

def worker(root, cloud=False):
    import AppKit
    import Foundation
    from PyObjCTools import AppHelper
    from .campus_web_macos import CampusBrowser
    app=AppKit.NSApplication.sharedApplication();app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyProhibited)
    browser=CampusBrowser(root,'default','drive' if cloud else 'questionnaire',controlled=True);browser.create_window();browser.window.orderOut_(None)
    path=root/'演示导出.csv';path.write_text('分数,评价\n1,满意\n3,满意\n,一般\n',encoding='utf-8');browser.exports.completed(path)
    def commands():
        for line in (sys.stdin or os.fdopen(0,'r',encoding='utf-8',closefd=False)):
            try:
                value=json.loads(line)
                if value.get('command') == 'synthetic-close-primary':
                    AppHelper.callAfter(browser.window.performClose_, None)
                else: AppHelper.callAfter(browser.handle,value)
            except ValueError:pass
        AppHelper.callAfter(browser.shutdown)
    import threading
    threading.Thread(target=commands,daemon=True).start()
    if cloud:
        import WebKit
        cookie=Foundation.NSHTTPCookie.cookieWithProperties_({Foundation.NSHTTPCookieDomain:'pan.sjtu.edu.cn',Foundation.NSHTTPCookieName:'USER_TOKEN',Foundation.NSHTTPCookieValue:'synthetic-cloud-user-token',Foundation.NSHTTPCookiePath:'/',Foundation.NSHTTPCookieSecure:'TRUE'})
        browser.store.httpCookieStore().setCookie_completionHandler_(cookie,lambda:None)
    AppHelper.callAfter(browser.web.loadHTMLString_baseURL_,HTML,Foundation.NSURL.URLWithString_('https://pan.sjtu.edu.cn/synthetic-test' if cloud else 'https://wj.sjtu.edu.cn/synthetic-test'))
    AppHelper.runEventLoop()
    return 0


def run():
    checks={}
    with tempfile.TemporaryDirectory(prefix='sjtu-campus-automation-test-') as temporary:
        root=Path(temporary)
        cloud_mode=False
        def launch(args,**kwargs):
            prefix=[sys.executable,'--campus-web-automation-self-test'] if getattr(sys,'frozen',False) else [sys.executable,'-m','sjtu_learning_assistant.campus_web_automation_self_test']
            return subprocess.Popen(prefix+['--worker',str(root)]+(['--cloud'] if cloud_mode else []),**kwargs)
        service=CampusWebService(root,launcher=launch,supported=True)
        broker=CampusWebBroker(root,lambda:service).start();client=CampusWebClient(root)
        scope='synthetic-test-session'
        try:
            client.call('open',{'site':'questionnaire'},scope)
            end=time.monotonic()+15
            while time.monotonic()<end:
                states=service.status()['states']
                if states and states[0]['phase']=='loaded':break
                time.sleep(.1)
            read=client.call('read',{'site':'questionnaire'},scope)
            checks['read_native']=read.get('status')=='ready' and '演示问卷' in read['text']
            checks['create_delegated_control_has_ref']=any(v['label']=='创建问卷' and v['role']=='span' and 'click' in v['operations'] for v in read['items'])
            checks['search_field_identified']=any(v['purpose']=='search' for v in read['items'])
            checks['secrets_excluded']=not any(s in json.dumps(read) for s in ('synthetic-secret','synthetic-hidden-secret','hidden-secret-text'))
            def propose(snapshot,ref,operation,value=''):
                return client.call('propose',dict(site='questionnaire',snapshot_id=snapshot,ref=ref,operation=operation,value=value),scope)
            field=next(v for v in read['items'] if v['role']=='input')
            row=propose(read['snapshot_id'],field['ref'],'fill','修改后的问卷标题')
            checks['pending_no_write']=client.call('read',{'site':'questionnaire'},scope)['items'][0]['value']=='初始标题'
            replacement=propose(read['snapshot_id'],field['ref'],'fill','暂时修改后的标题')
            checks['read_refresh_keeps_valid_snapshot']=client.act(replacement['proposal_id'],scope,'apply')['status']=='applied'
            try:
                propose(read['snapshot_id'],field['ref'],'fill','不应写入')
            except Exception as exc:
                checks['business_error_preserved']=getattr(exc,'category',None)=='conflict' and '页面已经变化' in str(exc) and '未连接' not in str(exc)
            else: checks['business_error_preserved']=False
            # 实际写入使此前快照失效；单纯再次读取不会让仍未变化的目标失效。
            checks['stale_snapshot_blocked']=client.act(row['proposal_id'],scope,'apply')['status']=='conflict'
            read=client.call('read',{'site':'questionnaire'},scope);field=next(v for v in read['items'] if v['role']=='input')
            row=propose(read['snapshot_id'],field['ref'],'fill','修改后的问卷标题')
            state=service.rpc('questionnaire','default',{'operation':'status'})
            checks['status_probe_keeps_snapshot']=state.get('auth')=='needs_login' and bool(state.get('quality'))
            checks['confirmed_fill']=client.act(row['proposal_id'],scope,'apply').get('execution',{}).get('verified') is True
            # 触发macOS关闭按钮；不把测试命令暴露给产品执行通道。
            process=service.processes['default']
            with service.lock: service._send('default','synthetic-close-primary','questionnaire')
            end=time.monotonic()+5
            while time.monotonic()<end and service.status()['states'][0].get('visibility')!='hidden':time.sleep(.05)
            checks['close_keeps_background_process']=process.poll() is None and service.status()['states'][0].get('visibility')=='hidden'
            read=client.call('read',{'site':'questionnaire'},scope)
            checks['hidden_read_keeps_draft']=any(v['value']=='修改后的问卷标题' for v in read['items'])
            checks['cloud_wait_does_not_block_web']=client.call('status')['execution_connection']['status']=='connected' and read['status']=='ready'
            button=next(v for v in read['items'] if v['role']=='button')
            row=propose(read['snapshot_id'],button['ref'],'click')
            checks['cancel_does_not_save']=client.act(row['proposal_id'],scope,'reject')['status']=='rejected' and '尚未保存' in client.call('read',{'site':'questionnaire'},scope)['text']
            read=client.call('read',{'site':'questionnaire'},scope);button=next(v for v in read['items'] if v['role']=='button')
            row=propose(read['snapshot_id'],button['ref'],'click');client.act(row['proposal_id'],scope,'apply')
            read=client.call('read',{'site':'questionnaire'},scope)
            checks['save_result_verified']='修改后的问卷标题 已保存' in read['text']
            checks['hidden_confirm_keeps_window_hidden']=service.status()['states'][0].get('visibility')=='hidden'
            client.call('open',{'site':'questionnaire'},scope)
            reopened=client.call('read',{'site':'questionnaire'},scope)
            checks['reopen_same_process_and_draft']=service.processes['default'] is process and '修改后的问卷标题 已保存' in reopened['text'] and service.status()['states'][0].get('visibility')=='visible'
            exported=client.call('export',dict(site='questionnaire',export_ref=read['exports'][0]['export_ref']),scope)
            checks['local_statistics']=exported['total_rows']==3 and exported['statistics'][0]['numeric']['mean']==2
            # 使用冻结包的真实AgentLoop与registry走到原生WebKit，网络模型仅用替身。
            from dataclasses import replace
            from sqlalchemy import create_engine
            from .agent_runtime import AgentLoop,PresetLoader,ReadOnlyToolRegistry
            engine=create_engine('sqlite://');requests=[]
            class Model:
                def chat_completion(self,messages,**kwargs):
                    requests.append((messages,kwargs))
                    if len(requests)==1:
                        return {'content':'','tool_calls':[{'id':'native-chat-read','type':'function','function':{'name':'campus_web_read','arguments':json.dumps({'site':'questionnaire'})}}]}
                    return {'content':'已回读演示问卷页面。','tool_calls':[]}
            try:
                _,presets=PresetLoader().load()
                preset=replace(presets['general'],allowed_tools=('campus_web_status','campus_web_open','campus_web_read','propose_campus_web_action','campus_web_read_export'))
                registry=ReadOnlyToolRegistry(engine,campus_web=client,config_scope=scope)
                question='读取内置浏览器的问卷平台当前页面'
                result=AgentLoop(Model(),registry,preset).run([{'role':'assistant','content':'旧版本无法读取内置浏览器。'},{'role':'user','content':question}],user_text=question,max_tokens=500,temperature=0)
                names={d['function']['name'] for d in requests[0][1]['tools']}
                checks['chat_tools_exposed']={'campus_web_read','propose_campus_web_action'}<=names
                checks['chat_read_native']=any(m.get('name')=='campus_web_read' and '演示问卷' in m['content'] for m in requests[-1][0]) and result.status=='completed'
                checks['chat_old_history_current_capability']='无须用户添加MCP' in requests[0][0][0]['content']
            finally:engine.dispose()
        finally:broker.close();service.close()
        cloud_mode=True;writes=[]
        cloud_service=CampusWebService(root,launcher=launch,supported=True,cloud_token_handler=writes.append)
        cloud_service.cloud_binding.validator=lambda token:True
        try:
            cloud_service.open('drive')
            end=time.monotonic()+12
            while not writes and time.monotonic()<end:time.sleep(.05)
            checks['cloud_cookie_to_local_configuration']=writes==['synthetic-cloud-user-token']
            checks['cloud_token_not_in_status']='synthetic-cloud-user-token' not in json.dumps(cloud_service.status())
        finally:cloud_service.close()
    result={'passed':bool(checks) and all(checks.values()),'synthetic_only':True,'checks':checks}
    print(json.dumps(result,ensure_ascii=False),flush=True)
    return 0 if result['passed'] else 1


def main(argv=None):
    args=sys.argv[1:] if argv is None else argv
    if not available():return 2
    if args[:1]==['--worker']:
        root=Path(args[1]).resolve()
        if not root.name.startswith('sjtu-campus-automation-test-'):return 2
        return worker(root,cloud="--cloud" in args)
    return run()

if __name__=='__main__':os._exit(main())
