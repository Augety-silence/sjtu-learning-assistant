(function () {
  'use strict';
  window.__SJTU_EXPLORE__?.cleanup();
  const moduleCopy = {
    overview: {
      tips: ['读取学习汇总', '检查最近截止', '核对今日日程'],
      scenes: [['product-overview', '首页概览']]
    },
    settings: {
      situation: '先把阅读习惯和服务连接调好，再进入需要 AI 的学习任务。',
      tips: ['检查 AI 连接', '试用语音转写', '切换外观主题'],
      scenes: [['system-settings-ai', '交大 AI 与语音连接'], ['system-settings-general', '字号与邮件阅读设置'], ['product-settings', '设置与服务入口']]
    },
    calendar: {
      situation: '课表之外还有复习、实验和个人安排，把它们放进同一周看。',
      tips: ['连接课程日历', '新增个人日程', '核对日程结果'],
      scenes: [['product-calendar-connect', '日程连接与个人安排'], ['product-calendar', '日程与个人计划'], ['product-timetable-import', 'ICS 课表导入与回读']]
    },
    materials: {
      situation: '复习前先找到对应讲义，直接在正文里定位不熟悉的概念。',
      tips: ['查找课程讲义', '搜索 PDF 正文', '跳转下一处匹配'],
      scenes: [['product-materials', '课程文件树与讲义阅读']]
    },
    knowledge: {
      situation: '一个概念可能散落在几份课件中，从搜索结果接着读相关段落。',
      tips: ['检索课程知识', '高亮正文关键词', '定位相关段落'],
      scenes: [['product-knowledge', '知识搜索与阅读'], ['workflow-knowledge-sync', '课程资源同步'], ['fixture-content-search', '文档内容搜索'], ['fixture-knowledge-reader-audit', '目录与阅读浮层'], ['fixture-knowledge-results-smoke', '知识结果与分页'], ['fixture-slide-search-check', '课件定位与检索']]
    },
    assignments: {
      situation: '先读清任务要求，再选择文件或网址提交方式，检查确认内容。',
      tips: ['打开附件选择', '选择演示文件', '提交并核验回执'],
      scenes: [['product-assignments', '作业说明与任务列表'], ['system-assignment-file', '文件提交与确认'], ['system-assignment-url', '网址提交与确认']]
    },
    messages: {
      situation: '通知里有下一步要做的事；需要回复时，先把邮件草稿写清楚。',
      tips: ['填写邮件草稿', '检查并返回草稿', '发送并查看回执'],
      scenes: [['product-messages', '消息与邮件阅读'], ['system-mail-send', '邮件草稿与仿真发送'], ['fixture-message-center', '消息筛选与正文']]
    },
    cloud: {
      situation: '小组需要一起读资料时，先检查文件，再创建分享并查看同步进度。',
      tips: ['选择分享文件', '生成分享链接', '回读分享记录'],
      scenes: [['workflow-cloud-share', '文件分享与链接管理'], ['product-backup', '交大云盘文件浏览'], ['workflow-cloud-backup', '同步与备份进度'], ['fixture-current-term-md', '本学期资料同步'], ['fixture-markdown-progress', 'Markdown 同步进度']]
    },
    media: {
      situation: '课堂上没听清的地方，可以从字幕定位，再对照整理出的讲义。',
      tips: ['定位录像字幕', '查看课程讲义', '返回字幕继续播放'],
      scenes: [['workflow-media-results', '字幕定位、讲义与 PDF'], ['workflow-media-cancel', '整理任务取消与恢复'], ['product-videos', '课程视频与字幕'], ['fixture-subtitle-player', '字幕与播放器'], ['fixture-transcript-reader-audit', '字幕阅读与搜索']]
    },
    assistant: {
      situation: '带着明确的学习问题，查看 AI 如何读取资料、组织回答和形成作品。',
      tips: ['查看问卷内容', '核对创建过程', '打开问卷试填'],
      scenes: [['survey-story', '附件生成问卷与填写试看'], ['product-ai-chat', 'AI 对话工作区'], ['system-ai-artworks', 'AI 对话到 Word 作品'], ['system-ai-workspace', 'AI 菜单与工作区'], ['fixture-ai-execution', 'AI 工具执行过程'], ['fixture-aime-execution', '综合助手执行反馈'], ['fixture-chat-steering', 'AI 中断与追加问题'], ['fixture-office-output', 'Office 输出与差异确认'], ['fixture-financial-excel', '金融表格逐格阅读']]
    },
    web: {
      situation: '阅读校园网页或水源讨论时，把原文留在旁边，接着思考自己的问题。',
      tips: ['打开社区侧栏', '搜索并读取回复', '回到主题列表'],
      scenes: [['system-ai-community-sidebar', 'AI 浏览器与水源侧栏'], ['product-campus-web', '校园平台与水源社区']]
    },
    mcp: {
      situation: '需要让 AI 查询学习资料时，先看清服务配置和允许使用的工具。',
      tips: ['导入服务配置', '运行资料查询', '确认服务保留'],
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
  let poll = 0;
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
  function taskEvidence(id, index) {
    try { return api()?.taskSnapshot?.(id)?.tasks?.find(item => item.index === index); }
    catch { return undefined; }
  }
  function paintTask(row) {
    row.item.dataset.status = row.status;
    row.item.dataset.source = row.source;
    row.check.setAttribute('aria-checked', String(row.checked));
    row.check.setAttribute('aria-label', (row.checked ? '取消完成：' : '标记完成：') + row.label);
    row.check.disabled = row.status === 'running';
    row.run.textContent = row.status === 'running' ? '执行中' : '执行';
    row.feedback.textContent = row.message;
    row.feedback.title = row.message;
    if (row.lastMessage !== row.message) {
      row.notice.textContent = row.message;
      row.notice.title = row.message;
      row.lastMessage = row.message;
    }
  }
  function stopTasks(control, message = '') {
    control.rows.forEach(row => {
      if (!row.controller) return;
      row.generation++;
      row.controller.abort(); row.controller = null;
      row.status = row.checked ? 'complete' : 'idle';
      row.message = message;
      paintTask(row);
    });
  }
  async function runTask(id, control, row) {
    const showcase = api();
    if (stopped || suspended || showcase?.snapshot().active !== id || control.rows.some(item => item.controller)) return;
    if (typeof showcase.runTask !== 'function') {
      row.checked = false; row.source = '';
      row.status = 'failed'; row.message = '这项操作暂时无法自动执行，可在预览中手动完成。';
      paintTask(row); return;
    }
    const controller = new AbortController(), generation = ++row.generation;
    row.controller = controller; row.checked = false; row.source = '';
    row.status = 'running'; row.message = ''; row.blockedRevision = taskEvidence(id, row.index)?.revision ?? 0;
    paintTask(row); scheduleSync();
    try {
      const result = await showcase.runTask(id, row.index, { signal: controller.signal });
      if (stopped || suspended || controller.signal.aborted || generation !== row.generation) return;
      const evidence = taskEvidence(id, row.index);
      if (showcase.snapshot().active !== id) {
        row.status = 'idle'; row.message = '已停止操作，返回后可以重试。';
      } else if (evidence?.invalidated === true) {
        row.status = 'idle'; row.message = ''; row.blockedRevision = evidence.revision;
        row.appliedRevision = evidence.revision;
      } else if (result?.ok === true && result?.verified === true) {
        row.checked = true; row.source = 'automatic'; row.status = 'complete';
        row.appliedRevision = evidence?.revision;
        row.message = typeof result.message === 'string' ? result.message : '已完成。';
      } else {
        row.status = 'failed';
        row.message = typeof result?.message === 'string' && result.message ? result.message : '未确认完成，可以重试或在预览中手动操作。';
      }
    } catch (error) {
      if (stopped || suspended || generation !== row.generation) return;
      const evidence = taskEvidence(id, row.index);
      if (evidence?.invalidated === true) {
        row.status = 'idle'; row.message = ''; row.blockedRevision = evidence.revision;
        row.appliedRevision = evidence.revision;
      } else {
        row.status = controller.signal.aborted || error?.name === 'AbortError' ? 'idle' : 'failed';
        row.message = row.status === 'idle' ? '已停止操作，可以重试。' : '操作未完成，可以重试或在预览中手动操作。';
      }
    } finally {
      if (generation === row.generation) {
        row.controller = null;
        if (!stopped) { paintTask(row); scheduleSync(); }
      }
    }
  }
  function updatePolling() {
    clearInterval(poll); poll = 0;
    if (!stopped && !suspended && !document.hidden && controls.size && api()?.taskSnapshot) poll = setInterval(scheduleSync, 700);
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
      if (!isCurrent) stopTasks(control, '已停止操作，返回后可以重试。');
      const busy = control.rows.some(row => row.controller);
      control.rows.forEach(row => {
        row.run.disabled = !isCurrent || busy;
        if (!isCurrent || row.controller) return;
        const evidence = taskEvidence(id, row.index);
        if (evidence?.invalidated === true) {
          row.appliedRevision = evidence.revision;
          row.blockedRevision = evidence.revision;
          if (row.source !== 'manual') {
            row.checked = false; row.source = ''; row.status = 'idle'; row.message = '';
            paintTask(row);
          }
          return;
        }
        if (evidence?.ok === false && evidence.revision !== row.appliedRevision && row.source === 'automatic') {
          row.checked = false; row.source = ''; row.status = 'failed';
          row.appliedRevision = evidence.revision;
          row.message = typeof evidence.message === 'string' ? evidence.message : '未确认完成，可以重试。';
          paintTask(row); return;
        }
        if (evidence?.ok !== true || evidence?.verified !== true || evidence.revision === row.blockedRevision) return;
        if (row.appliedRevision === evidence.revision && row.checked) return;
        row.checked = true; row.source = 'automatic'; row.status = 'complete';
        row.appliedRevision = evidence.revision;
        row.message = typeof evidence.message === 'string' ? evidence.message : '已完成。';
        paintTask(row);
      });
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
    const situation = copy.situation ? node('p', 'explore-situation', copy.situation) : null;
    const guide = node('section', 'explore-guide explore-todo');
    guide.dataset.exploreModule = module.id;
    const heading = node('h3', 'explore-todo-heading', '试试这些操作');
    heading.id = 'explore-todo-' + module.id; guide.setAttribute('aria-labelledby', heading.id);
    const list = node('ol', 'explore-todo-list'), rows = [];
    const notice = node('p', 'explore-todo-notice');
    notice.setAttribute('role', 'status'); notice.setAttribute('aria-live', 'polite');
    copy.tips.slice(0, 3).forEach((tip, index) => {
      const item = node('li', 'explore-todo-item'), check = node('button', 'explore-todo-check');
      check.type = 'button'; check.setAttribute('role', 'checkbox');
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('viewBox', '0 0 20 20'); svg.setAttribute('aria-hidden', 'true');
      const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      path.setAttribute('d', 'M5 10l3 3 7-7'); svg.append(path); check.append(svg);
      const label = node('span', 'explore-todo-label', tip), run = node('button', 'explore-todo-run', '执行');
      run.type = 'button'; run.setAttribute('aria-label', '自动执行：' + tip);
      const feedback = node('p', 'explore-todo-feedback');
      feedback.id = 'explore-feedback-' + module.id + '-' + index;
      check.setAttribute('aria-describedby', feedback.id);
      run.setAttribute('aria-describedby', feedback.id);
      item.append(check, label, run, feedback); list.append(item);
      const row = { item, check, run, feedback, notice, label: tip, index, checked: false, source: '', status: 'idle', message: '', lastMessage: '', generation: 0, controller: null, blockedRevision: undefined, appliedRevision: undefined };
      rows.push(row); paintTask(row);
      listen(check, 'click', () => {
        row.checked = !row.checked; row.source = 'manual'; row.status = row.checked ? 'complete' : 'idle';
        row.blockedRevision = taskEvidence(module.id, index)?.revision;
        row.message = row.checked ? '已手动标记完成。' : '';
        paintTask(row);
      });
      listen(run, 'click', () => runTask(module.id, controls.get(module.id), row));
    });
    const topics = node('details', 'explore-topics');
    topics.append(node('summary', '', '更多使用主题'));
    const body = node('div', 'explore-guide-body');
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
    body.append(picker, manual, status);
    topics.append(body); guide.append(heading, list, notice, topics);
    const next = container.querySelector('.story-next');
    if (situation) { container.insertBefore(situation, next); owned.push(situation); }
    container.insertBefore(guide, next);
    owned.push(guide);
    const control = { guide, topics, rows, select: choice, manual, status, changed: false };
    controls.set(module.id, control);
    listen(choice, 'change', () => {
      stopTasks(control, '已切换主题，可继续操作。');
      control.changed = true;
      if (!reuse && !select(module.id, choice.value)) status.textContent = '这个主题暂不可用，请选择其他主题。';
      scheduleSync();
    });
    listen(manual, 'click', () => {
      stopTasks(control, '可以接着手动操作。');
      if (api()?.snapshot().active === module.id) api().pause();
      control.changed = true;
      scheduleSync();
    });
    listen(topics, 'toggle', scheduleSync);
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
      ['这些预览可以自己操作吗？', '可以。每个模块的操作清单支持逐项执行和手动勾选；清单下方还可选择使用主题，接着操作当前预览。'],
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
    clearInterval(poll); poll = 0;
    cancelAnimationFrame(frame);
    observer?.disconnect();
    controls.forEach(control => stopTasks(control));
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
    controls.forEach(control => stopTasks(control, '已暂停，返回后可以重试。'));
    clearInterval(poll); poll = 0;
    clearTimeout(timer); timer = 0;
    cancelAnimationFrame(frame); frame = 0;
  }
  function pageShow(event) {
    if (!event.persisted || stopped) return;
    suspended = false;
    if (controls.size) { updatePolling(); scheduleSync(); }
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
    listen(document, 'visibilitychange', () => { updatePolling(); scheduleSync(); });
    listen(window, 'sjtu:taskchange', scheduleSync);
    updatePolling();
    sync();
  }
  window.__SJTU_EXPLORE__ = {
    cleanup,
    snapshot: () => ({ ready: !stopped && !suspended && controls.size > 0, suspended, modules: [...controls].map(([id, control]) => ({ id, scene: control.select.value, topics: control.select.options.length, open: control.topics.open, tasks: control.rows.map(row => ({ index: row.index, checked: row.checked, status: row.status, source: row.source })) })), routes: routes.map(route => ({ id: route.id, modules: route.steps.map(step => step[0]) })), selectors: shell?.querySelectorAll('.explore-scene-select, .explore-guide .ai-demo-select').length || 0 })
  };
  listen(window, 'pagehide', pageHide);
  listen(window, 'pageshow', pageShow);
  start();
})();
