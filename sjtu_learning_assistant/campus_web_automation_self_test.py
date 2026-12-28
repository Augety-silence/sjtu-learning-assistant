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
<label>问卷标题<input id="title" aria-label="问卷标题" value="初始标题"></label><input type="password" value="synthetic-secret">
<input type="hidden" name="token" value="synthetic-hidden-secret"><p style="display:none">hidden-secret-text</p>
<button id="save" onclick="document.querySelector('#result').textContent=document.querySelector('#title').value+' 已保存'">保存草稿</button>
<div id="create" style="cursor:pointer"><span>创建问卷</span></div><script>document.getElementById("create").addEventListener("click",function(){document.getElementById("result").textContent="创建入口已打开";});</script><input type="search" aria-label="输入问卷标题" placeholder="搜索问卷"><button id="rerender" onclick="const old=document.getElementById('title');old.replaceWith(old.cloneNode(true))">同语义重绘</button>
<button id="duplicate" onclick="const old=document.getElementById('title');const one=old.cloneNode(true),two=old.cloneNode(true);old.replaceWith(one,two)">歧义重绘</button><section>必填<label><input type="radio" name="required" value="yes" checked>是</label><label><input type="radio" name="required" value="no">否</label></section><section>可编辑<button aria-checked="true" role="switch"><span style="cursor:pointer">是</span></button></section><div><input value="类型验证单选"><label><input type="radio" aria-label="参加">参加</label><label><input type="radio" aria-label="未参加">未参加</label><textarea placeholder="问题描述"></textarea><input aria-label="选项" value="参加"><input aria-label="选项" value="未参加"></div><div><input value="类型验证多选"><label><input type="checkbox" aria-label="课程冲突">课程冲突</label><label><input type="checkbox" aria-label="其他">其他</label><textarea placeholder="问题描述"></textarea><input aria-label="选项" value="课程冲突"><input aria-label="选项" value="其他"></div><aside><div>提示<input value="请输入"></div><input value="不限制"><textarea placeholder="正则表达式校验"></textarea><label><input type="radio" name="width">25</label><label><input type="radio" name="width">50</label></aside><div><input value="自定义单选"><textarea placeholder="请输入问题描述"></textarea><div><span class="radioIcon___fixture"></span><input class="selectOptionInput___fixture" value="参加"></div><div><span class="radioIcon___fixture"></span><input class="selectOptionInput___fixture" value="未参加"></div></div><div><input value="自定义多选"><textarea placeholder="请输入问题描述"></textarea><div><span class="checkIcon___fixture"></span><input class="selectOptionInput___fixture" value="课程冲突"></div><div><span class="checkIcon___fixture"></span><input class="selectOptionInput___fixture" value="其他"></div></div><button id="spaced-save" onclick="document.getElementById('result').textContent='保存成功'">保 存</button><button>确 定</button><button id="settings-step" onclick="document.getElementById('active-step').innerText='问卷设置';document.getElementById('palette').style.display='none'">模拟问卷设置</button><button id="editor-step" onclick="document.getElementById('active-step').innerText='编辑问卷';document.getElementById('palette').style.display=''">返回编辑问卷</button><div class="ant-steps-item-process"><div class="ant-steps-item-title" id="active-step">编辑问卷</div></div><nav id="palette">题型选择<div style="cursor:pointer">填空</div><div style="cursor:pointer">单选</div><div style="cursor:pointer">多选</div></nav><button id="move" onclick="const old=document.getElementById('save'),copy=old.cloneNode(true),section=document.createElement('section');section.textContent='另一表单';section.append(copy);old.remove();document.body.append(section)">移动同名按钮</button><button onclick="document.body.setAttribute('aria-busy','true');setTimeout(()=>document.body.removeAttribute('aria-busy'),600)">模拟异步加载</button><p id="result">尚未保存</p><table><tr><th>分数</th></tr><tr><td>3</td></tr></table>'''


HTML += '''<button id="loss-warning" onclick="document.getElementById('loss-dialog').style.display='block';document.getElementById('loss-dialog').style.opacity='1'">模拟答卷丢失警告</button><div id="loss-dialog" role="dialog" class="ant-modal-content" style="display:none"><p>继续保存会导致丢失本问卷的历史答卷数据，请问是否确认保存？</p><button onclick="document.getElementById('loss-dialog').style.opacity='0'"><span>否</span></button><button onclick="document.getElementById('loss-counter').textContent='答卷已删除'"><span>是</span></button></div><p id="loss-counter">答卷保留</p><button onclick="document.getElementById('normal-dialog').style.display='block'">模拟普通保存确认</button><div id="normal-dialog" role="dialog" class="ant-modal-content" style="display:none"><p>是否保存说明？</p><button onclick="document.getElementById('normal-dialog').style.display='none';document.getElementById('loss-counter').textContent='说明已保存'"><span>是</span></button></div>'''

HTML += '''<div style="opacity:0"><div role="dialog" class="ant-modal-content"><button>祖先透明的隐藏确认</button></div></div><div style="transform:scale(0)"><div role="dialog" class="ant-modal-content"><button>零尺寸隐藏确认</button></div></div>'''

def worker(root, cloud=False):
    import AppKit
    import Foundation
    from PyObjCTools import AppHelper
    from .campus_web_macos import CampusBrowser
    app=AppKit.NSApplication.sharedApplication();app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyProhibited)
    import WebKit

    class FixtureBrowser(CampusBrowser):
        def open_site(self, site):
            # Never race the worker's first open command against the real site.
            if site != self.site:
                raise ValueError("Unexpected synthetic site")
            if self.web.URL() is None:
                base = ('https://pan.sjtu.edu.cn/synthetic-test' if cloud else
                        'https://wj.sjtu.edu.cn/questionnaire/edit/0')
                self.web.loadHTMLString_baseURL_(HTML, Foundation.NSURL.URLWithString_(base))
            else:
                self.emit(self.phase, self.web)

    # Permit only the loopback history fixture. No external HTTP(S) resources.
    config = WebKit.WKWebViewConfiguration.new()
    rules = [
        {"trigger": {"url-filter": "^https?://"}, "action": {"type": "block"}},
        {"trigger": {"url-filter": "^wss?://"}, "action": {"type": "block"}},
        {"trigger": {"url-filter": "^ftp://"}, "action": {"type": "block"}},
        {"trigger": {"url-filter": r"^http://127[.]0[.]0[.]1:"}, "action": {"type": "ignore-previous-rules"}},
    ]
    compiled = []
    def finish(value, error):
        compiled.append(value if error is None else None)
    store = WebKit.WKContentRuleListStore.storeWithURL_(Foundation.NSURL.fileURLWithPath_(str(root)))
    store.compileContentRuleListForIdentifier_encodedContentRuleList_completionHandler_(
        "isolated-automation", json.dumps(rules), finish)
    deadline = time.monotonic() + 10
    while not compiled and time.monotonic() < deadline:
        Foundation.NSRunLoop.currentRunLoop().runUntilDate_(Foundation.NSDate.dateWithTimeIntervalSinceNow_(.05))
    if not compiled or compiled[0] is None:
        raise RuntimeError("Offline automation rules unavailable")
    config.userContentController().addContentRuleList_(compiled[0])
    browser=FixtureBrowser(root,'default','drive' if cloud else 'questionnaire',controlled=True)
    browser.create_window(config=config)
    path=root/'演示导出.csv';path.write_text('分数,评价\n1,满意\n3,满意\n,一般\n',encoding='utf-8');browser.exports.completed(path)
    def commands():
        for line in (sys.stdin or os.fdopen(0,'r',encoding='utf-8',closefd=False)):
            try:
                value=json.loads(line)
                if value.get('command') == 'synthetic-close-primary':
                    AppHelper.callAfter(browser.hide_primary)
                else: AppHelper.callAfter(browser.handle,value)
            except ValueError:pass
        AppHelper.callAfter(browser.shutdown)
    import threading
    threading.Thread(target=commands,daemon=True).start()
    if cloud:
        cookie=Foundation.NSHTTPCookie.cookieWithProperties_({Foundation.NSHTTPCookieDomain:'pan.sjtu.edu.cn',Foundation.NSHTTPCookieName:'USER_TOKEN',Foundation.NSHTTPCookieValue:'synthetic-cloud-user-token',Foundation.NSHTTPCookiePath:'/',Foundation.NSHTTPCookieSecure:'TRUE'})
        browser.store.httpCookieStore().setCookie_completionHandler_(cookie,lambda:None)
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
            checks['hidden_dialog_nodes_do_not_block_editor']=not read.get('dialog') and all('隐藏确认' not in i.get('label','') for i in read.get('items',[]))
            checks['type_detected_from_actual_answer_controls']=all(f['type_source']=='answer_controls' for f in read.get('forms',[]))
            checks['configuration_fields_are_not_questions']=not any(f['title'] in {'请输入','不限制'} for f in read.get('forms',[]))
            checks['actual_question_types_associated']= [(f['title'],f['type']) for f in read.get('forms',[])]==[('类型验证单选','单选'),('类型验证多选','多选'),('自定义单选','单选'),('自定义多选','多选')]
            checks['question_fields_belong_to_type']=all(f.get('title_ref') and f['fields'][0]['value']==f['title'] for f in read.get('forms',[]))
            checks['custom_option_fields_belong_to_question']=[[o['label'] for o in f['options']] for f in read['forms'] if f['title'].startswith('自定义')]==[['参加','未参加'],['课程冲突','其他']]
            spaced=client.call('read',{'site':'questionnaire','query':'保存'},scope)
            checks['spaced_chinese_button_search']=any(i['label']=='保存' for i in spaced['items'])
            spaced_confirm=client.call('read',{'site':'questionnaire','query':'确 定'},scope)
            checks['spaced_query_finds_normalized_button']=any(i['label']=='确定' for i in spaced_confirm['items'])
            checks['read_native']=read.get('status')=='ready' and '演示问卷' in read['text']
            checks['create_delegated_control_has_ref']=any(v['label']=='创建问卷' and v['role']=='span' and 'click' in v['operations'] for v in read['items'])
            checks['search_field_identified']=any(v['purpose']=='search' for v in read['items'])
            checks['secrets_excluded']=not any(s in json.dumps(read) for s in ('synthetic-secret','synthetic-hidden-secret','hidden-secret-text'))
            by_value=client.call('read',{'site':'questionnaire','query':'初始标题'},scope)
            checks['query_matches_safe_current_value']=any(v['value']=='初始标题' for v in by_value['items'])
            required=client.call('read',{'site':'questionnaire','query':'必填'},scope)
            switch=client.call('read',{'site':'questionnaire','query':'可编辑'},scope)
            checks['switch_parent_keeps_selected_state']=len(switch['items'])==1 and switch['items'][0]['role']=='button' and switch['items'][0].get('checked') is True
            save=client.call('read',{'site':'questionnaire','query':'保存草稿'},scope)
            checks['query_prefers_direct_control_matches']=len(save['items'])==1 and save['items'][0]['label']=='保存草稿'
            checks['required_state_is_not_inferred_from_label']=any(v.get('checked') is True and v['label'].endswith('· 是') for v in required['items']) and any(v.get('checked') is False and v['label'].endswith('· 否') for v in required['items'])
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
            checks['background_reopen_keeps_same_process_and_draft_hidden']=service.processes['default'] is process and '修改后的问卷标题 已保存' in reopened['text'] and service.status()['states'][0].get('visibility')=='hidden'
            exported=client.call('export',dict(site='questionnaire',export_ref=read['exports'][0]['export_ref']),scope)
            checks['local_statistics']=exported['total_rows']==3 and exported['statistics'][0]['numeric']['mean']==2
            read=client.call('read',{'site':'questionnaire'},scope)
            field=next(v for v in read['items'] if v['role']=='input' and v['purpose']!='search')
            pending=propose(read['snapshot_id'],field['ref'],'fill','重绘后标题')
            rerender=next(v for v in read['items'] if v['label']=='同语义重绘')
            redraw=propose(read['snapshot_id'],rerender['ref'],'click');client.act(redraw['proposal_id'],scope,'apply')
            checks['identical_react_replacement_rebound']=client.act(pending['proposal_id'],scope,'apply')['status']=='applied'
            read=client.call('read',{'site':'questionnaire'},scope)
            field=next(v for v in read['items'] if v['role']=='input' and v['purpose']!='search')
            search=next(v for v in read['items'] if v['purpose']=='search')
            first=propose(read['snapshot_id'],field['ref'],'fill','批量字段一')
            second=propose(read['snapshot_id'],search['ref'],'fill','批量字段二')
            checks['same_snapshot_distinct_fields']=client.act(first['proposal_id'],scope,'apply')['status']=='applied' and client.act(second['proposal_id'],scope,'apply')['status']=='applied'
            read=client.call('read',{'site':'questionnaire'},scope)
            field=next(v for v in read['items'] if v['role']=='input' and v['purpose']!='search')
            pending=propose(read['snapshot_id'],field['ref'],'fill','不得写入歧义控件')
            duplicate=next(v for v in read['items'] if v['label']=='歧义重绘')
            redraw=propose(read['snapshot_id'],duplicate['ref'],'click');client.act(redraw['proposal_id'],scope,'apply')
            checks['ambiguous_replacement_blocked']=client.act(pending['proposal_id'],scope,'apply')['status']=='conflict'
            read=client.call('read',{'site':'questionnaire'},scope)
            save=next(v for v in read['items'] if v['label']=='保存草稿')
            pending=propose(read['snapshot_id'],save['ref'],'click')
            move=next(v for v in read['items'] if v['label']=='移动同名按钮')
            moving=propose(read['snapshot_id'],move['ref'],'click');client.act(moving['proposal_id'],scope,'apply')
            checks['same_label_different_form_not_rebound']=client.act(pending['proposal_id'],scope,'apply')['status']=='conflict'
            read=client.call('read',{'site':'questionnaire'},scope)
            loading=next(v for v in read['items'] if v['label']=='模拟异步加载')
            busy=propose(read['snapshot_id'],loading['ref'],'click');client.act(busy['proposal_id'],scope,'apply')
            pending_page=client.call('read',{'site':'questionnaire'},scope)
            checks['async_editor_reports_loading']=pending_page['status']=='loading'
            checks['loading_exposes_no_actionable_refs']=pending_page['items']==[]
            try:propose(pending_page['snapshot_id'],'e1','fill','不得写入')
            except Exception as exc:checks['loading_snapshot_cannot_execute']=getattr(exc,'category',None)=='conflict'
            else:checks['loading_snapshot_cannot_execute']=False
            time.sleep(.7)
            checks['async_editor_becomes_ready']=client.call('read',{'site':'questionnaire'},scope)['status']=='ready'
            current=client.call('read',{'site':'questionnaire','query':'模拟问卷设置'},scope)
            control=next(i for i in current['items'] if i['label']=='模拟问卷设置')
            row=propose(current['snapshot_id'],control['ref'],'click');client.act(row['proposal_id'],scope,'apply')
            settings=client.call('read',{'site':'questionnaire'},scope)
            checks['settings_step_is_ready_without_type_palette']=settings['status']=='ready'
            back=next(i for i in settings['items'] if i['label']=='返回编辑问卷')
            row=propose(settings['snapshot_id'],back['ref'],'click')
            checks['settings_can_return_to_editor']=client.act(row['proposal_id'],scope,'apply')['status']=='applied'
            checks['returned_editor_is_ready']=client.call('read',{'site':'questionnaire'},scope)['status']=='ready'
            # 同名“是/否”不能穿过真实弹窗，历史答卷丢失必须由原生执行层阻止。
            current=client.call('read',{'site':'questionnaire'},scope)
            background=next(i for i in current['items'] if i['label']=='保存草稿')
            show=next(i for i in current['items'] if i['label']=='模拟答卷丢失警告')
            row=propose(current['snapshot_id'],show['ref'],'click');client.act(row['proposal_id'],scope,'apply')
            warning=client.call('read',{'site':'questionnaire'},scope)
            checks['dialog_limits_controls_to_active_modal']=all(i['label'] in {'是','否'} for i in warning['items']) and bool(warning['items'])
            checks['historical_answer_warning_is_structured']=warning.get('dialog',{}).get('historical_answer_loss') is True and bool(warning.get('blocking_warning'))
            try:propose(current['snapshot_id'],background['ref'],'click')
            except Exception as exc:checks['background_control_blocked_during_dialog']=getattr(exc,'category',None)=='conflict'
            else:checks['background_control_blocked_during_dialog']=False
            yes=next(i for i in warning['items'] if i['label']=='是')
            try:propose(warning['snapshot_id'],yes['ref'],'click')
            except Exception as exc:checks['historical_answer_loss_confirmation_blocked']=getattr(exc,'category',None)=='data_loss'
            else:checks['historical_answer_loss_confirmation_blocked']=False
            no=next(i for i in warning['items'] if i['label']=='否')
            row=propose(warning['snapshot_id'],no['ref'],'click');cancelled=client.act(row['proposal_id'],scope,'apply')
            checks['warning_cancel_is_verified_after_animation']=cancelled['execution'].get('cancelled_loss_warning') is True and not cancelled['execution']['page'].get('dialog')
            current=client.call('read',{'site':'questionnaire'},scope)
            checks['warning_cancel_preserves_answers']='答卷保留' in current['text'] and '答卷已删除' not in current['text'] and not current.get('dialog')
            checks['opacity_closed_dialog_buttons_excluded']=not any(i['label'] in {'是','否'} and i.get('context')=='否是' for i in current['items'])
            show=next(i for i in current['items'] if i['label']=='模拟普通保存确认')
            row=propose(current['snapshot_id'],show['ref'],'click');client.act(row['proposal_id'],scope,'apply')
            current=client.call('read',{'site':'questionnaire'},scope);yes=next(i for i in current['items'] if i['label']=='是')
            row=propose(current['snapshot_id'],yes['ref'],'click');applied=client.act(row['proposal_id'],scope,'apply')
            checks['ordinary_save_confirmation_still_works']=applied['status']=='applied' and '说明已保存' in client.call('read',{'site':'questionnaire'},scope)['text']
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
                broker.access_provider=lambda:'full'
                loss_requests=[]
                class LossModel:
                    def chat_completion(self,messages,**kwargs):
                        loss_requests.append(messages)
                        assert len(loss_requests)<=3, '取消后不应再请求模型'
                        if len(loss_requests)==1:
                            name='campus_web_read';args={'site':'questionnaire','query':'模拟答卷丢失警告'}
                        else:
                            page=next(json.loads(m['content']) for m in reversed(messages) if m.get('role')=='tool')
                            page=page.get('execution',{}).get('page',page)
                            target='模拟答卷丢失警告' if len(loss_requests)==2 else '否'
                            item=next(i for i in page['items'] if i['label']==target)
                            name='propose_campus_web_action';args={'site':'questionnaire','snapshot_id':page['snapshot_id'],'ref':item['ref'],'operation':'click'}
                        return {'content':'','tool_calls':[{'id':'native-loss-'+str(len(loss_requests)),'type':'function','function':{'name':name,'arguments':json.dumps(args)}}]}
                question='在问卷平台保存时遇历史答卷丢失警告，取消并停止'
                registry=ReadOnlyToolRegistry(engine,campus_web=client,config_scope=scope)
                guarded=AgentLoop(LossModel(),registry,preset).run([{'role':'user','content':question}],user_text=question,max_tokens=500,temperature=0)
                checks['chat_loss_cancel_stops_model_requests']=guarded.status=='failed' and len(loss_requests)==3
                checks['chat_loss_cancel_reports_unsaved']=('已核验警告关闭并取消保存' in guarded.content and '保存未完成' in guarded.content)
                checks['chat_loss_cancel_no_remaining_dialog']=not client.call('read',{'site':'questionnaire'},scope).get('dialog')
            finally:engine.dispose()
            # 真实WebKit历史与任意域名导航，用本机隔离HTTP夹具；不访问账户。
            from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
            import threading
            class NavigationPage(BaseHTTPRequestHandler):
                def do_GET(self):
                    body=('<!doctype html><meta charset="utf-8"><h1>导航夹具 '+self.path.split('?')[0]+'</h1>'
                          '<p id="position">历史位置 one</p><button onclick="history.pushState(null,\'\',\'?same=two\');document.getElementById(\'position\').textContent=\'历史位置 two\'">同页跳转</button>'
                          '<script>addEventListener("popstate",()=>document.getElementById("position").textContent="历史位置 "+(location.search.includes("same=two")?"two":"one"))</script>').encode()
                    self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.end_headers();self.wfile.write(body)
                def log_message(self,*args):pass
            http=ThreadingHTTPServer(('127.0.0.1',0),NavigationPage)
            threading.Thread(target=http.serve_forever,daemon=True).start()
            try:
                prefix='http://127.0.0.1:'+str(http.server_port)
                first=client.call('open',{'site':'web','url':prefix+'/one?ticket=synthetic-ticket'},scope)
                checks['native_url_completion_and_query_redaction']=first['status']=='ready' and first['site']=='web' and '/one' in first['execution']['page']['text'] and 'synthetic-ticket' not in json.dumps(first)
                page=first['execution']['page'];item=next(i for i in page['items'] if i['label']=='同页跳转')
                moved=client.call('propose',dict(site='web',snapshot_id=page['snapshot_id'],ref=item['ref'],operation='click'),scope)
                checks['native_same_document_history_setup']=moved['status']=='applied' and '历史位置 two' in moved['execution']['page']['text']
                same_back=client.call('navigate',dict(site='web',action='back'),scope)
                checks['native_same_document_back_ack']=same_back['status']=='ready' and '历史位置 one' in same_back['execution']['page']['text']
                same_forward=client.call('navigate',dict(site='web',action='forward'),scope)
                checks['native_same_document_forward_ack']=same_forward['status']=='ready' and '历史位置 two' in same_forward['execution']['page']['text']
                second=client.call('navigate',{'site':'web','action':'url','url':prefix+'/two'},scope)
                checks['native_url_same_session_no_window']=second['status']=='ready' and service.processes['default'] is process and service.status()['states'][0].get('visibility')=='hidden'
                back=client.call('navigate',{'site':'web','action':'back'},scope)
                checks['native_back_fresh_page']=back['status']=='ready' and '/one' in back['execution']['page']['text']
                forward=client.call('navigate',{'site':'web','action':'forward'},scope)
                checks['native_forward_fresh_page']=forward['status']=='ready' and '/two' in forward['execution']['page']['text']
                reload=client.call('navigate',{'site':'web','action':'reload'},scope)
                checks['native_reload_fresh_page']=reload['status']=='ready' and '/two' in reload['execution']['page']['text']
                none=client.call('navigate',{'site':'web','action':'forward'},scope)
                checks['native_no_history_explicit']=none['status']=='no_history' and not none['navigation']['can_go_forward']
            finally:http.shutdown();http.server_close()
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
