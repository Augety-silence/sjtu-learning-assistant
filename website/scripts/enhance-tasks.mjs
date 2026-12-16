/** 将常显任务清单连接到原应用的逐项操作和结果。 */
function taskRuntime(frameDocument, modules, active, closed, sequence, states, api, halt, activate, live, reduced, setStatus, updateRecords, listenManual) {
  const taskPlans = {
    settings: ['system-settings-ai', [[0, 11], [12, 24], [25, 34]]],
    calendar: ['product-calendar-connect', [[0, 9], [10, 16], [17, 20]]],
    materials: ['product-materials', [[0, 4], [5, 10], [11, 13]]],
    knowledge: ['product-knowledge', [[0, 3], [4, 8], [9, 11]]],
    assignments: ['system-assignment-file', [[0, 2], [3, 5], [6, 8]]],
    messages: ['system-mail-send', [[0, 4], [5, 7], [8, 11]]],
    cloud: ['workflow-cloud-share', [[0, 5], [6, 12], [15, 17]]],
    media: ['workflow-media-results', [[0, 6], [7, 15], [16, 19]]],
    web: ['system-ai-community-sidebar', [[0, 8], [9, 14], [15, 29]]],
    mcp: ['system-ai-mcp', [[0, 8], [9, 15], [16, 17]]]
  };
  const taskBooks = new Map();
  let taskRevision = 0, runningTask = null;
  function taskVisibility() {
    if (!document.hidden) return;
    for (const book of taskBooks.values()) {
      book.manualSerial = book.observedSerial = 0; book.seen.clear(); book.actions.clear(); book.fingerprints.clear();
    }
  }
  function taskDispose() {
    document.removeEventListener('visibilitychange', taskVisibility);
    for (const book of taskBooks.values()) book.cleanup?.();
  }
  document.addEventListener('visibilitychange', taskVisibility);
  const taskScene = id => id === 'overview' ? 'product-overview' : id === 'assistant' ? 'survey-story' : taskPlans[id]?.[0];
  function taskBook(id) {
    const scene = taskScene(id);
    let book = taskBooks.get(id);
    if (!book) {
      book = { scene, attempted: new Set(), seen: new Set(), actions: new Map(), manualSerial: 0, observedSerial: 0, fingerprints: new Map(), watch: null, cleanup: null, tasks: Array.from({ length: 3 }, (_, index) => ({ index, ok: false, verified: false, message: '', revision: 0 })) };
      taskBooks.set(id, book);
    }
    return book;
  }
  function taskPublish(id, index, result) {
    const row = taskBook(id).tasks[index];
    Object.assign(row, { invalidated: false }, result, { revision: ++taskRevision });
    window.dispatchEvent(new CustomEvent('sjtu:taskchange', { detail: { module: id, index, ...row } }));
    return { ...row, scene: taskScene(id) };
  }
  function taskSnapshot(id) {
    const book = taskBook(id);
    taskObserve(id);
    return { scene: book.scene, tasks: book.tasks.map(row => ({ ...row })) };
  }
  function taskReset(id) {
    if (!taskBooks.has(id)) return;
    const book = taskBook(id); book.attempted.clear(); book.seen.clear(); book.actions.clear(); book.fingerprints.clear();
    book.manualSerial = book.observedSerial = 0; book.eventTitle = ''; book.cleanup?.(); book.cleanup = null; book.watch = null;
    book.tasks.forEach(row => taskPublish(id, row.index, { invalidated: true, ok: false, verified: false, message: '' }));
  }
  const taskVisible = node => Boolean(node && !node.closest('[hidden],[inert],[aria-hidden="true"]') && node.getBoundingClientRect().width > 0 && node.getBoundingClientRect().height > 0);
  const taskNode = (doc, selector) => [...doc.querySelectorAll(selector)].find(taskVisible);
  const taskText = (doc, selector, text) => [...doc.querySelectorAll(selector)].some(node => taskVisible(node) && node.textContent.includes(text));
  function taskCurrent(id) {
    if (closed || document.hidden || active?.id !== id || states.get(id)?.scene !== taskScene(id)) return null;
    if (id === 'assistant') return states.get(id).slot;
    return frameDocument && api()?.snapshot().ready && api()?.snapshot().id === taskScene(id) ? frameDocument : null;
  }
  function taskFacts(id, doc, book) {
    const remember = (key, value) => { if (value) book.seen.add(key); };
    if (id === 'settings') {
      remember('model-check', taskText(doc, '.school-model-connection [role="status"]', '未匹配到已批准申请'));
      remember('speech-result', taskNode(doc, 'textarea[aria-label="语音识别结果，可选择复制"]')?.value.includes('【仿真转写结果】'));
      remember('theme-dark', doc.documentElement?.dataset.theme === 'dark' && taskNode(doc, 'input[name="theme-mode"][value="dark"]:checked'));
      remember('theme-light', book.seen.has('theme-dark') && doc.documentElement?.dataset.theme === 'light' && taskNode(doc, 'input[name="theme-mode"][value="light"]:checked'));
    }
    if (id === 'assignments') remember('file-picker', taskText(doc, '[role="dialog"]', '取消选择文件'));
    if (id === 'messages') remember('mail-review', taskNode(doc, '.mail-compose-review'));
    if (id === 'messages') remember('mail-sent', taskText(doc, '.mail-compose-result', '未发送真实邮件'));
    if (id === 'cloud') {
      remember('share-target', taskNode(doc, '.drive-share-target')?.textContent.trim());
      remember('share-created', taskText(doc, '[role="dialog"]', '分享已创建并核验') && taskNode(doc, '.drive-share-body input[readonly][value^="https://example.invalid/share/"]'));
    }
    if (id === 'media') {
      remember('lecture', taskText(doc, 'h1,h2,h3,h4,p', '从问题到模型'));
      remember('slides', taskNode(doc, 'img[alt="录像课件第 1 页"]')?.complete);
      const canvas = taskNode(doc, '.pdf-rendered-page canvas');
      remember('media-pdf', canvas && canvas.width > 0 && canvas.height > 0);
    }
    if (id === 'web') remember('original-web', taskNode(doc, '#ai-side-tab-browser[aria-selected="true"]') && taskNode(doc, 'input[aria-label="当前网页地址"]')?.value.includes('shuiyuan'));
    if (id === 'mcp') remember('mcp-config', taskText(doc, '[role="dialog"]', '本机只读资料 服务配置'));
  }
  function taskManualEvidence(id, index, doc, book) {
    const node = selector => taskNode(doc, selector), text = (selector, value) => taskText(doc, selector, value);
    const match = node('.content-search-count')?.textContent.match(/(\d+)\s*\/\s*(\d+)/);
    const search = node('input[aria-label="搜索文档正文"],input[aria-label="搜索文档"]');
    const highlighted = search?.value.trim() && match && Number(match[2]) > 0 && node('mark[data-search-current="true"]');
    let proof = false, fingerprint = '';
    if (id === 'overview') proof = book.seen.has('overview-' + index) && overviewEvidence(index);
    if (id === 'settings') proof = index === 0 ? book.seen.has('model-check') : index === 1 ? book.seen.has('speech-result') : book.seen.has('theme-dark') && book.seen.has('theme-light') && text('.configuration-grid', 'AI 模型');
    if (id === 'calendar') {
      const connected = text('button[aria-label="配置 Mac 日历连接"]', '双向连接');
      const local = node('[data-schedule-source="local-sync"]');
      const manual = node('[data-schedule-source="manual"]');
      const title = book.eventTitle;
      const savedDetails = title && [...doc.querySelectorAll('[role="dialog"]')].some(item => taskVisible(item) && !item.matches('.v2-event-form') && !item.querySelector('.v2-event-form') && item.textContent.includes(title));
      proof = index === 0 ? connected && (text('[aria-label="演示连接结果"]', '新增') || local) : index === 1 ? title && (savedDetails || manual?.textContent.includes(title)) : connected && local && manual && text('[aria-label="日程同步结果"]', '手动添加');
      fingerprint = [connected, local?.textContent, manual?.textContent, title].join('|');
    }
    if (id === 'materials') proof = index === 0 ? text('.v2-material-row', '文本表示') : index === 1 ? highlighted && node('.pdf-rendered-page canvas') : highlighted && Number(match[1]) >= 2 && book.seen.has('next-match');
    if (id === 'knowledge') proof = index === 0 ? node('input[placeholder="课程名、知识点或公式关键词"]')?.value.trim() && node('.v2-knowledge-file-row') : index === 1 ? highlighted : highlighted && Number(match[1]) >= 2 && book.seen.has('next-match');
    if (id === 'materials' || id === 'knowledge') fingerprint = [search?.value, match?.[0], node('.v2-material-row,.v2-knowledge-file-row')?.textContent].join('|');
    if (id === 'assignments') proof = index === 0 ? book.seen.has('file-picker') && book.seen.has('cancel-picker') && !text('[role="dialog"]', '取消选择文件') : index === 1 ? text('button', '准备提交本地文件') && book.seen.has('choose-file') : text('.submission-success[role="status"]', '演示提交已验证（隔离状态）');
    if (id === 'messages') {
      const recipient = node('.mail-compose-dialog label input')?.value.trim(), subject = node('.mail-compose-dialog input[maxlength="200"]')?.value.trim(), body = node('.mail-compose-dialog textarea')?.value.trim();
      const draft = recipient && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(recipient) && subject && body;
      proof = index === 0 ? draft : index === 1 ? draft && book.seen.has('mail-review') && book.seen.has('return-draft') && !node('.mail-compose-review') : book.seen.has('mail-sent');
      fingerprint = [recipient, subject, body, node('.mail-compose-result')?.textContent].join('|');
    }
    if (id === 'cloud') proof = index === 0 ? book.seen.has('share-target') : index === 1 ? book.seen.has('share-created') : text('.drive-share-row', '仿真分享');
    if (id === 'media') {
      const video = node('video');
      proof = index === 0 ? video?.readyState >= 1 && node('.video-transcript-segment[aria-current="true"]') && book.seen.has('subtitle-seek') : index === 1 ? book.seen.has('lecture') && book.seen.has('slides') && book.seen.has('media-pdf') : video?.readyState >= 2 && !video.paused && book.seen.has('subtitle-return') && node('.video-transcript-segment:first-child[aria-current="true"]');
    }
    if (id === 'web') proof = index === 0 ? node('#ai-side-tab-community[aria-selected="true"]') && text('aside[aria-label="AI 辅助侧栏"]', '社区阅读') : index === 1 ? node('input[aria-label="搜索水源话题"]')?.value.trim() && book.seen.has('more-replies') && text('.shuiyuan-panel', '独立完成') : book.seen.has('original-web') && book.seen.has('topic-list') && node('.shuiyuan-title') && node('#ai-side-tab-community[aria-selected="true"]');
    if (id === 'mcp') proof = index === 0 ? text('.extension-rows', '本机只读资料') && text('.extension-library', 'DuckDuckGo') : index === 1 ? text('[aria-label="MCP 搜索结果"]', 'AI/MCP 仿真搜索结果') && node('input[aria-label="MCP 测试搜索词"]')?.value.trim() : book.seen.has('mcp-config') && !node('.extension-modal[role="dialog"]') && text('.extension-rows', '本机只读资料');
    if (id === 'assistant') {
      const state = window.__SJTU_SURVEY_STORY__?.snapshot(), host = node('.ss-survey-host');
      proof = index === 0 ? doc.querySelectorAll('.ss-info[aria-label="问卷内容提要"] .ss-question-outline > li').length === 22 : index === 1 ? state?.sourceTime >= 277 && state.toolCount === 7 && node('.ss-result') && !state.error : state?.panelOpen && state.surveyReady && !state.error && window.__SJTU_SURVEY_PREVIEW__?.snapshot(host)?.questionCount === 22;
      fingerprint = [state?.phase, state?.panelOpen, state?.surveyReady].join('|');
    }
    return { verified: Boolean(proof), fingerprint: fingerprint || 'completed', message: '已根据当前预览中的实际结果核验完成。' };
  }
  function taskWatch(id, target = taskCurrent(id)) {
    const book = taskBook(id);
    if (!target || book.watch === target) return;
    book.cleanup?.(); book.watch = target;
    const handler = event => {
      if (!event.isTrusted || runningTask || taskCurrent(id) !== target) return;
      const element = event.target?.closest ? event.target : event.target?.parentElement;
      if (!element) return;
      book.manualSerial++;
      const label = element.closest('button,summary')?.textContent || '';
      if (event.type === 'click' && element.closest('button[aria-label="下一个匹配"]')) book.seen.add('next-match');
      if (label.includes('取消选择文件')) book.seen.add('cancel-picker');
      if (element.closest('[role="dialog"]') && /\.(pdf|docx?|xlsx?)\b/i.test(label)) book.seen.add('choose-file');
      if (label.includes('返回修改')) book.seen.add('return-draft');
      if (label.includes('读取更多回复')) book.seen.add('more-replies');
      if (label.includes('返回话题列表')) book.seen.add('topic-list');
      if (element.closest('.video-transcript-segment')) book.seen.add('subtitle-seek');
      if (element.closest('.video-transcript-segment:first-child')) book.seen.add('subtitle-return');
      if (id === 'overview') {
        if (element.closest('.v2-summary')) book.seen.add('overview-0');
        if (element.closest('.v2-agenda-scroll')) book.seen.add('overview-2');
        if (element.closest('.v2-section')?.querySelector('h2')?.textContent === '最近截止') book.seen.add('overview-1');
      }
      if (id === 'calendar') book.eventTitle = target.querySelector('.v2-event-form label:first-child input')?.value.trim() || book.eventTitle;
      const inputChanged = event.type === 'input' || event.type === 'change';
      const action = (index, matches) => { if (matches && ['click', 'input', 'change'].includes(event.type)) book.actions.set(index, book.manualSerial); };
      action(2, element.closest('button[aria-label="下一个匹配"]'));
      if (id === 'calendar') { action(0, label.includes('连接 Mac 日历')); action(1, element.closest('.v2-event-form')); action(2, label.includes('查看日程时段') || element.closest('[aria-label="日历视图"]')); }
      if (id === 'materials') { action(0, /秋季学期|文本分析与大模型|课件/.test(label) || element.closest('.v2-material-row')); action(1, element.closest('.v2-material-row') || inputChanged && element.closest('input[aria-label="搜索文档正文"]')); }
      if (id === 'knowledge') { action(0, element.closest('input[placeholder="课程名、知识点或公式关键词"],button[aria-label="搜索正文"]')); action(1, element.closest('.v2-knowledge-file-row') || inputChanged && element.closest('input[aria-label="搜索文档"]')); }
      if (id === 'settings') { action(0, element.closest('.config-dialog,.school-model-connection')); action(1, element.closest('.speech-config-dialog')); action(2, element.closest('.theme-option')); }
      if (id === 'assignments') { action(0, /选择本地文件|取消选择文件/.test(label)); action(1, element.closest('[role="dialog"]')); action(2, /确认提交|准备提交/.test(label)); }
      if (id === 'messages') { action(0, element.closest('.mail-compose-dialog input,.mail-compose-dialog textarea')); action(1, /确认邮件|返回修改/.test(label)); action(2, /确认发送/.test(label)); }
      if (id === 'cloud') { action(0, element.closest('.drive-share-target') || /分享/.test(label)); action(1, element.closest('.drive-share-body')); action(2, label.includes('管理分享')); }
      if (id === 'media') { action(0, element.closest('.video-transcript-segment')); action(1, /讲义|课件|文件预览/.test(label)); action(2, element.closest('.video-transcript-segment:first-child')); }
      if (id === 'web') { action(0, element.closest('#ai-side-tab-community')); action(1, element.closest('.shuiyuan-panel')); action(2, /原始主题|返回话题列表|最新话题/.test(label)); }
      if (id === 'mcp') { action(0, /导入配置/.test(label)); action(1, element.closest('input[aria-label="MCP 测试搜索词"]') || /测试搜索|重新连接/.test(label)); action(2, element.closest('button[aria-label="关闭配置窗口"]')); }
      if (id === 'assistant') { action(0, element.closest('.ss-input-filename,.ss-attachment-message')); action(1, element.closest('.ss-control-primary')); action(2, element.closest('.ss-fill-link,.sjtu-survey-form')); }
      if (id === 'overview') for (let index = 0; index < 3; index++) action(index, book.seen.has('overview-' + index));
      taskFacts(id, target, book);
    };
    const events = ['pointerdown', 'click', 'input', 'change', 'wheel', 'keydown'];
    events.forEach(type => target.addEventListener(type, handler, true));
    book.cleanup = () => events.forEach(type => target.removeEventListener(type, handler, true));
  }
  function taskObserve(id) {
    const target = taskCurrent(id), book = taskBook(id);
    if (!target || runningTask || book.observing) return;
    taskWatch(id, target);
    if (!book.manualSerial) return;
    book.observing = true;
    try {
      taskFacts(id, target, book);
      for (let index = 0; index < 3; index++) {
        const evidence = taskManualEvidence(id, index, target, book);
        if (!evidence.verified || !(book.actions.get(index) > 0)) continue;
        const previous = book.fingerprints.get(index);
        const serial = book.actions.get(index);
        // 同一次动作只发布一次；后续真实操作可以再次完成已取消的项目。
        if (previous && previous.serial >= serial) continue;
        book.fingerprints.set(index, { fingerprint: evidence.fingerprint, serial });
        taskPublish(id, index, { ok: true, verified: true, source: 'manual-observed', message: evidence.message });
      }
      book.observedSerial = book.manualSerial;
    } finally {
      book.observing = false;
    }
  }
  function taskCanContinue(id, index) {
    const doc = taskCurrent(id);
    if (!doc) return false;
    const node = selector => taskNode(doc, selector);
    if (id === 'materials' || id === 'knowledge') {
      if (index === 1) return Boolean(node(id === 'materials' ? '.v2-material-row' : '.v2-knowledge-file-row'));
      return /^1\s*\//.test(node('.content-search-count')?.textContent.trim() || '') && Boolean(node('mark[data-search-current="true"]')) && Boolean(node('button[aria-label="下一个匹配"]:enabled'));
    }
    if (id === 'calendar') return index === 1 ? !node('.v2-event-form,[role="dialog"]') && taskText(doc, 'button[aria-label="配置 Mac 日历连接"]', '双向连接') : taskText(doc, '[role="dialog"]', '课件复习 · 手动添加');
    if (id === 'settings') return Boolean(node('.configuration-grid')) && !node('.config-dialog,.speech-config-dialog');
    if (id === 'assignments') return index === 2 && taskText(doc, 'button', '准备提交本地文件');
    if (id === 'messages') return taskPostcondition(id, 0) && !node('.mail-compose-review');
    if (id === 'cloud') return Boolean(node(index === 1 ? '.drive-share-target' : '.drive-share-body input[readonly][value^="https://example.invalid/share/"]'));
    if (id === 'mcp') return index === 1 ? !node('.extension-modal[role="dialog"]') && taskText(doc, '.extension-rows', '本机只读资料') : taskText(doc, '[aria-label="MCP 搜索结果"]', 'AI/MCP 仿真搜索结果');
    return false;
  }
  function overviewEvidence(index) {
    const doc = frameDocument;
    const view = doc?.querySelector('.workspace-scene[data-workspace-state="active"] .v2-overview');
    if (!taskVisible(view) || doc.defaultView.location.hash !== '#/overview') return null;
    let node, message;
    if (index === 0) {
      node = view.querySelector('.v2-summary[aria-label="学习概览"]');
      const values = [...(node?.querySelectorAll('button strong') || [])].map(item => item.textContent.trim());
      if (values.length < 3 || values.some(value => !/^\d+\+?$/.test(value))) return null;
      message = '已读取截止事项、未读邮件与今日日程数量。';
    } else if (index === 1) {
      node = [...view.querySelectorAll('.v2-section')].find(item => item.querySelector('h2')?.textContent === '最近截止');
      if (!node || !(node.querySelector('.v2-content-row') || node.textContent.includes('暂无待截止事项'))) return null;
      message = '已确认最近截止事项，保持首页概览。';
    } else {
      node = view.querySelector('.v2-agenda-scroll[aria-label="今日日程，可上下滚动"]');
      if (!node || !(node.querySelector('.v2-agenda-item') || node.textContent.includes('今天暂无日程'))) return null;
      if (/正在读取日程|尚未完整读取/.test(node.textContent)) return null;
      message = '已确认今日日程，保持首页概览。';
    }
    if (!taskVisible(node)) return null;
    return { node, message };
  }
  function taskPostcondition(id, index) {
    const doc = frameDocument;
    if (!doc) return false;
    if (id === 'messages' && index === 0) {
      return doc.querySelector('.mail-compose-dialog label input')?.value === 'student@example.invalid' &&
        doc.querySelector('.mail-compose-dialog input[maxlength="200"]')?.value === '本机课件阅读问题清单' &&
        Boolean(doc.querySelector('.mail-compose-dialog textarea')?.value.includes('此邮件只用于演示'));
    }
    if (id === 'assignments' && index === 0) return ![...doc.querySelectorAll('[role="dialog"]')].some(node => taskVisible(node) && node.textContent.includes('取消选择文件'));
    if (id === 'mcp' && index === 2) return doc.querySelector('.extension-rows')?.textContent.includes('本机只读资料') === true;
    return true;
  }
  async function taskPrepareGallery(id, index, scene, check, waitFor) {
    const mount = window.__SJTU_TASK_GALLERY_MOUNT__, previous = window.__SJTU_TASK_GALLERY_INSTANCE__;
    if (!mount || !previous) throw new Error('独立任务预览暂未准备好。');
    const previousApi = previous.getApi() || api();
    const container = document.createElement('div');
    container.className = 'task-gallery-container';
    container.dataset.taskPreparation = 'true';
    container.style.cssText = 'position:fixed;left:-24000px;top:0;width:1280px;height:900px;pointer-events:none';
    document.getElementById('root').append(container);
    const next = mount(container);
    previous.container.inert = true;
    let committed = false;
    try {
      const preparedApi = await waitFor(() => next.getApi());
      check(); preparedApi.select(scene, { reveal: false });
      await waitFor(() => next.getApi()?.snapshot().id === scene && next.getApi().snapshot().ready);
      const plan = taskPlans[id], first = plan[1][index][0];
      const prefix = Array.from({ length: first }, (_, step) => step);
      if (prefix.length) {
        let result, preparationError, settled = false;
        next.getApi().run(scene, .05, { stepIndices: prefix }).then(rows => {
          result = rows; settled = true;
        }, error => {
          preparationError = error; settled = true;
        });
        // 持续检查取消和切页，及时由 finally 清理实例，不等待准备自然结束。
        await waitFor(() => settled);
        check();
        if (preparationError) throw preparationError;
        if (result.length !== prefix.length || result.some(row => row.status !== 'passed')) throw new Error('这项任务的起点暂未准备好，请重试。');
      }
      const doc = container.querySelector('iframe.gallery-frame')?.contentDocument;
      if (!doc || doc.readyState !== 'complete') throw new Error('独立任务页面暂未加载完成。');
      check();
      previous.dispose();
      window.__SJTU_TASK_GALLERY_INSTANCE__ = next;
      window.__SJTU_GALLERY__ = next.getApi();
      container.style.cssText = 'width:100%;min-width:0';
      delete container.dataset.taskPreparation;
      frameDocument = doc;
      listenManual(doc);
      taskReset(id); taskWatch(id, doc);
      committed = true;
    } finally {
      if (!committed) {
        next.dispose();
        previous.container.inert = false;
        if (!previous.disposed) window.__SJTU_GALLERY__ = previousApi;
      }
    }
  }
  async function runTask(id, index, options = {}) {
    const module = modules.find(item => item.id === id), signal = options.signal;
    const rejected = message => ({ ok: false, verified: false, scene: taskScene(id), message });
    if (!module || !Number.isInteger(index) || index < 0 || index > 2 || active !== module || closed || document.hidden || signal?.aborted) return rejected('请在当前功能页执行这项操作。');
    if (runningTask) return rejected('请等待当前操作完成。');
    taskObserve(id);
    const current = taskCurrent(id), existing = current && taskManualEvidence(id, index, current, taskBook(id));
    if (existing?.verified && taskBook(id).tasks[index].ok && taskBook(id).tasks[index].verified) return { ...taskBook(id).tasks[index], scene: taskScene(id) };
    const operation = {}; runningTask = operation;
    let token, scene = taskScene(id);
    const aborted = () => closed || document.hidden || active !== module || signal?.aborted || token !== sequence || states.get(id).scene !== scene;
    const check = () => { if (aborted()) throw new DOMException('已停止操作', 'AbortError'); };
    const cancel = () => {
      if (runningTask === operation && active === module && token === sequence) {
        if (id === 'assistant') window.__SJTU_SURVEY_STORY__?.pause();
        else api()?.pause();
      }
    };
    async function waitFor(read, timeout = 18000) {
      const limit = performance.now() + timeout;
      while (performance.now() < limit) {
        check(); const result = read(); if (result) return result;
        await new Promise(resolve => setTimeout(resolve, 80));
      }
      throw new Error('操作暂未完成，请重试或手动体验。');
    }
    try {
      const retry = id !== 'overview' && id !== 'assistant' && taskBook(id).attempted.has(index);
      const prepare = id !== 'overview' && id !== 'assistant' && (retry || index > 0 && !taskCanContinue(id, index) || index === 0 && taskBook(id).manualSerial > 0);
      if (states.get(id).scene !== scene) {
        halt('切换到任务对应的预览', false);
        states.get(id).scene = scene; activate(module, false, true);
      } else {
        states.get(id).manualRequested = true;
        halt('逐项执行操作');
      }
      token = sequence;
      taskBook(id).manualSerial = taskBook(id).observedSerial = 0;
      taskBook(id).seen.clear(); taskBook(id).actions.clear(); taskBook(id).fingerprints.clear();
      taskBook(id).attempted.add(index);
      taskPublish(id, index, { invalidated: true, ok: false, verified: false, message: '' });
      signal?.addEventListener('abort', cancel, { once: true });
      if (id === 'assistant') {
        await waitFor(() => window.__SJTU_SURVEY_STORY__?.snapshot().ready);
        const story = window.__SJTU_SURVEY_STORY__;
        if (index === 0) {
          const button = [...states.get(id).slot.querySelectorAll('button[aria-label="查看问卷内容提要"],.ss-attachment-message')].find(taskVisible);
          if (!button) throw new Error('问卷附件入口暂未打开。');
          button.click();
          await waitFor(() => states.get(id).slot.querySelectorAll('.ss-info[aria-label="问卷内容提要"] .ss-question-outline > li').length === 22);
          states.get(id).slot.querySelector('.ss-info-close')?.click();
        } else {
          states.get(id).slot.querySelector('.ss-info-close')?.click();
          if (!story.prepareTask?.(index, { signal })) throw new Error('问卷任务起点暂未准备好。');
          await waitFor(() => { const state = story.snapshot(); return state.sourceTime >= 277 && state.toolCount === 7 && taskVisible(states.get(id).slot.querySelector('.ss-result')); });
          story.pause();
          if (index === 2) {
            states.get(id).slot.querySelector('.ss-fill-link')?.click();
            await waitFor(() => {
              const state = story.snapshot(), host = states.get(id).slot.querySelector('.ss-survey-host');
              if (state.error) throw new Error(state.error);
              return state.panelOpen && state.surveyReady && window.__SJTU_SURVEY_PREVIEW__?.snapshot(host)?.questionCount === 22;
            });
          }
        }
        check();
        return taskPublish(id, index, { ok: true, verified: true, message: ['已读取附件中的 22 道问题。', '已核对会话、工具调用和问卷创建结果。', '22 题问卷已打开，可直接填写。'][index] });
      }
      await waitFor(() => frameDocument && api()?.snapshot().ready && api()?.snapshot().id === scene);
      if (prepare) {
        await taskPrepareGallery(id, index, scene, check, waitFor);
        taskBook(id).attempted.add(index);
      }
      live.inert = false; live.dataset.manual = 'true';
      taskWatch(id, frameDocument);
      if (id === 'overview') {
        const evidence = await waitFor(() => overviewEvidence(index));
        evidence.node.animate?.([{ opacity: .5 }, { opacity: 1 }], { duration: reduced() ? 0 : 360, easing: 'ease-out' });
        check();
        return taskPublish(id, index, { ok: true, verified: true, message: evidence.message });
      }
      const plan = taskPlans[id], book = taskBook(id);
      const sceneData = api().scenes.find(item => item.id === scene);
      if (!sceneData) throw new Error('任务对应预览暂不可用。');
      {
        const part = index;
        check();
        book.attempted.add(part);
        const [first, last] = plan[1][part];
        const indices = Array.from({ length: last - first + 1 }, (_, offset) => first + offset);
        if (indices.some(step => !sceneData.steps[step])) throw new Error('预览步骤不完整。');
        setStatus(module, 'playing', '正在执行第 ' + (part + 1) + ' 项操作');
        const result = await api().run(scene, .65, { stepIndices: indices });
        check(); updateRecords(module, result);
        const verified = result.length === indices.length && result.every(row => row.status === 'passed') && taskPostcondition(id, part);
        const message = verified ? '已完成并核验：' + result.at(-1).label : result.find(row => row.status === 'failed')?.detail || '结果未能确认，可以重试或手动完成。';
        if (verified) {
          const evidence = taskManualEvidence(id, part, frameDocument, book);
          book.fingerprints.set(part, { fingerprint: evidence.fingerprint, serial: book.actions.get(part) || 0 });
        }
        taskPublish(id, part, { ok: verified, verified, message });
        if (!verified) {
          setStatus(module, 'paused', '这项操作未完成，可重试或自己操作');
          return { ...book.tasks[index], scene };
        }
      }
      setStatus(module, 'ready', '这项操作已完成，可以继续体验');
      return { ...book.tasks[index], scene };
    } catch (error) {
      cancel();
      if (aborted() || error.name === 'AbortError') {
        if (active === module && token === sequence && !closed) setStatus(module, 'paused', '已停止操作，可以重试');
        return rejected('已停止操作，返回后可以重试。');
      }
      setStatus(module, 'paused', '这项操作未完成，可重试或自己操作');
      return taskPublish(id, index, { ok: false, verified: false, message: String(error.message || error) });
    } finally {
      signal?.removeEventListener('abort', cancel);
      if (runningTask === operation) runningTask = null;
    }
  }
  return { runTask, taskSnapshot, taskReset, taskDispose };
}

