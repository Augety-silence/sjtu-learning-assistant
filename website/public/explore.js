(function () {
  'use strict';
  window.__SJTU_EXPLORE__?.cleanup();
  const moduleCopy = {
    overview: {
      tips: ['读取学习汇总', '检查最近截止', '核对今日日程'],
    },
    settings: {
      situation: '先把阅读习惯和服务连接调好，再进入需要 AI 的学习任务。',
      tips: ['检查 AI 连接', '试用语音转写', '切换外观主题'],
    },
    calendar: {
      situation: '课表之外还有复习、实验和个人安排，把它们放进同一周看。',
      tips: ['连接课程日历', '新增个人日程', '核对日程结果'],
    },
    materials: {
      situation: '复习前先找到对应讲义，直接在正文里定位不熟悉的概念。',
      tips: ['查找课程讲义', '搜索 PDF 正文', '跳转下一处匹配'],
    },
    knowledge: {
      situation: '一个概念可能散落在几份课件中，从搜索结果接着读相关段落。',
      tips: ['检索课程知识', '高亮正文关键词', '定位相关段落'],
    },
    assignments: {
      situation: '先读清任务要求，再选择文件或网址提交方式，检查确认内容。',
      tips: ['打开附件选择', '选择演示文件', '提交并核验回执'],
    },
    messages: {
      situation: '通知里有下一步要做的事；需要回复时，先把邮件草稿写清楚。',
      tips: ['填写邮件草稿', '检查并返回草稿', '发送并查看回执'],
    },
    cloud: {
      situation: '小组需要一起读资料时，先检查文件，再创建分享并查看同步进度。',
      tips: ['选择分享文件', '生成分享链接', '回读分享记录'],
    },
    media: {
      situation: '课堂上没听清的地方，可以从字幕定位，再对照整理出的讲义。',
      tips: ['定位录像字幕', '查看课程讲义', '返回字幕继续播放'],
    },
    assistant: {
      situation: '带着明确的学习问题，查看 AI 如何读取资料、组织回答和形成作品。',
      tips: ['查看问卷内容', '核对创建过程', '打开问卷试填'],
    },
    web: {
      situation: '阅读校园网页或水源讨论时，把原文留在旁边，接着思考自己的问题。',
      tips: ['打开社区侧栏', '搜索并读取回复', '回到主题列表'],
    },
    mcp: {
      situation: '需要让 AI 查询学习资料时，先看清服务配置和允许使用的工具。',
      tips: ['导入服务配置', '运行资料查询', '确认服务保留'],
    }
  };
  const assistantTips = {
    'survey-story': moduleCopy.assistant.tips,
    'system-ai-artworks': ['预览 Word 正文', '确认并打开作品', '发起 Word 下载']
  };
  const routes = [
    { id: 'day', title: '学习一天', description: '从今天要学什么，看到安排、作业和通知。', steps: [['overview', '确认课程与资料入口', 'product-overview'], ['calendar', '补上一项个人计划', 'product-calendar-connect'], ['assignments', '读清要求并预演提交', 'system-assignment-file'], ['messages', '处理课程通知与回复', 'system-mail-send']] },
    { id: 'reading', title: '资料到知识', description: '找到讲义，检索概念，再把复习资料整理好。', steps: [['materials', '打开课程讲义', 'product-materials'], ['knowledge', '搜索并定位相关段落', 'product-knowledge'], ['media', '对照字幕与课堂讲义', 'workflow-media-results'], ['cloud', '查看分享与同步', 'workflow-cloud-share']] },
    { id: 'creation', title: 'AI 到作品', description: '先了解服务、网页与资料查询，再预览、确认并下载 Word 作品。', steps: [['settings', '查看 AI 与语音连接', 'system-settings-ai'], ['web', '在侧栏保留网页原文', 'system-ai-community-sidebar'], ['mcp', '了解工具与资料查询', 'system-ai-mcp'], ['assistant', '预览、确认并下载 Word', 'system-ai-artworks']] }
  ];
  const owned = [];
  const listeners = [];
  const controls = new Map();
  let observer = null;
  let pickerObserver = null;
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
  function taskContext(id) {
    try { return api()?.taskSnapshot?.(id); }
    catch { return undefined; }
  }
  function taskEvidence(id, index) {
    return taskContext(id)?.tasks?.find(item => item.index === index);
  }
  function paintTask(row) {
    row.item.dataset.status = row.status;
    row.item.dataset.source = row.source;
    row.check.setAttribute('aria-checked', String(row.checked));
    row.check.setAttribute('aria-label', (row.checked ? '取消完成：' : '标记完成：') + row.label);
    row.check.disabled = row.status === 'running';
    row.run.textContent = row.status === 'running' ? '执行中' : row.status === 'failed' ? '重试' : '执行';
    row.run.setAttribute('aria-label', (row.status === 'failed' ? '重试：' : '自动执行：') + row.label);
    row.run.title = row.status === 'failed' ? row.message : '';
    row.feedback.textContent = row.message;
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
  function syncGuideScene(id, control, context = taskContext(id)) {
    if (id !== 'assistant' || stopped || suspended) return;
    const scene = context?.scene || api()?.snapshot().states.find(item => item.id === id)?.scene || 'survey-story';
    if (control.scene === scene) return;
    const changed = control.scene !== undefined;
    control.scene = scene;
    control.guide.dataset.exploreScene = scene;
    const tips = assistantTips[scene] || moduleCopy.assistant.tips;
    control.rows.forEach(row => {
      row.generation++;
      row.controller?.abort(); row.controller = null; row.pending = null;
      row.checked = false; row.source = ''; row.status = 'idle'; row.message = '';
      const revision = changed ? context?.tasks?.find(item => item.index === row.index)?.revision : undefined;
      row.blockedRevision = revision; row.appliedRevision = revision;
      row.label = tips[row.index]; row.labelNode.textContent = row.label;
      paintTask(row);
    });
  }
  async function runTask(id, control, row) {
    const showcase = api();
    if (stopped || suspended || showcase?.snapshot().active !== id) return;
    syncGuideScene(id, control);
    const scene = control.scene;
    const previous = [...control.pendingTasks];
    stopTasks(control);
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
      await Promise.allSettled(previous);
      if (stopped || suspended || controller.signal.aborted || generation !== row.generation) return;
      syncGuideScene(id, control);
      if (scene !== control.scene || controller.signal.aborted || generation !== row.generation) return;
      if (showcase.snapshot().active !== id) { row.status = 'idle'; row.message = ''; return; }
      const result = await showcase.runTask(id, row.index, { signal: controller.signal });
      syncGuideScene(id, control);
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
      syncGuideScene(id, control);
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
  function removePickers() {
    if (stopped || suspended) return;
    controls.forEach(control => control.container.querySelectorAll('.ai-demo-picker').forEach(picker => picker.remove()));
  }
  function sync() {
    frame = 0;
    if (stopped || suspended || document.hidden || !api()) return;
    const snapshot = api().snapshot();
    for (const [id, control] of controls) {
      const state = snapshot.states.find(item => item.id === id);
      if (!state) continue;
      syncGuideScene(id, control);
      const isCurrent = snapshot.active === id;
      if (!isCurrent) stopTasks(control, '已停止操作，返回后可以重试。');
      control.rows.forEach(row => {
        row.run.disabled = !isCurrent;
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
      feedback.setAttribute('role', 'status'); feedback.setAttribute('aria-live', 'polite');
      check.setAttribute('aria-describedby', feedback.id);
      run.setAttribute('aria-describedby', feedback.id);
      item.append(check, label, run, feedback); list.append(item);
      const row = { item, check, run, feedback, labelNode: label, label: tip, index, checked: false, source: '', status: 'idle', message: '', generation: 0, controller: null, pending: null, blockedRevision: undefined, appliedRevision: undefined };
      rows.push(row); paintTask(row);
      listen(check, 'click', () => {
        syncGuideScene(module.id, controls.get(module.id));
        row.checked = !row.checked; row.source = 'manual'; row.status = row.checked ? 'complete' : 'idle';
        row.blockedRevision = taskEvidence(module.id, index)?.revision;
        row.message = row.checked ? '已手动标记完成。' : '';
        paintTask(row);
      });
      listen(run, 'click', () => {
        const control = controls.get(module.id), pending = runTask(module.id, control, row);
        row.pending = pending; control.pendingTasks.add(pending);
        pending.then(() => { control.pendingTasks.delete(pending); if (row.pending === pending) row.pending = null; });
      });
    });
    container.querySelectorAll('.ai-demo-picker').forEach(picker => picker.remove());
    guide.append(heading, list);
    const next = container.querySelector('.story-next');
    if (situation) { container.insertBefore(situation, next); owned.push(situation); }
    container.insertBefore(guide, next);
    owned.push(guide);
    const control = { guide, container, rows, pendingTasks: new Set() };
    controls.set(module.id, control);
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
      ['这些预览可以自己操作吗？', '可以直接操作右侧预览，也可以执行任意一项清单任务；有可靠完成结果时，清单会同步勾选。圆圈也可手动标记或取消。'],
      ['演示提交会影响真实账号吗？', '网页中的作业、邮件、分享、AI 与服务连接使用演示数据。问卷题目来自公开填写页，页面内的提交只产生试看反馈；打开原问卷后，才进入原平台填写。'],
      ['安装后从哪里开始？', '先连接课程与资料，再按需要查看日程、作业、消息和知识库。AI 与语音的连接设置可以在对应模块了解。详细步骤见旁边的安装与使用指南。'],
      ['可以不按页面顺序看吗？', '可以用功能目录直接定位，也可以选择一条任务路线。每页清单支持从任意一项开始执行。']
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
    pickerObserver?.disconnect();
    controls.forEach(control => stopTasks(control));
    listeners.splice(0).forEach(remove => remove());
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
    if (controls.size) { removePickers(); updatePolling(); scheduleSync(); }
    else start();
  }

  const started = performance.now();
  function start() {
    if (stopped || suspended) return;
    shell = document.querySelector('.story-shell');
    const showcase = api();
    if (!shell || !showcase?.modules?.length || shell.querySelectorAll('.story-page').length !== showcase.modules.length) {
      // 慢网络下继续等待；离页和后台恢复仍由既有生命周期负责。
      timer = setTimeout(start, performance.now() - started < 20000 ? 80 : 1000);
      return;
    }
    showcase.modules.forEach(mountGuide);
    const welcome = shell.querySelector('.story-landing .download-copy');
    const closing = shell.querySelector('.story-footer .download-copy');
    if (welcome && !welcome.matches('[data-learning-scenes]') && !welcome.querySelector('[data-learning-scenes]')) mountRoutes(welcome, false);
    if (closing) {
      if (!closing.matches('[data-learning-scenes]') && !closing.querySelector('[data-learning-scenes]')) mountRoutes(closing, true);
      mountHelp(shell.querySelector('.story-footer .download-channels') || closing);
    }
    observer = new MutationObserver(scheduleSync);
    pickerObserver = new MutationObserver(removePickers);
    controls.forEach(control => pickerObserver.observe(control.container, { childList: true, subtree: true }));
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
    snapshot: () => ({ ready: !stopped && !suspended && controls.size > 0, suspended, modules: [...controls].map(([id, control]) => ({ id, tasks: control.rows.map(row => ({ index: row.index, checked: row.checked, status: row.status, source: row.source })) })), routes: routes.map(route => ({ id: route.id, modules: route.steps.map(step => step[0]) })), selectors: shell?.querySelectorAll('.story-copy .ai-demo-picker').length || 0 })
  };
  listen(window, 'pagehide', pageHide);
  listen(window, 'pageshow', pageShow);
  start();
})();
