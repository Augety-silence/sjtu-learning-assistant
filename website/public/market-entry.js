/* 所有顶层网站页面共用导航；演示重建页头后重新接入。 */
(() => {
  if (window.top !== window) return;
  window.__SJTU_MARKET_ENTRY__?.disconnect();
  const base = new URL('./', document.currentScript.src);
  const marketHref = new URL('skill-market/', base).href;
  const guideHref = 'https://github.com/Augety-silence/sjtu-learning-assistant/blob/v2.1.5/docs/user-guide/README.md';
  const isMarket = location.pathname.startsWith(new URL('skill-market/', base).pathname);
  const isProduct = [base.pathname, new URL('index.html', base).pathname, new URL('brief.html', base).pathname].includes(location.pathname);
  const observed = new WeakSet();
  function nav() {
    const element = document.createElement('nav');
    element.className = 'sjtu-site-nav';
    element.setAttribute('aria-label', '网站导航');
    for (const [text, href, current] of [
      ['产品介绍', base.href, isProduct], ['Skill 市场', marketHref, isMarket], ['使用指南 ↗', guideHref, false]
    ]) {
      const anchor = document.createElement('a');
      anchor.textContent = text;
      anchor.href = href;
      if (current) anchor.setAttribute('aria-current', 'page');
      if (href === guideHref) { anchor.target = '_blank'; anchor.rel = 'noopener noreferrer'; }
      element.append(anchor);
    }
    return element;
  }
  const resize = new ResizeObserver((entries) => {
    const entry = entries.find((item) => item.target.isConnected);
    if (!entry) return;
    const height = Math.ceil(entry.target.getBoundingClientRect().height);
    if (!height) return;
    const value = height + 'px';
    if (document.documentElement.style.getPropertyValue('--sjtu-nav-height') !== value) {
      document.documentElement.style.setProperty('--sjtu-nav-height', value);
      if (!document.body.classList.contains('sjtu-has-standalone-nav')) document.documentElement.style.setProperty('--story-header', value);
    }
  });
  function attach() {
    let headers = document.querySelectorAll('header.story-header');
    if (!headers.length && document.querySelector('#root, #storybook-root')) {
      document.body.classList.add('sjtu-has-standalone-nav');
      const header = document.createElement('header');
      header.className = 'story-header sjtu-standalone-header';
      const brand = document.createElement('a');
      brand.className = 'sjtu-site-brand'; brand.href = base.href;
      brand.innerHTML = '<strong>SJTU</strong><span>学习助手</span>';
      header.append(brand); document.body.prepend(header);
      headers = document.querySelectorAll('header.story-header');
    }
    headers.forEach((header) => {
      let menu = header.querySelector(':scope > .sjtu-site-nav');
      if (!menu) { menu = nav(); header.append(menu); }
      header.classList.add('sjtu-unified-header');
      if (!observed.has(header)) { resize.observe(header); observed.add(header); }
    });
    document.querySelectorAll('a[data-sjtu-market-link], a[data-market-download-link]').forEach((anchor) => {
      if (anchor.href !== marketHref) anchor.href = marketHref;
    });
    document.querySelectorAll('.download-resources').forEach((resources) => {
      if (Array.from(resources.querySelectorAll('a')).some((anchor) => anchor.href === marketHref)) return;
      const anchor = document.createElement('a'); anchor.href = marketHref;
      anchor.textContent = '探索 Skill 市场 →'; anchor.dataset.sjtuMarketLink = 'true'; resources.prepend(anchor);
    });
  }
  attach();
  const observer = new MutationObserver(attach);
  window.__SJTU_MARKET_ENTRY__ = observer;
  observer.observe(document.body, { childList: true, subtree: true });
  window.addEventListener('pagehide', (event) => { if (!event.persisted) { observer.disconnect(); resize.disconnect(); } }, { once: true });
})();
