(function () {
  'use strict';
  window.__SJTU_EXPLORE__?.cleanup();
  const moduleCopy = {
    overview: {
      situation: '准备开始一天的学习时，先确认今天的课程和手头资料。',
      tips: ['从概览查看课程、资料与日程入口。', '点开课程，看看它关联了哪些学习内容。', '切换到加载主题，了解页面准备完成后的状态。'],
      scenes: [['product-overview', '课程与学习入口'], ['product-loading', '概览加载与完成']]
    },
    settings: {
      situation: '先把阅读习惯和服务连接调好，再进入需要 AI 的学习任务。',
      tips: ['查看交大 AI 与语音的连接设置。', '调整对话字号，比较阅读体验。', '检查邮件外部资源的阅读策略。'],
      scenes: [['system-settings-ai', '交大 AI 与语音连接'], ['system-settings-general', '字号与邮件阅读设置'], ['product-settings', '设置与服务入口']]
    },
    calendar: {
      situation: '课表之外还有复习、实验和个人安排，把它们放进同一周看。',
      tips: ['查看课程日程，再添加一项个人安排。', '在日历中回读自己填写的事件。', '切换到课表导入主题，查看 ICS 导入后的课表。'],
      scenes: [['product-calendar-connect', '日程连接与个人安排'], ['product-calendar', '日程与个人计划'], ['product-timetable-import', 'ICS 课表导入与回读']]
    },
    materials: {
      situation: '复习前先找到对应讲义，直接在正文里定位不熟悉的概念。',
      tips: ['展开课程文件树，找到要读的资料。', '打开讲义，在正文搜索关键词。', '使用下一个匹配，比较不同段落里的说明。'],
      scenes: [['product-materials', '课程文件树与讲义阅读']]
    },
    knowledge: {
      situation: '一个概念可能散落在几份课件中，从搜索结果接着读相关段落。',
      tips: ['搜索关键词，查看相关知识结果。', '从目录或搜索命中打开原文位置。', '比较知识同步、课件定位和阅读浮层的使用主题。'],
      scenes: [['product-knowledge', '知识搜索与阅读'], ['workflow-knowledge-sync', '课程资源同步'], ['fixture-content-search', '文档内容搜索'], ['fixture-knowledge-reader-audit', '目录与阅读浮层'], ['fixture-knowledge-results-smoke', '知识结果与分页'], ['fixture-slide-search-check', '课件定位与检索']]
    },
    assignments: {
      situation: '先读清任务要求，再选择文件或网址提交方式，检查确认内容。',
      tips: ['查看作业说明和当前状态。', '准备文件或报告网址，检查提交前的确认。', '在演示中取消确认或完成提交，再回读结果。'],
      scenes: [['product-assignments', '作业说明与任务列表'], ['system-assignment-file', '文件提交与确认'], ['system-assignment-url', '网址提交与确认']]
    },
    messages: {
      situation: '通知里有下一步要做的事；需要回复时，先把邮件草稿写清楚。',
      tips: ['浏览课程消息，打开正文。', '填写邮件收件人、主题和正文。', '检查确认页，也可以返回修改，再查看仿真发送回执。'],
      scenes: [['product-messages', '消息与邮件阅读'], ['system-mail-send', '邮件草稿与仿真发送'], ['fixture-message-center', '消息筛选与正文']]
    },
    cloud: {
      situation: '小组需要一起读资料时，先检查文件，再创建分享并查看同步进度。',
      tips: ['在云盘中选择资料，查看文件内容。', '创建演示分享，打开管理结果并复制链接。', '切换到同步主题，查看本学期资料的整理进度。'],
      scenes: [['workflow-cloud-share', '文件分享与链接管理'], ['product-backup', '交大云盘文件浏览'], ['workflow-cloud-backup', '同步与备份进度'], ['fixture-current-term-md', '本学期资料同步'], ['fixture-markdown-progress', 'Markdown 同步进度']]
    },
    media: {
      situation: '课堂上没听清的地方，可以从字幕定位，再对照整理出的讲义。',
      tips: ['从字幕跳到对应的课程片段。', '搜索字幕或讲义，打开相关正文。', '查看整理任务，也可以体验取消后重新生成的流程。'],
      scenes: [['workflow-media-results', '字幕定位、讲义与 PDF'], ['workflow-media-cancel', '整理任务取消与恢复'], ['product-videos', '课程视频与字幕'], ['fixture-subtitle-player', '字幕与播放器'], ['fixture-transcript-reader-audit', '字幕阅读与搜索']]
    },
    assistant: {
      situation: '带着明确的学习问题，查看 AI 如何读取资料、组织回答和形成作品。',
      tips: ['问卷主题还原附件读取、整理、保存和发布的会话。', '点击会话中的填写链接，在右侧试看真实的 22 题问卷。', '也可切换到 Word、Office 或表格主题，检查作品内容。'],
      scenes: [['survey-story', '附件生成问卷与填写试看'], ['product-ai-chat', 'AI 对话工作区'], ['system-ai-artworks', 'AI 对话到 Word 作品'], ['system-ai-workspace', 'AI 菜单与工作区'], ['fixture-ai-execution', 'AI 工具执行过程'], ['fixture-aime-execution', '综合助手执行反馈'], ['fixture-chat-steering', 'AI 中断与追加问题'], ['fixture-office-output', 'Office 输出与差异确认'], ['fixture-financial-excel', '金融表格逐格阅读']]
    },
    web: {
      situation: '阅读校园网页或水源讨论时，把原文留在旁边，接着思考自己的问题。',
      tips: ['在 AI 右侧打开校园网页。', '查看水源搜索结果、主题和回复。', '打开原文，再使用侧栏顶部切换入口。'],
      scenes: [['system-ai-community-sidebar', 'AI 浏览器与水源侧栏'], ['product-campus-web', '校园平台与水源社区']]
    },
    mcp: {
      situation: '需要让 AI 查询学习资料时，先看清服务配置和允许使用的工具。',
      tips: ['查看 MCP 服务配置和启用状态。', '检查工具与权限说明。', '在演示主题中试一次课程资料查询。'],
      scenes: [['system-ai-mcp', 'MCP 配置与资料查询'], ['fixture-mcp-config', '服务配置与权限']]
    }
  };
  const routes = [
    { id: 'day', title: '学习一天', description: '从今天要学什么，看到安排、作业和通知。', steps: [['overview', '确认课程与资料入口', 'product-overview'], ['calendar', '补上一项个人计划', 'product-calendar-connect'], ['assignments', '读清要求并预演提交', 'product-assignments'], ['messages', '处理课程通知与回复', 'product-messages']] },
    { id: 'reading', title: '资料到知识', description: '找到讲义，检索概念，再把复习资料整理好。', steps: [['materials', '打开课程讲义', 'product-materials'], ['knowledge', '搜索并定位相关段落', 'product-knowledge'], ['media', '对照字幕与课堂讲义', 'workflow-media-results'], ['cloud', '查看分享与同步', 'workflow-cloud-share']] },
    { id: 'creation', title: 'AI 到作品', description: '先连接服务，再对照网页、查询资料和检查作品。', steps: [['settings', '查看 AI 与语音连接', 'system-settings-ai'], ['web', '在侧栏保留网页原文', 'system-ai-community-sidebar'], ['mcp', '了解工具与资料查询', 'system-ai-mcp'], ['assistant', '预览 AI 生成的 Word', 'system-ai-artworks']] }
  ];
  const owned = [];
  const borrowed = [];
  const listeners = [];
  const controls = new Map();
  let observer = null;
  let timer = 0;
  let frame = 0;
  let stopped = false;
  let suspended = false;
  let shell = null;

  function node(tag, className, text) {
    const result = document.createElement(tag);
    if (className) result.className = className;
    if (text !== undefined) result.textContent = text;
    return result;
  }
  function listen(target, type, handler) {
    target.addEventListener(type, handler);
    listeners.push(() => target.removeEventListener(type, handler));
  }
  function api() { return window.__SJTU_SCROLL_SHOWCASE__; }
  function select(moduleId, sceneId) {
    const result = api()?.select(moduleId, sceneId, false);
    scheduleSync();
    return result === true;
  }
  function sync() {
    frame = 0;
    if (stopped || suspended || document.hidden || !api()) return;
    const snapshot = api().snapshot();
    for (const [id, control] of controls) {
      const state = snapshot.states.find(item => item.id === id);
      if (!state) continue;
      if (![...control.select.options].some(option => option.value === state.scene)) {
        const other = node('option', '', '当前其他主题');
        other.value = state.scene;
        other.dataset.extra = 'true';
        control.select.append(other);
      }
      control.select.querySelectorAll('option[data-extra]').forEach(option => {
        if (option.value !== state.scene) option.remove();
      });
      control.select.value = state.scene;
      const isCurrent = snapshot.active === id;
      control.manual.disabled = !isCurrent;
      control.manual.textContent = isCurrent && ['ready', 'paused', 'complete'].includes(state.status) ? '自己操作当前预览' : '停止自动演示，自己操作';
      if (!control.changed) continue;
      if (state.status === 'loading' || state.status === 'waiting') control.status.textContent = '正在切换主题，准备完成后可以直接操作。';
      else if (state.status === 'failed') control.status.textContent = '预览未完成打开，可使用预览中的“重新打开”再试。';
      else control.status.textContent = '可直接操作当前预览，也可以换一个主题继续探索。';
    }
  }
  function scheduleSync() {
    if (!frame && !stopped && !suspended && !document.hidden) frame = requestAnimationFrame(sync);
  }

  function mountGuide(module) {
    const copy = moduleCopy[module.id];
    const page = document.getElementById(module.id);
    const container = page?.querySelector('.story-copy');
    if (!copy || !container) return;
    const situation = node('p', 'explore-situation', copy.situation);
    const guide = node('details', 'explore-guide');
    guide.dataset.exploreModule = module.id;
    guide.append(node('summary', '', '试试这些操作'));
    const body = node('div', 'explore-guide-body');
    const tips = node('ul', 'explore-tips');
    copy.tips.forEach(tip => tips.append(node('li', '', tip)));
    let picker = container.querySelector('.ai-demo-picker');
    let choice = picker?.querySelector('.ai-demo-select');
    const reuse = Boolean(choice);
    if (reuse) {
      borrowed.push({ picker, parent: picker.parentNode, next: picker.nextSibling, options: [...choice.children], text: picker.firstChild?.nodeType === 3 ? picker.firstChild.textContent : null });
      if (picker.firstChild?.nodeType === 3) picker.firstChild.textContent = '演示主题';
      choice.replaceChildren();
    } else {
      picker = node('label', 'explore-scene-picker', '演示主题');
      choice = node('select', module.id === 'assistant' ? 'ai-demo-select explore-scene-select' : 'explore-scene-select');
      picker.append(choice);
    }
    choice.setAttribute('aria-label', module.title + '演示主题');
    const available = copy.scenes.filter(([id]) => module.scenes.includes(id));
    available.forEach(([id, title]) => {
      const option = node('option', '', title);
      option.value = id;
      choice.append(option);
    });
    const manual = node('button', 'explore-manual', '自己操作当前预览');
    manual.type = 'button';
    const status = node('p', 'explore-status', '选择主题后，预览会切到手动模式。');
    status.setAttribute('role', 'status');
    status.setAttribute('aria-live', 'polite');
    body.append(tips, picker, manual, status);
    guide.append(body);
    const next = container.querySelector('.story-next');
    container.insertBefore(situation, next);
    container.insertBefore(guide, next);
    owned.push(situation, guide);
    const control = { guide, select: choice, manual, status, changed: false };
    controls.set(module.id, control);
    listen(choice, 'change', () => {
      control.changed = true;
      if (!reuse && !select(module.id, choice.value)) status.textContent = '这个主题暂不可用，请选择其他主题。';
      scheduleSync();
    });
    listen(manual, 'click', () => {
      if (api()?.snapshot().active === module.id) api().pause();
      control.changed = true;
      scheduleSync();
    });
    listen(guide, 'toggle', scheduleSync);
  }

  function mountRoutes(container, closing) {
    const details = node('details', 'explore-routes');
    details.append(node('summary', '', closing ? '带着一项任务，再探索一次' : '按我的学习任务探索'));
    const content = node('div', 'explore-routes-body');
    const tabs = node('div', 'explore-route-tabs');
    tabs.setAttribute('role', 'group');
    tabs.setAttribute('aria-label', '选择学习任务路线');
    const description = node('p', 'explore-route-description');
    const list = node('ol', 'explore-route-steps');
    listen(list, 'click', event => {
      const link = event.target.closest('.explore-route-link');
      if (link) select(link.dataset.module, link.dataset.scene);
    });
    const note = node('p', 'explore-route-note', '每一步都可单独体验，也可以按顺序浏览。');
    const buttons = [];
    function choose(route) {
      details.dataset.exploreRoute = route.id;
      description.textContent = route.description;
      buttons.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.route === route.id)));
      list.replaceChildren();
      route.steps.forEach(([id, action, scene]) => {
        const module = api().modules.find(item => item.id === id);
        if (!module) return;
        const li = node('li');
        const link = node('a', 'explore-route-link');
        link.href = '#' + id;
        link.dataset.module = id;
        link.dataset.scene = scene;
        link.append(node('span', '', module.title), node('small', '', action));
        li.append(link);
        list.append(li);
      });
    }
    routes.forEach(route => {
      const button = node('button', '', route.title);
      button.type = 'button';
      button.dataset.route = route.id;
      buttons.push(button);
      tabs.append(button);
      listen(button, 'click', () => choose(route));
    });
    content.append(tabs, description, list, note);
    details.append(content);
    container.append(details);
    owned.push(details);
    choose(routes[0]);
  }

  function mountHelp(container) {
    const questions = [
      ['这些预览可以自己操作吗？', '可以。展开模块里的“试试这些操作”，选择一个主题，页面会以手动模式打开。也可停止正在播放的演示，接着操作当前预览。'],
      ['演示提交会影响真实账号吗？', '网页中的作业、邮件、分享、AI 与服务连接使用演示数据。问卷题目来自公开填写页，页面内的提交只产生试看反馈；打开原问卷后，才进入原平台填写。'],
      ['安装后从哪里开始？', '先连接课程与资料，再按需要查看日程、作业、消息和知识库。AI 与语音的连接设置可以在对应模块了解。详细步骤见旁边的安装与使用指南。'],
      ['可以不按页面顺序看吗？', '可以用功能目录直接定位，也可以选择一条任务路线。各主题独立运行，切换主题会重新打开相应演示。']
    ];
    const help = node('details', 'explore-help');
    help.append(node('summary', '', '开始之前，了解这些'));
    const body = node('div', 'explore-help-body');
    questions.forEach(([title, answer]) => {
      const item = node('details', 'explore-help-item');
      item.append(node('summary', '', title), node('p', '', answer));
      body.append(item);
    });
    help.append(body);
    container.append(help);
    owned.push(help);
  }

  function cleanup() {
    if (stopped) return;
    stopped = true;
    clearTimeout(timer);
    cancelAnimationFrame(frame);
    observer?.disconnect();
    listeners.splice(0).forEach(remove => remove());
    borrowed.forEach(item => {
      const selectNode = item.picker.querySelector('.ai-demo-select');
      selectNode?.replaceChildren(...item.options);
      if (item.text !== null && item.picker.firstChild?.nodeType === 3) item.picker.firstChild.textContent = item.text;
      if (item.parent.isConnected) item.parent.insertBefore(item.picker, item.next?.parentNode === item.parent ? item.next : null);
    });
    owned.forEach(item => item.remove());
    controls.clear();
  }

  function pageHide(event) {
    if (!event.persisted) { cleanup(); return; }
    suspended = true;
    clearTimeout(timer); timer = 0;
    cancelAnimationFrame(frame); frame = 0;
  }
  function pageShow(event) {
    if (!event.persisted || stopped) return;
    suspended = false;
    if (controls.size) scheduleSync();
    else start();
  }

  const started = performance.now();
  function start() {
    if (stopped || suspended) return;
    shell = document.querySelector('.story-shell');
    const showcase = api();
    if (!shell || !showcase?.modules?.length || shell.querySelectorAll('.story-page').length !== showcase.modules.length) {
      if (performance.now() - started < 20000) timer = setTimeout(start, 80);
      return;
    }
    showcase.modules.forEach(mountGuide);
    const welcome = shell.querySelector('.story-landing .download-copy');
    const closing = shell.querySelector('.story-footer .download-copy');
    if (welcome) mountRoutes(welcome, false);
    if (closing) { mountRoutes(closing, true); mountHelp(closing); }
    observer = new MutationObserver(scheduleSync);
    shell.querySelectorAll('.story-page').forEach(page => {
      observer.observe(page, { attributes: true, attributeFilter: ['class', 'data-dom-demo'] });
      const preview = page.querySelector('.story-preview');
      if (preview) observer.observe(preview, { attributes: true, attributeFilter: ['data-state'] });
    });
    listen(document, 'visibilitychange', scheduleSync);
    sync();
  }
  window.__SJTU_EXPLORE__ = {
    cleanup,
    snapshot: () => ({ ready: !stopped && !suspended && controls.size > 0, suspended, modules: [...controls].map(([id, control]) => ({ id, scene: control.select.value, topics: control.select.options.length, open: control.guide.open })), routes: routes.map(route => ({ id: route.id, modules: route.steps.map(step => step[0]) })), selectors: shell?.querySelectorAll('.explore-scene-select, .explore-guide .ai-demo-select').length || 0 })
  };
  listen(window, 'pagehide', pageHide);
  listen(window, 'pageshow', pageShow);
  start();
})();
