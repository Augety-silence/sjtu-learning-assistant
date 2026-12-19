/* 演示运行时会替换介绍 DOM；市场入口随新宿主接入，原载荷保持完整。 */
(() => {
  window.__SJTU_MARKET_ENTRY__?.disconnect();
  const href = new URL('./skill-market/', location.href).href;
  function link(className, text) {
    const anchor = document.createElement('a');
    anchor.href = href;
    anchor.className = className;
    anchor.textContent = text;
    anchor.dataset.sjtuMarketLink = 'true';
    return anchor;
  }
  function attach() {
    document.querySelectorAll('a.skill-market-entry, a[data-sjtu-market-link], a[data-market-download-link]').forEach((anchor) => {
      if (anchor.getAttribute('href') !== href) anchor.href = href;
    });
    document.querySelectorAll('.story-header').forEach((header) => {
      if (!header.querySelector('.skill-market-entry')) header.append(link('skill-market-entry', 'Skill 市场 →'));
      const nav = header.querySelector('.story-nav');
      if (nav && !nav.querySelector('[data-sjtu-market-link]')) nav.append(link('', 'Skill 市场 →'));
      header.classList.toggle('has-story-pagination', !!header.querySelector('.story-pagination'));
    });
    document.querySelectorAll('.download-resources').forEach((resources) => {
      if (!Array.from(resources.querySelectorAll('a')).some((anchor) => anchor.href === href)) resources.prepend(link('', '探索 Skill 市场 →'));
    });
  }
  attach();
  const observer = new MutationObserver(attach);
  window.__SJTU_MARKET_ENTRY__ = observer;
  observer.observe(document.body, {childList:true,subtree:true});
  window.addEventListener('pagehide', (event) => { if (!event.persisted) observer.disconnect(); }, {once:true});
})();
