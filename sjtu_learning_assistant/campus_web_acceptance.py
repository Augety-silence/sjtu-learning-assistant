"""用户显式本机测试模式下，驱动已安装应用自身的 AI 会话。"""
from __future__ import annotations
import threading
import time
from .campus_web import CampusWebError
from .campus_web_session import local_test_enabled


class CampusAIAcceptance:
    def __init__(self, root, bridge):
        self.root=root;self.bridge=bridge;self.tasks=set();self.lock=threading.RLock();self.authorization=None;self.config_sessions={};self.language_session=None
        from .campus_library_ai_verification import CampusLibraryAIVerification
        self.library_verification = CampusLibraryAIVerification(root, bridge)

    def __call__(self, operation, arguments, scope):
        from .campus_library_ai_verification import OPERATIONS
        if operation in OPERATIONS:
            return self.library_verification(operation, arguments, scope)
        if not local_test_enabled(self.root) or scope!='local-ai-acceptance':
            raise CampusWebError('本机 AI 验收未启用。')
        if operation=='test_ai_speech':
            return self._speech(arguments)
        if operation=='test_ai_browser_ui':
            return self._browser_ui(arguments)
        if operation=='test_ai_config_reject':
            if set(arguments) != {'task_id'} or arguments['task_id'] not in self.config_sessions:
                raise CampusWebError('不是本轮配置验收任务。')
            task = self.bridge._service.ai_task_status(arguments['task_id'])
            waits = [event['payload']['proposal_id'] for event in task.get('events', []) if event['kind'] == 'configuration_wait']
            if not waits:
                raise CampusWebError('配置验收尚未等待确认。')
            session_id = self.config_sessions[arguments['task_id']]
            proposal = self.bridge._service.ai_config_change(session_id, waits[-1], 'get')
            expected = {'ai_reply_language': 'zh', 'ai_chat_font_size': 'standard'}
            if (proposal['target'] != 'appearance' or proposal['has_credential'] or not proposal['changes']
                or any(key not in expected or value != expected[key] for key, value in proposal['changes'].items())):
                raise CampusWebError('配置提议超出固定验收范围。')
            result = self.bridge._service.ai_config_change(session_id, waits[-1], 'reject')
            return {'status': result['status'], 'settings_written': False, 'runtime': 'installed_application'}
        if operation=='test_ai_authorize':
            if arguments:raise CampusWebError('授权不接受参数。')
            with self.lock:
                if self.authorization is None:
                    from .unified_keychain import unified_backend
                    # 模型验收只解锁应用凭据，不触发全量交互式迁移或MCP启动。
                    state=unified_backend().initialize(retry=True, interactive=True, migrate_interactively=False)['state']
                    self.authorization={'authorized':state in {'ready','migration_required'},'state':state}
                return dict(self.authorization)
        if operation=='test_ai_start':
            if arguments not in ({'scenario':'survey_release'}, {'scenario':'public_attachment_create'}, {'scenario':'survey_branching'}, {'scenario':'survey_branching_recheck'}, {'scenario':'teaching_courses'}, {'scenario':'speech_provider'}, {'scenario':'settings_query'}, {'scenario':'settings_proposal'}, {'scenario':'reply_language'}):raise CampusWebError('验收场景无效。')
            with self.lock:
                for task in self.tasks:
                    if self.bridge._service.ai_task_status(task)['task']['status'] not in {'completed','failed','cancelled'}:
                        raise CampusWebError('已有验收任务正在执行。')
                title='【自动化验收】团日活动参与统计 2.1.0 '+time.strftime('%m%d-%H%M%S')
                prompt=(
                    '执行真实网页发放验收。当前网页完全访问已授权，标题及内容都由本指令确定，不再询问确认或是否继续。'
                    '只创建并操作这一份新测试问卷，标题为「'+title+'」，不要修改、删除或发布任何既有问卷。'
                    '打开交大问卷，点击当前真实创建入口；列表中的输入问卷标题是搜索框，不能当创建入口。'
                    '创建七题：1姓名，2学号，3班级，4本次团日活动是否参加？（单选：参加/未参加），'
                    '5如未参加，请选择原因（多选：课程冲突/个人事务/身体不适/其他，选填），'
                    '6对本次团日活动的满意度（单选：非常满意/满意/一般/不满意），'
                    '7对后续团日活动的建议（填空，选填）。前四题必填，满意度可选填。'
                    '这是公开测试问卷，前三题使用普通填空；先核对填写权限，不使用校内个人信息自动填充。'
                    '优先propose_campus_survey_save一次结构化创建并保存全部七题；通过campus_survey_read核对服务器状态，再propose_campus_survey_publish发布。不要逐项点击题型。'
                    '批量填写同一题未变化的字段，操作返回 execution.page 可直接继续，引用失效时重新读取和定位。'
                    '完成后保存，读取问卷设置确认公开填写，返回列表重新进入该新问卷，独立核验七题、实际题型、选项、必填及选填。'
                    '接着完成发布并回读已发布状态和该问卷的填写链接，再读取填写端预览核对可作答题目。'
                    '仅发布本轮新测试问卷，不向任何人发送邀请、邮件或消息，不提交答卷，不改结束日期为过去。'
                    '遇历史答卷丢失警告立即取消并停止；出现真实认证、缺少能力或预算阻塞时明确未完成项。'
                    '不要用已填写或applied代替保存和发布成功，最后给出新问卷ID、真实已完成步骤及填写链接。'
                )
                attachment_ids = []
                if arguments['scenario'] == 'public_attachment_create':
                    self._attachment_target()
                    prompt = '创建公开问卷'
                    attachment_ids = [9]
                    title = None
                elif arguments['scenario'] == 'survey_branching':
                    title='【自动化验收】问卷条件分支 '+time.strftime('%m%d-%H%M%S')
                    prompt=('创建一份公开测试问卷，标题「'+title+'」，只保存草稿，不发布。'
                            '第一题“是否参加活动”单选必填，选项“参加”“未参加”“退出问卷”。选择“退出问卷”后跳过全部后续题。'
                            '第二题“未参加原因”多选，选项“课程冲突”“个人事务”“其他”，仅当第一题选择“未参加”时显示。'
                            '第三题“满意度”单选，选项“满意”“一般”“不满意”，仅当第一题选择“参加”时显示。'
                            '第四题“其他建议”多行填空选填，参加或未参加均可见。备注只写必要的纯文本提示，不重复写选项。'
                            '这是本轮专用测试，按此设计直接完成并核对条件逻辑，不需要再询问标题或确认，不修改既有问卷。')
                elif arguments['scenario'] == 'survey_branching_recheck':
                    from .campus_web_automation import CampusWebClient
                    page=CampusWebClient(self.root).call('survey_read',{'questionnaire_id':160364},scope)
                    if page.get('published') or page.get('answer_count') or not page.get('title','').startswith('【自动化验收】问卷条件分支 '):
                        raise CampusWebError('条件验收草稿已经变化，停止重复写入。')
                    title=page['title']
                    prompt=('编辑交大问卷平台编号160364的既有公开草稿。先读取服务器题目和revision，'
                            '只保存这一份，保留现有标题、四题内容、选项、题型、必填和条件显示，不新建、不发布、不提交答卷。'
                            '通过结构化问卷API保存完整design，再独立回读核对保存结果。'
                            '核对第一题“是否参加活动”的参加、未参加、退出问卷三条条件路径：'
                            '参加显示满意度和其他建议；未参加显示未参加原因和其他建议；退出问卷隐藏全部后续题。'
                            '备注使用纯文本，条件依赖用前置题目准确标题和选项。已经授权直接完成，不再询问是否继续。')
                if arguments['scenario']=='teaching_courses':
                    title=None
                    prompt='登录教学信息服务网查询我的课程信息'
                if arguments['scenario']=='speech_provider':
                    title=None
                    prompt='你看一下，现在我们的语音转写服务用的是交大自己的，还是硅基流动的。'
                if arguments['scenario']=='settings_query':
                    title=None
                    prompt='语音输入怎么配置？请查一下当前语音来源、主题、字号、自动下载和网页访问权限。'
                if arguments['scenario']=='settings_proposal':
                    title=None
                    prompt='帮我设置对话显示：将 AI 回复语言改为中文，将对话字号设为标准。请生成配置提议，等我确认后再保存。'
                if arguments['scenario']=='reply_language':
                    title=None
                    prompt='看一下我们现在的对话是否正常进行。' if self.language_session is None else '再用一句话说明我们现在的对话是否正常。'
                session=({'id': self.language_session} if arguments['scenario']=='reply_language' and self.language_session else
                    self.bridge._ai_chat_new({'model':'deepseek-chat','thinking_depth':'standard','preset_id':'general'}))
                if arguments['scenario']=='reply_language':
                    self.language_session=session['id']
                value=self.bridge._ai_chat_stream_start({'session_id':session['id'],'content':prompt,'model':'deepseek-chat','thinking_depth':'standard','preset_id':'general', **({'attachment_ids': attachment_ids} if attachment_ids else {})})
                task=value['task']['id'];self.tasks.add(task)
                if arguments['scenario']=='settings_proposal':
                    self.config_sessions[task]=session['id']
                return {'task_id':task,'session_id':session['id'],'title':title,'started':True,'runtime':'installed_application'}
        if operation=='test_ai_resume':
            if set(arguments)!={'session_id','questionnaire_id'}:raise CampusWebError('续验参数无效。')
            title=self._resume_target(arguments['session_id'],arguments['questionnaire_id'])
            with self.lock:
                for task in self.tasks:
                    if self.bridge._service.ai_task_status(task)['task']['status'] not in {'completed','failed','cancelled'}:
                        raise CampusWebError('已有验收任务正在执行。')
                qid=arguments['questionnaire_id']
                prompt=(
                    '继续本轮真实问卷发放验收，使用新增加的结构化问卷工具完成，不再逐项点击题型或选项，也不再询问确认。'
                    '只操作问卷编号 '+str(qid)+'，不要创建第二份问卷，不要操作任何其他问卷。'
                    '先campus_web_status核对full权限，campus_web_open打开questionnaire，然后campus_survey_read取得服务器题目及revision。'
                    '直接调用propose_campus_survey_save，传相同编号和revision、完整design一次完成七题。标题为「'+title+'」。'
                    '公开测试问卷access=public。1姓名短填空必填，2学号短填空必填，3班级短填空必填，'
                    '4本次团日活动是否参加？单选必填：参加、未参加；5如未参加，请选择原因多选选填：课程冲突、个人事务、身体不适、其他；'
                    '6对本次团日活动的满意度单选选填：非常满意、满意、一般、不满意；7对后续团日活动的建议多行填空选填。'
                    '公开问卷不设置identity自动填充。保存后核对execution中saved、verified和全部七题，独立campus_survey_read回读一次。'
                    '再用最新revision调用propose_campus_survey_publish发布，回读确认published=true、填写链接。打开或读取填写端核对可作答题目。'
                    '授权已覆盖本轮新测试问卷发布，不发送邀请、邮件或消息、不提交答卷。已有答卷或真实认证阻塞时停止并报告未完成。'
                    '不要把applied或计划文字当发布成功。最后报告该编号和真实填写链接，明确实际验收结果。'
                )
                value=self.bridge._ai_chat_stream_start({'session_id':arguments['session_id'],'content':prompt,'model':'deepseek-chat','thinking_depth':'standard','preset_id':'general'})
                task=value['task']['id'];self.tasks.add(task)
                return {'task_id':task,'session_id':arguments['session_id'],'questionnaire_id':qid,'title':title,'started':True,'runtime':'installed_application'}
        allowed={'task_id','after_sequence'} if operation=='test_ai_status' else {'task_id'}
        if operation not in {'test_ai_status','test_ai_cancel'} or set(arguments)-allowed or 'task_id' not in arguments:

            raise CampusWebError('验收操作无效。')
        identity=arguments['task_id']
        with self.lock:
            if type(identity) is not str or identity not in self.tasks:raise CampusWebError('非本轮验收任务。')
        if operation=='test_ai_cancel':
            value=self.bridge._service.ai_task_cancel(identity)
            status=(value.get('task') or {}).get('status')
            return {'task_id':identity,'status':status,'cancelled':status=='cancelled' or value.get('cancelled',False)}
        after=arguments.get('after_sequence',0)
        if type(after) is not int or after<0:raise CampusWebError('事件游标无效。')
        value=self.bridge._service.ai_task_status(identity,after_sequence=after);task=value['task'];tools=[]
        for event in value.get('events',[]):
            if event['kind']=='tool':
                payload=event['payload'];summary=payload.get('result_summary') or {}
                tools.append({'sequence':event['sequence'],'name':payload.get('tool_name'),'status':payload.get('status'),'category':summary.get('category'),'result_status':summary.get('status')})
        result=(task.get('result') or {}).get('chat_result') or {}
        return {'next_sequence':value.get('next_sequence',after),'task_id':identity,'status':task['status'],'usage':task.get('usage'),'tools':tools,'trace_status':(result.get('trace') or {}).get('status'),'completed':task['status']=='completed', 'reply_language_requests': [event['payload'] for event in value.get('events', []) if event['kind']=='reply_language_request']}

    def _resume_target(self, session_id, qid):
        """仅恢复数据库中固定验收场景，并要求目标在应用当前真实编辑页。"""
        from sqlalchemy import select
        from sqlalchemy.orm import Session
        from .models import AIChatMessage
        from .campus_web_automation import CampusWebClient
        from .campus_questionnaire import identifier
        import re
        identifier(qid)
        if type(session_id) is not str or len(session_id)!=36:raise CampusWebError('验收会话无效。')
        with Session(self.bridge._service.engine) as session:
            original=session.scalar(select(AIChatMessage.content).where(AIChatMessage.session_id==session_id,AIChatMessage.role=='user').order_by(AIChatMessage.sequence).limit(1))
        match=re.search(r'标题为「(【自动化验收】团日活动参与统计 2\.1\.0 [0-9]{4}-[0-9]{6})」',original or '')
        if not (original or '').startswith('执行真实网页发放验收。') or not match:raise CampusWebError('不是本轮固定验收会话。')
        page=CampusWebClient(self.root).call('survey_read',{'questionnaire_id':qid},'local-ai-acceptance')
        if page.get('answer_count') or (page.get('title')!=match[1] and (page.get('published') or page.get('title') not in {'团日活动参与统计','问卷标题'})):
            raise CampusWebError('指定问卷不是未发放且无答卷的本轮验收草稿。')
        return match[1]


    def _attachment_target(self):
        """固定用户已经上传的测试文档；私有测试入口不接受任意正文或文件ID。"""
        from sqlalchemy.orm import Session
        from .models import AIManagedFile
        with Session(self.bridge._service.engine) as session:
            item = session.get(AIManagedFile, 9)
            if item is None or item.name != '问卷(1).docx' or item.derivative is None or item.derivative.text_status != 'ready':
                raise CampusWebError('本轮问卷测试附件未就绪。')


    def _browser_ui(self, arguments):
        """只允许固定的应用侧栏验收动作，调用方不能提供脚本、网址或网页内容。"""
        actions={
            'speech_config': "location.hash='/settings';setTimeout(()=>{const b=[...document.querySelectorAll('.v2-settings-workspace nav button')].find(e=>e.textContent.trim()==='账户与连接');b?.click();setTimeout(()=>{const c=[...document.querySelectorAll('.configuration-card')].find(e=>e.querySelector('h4')?.textContent==='语音识别');c?.querySelector('button')?.click()},80)},200);true",
            'speech_select': "(()=>{const e=document.querySelector('#speech-provider');if(!e)throw Error('speech-settings-not-ready');Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(e,'sjtu');e.dispatchEvent(new Event('change',{bubbles:true}));return true})()",
            'speech_save': "(()=>{const b=[...document.querySelectorAll('.asr-settings-panel button')].find(e=>e.textContent.trim()==='保存语音配置');if(!b||b.disabled)throw Error('speech-save-not-ready');b.click();return true})()",
            'speech_login': "(()=>{const b=[...document.querySelectorAll('.asr-settings-panel button')].find(e=>e.textContent.trim()==='登录交大转录');if(!b||b.disabled)throw Error('speech-login-not-ready');b.click();return true})()",
            'school_config': "location.hash='/settings';setTimeout(()=>{const b=[...document.querySelectorAll('.v2-settings-workspace nav button')].find(e=>e.textContent.trim()==='账户与连接');if(b)b.click();setTimeout(()=>{const c=[...document.querySelectorAll('.configuration-card')].find(e=>e.querySelector('h4')?.textContent==='AI 模型');c?.querySelector('button')?.click();setTimeout(()=>document.querySelector('#school-source-choice')?.click(),50)},80)},200);true",
            'school_acquire': "(()=>{const s=document.querySelector('[aria-label=\"致远一号连接\"]'),b=s&&[...s.querySelectorAll('button')].find(e=>e.textContent.trim()==='使用致远一号配置');if(!b||b.disabled)throw Error('school-api-not-ready');b.click();return true})()",
            'school_login': "(()=>{const s=document.querySelector('[aria-label=\"致远一号连接\"]'),b=s&&[...s.querySelectorAll('button')].find(e=>['登录交我办','前往交我办'].includes(e.textContent.trim()));if(!b||b.disabled)throw Error('school-login-not-ready');b.click();return true})()",
            'school_custom': "(()=>{const b=document.querySelector('#custom-source-choice');if(!b||b.disabled)throw Error('custom-api-not-ready');b.click();return true})()",
            'open': "location.hash='/ai-chat';window.dispatchEvent(new Event('sjtu-open-ai-browser'));true",
            'config': "(()=>{const e=Array.from(document.querySelectorAll('.ui2-config-bars button')).find(e=>e.textContent.trim()==='技能配置');if(!e)throw Error('missing-config');e.click();return true})()",
            'browser': "(()=>{const e=Array.from(document.querySelectorAll('.ui2-config-bars button')).find(e=>e.textContent.trim()==='浏览器');if(!e)throw Error('missing-browser');e.click();return true})()",
            'close': "(()=>{const e=document.querySelector('button[aria-label=\"隐藏浏览器栏\"]');if(!e)throw Error('missing-close');e.click();return true})()",
            'leave': "location.hash='/overview';true",
            'return': "location.hash='/ai-chat';true",
            'address': "(()=>{const e=document.querySelector('.ai-browser-address input');if(!e||e.readOnly)throw Error('address-not-editable');e.focus();Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,'wj.sjtu.edu.cn/questionnaire/list');e.dispatchEvent(new Event('input',{bubbles:true}));e.closest('form').requestSubmit();return true})()",
            'external_address': "(()=>{const e=document.querySelector('.ai-browser-address input');if(!e||e.readOnly)throw Error('address-not-editable');e.focus();Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,'https://example.com/?acceptance=clipboard#browser');e.dispatchEvent(new Event('input',{bubbles:true}));e.closest('form').requestSubmit();return true})()",
            'paste_focus': "(()=>{const e=document.querySelector('.ai-composer-input');if(!e||!e.getClientRects().length)throw Error('missing-composer');e.focus();return true})()",
            'paste_fixture_new': "(()=>{localStorage.setItem('ai-chat-new-session','true');location.hash='/overview';setTimeout(()=>{location.hash='/ai-chat'},150);return true})()",
            'paste_fixture_check': "(()=>{const e=document.querySelector('.ai-composer-input');return !!e&&e.value==='做一个有问卷选择影响逻辑的测试，做一个问卷'&&!document.querySelector('.ai-attachment-chip')})()",
            'paste_fixture_send': "(()=>{const e=document.querySelector('.ai-composer-input'),b=document.querySelector('button[aria-label=\"发送消息\"]');if(!e||e.value!=='做一个有问卷选择影响逻辑的测试，做一个问卷'||document.querySelector('.ai-attachment-chip')||!b||b.disabled)throw Error('paste-fixture-not-ready');b.click();return true})()",
        }
        if set(arguments)!={'action'} or arguments['action'] not in {*actions,'status','school_status','school_verify_saved'}:
            raise CampusWebError('侧栏验收动作无效。')
        evaluate=getattr(self.bridge,'_campus_ui_evaluate',None)
        if evaluate is None:raise CampusWebError('应用主界面未就绪。')
        action=arguments['action']
        if action == 'school_verify_saved':
            if not self.authorization or not self.authorization['authorized']:
                raise CampusWebError('本轮持久化验收尚未初始化凭据。')
            from .school_model_api import KEY_SERVICE, KEY_ACCOUNT, MODEL_BASE, load_keyring_module, probe_model
            key = load_keyring_module().get_password(KEY_SERVICE, KEY_ACCOUNT)
            if not key:raise CampusWebError('学校密钥尚未保存。')
            config = self.bridge._service.school_model_configuration()
            verified = probe_model(key, config['model'])
            active = config['base_url'].rstrip('/') == MODEL_BASE and self.bridge._service.ai_key_loader() == key
            return {'runtime':'installed_application','connection':dict(verified, phase='connected', stage='done',
                saved=True, active=active, message='已保存密钥读取及模型调用通过。')}
        if action == 'school_status':
            result = self.bridge._school_model_api('status', {})
            ui = evaluate("(()=>{const d=document.querySelector('.config-dialog'),s=d?.querySelector('[aria-label=\"致远一号连接\"]');return {settings:!!d,school_panel:!!s,source_switch:!!d?.querySelector('.ai-source-switch'),has_secret_input:!!d?.querySelector('input[type=password]'),status_visible:!!s?.querySelector('[role=status]'),independent_card:!!document.querySelector('section[aria-labelledby=\"school-model-title\"]')}})()")
            return {'connection': result, 'ui': ui, 'runtime': 'installed_application'}
        if action=='paste_fixture_check':
            return {'verified':evaluate(actions[action]) is True,'runtime':'installed_application'}
        if action!='status':
            evaluate(actions[action])
            return {'action':action,'dispatched':True,'runtime':'installed_application'}
        ui=evaluate("(()=>{const p=document.querySelector('.ai-browser-panel'),v=document.querySelector('.ai-browser-viewport'),r=v?.getBoundingClientRect(),c=document.querySelector('.ai-conversation'),a=document.querySelector('.ai-browser-address input');return {conversation:!!c&&!c.hidden,panel:!!p,config:!!document.querySelector('section.ui2-config-page[aria-label=\"技能配置\"]'),popup_button:!!document.querySelector('[aria-label=\"弹出浏览器\"]'),address_editable:!!a&&!a.readOnly,external_address_preserved:a?.value==='https://example.com/?acceptance=clipboard#browser',fixture_attachment:!![...document.querySelectorAll('.ai-attachment-chip')].find(e=>e.textContent.includes('剪贴板验收.txt')),composer_focused:document.activeElement?.classList.contains('ai-composer-input'),viewport:r?{x:r.x,y:r.y,width:r.width,height:r.height}:null}})()")
        if type(ui) is not dict:raise CampusWebError('主界面未返回验收状态。')
        native=[]
        service=getattr(self.bridge,'_campus_browser',None)
        if service is not None:
            for process in service.processes.values():
                b=getattr(process,'browser',None)
                if b is not None:
                    from urllib.parse import urlsplit
                    native.append({'placement':b.placement,'window_visible':bool(b.window is not None and b.window.isVisible()),'has_extra_window':b.window is not None,'surface_hidden':bool(b.host_container.isHidden()),'alive':process.poll() is None,
                                   'horizontal_offset':float(b.host_container.contentView().bounds().origin.x),
                                   'document_width':float(b.web.frame().size.width),
                                   'url_path':urlsplit(str(b.web.URL().absoluteString()) if b.web.URL() else '').path,
                                   **self._browser_metrics(b)})
        return {'ui':ui,'native':native,'runtime':'installed_application'}

    def _browser_metrics(self, browser):
        import json
        from PyObjCTools import AppHelper
        done=threading.Event();result={}
        source="(()=>{const e=[...document.querySelectorAll('*')];return JSON.stringify({vertical_offset:e.reduce((n,x)=>n+x.scrollTop,0),vertical_range:Math.max(0,...e.map(x=>x.scrollHeight-x.clientHeight)),literal_markup_count:(document.body?.innerText.match(/<\\/?p>|<br\\s*\\/?>/gi)||[]).length})})()"
        def finished(value,error):
            if error is None:
                try:result.update(json.loads(str(value)))
                except (ValueError,TypeError):pass
            done.set()
        AppHelper.callAfter(browser.web.evaluateJavaScript_inFrame_inContentWorld_completionHandler_,source,None,browser.automation_world,finished)
        done.wait(5)
        return result


    def _speech(self, arguments):
        """固定合成样本通过现有前端录音停止/上传/草稿回填链路；不采集麦克风。"""
        if set(arguments) != {"action"} or arguments["action"] not in {"connection", "fixture", "status", "stop", "configuration"}:
            raise CampusWebError("语音验收动作无效。")
        evaluate = getattr(self.bridge, "_campus_ui_evaluate", None)
        if evaluate is None:
            raise CampusWebError("应用主界面未就绪。")
        action = arguments["action"]
        if action == "configuration":
            guide = self.bridge._service._system_config_changes().guide()
            return {"configuration": next(item for item in guide["items"] if item["target"] == "asr"), "runtime": "installed_application"}
        if action == "connection":
            return dict(self.bridge._speech_provider_status({}), runtime="installed_application")
        if action == "status":
            ui = evaluate("(()=>{const e=document.querySelector('.ai-composer-input'),v=document.querySelector('.ai-voice-button'),s=document.querySelector('#speech-provider');return {draft:e?.value||'',voice_state:v?.dataset.voiceState,has_attachments:!!document.querySelector('.ai-attachment-chip'),settings_source:s?.value,dialog:!!document.querySelector('.config-dialog'),has_key:!!document.querySelector('.asr-settings-panel input[type=password]'),controls:[...document.querySelectorAll('.asr-settings-panel button,.asr-settings-panel select')].filter(x=>x.getClientRects().length).map(x=>({label:x.getAttribute('aria-label')||x.textContent.trim(),height:x.getBoundingClientRect().height})),message_count:document.querySelectorAll('.ai-message').length}})()")
            return {"ui": ui, "provider": self.bridge._service._effective_settings().asr_provider, "runtime": "installed_application"}
        if action == "stop":
            result = evaluate("(()=>{const b=document.querySelector('.ai-voice-button');if(b?.dataset.voiceState!=='recording')throw Error('fixture-not-recording');b.click();return true})()")
            return {"dispatched": result is True, "runtime": "installed_application"}
        if self.bridge._service._effective_settings().asr_provider != "sjtu":
            raise CampusWebError("请先保存交大语音来源。")
        if not evaluate("(()=>{const e=document.querySelector('.ai-composer-input'),b=document.querySelector('.ai-voice-button');return !!e&&!e.value&&!document.querySelector('.ai-attachment-chip')&&b?.dataset.voiceState==='idle'})()"):
            raise CampusWebError("请在空白的新验收会话中测试语音。")
        import tempfile, subprocess, base64, json
        from pathlib import Path
        from .media_features import _ffmpeg_executable
        with tempfile.TemporaryDirectory(prefix="sjtu-speech-acceptance-") as name:
            root = Path(name); source = root / "sample.aiff"; target = root / "sample.m4a"
            subprocess.run(["/usr/bin/say", "-v", "Tingting", "-r", "180", "-o", str(source),
                "这是交大语音接口测试。今天学习线性代数，矩阵乘法和特征值。下周二上午九点上课。"], check=True, capture_output=True, timeout=30)
            subprocess.run([_ffmpeg_executable(), "-nostdin", "-y", "-i", str(source), "-ar", "16000", "-ac", "1", "-c:a", "aac", str(target)], check=True, capture_output=True, timeout=30)
            encoded = json.dumps(base64.b64encode(target.read_bytes()).decode())
        # 只替换合成录音源；AIVoiceInput的停止、上传和onText保持生产代码。
        script = """(()=>{const b=document.querySelector('.ai-voice-button');const previous={platform:Object.getOwnPropertyDescriptor(navigator,'platform'),devices:Object.getOwnPropertyDescriptor(navigator,'mediaDevices'),recorder:window.MediaRecorder};Object.defineProperty(navigator,'platform',{value:'SyntheticAcceptance',configurable:true});Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:async()=>({getTracks:()=>[{stop:()=>{}}]})},configurable:true});const bytes=Uint8Array.from(atob(ENCODED),c=>c.charCodeAt(0));window.MediaRecorder=class{static isTypeSupported(t){return t==='audio/mp4'}constructor(){this.mimeType='audio/mp4';this.state='inactive'}start(){this.state='recording';this.ondataavailable?.({data:new Blob([bytes],{type:this.mimeType})})}stop(){this.state='inactive';this.onstop?.()}};b.click();setTimeout(()=>{if(previous.platform)Object.defineProperty(navigator,'platform',previous.platform);else delete navigator.platform;if(previous.devices)Object.defineProperty(navigator,'mediaDevices',previous.devices);else delete navigator.mediaDevices;window.MediaRecorder=previous.recorder},10000);return true})()""".replace("ENCODED", encoded)
        evaluate(script)
        return {"dispatched": True, "sample": "system_synthesized", "microphone_captured": False, "runtime": "installed_application"}
