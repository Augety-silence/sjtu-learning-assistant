/* 同源演示 iframe：仅在内部没有剩余滚动空间时，释放原始手势到介绍页。 */
(function () {
  'use strict';
  if (window.__SJTU_FLOW__) window.__SJTU_FLOW__.cleanup();
  var docs = new Map(), frames = new Map(), dead = false;
  var counters = { wheelEscapes: 0, touchEscapes: 0 };
  function signalInput() {
    window.__SJTU_SCROLL_SHOWCASE__?.cancelNavigation();
    window.dispatchEvent(new Event('sjtu-flow-input'));
  }
  function capacity(node, delta) {
    var max = node.scrollHeight - node.clientHeight;
    return max > 1 && (delta > 0 ? node.scrollTop < max - 1 : node.scrollTop > 1);
  }
  function canConsume(target, doc, delta) {
    var node = target && (target.nodeType === 1 ? target : target.parentElement);
    while (node && node !== doc.documentElement && node !== doc.body) {
      var css = doc.defaultView.getComputedStyle(node);
      if (/^(auto|scroll|overlay)$/.test(css.overflowY) && capacity(node, delta)) return true;
      node = node.parentElement;
    }
    return !!doc.scrollingElement && capacity(doc.scrollingElement, delta);
  }
  function amount(event, doc) {
    if (event.deltaMode === 1) {
      var line = parseFloat(doc.defaultView.getComputedStyle(doc.body || doc.documentElement).lineHeight);
      return event.deltaY * (Number.isFinite(line) ? line : 16);
    }
    return event.deltaY * (event.deltaMode === 2 ? window.innerHeight : 1);
  }
  function release(doc, target, delta, event, kind) {
    if (dead || !delta || canConsume(target, doc, delta)) return false;
    var outer = document.scrollingElement;
    if (!outer || !capacity(outer, delta) || !event.cancelable) return false;
    event.preventDefault();
    window.scrollBy({ top: delta, left: 0, behavior: 'instant' });
    counters[kind + 'Escapes']++;
    return true;
  }
  function track(doc) {
    if (dead || docs.has(doc)) return;
    var touch = null;
    function wheel(event) {
      if (event.ctrlKey || event.metaKey || Math.abs(event.deltaX) >= Math.abs(event.deltaY)) return;
      signalInput();
      release(doc, event.target, amount(event, doc), event, 'wheel');
    }
    function touchStart(event) {
      signalInput(); touch = null;
      if (event.touches.length !== 1 || event.target.closest?.('input,textarea,select,[contenteditable],.ss-splitter')) return;
      touch = { x: event.touches[0].clientX, y: event.touches[0].clientY };
    }
    function touchMove(event) {
      if (!touch || event.touches.length !== 1) return;
      var point = event.touches[0], delta = touch.y - point.clientY, horizontal = touch.x - point.clientX;
      touch = { x: point.clientX, y: point.clientY };
      if (Math.abs(horizontal) >= Math.abs(delta)) return;
      release(doc, event.target, delta, event, 'touch');
    }
    function touchEnd() { touch = null; }
    function discover() {
      if (dead) return;
      for (var frame of doc.querySelectorAll('iframe')) watch(frame);
    }
    var observer = new MutationObserver(discover);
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
    function leave() { cleanup(); docs.delete(doc); }
    docs.set(doc, cleanup); doc.defaultView.addEventListener('pagehide', leave, { once: true }); discover();
  }
  function watch(frame) {
    if (frames.has(frame)) return;
    function loaded() { try { if (frame.contentDocument?.documentElement) track(frame.contentDocument); } catch (_) { /* 跨源页面保持浏览器默认行为。 */ } }
    frame.addEventListener('load', loaded); frames.set(frame, loaded); loaded();
  }
  function discover() {
    if (dead) return;
    for (var frame of document.querySelectorAll('.story-live iframe')) watch(frame);
    for (var pair of frames) if (!pair[0].isConnected) { pair[0].removeEventListener('load', pair[1]); frames.delete(pair[0]); }
  }
  var observer = new MutationObserver(discover);
  observer.observe(document.documentElement, { childList: true, subtree: true });
  discover();
  function cleanup() {
    dead = true; observer.disconnect();
    docs.forEach(function (remove) { remove(); }); docs.clear();
    frames.forEach(function (fn, frame) { frame.removeEventListener('load', fn); }); frames.clear();
    window.removeEventListener('pagehide', cleanup);
  }
  window.__SJTU_FLOW__ = { cleanup: cleanup, snapshot: function () {
    return { version: '20261216-flow-1', active: !dead, documents: docs.size, frames: frames.size, wheelEscapes: counters.wheelEscapes, touchEscapes: counters.touchEscapes, scrollY: window.scrollY, maxScrollY: Math.max(0, document.scrollingElement.scrollHeight - innerHeight), snap: getComputedStyle(document.documentElement).scrollSnapType };
  } };
  window.addEventListener('pagehide', cleanup, { once: true });
}());