export function enhanceTasks(input) {
  let html = input.replace(/\n[ \t]*\/\* sjtu-task-api-start \*\/[\s\S]*?\/\* sjtu-task-api-end \*\/\n/g, '');
  const anchor = '  async function play(module, token) {';
  if (html.split(anchor).length !== 2) throw new Error('无法唯一定位任务宿主。');
  const source = taskRuntime.toString();
  const body = source.slice(source.indexOf('{') + 1, source.lastIndexOf('}')).replace('  return { runTask, taskSnapshot, taskReset, taskDispose };', '');
  html = html.replace(anchor, '\n  /* sjtu-task-api-start */\n' + body + '\n  /* sjtu-task-api-end */\n' + anchor);
  const original = '    autoplay ??= !reduced() && !state.manualRequested;';
  const policy = '    /* sjtu-task-autoplay-policy */\n    autoplay ??= module.id === "assistant" && state.scene === "survey-story" && !reduced() && !state.manualRequested;\n    if (module.id === "overview") {autoplay = false;state.scene = "product-overview";}';
  if (html.includes(original)) html = html.replace(original, policy);
  else if (!html.includes(policy)) throw new Error('无法定位逐项演示策略。');
  const contextAnchor = '    const state = states.get(module.id);\n    /* sjtu-task-autoplay-policy */';
  const contextHook = '    const state = states.get(module.id);\n    /* sjtu-task-context */ taskReset(module.id);\n    /* sjtu-task-autoplay-policy */';
  if (html.includes(contextAnchor)) html = html.replace(contextAnchor, contextHook);
  else if (!html.includes(contextHook)) throw new Error('无法定位预览实例与任务证据。');
  const watchAnchor = '        frameDocument = doc;\n        listenManual(doc);';
  const watchHook = '        frameDocument = doc;\n        /* sjtu-task-watch */ taskWatch(module.id, doc);\n        listenManual(doc);';
  if (html.includes(watchAnchor)) html = html.replace(watchAnchor, watchHook);
  else if (!html.includes(watchHook)) throw new Error('无法定位真实操作的就绪监听。');
  const surveyAnchor = 'demo.mount(host);demo.activate({autoplay:Boolean(autoplay)});';
  const surveyHook = surveyAnchor + '/* sjtu-task-survey-watch */taskWatch(module.id,state.slot);';
  if (!html.includes('/* sjtu-task-survey-watch */')) {
    if (!html.includes(surveyAnchor)) throw new Error('无法定位问卷操作的就绪监听。');
    html = html.replace(surveyAnchor, surveyHook);
  }
  const cleanupAnchor = 'function cleanup() {closed=true;halt();';
  const cleanupHook = 'function cleanup() {/* sjtu-task-cleanup */taskDispose();closed=true;halt();';
  if (html.includes(cleanupAnchor)) html = html.replace(cleanupAnchor, cleanupHook);
  else if (!html.includes(cleanupHook)) throw new Error('无法定位任务观察器清理。');
  const apiAnchor = '      navigate, cancelNavigation:interruptNavigation,';
  const apiExtension = '      /* sjtu-task-methods */ runTask, taskSnapshot,\n' + apiAnchor;
  if (!html.includes('/* sjtu-task-methods */')) {
    if (html.split(apiAnchor).length !== 2) throw new Error('无法定位任务公共接口。');
    html = html.replace(apiAnchor, apiExtension);
  }
  return html;
}
