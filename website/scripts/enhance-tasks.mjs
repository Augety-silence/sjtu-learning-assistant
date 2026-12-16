/** 将常显任务清单连接到原应用的逐项操作和结果。 */
function taskRuntime(frameDocument, modules, active, closed, sequence, states, api, halt, activate, live, reduced, setStatus, updateRecords) {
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
  const taskScene = id => id === 'overview' ? 'product-overview' : id === 'assistant' ? 'survey-story' : taskPlans[id]?.[0];
  function taskBook(id) {
    const scene = taskScene(id);
    let book = taskBooks.get(id);
    if (!book) {
      book = { scene, attempted: new Set(), tasks: Array.from({ length: 3 }, (_, index) => ({ index, ok: false, verified: false, message: '', revision: 0 })) };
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
    // 完成证据只来自实际执行；取消后的旧快照不产生新 revision。
    return { scene: book.scene, tasks: book.tasks.map(row => ({ ...row })) };
  }
  function taskReset(id) {
    if (!taskBooks.has(id)) return;
    const book = taskBook(id); book.attempted.clear();
    book.tasks.forEach(row => taskPublish(id, row.index, { invalidated: true, ok: false, verified: false, message: '' }));
  }
  const taskVisible = node => Boolean(node && !node.closest('[hidden],[inert],[aria-hidden="true"]') && node.getBoundingClientRect().width > 0 && node.getBoundingClientRect().height > 0);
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
  async function runTask(id, index, options = {}) {
    const module = modules.find(item => item.id === id), signal = options.signal;
    const rejected = message => ({ ok: false, verified: false, scene: taskScene(id), message });
    if (!module || !Number.isInteger(index) || index < 0 || index > 2 || active !== module || closed || document.hidden || signal?.aborted) return rejected('请在当前功能页执行这项操作。');
    if (runningTask) return rejected('请等待当前操作完成。');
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
      if (states.get(id).scene !== scene || retry) {
        halt('切换到任务对应的预览', false);
        states.get(id).scene = scene; activate(module, false, true);
      } else {
        states.get(id).manualRequested = true;
        halt('逐项执行操作');
      }
      token = sequence;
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
          if (story.snapshot().sourceTime < 277) {
            const playButton = states.get(id).slot.querySelector('.ss-control-primary');
            if (!playButton) throw new Error('问卷演示暂未准备好。');
            if (!story.snapshot().playing) playButton.click();
            await waitFor(() => {
              const state = story.snapshot();
              if (state.error) throw new Error(state.error);
              return state.sourceTime >= 277 && state.toolCount === 7 && taskVisible(states.get(id).slot.querySelector('.ss-result'));
            }, 38000);
          }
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
      live.inert = false; live.dataset.manual = 'true';
      if (id === 'overview') {
        const evidence = await waitFor(() => overviewEvidence(index));
        evidence.node.animate?.([{ opacity: .5 }, { opacity: 1 }], { duration: reduced() ? 0 : 360, easing: 'ease-out' });
        check();
        return taskPublish(id, index, { ok: true, verified: true, message: evidence.message });
      }
      const plan = taskPlans[id], book = taskBook(id);
      const sceneData = api().scenes.find(item => item.id === scene);
      if (!sceneData) throw new Error('任务对应预览暂不可用。');
      for (let part = 0; part <= index; part++) {
        if (part < index && book.tasks[part].ok && book.tasks[part].verified) continue;
        check();
        book.attempted.add(part);
        const [first, last] = plan[1][part];
        const indices = Array.from({ length: last - first + 1 }, (_, offset) => first + offset);
        if (indices.some(step => !sceneData.steps[step])) throw new Error('预览步骤不完整。');
        setStatus(module, 'playing', '正在执行第 ' + (part + 1) + ' 项操作');
        const result = await api().run(scene, 2.2, { stepIndices: indices });
        check(); updateRecords(module, result);
        const verified = result.length === indices.length && result.every(row => row.status === 'passed') && taskPostcondition(id, part);
        const message = verified ? '已完成并核验：' + result.at(-1).label : result.find(row => row.status === 'failed')?.detail || '结果未能确认，可以重试或手动完成。';
        taskPublish(id, part, { ok: verified, verified, message });
        if (!verified) {
          setStatus(module, 'paused', '这项操作未完成，可重试或自己操作');
          return part === index ? { ...book.tasks[index], scene } : taskPublish(id, index, { ok: false, verified: false, message: '前一项操作未完成，请先完成后重试。' });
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
  return { runTask, taskSnapshot, taskReset };
}

export function enhanceTasks(input) {
  let html = input.replace(/\n[ \t]*\/\* sjtu-task-api-start \*\/[\s\S]*?\/\* sjtu-task-api-end \*\/\n/g, '');
  const anchor = '  async function play(module, token) {';
  if (html.split(anchor).length !== 2) throw new Error('无法唯一定位任务宿主。');
  const source = taskRuntime.toString();
  const body = source.slice(source.indexOf('{') + 1, source.lastIndexOf('}')).replace('  return { runTask, taskSnapshot, taskReset };', '');
  html = html.replace(anchor, '\n  /* sjtu-task-api-start */\n' + body + '\n  /* sjtu-task-api-end */\n' + anchor);
  const original = '    autoplay ??= !reduced() && !state.manualRequested;';
  const policy = '    /* sjtu-task-autoplay-policy */\n    autoplay ??= module.id === "assistant" && state.scene === "survey-story" && !reduced() && !state.manualRequested;\n    if (module.id === "overview") {autoplay = false;state.scene = "product-overview";}';
  if (html.includes(original)) html = html.replace(original, policy);
  else if (!html.includes(policy)) throw new Error('无法定位逐项演示策略。');
  const contextAnchor = '    const state = states.get(module.id);\n    /* sjtu-task-autoplay-policy */';
  const contextHook = '    const state = states.get(module.id);\n    /* sjtu-task-context */ taskReset(module.id);\n    /* sjtu-task-autoplay-policy */';
  if (html.includes(contextAnchor)) html = html.replace(contextAnchor, contextHook);
  else if (!html.includes(contextHook)) throw new Error('无法定位预览实例与任务证据。');
  const apiAnchor = '      navigate, cancelNavigation:interruptNavigation,';
  const apiExtension = '      /* sjtu-task-methods */ runTask, taskSnapshot,\n' + apiAnchor;
  if (!html.includes('/* sjtu-task-methods */')) {
    if (html.split(apiAnchor).length !== 2) throw new Error('无法定位任务公共接口。');
    html = html.replace(apiAnchor, apiExtension);
  }
  return html;
}
