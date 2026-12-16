/** 单实例体验工作台。可序列化；功能仍由生产 Gallery / App 承担。 */
export function mountExperienceShowcase(moduleFactory, playbackFactory, styleFactory, journeyFactory, metadataFactory, sceneFactory) {
  const root = document.getElementById('root');
  if (!root) return;
  document.title = 'SJTU 学习助手 · 学习体验工作台';
  const style = document.createElement('style');
  style.textContent = styleFactory();
  document.head.append(style);
  document.documentElement.classList.remove('story-ready');
  const shell = document.createElement('main');
  shell.className = 'lab-shell';
  shell.dataset.theme = 'paper'; shell.dataset.layout = 'split'; shell.dataset.sidebar = 'closed';
  shell.innerHTML = `<a class="lab-skip" href="#lab-workbench">跳到体验窗口</a>
    <header class="lab-header">
      <a class="lab-brand" href="#overview" aria-label="SJTU 学习助手首页"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path d="M12 5v15M3 4c4-1 6 0 9 2 3-2 5-3 9-2v14c-4-1-6 0-9 2-3-2-5-3-9-2z"/></svg><b>SJTU</b><span>学习助手</span></a>
      <nav class="lab-mode-tabs" aria-label="体验方式"><button data-mode="explore" aria-pressed="true">自由探索</button><button data-mode="journeys" aria-pressed="false">学习场景</button><button data-mode="custom" aria-pressed="false">我的路线</button></nav>
      <div class="lab-header-actions"><button class="lab-sidebar-toggle" aria-expanded="false" aria-controls="lab-directory">目录</button><button data-action="layout" aria-pressed="false">展开工作台</button><button data-action="theme" aria-pressed="false">深色外观</button></div>
    </header>
    <div class="lab-body">
      <aside class="lab-sidebar" id="lab-directory" aria-label="体验目录"><label class="lab-search"><input type="search" aria-label="搜索功能和场景" placeholder="搜索功能、资料、场景…" autocomplete="off"></label><div class="lab-directory-content"></div><p class="lab-sidebar-note">从一个任务开始。窗口中的按钮、输入和文件都可以亲自操作。</p></aside>
      <section class="lab-main" id="lab-workbench" tabindex="-1">
        <div class="lab-intro"><div><h1>把学习，接着往前做。</h1><p class="lab-description">打开课程、读一份讲义，或从一个问题开始。直接在学习助手里试试。</p></div></div>
        <div class="lab-toolbar"><div class="lab-toolbar-group"><label for="lab-scene">当前流程</label><select id="lab-scene" aria-label="选择体验流程"></select></div><div class="lab-toolbar-group"><button class="lab-primary" data-action="play">观看流程</button><button data-action="manual">自己操作</button><button data-action="reset">重置流程</button><button data-action="favorite" aria-pressed="false">收藏</button></div></div>
        <div class="lab-stage" aria-label="可操作的学习助手窗口"><div class="lab-loading" role="status">正在准备学习助手…</div></div>
        <div class="lab-stage-caption"><p class="lab-status" role="status" aria-live="polite">正在打开体验窗口</p><button data-action="add-route">加入我的路线</button></div>
        <p class="lab-reset-note">切换流程会重新打开演示页面；切换体验方式、外观或展开窗口会保留当前操作。</p>
        <section class="lab-task-area" aria-label="当前学习任务"></section>
        <details class="lab-evidence"><summary>查看演示执行记录</summary><ol class="lab-records"></ol></details>
      </section>
    </div>
    <footer class="lab-footer"><p>本地交互体验 · AI 回复、提交、分享与日程写入为演示模拟。课程与文件为 2026-12-09 本机节选，水源为 2026-12-11 节选。这里的操作不会修改真实账户。</p><a href="https://github.com/Augety-silence/sjtu-learning-assistant" target="_blank" rel="noopener">了解项目与源码</a></footer>`;
  document.body.prepend(shell);
  const stage = shell.querySelector('.lab-stage');
  const live = document.createElement('div'); live.className = 'story-live lab-live';
  live.hidden = true; live.inert = true; live.append(root); stage.append(live);
  const extraStyle = document.createElement('style');
  extraStyle.textContent = `.lab-live{position:absolute!important;inset:0!important;border-radius:0!important;width:100%!important;height:100%!important;animation:none!important}.lab-live[hidden]{display:none!important}.lab-live[data-native="true"] #root,.lab-live[data-native="true"] .gallery,.lab-live[data-native="true"] .gallery-layout,.lab-live[data-native="true"] .gallery-workspace,.lab-live[data-native="true"] .gallery-extent,.lab-live[data-native="true"] .gallery-viewport,.lab-live[data-native="true"] .gallery-stage,.lab-live[data-native="true"] iframe.gallery-frame{width:100%!important;height:100%!important;transform:none!important}.lab-shell[data-layout="focus"] .lab-intro,.lab-shell[data-layout="focus"] .lab-task-area,.lab-shell[data-layout="focus"] .lab-reset-note,.lab-shell[data-layout="focus"] .lab-evidence,.lab-shell[data-layout="focus"] .lab-footer{display:none}.lab-loading{position:absolute;inset:0;z-index:10;background:#fff;display:grid;place-content:center;padding:20px;text-align:center;font-size:14px;color:#555}.lab-loading[hidden]{display:none}.lab-skip{position:fixed;top:-100px;left:16px;z-index:100;padding:12px;background:#fff;color:#222}.lab-skip:focus{top:12px}.lab-reset-note{font-size:12px;color:var(--lab-muted);line-height:1.7;margin:10px 0 22px}.lab-task-area{border-top:1px solid var(--lab-line);padding-top:20px}.lab-task-area h2{font-size:18px;font-weight:550;margin:0 0 10px}.lab-task-area p{font-size:13px;line-height:1.8;color:var(--lab-muted);margin:8px 0}.lab-task-area ol{padding-left:22px}.lab-task-area li{font-size:13px;line-height:1.9;margin:8px 0}.lab-evidence{margin-top:20px;font-size:12px;color:var(--lab-muted)}.lab-evidence summary{cursor:pointer}.lab-records{max-height:240px;overflow:auto;padding-left:20px;line-height:1.8}.lab-route-row{display:flex;gap:6px;align-items:start;margin:8px 0}.lab-route-row>button:first-child{flex:1}.lab-route-row button{min-width:30px;padding:6px;font-size:12px}.lab-custom-input{width:100%;box-sizing:border-box;border:1px solid var(--lab-line);border-radius:4px;padding:9px;background:var(--lab-surface);color:var(--lab-ink);font:inherit;margin:6px 0 12px}.lab-journey-task{display:flex;gap:12px;align-items:center;flex-wrap:wrap}.lab-journey-task>div{flex:1;min-width:200px}.lab-outcome{padding:12px 0;border-top:1px solid var(--lab-line)}.lab-scene-item .lab-favorite-mark{float:right}.lab-status{margin:0}.lab-toolbar select{max-width:300px}@media(max-width:600px){.lab-toolbar select{max-width:calc(100vw - 105px)}.lab-header-actions{flex-wrap:nowrap}.lab-brand svg{display:none}}`;
  document.head.append(extraStyle);
  const api = () => window.__SJTU_GALLERY__;
  const q = selector => shell.querySelector(selector);
  let modules = [], journeys = [], active = null, selected = null, mode = 'explore', journey = null, journeyIndex = 0;
  let sequence = 0, readyTimer = 0, recordTimer = 0, startupTimer = 0, closed = false, ready = false, status = 'loading', records = [], frameDocument = null;
  let manualRequested = true, manualCleanup = () => {}, resizeObserver;
  const stateMap = new Map(), completion = new Set(), favorites = new Set();
  let routeSerial=0;
  const newRouteId=()=>window.crypto?.randomUUID?.() || 'route-'+Date.now()+'-'+(++routeSerial);
  let route = [], routeTitle = '我的学习路线';
  const storageName = 'sjtu-experience-ui-v1';
  const knownScene = id => modules.flatMap(m => m.scenes).find(s => s.id === id);
  const owner = id => modules.find(m => m.scenes.some(s => s.id === id));
  const metadata = () => active ? metadataFactory(active) : null;
  function savePreferences() {
    try { localStorage.setItem(storageName, JSON.stringify({favorites:[...favorites],route:route.slice(0,12),routeTitle,theme:shell.dataset.theme,layout:shell.dataset.layout})); } catch { /* file:// 和隐私模式允许仅当前窗口保存。 */ }
  }
  function loadPreferences() {
    try {
      const saved = JSON.parse(localStorage.getItem(storageName) || 'null'); if (!saved || typeof saved !== 'object') return;
      if (Array.isArray(saved.favorites)) saved.favorites.filter(id => typeof id === 'string' && knownScene(id)).slice(0,60).forEach(id => favorites.add(id));
      if (Array.isArray(saved.route)) route = saved.route.filter(item => item && typeof item.sceneId === 'string' && knownScene(item.sceneId) && typeof item.task === 'string').slice(0,12).map(item => ({id:newRouteId(),sceneId:item.sceneId,task:item.task.slice(0,160)}));
      if (typeof saved.routeTitle === 'string') routeTitle = saved.routeTitle.slice(0,60);
      if (saved.theme === 'dark') shell.dataset.theme = 'dark';
      if (saved.layout === 'focus') shell.dataset.layout = 'focus';
    } catch { /* 损坏偏好不阻塞体验。 */ }
  }
  function node(tag, text, className) { const n=document.createElement(tag); if(text!==undefined)n.textContent=text; if(className)n.className=className; return n; }
  function button(text, action, className) { const n=node('button',text,className); n.type='button';n.addEventListener('click',action);return n; }
  function setStatus(next, text) {
    status=next; q('.lab-status').dataset.state=next; q('.lab-status').textContent=text;
    if(active)stateMap.set(active.id,{id:active.id,scene:selected.id,status:next,steps:records});
    q('[data-action="play"]').disabled=!ready || next==='playing';
    q('[data-action="manual"]').disabled=!active;
    q('[data-action="reset"]').disabled=!active;
  }
  function align() {
    if (closed) return;
    live.dataset.native='true';stage.classList.add('is-native');
    root.style.transform='none';
    // 按当前原生窗口的可用区域布局，不改变 App 的字号和点击坐标。
    const top=stage.getBoundingClientRect().top+window.scrollY;
    const caption=q('.lab-stage-caption').getBoundingClientRect().height;
    stage.style.height=Math.max(280,innerHeight-top-caption-34)+'px';
  }

  function pauseMedia(doc) {
    if(!doc)return;
    for(const media of doc.querySelectorAll('video,audio'))try{media.pause();}catch{}
    for(const child of doc.querySelectorAll('iframe'))try{pauseMedia(child.contentDocument);}catch{}
  }
  function renderRecords(rows) {
    records=rows || [];
    const list=q('.lab-records'); list.replaceChildren();
    for(const row of records)list.append(node('li',`${row.status==='passed'?'已完成':row.status==='failed'?'未完成':'执行中'} · ${row.label || ''}${row.detail?'：'+row.detail:''}`));
    if(!records.length)list.append(node('li','还未播放自动流程。可以直接操作窗口，或选择「观看流程」。'));
    if(active)stateMap.set(active.id,{id:active.id,scene:selected.id,status,steps:records});
  }
  function pause(reason='已交给你操作，当前页面保留。') {
    manualRequested=true; api()?.pause(); clearInterval(recordTimer);
    if(status==='playing'){sequence++;setStatus('paused',reason);}
    else if(status==='loading')q('.lab-status').textContent='正在打开页面，就绪后交给你操作。';
    else if(ready)setStatus('ready',reason);
    if(ready)live.inert=false;
  }
  function listenManual(doc) {
    manualCleanup(); const removers=[];
    // 嵌入窗口可能比生产 App 的常规桌面窗口更窄，保持标题和全部操作可达。
    if(doc?.head && !doc.querySelector('[data-experience-compat]')){
      const compat=doc.createElement('style');compat.dataset.experienceCompat='true';
      compat.textContent='@media(max-width:600px){.v2-app-header{height:auto!important;min-height:62px;flex-shrink:0;flex-wrap:wrap;gap:8px;padding-top:12px;padding-bottom:12px;align-items:flex-start}.v2-app-header>div:first-child{flex:1 0 100%;min-width:0;gap:10px}.v2-app-header>div:last-child{flex:1 0 100%;min-width:0;flex-wrap:wrap;justify-content:flex-start;gap:8px}.v2-app-header h1{white-space:normal;overflow-wrap:anywhere}.v2-app-header button{min-height:36px}}';
      doc.head.append(compat);
    }
    const visit=current=>{
      if(!current)return;
      const handler=e=>{if(e.isTrusted && status==='playing')pause('你已接管操作，自动点击已停止。');};
      current.addEventListener('pointerdown',handler,true);current.addEventListener('keydown',handler,true);
      removers.push(()=>{current.removeEventListener('pointerdown',handler,true);current.removeEventListener('keydown',handler,true);});
      for(const frame of current.querySelectorAll('iframe')){
        try{visit(frame.contentDocument);}catch{}
        const loaded=()=>{try{visit(frame.contentDocument);}catch{}};frame.addEventListener('load',loaded);removers.push(()=>frame.removeEventListener('load',loaded));
      }
    };visit(doc);manualCleanup=()=>{for(const remove of removers)remove();};
  }
  async function play() {
    if(!active || !selected || !ready || closed || document.hidden)return;
    const module=active,scene=selected,token=++sequence;
    manualRequested=false;live.inert=false;renderRecords([]);setStatus('playing','正在演示实际点击与输入。点击窗口即可接管。');
    const plan=playbackFactory(scene,module);
    clearInterval(recordTimer);recordTimer=setInterval(()=>{
      if(token!==sequence || closed)return;
      const snapshot=api()?.snapshot();if(snapshot?.id===scene.id){renderRecords(snapshot.steps || []);const row=snapshot.steps?.find(r=>r.status==='running');if(row)q('.lab-status').textContent='正在演示：'+row.label;}
    },650);
    try {
      const rows=await api().run(scene.id,1.25,{stepIndices:plan.stepIndices});
      if(closed || token!==sequence || selected!==scene)return;
      clearInterval(recordTimer);renderRecords(rows);manualRequested=true;
      const failed=rows.find(row=>row.status==='failed');
      if(failed)setStatus('failed','流程停在「'+failed.label+'」。可自己操作或重置重试，详情见执行记录。');
      else if(rows.length===plan.total && rows.every(row=>row.status==='passed'))setStatus('complete','流程已演示完成。现在可以自己试试。');
      else setStatus('paused','自动演示已停止，当前页面可以继续操作。');
    }catch(error){if(token===sequence){clearInterval(recordTimer);setStatus('failed','演示未完成：'+String(error.message || error));}}
  }
  function openScene(moduleId, sceneId, autoplay=false, force=false) {
    const module=modules.find(m=>m.id===moduleId), scene=module?.scenes.find(s=>s.id===(sceneId || module.scene));
    const reuseInitial = !active && api()?.snapshot()?.id===scene?.id;
    if(!scene || closed)return false;
    const previousFocus=document.activeElement,focusScene=previousFocus?.dataset.scene,focusModule=previousFocus?.dataset.module;
    if(selected?.id===scene.id && !force){if(autoplay && ready)void play();return true;}
    api().pause();sequence++;clearTimeout(readyTimer);clearInterval(recordTimer);manualCleanup();manualCleanup=()=>{};
    active=module;selected=scene;frameDocument=null;ready=false;manualRequested=!autoplay;records=[];
    live.inert=true;live.hidden=false;q('.lab-loading').hidden=false;q('.lab-loading').textContent='正在打开 '+scene.name+'…';
    renderSelection();renderDirectory();renderTask();renderRecords([]);
    if(focusScene){[...shell.querySelectorAll('[data-scene]')].find(button=>button.dataset.scene===scene.id)?.focus({preventScroll:true});}
    else if(focusModule){const target=[...shell.querySelectorAll('.lab-nav-item[data-module]')].find(button=>button.dataset.module===module.id);(target || q('#lab-scene'))?.focus({preventScroll:true});}
    setStatus('loading','正在打开 '+scene.name+'…');
    try{if(!reuseInitial)api().select(scene.id,{reveal:false});}catch(error){setStatus('failed','页面未能打开：'+String(error.message || error));return false;}
    const token=sequence, started=performance.now();
    function check(){
      if(closed || token!==sequence)return;
      const snapshot=api()?.snapshot(),frame=root.querySelector('iframe.gallery-frame');let doc;
      try{doc=frame?.contentDocument;}catch{}
      const alert=root.querySelector('.gallery-stage [role="alert"]');
      if(alert){setStatus('failed','页面未能打开，可重置重试。');q('.lab-loading').textContent=alert.textContent;return;}
      if(snapshot?.id===scene.id && snapshot.ready && frame?.dataset.ready==='true' && doc?.readyState==='complete'){
        frameDocument=doc;ready=true;live.hidden=false;live.inert=false;q('.lab-loading').hidden=true;listenManual(doc);align();
        setStatus('ready','可以直接操作。选一项任务试试，或观看流程。');
        if(autoplay && !manualRequested)readyTimer=setTimeout(()=>void play(),500);
      }else if(performance.now()-started>20000){setStatus('failed','打开超时，请重置流程或换一个入口。');q('.lab-loading').textContent='当前页面打开超时。请使用上方「重置流程」重试。';}
      else readyTimer=setTimeout(check,100);
    }readyTimer=setTimeout(check,50);
    try{history.replaceState(null,'','#'+module.id);}catch{}
    return true;
  }
  function renderSelection(){
    const select=q('#lab-scene');select.replaceChildren();
    for(const scene of active.scenes){const option=node('option',scene.name);option.value=scene.id;select.append(option);}select.value=selected.id;
    q('.lab-intro h1').textContent=active.id==='overview'?'把学习，接着往前做。':active.title;
    q('.lab-description').textContent=active.id==='overview'?'上海交通大学学习助手。课程、资料、日程与 AI，在同一个工作台里接着做。':metadata().outcome;
    q('[data-action="favorite"]').textContent=favorites.has(selected.id)?'已收藏':'收藏';
    q('[data-action="favorite"]').setAttribute('aria-pressed',String(favorites.has(selected.id)));
  }
  function sceneItem(scene){
    const n=button('',()=>{const m=owner(scene.id);openScene(m.id,scene.id);if(innerWidth<=900){shell.dataset.sidebar='closed';q('.lab-sidebar-toggle').setAttribute('aria-expanded','false');}},'lab-scene-item');
    n.dataset.scene=scene.id;if(selected?.id===scene.id)n.setAttribute('aria-current','page');
    n.append(node('strong',scene.name),node('small',scene.description || owner(scene.id)?.title || '打开这个功能继续体验'));
    return n;
  }
  function renderDirectory(){
    const content=q('.lab-directory-content'),query=q('.lab-search input').value.trim().toLowerCase();
    const focused=document.activeElement,focusRouteId=focused?.closest('.lab-route-row')?.dataset.routeId,focusAction=focused?.dataset.routeAction,focusJourney=focused?.dataset.journey;
    content.replaceChildren();
    if(query){
      const matches=modules.flatMap(m=>m.scenes).filter(s=>`${s.name} ${s.description || ''} ${owner(s.id).title} ${s.id}`.toLowerCase().includes(query));
      content.append(node('h2',matches.length+' 个匹配入口'));
      for(const scene of matches)content.append(sceneItem(scene));
      if(!matches.length){content.append(node('p','没有匹配入口。试试「讲义」「日程」或「AI」。','lab-empty'));content.append(button('清除搜索',()=>{q('.lab-search input').value='';renderDirectory();}));}return;
    }
    if(mode==='journeys'){
      content.append(node('h2','从学习任务开始'));
      for(const item of journeys){const b=button('',()=>{journey=item;journeyIndex=0;renderDirectory();const first=item.steps[0];openScene(first.moduleId);renderTask();},'lab-scene-item');b.append(node('strong',item.title),node('small',item.description));b.dataset.journey=item.id;if(journey?.id===item.id)b.setAttribute('aria-current','page');content.append(b);}if(focusJourney)[...content.querySelectorAll('[data-journey]')].find(button=>button.dataset.journey===focusJourney)?.focus({preventScroll:true});return;
    }
    if(mode==='custom'){
      content.append(node('h2','安排自己的体验顺序'));
      const label=node('label','路线名称');const name=node('input');name.className='lab-custom-input';name.value=routeTitle;name.maxLength=60;name.setAttribute('aria-label','路线名称');name.addEventListener('change',()=>{routeTitle=name.value.trim() || '我的学习路线';savePreferences();renderTask();});label.append(name);content.append(label);
      if(!route.length)content.append(node('p','在任意流程下点击「加入我的路线」，把常用功能串成自己的顺序。','lab-empty'));
      route.forEach((item,index)=>{
        const row=node('div',undefined,'lab-route-row');row.dataset.routeId=item.id;const scene=knownScene(item.sceneId);
        row.append(button((index+1)+'. '+item.task,()=>{journey=null;journeyIndex=index;openScene(owner(item.sceneId).id,item.sceneId);renderTask();}));row.firstChild.dataset.routeAction='open';
        const up=button('上移',()=>{[route[index-1],route[index]]=[route[index],route[index-1]];savePreferences();renderDirectory();renderTask();restoreRouteFocus(item.id,'up');});up.dataset.routeAction='up';up.disabled=index===0;up.setAttribute('aria-label','上移 '+item.task);
        const remove=button('移除',()=>{route.splice(index,1);completion.delete('custom:'+item.id);savePreferences();renderDirectory();renderTask();restoreRouteFocus(route[Math.min(index,route.length-1)]?.id,'open');});remove.dataset.routeAction='remove';remove.setAttribute('aria-label','移除 '+item.task);row.append(up,remove);content.append(row);
        const task=node('input');task.className='lab-custom-input';task.value=item.task;task.maxLength=160;task.setAttribute('aria-label','任务说明 '+(index+1));task.addEventListener('change',()=>{item.task=task.value.trim() || scene.name;row.firstChild.textContent=(route.indexOf(item)+1)+'. '+item.task;up.setAttribute('aria-label','上移 '+item.task);remove.setAttribute('aria-label','移除 '+item.task);completion.delete('custom:'+item.id);savePreferences();renderTask();});content.append(task);
      });
      content.append(button('导出路线',()=>{
        const data=JSON.stringify({version:1,title:routeTitle,steps:route},null,2);const url=URL.createObjectURL(new Blob([data],{type:'application/json'}));const link=node('a');link.href=url;link.download='SJTU-我的学习路线.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
      }));
      const labelImport=node('label','导入路线 JSON');const input=node('input');input.type='file';input.accept='.json,application/json';input.className='lab-custom-input';input.setAttribute('aria-label','导入路线 JSON');
      input.addEventListener('change',async()=>{
        try{
          const file=input.files?.[0];if(!file)return;if(file.size>20000)throw Error('文件过大');const data=JSON.parse(await file.text());
          if(data.version!==1 || !Array.isArray(data.steps) || data.steps.length>12 || data.steps.some(s=>!s || !knownScene(s.sceneId) || typeof s.task!=='string' || s.task.length>160))throw Error('路线格式或功能入口无效');
          for(const key of [...completion])if(key.startsWith('custom:'))completion.delete(key);route=data.steps.map(s=>({id:newRouteId(),sceneId:s.sceneId,task:s.task}));routeTitle=typeof data.title==='string'?data.title.slice(0,60):'我的学习路线';savePreferences();renderDirectory();renderTask();q('.lab-status').textContent='路线已导入，可以选择一步开始。';
        }catch(error){q('.lab-status').textContent='导入失败：'+error.message+'。现有路线保留。';}
      });labelImport.append(input);content.append(labelImport);if(focusRouteId)restoreRouteFocus(focusRouteId,focusAction);return;
    }
    if(favorites.size){const section=node('section',undefined,'lab-nav-group');section.append(node('h3','已收藏'));for(const id of favorites)section.append(sceneItem(knownScene(id)));content.append(section);}
    const categories=[...new Set(modules.map(m=>metadataFactory(m).category))];
    for(const category of categories){const group=node('section',undefined,'lab-nav-group');group.append(node('h3',category));for(const m of modules.filter(m=>metadataFactory(m).category===category)){const b=button('',()=>openScene(m.id),'lab-nav-item');b.dataset.module=m.id;if(active?.id===m.id)b.setAttribute('aria-current','page');b.append(node('span',m.title),node('small',String(m.scenes.length)));group.append(b);}content.append(group);}
  }
  function restoreRouteFocus(id,action='open'){const row=[...shell.querySelectorAll('.lab-route-row')].find(row=>row.dataset.routeId===id);const target=row?.querySelector('[data-route-action="'+action+'"]');(target && !target.disabled?target:row?.querySelector('button') || q('[aria-label="路线名称"]'))?.focus({preventScroll:true});}
  function renderTask(){
    const area=q('.lab-task-area');area.replaceChildren();if(!active)return;
    const items=mode==='custom'?route.map(item=>({key:item.id,moduleId:owner(item.sceneId).id,sceneId:item.sceneId,task:item.task,hint:'选择这一步，在窗口中亲自操作。'})):mode==='journeys' && journey?journey.steps:null;
    if(items?.length){
      area.append(node('h2',mode==='custom'?routeTitle:journey.title),node('p','按你的节奏操作。完成体验后手动标记，不代表真实业务已提交。'));
      const list=node('ol');items.forEach((item,index)=>{
        const key=mode==='custom'?'custom:'+item.key:journey.id+':'+index;
        const li=node('li');li.className='lab-journey-task';const text=node('div');
        const taskButton=button(item.task,()=>{journeyIndex=index;openScene(item.moduleId,item.sceneId);renderTask();[...area.querySelectorAll('[data-task-key]')].find(button=>button.dataset.taskKey===key)?.focus({preventScroll:true});});taskButton.dataset.taskKey=key;text.append(taskButton,node('p',item.hint));
        const done=completion.has(key);
        const mark=button(done?'已体验':'标记已体验',()=>{if(done)completion.delete(key);else completion.add(key);renderTask();[...area.querySelectorAll('[data-completion-key]')].find(button=>button.dataset.completionKey===key)?.focus({preventScroll:true});});mark.dataset.completionKey=key;mark.setAttribute('aria-pressed',String(done));li.append(text,mark);list.append(li);
      });area.append(list);return;
    }
    area.append(node('h2','试着完成一个小任务'));
    const list=node('ol');for(const task of metadata().tasks)list.append(node('li',task));area.append(list);
    area.append(node('p',metadata().boundary,'lab-outcome'));
    if(mode==='journeys')area.append(node('p','从目录选一条学习场景，获得连续任务提示。'));
  }
  function setMode(next){mode=next;for(const b of shell.querySelectorAll('[data-mode]'))b.setAttribute('aria-pressed',String(b.dataset.mode===mode));renderDirectory();renderTask();if(innerWidth<=900){shell.dataset.sidebar='open';q('.lab-sidebar-toggle').setAttribute('aria-expanded','true');}}
  function updateAppearance(){q('[data-action="theme"]').textContent=shell.dataset.theme==='dark'?'浅色外观':'深色外观';q('[data-action="theme"]').setAttribute('aria-pressed',String(shell.dataset.theme==='dark'));q('[data-action="layout"]').textContent=shell.dataset.layout==='focus'?'恢复目录':'展开工作台';q('[data-action="layout"]').setAttribute('aria-pressed',String(shell.dataset.layout==='focus'));requestAnimationFrame(align);}
  q('#lab-scene').addEventListener('change',e=>openScene(active.id,e.target.value));
  q('.lab-search input').addEventListener('input',renderDirectory);
  q('[data-action="play"]').addEventListener('click',()=>void play());
  q('[data-action="manual"]').addEventListener('click',()=>pause());
  q('[data-action="reset"]').addEventListener('click',()=>{if(active)openScene(active.id,selected.id,false,true);});
  q('[data-action="favorite"]').addEventListener('click',()=>{if(!selected)return;if(favorites.has(selected.id))favorites.delete(selected.id);else favorites.add(selected.id);savePreferences();renderSelection();renderDirectory();});
  q('[data-action="add-route"]').addEventListener('click',()=>{if(!selected)return;if(route.length>=12){q('.lab-status').textContent='路线最多 12 步，可先在「我的路线」移除一步。';return;}route.push({id:newRouteId(),sceneId:selected.id,task:selected.name});savePreferences();setMode('custom');q('.lab-status').textContent='已加入路线，可调整顺序和任务说明。';});
  q('[data-action="theme"]').addEventListener('click',()=>{shell.dataset.theme=shell.dataset.theme==='dark'?'paper':'dark';updateAppearance();savePreferences();});
  q('[data-action="layout"]').addEventListener('click',()=>{shell.dataset.layout=shell.dataset.layout==='focus'?'split':'focus';updateAppearance();savePreferences();});
  q('.lab-sidebar-toggle').addEventListener('click',()=>{shell.dataset.sidebar=shell.dataset.sidebar==='open'?'closed':'open';q('.lab-sidebar-toggle').setAttribute('aria-expanded',String(shell.dataset.sidebar==='open'));});
  for(const b of shell.querySelectorAll('[data-mode]'))b.addEventListener('click',()=>setMode(b.dataset.mode));
  q('.lab-brand').addEventListener('click',e=>{e.preventDefault();openScene('overview');});
  const visibility=()=>{if(document.hidden){pause('窗口进入后台，自动演示已停止。');pauseMedia(frameDocument);}};
  const keydown=e=>{if(e.key==='Escape' && shell.dataset.sidebar==='open'){shell.dataset.sidebar='closed';q('.lab-sidebar-toggle').setAttribute('aria-expanded','false');q('.lab-sidebar-toggle').focus();}};
  function cleanup(){if(closed)return;closed=true;sequence++;api()?.pause();pauseMedia(frameDocument);clearTimeout(readyTimer);clearTimeout(startupTimer);clearInterval(recordTimer);manualCleanup();resizeObserver?.disconnect();document.removeEventListener('visibilitychange',visibility);document.removeEventListener('keydown',keydown);window.removeEventListener('resize',align);window.removeEventListener('pagehide',cleanup);}
  document.addEventListener('visibilitychange',visibility);document.addEventListener('keydown',keydown);window.addEventListener('resize',align,{passive:true});window.addEventListener('pagehide',cleanup,{once:true});
  const started=performance.now();
  function start(){
    if(closed)return;
    if(!api()){if(performance.now()-started>20000){q('.lab-loading').textContent='学习助手未能启动，请重新打开此文件。';return;}startupTimer=setTimeout(start,100);return;}
    if(sceneFactory)sceneFactory(api().scenes);
    modules=moduleFactory(api().scenes);journeys=journeyFactory(modules);loadPreferences();updateAppearance();
    if(typeof ResizeObserver==='function'){resizeObserver=new ResizeObserver(align);resizeObserver.observe(stage);}
    const publicApi={
      modules:modules.map(m=>({id:m.id,title:m.title,scene:m.scene,scenes:m.scenes.map(s=>s.id)})),journeys,
      select:(id,sceneId,autoplay=false)=>openScene(id,sceneId,autoplay),navigate:id=>openScene(id),play,pause,setMode,cleanup,
      plan:(id,sceneId)=>{const m=modules.find(m=>m.id===id),s=m?.scenes.find(s=>s.id===(sceneId || m.scene));return s?playbackFactory(s,m):null;},
      snapshot:()=>({active:active?.id || null,scene:selected?.id || null,status,mode,sequence,expanded:shell.dataset.layout==='focus',previewDocumentReady:ready && frameDocument===root.querySelector('iframe.gallery-frame')?.contentDocument,plannedStepCount:selected?playbackFactory(selected,active).total:0,states:[...stateMap.values()],instances:root.querySelectorAll('iframe.gallery-frame').length,route:route.map(item=>({...item})),favorites:[...favorites],theme:shell.dataset.theme,display:'native',nativeSize:live.dataset.native==='true',journey:journey?.id || null,journeyIndex}),
    };window.__SJTU_EXPERIENCE__=publicApi;window.__SJTU_SCROLL_SHOWCASE__=publicApi;
    const requested=location.hash.slice(1);openScene(modules.some(m=>m.id===requested)?requested:modules[0].id);
  }start();
}
