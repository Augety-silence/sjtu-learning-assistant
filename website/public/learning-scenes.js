/* 首末页主要功能相册；示例取自产品演示，不代表实时账户数据。 */
(() => {
  'use strict';
  if (window.top !== window) return;
  window.__SJTU_LEARNING_SCENES__?.cleanup();
  const PERIOD = 5000;
  const SCENES = [
    { id: 'prepare', title: '学习概览', module: 'overview', scene: 'product-overview', layout: 'overview', description: '课程、截止和日程，集中查看安排。', samples: ['最近截止', '未读邮件', '今日日程'] },
    { id: 'reading', title: '课程资料', module: 'materials', scene: 'product-materials', layout: 'document', description: '打开课程讲义，搜索并定位正文。', samples: ['第 3 周 · 文本表示与分类.pdf', '词袋模型将文本映射到词频向量', '下一处匹配'] },
    { id: 'assignment', title: '作业中心', module: 'assignments', scene: 'system-assignment-file', layout: 'assignment', description: '读清作业要求，预演文件选择与提交。', samples: ['实验报告：文本分类基线', '仅选择已嵌入文件', '核对演示回执'] },
    { id: 'outcome', title: '问卷试看', module: 'assistant', scene: 'survey-story', layout: 'survey', description: '回看历史创建过程，试看公开问卷。', samples: ['从一份附件，到一份问卷', '30 秒历史回放', '22 题，可以直接试填'] },
    { id: 'artwork', title: 'AI 作品', module: 'assistant', scene: 'system-ai-artworks', layout: 'document', description: '预览示例 Word，确认后打开并下载。', samples: ['课程复习计划.docx', '知识整理 / 练习复盘 / 成果检查', '另存为 Word'] },
    { id: 'calendar', title: '日程安排', module: 'calendar', scene: 'product-calendar-connect', layout: 'calendar', description: '对照课程与个人日程，自由添加安排。', samples: ['文本分析与大模型', '课件复习 · 手动添加', '课程与个人日程'] },
    { id: 'knowledge', title: '课程知识库', module: 'knowledge', scene: 'product-knowledge', layout: 'search', description: '检索课程关键词，接着阅读相关段落。', samples: ['第3讲 · 文本表示与分类.md', '词袋模型', 'TF-IDF · 逆文档频率'] },
    { id: 'messages', title: '消息与邮件', module: 'messages', scene: 'system-mail-send', layout: 'mail', description: '编辑邮件草稿，检查并预演发送。', samples: ['本周课程讨论安排', '本机课件阅读问题清单', '未发送真实邮件'] },
    { id: 'cloud', title: '文件分享', module: 'cloud', scene: 'workflow-cloud-share', layout: 'files', description: '为资料创建仿真分享，查看分享记录。', samples: ['课程资料', '分享有效期与提取码', '仿真分享记录'] },
    { id: 'media', title: '视频与字幕', module: 'media', scene: 'workflow-media-results', layout: 'media', description: '从字幕定位课堂，再对照仿真讲义。', samples: ['课堂仿真 · 从问题到模型', '字幕与课程讲义', '录像课件第 1 页'] },
    { id: 'web', title: '网页与水源', module: 'web', scene: 'system-ai-community-sidebar', layout: 'web', description: '在侧栏搜索水源话题，接着阅读原文。', samples: ['社区阅读', '读取更多回复', '原始主题'] },
    { id: 'mcp', title: 'MCP 接入', module: 'mcp', scene: 'system-ai-mcp', layout: 'search', description: '导入服务配置，用关键词测试资料查询。', samples: ['DuckDuckGo', '本机只读资料', 'AI / MCP 仿真搜索结果'] },
    { id: 'settings', title: '模型与语音', module: 'settings', scene: 'system-settings-ai', layout: 'settings', description: '检查模型与语音连接，按习惯切换主题。', samples: ['AI 模型配置', '仿真转写结果', '浅色 / 深色主题'] }
  ];
  const saved = window.__SJTU_LEARNING_SCENES_STATE__;
  const memory = saved?.version === 1 && saved.slots instanceof Map ? saved : { version: 1, slots: new Map() };
  window.__SJTU_LEARNING_SCENES_STATE__ = memory;
  const instances = new Map(), removers = [];
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  let stopped = false, suspended = false, sequence = 0, observer = null, intersection = null;
  function on(target, type, handler, options, list = removers) {
    target.addEventListener(type, handler, options); list.push(() => target.removeEventListener(type, handler, options));
  }
  function element(tag, className, text) {
    const node = document.createElement(tag); if (className) node.className = className;
    if (text !== undefined) node.textContent = text; return node;
  }
  function button(label, className) { const node = element('button', className, label); node.type = 'button'; return node; }
  function icon(direction) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('aria-hidden', 'true'); svg.setAttribute('focusable', 'false');
    const path = document.createElementNS(svg.namespaceURI, 'path');
    Object.entries({ d: direction < 0 ? 'M14 6l-6 6 6 6' : 'M10 6l6 6-6 6', fill: 'none', stroke: 'currentColor', 'stroke-width': '1.5', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }).forEach(([key, value]) => path.setAttribute(key, value));
    svg.append(path); return svg;
  }
  function inViewport(node) {
    const rect = node.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0 && rect.bottom > 0 && rect.top < window.innerHeight && rect.right > 0 && rect.left < window.innerWidth;
  }
  function rendered(node) {
    if (!node.isConnected || node.closest('[hidden],[inert],[aria-hidden="true"]')) return false;
    for (let parent = node; parent; parent = parent.parentElement) {
      const css = getComputedStyle(parent);
      if (css.display === 'none' || css.visibility === 'hidden' || css.visibility === 'collapse' || css.opacity === '0') return false;
    }
    return true;
  }
  function visualReasons(state) {
    return [!state.auto && 'manual', reduced.matches && 'reduced-motion', document.hidden && 'hidden', suspended && 'pagehide',
      !state.visible && 'offscreen', !rendered(state.region) && 'hidden-container'].filter(Boolean);
  }
  function reasons(state) { return [...visualReasons(state), state.hover && 'hover', state.focus && 'focus'].filter(Boolean); }
  function save(state) { memory.slots.set(state.key, { sceneId: SCENES[state.index].id, index: state.index, step: 0, auto: state.auto }); }
  function cancelMotion(state) {
    state.animations.splice(0).forEach(animation => animation.cancel());
    state.oldSlide?.remove(); state.oldSlide = null;
    if (state.slide) state.track.replaceChildren(state.slide);
  }
  function schedule(state) {
    save(state); clearTimeout(state.timer); state.timer = 0;
    const paused = reasons(state);
    state.region.dataset.rotation = paused.length ? 'paused' : 'playing';
    state.region.dataset.visual = visualReasons(state).length ? 'paused' : 'playing';
    state.rotation.textContent = state.auto ? '暂停' : '自动';
    state.rotation.setAttribute('aria-label', state.auto ? '暂停自动轮播功能' : '开启自动轮播功能');
    state.rotation.setAttribute('aria-pressed', String(state.auto)); state.rotation.disabled = reduced.matches;
    state.rotation.title = reduced.matches ? '已按系统设置减少动态效果；可手动翻片' : '每 5 秒切换；操作控件或使用键盘时暂停';
    if (paused.length || stopped || !state.host.isConnected) return;
    state.timer = setTimeout(() => {
      state.timer = 0; if (stopped || !state.host.isConnected || reasons(state).length) return;
      selectScene(state, (state.index + 1) % SCENES.length, false, 1);
    }, PERIOD);
  }
  function createSlide(state) {
    const scene = SCENES[state.index], slide = element('article', 'ls-slide');
    slide.setAttribute('role', 'group'); slide.setAttribute('aria-roledescription', '幻灯片'); slide.setAttribute('aria-label', scene.title); slide.dataset.scene = scene.id;
    const mini = element('div', 'ls-mini'); mini.dataset.layout = scene.layout; mini.setAttribute('aria-label', scene.title + '演示示例');
    mini.append(element('div', 'ls-mini-title', scene.samples[0])); const rows = element('div', 'ls-mini-rows');
    scene.samples.slice(1).forEach(text => {
      const row = element('div', 'ls-mini-row'); row.append(element('span', 'ls-mini-mark'), element('span', 'ls-mini-label', text)); rows.append(row);
    });
    const bytes = element('div', 'ls-mini-bar'); bytes.setAttribute('aria-hidden', 'true');
    for (let index = 0; index < 24; index++) {
      const byte = element('span', 'ls-byte'); byte.style.setProperty('--ls-byte-index', String(index)); bytes.append(byte);
    }
    mini.append(rows, bytes); const copy = element('div', 'ls-preview-copy');
    state.previewKind = element('h3', 'ls-preview-kind', scene.title); state.previewText = element('p', 'ls-preview-text', scene.description);
    copy.append(state.previewKind, state.previewText); slide.append(mini, copy); return slide;
  }
  function paint(state, announce = false) {
    const scene = SCENES[state.index]; state.region.dataset.scene = scene.id;
    state.dots.forEach((dot, index) => {
      if (index === state.index) dot.setAttribute('aria-current', 'true'); else dot.removeAttribute('aria-current'); dot.tabIndex = index === state.index ? 0 : -1;
    });
    if (!state.slide || state.slide.dataset.scene !== scene.id) { state.slide = createSlide(state); state.track.replaceChildren(state.slide); }
    state.preview.dataset.source = 'module-preview'; state.detail.setAttribute('aria-live', announce ? 'polite' : 'off');
    state.detail.textContent = state.message || scene.title + '：' + scene.description; state.detail.dataset.state = state.message ? 'loading' : 'idle';
    state.view.textContent = scene.id === 'artwork' ? '查看作品' : scene.id === 'outcome' ? '试看问卷' : '查看功能';
    state.view.href = '#' + scene.module; state.view.dataset.module = scene.module; state.view.dataset.scene = scene.scene;
    state.view.setAttribute('aria-label', '查看功能：' + scene.title); schedule(state);
  }
  function animate(state, oldSlide, direction) {
    if (!oldSlide || visualReasons(state).length || !state.track.animate) return;
    state.oldSlide = oldSlide; oldSlide.setAttribute('aria-hidden', 'true'); oldSlide.setAttribute('inert', '');
    if (direction > 0) state.track.replaceChildren(oldSlide, state.slide); else state.track.replaceChildren(state.slide, oldSlide);
    const frames = direction > 0 ? [{ transform: 'translateX(0)' }, { transform: 'translateX(-100%)' }] : [{ transform: 'translateX(-100%)' }, { transform: 'translateX(0)' }];
    const animation = state.track.animate(frames, { duration: 400, easing: 'cubic-bezier(.22,1,.36,1)', fill: 'both' }); state.animations.push(animation);
    animation.onfinish = () => { oldSlide.remove(); state.oldSlide = null; animation.oncancel = null; state.animations = state.animations.filter(item => item !== animation); animation.cancel(); };
    animation.oncancel = () => { oldSlide.remove(); state.oldSlide = null; state.animations = state.animations.filter(item => item !== animation); };
  }
  function selectScene(state, index, manual = true, direction) {
    if (stopped || !Number.isInteger(index) || index < 0 || index >= SCENES.length) return false;
    const oldIndex = state.index; cancelMotion(state); const oldSlide = state.slide;
    state.index = index; state.message = ''; paint(state, manual);
    if (oldIndex !== index) animate(state, oldSlide, direction || (index > oldIndex ? 1 : -1)); return true;
  }
  function openDemo(state, event) {
    if (event.button > 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault(); event.stopPropagation();
    const scene = SCENES[state.index], module = scene.module, showcase = window.__SJTU_SCROLL_SHOWCASE__, moduleInfo = showcase?.modules?.find(item => item.id === module);
    if (typeof showcase?.select === 'function' && typeof showcase.navigate === 'function' && moduleInfo) {
      try { if (showcase.select(module, scene.scene, false) !== true) throw new Error('场景尚不可用'); showcase.navigate(module); delete window.__SJTU_PENDING_DEMO__; state.message = ''; }
      catch { state.message = '功能入口暂不可用，请再试一次。'; }
    } else {
      window.__SJTU_PENDING_DEMO__ = { module, scene: scene.scene }; window.location.hash = module; state.message = '功能正在加载，就绪后打开所选页面。';
      if (window.__SJTU_LOADING__?.snapshot?.().state === 'failed') window.__SJTU_LOADING__.retry?.();
    }
    paint(state, true);
  }
  function mount(host) {
    if (instances.has(host)) return;
    const key = host.getAttribute('data-learning-scenes') || host.closest('[id]')?.id || 'slot-' + [...document.querySelectorAll('[data-learning-scenes]')].indexOf(host);
    const previous = memory.slots.get(key), footer = key === 'footer' || key === 'story-end' || Boolean(host.closest('.story-footer'));
    const savedIndex = SCENES.findIndex(scene => scene.id === previous?.sceneId);
    const index = savedIndex >= 0 ? savedIndex : Number.isInteger(previous?.index) && previous.index >= 0 && previous.index < SCENES.length ? previous.index : footer ? 3 : 0;
    const region = element('section', 'learning-scenes'); region.setAttribute('data-sjtu-input-isolation', ''); region.setAttribute('role', 'region');
    region.setAttribute('aria-roledescription', '轮播'); region.setAttribute('aria-label', '主要功能相册');
    const preview = element('div', 'ls-preview'), track = element('div', 'ls-track'); preview.append(track);
    const detail = element('p', 'ls-detail'); detail.id = 'learning-scenes-' + (++sequence) + '-detail'; detail.setAttribute('aria-atomic', 'true'); detail.setAttribute('role', 'status'); preview.setAttribute('aria-describedby', detail.id);
    const controls = element('div', 'ls-controls'), prev = button('', 'ls-arrow'), next = button('', 'ls-arrow');
    prev.setAttribute('aria-label', '上一个功能'); next.setAttribute('aria-label', '下一个功能'); prev.append(icon(-1)); next.append(icon(1));
    const dots = element('div', 'ls-dots'); dots.setAttribute('role', 'group'); dots.setAttribute('aria-label', '选择功能');
    const rotation = button('暂停', 'ls-rotation'), view = element('a', 'ls-view', '查看功能'); controls.append(prev, dots, next, rotation, view); region.append(preview, detail, controls);
    const state = { host, key, region, preview, track, detail, controls, rotation, view, dots: [], slide: null, oldSlide: null, index,
      auto: typeof previous?.auto === 'boolean' ? previous.auto : true, hover: false, focus: false, visible: false, timer: 0, message: '', animations: [], removers: [] };
    SCENES.forEach((scene, index) => {
      const dot = button('', 'ls-dot'); dot.setAttribute('aria-label', '查看' + scene.title);
      on(dot, 'click', () => selectScene(state, index), undefined, state.removers);
      on(dot, 'keydown', event => {
        let target;
        if (event.key === 'ArrowLeft') target = (index + SCENES.length - 1) % SCENES.length;
        if (event.key === 'ArrowRight') target = (index + 1) % SCENES.length;
        if (event.key === 'Home') target = 0; if (event.key === 'End') target = SCENES.length - 1;
        if (target === undefined || event.altKey || event.ctrlKey || event.metaKey) return;
        event.preventDefault(); event.stopPropagation(); selectScene(state, target); state.dots[target].focus();
      }, undefined, state.removers);
      state.dots.push(dot); dots.append(dot);
    });
    on(prev, 'click', () => selectScene(state, (state.index + SCENES.length - 1) % SCENES.length, true, -1), undefined, state.removers);
    on(next, 'click', () => selectScene(state, (state.index + 1) % SCENES.length, true, 1), undefined, state.removers);
    on(rotation, 'click', () => { state.auto = !state.auto; if (!state.auto) cancelMotion(state); schedule(state); }, undefined, state.removers);
    on(view, 'click', event => openDemo(state, event), undefined, state.removers);
    on(controls, 'pointerenter', event => { if (event.pointerType !== 'touch') { state.hover = true; schedule(state); } }, undefined, state.removers);
    on(controls, 'pointerleave', () => { state.hover = false; schedule(state); }, undefined, state.removers);
    on(region, 'focusin', () => { state.focus = true; schedule(state); }, undefined, state.removers);
    on(region, 'focusout', event => { if (!region.contains(event.relatedTarget)) { state.focus = false; schedule(state); } }, undefined, state.removers);
    instances.set(host, state); host.append(region); state.visible = inViewport(region); paint(state); intersection?.observe(region);
  }
  function remove(state) {
    save(state); clearTimeout(state.timer); state.timer = 0; cancelMotion(state); intersection?.unobserve(state.region);
    state.removers.splice(0).forEach(off => off()); state.region.remove(); instances.delete(state.host);
  }
  function mountAll() {
    if (stopped || suspended) return 0;
    for (const state of instances.values()) if (!state.host.isConnected) remove(state);
    document.querySelectorAll('[data-learning-scenes]').forEach(mount); return instances.size;
  }
  function reschedule() {
    if (stopped) return;
    instances.forEach(state => { if (!intersection) state.visible = inViewport(state.region); if (visualReasons(state).length) cancelMotion(state); schedule(state); });
  }
  function cleanup() {
    if (stopped) return;
    stopped = true; observer?.disconnect(); intersection?.disconnect(); [...instances.values()].forEach(remove); removers.splice(0).forEach(off => off());
  }
  if (typeof IntersectionObserver === 'function') intersection = new IntersectionObserver(entries => {
    entries.forEach(entry => {
      const state = [...instances.values()].find(item => item.region === entry.target); if (!state) return;
      state.visible = entry.isIntersecting && entry.intersectionRatio >= .15; if (!state.visible) cancelMotion(state); schedule(state);
    });
  }, { threshold: [0, .15] });
  if (reduced.addEventListener) on(reduced, 'change', reschedule); else { reduced.addListener(reschedule); removers.push(() => reduced.removeListener(reschedule)); }
  on(document, 'visibilitychange', reschedule);
  if (!intersection) { on(window, 'scroll', reschedule, { passive: true }); on(window, 'resize', reschedule, { passive: true }); }
  on(window, 'pagehide', event => { if (!event.persisted) { cleanup(); return; } suspended = true; reschedule(); });
  on(window, 'pageshow', event => { if (event.persisted && !stopped) { suspended = false; mountAll(); reschedule(); } });
  window.__SJTU_LEARNING_SCENES__ = {
    mountAll, cleanup,
    select: (id, host) => {
      const index = typeof id === 'number' ? id : SCENES.findIndex(scene => scene.id === id), targets = host ? [instances.get(host)].filter(Boolean) : [...instances.values()];
      return targets.length > 0 && targets.map(state => selectScene(state, index)).every(Boolean);
    },
    snapshot: () => ({ active: !stopped, suspended, periodMilliseconds: PERIOD, reducedMotion: reduced.matches, mounted: instances.size,
      timers: [...instances.values()].filter(state => state.timer).length, scenes: SCENES.map(scene => ({ id: scene.id, title: scene.title, module: scene.module, demoScene: scene.scene })),
      instances: [...instances.values()].map(state => ({ key: state.key, scene: SCENES[state.index].id, step: 0, module: SCENES[state.index].module,
        demoScene: SCENES[state.index].scene, auto: state.auto, pausedBy: reasons(state), visualPausedBy: visualReasons(state),
        preview: { kind: state.previewKind.textContent, text: state.previewText.textContent, source: state.preview.dataset.source },
        visible: state.visible && rendered(state.region), message: state.message, animationCount: state.animations.length })) })
  };
  function start() {
    if (stopped) return;
    mountAll(); observer = new MutationObserver(entries => {
      if (entries.some(entry => entry.type === 'childList')) mountAll();
      if (entries.some(entry => entry.type === 'attributes' && [...instances.values()].some(state => entry.target === state.region || entry.target.contains(state.region)))) reschedule();
    });
    observer.observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ['hidden', 'inert', 'aria-hidden', 'class', 'style'] });
  }
  if (document.readyState === 'loading') on(document, 'DOMContentLoaded', start, { once: true }); else start();
})();
