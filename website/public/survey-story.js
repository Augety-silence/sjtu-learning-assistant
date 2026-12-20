/* 按实录时间重建问卷会话；界面由真实 DOM 构成，问卷由独立预览模块承载。 */
(function () {
  'use strict';
  if (window.__SJTU_SURVEY_STORY__) window.__SJTU_SURVEY_STORY__.cleanup();
  var source = document.currentScript, base = new URL('.', source && source.src || document.baseURI);
  var DURATION = 302.715, PLAY_DURATION = 30, DEFAULT_SPEED = DURATION / PLAY_DURATION, WIDTH = 1960, HEIGHT = 1248;
  var PROMPT = '请根据下面的问卷内容，在交大问卷平台新建并发布问卷，整理好排版，并按题意处理跳题';
  var FILE = 'questionnaire-offline_问卷内容与自然语言命令.docx';
  var TITLE = '上海高校咖啡消费与校园学期卡调研问卷';
  var FILL = 'https://wj.sjtu.edu.cn/q/5rTAhgfJ', EDIT = 'https://wj.sjtu.edu.cn/questionnaire/edit/163060';
  var CHAPTERS = [[0,'附件与指令'],[2,'发送与读取'],[10,'解析问卷'],[150,'确认会话'],[205,'保存问卷'],[211,'发布问卷'],[245,'生成结果'],[284,'查看填写链接'],[292,'应用内浏览器'],[296,'扩大与滚动问卷']];
  var TOOLS = [[2,'campus_web_status','命中 1 项','预检索'],[2,'campus_web_open','命中 1 项','预检索'],[2,'检索 AI 附件 本轮附件','命中 1 项','预检索'],[8,'读取附件正文 附件 #14','已读取正文','模型调用'],[150,'campus_web_status','命中 1 项','模型调用'],[205,'propose_campus_survey_save','命中 1 项 · 1.0 秒','模型调用'],[211,'propose_campus_survey_publish','命中 1 项 · 0.2 秒','模型调用']];
  var host = null, root = null, ui = {}, listeners = [], raf = null, lastTick = 0, observer = null, resizer = null;
  var closed = true, active = false, visible = true, playing = false, time = 0, speed = DEFAULT_SPEED, scale = 1, phase = -1, attached = true;
  var panelOpen = false, panelWidth = 596, surveyMount = null, surveyLoading = false, loadToken = 0, error = '', instance = 0, autoPanelShown = false;
  var reduced = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
  var dependency = null;
  function el(tag, cls, text) { var node = document.createElement(tag); if (cls) node.className = cls; if (text !== undefined) node.textContent = text; return node; }
  function on(target, event, handler, options) { target.addEventListener(event, handler, options); listeners.push(function () { target.removeEventListener(event, handler, options); }); }
  function btn(text, fn, cls) { var node = el('button', cls || 'ss-button', text); node.type = 'button'; on(node, 'click', fn); return node; }
  function icon(name) {
    var paths = { book:'M3 4h7l2 2 2-2h7v15h-7l-2 2-2-2H3z M12 6v15 M6 9h3 M15 9h3', globe:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18 M3 12h18 M12 3c5 6 5 12 0 18 M12 3c-5 6-5 12 0 18', file:'M6 3h8l4 4v14H6z M14 3v5h4 M9 12h6 M9 16h6', folder:'M3 6h7l2 3h9v11H3z', check:'M4 12a8 8 0 1 0 16 0 8 8 0 0 0-16 0 M8 12l3 3 5-6', plus:'M12 4v16 M4 12h16', arrow:'M12 19V5 M6 11l6-6 6 6', copy:'M8 8h12v12H8z M4 16V4h12', wrench:'M14 4a5 5 0 0 0-6 6l-5 7 4 4 7-7a5 5 0 0 0 6-6l-4 3-3-3z', close:'M5 5l14 14 M19 5L5 19', panel:'M4 4h16v16H4z M14 4v16 M10 9l-3 3 3 3', shield:'M12 3l8 3v7c0 5-8 8-8 8s-8-3-8-8V6z M8 11l3 3 5-6', settings:'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8 M12 2v3 M12 19v3 M2 12h3 M19 12h3 M5 5l2 2 M17 17l2 2 M5 19l2-2 M17 7l2-2', wave:'M3 12h3l2-8 4 16 3-12 2 4h4', back:'M18 12H5 M10 6l-6 6 6 6' };
    var svg = document.createElementNS('http://www.w3.org/2000/svg','svg'); svg.setAttribute('viewBox','0 0 24 24'); svg.setAttribute('aria-hidden','true'); svg.setAttribute('fill','none'); svg.setAttribute('stroke','currentColor'); svg.setAttribute('stroke-width','1.6'); svg.setAttribute('stroke-linecap','round'); svg.setAttribute('stroke-linejoin','round'); var path = document.createElementNS('http://www.w3.org/2000/svg','path'); path.setAttribute('d',paths[name] || paths.file); svg.append(path); return svg;
  }
  function labeled(text, name, fn, cls) { var node = btn('',fn,cls); node.append(icon(name),el('span','',text)); return node; }
  function stamp(value) { var n = Math.max(0,Math.floor(value)); return String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0'); }
  function chapter() { var i = 0; while (i < CHAPTERS.length-1 && time >= CHAPTERS[i+1][0]) i++; return i; }
  function getPhase() { return time < 2 ? 0 : time < 8 ? 1 : time < 150 ? 2 : time < 205 ? 3 : time < 211 ? 4 : time < 245 ? 5 : time < 277 ? 6 : 7; }
  function snapshot() { return {ready:!!root&&!closed,playing:playing,time:Number((time/speed).toFixed(3)),duration:PLAY_DURATION,sourceTime:Number(time.toFixed(3)),sourceDuration:DURATION,speed:speed,chapter:CHAPTERS[chapter()][1],phase:getPhase(),toolCount:TOOLS.filter(function(t){return time>=t[0];}).length,panelOpen:panelOpen,panelWidth:panelWidth,surveyReady:!!surveyMount,error:error||null}; }
  function status(text) { if (ui.status) ui.status.textContent = text; }
  function closeInfo(){if(ui.info)ui.info.remove();ui.info=null;}
  function showInfo(title,body){if(closed)return;pause();closeInfo();var view=el('section','ss-info');view.setAttribute('aria-label',title);var heading=el('header','ss-info-header');heading.append(el('h2','',title),btn('返回会话',closeInfo,'ss-info-close'));view.append(heading,body);ui.center.append(view);ui.info=view;}
  async function showSummary(){if(closed)return;var currentRoot=root,body=el('div','ss-info-body');body.append(paragraph('正在读取问卷内容…'));showInfo('问卷内容提要',body);try{await ensureSurvey();if(closed||root!==currentRoot)return;var data=window.__SJTU_SURVEY_DATA__;if(!data||!data.questions)throw new Error('问卷内容暂未准备好。');body.replaceChildren(el('h3','',data.title),paragraph('来自已核验的公开填写页 · 共 '+data.question_count+' 题'));var list=el('ol','ss-question-outline');data.questions.forEach(function(item){var row=el('li');row.append(el('strong','',item.title));if(item.description)row.append(el('p','',item.description));list.append(row);});body.append(list);}catch(failure){if(!closed&&root===currentRoot)body.replaceChildren(paragraph(failure.message||'问卷内容无法打开。'),btn('重试',showSummary));}}
  function showTools(){var body=el('div','ss-info-body');body.append(paragraph('原流程共 7 个工具调用，可展开查看。'));TOOLS.forEach(function(_,index){body.append(toolNode(index));});showInfo('本次问卷流程的工具调用',body);}
  function viewHistory(title){var body=el('div','ss-info-body');body.append(paragraph('原录屏中的最近会话标题：'+title),btn('返回当前问卷',function(){closeInfo();pause();seek(277);}));showInfo('最近会话',body);}
  function stop() { if (raf !== null) window.cancelAnimationFrame(raf); raf = null; lastTick = 0; }
  function pause() { playing = false; stop(); if (!closed) updateControls(); return snapshot(); }
  function schedule() { if (closed || !playing || !active || !visible || document.hidden) { stop(); return; } if (raf === null) raf = window.requestAnimationFrame(tick); }
  function play() { if (closed) return; active = true; if (time >= DURATION) restart(false); playing = true; lastTick = 0; schedule(); updateControls(); }
  function tick(now) { raf = null; if (closed || !playing || !active || !visible || document.hidden) { stop(); return; } var delta = lastTick ? Math.max(0,(now-lastTick)/1000) : 0; lastTick = now; time = Math.min(DURATION,time+delta*speed); render(); if(time>=292&&!autoPanelShown){autoPanelShown=true;openPanel(true);} if(time>=296&&panelOpen)setPanelWidth(820); if (time >= DURATION) pause(); else schedule(); }
  function seek(value) { if (closed) return; time = Math.max(0,Math.min(DURATION,Number(value)||0)); lastTick = 0; render(); }
  // 任务只准备其对应画面；完成判定由宿主在真实操作后处理。
  function prepareTask(index, options) {
    if(closed||!Number.isInteger(index)||index<0||index>2||options&&options.signal&&options.signal.aborted)return false;
    pause();closeInfo();closePanel();
    if(index===0)attached=true;
    phase=-1;seek(index===0?0:277);
    if(index===1) {
      ui.activity.open=true;
      [5,6].forEach(function(tool){var item=ui.activityBody.querySelector('[data-tool="'+tool+'"] .ss-tool');if(item)item.open=true;});
      var target=ui.activityBody.querySelector('[data-tool="5"]');
      if(target)ui.activityBody.scrollTop=Math.max(0,target.offsetTop-ui.activityBody.offsetTop);
    }
    return snapshot();
  }
  function restart(auto) { if (closed) return; pause(); closeInfo(); time = 0; phase = -1; attached = true; autoPanelShown = false; closePanel(); render(); status('完整流程约 30 秒，点击填写链接可暂停并试填问卷。'); if (auto) play(); }
  function updateControls() { if (!ui.play) return; ui.play.textContent = playing?'暂停':'播放'; ui.play.setAttribute('aria-label',playing?'暂停演示':'播放演示'); root.dataset.playing=String(playing); }
  function measure() { if (!root || closed) return; var rect = ui.viewport.getBoundingClientRect(); scale = Math.max(.05,Math.min(rect.width/WIDTH,rect.height/HEIGHT)); ui.holder.style.width=rect.width+'px';ui.holder.style.height=rect.height+'px';ui.app.style.width=rect.width/scale+'px';ui.app.style.height=rect.height/scale+'px';ui.app.style.transform='scale('+scale+')'; }
  function toolNode(index) {
    var item = TOOLS[index], details = el('details','ss-tool'), summary = el('summary','ss-tool-summary');
    summary.append(icon(index===3?'file':index===2?'copy':'wrench')); var text = el('span','ss-tool-text'); text.append(el('span','ss-tool-name',item[1]),el('span','ss-tool-meta',item[2])); summary.append(text,el('span','ss-tool-source',item[3]),el('span','ss-chevron','›')); details.append(summary);
    var description = index===3?'已读取正文 · '+FILE:index===5?'问卷保存调用 · 原流程用时 1.0 秒':index===6?'问卷发布调用 · 原流程用时 0.2 秒':item[1]+' · '+item[2]; details.append(el('p','ss-tool-detail',description)); return details;
  }
  function paragraph(text) { return el('p','ss-response-paragraph',text); }
  function resultNode() {
    var result = el('div','ss-result'); result.append(paragraph('问卷已成功创建并发布。'));
    var title=el('h2','ss-result-title');title.append(icon('check'),el('span','','问卷已创建并发布'));result.append(title);
    result.append(paragraph('问卷编号：163060  标题：'+TITLE+'  填写权限：公开（无需登录）'));
    var heading=el('h3','ss-result-heading');heading.append(icon('file'),el('span','','发布信息'));result.append(heading);
    var fillRow=el('p','ss-result-link'),fill=el('a','ss-fill-link',FILL);fill.href=FILL;on(fill,'click',function(event){event.preventDefault();openPanel();});fillRow.append(el('strong','','填写链接：'),fill);result.append(fillRow);
    var editRow=el('p','ss-result-link'),edit=el('a','',EDIT);edit.href=EDIT;edit.setAttribute('aria-label','复制原录制的问卷编辑地址');on(edit,'click',function(event){event.preventDefault();if(navigator.clipboard&&typeof navigator.clipboard.writeText==='function')navigator.clipboard.writeText(EDIT).then(function(){status('已复制原录制的问卷编辑地址。');}).catch(function(){status('复制未成功，可选择并复制此处的编辑地址。');});else status('可选择并复制此处的编辑地址。');});editRow.append(el('strong','','编辑链接：'),edit);result.append(editRow);
    var structure=el('h3','ss-result-heading');structure.append(icon('file'),el('span','','问卷结构（共 22 题）'));result.append(structure,el('h4','','基础信息（数字校验题）'),paragraph('每月生活费预算（元）— 整百金额校验'),paragraph('未来120天预计在校天数（天）— 0至120整数校验'),el('h4','','瑞幸消费情况（含跳题）'),paragraph('3. 近30天瑞幸咖啡消费杯数（单选：0/1/2/3/4杯及以上）'),paragraph('4. 如选“4杯及以上”，填写准确杯数（≥4校验）— 仅选“4杯及以上”时显示'),paragraph('5. 是否购买并饮用其他品牌咖啡（是/否）'),paragraph('6. 如选“是”，填写其他品牌合计杯数 — 仅选“是”时显示'),paragraph('7. 近30天瑞幸每杯平均实付价（元/杯）— 仅瑞幸消费非0杯时显示'));
    return result;
  }
  function buildActivity(current) {
    ui.activityBody.replaceChildren();
    for(var i=0;i<TOOLS.length;i++) {
      if(time<TOOLS[i][0])continue;
      var anchor=el('div','ss-tool-block');anchor.dataset.tool=String(i);anchor.append(toolNode(i));ui.activityBody.append(anchor);
      if(i===3&&current>=2) {
        anchor.append(paragraph(current===2?'我已读取完整问卷内容。现在开始新建并发布问卷，按题意处理跳题逻辑。':'我已读取完整问卷内容。现在开始新建并发布问卷。先确认会话状态。'));
        if(current===2)anchor.append(paragraph('问卷结构设计如下：'),paragraph('基本信息题（所有受访者）：'),paragraph('每月生活费预算（短'));
      }
      if(i===4)anchor.append(paragraph('会话已就绪。现在根据附件内容新建并发布问卷。我将完整构建问卷设计，包含所有题目、选项、数字校验和跳题逻辑。'));
      if(i===5&&current>=5)anchor.append(paragraph('问卷已保存成功（编号 163060，saved=true，verified=true）。现在发布问卷。'));
    }
    if(current===6){ui.stream=el('div','ss-stream');ui.activityBody.append(ui.stream);}
    ui.wait=el('p','ss-wait');ui.wait.append(el('span','ss-spinner'),el('span','ss-wait-text'));ui.activityBody.append(ui.wait);
    var targetIndex=current===1?0:current===2||current===3?3:current===4?4:current>=5?5:0;
    var target=ui.activityBody.querySelector('[data-tool="'+targetIndex+'"]');if(target)ui.activityBody.scrollTop=Math.max(0,target.offsetTop-ui.activityBody.offsetTop);
  }
  function render() {
    if(closed)return;var current=getPhase(),changed=current!==phase;
    if(changed) {
      phase=current;ui.welcome.hidden=current!==0;ui.conversation.hidden=current===0;ui.app.dataset.phase=String(current);ui.attachment.hidden=current!==0||!attached;ui.input.value=current===0?PROMPT:'';ui.headerTitle.textContent=current===7?PROMPT:'新对话';ui.send.disabled=current!==0||!attached;ui.result.hidden=current!==7;
      ui.activity.open=current!==7;ui.activityBody.hidden=false;
      if(current>0)buildActivity(current);
      if(current===7){ui.messages.scrollTop=Math.max(0,ui.assistant.offsetTop-ui.messages.offsetTop-20);status('问卷已完成，点击填写链接即可打开右侧问卷并试填。');}
      else if(current===0)ui.messages.scrollTop=0;
    }
    var count=TOOLS.filter(function(item){return time>=item[0];}).length;
    ui.execution.textContent=current===7?'已完成 · 7 个工具调用':'正在执行 · 已用 '+Math.floor(Math.max(0,time-2)/speed)+' 秒 · '+count+' 个工具调用';
    ui.executionIcon.className=current===7?'ss-execution-complete':'ss-spinner';ui.executionIcon.replaceChildren();if(current===7)ui.executionIcon.append(icon('check'));
    if(ui.wait&&current>0&&current<7){var waitText=current===1?'正在请求模型…':current===2?'正在等待模型响应（第 2 步）· 已等待 '+Math.floor(Math.max(0,time-4)/speed)+' 秒':current===4?'正在请求模型（第 4 步）…':current>=5?'正在等待模型响应（第 5 步）· 已等待 '+Math.floor(Math.max(0,time-210)/speed)+' 秒':'正在请求模型…';ui.wait.lastChild.textContent=waitText;}
    if(ui.stream&&current===6){var full='问卷已成功创建并发布。\n\n问卷已创建并发布\n问卷编号：163060  标题：'+TITLE+'  填写权限：公开（无需登录）\n\n发布信息\n填写链接：'+FILL+'\n编辑链接：'+EDIT+'\n\n问卷结构（共 22 题）';var progress=Math.min(1,Math.max(0,(time-245)/32));var content=full.slice(0,Math.max(12,Math.floor(progress*full.length)));if(ui.stream.textContent!==content)ui.stream.textContent=content;}
    updateControls();
  }
  function asset(name) { return new URL(name,base).href; }
  function loadScript(name) { return new Promise(function(resolve,reject){var existing=document.querySelector('script[data-survey-story-dependency="'+name+'"]');if(existing){if(existing.dataset.loaded==='true'){resolve();return;}existing.addEventListener('load',resolve,{once:true});existing.addEventListener('error',reject,{once:true});return;}var script=el('script');script.src=asset(name);script.dataset.surveyStoryDependency=name;script.onload=function(){script.dataset.loaded='true';resolve();};script.onerror=function(){script.remove();reject(new Error('问卷预览加载失败，请重试。'));};document.head.append(script);}); }
  async function ensureSurvey() {
    var styleLink=document.querySelector('link[data-survey-story-style]');if(!styleLink){styleLink=el('link');styleLink.rel='stylesheet';styleLink.href=asset('survey-preview.css');styleLink.dataset.surveyStoryStyle='';document.head.append(styleLink);}
    if(window.__SJTU_SURVEY_PREVIEW__)return window.__SJTU_SURVEY_PREVIEW__;
    if(!dependency){dependency=(async function(){var link=document.querySelector('link[data-survey-story-style]');if(!link){link=el('link');link.rel='stylesheet';link.href=asset('survey-preview.css');link.dataset.surveyStoryStyle='';document.head.append(link);}await loadScript('survey-data.js');await loadScript('survey-preview.js');if(!window.__SJTU_SURVEY_PREVIEW__)throw new Error('问卷预览尚未准备好。');return window.__SJTU_SURVEY_PREVIEW__;})().catch(function(failure){dependency=null;throw failure;});}
    return dependency;
  }
  async function openPanel(automatic) {
    if(closed)return;if(automatic!==true)pause();panelOpen=true;ui.browser.hidden=false;ui.splitter.hidden=false;ui.app.dataset.panel='true';ui.browserButton.classList.add('ss-selected');ui.browser.style.width=panelWidth+'px';
    status('右侧为可填写的问卷。可拖动分隔线扩大，也可关闭后继续会话。');
    if(surveyMount||surveyLoading)return;
    surveyLoading=true;error='';var token=++loadToken;ui.surveyHost.replaceChildren(el('p','ss-loading','正在打开问卷…'));
    try{var module=await ensureSurvey();if(closed||token!==loadToken)return;ui.surveyHost.replaceChildren();surveyMount=module.mount(ui.surveyHost,{embedded:true});if(!surveyMount)throw new Error('问卷无法打开，请重试。');surveyLoading=false;}
    catch(failure){if(closed||token!==loadToken)return;surveyLoading=false;error=failure.message||'问卷无法打开。';ui.surveyHost.replaceChildren(el('p','ss-loading',error),btn('重新打开问卷',openPanel));status(error);}
  }
  function closePanel() { if(closed)return;panelOpen=false;ui.browser.hidden=true;ui.splitter.hidden=true;ui.app.dataset.panel='false';ui.browserButton.classList.remove('ss-selected'); }
  function setPanelWidth(value) {panelWidth=Math.max(440,Math.min(1180,value));if(ui.browser)ui.browser.style.width=panelWidth+'px';if(ui.splitter)ui.splitter.setAttribute('aria-valuenow',String(Math.round(panelWidth)));}
  function mount(container) {
    if(!container||!container.appendChild)return false;if(!closed&&container===host&&root&&root.isConnected)return api;cleanup();host=container;closed=false;active=false;visible=true;playing=false;time=0;speed=DEFAULT_SPEED;autoPanelShown=false;phase=-1;attached=true;panelOpen=false;panelWidth=596;error='';instance++;
    root=el('section','survey-story');root.setAttribute('aria-label','问卷创建与填写的网页演示');ui.viewport=el('div','ss-viewport');ui.holder=el('div','ss-holder');ui.app=el('div','ss-app');ui.app.dataset.panel='false';
    var chrome=el('div','ss-chrome');chrome.setAttribute('aria-hidden','true');chrome.append(el('span'),el('span'),el('span'));ui.app.append(chrome);
    var workspace=el('div','ss-workspace'),sidebar=el('aside','ss-sidebar');sidebar.setAttribute('aria-label','应用导航');var brand=el('div','ss-brand');brand.append(icon('book'));var brandText=el('div');brandText.append(el('strong','','SJTU'),el('span','','学习助手'));brand.append(brandText);sidebar.append(brand);
    var start=el('div','ss-start');start.append(labeled('工作台','back',function(){restart(false);},'ss-nav-button'),labeled('新对话','plus',function(){restart(false);},'ss-new'));sidebar.append(start);
    var agent=labeled('综合助手','wave',function(){ui.agentMenu.hidden=!ui.agentMenu.hidden;agent.setAttribute('aria-expanded',String(!ui.agentMenu.hidden));},'ss-agent');agent.setAttribute('aria-expanded','false');agent.append(el('span','ss-nav-chevron','⌄'));sidebar.append(agent);ui.agentMenu=el('div','ss-agent-menu');ui.agentMenu.hidden=true;ui.agentMenu.append(btn('综合助手 · 当前',function(){ui.agentMenu.hidden=true;agent.setAttribute('aria-expanded','false');}));sidebar.append(ui.agentMenu);
    ui.browserButton=labeled('浏览器','globe',function(){if(time>=277||surveyMount)openPanel();else status('完成问卷后，可点击填写链接打开应用内浏览器。');},'ss-nav-button');ui.browserButton.append(el('span','ss-nav-chevron','›'));sidebar.append(ui.browserButton);
    [['技能配置','book'],['MCP 服务','file'],['工作区','folder']].forEach(function(item){var node=labeled(item[0],item[1],function(){item[0]==='工作区'?showSummary():showTools();},'ss-nav-button');node.append(el('span','ss-nav-chevron','›'));sidebar.append(node);});
    sidebar.append(labeled('全部任务','check',function(){closeInfo();pause();if(time<2)seek(2);ui.activity.open=true;ui.messages.scrollTop=Math.max(0,ui.assistant.offsetTop-ui.messages.offsetTop);},'ss-nav-button ss-tasks'),el('div','ss-recent-label','最近会话                         8'));
    ['请根据下面的问…','制作问卷，公开…','中宏要提问几次…','制作问卷，公开的','帮我做一份问卷…','LLM wiki索引，…','水源关于高数复…','水源关于高数复…'].forEach(function(text,index){var node=labeled(text,'file',function(){if(index===0){closeInfo();ui.messages.scrollTop=0;}else viewHistory(text);},'ss-recent');if(!index)node.classList.add('ss-recent-current');sidebar.append(node);});sidebar.append(labeled('设置','settings',function(){var body=el('div','ss-info-body');body.append(paragraph('完整问卷流程压缩为 30 秒。可以暂停、重播，或全屏打开并填写问卷。'));showInfo('演示设置',body);},'ss-nav-button ss-settings'));
    var center=el('main','ss-center');ui.center=center;var header=el('header','ss-chat-header');header.append(el('span','ss-agent-label','综合助手'));ui.headerTitle=el('strong','ss-chat-title','新对话');header.append(ui.headerTitle);var panelToggle=labeled('','panel',function(){if(panelOpen)closePanel();else if(time>=277)openPanel();else showTools();},'ss-panel-toggle');panelToggle.setAttribute('aria-label','切换浏览器面板');header.append(panelToggle);center.append(header);
    ui.messages=el('div','ss-messages');ui.welcome=el('div','ss-welcome');var illustration=el('div','ss-welcome-illustration');illustration.append(icon('book'),icon('file'),icon('globe'));ui.welcome.append(illustration,el('h2','','今天想一起完成什么？'),el('p','','综合助手会按需调用只读工具，查询课程、课程文件、截止日期、消息和资料树；每一步都可在 Activity 中核验。'));
    [['查看问卷的 22 道题目',showSummary],['回放 30 秒问卷创建流程',function(){restart(true);}],['打开可填写的问卷试看',function(){openPanel();}]].forEach(function(item){ui.welcome.append(labeled(item[0],'arrow',item[1],'ss-suggestion'));});ui.messages.append(ui.welcome);
    ui.conversation=el('div','ss-flow');var user=el('div','ss-user-message');user.append(el('p','ss-user-bubble',PROMPT),labeled(FILE,'file',showSummary,'ss-attachment-message'));var copy=btn('',function(){if(navigator.clipboard)navigator.clipboard.writeText(PROMPT).then(function(){status('已复制原指令。');}).catch(function(){status('可直接选择并复制指令文字。');});else status('可直接选择并复制指令文字。');},'ss-copy');copy.append(icon('copy'));copy.setAttribute('aria-label','复制问卷指令');user.append(copy);ui.conversation.append(user);
    ui.assistant=el('div','ss-assistant');var author=el('div','ss-author');author.append(icon('wave'),el('span','','综合助手'));ui.assistant.append(author);ui.activity=el('details','ss-activity');ui.activity.open=true;var activitySummary=el('summary','ss-execution');ui.executionIcon=el('span','ss-spinner');ui.execution=el('span');activitySummary.append(ui.executionIcon,ui.execution,el('span','ss-chevron','›'));ui.activity.append(activitySummary);ui.activityBody=el('div','ss-activity-body');ui.activity.append(ui.activityBody);ui.assistant.append(ui.activity);ui.result=resultNode();ui.assistant.append(ui.result);ui.conversation.append(ui.assistant);ui.messages.append(ui.conversation);center.append(ui.messages);
    var composer=el('div','ss-composer');ui.attachment=el('div','ss-input-attachment');var filename=btn(FILE,showSummary,'ss-input-filename');filename.setAttribute('aria-label','查看问卷内容提要');ui.attachment.append(filename);var remove=btn('',function(){attached=false;ui.attachment.hidden=true;ui.send.disabled=true;status('原演示附件已移除，点击重播可恢复。');},'ss-attachment-remove');remove.append(icon('close'));remove.setAttribute('aria-label','移除问卷附件');ui.attachment.append(remove);composer.append(ui.attachment);
    ui.input=el('textarea','ss-input');ui.input.readOnly=true;ui.input.setAttribute('aria-label','原录屏中的问卷指令');ui.input.placeholder='输入你的问题，添加文件或选择技能与工具';composer.append(ui.input);var composeActions=el('div','ss-compose-actions');var plus=labeled('','plus',function(){attached=true;ui.attachment.hidden=false;ui.send.disabled=false;status('已恢复原演示的问卷附件。');},'ss-icon-button');plus.setAttribute('aria-label','恢复问卷附件');composeActions.append(plus,el('span','ss-compose-auto','自动 ⌄'));var voice=labeled('','wave',function(){status('本流程使用文字指令。');},'ss-icon-button');voice.setAttribute('aria-label','语音输入');ui.send=labeled('','arrow',function(){if(attached){seek(2);play();}},'ss-send');ui.send.setAttribute('aria-label','发送问卷指令');composeActions.append(voice,ui.send);composer.append(composeActions);center.append(composer);var meta=el('div','ss-composer-meta');var output=el('span');output.append(icon('folder'),el('span','','AI Outputs ⌄'));var confirm=el('span');confirm.append(icon('shield'),el('span','','修改前确认 ⌄'));meta.append(output,confirm,el('span','ss-word-count','0/4000 字'));center.append(meta);
    ui.splitter=el('div','ss-splitter');ui.splitter.hidden=true;ui.splitter.tabIndex=0;ui.splitter.setAttribute('role','separator');ui.splitter.setAttribute('aria-label','调整浏览器面板宽度');ui.splitter.setAttribute('aria-orientation','vertical');ui.splitter.setAttribute('aria-valuemin','440');ui.splitter.setAttribute('aria-valuemax','1180');ui.splitter.setAttribute('aria-valuenow','596');
    var drag=null;on(ui.splitter,'pointerdown',function(event){drag={x:event.clientX,width:panelWidth,id:event.pointerId};ui.splitter.setPointerCapture(event.pointerId);event.preventDefault();});on(ui.splitter,'pointermove',function(event){if(drag)setPanelWidth(drag.width+(drag.x-event.clientX)/scale);});['pointerup','pointercancel','lostpointercapture'].forEach(function(name){on(ui.splitter,name,function(){drag=null;});});on(ui.splitter,'keydown',function(event){if(event.key==='ArrowLeft'||event.key==='ArrowRight'){event.preventDefault();setPanelWidth(panelWidth+(event.key==='ArrowLeft'?40:-40));}});
    ui.browser=el('aside','ss-browser');ui.browser.hidden=true;ui.browser.setAttribute('aria-label','应用内问卷浏览器');var browserTabs=el('div','ss-browser-tabs');browserTabs.append(labeled('执行轨迹','wave',function(){status('原流程共 7 个工具调用，可展开中央执行记录。');},'ss-browser-tab'),labeled('浏览器','globe',function(){var target=ui.surveyHost.querySelector('input,button,select');if(target)target.focus();else openPanel();},'ss-browser-tab ss-browser-current'));var close=labeled('','close',closePanel,'ss-browser-close');close.setAttribute('aria-label','关闭问卷浏览器');browserTabs.append(close);ui.browser.append(browserTabs);var browserTitle=el('div','ss-browser-title');browserTitle.append(icon('globe'),el('span','','交大问卷'),el('span','ss-browser-dot'));ui.browser.append(browserTitle);var address=el('div','ss-browser-address');address.append(labeled('','back',closePanel,'ss-icon-button'));var addressText=el('span','ss-address-text');addressText.append(icon('globe'),el('span','',FILL));address.append(addressText,btn('↻',function(){status('问卷为当前浏览器内的可填写预览，填写内容会保留。');},'ss-icon-button'));ui.browser.append(address);ui.surveyHost=el('div','ss-survey-host');ui.browser.append(ui.surveyHost);workspace.append(sidebar,center,ui.splitter,ui.browser);ui.app.append(workspace);ui.holder.append(ui.app);ui.viewport.append(ui.holder);root.append(ui.viewport);
    var controls=el('div','ss-controls');controls.setAttribute('aria-label','演示控制');ui.play=btn('播放',function(){playing?pause():play();},'ss-control-primary');var replay=btn('原流程回放',function(){restart(true);},'ss-control-button');var fullscreen=btn('全屏',async function(){try{if(document.fullscreenElement===root){await document.exitFullscreen();}else if(document.webkitFullscreenElement===root){document.webkitExitFullscreen();}else if(root.requestFullscreen){await root.requestFullscreen();}else if(root.webkitRequestFullscreen){root.webkitRequestFullscreen();}else status('浏览器暂不支持全屏。');}catch(_){status('全屏未能打开，可继续在当前页面操作。');}},'ss-control-button ss-fullscreen');controls.append(ui.play,replay,fullscreen);root.append(controls);ui.status=el('p','ss-status','完整流程约 30 秒，可随时暂停并试填问卷。');ui.status.setAttribute('role','status');root.append(ui.status);host.append(root);
    if(window.ResizeObserver){resizer=new ResizeObserver(measure);resizer.observe(ui.viewport);}on(window,'resize',measure,{passive:true});if(window.IntersectionObserver){observer=new IntersectionObserver(function(entries){visible=entries.some(function(entry){return entry.isIntersecting;});if(!visible)pause();});observer.observe(host);}on(document,'visibilitychange',function(){if(document.hidden)pause();});if(reduced.addEventListener)on(reduced,'change',function(){if(reduced.matches)pause();});on(window,'pagehide',function(event){if(event.persisted)pause();else cleanup();});render();measure();return api;
  }
  function activate(options){if(closed)return false;active=true;if(options&&options.autoplay&&!reduced.matches&&!document.hidden)play();return snapshot();}
  function cleanup(){closed=true;active=false;playing=false;stop();loadToken++;surveyLoading=false;if(surveyMount){if(surveyMount.cleanup)surveyMount.cleanup();else if(window.__SJTU_SURVEY_PREVIEW__)window.__SJTU_SURVEY_PREVIEW__.cleanup(ui.surveyHost);}surveyMount=null;if(observer)observer.disconnect();if(resizer)resizer.disconnect();observer=null;resizer=null;listeners.forEach(function(remove){remove();});listeners=[];if(root)root.remove();root=null;host=null;ui={};phase=-1;panelOpen=false;error='';}
  var api={mount:mount,activate:activate,pause:pause,prepareTask:prepareTask,cleanup:cleanup,snapshot:snapshot};window.__SJTU_SURVEY_STORY__=api;
}());
