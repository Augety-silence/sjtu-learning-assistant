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
    scope: knownScope.has(params.get('scope')) ? params.get('scope') : 'curated',
    search: (params.get('q') || '').slice(0,160), category: params.get('category') || '',
    type: params.get('type') || '', source: params.get('source') || '',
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
      if (value && !((key === 'scope' && value === 'curated') || (key === 'sort' && value === 'recommended') || (key === 'view' && value === 'grid'))) p.set(key,value);
    }
    if (detail) p.set('skill', detail);
    const url = `${location.pathname}${p.size ? '?' + p : ''}`;
    history.replaceState(null, '', url);
  }
  async function readJson(path) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 20000);
    try {
      const response = await fetch(path, {signal:controller.signal});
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
      return rank(a) - rank(b) || a.name.localeCompare(b.name);
    });
  }
  function resourceIcon(item) {
    if ((item.categories || []).includes('学习')) return 'book';
    if ((item.categories || []).includes('可视化')) return 'chart';
    if ((item.categories || []).includes('生活')) return 'compass';
    return item.type === 'MCP' || item.type === 'CLI' ? 'tool' : 'file';
  }
  function availability(item) {
    if (item.status === '暂停推荐') return ['paused','暂停推荐'];
    if (downloadUrl(item)) return ['ready','可下载 ZIP'];
    if (item.status === '优先适配') return ['','SJTU 待适配'];
    if (safeUrl(item.repository)) return ['','原仓库可访问'];
    return ['','待确认使用条件'];
  }
  function card(item) {
    const [statusClass,statusText] = availability(item);
    const download = downloadUrl(item);
    const favorite = state.favorites.has(item.id);
    const grade = item.grade === '暂停' ? '暂停' : (item.grade ? `静态 ${item.grade}` : '未评级');
    return `<article class="resource-card" data-id="${escape(item.id)}">
      <div class="card-top"><div class="resource-icon">${icon(resourceIcon(item))}<span>${escape(item.type)}</span></div><button class="bookmark-button" data-favorite="${escape(item.id)}" aria-label="${favorite ? '取消收藏' : '收藏'} ${escape(item.title || item.name)}" aria-pressed="${favorite}">${icon('star')}</button></div>
      <button class="card-title" data-detail="${escape(item.id)}">${escape(item.title || item.name)}</button>
      <p class="card-name">${escape(item.name)}</p><p class="card-description">${escape(item.description)}</p>
      <div class="card-tags"><span class="tag source-tag">${escape(item.source)}</span>${(item.categories || []).slice(0,2).map((category) => `<span class="tag">${escape(category)}</span>`).join('')}</div>
      <div class="quality-line"><span class="grade ${item.grade === '暂停' ? 'warning' : ''}">${escape(grade)}${item.score != null ? ' · ' + escape(item.score) : ''}</span><span>${escape(item.importStatus || '业务未实测')}</span></div>
      <div class="card-bottom"><span class="availability ${statusClass}">${statusText}</span><div class="card-actions">${download ? `<a class="card-download" href="${escape(download)}" download="${escape(item.downloadInfo.filename)}" aria-label="下载 ${escape(item.title || item.name)} ZIP">${icon('download')}下载 ZIP</a>` : ''}<button class="detail-button" data-detail="${escape(item.id)}" aria-label="查看 ${escape(item.title || item.name)} 详情">详情 ${icon('arrow')}</button></div></div></article>`;
  }
  function syncControls() {
    for (const [id, key] of [['search','search'],['type-filter','type'],['source-filter','source'],['quality-filter','quality'],['usage-filter','usage'],['sort','sort']]) $(id).value = state[key];
    document.querySelectorAll('[data-scope]').forEach((button) => { const active = button.dataset.scope === state.scope; button.classList.toggle('active',active); button.setAttribute('aria-pressed',String(active)); });
    document.querySelectorAll('[data-category]').forEach((button) => button.setAttribute('aria-pressed',String(button.dataset.category === state.category)));
    $('grid-view').setAttribute('aria-pressed',String(state.view === 'grid'));
    $('list-view').setAttribute('aria-pressed',String(state.view === 'list'));
    $('resource-grid').classList.toggle('list-mode',state.view === 'list');
    $('favorite-count').textContent = state.favorites.size;
    $('curated-count').textContent = state.metadata?.curated ?? '—';
    $('total-count').textContent = state.metadata?.total?.toLocaleString('zh-CN') ?? '—';
    $('scope-title').textContent = {curated:'SJTU 选型',all:'完整资源索引',favorites:'我的收藏'}[state.scope];
    $('scope-note').textContent = {curated:'按学习场景选出的候选。点击卡片的下载 ZIP，即可获取该资源原包；已知问题与使用条件在详情中标注。',all:'全部保留的 Skill 均提供独立 ZIP。下载失败和依赖内场资源的内容已剔除；静态评分不代表业务实测。',favorites:'收藏保存在当前浏览器；可导出清单，在其他设备查看资源名称、下载链接与使用条件。'}[state.scope];
    const filters = [['搜索',state.search,'search'],['用途',state.category,'category'],['类型',state.type,'type'],['来源',state.source,'source'],['质量',state.quality,'quality'],['条件',{download:'可下载 ZIP',fit:'优先适配 SJTU',repo:'有原仓库'}[state.usage],'usage']].filter((row) => row[1]);
    $('active-filters').innerHTML = filters.map(([label,value,key]) => `<button class="filter-chip" data-clear="${key}" aria-label="清除${label}筛选：${escape(value)}">${escape(value)} ${icon('close')}</button>`).join('');
    $('reset-filters').hidden = filters.length === 0;
    document.dispatchEvent(new CustomEvent('market:controls'));
  }
  function render() {
    syncControls();
    $('resource-grid').setAttribute('aria-busy',String(state.loading));
    $('pagination').hidden = true;
    $('favorites-actions').hidden = state.scope !== 'favorites' || state.favorites.size === 0;
    if (state.loading) { $('result-count').textContent = '正在读取资源…'; $('resource-grid').innerHTML = '<div class="loading-state"><span class="loading-dot"></span>正在读取资源索引</div>'; return; }
    if (state.failure) {
      $('result-count').textContent = '资源暂时无法读取';
      $('resource-grid').innerHTML = `<div class="error-state"><h3>资源没有加载完成</h3><p>请检查网络后重试，或返回 SJTU 选型。</p><button class="secondary-button" data-retry>重新加载</button></div>`;
      return;
    }
    const items = filteredItems();
    const pages = Math.max(1, Math.ceil(items.length / PAGE_SIZE));
    state.page = Math.min(state.page,pages);
    $('result-count').textContent = `${items.length.toLocaleString('zh-CN')} 项资源${state.search || state.category || state.usage || state.type || state.source || state.quality ? '符合筛选' : '可浏览'}`;
    if (!items.length) {
      const emptyFavorites = state.scope === 'favorites' && state.favorites.size === 0;
      $('resource-grid').innerHTML = `<div class="empty-state">${icon(emptyFavorites ? 'bookmark' : 'search')}<h3>${emptyFavorites ? '把有用的能力留在这里' : '没有找到符合条件的资源'}</h3><p>${emptyFavorites ? '点击资源右上角的收藏按钮，稍后继续比较。' : '减少筛选条件，或换一个关键词。'}</p><button class="secondary-button" ${emptyFavorites ? 'data-browse' : 'data-reset'}>${emptyFavorites ? '浏览 SJTU 选型' : '清除筛选'}</button></div>`;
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
    Object.assign(state,{search:'',category:'',type:'',source:'',quality:'',usage:'',page:1});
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
    const url = downloadUrl(item);
    const repo = safeUrl(item.repository);
    const paused = item.status === '暂停推荐';
    const favorite = state.favorites.has(id);
    $('detail-content').innerHTML = `<header class="detail-header"><div class="dialog-top"><h2 id="detail-title">${escape(item.title || item.name)}</h2><button class="icon-button close-dialog" aria-label="关闭资源详情">${icon('close')}</button></div><p class="card-name">${escape(item.name)}</p><div class="card-tags"><span class="tag source-tag">${escape(item.source)}</span><span class="tag">${escape(item.type)}</span>${(item.categories || []).map((category) => `<span class="tag">${escape(category)}</span>`).join('')}</div><p class="detail-description">${escape(item.description)}</p></header>
      <div class="detail-body">${paused ? `<div class="detail-alert paused">${escape(item.integration)}</div>` : ''}
      <dl class="detail-meta"><div><dt>资源版本</dt><dd>${escape(item.version || '未标版本')}</dd></div><div><dt>适用宿主</dt><dd>${escape(item.host)}</dd></div><div><dt>静态质量</dt><dd>${item.grade === '暂停' ? '暂停推荐，旧评分不适用' : escape(item.grade || '未评级') + (item.score != null ? ' / ' + escape(item.score) : '')}</dd></div><div><dt>原包导入</dt><dd>${escape(item.importStatus || '未核验 SJTU 导入')}</dd></div><div><dt>许可状态</dt><dd>${escape(item.licenseStatus)}</dd></div><div><dt>本轮结论</dt><dd>${escape(item.status)}</dd></div></dl>
      ${section('实际验证',item.verification)}${section('SJTU 接入建议',item.integration)}${section('依赖与配置',item.dependencies || '参见原包说明，外部工具链需自行配置。')}
      ${section('质量与版本说明',item.qualityScope || '自动规则静态初评，不代表业务实测。')}
      ${url ? `<section class="detail-section"><h3>独立下载包</h3><p>${escape(item.downloadInfo.filename || item.download.split('/').pop())} · ${(item.downloadInfo.bytes/1024).toFixed(1)} KB<br>保留原作者文件和包内许可证。点击即可下载，无需先访问仓库。${item.importStatus === '导入拒绝' ? ' 此原包不满足 SJTU 导入上限，请使用其他兼容宿主。' : item.importStatus === '导入通过' ? ' SJTU 能读取包体，仍需按接入建议适配业务。' : ' 包体已核查，宿主兼容与业务效果请参照原包说明。'}</p><code class="hash">SHA-256 ${escape(item.downloadInfo.sha256)}</code></section>` : `<div class="detail-alert">${repo ? '此项为服务或工具入口，可通过原仓库配置。' : '此项尚未提供可分发包体。'}</div>`}
      <div class="detail-actions">${url ? `<a class="primary-button download-anchor" href="${escape(url)}" download="${escape(item.downloadInfo.filename || '')}">${icon('download')}下载 ZIP</a>` : ''}${repo ? `<a class="${url ? 'secondary-button' : 'primary-button'}" href="${escape(repo)}" target="_blank" rel="noopener noreferrer">访问原仓库 ${icon('arrow')}</a>` : ''}<button class="secondary-button" data-favorite="${escape(id)}" aria-pressed="${favorite}">${icon('bookmark')}${favorite ? '取消收藏' : '收藏资源'}</button><button class="secondary-button" data-share="${escape(id)}">复制资源链接</button></div>
      <p class="detail-footnote">来源按 GitHub 链接规则区分；下载与导入通过均不等于业务已实测。</p></div>`;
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
    else if (target.hasAttribute('data-browse')) { state.scope = 'curated'; resetFilters(); }
    else if (target.classList.contains('close-dialog')) target.closest('dialog').close();
    else if (target.hasAttribute('data-preset')) {
      Object.assign(state,{search:'',category:'',type:'',source:'',quality:'',usage:'',page:1});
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
      $('import-summary').textContent = `${metadata.curated} 项候选中 ${metadata.importPassed} 项通过原包导入检查；导入拒绝和已知问题在详情标注。桌面 App 的模型业务尚未全面验收，市场不会自动安装插件。`;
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
