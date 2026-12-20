/* 双短线保留；只有当前预览的新核验结果才获得一次定位反馈。 */
(function () {
  'use strict';
  window.__SJTU_CHAPTER_MOTION__?.cleanup();
  var reduced = matchMedia('(prefers-reduced-motion: reduce)'), narrow = matchMedia('(max-width:760px)');
  var fields = [], seen = new Set(), removers = [], latestRevision = 0;
  var stopped = false, suspended = false, changes = 0, timer = 0, feedbackCount = 0, active = null;
  var observer = null, resize = null, mutation = null, shell = null;
  var svgNS = 'http://www.w3.org/2000/svg';
  function on(target, type, handler, options) {
    target.addEventListener(type, handler, options);
    removers.push(function () { target.removeEventListener(type, handler, options); });
  }
  function mediaOn(query, handler) {
    if (query.addEventListener) on(query, 'change', handler);
    else { query.addListener(handler); removers.push(function () { query.removeListener(handler); }); }
  }
  function cancelFeedback() {
    if (!active) return;
    var previous = active; active = null; previous.dispose(); previous.animation.cancel();
  }
  function visible(node) {
    if (!node || !node.isConnected || node.closest('[hidden],[inert],[aria-hidden="true"]')) return false;
    var box = node.getBoundingClientRect(), view = node.ownerDocument.defaultView;
    if (!(box.width > 0 && box.height > 0 && box.bottom > 0 && box.top < view.innerHeight &&
      box.right > 0 && box.left < view.innerWidth)) return false;
    for (var parent = node; parent; parent = parent.parentElement) {
      var css = view.getComputedStyle(parent);
      if (css.display === 'none' || css.visibility === 'hidden' || css.visibility === 'collapse' || css.opacity === '0') return false;
      if (parent !== node) {
        var clip = parent.getBoundingClientRect();
        if (/(auto|scroll|hidden|clip)/.test(css.overflowY || css.overflow) && (box.bottom <= clip.top || box.top >= clip.bottom)) return false;
        if (/(auto|scroll|hidden|clip)/.test(css.overflowX || css.overflow) && (box.right <= clip.left || box.left >= clip.right)) return false;
      }
    }
    try { return !view.frameElement || visible(view.frameElement); } catch (_) { return false; }
  }
  function pageVisible(field) { return field.page.classList.contains('is-current') && visible(field.page); }
  function focused(target) {
    if (target === target.ownerDocument.activeElement) return true;
    try { return target.matches(':focus-visible'); } catch (_) { return false; }
  }
  function permitted(field) {
    if (stopped || suspended || document.hidden || reduced.matches || !field.visible || !pageVisible(field)) return false;
    try { return window.__SJTU_SCROLL_SHOWCASE__?.snapshot?.().active === field.page.id; }
    catch (_) { return false; }
  }
  function cancelIfUnavailable() {
    if (active && (!permitted(active.field) || !visible(active.target) || focused(active.target))) cancelFeedback();
  }
  function geometry(field) {
    var page = field.page.getBoundingClientRect(), copy = field.copy.getBoundingClientRect(), demo = field.demo.getBoundingClientRect();
    if (!page.width || !demo.width) { field.svg.style.visibility = 'hidden'; return; }
    field.svg.setAttribute('viewBox', '0 0 ' + page.width + ' ' + page.height);
    // 所有端点与控制点均在横向留白内；窄缝与上下排列时不绘制。
    var left = copy.right - page.left + 16, right = demo.left - page.left - 16, gap = right - left;
    if (narrow.matches || gap < 24 || page.height < 72) { field.svg.style.visibility = 'hidden'; return; }
    var span = Math.min(gap, 110), x0 = left + (gap - span) / 2, x1 = x0 + span;
    var middle = (copy.top + copy.height * .7 + demo.top + demo.height * .6) / 2 - page.top;
    middle = Math.max(36, Math.min(page.height - 36, middle));
    field.svg.style.visibility = 'visible';
    field.lines.forEach(function (path, i) {
      var shift = (i - .5) * 7, y0 = middle + 18 + shift, y1 = middle - 18 + shift;
      path.setAttribute('d', 'M ' + x0 + ' ' + y0 + ' C ' + (x0 + span * .33) + ' ' + y0 + ' ' + (x0 + span * .65) + ' ' + y1 + ' ' + x1 + ' ' + y1);
    });
    changes++;
  }
  function add(page) {
    if (seen.has(page)) return;
    var copy = page.querySelector('.story-copy'), demo = page.querySelector('.story-demobox');
    if (!copy || !demo) return;
    seen.add(page);
    var svg = document.createElementNS(svgNS, 'svg');
    svg.classList.add('story-connections'); svg.setAttribute('aria-hidden', 'true'); svg.setAttribute('focusable', 'false');
    var field = { page: page, copy: copy, demo: demo, svg: svg, lines: [], visible: visible(page) };
    for (var i = 0; i < 2; i++) { var path = document.createElementNS(svgNS, 'path'); svg.append(path); field.lines.push(path); }
    page.prepend(svg); fields.push(field); geometry(field);
    observer?.observe(page); resize?.observe(copy); resize?.observe(demo); resize?.observe(page);
  }
  function changed() { if (!stopped) { fields.forEach(geometry); cancelIfUnavailable(); } }
  function find(doc, selector, text) {
    return Array.from(doc.querySelectorAll(selector)).find(function (node) {
      return visible(node) && (text === undefined || node.textContent.includes(text));
    });
  }
  function previewDocument(field) {
    if (field.page.id === 'assistant' && window.__SJTU_SCROLL_SHOWCASE__?.snapshot?.().scene !== 'system-ai-artworks') return field.page.querySelector('.story-preview') || field.demo;
    try {
      var frame = document.querySelector('.story-live:not([hidden]):not([inert]) iframe.gallery-frame');
      return visible(frame) ? frame.contentDocument : null;
    } catch (_) { return null; }
  }
  function resultTarget(field, index) {
    var doc = previewDocument(field); if (!doc) return null;
    var node = function (selector, text) { return find(doc, selector, text); };
    // 选择器依据 story-runtime.js:462–501、587–608 的实际核验节点。
    // 事件只携带状态，不携带 DOM；节点不存在时不回退到整窗口演出。
    switch (field.page.id) {
      case 'overview':
        if (index === 0) return node('.workspace-scene[data-workspace-state="active"] .v2-summary[aria-label="学习概览"]');
        if (index === 1) return Array.from(doc.querySelectorAll('.workspace-scene[data-workspace-state="active"] .v2-section')).find(function (item) { return visible(item) && item.querySelector('h2')?.textContent === '最近截止'; });
        return node('.workspace-scene[data-workspace-state="active"] .v2-agenda-scroll[aria-label="今日日程，可上下滚动"]');
      case 'settings': return node(['.school-model-connection [role="status"]', 'textarea[aria-label="语音识别结果，可选择复制"]', '.configuration-grid'][index]);
      case 'calendar': return index === 0 ? node('[aria-label="演示连接结果"]') || node('[data-schedule-source="local-sync"]') : index === 1 ? node('[data-schedule-source="manual"]') : node('[aria-label="日程同步结果"]');
      case 'materials': return node(index === 0 ? '.v2-material-row' : 'mark[data-search-current="true"]', index === 0 ? '文本表示' : undefined);
      case 'knowledge': return node(index === 0 ? '.v2-knowledge-file-row' : 'mark[data-search-current="true"]');
      case 'assignments': return index === 0 ? node('button', '选择本地文件') : index === 1 ? node('button', '准备提交本地文件') : node('.submission-success[role="status"]');
      case 'messages': return node(index < 2 ? '.mail-compose-dialog' : '.mail-compose-result');
      case 'cloud': return index === 0 ? node('.drive-share-target') : index === 1 ? node('.drive-share-body input[readonly][value^="https://example.invalid/share/"]') : node('.drive-share-row', '仿真分享');
      case 'media': return index === 1 ? node('h1,h2,h3,h4,p', '从问题到模型') : node('.video-transcript-segment[aria-current="true"]');
      case 'web': return node(['aside[aria-label="AI 辅助侧栏"]', '.shuiyuan-panel', '.shuiyuan-title'][index]);
      case 'mcp': return node(index === 1 ? '[aria-label="MCP 搜索结果"]' : '.extension-rows');
      case 'assistant':
        if (window.__SJTU_SCROLL_SHOWCASE__?.snapshot?.().scene === 'system-ai-artworks') {
          return node(index === 0 ? '.ai-file-change.is-pending' : '.ai-file-change.is-applied', '课程复习计划.docx');
        }
        return node(['.ss-info[aria-label="问卷内容提要"]', '.ss-result', '.ss-survey-host'][index]);
      default: return null;
    }
  }
  function taskChanged(event) {
    // 真实事件契约：story-runtime.js:413–416，revision 为全局递增整数。
    var result = event.detail;
    if (!result || typeof result.module !== 'string' || !Number.isInteger(result.index) || result.index < 0 || result.index > 2 ||
        !Number.isSafeInteger(result.revision) || result.revision < 1) return;
    var field = fields.find(function (item) { return item.page.id === result.module; });
    if (!field) return;
    if (result.revision <= latestRevision) return;
    // 隐藏或失败事件也记住 revision；回到页面不补播旧成功，迟到旧事件无效。
    latestRevision = result.revision;
    if (active && active.field === field && active.index === result.index) cancelFeedback();
    if (result.ok !== true || result.verified !== true || result.invalidated === true || !permitted(field)) return;
    var target = resultTarget(field, result.index);
    if (!target || !visible(target) || typeof target.animate !== 'function') return;
    // 不覆盖用户当前焦点提示，不移焦点、不滚动，也不改变媒体或正文透明度。
    if (focused(target)) return;
    cancelFeedback();
    var animation;
    try {
      animation = target.animate([
        { outlineStyle: 'solid', outlineWidth: '1px', outlineOffset: '1px', outlineColor: 'rgba(98,98,98,0)' },
        { outlineStyle: 'solid', outlineWidth: '1px', outlineOffset: '1px', outlineColor: 'rgba(98,98,98,.7)', offset: .3 },
        { outlineStyle: 'solid', outlineWidth: '1px', outlineOffset: '1px', outlineColor: 'rgba(98,98,98,0)' }
      ], { duration: 180, easing: 'cubic-bezier(.22,1,.36,1)', fill: 'none' });
    } catch (_) { return; }
    // 仅反馈存在的 180ms 内观察结果文档；iframe 内滚动、隐藏或移除会立即取消。
    var watch = new MutationObserver(cancelIfUnavailable), documents = [document];
    if (target.ownerDocument !== document) documents.push(target.ownerDocument);
    documents.forEach(function (doc) {
      if (doc.documentElement) watch.observe(doc.documentElement, { childList: true, subtree: true, attributes: true,
        attributeFilter: ['class', 'style', 'hidden', 'inert', 'aria-hidden'] });
      doc.addEventListener('scroll', cancelIfUnavailable, true);
      doc.addEventListener('focusin', cancelIfUnavailable, true);
    });
    var dispose = function () { watch.disconnect(); documents.forEach(function (doc) {
      doc.removeEventListener('scroll', cancelIfUnavailable, true); doc.removeEventListener('focusin', cancelIfUnavailable, true);
    }); };
    active = { field: field, index: result.index, revision: result.revision, target: target, animation: animation, dispose: dispose };
    feedbackCount++;
    var release = function () { if (active?.animation === animation) { active.dispose(); active = null; } };
    animation.onfinish = release; animation.oncancel = release;
  }
  function prune() {
    fields = fields.filter(function (field) {
      if (field.page.isConnected && shell.contains(field.page)) return true;
      if (active?.field === field) cancelFeedback();
      observer?.unobserve(field.page); resize?.unobserve(field.copy); resize?.unobserve(field.demo); resize?.unobserve(field.page);
      field.svg.remove(); seen.delete(field.page); return false;
    });
  }
  function init() {
    if (shell || stopped) return Boolean(shell);
    shell = document.querySelector('.story-shell'); if (!shell) return false;
    if (typeof IntersectionObserver === 'function') observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        var field = fields.find(function (item) { return item.page === entry.target; });
        if (field) { field.visible = entry.isIntersecting; if (!field.visible && active?.field === field) cancelFeedback(); }
      });
    });
    if (typeof ResizeObserver === 'function') resize = new ResizeObserver(function (entries) {
      var dirty = new Set();
      entries.forEach(function (entry) { fields.forEach(function (field) { if ([field.page, field.copy, field.demo].includes(entry.target)) dirty.add(field); }); });
      dirty.forEach(geometry); cancelIfUnavailable();
    });
    shell.querySelectorAll('.story-page').forEach(add);
    mutation = new MutationObserver(function (entries) {
      if (entries.some(function (entry) { return entry.type === 'childList'; })) { prune(); shell.querySelectorAll('.story-page').forEach(add); }
      cancelIfUnavailable();
    });
    mutation.observe(shell, { childList: true, subtree: true, attributes: true, attributeFilter: ['class', 'hidden', 'inert', 'aria-hidden'] });
    on(window, 'resize', changed, { passive: true }); on(window, 'scroll', cancelIfUnavailable, { passive: true });
    on(window, 'sjtu:taskchange', taskChanged);
    on(document, 'visibilitychange', cancelIfUnavailable);
    mediaOn(narrow, changed); mediaOn(reduced, cancelIfUnavailable);
    on(window, 'pagehide', function (event) { if (!event.persisted) cleanup(); else { suspended = true; cancelFeedback(); } });
    on(window, 'pageshow', function (event) { if (event.persisted && !stopped) { suspended = false; changed(); } });
    return true;
  }
  function cleanup() {
    if (stopped) return;
    stopped = true; clearInterval(timer); timer = 0; cancelFeedback();
    observer?.disconnect(); resize?.disconnect(); mutation?.disconnect();
    removers.splice(0).forEach(function (off) { off(); });
    fields.forEach(function (field) { field.svg.remove(); }); fields = []; latestRevision = 0; seen.clear();
  }
  window.__SJTU_CHAPTER_MOTION__ = { cleanup: cleanup, snapshot: function () {
    return { ready: Boolean(shell) && !stopped, chapters: fields.length,
      visible: fields.filter(function (field) { return field.visible && field.svg.style.visibility === 'visible'; }).length,
      updates: changes, activeRaf: 0, reducedMotion: reduced.matches, suspended: suspended,
      activeAnimations: active ? 1 : 0, feedbackCount: feedbackCount,
      feedback: active ? { module: active.field.page.id, index: active.index, revision: active.revision } : null };
  } };
  if (!init()) {
    var until = Date.now() + 15000;
    timer = setInterval(function () { if (init() || Date.now() > until) { clearInterval(timer); timer = 0; } }, 80);
  }
}());
