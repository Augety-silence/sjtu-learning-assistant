/* 保留已核对的中性主题与字号层级；撤回新增品牌标识。 */
(function () {
  'use strict';
  window.__SJTU_IDENTITY__?.cleanup();
  let shell = null, observer = null, closed = false;
  function initialize() {
    if (closed || shell) return;
    shell = document.querySelector('.story-shell');
    if (!shell) return;
    shell.dataset.sjtuIdentity = document.documentElement.dataset.identityRelease || '20261216-4';
    observer?.disconnect();
  }
  function cleanup() { closed = true; observer?.disconnect(); shell?.removeAttribute('data-sjtu-identity'); }
  function pageHide(event) { if (!event.persisted) cleanup(); }
  window.__SJTU_IDENTITY__ = { cleanup, snapshot: () => ({ ready: !!shell && !closed, markCount: 0, portalCount: 0 }) };
  window.addEventListener('pagehide', pageHide);
  initialize();
  if (!shell) { observer = new MutationObserver(initialize); observer.observe(document, { childList: true, subtree: true }); }
}());
