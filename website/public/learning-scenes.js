/* 学习场景入口。内容来自 explore.js:4–42 与 story-runtime.js 的同名模块；
 * 步骤是演示线索，不表示真实账号数据、任务已完成或效率提升。 */
(() => {
  'use strict';
  if (window.top !== window) return;
  window.__SJTU_LEARNING_SCENES__?.cleanup();
  const PERIOD = 8000;
  const SCENES = [
    { id: 'prepare', title: '准备上课', module: 'overview', steps: [
      { label: '学习汇总', module: 'overview', detail: '先看学习汇总，找到今天的课程入口。' },
      { label: '最近截止', module: 'overview', detail: '核对最近截止，再决定先做哪项任务。' },
      { label: '课程日程', module: 'calendar', detail: '对照课程与个人日程，补上一项安排。' }
    ] },
    { id: 'reading', title: '讲义阅读', module: 'materials', steps: [
      { label: '课程讲义', module: 'materials', detail: '从课程资料中打开需要阅读的讲义。' },
      { label: '正文搜索', module: 'materials', detail: '在讲义正文中搜索一个不熟悉的概念。' },
      { label: '相关段落', module: 'knowledge', detail: '从知识检索结果接着读相关段落。' }
    ] },
    { id: 'assignment', title: '完成作业', module: 'assignments', steps: [
      { label: '作业要求', module: 'assignments', detail: '先读清要求，再选择合适的提交方式。' },
      { label: '选择文件', module: 'assignments', detail: '用演示文件预演附件选择，随时可取消。' },
      { label: '确认回执', module: 'assignments', detail: '预演确认与回执；演示不会提交真实作业。' }
    ] },
    { id: 'outcome', title: '问卷试看', module: 'assistant', scene: 'survey-story', steps: [
      { label: '附件内容', module: 'assistant', detail: '对照历史问卷流程中的附件内容。' },
      { label: '历史回放', module: 'assistant', detail: '观看历史流程回放，并非实时创建问卷。' },
      { label: '22题试看', module: 'assistant', detail: '试看真实公开问卷的22道题，填写仅在演示内。' }
    ] },
    { id: 'artwork', title: 'AI 作品', module: 'assistant', scene: 'system-ai-artworks', steps: [
      { label: '预览正文', module: 'assistant', detail: '先预览正文，核对标题与段落；内容为演示示例，并非实时模型生成。' },
      { label: '确认作品', module: 'assistant', detail: '核对正文后确认演示作品；确认只保留演示状态，不写入真实账户。' },
      { label: '另存 Word', module: 'assistant', detail: '将演示作品另存为 Word，下载前核对正文；不调用实时模型或写入真实账户。' }
    ] }
  ];
  const DEFAULT_SCENES = { overview: 'product-overview', calendar: 'product-calendar-connect',
    materials: 'product-materials', knowledge: 'product-knowledge', assignments: 'system-assignment-file' };
  const demoScene = (scene, step) => step.scene || scene.scene || DEFAULT_SCENES[step.module];
  // 只保留当前窗口内的界面选择；document.open 重建 DOM 时独立于实例存活。
  const saved = window.__SJTU_LEARNING_SCENES_STATE__;
  const memory = saved?.version === 1 && saved.slots instanceof Map ? saved : { version: 1, slots: new Map() };
  window.__SJTU_LEARNING_SCENES_STATE__ = memory;
  const instances = new Map(), removers = [];
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  let stopped = false, suspended = false, sequence = 0, observer = null;
  let intersection = null;
  function on(target, type, handler, options, list = removers) {
    target.addEventListener(type, handler, options);
    list.push(() => target.removeEventListener(type, handler, options));
  }
  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function svgNode(tag, attributes) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, value));
    return node;
  }
  function icon(direction) {
    const svg = svgNode('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true', focusable: 'false' });
    svg.append(svgNode('path', { d: direction < 0 ? 'M14 6l-6 6 6 6' : 'M10 6l6 6-6 6', fill: 'none', stroke: 'currentColor', 'stroke-width': '1.5', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }));
    return svg;
  }
  function button(label, className) {
    const node = element('button', className, label);
    node.type = 'button'; return node;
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
  function cancelMotion(state) {
    state.animations.splice(0).forEach(animation => animation.cancel());
  }
  function animate(state, nodes) {
    cancelMotion(state);
    if (reduced.matches || document.hidden || !state.visible || !rendered(state.region) || suspended) return;
    const remember = animation => {
      state.animations.push(animation);
      animation.onfinish = () => { state.animations = state.animations.filter(item => item !== animation); };
    };
    if (state.detail.animate) remember(state.detail.animate(
      [{ opacity: .55, transform: 'translateY(3px)' }, { opacity: 1, transform: 'translateY(0)' }],
      { duration: 180, easing: 'cubic-bezier(.22,1,.36,1)' }
    ));
    // 三个不同起点归入同一目的地；静态路径始终可见，未隐藏内容等待动画。
    nodes.forEach(index => {
      const dot = state.dots[index];
      if (!dot.animate) return;
      const x = [60, 180, 300][index];
      remember(dot.animate([
        { transform: `translate(${x}px, 3px)`, opacity: 0 },
        { transform: `translate(${x}px, 3px)`, opacity: .9, offset: .12 },
        { transform: 'translate(180px, 17px)', opacity: .9, offset: .82 },
        { transform: 'translate(180px, 17px)', opacity: 0 }
      ], { duration: 580, delay: index * 45, easing: 'cubic-bezier(.16,1,.3,1)' }));
    });
  }
  function reasons(state) {
    return [!state.auto && 'manual', reduced.matches && 'reduced-motion', document.hidden && 'hidden',
      suspended && 'pagehide', !state.visible && 'offscreen', !rendered(state.region) && 'hidden-container',
      state.hover && 'hover', state.focus && 'focus'].filter(Boolean);
  }
  function save(state) {
    memory.slots.set(state.key, { sceneId: SCENES[state.index].id, index: state.index, step: state.step, auto: state.auto });
  }
  function schedule(state) {
    save(state);
    clearTimeout(state.timer); state.timer = 0;
    const paused = reasons(state);
    state.region.dataset.rotation = paused.length ? 'paused' : 'playing';
    state.rotation.textContent = state.auto ? '暂停' : '自动';
    state.rotation.setAttribute('aria-label', state.auto ? '暂停自动切换学习场景' : '开启自动切换学习场景');
    state.rotation.setAttribute('aria-pressed', String(state.auto));
    state.rotation.disabled = reduced.matches;
    state.rotation.title = reduced.matches ? '已按系统设置减少动态效果；可手动切换' :
      state.auto && (state.hover || state.focus) ? '移出指针和焦点后每 8 秒切换' : '每 8 秒切换；指针或焦点在内时暂停';
    if (paused.length || stopped || !state.host.isConnected) return;
    state.timer = setTimeout(() => {
      state.timer = 0;
      if (stopped || !state.host.isConnected || reasons(state).length) return;
      selectScene(state, (state.index + 1) % SCENES.length, false);
    }, PERIOD);
  }
  function paint(state, announce = false) {
    const scene = SCENES[state.index], selected = scene.steps[state.step];
    state.region.dataset.scene = scene.id;
    state.tabs.forEach((tab, index) => {
      tab.setAttribute('aria-selected', String(index === state.index));
      tab.tabIndex = index === state.index ? 0 : -1;
    });
    state.steps.forEach((control, index) => {
      control.textContent = scene.steps[index].label;
      control.setAttribute('aria-pressed', String(index === state.step));
      control.setAttribute('aria-label', scene.title + '：' + scene.steps[index].label);
      state.paths[index].dataset.selected = String(index === state.step);
    });
    state.panel.setAttribute('aria-labelledby', state.tabs[state.index].id);
    state.detail.setAttribute('aria-live', announce ? 'polite' : 'off');
    state.detail.textContent = state.message || selected.detail;
    state.detail.dataset.state = state.message ? 'loading' : 'idle';
    state.view.textContent = scene.id === 'artwork' ? '查看作品' : scene.id === 'outcome' ? '试看问卷' : '查看演示';
    state.view.href = '#' + selected.module;
    state.view.dataset.module = selected.module;
    state.view.dataset.scene = demoScene(scene, selected) || '';
    state.view.setAttribute('aria-label', '查看演示：' + scene.title + '，' + selected.label);
    schedule(state);
  }
  function selectScene(state, index, manual = true) {
    if (stopped || !Number.isInteger(index) || index < 0 || index >= SCENES.length) return false;
    const changed = state.index !== index;
    state.index = index; state.step = 0; state.message = '';
    paint(state, manual);
    if (changed) animate(state, [0, 1, 2]);
    else cancelMotion(state);
    return true;
  }
  function openDemo(state, event) {
    if (event.button > 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    event.stopPropagation();
    const scene = SCENES[state.index], selected = scene.steps[state.step], module = selected.module;
    const showcase = window.__SJTU_SCROLL_SHOWCASE__;
    const moduleInfo = showcase?.modules?.find(item => item.id === module);
    const targetScene = demoScene(scene, selected) || moduleInfo?.scene;
    if (typeof showcase?.select === 'function' && typeof showcase.navigate === 'function' && moduleInfo) {
      try {
        if (showcase.select(module, targetScene, false) !== true) throw new Error('场景尚不可用');
        showcase.navigate(module);
        delete window.__SJTU_PENDING_DEMO__;
        state.message = '正在打开' + scene.title + '演示。';
      } catch {
        state.message = '演示入口暂不可用，请再试一次。';
      }
    } else {
      // boot 消费显式模块/场景；hash 提供页面定位，不表示演示已完成。
      window.__SJTU_PENDING_DEMO__ = { module, scene: targetScene };
      window.location.hash = module;
      state.message = '演示正在加载，就绪后打开所选功能。';
      if (window.__SJTU_LOADING__?.snapshot?.().state === 'failed') window.__SJTU_LOADING__.retry?.();
    }
    paint(state, true);
  }
  function mount(host) {
    if (instances.has(host)) return;
    const key = host.getAttribute('data-learning-scenes') || host.closest('[id]')?.id ||
      'slot-' + [...document.querySelectorAll('[data-learning-scenes]')].indexOf(host);
    const previous = memory.slots.get(key);
    const footer = key === 'footer' || key === 'story-end' || Boolean(host.closest('.story-footer'));
    const savedIndex = SCENES.findIndex(scene => scene.id === previous?.sceneId);
    const index = savedIndex >= 0 ? savedIndex : Number.isInteger(previous?.index) && previous.index >= 0 && previous.index < SCENES.length ? previous.index : SCENES.findIndex(scene => scene.id === (footer ? 'outcome' : 'prepare'));
    const step = Number.isInteger(previous?.step) && previous.step >= 0 && previous.step < SCENES[index].steps.length ? previous.step : 0;
    const id = 'learning-scenes-' + (++sequence);
    const region = element('section', 'learning-scenes');
    region.setAttribute('data-sjtu-input-isolation', '');
    region.setAttribute('role', 'region'); region.setAttribute('aria-roledescription', '轮播');
    region.setAttribute('aria-label', '学习场景');
    const tablist = element('div', 'ls-tabs');
    tablist.setAttribute('role', 'tablist'); tablist.setAttribute('aria-label', '选择学习场景');
    const panel = element('div', 'ls-panel'); panel.id = id + '-panel'; panel.setAttribute('role', 'tabpanel');
    const detail = element('p', 'ls-detail'); detail.setAttribute('aria-atomic', 'true'); detail.setAttribute('role', 'status');
    const stepList = element('div', 'ls-steps'); stepList.setAttribute('role', 'group'); stepList.setAttribute('aria-label', '选择任务线索');
    const diagram = svgNode('svg', { class: 'ls-merge', viewBox: '0 0 360 20', 'aria-hidden': 'true', focusable: 'false', preserveAspectRatio: 'none' });
    const paths = [], dots = [];
    [60, 180, 300].forEach(x => {
      const path = svgNode('path', { d: `M${x} 3L180 17`, fill: 'none', stroke: 'currentColor', 'stroke-width': '1', 'vector-effect': 'non-scaling-stroke' });
      const dot = svgNode('g', { class: 'ls-clue' });
      dot.append(svgNode('circle', { cx: 0, cy: 0, r: 2, fill: 'currentColor' }));
      paths.push(path); dots.push(dot); diagram.append(path, dot);
    });
    diagram.append(svgNode('circle', { cx: 180, cy: 17, r: 2, fill: 'currentColor' }));
    const controls = element('div', 'ls-controls');
    const prev = button('', 'ls-arrow'), next = button('', 'ls-arrow');
    prev.setAttribute('aria-label', '上一个学习场景'); next.setAttribute('aria-label', '下一个学习场景');
    prev.append(icon(-1)); next.append(icon(1));
    const rotation = button('暂停', 'ls-rotation'), view = element('a', 'ls-view', '查看演示');
    controls.append(prev, next, rotation, view);
    panel.append(detail, stepList, diagram, controls); region.append(tablist, panel);
    const state = { host, key, region, panel, detail, paths, dots, rotation, view, tabs: [], steps: [],
      index, step, auto: typeof previous?.auto === 'boolean' ? previous.auto : true, hover: false, focus: false, visible: false,
      timer: 0, message: '', animations: [], removers: [] };
    SCENES.forEach((scene, index) => {
      const tab = button(scene.title, 'ls-tab'); tab.id = id + '-tab-' + index;
      tab.setAttribute('role', 'tab'); tab.setAttribute('aria-controls', panel.id);
      on(tab, 'click', () => selectScene(state, index), undefined, state.removers);
      on(tab, 'keydown', event => {
        let target;
        if (event.key === 'ArrowLeft') target = (index + SCENES.length - 1) % SCENES.length;
        if (event.key === 'ArrowRight') target = (index + 1) % SCENES.length;
        if (event.key === 'Home') target = 0;
        if (event.key === 'End') target = SCENES.length - 1;
        if (target === undefined || event.altKey || event.ctrlKey || event.metaKey) return;
        event.preventDefault(); event.stopPropagation();
        selectScene(state, target); state.tabs[target].focus();
      }, undefined, state.removers);
      state.tabs.push(tab); tablist.append(tab);
    });
    SCENES[0].steps.forEach((_, index) => {
      const step = button('', 'ls-step');
      on(step, 'click', () => { state.step = index; state.message = ''; paint(state, true); animate(state, [index]); }, undefined, state.removers);
      state.steps.push(step); stepList.append(step);
    });
    on(prev, 'click', () => selectScene(state, (state.index + SCENES.length - 1) % SCENES.length), undefined, state.removers);
    on(next, 'click', () => selectScene(state, (state.index + 1) % SCENES.length), undefined, state.removers);
    on(rotation, 'click', () => { state.auto = !state.auto; schedule(state); }, undefined, state.removers);
    on(view, 'click', event => openDemo(state, event), undefined, state.removers);
    on(region, 'pointerenter', event => { if (event.pointerType !== 'touch') { state.hover = true; schedule(state); } }, undefined, state.removers);
    on(region, 'pointerleave', () => { state.hover = false; schedule(state); }, undefined, state.removers);
    on(region, 'focusin', () => { state.focus = true; schedule(state); }, undefined, state.removers);
    on(region, 'focusout', event => { if (!region.contains(event.relatedTarget)) { state.focus = false; schedule(state); } }, undefined, state.removers);
    instances.set(host, state); host.append(region);
    state.visible = inViewport(region); paint(state);
    intersection?.observe(region);
    animate(state, [0, 1, 2]);
  }
  function remove(state) {
    save(state);
    clearTimeout(state.timer); state.timer = 0; cancelMotion(state);
    intersection?.unobserve(state.region);
    state.removers.splice(0).forEach(off => off()); state.region.remove(); instances.delete(state.host);
  }
  function mountAll() {
    if (stopped || suspended) return 0;
    for (const state of instances.values()) if (!state.host.isConnected) remove(state);
    document.querySelectorAll('[data-learning-scenes]').forEach(mount);
    return instances.size;
  }
  function reschedule() {
    if (stopped) return;
    instances.forEach(state => {
      if (!intersection) state.visible = inViewport(state.region);
      if (reduced.matches || document.hidden || !state.visible || !rendered(state.region) || suspended) cancelMotion(state);
      schedule(state);
    });
  }
  function cleanup() {
    if (stopped) return;
    stopped = true; observer?.disconnect(); intersection?.disconnect();
    [...instances.values()].forEach(remove); removers.splice(0).forEach(off => off());
  }
  if (typeof IntersectionObserver === 'function') intersection = new IntersectionObserver(entries => {
    entries.forEach(entry => {
      const state = [...instances.values()].find(item => item.region === entry.target);
      if (!state) return;
      state.visible = entry.isIntersecting && entry.intersectionRatio >= .15;
      if (!state.visible) cancelMotion(state);
      schedule(state);
    });
  }, { threshold: [0, .15] });
  if (reduced.addEventListener) on(reduced, 'change', reschedule);
  else { reduced.addListener(reschedule); removers.push(() => reduced.removeListener(reschedule)); }
  on(document, 'visibilitychange', reschedule);
  if (!intersection) { on(window, 'scroll', reschedule, { passive: true }); on(window, 'resize', reschedule, { passive: true }); }
  on(window, 'pagehide', event => {
    if (!event.persisted) { cleanup(); return; }
    suspended = true; reschedule();
  });
  on(window, 'pageshow', event => { if (event.persisted && !stopped) { suspended = false; mountAll(); reschedule(); } });
  window.__SJTU_LEARNING_SCENES__ = {
    mountAll, cleanup,
    select: (id, host) => {
      const index = typeof id === 'number' ? id : SCENES.findIndex(scene => scene.id === id);
      const targets = host ? [instances.get(host)].filter(Boolean) : [...instances.values()];
      return targets.length > 0 && targets.map(state => selectScene(state, index)).every(Boolean);
    },
    snapshot: () => ({ active: !stopped, suspended, periodMilliseconds: PERIOD, reducedMotion: reduced.matches,
      mounted: instances.size, timers: [...instances.values()].filter(state => state.timer).length,
      scenes: SCENES.map(scene => ({ id: scene.id, title: scene.title, module: scene.module,
        demoScene: demoScene(scene, scene.steps[0]) })),
      instances: [...instances.values()].map(state => ({ key: state.key, scene: SCENES[state.index].id, step: state.step,
        module: SCENES[state.index].steps[state.step].module,
        demoScene: demoScene(SCENES[state.index], SCENES[state.index].steps[state.step]), auto: state.auto, pausedBy: reasons(state),
        visible: state.visible && rendered(state.region), message: state.message, animationCount: state.animations.length })) })
  };
  function start() {
    if (stopped) return;
    mountAll();
    observer = new MutationObserver(entries => {
      if (entries.some(entry => entry.type === 'childList')) mountAll();
      if (entries.some(entry => entry.type === 'attributes' && [...instances.values()].some(state =>
        entry.target === state.region || entry.target.contains(state.region)))) reschedule();
    });
    observer.observe(document.documentElement, { childList: true, subtree: true, attributes: true,
      attributeFilter: ['hidden', 'inert', 'aria-hidden', 'class', 'style'] });
  }
  if (document.readyState === 'loading') on(document, 'DOMContentLoaded', start, { once: true });
  else start();
})();
