/* 同源演示 iframe：仅在内部没有剩余滚动空间时，释放原始手势到介绍页。 */
(function () {
  'use strict';
  if (window.__SJTU_FLOW__) window.__SJTU_FLOW__.cleanup();
  const docs = new Map(), frames = new Map(), touchResets = new Map();
  let dead = false, suspended = false;
  const counters = { wheelEscapes: 0, touchEscapes: 0 };
  function signalInput() {
    window.__SJTU_SCROLL_SHOWCASE__?.cancelNavigation();
    window.dispatchEvent(new Event('sjtu-flow-input'));
  }
  function capacity(node, delta) {
    const max = node.scrollHeight - node.clientHeight;
    return max > 1 && (delta > 0 ? node.scrollTop < max - 1 : node.scrollTop > 1);
  }
  function canConsume(target, doc, delta) {
    let node = target && (target.nodeType === 1 ? target : target.parentElement);
    let css;
    while (node && node !== doc.documentElement && node !== doc.body) {
      css = doc.defaultView.getComputedStyle(node);
      if (/^(auto|scroll|overlay)$/.test(css.overflowY) && capacity(node, delta)) return true;
      node = node.parentElement;
    }
    return !!doc.scrollingElement && capacity(doc.scrollingElement, delta);
  }
  function amount(event, doc) {
    let line;
    if (event.deltaMode === 1) {
      line = parseFloat(doc.defaultView.getComputedStyle(doc.body || doc.documentElement).lineHeight);
      return event.deltaY * (Number.isFinite(line) ? line : 16);
    }
    return event.deltaY * (event.deltaMode === 2 ? window.innerHeight : 1);
  }
  function release(doc, target, delta, event, kind) {
    if (dead || suspended || !delta || canConsume(target, doc, delta)) return false;
    const outer = document.scrollingElement;
    if (!outer || !capacity(outer, delta) || !event.cancelable) return false;
    event.preventDefault();
    window.scrollBy({ top: delta, left: 0, behavior: 'instant' });
    counters[kind + 'Escapes']++;
    return true;
  }
  function track(doc) {
    if (dead || docs.has(doc)) return;
    let touch = null;
    function wheel(event) {
      if (suspended) return;
      if (event.ctrlKey || event.metaKey || Math.abs(event.deltaX) >= Math.abs(event.deltaY)) return;
      signalInput();
      release(doc, event.target, amount(event, doc), event, 'wheel');
    }
    function touchStart(event) {
      if (suspended) return;
      signalInput(); touch = null;
      if (event.touches.length !== 1 || event.target.closest?.('input,textarea,select,[contenteditable],.ss-splitter')) return;
      touch = { x: event.touches[0].clientX, y: event.touches[0].clientY };
    }
    function touchMove(event) {
      if (suspended || !touch || event.touches.length !== 1) return;
      const point = event.touches[0], delta = touch.y - point.clientY, horizontal = touch.x - point.clientX;
      touch = { x: point.clientX, y: point.clientY };
      if (Math.abs(horizontal) >= Math.abs(delta)) return;
      release(doc, event.target, delta, event, 'touch');
    }
    function touchEnd() { touch = null; }
    function discover() {
      let frame;
      if (dead) return;
      for (frame of doc.querySelectorAll('iframe')) watch(frame);
    }
    const observer = new MutationObserver(discover);
    observer.observe(doc.documentElement, { childList: true, subtree: true });
    doc.addEventListener('wheel', wheel, { capture: true, passive: false });
    doc.addEventListener('touchstart', touchStart, { capture: true, passive: true });
    doc.addEventListener('touchmove', touchMove, { capture: true, passive: false });
    doc.addEventListener('touchend', touchEnd, { capture: true, passive: true });
    doc.addEventListener('touchcancel', touchEnd, { capture: true, passive: true });
    function cleanup() {
      observer.disconnect();
      doc.removeEventListener('wheel', wheel, true); doc.removeEventListener('touchstart', touchStart, true);
      doc.removeEventListener('touchmove', touchMove, true); doc.removeEventListener('touchend', touchEnd, true); doc.removeEventListener('touchcancel', touchEnd, true);
      doc.defaultView.removeEventListener('pagehide', leave);
    }
    function leave(event) {
      touchEnd();
      if (event.persisted) return;
      cleanup(); docs.delete(doc); touchResets.delete(doc);
    }
    docs.set(doc, cleanup); touchResets.set(doc, touchEnd);
    doc.defaultView.addEventListener('pagehide', leave); discover();
  }
  function watch(frame) {
    if (frames.has(frame)) return;
    function loaded() { try { if (frame.contentDocument?.documentElement) track(frame.contentDocument); } catch { /* 跨源页面保持浏览器默认行为。 */ } }
    frame.addEventListener('load', loaded); frames.set(frame, loaded); loaded();
  }
  function discover() {
    let frame, pair;
    if (dead || suspended) return;
    for (frame of document.querySelectorAll('.story-live iframe')) watch(frame);
    for (pair of frames) if (!pair[0].isConnected) { pair[0].removeEventListener('load', pair[1]); frames.delete(pair[0]); }
  }
  const observer = new MutationObserver(discover);
  observer.observe(document.documentElement, { childList: true, subtree: true });
  discover();
  function cleanup() {
    if (dead) return;
    dead = true; observer.disconnect();
    docs.forEach(function (remove) { remove(); }); docs.clear();
    touchResets.clear();
    frames.forEach(function (fn, frame) { frame.removeEventListener('load', fn); }); frames.clear();
    window.removeEventListener('pagehide', pageHide);
    window.removeEventListener('pageshow', pageShow);
  }
  function pageHide(event) {
    if (!event.persisted) { cleanup(); return; }
    suspended = true;
    touchResets.forEach(function (reset) { reset(); });
  }
  function pageShow(event) {
    if (!event.persisted || dead) return;
    suspended = false;
    frames.forEach(function (loaded) { loaded(); }); discover();
  }
  window.__SJTU_FLOW__ = { cleanup: cleanup, snapshot: function () {
    return { version: '20261216-flow-1', active: !dead && !suspended, suspended: suspended, documents: docs.size, frames: frames.size, wheelEscapes: counters.wheelEscapes, touchEscapes: counters.touchEscapes, scrollY: window.scrollY, maxScrollY: Math.max(0, document.scrollingElement.scrollHeight - innerHeight), snap: getComputedStyle(document.documentElement).scrollSnapType };
  } };
  window.addEventListener('pagehide', pageHide);
  window.addEventListener('pageshow', pageShow);
}());
