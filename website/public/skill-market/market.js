'use strict';
(() => {
  const $ = (id) => document.getElementById(id);
  const escape = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  const icon = (name) => `<svg aria-hidden="true"><use href="#i-${name}"/></svg>`;
  const PAGE_SIZE = 18;
  const PRIORITY = ['exam-review','feynman-tutor','academic-paper-research','write-research-paper','paper-survey-report-ppt','book-study','xmind','paper-visualizer','archify','travel-planner','codex-work-memory','understand-knowledge'];
  const params = new URLSearchParams(location.search);
  const knownScope = new Set(['curated','all','favorites']);
  const state = {
    scope: knownScope.has(params.get('scope')) ? params.get('scope') : 'all',
    search: (params.get('q') || '').slice(0,160), category: params.get('category') || '',
    type: ['Skill','MCP'].includes(params.get('type')) ? params.get('type') : 'Skill', source: ({'内场':'第三方分享','外部':'GitHub'}[params.get('source')] || params.get('source') || ''),
    quality: params.get('quality') || '', usage: params.get('usage') || '',
    sort: ['recommended','name','score'].includes(params.get('sort')) ? params.get('sort') : 'recommended',
    view: params.get('view') === 'list' ? 'list' : 'grid', page: Math.max(1, Number(params.get('page')) || 1),
    favorites: new Set(), curated: [], all: null, metadata: null, loading: true, failure: null,
  };
  try {
    const stored = JSON.parse(localStorage.getItem('sjtu-skill-favorites-v1') || '[]');
    if (Array.isArray(stored)) stored.filter((id) => typeof id === 'string').forEach((id) => state.favorites.add(id));
  } catch { /* 浏览器禁用存储时，收藏仍在当前页面可用。 */ }
  let allPromise = null;
  let searchTimer;
  let toastTimer;
  let lastFocused = null;
  const safeUrl = (value) => {
    if (!value) return null;
    try {
      const url = new URL(value, location.href);
      if (url.protocol !== 'https:' && url.protocol !== 'http:') return null;
      return url.href;
    } catch { return null; }
  };
  function downloadUrl(item) {
    if (!item.download || !item.downloadInfo) return null;
    try {
      const url = new URL(item.download, location.href);
      const base = new URL('downloads/', location.href);
      const local = url.origin === location.origin && url.pathname.startsWith(base.pathname);
      const hosted = url.protocol === 'https:' && url.hostname === 'github.com' && url.pathname.startsWith('/Augety-silence/sjtu-learning-assistant/releases/download/');
      return (local || hosted) && url.pathname.endsWith('.zip') ? url.href : null;
    } catch { return null; }
  }
  function notify(message) {
    $('toast').textContent = message;
    $('toast').hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { $('toast').hidden = true; }, 2600);
  }
  function persistFavorites() {
    try { localStorage.setItem('sjtu-skill-favorites-v1', JSON.stringify([...state.favorites])); }
    catch { notify('收藏暂存在当前页面；可导出清单保存。'); }
  }
  function updateUrl(detail = null) {
    const p = new URLSearchParams();
    for (const [key, value] of Object.entries({scope:state.scope,q:state.search,category:state.category,type:state.type,source:state.source,quality:state.quality,usage:state.usage,sort:state.sort,view:state.view,page:state.page > 1 ? state.page : ''})) {
      if (value && !((key === 'scope' && value === 'all') || (key === 'sort' && value === 'recommended') || (key === 'view' && value === 'grid') || (key === 'type' && value === 'Skill'))) p.set(key,value);
    }
    if (detail) p.set('skill', detail);
    const url = `${location.pathname}${p.size ? '?' + p : ''}`;
    history.replaceState(null, '', url);
  }
  async function readJson(path) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 20000);
    try {
      const response = await fetch(path, {signal:controller.signal, cache:'no-cache'});
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return await response.json();
    } finally { clearTimeout(timeout); }
  }
  async function ensureAll() {
    if (state.all) return state.all;
    if (!allPromise) allPromise = readJson('data/catalogue.json').then((items) => {
      if (!Array.isArray(items)) throw new Error('资源索引格式不正确');
      const refined = new Map(state.curated.map((item) => [item.id,item]));
      state.all = items.map((item) => refined.get(item.id) || item);
      return state.all;
    }).catch((error) => { allPromise = null; throw error; });
    return allPromise;
  }
  function currentItems() {
    const base = state.scope === 'curated' ? state.curated : (state.all || []);
    return state.scope === 'favorites' ? base.filter((item) => state.favorites.has(item.id)) : base;
  }
  function filteredItems() {
    const query = state.search.trim().toLocaleLowerCase('zh-CN');
    const tokens = query.split(/\s+/).filter(Boolean);
    return currentItems().filter((item) => {
      const haystack = `${item.title} ${item.name} ${item.description} ${(item.categories || []).join(' ')} ${item.integration || ''}`.toLocaleLowerCase('zh-CN');
      return tokens.every((token) => haystack.includes(token)) &&
        (!state.category || (item.categories || []).some((category) => category.includes(state.category))) &&
        (!state.type || item.type === state.type) && (!state.source || item.source === state.source) &&
        (!state.quality || item.grade === state.quality) &&
        (!state.usage || (state.usage === 'download' && downloadUrl(item)) || (state.usage === 'fit' && item.status === '优先适配') || (state.usage === 'repo' && safeUrl(item.repository)));
    }).sort((a,b) => {
      if (state.sort === 'name') return a.name.localeCompare(b.name);
      if (state.sort === 'score') return (b.score ?? -1) - (a.score ?? -1) || a.name.localeCompare(b.name);
      const rank = (item) => item.status === '暂停推荐' ? 10000 : (PRIORITY.includes(item.name) ? PRIORITY.indexOf(item.name) : (item.featured ? 100 : 1000));
      return rank(a) - rank(b) || (b.selectionScore ?? b.score ?? -1) - (a.selectionScore ?? a.score ?? -1) || a.name.localeCompare(b.name);
    });
  }
  function resourceIcon(item) {
    if ((item.categories || []).includes('学习')) return 'book';
    if ((item.categories || []).includes('可视化')) return 'chart';
    if ((item.categories || []).includes('生活')) return 'compass';
    return item.type === 'MCP' || item.type === 'CLI' ? 'tool' : 'file';
  }
  function card(item) {
    const download = downloadUrl(item);
    const favorite = state.favorites.has(item.id);
    const grade = item.type === 'MCP' ? (item.auth?.label || '连接配置') : item.grade === '暂停' ? '暂停' : (item.grade ? `${item.grade}级` : '未评级');
    const description = String(item.description || '').replace(/\s+/g,' ').trim();
    return `<article class="resource-card" data-id="${escape(item.id)}">
      <div class="card-top"><div class="resource-icon">${icon(resourceIcon(item))}<span>${escape(item.type)}</span></div><button class="bookmark-button" data-favorite="${escape(item.id)}" aria-label="${favorite ? '取消收藏' : '收藏'} ${escape(item.title || item.name)}" aria-pressed="${favorite}">${icon('star')}</button></div>
      <button class="card-title" data-detail="${escape(item.id)}">${escape(item.title || item.name)}</button>
      <p class="card-description">${escape(description)}</p>
      <div class="card-tags"><span class="tag source-tag">${escape(item.source)}</span>${(item.categories || []).slice(0,1).map((category) => `<span class="tag">${escape(category)}</span>`).join('')}<span class="tag grade" title="${item.type === 'MCP' ? '授权方式' : '静态评审'}">${escape(grade)}</span></div>
      <div class="card-bottom"><div class="card-actions">${download ? `<a class="card-download" href="${escape(download)}" download="${escape(item.downloadInfo.filename)}" aria-label="下载 ${escape(item.title || item.name)} ${item.type === 'MCP' ? '配置' : 'ZIP'}">${icon('download')}${item.type === 'MCP' ? '下载配置' : '下载 ZIP'}</a>` : ''}<a class="app-configure" href="${escape(window.SJTUMarketLink.resourceUrl(item))}" data-app-resource="${escape(item.id)}">${item.type === 'MCP' ? '配置到应用' : '导入应用'}</a><button class="detail-button" data-detail="${escape(item.id)}" aria-label="查看 ${escape(item.title || item.name)} 详情">详情 ${icon('arrow')}</button></div></div></article>`;
  }
  function syncControls() {
    document.querySelectorAll('[data-resource-type]').forEach((button) => { const count = state.metadata?.types?.[button.dataset.resourceType]; if (typeof count === 'number') button.querySelector('span').textContent = count.toLocaleString('zh-CN'); });
    for (const [id, key] of [['search','search'],['type-filter','type'],['source-filter','source'],['quality-filter','quality'],['usage-filter','usage'],['sort','sort']]) $(id).value = state[key];
    document.querySelectorAll('[data-scope]').forEach((button) => { const active = button.dataset.scope === state.scope; button.classList.toggle('active',active); button.setAttribute('aria-pressed',String(active)); });
    document.querySelectorAll('[data-category]').forEach((button) => button.setAttribute('aria-pressed',String(button.dataset.category === state.category)));
    $('grid-view').setAttribute('aria-pressed',String(state.view === 'grid'));
    $('list-view').setAttribute('aria-pressed',String(state.view === 'list'));
    $('resource-grid').classList.toggle('list-mode',state.view === 'list');
    $('favorite-count').textContent = state.favorites.size;
    $('curated-count').textContent = state.metadata?.curated ?? '—';
    $('total-count').textContent = state.metadata?.total?.toLocaleString('zh-CN') ?? '—';
    $('scope-title').textContent = {curated:'推荐',all:state.type === 'MCP' ? 'MCP 连接器' : '全部 Skill',favorites:'我的收藏'}[state.scope];
    const filters = [['搜索',state.search,'search'],['用途',state.category,'category'],['来源',state.source,'source'],['质量',state.quality,'quality'],['条件',{download:'可下载 ZIP',fit:'优先适配 SJTU',repo:'有原仓库'}[state.usage],'usage']].filter((row) => row[1]);
    $('active-filters').innerHTML = filters.map(([label,value,key]) => `<button class="filter-chip" data-clear="${key}" aria-label="清除${label}筛选：${escape(value)}">${escape(value)} ${icon('close')}</button>`).join('');
    $('reset-filters').hidden = filters.length === 0;
    $('quality-control').hidden = state.type === 'MCP';
    document.querySelector('[data-scope=curated]').disabled = state.type === 'MCP';
    document.dispatchEvent(new CustomEvent('market:controls'));
  }
  function render() {
    syncControls();
    $('resource-grid').setAttribute('aria-busy',String(state.loading));
    $('pagination').hidden = true;
    $('favorites-actions').hidden = state.scope !== 'favorites' || state.favorites.size === 0;
    if (state.loading) { $('result-count').textContent = '正在加载 Skill…'; $('resource-grid').innerHTML = '<div class="loading-state"><span class="loading-dot"></span>正在加载 Skill</div>'; return; }
    if (state.failure) {
      $('result-count').textContent = 'Skill 暂时无法加载';
      $('resource-grid').innerHTML = `<div class="error-state"><h3>Skill 没有加载完成</h3><p>请检查网络后重试。</p><button class="secondary-button" data-retry>重新加载</button></div>`;
      return;
    }
    const items = filteredItems();
    const pages = Math.max(1, Math.ceil(items.length / PAGE_SIZE));
    state.page = Math.min(state.page,pages);
    $('result-count').textContent = `${items.length.toLocaleString('zh-CN')} 个 ${state.type === 'MCP' ? 'MCP' : 'Skill'}${state.search || state.category || state.usage || state.type || state.source || state.quality ? '符合筛选' : ''}`;
    if (!items.length) {
      const emptyFavorites = state.scope === 'favorites' && state.favorites.size === 0;
      $('resource-grid').innerHTML = `<div class="empty-state">${icon(emptyFavorites ? 'bookmark' : 'search')}<h3>${emptyFavorites ? '暂无收藏' : '没有找到匹配的资源'}</h3><p>${emptyFavorites ? '点击卡片的星形按钮收藏。' : '减少筛选条件，或换一个关键词。'}</p><button class="secondary-button" ${emptyFavorites ? 'data-browse' : 'data-reset'}>${emptyFavorites ? '浏览全部 Skill' : '清除筛选'}</button></div>`;
    } else $('resource-grid').innerHTML = items.slice((state.page - 1) * PAGE_SIZE,state.page * PAGE_SIZE).map(card).join('');
    $('pagination').hidden = pages < 2;
    $('prev-page').disabled = state.page <= 1;
    $('next-page').disabled = state.page >= pages;
    $('page-position').textContent = `${state.page} / ${pages}`;
  }
  async function refreshScope() {
    state.failure = null;
    if (state.scope !== 'curated' && !state.all) {
      state.loading = true; render();
      try { await ensureAll(); } catch (error) { state.failure = error; }
      finally { state.loading = false; }
    }
    render(); updateUrl();
  }
  function setFilter(key,value) { state[key] = value; state.page = 1; render(); updateUrl(); }
  function resetFilters() {
    Object.assign(state,{search:'',category:'',source:'',quality:'',usage:'',page:1});
    render(); updateUrl();
  }
  function findItem(id) { return state.curated.find((item) => item.id === id) || state.all?.find((item) => item.id === id); }
  function openDialog(id) {
    lastFocused = document.activeElement;
    $(id).showModal();
    document.body.style.overflow = 'hidden';
  }
  function section(title,text) { return `<section class="detail-section"><h3>${escape(title)}</h3><p>${escape(text || '尚未确认')}</p></section>`; }
  function openDetail(id) {
    const item = findItem(id);
    if (!item) return;
    if (item.type === 'MCP') {
      $('detail-content').innerHTML = `<header class="detail-header"><div class="dialog-top"><h2 id="detail-title">${escape(item.title || item.name)}</h2><button class="icon-button close-dialog" aria-label="关闭资源详情">${icon('close')}</button></div><div class="card-tags"><span class="tag">MCP</span><span class="tag source-tag">${escape(item.source)}</span></div><p class="detail-description">${escape(item.description)}</p></header><div class="detail-body">${window.SJTUMarketLink.mcpDetail(item)}</div>`;
      openDialog('detail-dialog'); updateUrl(id); return;
    }
    const url = downloadUrl(item);
    const repo = safeUrl(item.repositoryVerification?.skillUrl || item.repository);
    const repoLabel = item.repositoryVerification?.kind === 'skill-source' ? '作者仓库' : item.repositoryVerification?.kind === 'related-project' ? '相关仓库' : '原仓库';
    const paused = item.status === '暂停推荐';
    const favorite = state.favorites.has(id);
    $('detail-content').innerHTML = `<header class="detail-header"><div class="dialog-top"><h2 id="detail-title">${escape(item.title || item.name)}</h2><button class="icon-button close-dialog" aria-label="关闭资源详情">${icon('close')}</button></div><p class="card-name">${escape(item.name)}</p><div class="card-tags"><span class="tag source-tag">${escape(item.source)}</span><span class="tag">${escape(item.type)}</span>${(item.categories || []).map((category) => `<span class="tag">${escape(category)}</span>`).join('')}</div><p class="detail-description">${escape(item.description)}</p></header>
      <div class="detail-body">${paused ? `<div class="detail-alert paused">${escape(item.integration)}</div>` : ''}
      <dl class="detail-meta"><div><dt>版本</dt><dd>${escape(item.version || '未标版本')}</dd></div><div><dt>宿主</dt><dd>${escape(item.host)}</dd></div><div><dt>静态等级</dt><dd>${item.grade === '暂停' ? '暂停推荐' : escape(item.grade || '未评级')}</dd></div><div><dt>SJTU 导入</dt><dd>${escape(item.importStatus || '未核验 SJTU 导入')}</dd></div><div><dt>许可</dt><dd>${escape(item.licenseStatus)}</dd></div><div><dt>评审结论</dt><dd>${escape(item.status)}</dd></div></dl>
      ${section('评审记录',item.verification)}${section('使用建议',item.integration)}${section('依赖',item.dependencies || '参见原包说明。')}
      ${url ? `<section class="detail-section"><h3>下载包</h3><p>${escape(item.downloadInfo.filename || item.download.split('/').pop())} · ${(item.downloadInfo.bytes/1024).toFixed(1)} KB<br>保留原作者文件和包内许可证。${item.importStatus === '导入拒绝' ? (item.downloadInfo.bytes > 32 * 1024 * 1024 ? ' 超出 SJTU 导入限制，请使用兼容宿主。' : ' 未通过 SJTU 导入检查，请查看评审记录。') : item.importStatus === '导入通过' ? ' SJTU 导入通过，业务需按使用建议配置。' : ' 宿主兼容性请参照原包说明。'}</p><code class="hash">SHA-256 ${escape(item.downloadInfo.sha256)}</code></section>` : `<div class="detail-alert">${repo ? '此项为服务或工具入口，可通过原仓库配置。' : '此项尚未提供可分发包体。'}</div>`}
      <div class="detail-actions"><a class="primary-button app-configure" href="${escape(window.SJTUMarketLink.resourceUrl(item))}" data-app-resource="${escape(item.id)}">导入应用</a>${url ? `<a class="secondary-button download-anchor" href="${escape(url)}" download="${escape(item.downloadInfo.filename || '')}">${icon('download')}下载 ZIP</a>` : ''}${repo ? `<a class="${url ? 'secondary-button' : 'primary-button'}" href="${escape(repo)}" target="_blank" rel="noopener noreferrer">${repoLabel} ${icon('arrow')}</a>` : ''}<button class="secondary-button" data-favorite="${escape(id)}" aria-pressed="${favorite}">${icon('bookmark')}${favorite ? '取消收藏' : '收藏资源'}</button><button class="secondary-button" data-share="${escape(id)}">复制资源链接</button></div>
      <p class="detail-footnote">等级为静态评审；导入结果与业务效果分别记录。</p></div>`;
    openDialog('detail-dialog'); updateUrl(id);
  }
  async function copyText(value) {
    try { await navigator.clipboard.writeText(value); notify('链接已复制'); }
    catch { notify('复制暂不可用，可复制地址栏中的资源链接。'); }
  }
  document.addEventListener('click', async (event) => {
    const target = event.target.closest('button, a');
    if (!target) return;
    if (target.hasAttribute('data-scope')) { state.scope = target.dataset.scope; state.page = 1; await refreshScope(); }
    else if (target.hasAttribute('data-category')) setFilter('category',target.dataset.category);
    else if (target.hasAttribute('data-detail')) openDetail(target.dataset.detail);
    else if (target.hasAttribute('data-favorite')) {
      const id = target.dataset.favorite;
      state.favorites.has(id) ? state.favorites.delete(id) : state.favorites.add(id);
      persistFavorites();
      render();
      if ($('detail-dialog').open) {
        target.setAttribute('aria-pressed',String(state.favorites.has(id)));
        target.innerHTML = `${icon('bookmark')}${state.favorites.has(id) ? '取消收藏' : '收藏资源'}`;
        lastFocused = $('resource-grid').querySelector(`[data-detail="${CSS.escape(id)}"]`) || document.querySelector('[data-scope="favorites"]');
      } else {
        const current = $('resource-grid').querySelector(`[data-favorite="${CSS.escape(id)}"]`);
        (current || $('resource-grid').querySelector('[data-favorite]') || document.querySelector('[data-scope="favorites"]')).focus();
      }
    } else if (target.hasAttribute('data-share')) { updateUrl(target.dataset.share); await copyText(location.href); }
    else if (target.hasAttribute('data-clear')) setFilter(target.dataset.clear,'');
    else if (target.hasAttribute('data-reset')) resetFilters();
    else if (target.hasAttribute('data-retry')) { if (!state.metadata) await initialize(); else await refreshScope(); }
    else if (target.hasAttribute('data-browse')) { state.scope = 'all'; resetFilters(); }
    else if (target.classList.contains('close-dialog')) target.closest('dialog').close();
    else if (target.hasAttribute('data-preset')) {
      Object.assign(state,{search:'',category:'',source:'',quality:'',usage:'',page:1});
      const preset = target.dataset.preset;
      state.scope = preset === 'download' ? 'all' : 'curated';
      if (preset === 'download') state.usage = 'download';
      else state.category = {review:'学习',research:'调研',visual:'可视化'}[preset] || '';
      await refreshScope(); $('market-results').scrollIntoView({behavior:'smooth',block:'start'});
    }
  });
  document.querySelectorAll('dialog').forEach((dialog) => {
    dialog.addEventListener('close',() => {
      document.body.style.overflow = '';
      if (dialog.id === 'detail-dialog') updateUrl();
      lastFocused?.focus();
    });
    dialog.addEventListener('click',(event) => { if (event.target === dialog) { const rect = dialog.getBoundingClientRect(); if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close(); } });
  });
  $('show-guide').addEventListener('click',() => openDialog('guide-dialog'));
  $('show-standards').addEventListener('click',() => openDialog('standards-dialog'));
  $('mobile-standards').addEventListener('click',() => openDialog('standards-dialog'));
  $('search-form').addEventListener('submit',(event) => { event.preventDefault(); clearTimeout(searchTimer); setFilter('search',$('search').value); });
  $('search').addEventListener('input',() => { clearTimeout(searchTimer); searchTimer = setTimeout(() => setFilter('search',$('search').value),160); });
  for (const [id,key] of [['type-filter','type'],['source-filter','source'],['quality-filter','quality'],['usage-filter','usage'],['sort','sort']]) $(id).addEventListener('change',() => setFilter(key,$(id).value));
  $('reset-filters').addEventListener('click',resetFilters);
  for (const view of ['grid','list']) $(`${view}-view`).addEventListener('click',() => {state.view = view;render();updateUrl();});
  for (const [id,delta] of [['prev-page',-1],['next-page',1]]) $(id).addEventListener('click',() => {state.page += delta;render();updateUrl();$('market-results').scrollIntoView({block:'start'});});
  $('export-favorites').addEventListener('click',async () => {
    try {
      await ensureAll();
      const items = state.all.filter((item) => state.favorites.has(item.id)).map((item) => ({id:item.id,name:item.name,title:item.title,type:item.type,source:item.source,version:item.version,repository:item.repository,licenseStatus:item.licenseStatus,host:item.host,integration:item.integration,verification:item.verification,download:downloadUrl(item),downloadInfo:item.downloadInfo}));
      const blob = new Blob([JSON.stringify({title:'SJTU Skill 收藏清单',exportedAt:new Date().toISOString(),items},null,2)],{type:'application/json'});
      const url = URL.createObjectURL(blob); const anchor = document.createElement('a');anchor.href = url;anchor.download = 'sjtu-skill-favorites.json';anchor.click();setTimeout(() => URL.revokeObjectURL(url),1000);
      notify(`已导出 ${items.length} 项收藏`);
    } catch { notify('导出失败，请检查网络后重试。'); }
  });
  document.addEventListener('keydown',(event) => { if (event.key === '/' && !event.ctrlKey && !event.metaKey && !document.querySelector('dialog[open]') && !['INPUT','TEXTAREA','SELECT'].includes(event.target.tagName)) {event.preventDefault();$('search').focus();} });
  async function initialize() {
    state.loading = true;state.failure = null;render();
    try {
      const [items,metadata] = await Promise.all([readJson('data/curated.json'),readJson('data/manifest.json')]);
      if (!Array.isArray(items) || !metadata.total) throw new Error('资源索引格式不正确');
      state.curated = items;state.metadata = metadata;
      $('import-summary').textContent = '导入兼容性、依赖和许可在详情中标注。未声明许可的资源应先确认授权。';
      document.dispatchEvent(new CustomEvent('market:catalogue',{detail:{items}}));
      if (state.scope !== 'curated') await ensureAll();
      state.loading = false;render();
      const requested = params.get('skill');
      if (requested) { if (!findItem(requested)) await ensureAll(); if (findItem(requested)) openDetail(requested); else notify('没有找到这个资源，请从列表重新选择。'); }
      else updateUrl();
    } catch (error) { state.loading = false;state.failure = error;render(); }
  }
  initialize();
})();
