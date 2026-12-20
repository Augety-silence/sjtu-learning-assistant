/* 下载首页先显示；演示资源异步加载，有明确的失败恢复和离页取消。 */
(function () {
  'use strict';
  const entry = document.currentScript;
  const base = new URL('./', location.href), release = '20261217-12';
  const expectedHash = entry?.dataset.resourcesSha;
  const expectedBytes = Number(entry?.dataset.resourcesBytes) || 0;
  const expectedGzipBytes = Number(entry?.dataset.resourcesGzipBytes) || 0;
  const expectedRuntimeHash = entry?.dataset.runtimeSha;
  const scenesJsHash = entry?.dataset.learningScenesJsSha;
  const scenesCssHash = entry?.dataset.learningScenesCssSha;
  if (entry?.dataset.siteAssets) window.__SJTU_SITE_ASSET_HASHES__ = JSON.parse(atob(entry.dataset.siteAssets));
  const originalHash = location.hash;
  const clean = new URL(location.href);
  for (const name of ['release', 'check']) clean.searchParams.delete(name);
  history.replaceState(history.state, '', clean.pathname + clean.search + clean.hash);
  const copy = document.querySelector('.download-copy');
  const status = document.createElement('p'), message = document.createElement('span'), retry = document.createElement('button');
  status.className = 'story-boot-status'; message.setAttribute('role', 'status'); message.setAttribute('aria-live', 'polite');
  retry.type = 'button'; retry.textContent = '重新加载'; retry.hidden = true;
  status.append(message, retry); copy?.append(status);
  let current = null, cached = null, suspended = false, complete = false, sequence = 0, pendingHash = originalHash;
  const metrics = { release, state: 'waiting', shellReadyMs: performance.now(), resourceBytes: 0, attempts: 0 };
  window.__SJTU_LOADING__ = { snapshot: () => ({ ...metrics }), retry: () => start() };
  function loadingMessage(text) {
    message.textContent = text + (pendingHash === '#overview' ? '；就绪后打开首页概览。' : '，下载已可使用。');
  }
  function loadRuntime(signal) {
    if (window.__SJTU_BOOT_GALLERY__) return Promise.resolve();
    return new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = new URL('story-runtime.js?sha=' + (expectedRuntimeHash || release), base).href;
      function finish(error) { signal.removeEventListener('abort', abort); script.onload = script.onerror = null; if (error) {script.remove(); reject(error);} else resolve(); }
      function abort() { finish(new DOMException('已停止加载', 'AbortError')); }
      script.onload = () => finish(window.__SJTU_BOOT_GALLERY__ ? null : new Error('运行时未准备好'));
      script.onerror = () => finish(new Error('运行时读取失败'));
      signal.addEventListener('abort', abort, { once: true });
      document.head.append(script);
    });
  }
  async function readResources(signal) {
    if (cached) return cached;
    const compressed = typeof DecompressionStream === 'function';
    const resourceName = compressed ? 'story-resources.json.gz' : 'story-resources.json';
    const url = new URL(resourceName, base);
    url.searchParams.set('sha', expectedHash || release);
    const response = await fetch(url, { signal, cache: metrics.attempts > 1 ? 'reload' : 'default' });
    if (!response.ok) throw new Error('演示资源读取失败');
    const total = compressed ? expectedGzipBytes : expectedBytes;
    let buffer;
    metrics.downloadedBytes = 0;
    if (response.body?.getReader) {
      const reader = response.body.getReader(), chunks = [];
      let lastUpdate = 0;
      try {
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          chunks.push(value); metrics.downloadedBytes += value.byteLength;
          if (performance.now() - lastUpdate > 500) {
            const progress = total ? Math.min(99, Math.floor(metrics.downloadedBytes / total * 100)) + '%' : (metrics.downloadedBytes / 1048576).toFixed(1) + ' MB';
            loadingMessage('正在准备功能演示 ' + progress);
            lastUpdate = performance.now();
          }
        }
      } finally { reader.releaseLock(); }
      const bytes = new Uint8Array(metrics.downloadedBytes);
      let offset = 0;
      for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
      buffer = bytes.buffer;
    } else { buffer = await response.arrayBuffer(); metrics.downloadedBytes = buffer.byteLength; }
    const encoded = new Uint8Array(buffer);
    loadingMessage('正在启动功能演示');
    const isGzip = encoded[0] === 31 && encoded[1] === 139;
    const text = isGzip
      ? await new Response(new Blob([buffer]).stream().pipeThrough(new DecompressionStream('gzip'))).text()
      : new TextDecoder().decode(buffer);
    if (signal.aborted) throw new DOMException('已停止加载', 'AbortError');
    const bytes = new TextEncoder().encode(text); metrics.resourceBytes = bytes.length;
    if (expectedHash && crypto.subtle) {
      const digest = await crypto.subtle.digest('SHA-256', bytes);
      const hash = [...new Uint8Array(digest)].map(n => n.toString(16).padStart(2, '0')).join('');
      if (hash !== expectedHash) throw new Error('资源版本不一致');
    }
    const resources = JSON.parse(text);
    if (Object.keys(resources).length !== 441 || !resources['tests/fixtures/product-gallery.html']) throw new Error('演示资源不完整');
    cached = resources; metrics.resourcesReadyMs = performance.now(); return resources;
  }
  async function start() {
    if (current || suspended || complete) return;
    const token = ++sequence, controller = new AbortController(); current = controller;
    metrics.attempts++; metrics.state = 'loading'; delete metrics.failure; retry.hidden = true; loadingMessage('正在准备功能演示');
    let timedOut = false;
    const timeout = setTimeout(() => { timedOut = true; controller.abort(); }, 300000);
    try {
      const [resources] = await Promise.all([readResources(controller.signal), loadRuntime(controller.signal)]);
      if (suspended || controller.signal.aborted || token !== sequence) return;
      metrics.state = 'starting'; metrics.runtimeStartMs = performance.now();
      if (pendingHash) history.replaceState(history.state, '', location.pathname + location.search + pendingHash);
      window.__SJTU_LEARNING_SCENES__?.cleanup();
      window.__SJTU_BOOT_GALLERY__(resources);
      // 演示载荷的测试 base 必须回到实际正式网站。
      const runtimeBase = document.querySelector('base');
      if (runtimeBase) runtimeBase.href = base.href;
      // document.open 后重新挂载；轮播独立失败不阻塞原有演示和下载。
      for (const [selector, key] of [['.story-landing .download-copy', 'welcome'], ['.story-footer .download-copy', 'footer']]) {
        const host = document.querySelector(selector);
        if (host && !host.querySelector('[data-learning-scenes]')) {
          const slot = document.createElement('div');
          slot.dataset.learningScenes = key;
          host.insertBefore(slot, host.querySelector('.download-explore'));
        }
      }
      const scenesStyle = document.createElement('link');
      scenesStyle.rel = 'stylesheet'; scenesStyle.href = new URL('learning-scenes.css?sha=' + (scenesCssHash || release), base).href;
      document.head.append(scenesStyle);
      const scenesScript = document.createElement('script');
      scenesScript.src = new URL('learning-scenes.js?sha=' + (scenesJsHash || release), base).href;
      document.head.append(scenesScript);
      // 原运行时使用 document.open/write 重建页面，市场资源在新文档中重新接入。
      const marketStyle = document.createElement('link');
      marketStyle.rel = 'stylesheet'; marketStyle.href = new URL('market-entry.css?v=20261219-nav-1', base).href;
      document.head.append(marketStyle);
      const marketScript = document.createElement('script');
      marketScript.src = new URL('market-entry.js?v=20261219-nav-1', base).href;
      document.head.append(marketScript);
      metrics.runtimeReturnedMs = performance.now();
      const deadline = performance.now() + 20000;
      while (!window.__SJTU_GALLERY__ || window.__SJTU_SCROLL_SHOWCASE__?.modules?.length !== 12) {
        if (controller.signal.aborted) throw new DOMException('已停止加载', 'AbortError');
        if (performance.now() > deadline) throw new Error('功能演示未就绪');
        await new Promise(resolve => setTimeout(resolve, 100));
      }
      complete = true; metrics.state = 'started'; metrics.galleryReadyMs = performance.now();
      if (window.__SJTU_PENDING_DEMO__ || pendingHash && pendingHash !== '#welcome') {
        const started = performance.now();
        function restore() {
          const api = window.__SJTU_SCROLL_SHOWCASE__;
          if (api?.modules?.length) {
            const requested = window.__SJTU_PENDING_DEMO__;
            const module = requested && api.modules.find(item => item.id === requested.module);
            if (module?.scenes.includes(requested.scene) && api.select(module.id, requested.scene, false)) {
              if (window.__SJTU_PENDING_DEMO__ === requested) delete window.__SJTU_PENDING_DEMO__;
              api.navigate(module.id);
            } else if (pendingHash) api.navigate(pendingHash.slice(1));
          }
          else if (performance.now() - started < 20000) setTimeout(restore, 100);
        }
        restore();
      }
    } catch (error) {
      if (suspended || token !== sequence) return;
      metrics.state = 'failed'; metrics.failure = timedOut ? 'timeout' : error?.name === 'AbortError' ? 'cancelled' : 'resource';
      message.textContent = timedOut ? '演示加载超时，请重试。下载仍可使用。' : '演示暂未加载成功，请重试。下载仍可使用。';
      retry.hidden = false;
      if (!status.isConnected) {
        // 运行时已替换 DOM 而尚未就绪：在既有演示占位区提供完整重载。
        const slot = document.querySelector('.story-pages') || document.getElementById('root');
        retry.addEventListener('click', () => location.reload(), { once: true });
        slot?.replaceChildren(status);
      }
    } finally {
      clearTimeout(timeout);
      if (token === sequence) { current = null; if (metrics.state === 'failed') controller.abort(); }
    }
  }
  retry.addEventListener('click', start);
  window.addEventListener('hashchange', () => { if (!complete) pendingHash = location.hash; });
  document.querySelector('.download-explore')?.addEventListener('click', event => {
    if (complete) return;
    event.preventDefault(); pendingHash = '#overview';
    message.textContent = '功能演示就绪后，将打开首页概览。';
    start();
  });
  window.addEventListener('pagehide', () => { suspended = true; sequence++; current?.abort(); current = null; });
  window.addEventListener('pageshow', event => { if (event.persisted) { suspended = false; start(); } });
  // 后台标签页也开始下载，不等待可能暂停的动画帧。
  setTimeout(start, 0);
}());
