/* 窗口内部滚动始终隔离；窗口外同一手势最多切换一个章节。 */
(function () {
  'use strict';
  window.__SJTU_FLOW__?.cleanup();
  const docs = new Map(), frames = new Map(), touchResets = new Map();
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  const IDLE = 260, THRESHOLD = 48, ANIMATION = 450;
  const counters = { wheelEscapes: 0, touchEscapes: 0, keyboardSteps: 0, insideWheelEvents: 0, insideTouchEvents: 0 };
  let dead = false, suspended = false, wheelTimer = 0, correction = 0;
  let wheelLast = 0, wheelSum = 0, wheelDirection = 0, wheelFired = false;
  let wheelOriginInside = null;
  let touchSum = 0, touchDirection = 0, touchFired = false;
  let pageId = null, targetId = null, transitionUntil = 0, transitionDeadline = 0;
  function api() { return window.__SJTU_SCROLL_SHOWCASE__; }
  function ids() { return ['welcome', ...(api()?.modules || []).map(item => item.id), 'story-end'].filter(id => document.getElementById(id)); }
  function header() { return document.querySelector('.story-header')?.getBoundingClientRect().height || 0; }
  function destination(id) { const page = document.getElementById(id); return page ? Math.max(0, page.getBoundingClientRect().top + window.scrollY - header()) : window.scrollY; }
  function nearest() { const list = ids(); return list.reduce((best, id) => Math.abs(destination(id) - window.scrollY) < Math.abs(destination(best) - window.scrollY) ? id : best, list[0]) || null; }
  function locked() {
    const now = performance.now();
    if (!targetId || now >= transitionDeadline) return false;
    return now < transitionUntil || Math.abs(destination(targetId) - window.scrollY) > 2;
  }
  function beginNavigation(id) {
    if (!ids().includes(id)) return;
    pageId = id; targetId = id;
    transitionUntil = performance.now() + (reduced.matches ? 0 : ANIMATION);
    transitionDeadline = performance.now() + 1400;
  }
  function navigate(id) {
    if (!api()?.navigate || !ids().includes(id)) return false;
    beginNavigation(id); api().navigate(id); return true;
  }
  function step(direction, kind) {
    const list = ids(), index = list.indexOf(pageId || nearest());
    const target = list[Math.max(0, Math.min(list.length - 1, index + direction))];
    if (dead || suspended || locked() || index < 0 || target === list[index]) return false;
    if (!navigate(target)) return false;
    if (kind === 'keyboard') counters.keyboardSteps++;
    else counters[kind + 'Escapes']++;
    return true;
  }
  function capacity(node, delta) {
    const max = node.scrollHeight - node.clientHeight;
    return max > 1 && (delta > 0 ? node.scrollTop < max - 1 : node.scrollTop > 1);
  }
  function canConsume(target, doc, delta) {
    let node = target && (target.nodeType === 1 ? target : target.parentElement), css;
    while (node && node !== doc.documentElement && node !== doc.body) {
      css = doc.defaultView.getComputedStyle(node);
      if (/^(auto|scroll|overlay)$/.test(css.overflowY) && capacity(node, delta)) return true;
      node = node.parentElement;
    }
    return doc !== document && !!doc.scrollingElement && capacity(doc.scrollingElement, delta);
  }
  function insideDemo(event, doc) {
    if (doc !== document) return true;
    const path = event.composedPath?.() || [event.target];
    return path.some(node => !!node?.closest?.('.story-demobox,.story-live,[data-sjtu-input-isolation]'));
  }
  function isolate(event, doc, delta) {
    if (!canConsume(event.target, doc, delta) && event.cancelable) event.preventDefault();
  }
  function amount(event, doc) {
    let line;
    if (event.deltaMode === 1) { line = parseFloat(doc.defaultView.getComputedStyle(doc.body || doc.documentElement).lineHeight); return event.deltaY * (Number.isFinite(line) ? line : 16); }
    return event.deltaY * (event.deltaMode === 2 ? window.innerHeight : 1);
  }
  function resetWheel() { clearTimeout(wheelTimer); wheelTimer = 0; wheelLast = 0; wheelSum = 0; wheelDirection = 0; wheelFired = false; wheelOriginInside = null; }
  function wheel(event, doc) {
    const now = performance.now(), delta = amount(event, doc), direction = Math.sign(delta), inside = insideDemo(event, doc);
    if (dead || suspended || event.ctrlKey || event.metaKey || event.shiftKey || !delta || Math.abs(event.deltaX) >= Math.abs(event.deltaY)) return;
    if (wheelLast && now - wheelLast >= IDLE) resetWheel();
    wheelLast = now; clearTimeout(wheelTimer); wheelTimer = setTimeout(resetWheel, IDLE);
    if (wheelOriginInside === null) wheelOriginInside = inside;
    if (inside) { counters.insideWheelEvents++; isolate(event, doc, delta); return; }
    if (wheelOriginInside) { if (event.cancelable) event.preventDefault(); return; }
    if (document.fullscreenElement || doc.fullscreenElement) return;
    if (wheelFired || locked()) { if (event.cancelable) event.preventDefault(); return; }
    if (canConsume(event.target, doc, delta)) return;
    if (event.cancelable) event.preventDefault();
    if (direction !== wheelDirection) { wheelDirection = direction; wheelSum = 0; }
    wheelSum += Math.abs(delta);
    if (wheelSum >= THRESHOLD) { wheelFired = true; step(direction, 'wheel'); }
  }
  function keydown(event) {
    const editable = event.target.closest?.('input,textarea,select,[contenteditable]');
    let direction;
    if (dead || suspended || event.altKey || event.ctrlKey || event.metaKey || editable || event.defaultPrevented) return;
    if (document.fullscreenElement) {
      // 全屏控件保留自己的键盘事件；正文焦点也不能进入旧宿主的翻章处理。
      if (['PageDown', 'PageUp', ' ', 'ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key) &&
          (event.target === document.body || event.target === document.documentElement || event.target.closest?.('.story-pagination'))) {
        event.preventDefault(); event.stopPropagation();
      }
      return;
    }
    // 预览和可滚动文案保留原生键盘阅读；到边缘也不穿透到下一章。
    direction = event.key === 'PageUp' || event.key === 'ArrowUp' || event.key === 'Home' || (event.key === ' ' && event.shiftKey) ? -1 : 1;
    if (['PageDown', 'PageUp', ' ', 'ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
      const reading = event.target.closest?.('.story-copy');
      if (insideDemo(event, document) || (reading && reading.scrollHeight > reading.clientHeight + 1)) {
        if (event.key === ' ' && event.target.closest?.('button,a[href],summary,[role="button"],[role="checkbox"]')) return;
        if (!canConsume(event.target, document, direction) && event.cancelable) event.preventDefault();
        return;
      }
    }
    if (event.key === 'PageDown' || event.key === 'PageUp' || ([' ', 'ArrowDown', 'ArrowUp'].includes(event.key) && (event.target === document.body || event.target === document.documentElement || event.target.closest?.('.story-pagination')))) {
      event.preventDefault(); event.stopPropagation(); if (event.repeat) return;
      direction = event.key === 'PageUp' || event.key === 'ArrowUp' || (event.key === ' ' && event.shiftKey) ? -1 : 1; step(direction, 'keyboard');
    } else if ((event.key === 'Home' || event.key === 'End') && (event.target === document.body || event.target === document.documentElement)) {
      event.preventDefault(); event.stopPropagation(); if (!event.repeat) navigate(event.key === 'Home' ? ids()[0] : ids().at(-1));
    }
  }
  function track(doc) {
    if (dead || docs.has(doc)) return;
    let touch = null;
    function onWheel(event) { wheel(event, doc); }
    function touchStart(event) {
      touch = null;
      if (suspended || document.fullscreenElement || doc.fullscreenElement || event.touches.length !== 1 || event.target.closest?.('input,textarea,select,[contenteditable],.ss-splitter')) return;
      touchSum = 0; touchDirection = 0; touchFired = false;
      touch = { x: event.touches[0].clientX, y: event.touches[0].clientY, isolated: insideDemo(event, doc) };
    }
    function touchMove(event) {
      let point, delta, horizontal, direction, isolated;
      if (suspended || document.fullscreenElement || doc.fullscreenElement || !touch || event.touches.length !== 1) return;
      point = event.touches[0]; delta = touch.y - point.clientY; horizontal = touch.x - point.clientX;
      isolated = touch.isolated || insideDemo(event, doc);
      touch = { x: point.clientX, y: point.clientY, isolated };
      if (!delta || Math.abs(horizontal) >= Math.abs(delta)) return;
      if (isolated) { counters.insideTouchEvents++; isolate(event, doc, delta); return; }
      if (touchFired || locked()) { if (event.cancelable) event.preventDefault(); return; }
      if (canConsume(event.target, doc, delta)) return;
      if (event.cancelable) event.preventDefault();
      direction = Math.sign(delta);
      if (direction !== touchDirection) { touchDirection = direction; touchSum = 0; }
      touchSum += Math.abs(delta);
      if (touchSum >= THRESHOLD) { touchFired = true; step(direction, 'touch'); }
    }
    function touchEnd() { touch = null; }
    function discoverFrames() { let frame; for (frame of doc.querySelectorAll('iframe')) watch(frame); }
    const observer = doc === document ? null : new MutationObserver(discoverFrames);
    observer?.observe(doc.documentElement, { childList: true, subtree: true });
    doc.addEventListener('wheel', onWheel, { capture: true, passive: false });
    doc.addEventListener('touchstart', touchStart, { capture: true, passive: true });
    doc.addEventListener('touchmove', touchMove, { capture: true, passive: false });
    doc.addEventListener('touchend', touchEnd, { capture: true, passive: true }); doc.addEventListener('touchcancel', touchEnd, { capture: true, passive: true });
    function cleanup() {
      observer?.disconnect();
      doc.removeEventListener('wheel', onWheel, true); doc.removeEventListener('touchstart', touchStart, true); doc.removeEventListener('touchmove', touchMove, true);
      doc.removeEventListener('touchend', touchEnd, true); doc.removeEventListener('touchcancel', touchEnd, true); doc.defaultView.removeEventListener('pagehide', leave);
    }
    function leave(event) { touchEnd(); if (event.persisted) return; cleanup(); docs.delete(doc); touchResets.delete(doc); }
    docs.set(doc, cleanup); touchResets.set(doc, touchEnd); doc.defaultView.addEventListener('pagehide', leave); if (observer) discoverFrames();
  }
  function watch(frame) {
    if (frames.has(frame)) return;
    function loaded() { try { if (frame.contentDocument?.documentElement) track(frame.contentDocument); } catch { /* 跨源页面保持浏览器默认行为。 */ } }
    frame.addEventListener('load', loaded); frames.set(frame, loaded); loaded();
  }
  function discover() {
    let frame, pair;
    if (dead || suspended) return;
    for (frame of document.querySelectorAll('.story-live iframe,.story-demobox iframe,[data-sjtu-input-isolation] iframe')) watch(frame);
    for (pair of frames) if (!pair[0].isConnected) { pair[0].removeEventListener('load', pair[1]); frames.delete(pair[0]); }
    if (!pageId) pageId = ids().includes(window.location?.hash?.slice(1)) ? window.location.hash.slice(1) : nearest();
  }
  function alignPage() {
    correction = 0;
    if (dead || suspended || locked() || !pageId) return;
    if (Math.abs(window.scrollY - destination(pageId)) > 2) window.scrollTo({ top: destination(pageId), left: window.scrollX, behavior: 'instant' });
  }
  function onScroll() { if (!correction && !dead && !suspended) correction = requestAnimationFrame(alignPage); }
  function onResize() { if (pageId) { transitionUntil = 0; transitionDeadline = 0; alignPage(); } }
  const observer = new MutationObserver(discover);
  observer.observe(document.documentElement, { childList: true, subtree: true }); track(document); discover();
  function cleanup() {
    if (dead) return; dead = true; observer.disconnect(); resetWheel(); cancelAnimationFrame(correction);
    docs.forEach(remove => remove()); docs.clear(); touchResets.clear(); frames.forEach((fn, frame) => frame.removeEventListener('load', fn)); frames.clear();
    window.removeEventListener('pagehide', pageHide); window.removeEventListener('pageshow', pageShow); window.removeEventListener('scroll', onScroll); window.removeEventListener('resize', onResize); window.removeEventListener('keydown', keydown, true);
  }
  function pageHide(event) {
    if (!event.persisted) { cleanup(); return; } suspended = true; resetWheel(); cancelAnimationFrame(correction); correction = 0;
    touchResets.forEach(reset => reset()); touchSum = 0; touchFired = false; transitionUntil = 0; transitionDeadline = 0;
  }
  function pageShow(event) { if (!event.persisted || dead) return; suspended = false; frames.forEach(loaded => loaded()); discover(); alignPage(); }
  window.__SJTU_FLOW__ = { cleanup, beginNavigation, snapshot: function () {
    return { version: '20261221-flow-5', mode: 'chapters', demoIsolation: true, active: !dead && !suspended, suspended, page: pageId, target: targetId, locked: locked(), wheelGestureFired: wheelFired, wheelGestureOrigin: wheelOriginInside === null ? null : wheelOriginInside ? 'inside' : 'outside', wheelIdleMs: IDLE, threshold: THRESHOLD, documents: docs.size, frames: frames.size, ...counters, scrollY: window.scrollY };
  } };
  window.addEventListener('pagehide', pageHide); window.addEventListener('pageshow', pageShow); window.addEventListener('scroll', onScroll, { passive: true }); window.addEventListener('resize', onResize, { passive: true }); window.addEventListener('keydown', keydown, true);
}());
