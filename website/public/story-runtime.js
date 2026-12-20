window.__SJTU_BOOT_GALLERY__ = (resources) => (function runtime(resources,excerpts=null,localResources=null,scrollMount=null,scrollModules=null,scrollPlan=null,scrollStyle=null,shuiyuanExcerpts=null){
 window.__SJTU_SCROLL_SHOWCASE_ENABLED__=Boolean(scrollMount);
 window.__SJTU_LOCAL_EXCERPTS__=excerpts;
 window.__SJTU_LOCAL_RESOURCES__=localResources;
 window.__SJTU_SHUIYUAN_EXCERPTS__=shuiyuanExcerpts;
 const decoded=new Map(),urls=new Map(),working=new Set();
 function offlineFetch(assets,nativeFetch){
  return async(input,init)=>{
   const signal=init?.signal||(typeof input==="object"?input.signal:undefined);
   if(signal?.aborted)throw new DOMException("读取已取消","AbortError");
   const value=typeof input==="string"?input:input.url||String(input);
   if(value.startsWith("data:")||value.startsWith("blob:")){
    if(!nativeFetch)throw new Error("当前环境没有本地数据读取能力");
    return nativeFetch(input,init);
   }
   const url=new URL(value,"https://sjtu-gallery.invalid/");
   const path=url.pathname.replace(/^\//,"");
   const asset=assets[path];
   if(!path.startsWith("pdf-assets/")||!asset)throw new Error("离线演示没有该资源："+path);
   if(asset.url){
    if(!nativeFetch)throw new Error("当前环境没有静态素材读取能力");
    return nativeFetch(asset.url,{...init,signal});
   }
   const bytes=Uint8Array.from(atob(asset.data),c=>c.charCodeAt(0));
   return new Response(bytes,{status:200,headers:{"Content-Type":asset.mime}});
  };
 }
 const pdfAssets=Object.fromEntries(Object.entries(resources).filter(([path])=>path.startsWith("pdf-assets/")).map(([path,asset])=>[path,asset.url?{...asset,url:new URL(asset.url+"?sha="+asset.sha256,location.href).href}:asset]));
 window.__SJTU_GALLERY_RESOURCE_FETCH__=offlineFetch(pdfAssets,window.fetch?.bind(window));
 window.__SJTU_GALLERY_WORKER_ASSETS__=pdfAssets;
 window.__SJTU_GALLERY_FETCH_FACTORY__=offlineFetch.toString();
 window.__SJTU_GALLERY_MODULE_TEXT__={};

 const decode=path=>{if(!decoded.has(path)){if(typeof resources[path].text==="string")decoded.set(path,resources[path].text);else{const raw=atob(resources[path].data);const bytes=Uint8Array.from(raw,c=>c.charCodeAt(0));decoded.set(path,new TextDecoder().decode(bytes));}}return decoded.get(path);};
 const normalize=(from,to)=>{if(to.startsWith("data:")||to.startsWith("blob:")||to.startsWith("http"))return null;const parts=(to.startsWith("/")?to.slice(1):from.slice(0,from.lastIndexOf("/")+1)+to).split("/"),out=[];for(const p of parts){if(p==="..")out.pop();else if(p&&p!==".")out.push(p);}return out.join("/").split(/[?#]/)[0];};
 /* sjtu-static-fonts */ const binary=path=>resources[path].url?new URL(resources[path].url+"?sha="+resources[path].sha256,location.href).href:"data:"+resources[path].mime+";base64,"+(typeof resources[path].text==="string"?btoa(Array.from(new TextEncoder().encode(path.endsWith(".css")?style(path):resources[path].text),c=>String.fromCharCode(c)).join("")):resources[path].data)+(path.endsWith(".css")?"#sjtu.css":"");

  /* sjtu-task-gallery-start */
  const taskGalleryAdapterSource = "\n  let taskGallerySequence = 0;\n  function bindTaskGalleryApi(element, api) {\n    const container = element?.closest('[data-sjtu-task-gallery-instance]');\n    const instance = container?.__sjtuTaskGalleryInstance__;\n    if (instance && !instance.disposed) {\n      instance.api = api;\n      if (container.dataset.taskPreparation !== 'true') window.__SJTU_GALLERY__ = api;\n    }\n    return instance;\n  }\n  // Gallery 的组件 effect 会在同一派生模块内调用这个函数。\n  void bindTaskGalleryApi;\n  function mountTaskGallery(container) {\n    if (!container || container.ownerDocument !== document || !container.isConnected) {\n      throw new TypeError('Gallery 实例需要当前页面中已连接的容器。');\n    }\n    if (container.__sjtuTaskGalleryInstance__) throw new Error('这个容器已经挂载 Gallery。');\n    container.dataset.sjtuTaskGalleryInstance = String(++taskGallerySequence);\n    const reactRoot = ze.createRoot(container);\n    const instance = {\n      container,\n      api: null,\n      disposed: false,\n      getApi() { return instance.disposed ? null : instance.api; },\n      dispose() {\n        if (instance.disposed) return;\n        instance.disposed = true;\n        try { instance.api?.pause(); }\n        finally {\n          try { reactRoot.unmount(); }\n          finally {\n            instance.api = null;\n            delete container.__sjtuTaskGalleryInstance__;\n            container.removeAttribute('data-sjtu-task-gallery-instance');\n            container.remove();\n          }\n        }\n      }\n    };\n    container.__sjtuTaskGalleryInstance__ = instance;\n    try { reactRoot.render(l.jsx(Tt, {})); }\n    catch (error) { instance.dispose(); throw error; }\n    return instance;\n  }\n  window.__SJTU_TASK_GALLERY_MOUNT__ = mountTaskGallery;\n  const taskGalleryHost = document.getElementById('root');\n  if (taskGalleryHost) {\n    const container = document.createElement('div');\n    container.className = 'task-gallery-container';\n    container.style.cssText = 'width:100%;min-width:0';\n    taskGalleryHost.replaceChildren(container);\n    window.__SJTU_TASK_GALLERY_INSTANCE__ = mountTaskGallery(container);\n  }\n";
function taskGallerySource(path, code, adapter) {
  if (!/^assets\/product-gallery-[^/]+\.js$/.test(path)) return code;
  const entry = 'const Ne=document.getElementById("root");Ne&&ze.createRoot(Ne).render(l.jsx(Tt,{}));';
  const effectStart = 'h.useEffect(()=>(window.__SJTU_GALLERY__={';
  const effectEnd = '},()=>{B(),delete window.__SJTU_GALLERY__}),[ke,B,W])';
  if (code.split(entry).length !== 2 || code.split(effectStart).length !== 2 || code.split(effectEnd).length !== 2) {
    throw new Error('Gallery 模块的挂载或实例接口位置不唯一，无法安全适配。');
  }
  return code.replace(effectStart, 'h.useEffect(()=>{const element=X.current;const api={')
    .replace(effectEnd, '};const instance=bindTaskGalleryApi(element,api);return()=>{B();if(instance?.api===api)instance.api=null;if(window.__SJTU_GALLERY__===api)delete window.__SJTU_GALLERY__};},[ke,B,W])')
    .replace(entry, adapter);
}
  /* sjtu-task-gallery-end */
function resourceUrl(path){
  if(urls.has(path))return urls.get(path);
  if(!resources[path])return path;
  if(!path.endsWith(".js"))return binary(path);
  if(resources[path].url){
   const url=binary(path);
   // Worker 仍使用原来的 fetch 适配，PDF 引擎在打开阅读模块后才导入。
   if(/\.worker-[^/]+\.js$/.test(path))window.__SJTU_GALLERY_MODULE_TEXT__[url]="import("+JSON.stringify(url)+").catch(error=>{setTimeout(()=>{throw error;});});";
   urls.set(path,url);return url;
  }
  if(working.has(path))throw new Error("模块循环依赖无法离线导出："+path);
  working.add(path);
  let code=decode(path);
  if(!resources[path].strings)throw new Error("模块缺少语法解析位置："+path);
  for(const literal of [...resources[path].strings].sort((a,b)=>b.start-a.start)){
   const target=normalize(path,literal.value);
   if(!target||!resources[target])continue;
   code=code.slice(0,literal.start)+JSON.stringify(resourceUrl(target))+code.slice(literal.end);
  }
  /* sjtu-task-gallery-derive */ code = taskGallerySource(path, code, taskGalleryAdapterSource);
  const url=URL.createObjectURL(new Blob([code],{type:"text/javascript"}));
  window.__SJTU_GALLERY_MODULE_TEXT__[url]=code;
  urls.set(path,url);working.delete(path);return url;
 }
 function style(path){return decode(path).replace(/url\((["']?)([^)'"\s]+)\1\)/g,(full,_quote,value)=>{const target=normalize(path,value);return target&&resources[target]?"url("+binary(target)+")":full;});}
 function pageGuard(){
  // 演示壳按屏滚动；生产组件的自主滚动只留在各自iframe内部。
  if(window.top.__SJTU_SCROLL_SHOWCASE_ENABLED__){
   const scroll=window.Element?.prototype.scrollIntoView;
   if(scroll)window.Element.prototype.scrollIntoView=function(options){
    const settings=options&&typeof options==="object"?options:{block:options===false?"end":"start"};
    // 原组件的消息滚动只调整当前 iframe 内部，不依赖浏览器对 container 的支持。
    let container=this.parentElement;
    while(container){
     const style=getComputedStyle(container);
     if((container.scrollHeight>container.clientHeight+1&&/auto|scroll|overlay/.test(style.overflowY))||(container.scrollWidth>container.clientWidth+1&&/auto|scroll|overlay/.test(style.overflowX)))break;
     container=container.parentElement;
    }
    container ||= document.scrollingElement;
    if(!container)return;
    const box=this.getBoundingClientRect(),area=container.getBoundingClientRect();
    const rootContainer=container===document.scrollingElement;
    const top=rootContainer?0:area.top+container.clientTop,left=rootContainer?0:area.left+container.clientLeft;
    const height=rootContainer?innerHeight:container.clientHeight,width=rootContainer?innerWidth:container.clientWidth;
    const delta=(start,end,origin,size,mode)=>mode==="center"?(start+end)/2-origin-size/2:mode==="end"?end-origin-size:mode==="nearest"?(start<origin?start-origin:end>origin+size?end-origin-size:0):start-origin;
    container.scrollTo({top:container.scrollTop+delta(box.top,box.bottom,top,height,settings.block||"start"),left:container.scrollLeft+delta(box.left,box.right,left,width,settings.inline||"nearest"),behavior:settings.behavior||"auto"});
   };
   const focus=window.HTMLElement?.prototype.focus;
   if(focus)window.HTMLElement.prototype.focus=function(options){return focus.call(this,{...options,preventScroll:true});};
  }
  window.__SJTU_LOCAL_EXCERPTS__=window.top.__SJTU_LOCAL_EXCERPTS__||null;
  window.__SJTU_LOCAL_RESOURCES__=window.top.__SJTU_LOCAL_RESOURCES__||null;
  window.__SJTU_SHUIYUAN_EXCERPTS__=window.top.__SJTU_SHUIYUAN_EXCERPTS__||null;
  window.open=()=>null;
  window.fetch=(input,init)=>window.top.__SJTU_GALLERY_RESOURCE_FETCH__(input,init);
  const W=window.Worker;
  if(W)window.Worker=class extends W{
   constructor(url,options){
    let source=window.top.__SJTU_GALLERY_MODULE_TEXT__[String(url)];
    if(String(url).startsWith("data:"))source=new TextDecoder().decode(Uint8Array.from(atob(String(url).split(",")[1]),c=>c.charCodeAt(0)));
    if(source){
     const prefix="globalThis.fetch=("+window.top.__SJTU_GALLERY_FETCH_FACTORY__+")("+JSON.stringify(window.top.__SJTU_GALLERY_WORKER_ASSETS__)+",globalThis.fetch.bind(globalThis));\n";
     url=URL.createObjectURL(new Blob([prefix,source],{type:"text/javascript"}));
    }
    super(url,options);
   }
  };
  const children=[];
  const initializeFrames=()=>{
   for(const frame of document.querySelectorAll("iframe[data-gallery-document]")){
    let html=window.top.__SJTU_GALLERY_DOCUMENTS__[frame.dataset.galleryDocument];
    if(!html)throw new Error("离线子页面缺失："+frame.dataset.galleryDocument);
    const hash=frame.dataset.galleryHash||"";
    if(window.top.location?.protocol==="file:"){
     // about:srcdoc 继承本地宿主来源；路由在模块启动前保留，不新建 opaque Blob 文档。
     if(hash){
      const setup="<script>location.hash="+JSON.stringify(hash)+";<"+"/script>";
      html=html.replace(/<head(?:\s[^>]*)?>/,"$&"+setup);
     }
     frame.removeAttribute("src");
     frame.srcdoc=html;
    }else{
     const url=URL.createObjectURL(new Blob([html],{type:"text/html;charset=utf-8"}));
     children.push(url);
     frame.src=url+hash;
    }
   }
  };
  window.addEventListener?.("unload",()=>{for(const url of children)URL.revokeObjectURL(url);children.length=0;},{once:true});
  if(typeof document!=="undefined"){
   // 旧专项仅挂载组件，不经过App入口；所有离线页面在模块执行前启用同一CSS作用域。
   document.documentElement.dataset.uiRelease="2";
   if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",initializeFrames,{once:true});
   else initializeFrames();
  }
 }
 function hostStartupGuard(){
  document.documentElement.dataset.uiRelease="2";
  const fail=message=>{
   if(window.__SJTU_GALLERY__)return;
   let root=document.getElementById("root");
   if(!root){root=document.createElement("div");root.id="root";document.body.append(root);}
   const alert=document.createElement("p");
   alert.setAttribute("role","alert");
   alert.style.cssText="margin:24px;padding:16px;border:1px solid #c8c8c8;border-radius:6px;background:#f7f7f7;color:#626262;font:14px system-ui;line-height:1.8;overflow-wrap:anywhere";
   alert.textContent="学习助手演示页面未能启动："+message+"。请重新打开本页面，或重新导出。";
   root.replaceChildren(alert);
  };
  const error=event=>{
   if(window.__SJTU_GALLERY__)return;
   const message=event.message||"模块资源加载失败";
   (window.__SJTU_GALLERY_ERRORS__??=[]).push(message);
   fail(message);
  };
  const cleanup=()=>{
   clearTimeout(timer);
   window.removeEventListener("error",error,true);
   window.removeEventListener("unhandledrejection",rejection);
  };
  const rejection=event=>error({message:String(event.reason)});
  window.addEventListener("error",error,true);
  window.addEventListener("unhandledrejection",rejection);
  const timer=setTimeout(()=>{fail("页面启动超时");cleanup();},10000);
  window.addEventListener("unload",cleanup,{once:true});
 }
 const documents={},building=new Set();
 function documentFor(path){
  if(documents[path])return documents[path];
  if(building.has(path))throw new Error("嵌套页面循环："+path);
  building.add(path);
  let html=decode(path).replace(/<base\b[^>]*>/g,"");
  html=html.replace(/<link\b[^>]*>/g,tag=>{const href=tag.match(/href=["']([^"']+)/)?.[1];const target=href?normalize(path,href):null;if(tag.includes('rel="modulepreload"'))return "";if(target&&resources[target]&&target.endsWith(".css"))return "<style>"+style(target)+"</style>";return tag;});
  html=html.replace(/(<script\b[^>]*src=)(["'])([^"']+)\2/g,(full,prefix,quote,value)=>{const target=normalize(path,value);return target&&resources[target]?prefix+quote+resourceUrl(target)+quote:full;});
  html=html.replace(/<iframe\b([^>]*?)src=["']([^"']+)["']([^>]*)>/g,(full,first,value,last)=>{
   const target=normalize(path,value);
   if(!target||!resources[target])return full;
   documentFor(target);
   const hash=value.includes("#")?value.slice(value.indexOf("#")):"";
   return '<iframe '+first+' data-gallery-document="'+target+'" data-gallery-hash="'+hash+'" '+last+'>';
  });
  const guard='<base href="https://sjtu-gallery.invalid/"><script>('+pageGuard.toString()+')();<'+"/script>";
  html=html.replace(/<head(?:\s[^>]*)?>/,"$&"+guard);
  if(path==="tests/fixtures/product-gallery.html"){
   html=html.replace("<head>","<head><script>("+hostStartupGuard.toString()+")();<"+"/script>");
   html=html.replace('<div id="root"></div>','<div id="root"><p role="status" style="margin:24px;font:14px system-ui">正在打开学习助手逐页演示…</p></div>');
  }
  /* sjtu-product-theme-start */
  html=html.replace('</head>','<style data-product-theme="20261216">'+ "/* 与本地软件 2026-12-16 的中性主题保持一致。 */\n:root[data-ui-release=\"2\"] {\n --v2-page:#f7f7f7;--v2-bg:#fff;--v2-sidebar:#f7f7f7;--v2-soft:#f3f3f3;--v2-selected:#eaeaea;--v2-line:#e2e2e2;\n --v2-ink:#171717;--v2-muted:#626262;--v2-accent:#171717;--text-primary:#171717;--text-secondary:#626262;--text-tertiary:#686868;\n --text-inverse:#fff;--border-subtle:#e2e2e2;--border-strong:#c8c8c8;--surface-page:#fff;--surface-subtle:#f3f3f3;\n --surface-hover:#ededed;--surface-selected:#eaeaea;--surface-elevated:#fff;--surface-overlay:#fff;\n --action-primary:#171717;--focus-ring:#171717;--ink:#171717;--canvas:#fff;--app-line:#e2e2e2;--app-muted:#626262;--app-blue:#171717;\n --status-warning:#686868;--status-info:#171717;--aura-navigation:#f7f7f7;--aura-canvas:#fff;--aura-control:#f3f3f3;\n --aura-reading:#fff;--aura-border:#e2e2e2;--aura-border-highlight:transparent;--aura-border-lowlight:#e2e2e2;--aura-control-hover:#ededed;\n --glass-base-surface:#fff;--glass-card-surface:#fff;--glass-user-surface:#f3f3f3;\n --primary:#171717;--primary-foreground:#fff;--button-soft:#f3f3f3;--button-ink:#171717;--button-hover:#eaeaea;\n --button-primary:#171717;--button-primary-hover:#333;--button-primary-ink:#fff;--button-disabled-surface:#f1f1f1;--button-disabled-ink:#757575;\n --ai-source-link:#2563a8;--ai-source-link-hover:#1f518b;--scrollbar-thumb:#b8b8b8;\n}\n:root[data-ui-release=\"2\"][data-theme-mode=\"aime\"] {\n --v2-accent:var(--v2-ink);--action-primary:var(--v2-ink);--v2-sidebar:#f7f7f7;--v2-soft:#f3f3f3;--v2-selected:#eaeaea;--v2-line:#e2e2e2;--focus-ring:var(--v2-ink);\n}\n:root[data-ui-release=\"2\"][data-theme=\"dark\"] {\n --v2-page:#151515;--v2-bg:#191919;--v2-sidebar:#151515;--v2-soft:#252525;--v2-selected:#363636;--v2-line:#3d3d3d;\n --v2-ink:#f1f1f1;--v2-muted:#b8b8b8;--v2-accent:#f1f1f1;--text-primary:#f1f1f1;--text-secondary:#b8b8b8;--text-tertiary:#a4a4a4;--text-inverse:#191919;\n --border-subtle:#3d3d3d;--border-strong:#555;--surface-page:#191919;--surface-subtle:#252525;--surface-hover:#2e2e2e;--surface-selected:#363636;\n --surface-elevated:#191919;--surface-overlay:#191919;--glass-base-surface:#191919;--glass-card-surface:#191919;--glass-user-surface:#252525;\n --aura-navigation:#151515;--aura-canvas:#191919;--aura-control:#252525;--aura-reading:#191919;--aura-border:#3d3d3d;\n --action-primary:#f1f1f1;--focus-ring:#f1f1f1;--primary:#f1f1f1;--primary-foreground:#191919;\n --button-soft:#252525;--button-ink:#f1f1f1;--button-hover:#363636;--button-primary:#f1f1f1;--button-primary-hover:#d9d9d9;--button-primary-ink:#191919;\n --button-disabled-surface:#292929;--button-disabled-ink:#929292;--ai-source-link:#9bc0ef;--ai-source-link-hover:#c6dcfa;--scrollbar-thumb:#727272;\n}\n:root[data-ui-release=\"2\"] .v2-button-default,\n:root[data-ui-release=\"2\"] :is(.ui2-sidebar-actions .is-primary,.ai-workspace-new-chat,.extension-primary) {background:var(--button-primary);color:var(--button-primary-ink)}\n:root[data-ui-release=\"2\"] .v2-button-default:hover:not(:disabled) {background:var(--button-primary-hover)}\n:root[data-ui-release=\"2\"] .v2-button:disabled {opacity:1;color:var(--button-disabled-ink);background:var(--button-disabled-surface)}\n:root[data-ui-release=\"2\"] :is(input[type=checkbox],input[type=radio],input[type=range]) {accent-color:var(--v2-accent)}\n:root[data-ui-release=\"2\"] .gallery {color:#171717;background:#fff}\n:root[data-ui-release=\"2\"] .gallery :is(.gallery-seal,.gallery-primary) {background:#171717!important;color:#fff!important;border-color:#171717!important;box-shadow:none}\n:root[data-ui-release=\"2\"] .gallery :is(.gallery-eyebrow,.gallery-moving-pointer,.gallery-cursor) {color:#171717}\n:root[data-ui-release=\"2\"] .gallery-directory button[aria-current],:root[data-ui-release=\"2\"] .gallery-excerpts [role=tab][aria-selected=true] {color:#171717;background:#eaeaea}\n:root[data-ui-release=\"2\"] .gallery :is(.gallery-simulated,.gallery-local,.gallery-stage-feedback) {color:#626262;background:#f7f7f7;border-color:#e2e2e2}\n:root[data-ui-release=\"2\"] .gallery-step-change p {color:#626262}\n:root[data-ui-release=\"2\"] .gallery-steps [data-status=running] {background:#f3f3f3;border-color:#c8c8c8}\n/* 搜索与录音沿用本地最新界面状态，阅读命中采用蓝色。 */\n:root[data-ui-release=\"2\"] mark {background:#bfdcff;color:#222}\n:root[data-ui-release=\"2\"] mark.content-search-hit {background:#9cc7f5;color:#112c46}\n:root[data-ui-release=\"2\"] mark.content-search-hit[data-search-current=true] {background:#bfdcff;color:#222;outline:1px solid #335f96}\n:root[data-ui-release=\"2\"][data-theme=dark] mark.content-search-hit,\n:root[data-ui-release=\"2\"] .dark mark.content-search-hit {background:#84b7ef;color:#112c46}\n:root[data-ui-release=\"2\"][data-theme=dark] mark.content-search-hit[data-search-current=true],\n:root[data-ui-release=\"2\"] .dark mark.content-search-hit[data-search-current=true] {background:#bfdcff;color:#222;outline-color:#335f96}\n:root[data-ui-release=\"2\"] .pdf-text-layer mark.content-search-hit {background:#398eed80!important;color:transparent!important}\n:root[data-ui-release=\"2\"] .pdf-text-layer mark.content-search-hit[data-search-current=true] {background:#bfdcffb3!important;outline:1px solid #335f96}\n:root[data-ui-release=\"2\"] .v2-material-folder-row svg {color:#8e8e8e}\n:root[data-ui-release=\"2\"] .drive-file-icon[data-tone=folder] {color:#949494}\n:root[data-ui-release=\"2\"] .ai-voice-button,\n:root[data-ui-release=\"2\"] [data-theme=dark] .ai-voice-button {background:var(--button-soft);color:var(--button-ink)}\n:root[data-ui-release=\"2\"] .ai-voice-button:hover,\n:root[data-ui-release=\"2\"] .ai-voice-button[aria-pressed=true],\n:root[data-ui-release=\"2\"] [data-theme=dark] .ai-voice-button:hover,\n:root[data-ui-release=\"2\"] [data-theme=dark] .ai-voice-button[aria-pressed=true] {background:var(--button-hover)}\n:root[data-ui-release=\"2\"] .gallery-search-result mark {background:#bfdcff;color:#222;animation:none}\n:root[data-ui-release=\"2\"] .gallery-steps [data-status=failed] {border-color:#c8c8c8}\n:root[data-ui-release=\"2\"] .gallery-failure {border-color:#c8c8c8;background:#f7f7f7;color:#626262}\n\n:root[data-ui-release=\"2\"] .gallery-search-field:focus-within {border-color:#626262;outline:2px solid #17171720}\n:root[data-ui-release=\"2\"] .gallery-search-result strong {color:#171717}\n:root[data-ui-release=\"2\"] .gallery-local-heading small {color:#686868}\n:root[data-ui-release=\"2\"] .gallery-stat-grid button {color:#171717}\n:root[data-ui-release=\"2\"] .gallery-click-pulse i {border-color:#626262;background:#17171712}\n:root[data-ui-release=\"2\"] .gallery-click-pulse span {background:#171717;color:#fff;box-shadow:0 3px 9px #17171718}\n:root[data-ui-release=\"2\"] .gallery-loading:before {border-color:#e2e2e2;border-top-color:#171717}\n:root[data-ui-release=\"2\"] .gallery button.gallery-primary:hover {background:#333!important;border-color:#333!important}\n" +'</style></head>');
  /* sjtu-product-theme-end */
  documents[path]=html;building.delete(path);return html;
 }
 for(const path of Object.keys(resources))if(path.endsWith(".html"))documentFor(path);
 window.__SJTU_GALLERY_DOCUMENTS__=documents;
 const main=documents["tests/fixtures/product-gallery.html"];
 document.open();document.write(main);document.close();
 if(scrollMount)scrollMount(scrollModules,scrollPlan,scrollStyle);
 /* sjtu-motion-start */
 document.documentElement.dataset.siteRelease='20261217-12';
 document.documentElement.dataset.effectsRelease='20261217-12';
 const effectsBase=new URL('./',location.href);
 for(const link of document.querySelectorAll('.story-shell a[href$="components.html"]')){
  link.href=new URL('components.html',effectsBase).href;
 }
 const effectsStyle=document.createElement('link');
 effectsStyle.rel='stylesheet';effectsStyle.href=new URL('motion.css?v=20261217-12',effectsBase).href;
 effectsStyle.dataset.sjtuEffects='true';document.head.append(effectsStyle);
 for(const filename of ['survey-preview.css','survey-story.css','chapter-motion.css','responsive.css']){
  const sheet=document.createElement('link');sheet.rel='stylesheet';sheet.href=new URL(filename+'?sha='+(window.__SJTU_SITE_ASSET_HASHES__?.[filename]||document.documentElement.dataset.siteRelease),effectsBase).href;document.head.append(sheet);
 }
 for(const filename of ['particles.js','motion.js','survey-data.js','survey-preview.js','survey-story.js','chapter-motion.js']){
  const enhancement=document.createElement('script');
  enhancement.src=new URL(filename+'?sha='+(window.__SJTU_SITE_ASSET_HASHES__?.[filename]||'20261217-12'),effectsBase).href;
  enhancement.async=false;enhancement.dataset.sjtuEffects='true';
  document.body.append(enhancement);
 }
 /* sjtu-motion-end */
 /* sjtu-content-start */
 {
  const contentBase=new URL('./',location.href);
  const contentRelease=document.documentElement.dataset.siteRelease||'content';
  if(!document.querySelector('link[data-sjtu-content="true"]')){
   const sheet=document.createElement('link');sheet.rel='stylesheet';sheet.dataset.sjtuContent='true';
   sheet.href=new URL('explore.css?sha='+(window.__SJTU_SITE_ASSET_HASHES__?.['explore.css']||'20261217-12'),contentBase).href;document.head.append(sheet);
  }
  if(!document.querySelector('script[data-sjtu-content="true"]')){
   const script=document.createElement('script');script.async=false;script.dataset.sjtuContent='true';
   script.src=new URL('explore.js?sha='+(window.__SJTU_SITE_ASSET_HASHES__?.['explore.js']||'20261217-12'),contentBase).href;document.body.append(script);
  }
 }
 /* sjtu-content-end */
 /* sjtu-identity-start */
 {
  document.documentElement.dataset.identityRelease="20261217-12";
  const identityBase=new URL('./',location.href);
  const identityStyle=document.createElement('link');
  identityStyle.rel='stylesheet';identityStyle.href=new URL('identity.css?v=20261217-12',identityBase).href;
  identityStyle.dataset.sjtuIdentity='true';document.head.append(identityStyle);
  const identityScript=document.createElement('script');
  identityScript.src=new URL('identity.js?v=20261217-12',identityBase).href;
  identityScript.async=false;identityScript.dataset.sjtuIdentity='true';document.body.append(identityScript);
 }
 /* sjtu-identity-end */
 /* sjtu-flow-assets */
 {
 const flowBase=new URL('./',location.href);
 const flowStyle=document.createElement('link');flowStyle.rel='stylesheet';flowStyle.href=new URL('flow.css?sha='+(window.__SJTU_SITE_ASSET_HASHES__?.['flow.css']||'20261217-12'),flowBase).href;document.head.append(flowStyle);
 const flowScript=document.createElement('script');flowScript.src=new URL('flow.js?sha='+(window.__SJTU_SITE_ASSET_HASHES__?.['flow.js']||'20261217-12'),flowBase).href;flowScript.async=false;document.body.append(flowScript);
 }
 /* sjtu-flow-assets-end */

})(resources,null,{"capturedAt":"2026-12-15T00:00:00Z","source":"公开合成演示文件","resources":[{"id":"local-duality","name":"示例-学习方法.pdf","course":"公开演示课程","relativePath":"examples/示例-学习方法.pdf","kind":"pdf","mime":"application/pdf","bytes":3278,"sha256":"93571f62b46d3026ed83b3853d603912d75f196a9e8c3cbd5cdf55a0a2fbef8f","modifiedAt":"2026-12-15T00:00:00Z","dataUrl":"data:application/pdf;base64,JVBERi0xLjMKJZOMi54gUmVwb3J0TGFiIEdlbmVyYXRlZCBQREYgZG9jdW1lbnQgKG9wZW5zb3VyY2UpCjEgMCBvYmoKPDwKL0YxIDIgMCBSIC9GMiAzIDAgUgo+PgplbmRvYmoKMiAwIG9iago8PAovQmFzZUZvbnQgL0hlbHZldGljYSAvRW5jb2RpbmcgL1dpbkFuc2lFbmNvZGluZyAvTmFtZSAvRjEgL1N1YnR5cGUgL1R5cGUxIC9UeXBlIC9Gb250Cj4+CmVuZG9iagozIDAgb2JqCjw8Ci9CYXNlRm9udCAvU1RTb25nLUxpZ2h0IC9EZXNjZW5kYW50Rm9udHMgWyA8PAovQmFzZUZvbnQgL1NUU29uZy1MaWdodCAvQ0lEU3lzdGVtSW5mbyA8PAovT3JkZXJpbmcgKEdCMSkgL1JlZ2lzdHJ5IChBZG9iZSkgL1N1cHBsZW1lbnQgMAo+PiAvRFcgMTAwMCAvRm9udERlc2NyaXB0b3IgPDwKL0FzY2VudCA3NTIgL0NhcEhlaWdodCA3MzcgL0Rlc2NlbnQgLTI3MSAvRmxhZ3MgNiAvRm9udEJCb3ggWyAtMjUgLTI1NCAxMDAwIDg4MCBdIC9Gb250TmFtZSAvU1RTb25nU3RkLUxpZ2h0IAogIC9JdGFsaWNBbmdsZSAwIC9MZWFkaW5nIDE0OCAvTWF4V2lkdGggMTAwMCAvTWlzc2luZ1dpZHRoIDUwMCAvU3RlbUggOTEgL1N0ZW1WIDU4IAogIC9UeXBlIC9Gb250RGVzY3JpcHRvciAvWEhlaWdodCA1NTMKPj4gL1N1YnR5cGUgL0NJREZvbnRUeXBlMCAvVHlwZSAvRm9udCAKICAvVyBbIDEgWyAyMDcgMjcwIDM0MiA0NjcgNDYyIDc5NyA3MTAgMjM5IDM3NCBdIDEwIFsgMzc0IDQyMyA2MDUgMjM4IDM3NSAyMzggMzM0IDQ2MiBdIDE4IDI2IDQ2MiAyNyAyOCAyMzggCiAgMjkgMzEgNjA1IDMyIFsgMzQ0IDc0OCA2ODQgNTYwIDY5NSA3MzkgNTYzIDUxMSA3MjkgNzkzIAogIDMxOCAzMTIgNjY2IDUyNiA4OTYgNzU4IDc3MiA1NDQgNzcyIDYyOCAKICA0NjUgNjA3IDc1MyA3MTEgOTcyIDY0NyA2MjAgNjA3IDM3NCAzMzMgCiAgMzc0IDYwNiA1MDAgMjM5IDQxNyA1MDMgNDI3IDUyOSA0MTUgMjY0IAogIDQ0NCA1MTggMjQxIDIzMCA0OTUgMjI4IDc5MyA1MjcgNTI0IF0gODEgWyA1MjQgNTA0IDMzOCAzMzYgMjc3IDUxNyA0NTAgNjUyIDQ2NiA0NTIgCiAgNDA3IDM3MCAyNTggMzcwIDYwNSBdIF0KPj4gXSAvRW5jb2RpbmcgL1VuaUdCLVVDUzItSCAvTmFtZSAvRjIgL1N1YnR5cGUgL1R5cGUwIC9UeXBlIC9Gb250Cj4+CmVuZG9iago0IDAgb2JqCjw8Ci9Db250ZW50cyA5IDAgUiAvTWVkaWFCb3ggWyAwIDAgNTk1LjI3NTYgODQxLjg4OTggXSAvUGFyZW50IDggMCBSIC9SZXNvdXJjZXMgPDwKL0ZvbnQgMSAwIFIgL1Byb2NTZXQgWyAvUERGIC9UZXh0IC9JbWFnZUIgL0ltYWdlQyAvSW1hZ2VJIF0KPj4gL1JvdGF0ZSAwIC9UcmFucyA8PAoKPj4gCiAgL1R5cGUgL1BhZ2UKPj4KZW5kb2JqCjUgMCBvYmoKPDwKL0NvbnRlbnRzIDEwIDAgUiAvTWVkaWFCb3ggWyAwIDAgNTk1LjI3NTYgODQxLjg4OTggXSAvUGFyZW50IDggMCBSIC9SZXNvdXJjZXMgPDwKL0ZvbnQgMSAwIFIgL1Byb2NTZXQgWyAvUERGIC9UZXh0IC9JbWFnZUIgL0ltYWdlQyAvSW1hZ2VJIF0KPj4gL1JvdGF0ZSAwIC9UcmFucyA8PAoKPj4gCiAgL1R5cGUgL1BhZ2UKPj4KZW5kb2JqCjYgMCBvYmoKPDwKL1BhZ2VNb2RlIC9Vc2VOb25lIC9QYWdlcyA4IDAgUiAvVHlwZSAvQ2F0YWxvZwo+PgplbmRvYmoKNyAwIG9iago8PAovQXV0aG9yIChhbm9ueW1vdXMpIC9DcmVhdGlvbkRhdGUgKEQ6MjAyNjEyMTUxMjUwMjUrMDgnMDAnKSAvQ3JlYXRvciAoYW5vbnltb3VzKSAvS2V5d29yZHMgKCkgL01vZERhdGUgKEQ6MjAyNjEyMTUxMjUwMjUrMDgnMDAnKSAvUHJvZHVjZXIgKFJlcG9ydExhYiBQREYgTGlicmFyeSAtIFwob3BlbnNvdXJjZVwpKSAKICAvU3ViamVjdCAodW5zcGVjaWZpZWQpIC9UaXRsZSAodW50aXRsZWQpIC9UcmFwcGVkIC9GYWxzZQo+PgplbmRvYmoKOCAwIG9iago8PAovQ291bnQgMiAvS2lkcyBbIDQgMCBSIDUgMCBSIF0gL1R5cGUgL1BhZ2VzCj4+CmVuZG9iago5IDAgb2JqCjw8Ci9GaWx0ZXIgWyAvQVNDSUk4NURlY29kZSAvRmxhdGVEZWNvZGUgXSAvTGVuZ3RoIDM3OQo+PgpzdHJlYW0KR2FzSk05aFdBaCY7S1pQKCQhRTlkLWYtRW1aXGJdNFw3SzlRZFdcY2Apb1dpI0FwOllyOV9jVi43aTI5K2tiK2ZdXk4yNSNnT0ttXkZzQVFsTkcqZSI9LU1RVEhBRExwTWNVSkZkckZYYTMiOj5AazZMP0xjQHJrJzomTjE8UW5nOCJCV19bRzJpZlJBN1o/cTlOMF4oajBoZD47MkttRllhJkxDVC5OUlZaTzk7czg9KFxUQyItUiolXGgwTCU4R0tjX0x0N2RSY1Y1Vzg9QSFlbio4IV9gZU5Xby5VbTRdY3RBYC1ZLmZpalZIK1U+aTpxLXFbXCVNSzlvUkJpVzA4aW9ATCQzN09cXCNPPCYjQU8sLTBeYWJ0STNePGVBSz41OGJzJE0rTTswazVTUDFoZExCYjRKKTAkZERyXyFJMWI1KD8hKChrT1xNcDZwVlNIT3EpQCNHRFIhMkRCTj85JyRpM1piTSUuI1k2VyEiRiFvJSVHWWx+PmVuZHN0cmVhbQplbmRvYmoKMTAgMCBvYmoKPDwKL0ZpbHRlciBbIC9BU0NJSTg1RGVjb2RlIC9GbGF0ZURlY29kZSBdIC9MZW5ndGggMzQyCj4+CnN0cmVhbQpHYXNKTWI9WSxWJjtLcS1NU1lSOGVARlg8PlJDZ2lgMl9MKCxMam9BVFtcdCcsIjgtWzheYDVbSDxOWCVubjJSS3ElRWhaNiJQSjchWlhdaTQ9KSwpcF5DXjAjMyVZNWAqVWgvYUNoJmA8TXNDN0EmM01GMypkMy5IXXNQLShrM1EzLFVRK0JJNnVtUWVLWUlhSCVoMDBDb1pROCYpbXU4ckE+RTVGQzZgWSc9NygtIzIsOnVkTD9YTTBIbmwuJEtjXTVscCRbTj5EKDxcWl5HUFw/WjdDSCU5cy1hRT1hcj8/XmhoQjFiKkRuZ1FEP21FMkZmPi1NSls/Z0JLRUYiLFAoI0pybC10Xj0wKlhyW0QlbmhOaT9XTHQ9ays6VnE+YSY6J0hxVS1JUmdubF5tVmU/QUVfRiU+aT1mKFtkLj5sMEA8PEA1dD8yWTtHIVZAL1Qkfj5lbmRzdHJlYW0KZW5kb2JqCnhyZWYKMCAxMQowMDAwMDAwMDAwIDY1NTM1IGYgCjAwMDAwMDAwNjEgMDAwMDAgbiAKMDAwMDAwMDEwMiAwMDAwMCBuIAowMDAwMDAwMjA5IDAwMDAwIG4gCjAwMDAwMDExNDIgMDAwMDAgbiAKMDAwMDAwMTM0NSAwMDAwMCBuIAowMDAwMDAxNTQ5IDAwMDAwIG4gCjAwMDAwMDE2MTcgMDAwMDAgbiAKMDAwMDAwMTg3OCAwMDAwMCBuIAowMDAwMDAxOTQzIDAwMDAwIG4gCjAwMDAwMDI0MTIgMDAwMDAgbiAKdHJhaWxlcgo8PAovSUQgCls8ZWJjOWFlODBiN2YyYWYxZmM1YjE0Zjc0ZGMzZjBiMDU+PGViYzlhZTgwYjdmMmFmMWZjNWIxNGY3NGRjM2YwYjA1Pl0KJSBSZXBvcnRMYWIgZ2VuZXJhdGVkIFBERiBkb2N1bWVudCAtLSBkaWdlc3QgKG9wZW5zb3VyY2UpCgovSW5mbyA3IDAgUgovUm9vdCA2IDAgUgovU2l6ZSAxMQo+PgpzdGFydHhyZWYKMjg0NQolJUVPRgo=","text":"公开演示资料：学习方法、对偶、问题建模、教学大纲、课程知识整理。","pageCount":2,"searchPages":[{"page":1,"text":"学习方法示例：对偶与问题建模\n这是一份公开网页演示文件，不含真实课程资料。\n关键词：对偶、线性规划、复习。\n从问题、约束与目标开始，再用例题检验理解。"},{"page":2,"text":"复习示例：由例题到笔记\n关键词：对偶、搜索、知识整理。\n第一步：读清定义与条件。\n第二步：自己重做一道练习。\n第三步：把结论和疑问记下来。"}]},{"id":"local-modeling-syllabus","name":"示例-学习计划.docx","course":"公开演示课程","relativePath":"examples/示例-学习计划.docx","kind":"office","mime":"application/vnd.openxmlformats-officedocument.wordprocessingml.document","bytes":36922,"sha256":"e853a071356cdde2ebeef2cd2039d28ea5194a41f8df4d476e695ac9b9a9324c","modifiedAt":"2026-12-15T00:00:00Z","dataUrl":"data:application/vnd.openxmlformats-officedocument.wordprocessingml.document;base64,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","text":"公开演示资料：学习方法、对偶、问题建模、教学大纲、课程知识整理。"},{"id":"local-macro-slides","name":"示例-学习主题.pptx","course":"公开演示课程","relativePath":"examples/示例-学习主题.pptx","kind":"office","mime":"application/vnd.openxmlformats-officedocument.presentationml.presentation","bytes":30213,"sha256":"eb6fb5e25e251bf6afc28d4ef99f3b3ddeaa5f0625717cfe5e6561a0ceee8edf","modifiedAt":"2026-12-15T00:00:00Z","dataUrl":"data:application/vnd.openxmlformats-officedocument.presentationml.presentation;base64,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","text":"公开演示资料：学习方法、对偶、问题建模、教学大纲、课程知识整理。","pageCount":3},{"id":"local-db-schema","name":"示例-学习结构.png","course":"公开演示课程","relativePath":"examples/示例-学习结构.png","kind":"image","mime":"image/png","bytes":4507,"sha256":"b87ce08943366d3f332239318581a12b76a582169c850f2a7f517b32bbd1f5cb","modifiedAt":"2026-12-15T00:00:00Z","dataUrl":"data:image/png;base64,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2tKcrAsc0IhNWH1XY33P/AK6u7tXrlx54MCB5tPq/JeksfuMf9xgEKZGW67G/yt3oGvvjTfe2LJly6xZs0opfX198+fPP3ny5Ouvv/7000/Pnj27lDJ79uytW7e++uqr/3io66677tixY6WUn3/++c8//yyl3HnnnQ888MA5d76YfaBeFi5c+M0335RSDh06dP311ze3nzhx4o8//li/fv2uXbsmcNjmZEUHNGLU1JNPPvniiy+O3TKxS1KDQeDSJKBr77vvvlu4cGHz6eDg4IwZM44cOTJ244033vj999//46GGhoZuvfXWUsqWLVtWrVr12GOPffnll4sXLz7nzhezD9TLsmXL9uzZU0oZGhrq7e1tbt+zZ8+yZcuuvvrqH3744eTJk+lhm5MVHdCIUVON1X7gwIHmloldkhoMApcmAV17p0+f/sd9qqrq6Og4319HR0fXrFmzYsWKhx566IUXXiilrFu3bt++fYsXL966devg4GBzn4avvvrqnPtA3fX29u7bt6+Usn///qVLlza379y584MPPli+fPmPP/74+eefn/O142dk/GRFBzRi1NfmzZvPugk91gUuSa411MV/W30CTNZVV1116NChm266qZRSVdWjjz66Y8eOBQsWHDx4sKenp7HPwYMHr7322lJKR0fH6dOnOzs7T5061dnZ2fjrzJkzP/zww1LKa6+99t577917770jIyM9PT333HNPf39/b2/vE0880dyn4Zdffhm/z1S/c/i3zZkzp6Ojo/E/Kl1++eWNjadPnx4ZGdm9e3cpZc+ePbt27br99tvHv/asGSnjJuuRRx65+AMaMWrtlltu6ezs3L9/f+Pp+S5J47nWUBfuQNfe/fffv3379tHR0VLKRx999Ndff5VSHn744Wefffb3338vpfz222/PPffcpk2bSimLFi3au3dvKWVoaGjRokVnHWrp0qVff/11R0fHgw8+2GiIX3/9dd68eeP/oxezD9RRX1/ftm3bxt5+Hh4evuGGGxqPlyxZMjQ0lB6zMVnRAY0Ydbd58+aXXnqp8fh8l6R/ZBC4ZLkDXXurVq0aGRnp7++/4oor5s6du3379lJKb2/vsWPH1q5dO3PmzNHR0Q0bNtx2222llOeff/7xxx/fsWNHKeXll18+61DXXHPN4cOH58yZMzg4uGHDhlmzZnV2dr7yyivl739Wa+x28803P/XUU+P3YcKaN2ZouTvuuGPbtm2NX0I37Ny5s/kL5ssuu2zu3LlHjhzp7u4+64XjZ6T5p8ZknTlz5gIHHB0dXblyZWNjT09P41+rjVjEHF1SlixZMmPGjMY9nfNdksZzraEuOqqqavU5TKnmJ+zw8HBrzwTa4Hpvjmg5cwSTp45SfsIBAAABP+GA1qvdN/42uOdH+zFHwJRxBxoAAAICGgAAAgIaAAACAhoAAAICGgAAAgIaAAACAhoAAAICGgAAAgIaAAACAhoAAAICGgAAAgIaAAACAhoAAAICGgAAAgIaAAACAhoAAAICGgAAAgIaAAACAhoAAAICGgAAAgIaAAACAhoAAAICGgAAAgIaAAACAhoAAAICGgAAAgIaAAACAhoAAAICGgAAAgIaAAACAhoAAAICGgAAAgIaAAACAhoAAAICGgAAAgIaAAACAhoAAAICGgAAAgIaAAACAhoAAAICGgAAAgIaAAACAhoAAAICGgAAAgIaAAACAhoAAAICGgAAAgIaAAACAhoAAAICGgAAAgIaAAACAhoAAALTLqCHh4cbD3p6elp7JkxzzRXYXJM1Yo64RJgjmLxaz1GrTLuAHstnFq3STmuvnd4L9dJOa6+d3gv1Yu1NzHQM6LFfsKwbpt7YVVffr/vmiNYyRzB57TFHLdFRVVWrz6E1fFTRcm3waWWOaDlzBJPXBnM0xabjHegGa4XWao8V2B7vgvpqjxXYHu+C+rICJ2D63oFu8tWfKdaWH1XmiClmjmDy2nKOpoaABgCAwPT9CQcAAEyAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAICAgAYAgICABgCAgIAGAIDA/wDmUipwORGmtwAAAABJRU5ErkJggg=="},{"id":"local-study-workbook","name":"示例-学习进度.xlsx","course":"公开演示课程","relativePath":"examples/示例-学习进度.xlsx","kind":"spreadsheet","mime":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet","bytes":5052,"sha256":"cc6c3d9a4adb413a2693e14043f0a68e2b6e291067fbf995bddea6a0386a2b01","modifiedAt":"2026-12-15T00:00:00Z","dataUrl":"data:application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;base64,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","text":"公开演示资料：学习方法、对偶、问题建模、教学大纲、课程知识整理。","sheets":[{"name":"学习计划","rows":[["任务","计划分钟","完成分钟"],["阅读资料",30,25],["练习",40,40],["整理笔记",20,20]]}]},{"id":"local-db-recovery-md","name":"示例-阅读笔记.md","course":"公开演示课程","relativePath":"examples/示例-阅读笔记.md","kind":"text","mime":"text/markdown;charset=utf-8","bytes":308,"sha256":"de2baae7ab35ccdc6192eca0d61609064b274646e82eefb360ab2db947700e1d","modifiedAt":"2026-12-15T00:00:00Z","dataUrl":"data:text/markdown;charset=utf-8;base64,IyDlhazlvIDmvJTnpLrpmIXor7vnrJTorrAKCuatpOaWh+S7tuS7heeUqOS6jue9keermeS9k+mqjO+8jOS4jeWQq+S4quS6uui1hOaWmeOAggoKIyMg5a2m5Lmg5Li76aKYCgrpl67popjlu7rmqKHjgIHlr7nlgbbkuI7lpI3kuaDorqHliJLjgIIKCiMjIOajgOe0ouS4juaVtOeQhgoK5pCc57Si5YWz6ZSu6K+N77yM5a6a5L2N55+l6K+G5YaF5a6577yM5pW055CG5a2m5Lmg56yU6K6w44CCCgojIyDmjqXnnYDlgZrku4DkuYgKCuWbnuivu+WumuS5ie+8jOWujOaIkOS+i+mimO+8jOWGjeaguOWvueiHquW3seeahOino+mimOaAnei3r+OAggo=","text":"# 公开演示阅读笔记\n\n此文件仅用于网站体验，不含个人资料。\n\n## 学习主题\n\n问题建模、对偶与复习计划。\n\n## 检索与整理\n\n搜索关键词，定位知识内容，整理学习笔记。\n\n## 接着做什么\n\n回读定义，完成例题，再核对自己的解题思路。\n"}],"errors":[]},((function(modules,plan,style){return (function mountScrollShowcase(moduleFactory, playbackFactory, styleFactory, landingFactory = null) {
  document.title = "上海交通大学学习助手 · 向下探索功能";
  const root = document.getElementById("root");
  if (!root) return;
  const style = document.createElement("style");
  const landing = landingFactory?.();
  let currentPage = landing ? "welcome" : null;
  style.textContent = styleFactory() + (landing?.style || "");
  document.head.append(style);
  const shell = document.createElement("main");
  shell.className = "story-shell";
  shell.innerHTML = '<header class="story-header"><a class="story-brand" href="#overview">SJTU<span>学习助手</span></a><div class="story-pagination"><button class="story-page-prev" aria-label="上一个功能">↑</button><span class="story-position" aria-live="polite"></span><button class="story-page-next" aria-label="下一个功能">↓</button></div><details class="story-menu"><summary>功能目录</summary><nav class="story-nav" aria-label="功能模块"></nav></details></header><div class="story-pages"><p role="status" style="padding:50px">正在准备本机功能演示…</p></div><footer id="story-end" class="story-footer"><p>从一项学习任务开始。</p><a class="story-end-action" href="#overview">重新体验</a><small>AI 与写操作为演示仿真</small></footer>';
  if (landing) {
    const welcome = document.createElement("section");
    welcome.id = "welcome"; welcome.className = "story-landing"; welcome.setAttribute("aria-labelledby", "welcome-title"); welcome.innerHTML = landing.welcomeHtml;
    shell.querySelector(".story-pages").before(welcome);
    const footer = shell.querySelector(".story-footer"); footer.classList.add("story-download"); footer.setAttribute("aria-labelledby", "download-title"); footer.innerHTML = landing.closingHtml;
    shell.querySelector(".story-brand").href = "#welcome";
  }
  document.body.prepend(shell);
  const live = document.createElement("div");
  live.className = "story-live";
  live.hidden = true;
  live.inert = true;
  live.append(root);
  document.body.append(live);
  let modules = [], active = null, sequence = 0, timer = 0, readyTimer = 0, observer, resizer, closed = false, frameDocument = null, manualCleanup = () => {}, scrollFrame = 0, navigationTarget = null;
/* sjtu-natural-flow-v1 */
  let navigationStartedAt = 0, navigationTimer = 0;
  let viewportWidth = innerWidth, viewportHeight = innerHeight;
  const states = new Map();
  const menu = shell.querySelector(".story-menu");
  function closeMenu(returnFocus = false) {
    if (!menu.open) return;
    menu.open = false;
    if (returnFocus) menu.querySelector("summary").focus({preventScroll:true});
  }
  function dismissMenu(event) {
    if (!menu.contains(event.target)) closeMenu();
  }
  const api = () => window.__SJTU_GALLERY__;
  const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function setStatus(module, value, text) {
    const state = states.get(module.id);
    state.status = value;
    state.slot.dataset.state = value;
    state.statusNode.textContent = text;
    state.errorNode.hidden = value !== "failed";
    state.errorText.textContent = value === "failed" ? text : "";
  }
  function updateRecords(module, records) {
    const state = states.get(module.id);
    state.records = records;
  }
  function align() {
    if (!active || closed) return;
    const box = states.get(active.id).slot.getBoundingClientRect();
    if (box.width <= 0 || box.height <= 0) return;
    live.style.left = box.left + window.scrollX + "px";
    live.style.top = box.top + window.scrollY + "px";
    live.style.width = box.width + "px";
    live.style.height = box.height + "px";
    const scale = box.width / 1280;
    root.style.setProperty('--story-preview-height', box.height / scale + 'px');
    root.style.transform = `scale(${scale})`;
  }

  function halt(reason = "已暂停 · 可继续操作当前页面", retain = true) {
    const keepLoading = retain && active && states.get(active.id).status === "loading" && !closed;
    if (keepLoading) states.get(active.id).manualRequested = true;
    else {sequence++; clearTimeout(readyTimer);}
    if(active?.id==="assistant")window.__SJTU_SURVEY_STORY__?.pause();
    api()?.pause();
    if (!retain || document.hidden) {
      const pauseMedia = doc => {for (const media of doc.querySelectorAll("video,audio")) media.pause(); for (const child of doc.querySelectorAll("iframe")) try {if (child.contentDocument) pauseMedia(child.contentDocument);} catch { /* 来源错误由预览反馈。 */ }};
      const doc = root.querySelector("iframe.gallery-frame")?.contentDocument;
      if (doc) pauseMedia(doc);
    }
    if (active) {
      const state = states.get(active.id);
      const snapshot = api()?.snapshot();
      if (snapshot?.id === state.scene) updateRecords(active, snapshot.steps || []);
      if (keepLoading) state.statusNode.textContent = "正在打开页面 · 就绪后交给你操作";
      else if (state.status !== "complete" && state.status !== "failed") setStatus(active, "paused", reason);
      if (!retain) {
        state.page.classList.remove("is-current");
        state.waitText.textContent = state.status === "complete" ? "本模块已演示完成。" : "进入后开始演示";
        active = null;
        live.hidden = true;
        live.inert = true;
        manualCleanup();
        manualCleanup = () => {};
      }
    }
  }
  function listenManual(doc) {
    manualCleanup();
    const listeners = [];
    function visit(current) {
      const takeOver = event => {
        if (!event.isTrusted || live.dataset.manual !== "true" || !active) return;
        states.get(active.id).manualRequested = true;
        if (states.get(active.id).status === "playing") halt("已交给你操作 · 自动点击已停止");
      };
      current.addEventListener("pointerdown", takeOver, true);
      current.addEventListener("keydown", takeOver, true);
      listeners.push(() => {current.removeEventListener("pointerdown", takeOver, true); current.removeEventListener("keydown", takeOver, true);});
      for (const child of current.querySelectorAll("iframe")) try { if (child.contentDocument) visit(child.contentDocument); } catch { /* 原组件显示来源失败。 */ }
    }
    visit(doc);
    manualCleanup = () => listeners.forEach(remove => remove());
  }

  /* sjtu-task-api-start */

  const taskPlans = {
    settings: ['system-settings-ai', [[0, 11], [12, 24], [25, 34]]],
    calendar: ['product-calendar-connect', [[0, 9], [10, 16], [17, 20]]],
    materials: ['product-materials', [[0, 4], [5, 10], [11, 13]]],
    knowledge: ['product-knowledge', [[0, 3], [4, 8], [9, 11]]],
    assignments: ['system-assignment-file', [[0, 2], [3, 5], [6, 8]]],
    messages: ['system-mail-send', [[0, 4], [5, 7], [8, 11]]],
    cloud: ['workflow-cloud-share', [[0, 5], [6, 12], [15, 17]]],
    media: ['workflow-media-results', [[0, 6], [7, 15], [16, 19]]],
    web: ['system-ai-community-sidebar', [[0, 8], [9, 14], [15, 29]]],
    mcp: ['system-ai-mcp', [[0, 8], [9, 15], [16, 17]]]
  };
  const taskPlan = (id, scene = states.get(id)?.scene) => id === 'assistant' ? scene === 'system-ai-artworks' ? ['system-ai-artworks', [[0, 25], [26, 49], [50, 53]]] : null : taskPlans[id];
  const taskBooks = new Map();
  let taskRevision = 0, runningTask = null;
  function taskVisibility() {
    if (!document.hidden) return;
    for (const book of taskBooks.values()) {
      book.manualSerial = book.observedSerial = 0; book.seen.clear(); book.actions.clear(); book.fingerprints.clear();
    }
  }
  function taskDispose() {
    document.removeEventListener('visibilitychange', taskVisibility);
    for (const book of taskBooks.values()) book.cleanup?.();
  }
  document.addEventListener('visibilitychange', taskVisibility);
  const taskScene = id => id === 'overview' ? 'product-overview' : id === 'assistant' ? states.get(id)?.scene || 'survey-story' : taskPlan(id)?.[0];
  const taskIsSurvey = id => id === 'assistant' && taskScene(id) === 'survey-story';
  function taskBook(id) {
    const scene = taskScene(id);
    let book = taskBooks.get(id);
    if (!book || book.scene !== scene) {
      book?.cleanup?.();
      book = { scene, attempted: new Set(), seen: new Set(), actions: new Map(), manualSerial: 0, observedSerial: 0, fingerprints: new Map(), watch: null, cleanup: null, tasks: Array.from({ length: 3 }, (_, index) => ({ index, ok: false, verified: false, message: '', revision: 0 })) };
      taskBooks.set(id, book);
    }
    return book;
  }
  function taskPublish(id, index, result) {
    const row = taskBook(id).tasks[index];
    Object.assign(row, { invalidated: false }, result, { revision: ++taskRevision });
    window.dispatchEvent(new CustomEvent('sjtu:taskchange', { detail: { module: id, index, ...row } }));
    return { ...row, scene: taskScene(id) };
  }
  function taskSnapshot(id) {
    const book = taskBook(id);
    taskObserve(id);
    return { scene: book.scene, tasks: book.tasks.map(row => ({ ...row })) };
  }
  function taskReset(id) {
    if (!taskBooks.has(id)) return;
    const book = taskBook(id); book.attempted.clear(); book.seen.clear(); book.actions.clear(); book.fingerprints.clear();
    book.manualSerial = book.observedSerial = 0; book.eventTitle = ''; book.cleanup?.(); book.cleanup = null; book.watch = null;
    book.tasks.forEach(row => taskPublish(id, row.index, { invalidated: true, ok: false, verified: false, message: '' }));
  }
  const taskVisible = node => Boolean(node && !node.closest('[hidden],[inert],[aria-hidden="true"]') && node.getBoundingClientRect().width > 0 && node.getBoundingClientRect().height > 0);
  const taskNode = (doc, selector) => [...doc.querySelectorAll(selector)].find(taskVisible);
  const taskText = (doc, selector, text) => [...doc.querySelectorAll(selector)].some(node => taskVisible(node) && node.textContent.includes(text));
  function taskFrameReady(frame, snapshot, scene) {
    const doc = frame?.contentDocument;
    if (!doc || doc.readyState !== 'complete' || !snapshot?.ready || snapshot.id !== scene) return false;
    const app = doc.getElementById('root');
    if (!app?.childElementCount) {
      const errors = doc.defaultView?.__SJTU_GALLERY_ERRORS__ || [];
      if (errors.length) throw new Error('应用预览加载失败：' + errors.slice(-3).join('；'));
      return false;
    }
    return true;
  }
  function taskCurrent(id) {
    if (closed || document.hidden || active?.id !== id || states.get(id)?.scene !== taskScene(id)) return null;
    if (taskIsSurvey(id)) return states.get(id).slot;
    try {
      const frame = root.querySelector('iframe.gallery-frame');
      return frameDocument === frame?.contentDocument && taskFrameReady(frame, api()?.snapshot(), taskScene(id)) ? frameDocument : null;
    } catch { return null; }
  }
  function taskFacts(id, doc, book) {
    const remember = (key, value) => { if (value) book.seen.add(key); };
    if (id === 'assistant' && book.scene === 'system-ai-artworks') {
      const card = taskNode(doc, '.ai-file-change[aria-label="文件修改提议：课程复习计划.docx"]');
      const frame = taskNode(doc, '[role="dialog"] iframe');
      let body = '';
      try { body = frame?.contentDocument?.body?.textContent || ''; } catch { /* 只核验可读取的实际正文。 */ }
      remember('artwork-preview-body', card && body.includes('AI 仿真作品 · 隔离演示工作区'));
      remember('artwork-open-body', card?.classList.contains('is-applied') && body.includes('AI 仿真作品 · 隔离演示工作区') && body.includes('三个阶段'));
      remember('artwork-download', card?.querySelector('[role="status"]')?.textContent.includes('已另存为 课程复习计划.docx') || taskText(doc, '[role="dialog"][aria-label="文件操作反馈"]', '已发起下载'));
    }
    if (id === 'settings') {
      remember('model-check', taskText(doc, '.school-model-connection [role="status"]', '未匹配到已批准申请'));
      remember('speech-result', taskNode(doc, 'textarea[aria-label="语音识别结果，可选择复制"]')?.value.includes('【仿真转写结果】'));
      remember('theme-dark', doc.documentElement?.dataset.theme === 'dark' && taskNode(doc, 'input[name="theme-mode"][value="dark"]:checked'));
      remember('theme-light', book.seen.has('theme-dark') && doc.documentElement?.dataset.theme === 'light' && taskNode(doc, 'input[name="theme-mode"][value="light"]:checked'));
    }
    if (id === 'assignments') remember('file-picker', taskText(doc, '[role="dialog"]', '取消选择文件'));
    if (id === 'messages') remember('mail-review', taskNode(doc, '.mail-compose-review'));
    if (id === 'messages') remember('mail-sent', taskText(doc, '.mail-compose-result', '未发送真实邮件'));
    if (id === 'cloud') {
      remember('share-target', taskNode(doc, '.drive-share-target')?.textContent.trim());
      remember('share-created', taskText(doc, '[role="dialog"]', '分享已创建并核验') && taskNode(doc, '.drive-share-body input[readonly][value^="https://example.invalid/share/"]'));
    }
    if (id === 'knowledge') {
      const submitted = book.knowledgeSearch, browser = taskNode(doc, '.compiled-knowledge');
      if (submitted && book.actions.get(0) === submitted.serial) {
        if (browser?.getAttribute('aria-busy') === 'true') submitted.loading = true;
        const matching = [...doc.querySelectorAll('.v2-knowledge-file-row mark.content-search-hit')].some(mark => taskVisible(mark) && mark.textContent.trim().toLocaleLowerCase() === submitted.query.toLocaleLowerCase());
        remember('knowledge-query-result', submitted.loading && browser?.getAttribute('aria-busy') === 'false' && !browser.querySelector('[role="alert"]') && taskNode(doc, 'input[placeholder="课程名、知识点或公式关键词"]')?.value.trim() === submitted.query && taskText(doc, '.v2-file-path', '搜索结果') && matching);
      }
    }
    if (id === 'media') {
      remember('lecture', taskText(doc, 'h1,h2,h3,h4,p', '从问题到模型'));
      remember('slides', taskNode(doc, 'img[alt="录像课件第 1 页"]')?.complete);
      const canvas = taskNode(doc, '.pdf-rendered-page canvas');
      remember('media-pdf', canvas && canvas.width > 0 && canvas.height > 0);
    }
    if (id === 'web') remember('original-web', taskNode(doc, '#ai-side-tab-browser[aria-selected="true"]') && taskNode(doc, 'input[aria-label="当前网页地址"]')?.value.includes('shuiyuan'));
    if (id === 'mcp') remember('mcp-config', taskText(doc, '[role="dialog"]', '本机只读资料 服务配置'));
  }
  function taskManualEvidence(id, index, doc, book) {
    const node = selector => taskNode(doc, selector), text = (selector, value) => taskText(doc, selector, value);
    const match = node('.content-search-count')?.textContent.match(/(\d+)\s*\/\s*(\d+)/);
    const search = node('input[aria-label="搜索文档正文"],input[aria-label="搜索文档"]');
    const highlighted = search?.value.trim() && match && Number(match[2]) > 0 && node('mark[data-search-current="true"]');
    let proof = false, fingerprint = '';
    if (id === 'overview') proof = book.seen.has('overview-' + index) && overviewEvidence(index);
    if (id === 'settings') proof = index === 0 ? book.seen.has('model-check') : index === 1 ? book.seen.has('speech-result') : book.seen.has('theme-dark') && book.seen.has('theme-light') && text('.configuration-grid', 'AI 模型');
    if (id === 'calendar') {
      const connected = text('button[aria-label="配置 Mac 日历连接"]', '双向连接');
      const local = node('[data-schedule-source="local-sync"]');
      const manual = node('[data-schedule-source="manual"]');
      const title = book.eventTitle;
      const savedDetails = title && [...doc.querySelectorAll('[role="dialog"]')].some(item => taskVisible(item) && !item.matches('.v2-event-form') && !item.querySelector('.v2-event-form') && item.textContent.includes(title));
      proof = index === 0 ? connected && (text('[aria-label="演示连接结果"]', '新增') || local) : index === 1 ? title && (savedDetails || manual?.textContent.includes(title)) : connected && local && manual && text('[aria-label="日程同步结果"]', '手动添加');
      fingerprint = [connected, local?.textContent, manual?.textContent, title].join('|');
    }
    if (id === 'materials') proof = index === 0 ? text('.v2-material-row', '文本表示') : index === 1 ? highlighted && node('.pdf-rendered-page canvas') : highlighted && Number(match[1]) >= 2 && book.seen.has('next-match');
    if (id === 'knowledge') proof = index === 0 ? book.seen.has('knowledge-query-result') && node('input[placeholder="课程名、知识点或公式关键词"]')?.value.trim() === book.knowledgeSearch?.query : index === 1 ? highlighted : highlighted && Number(match[1]) >= 2 && book.seen.has('next-match');
    if (id === 'materials' || id === 'knowledge') fingerprint = [search?.value, match?.[0], node('.v2-material-row,.v2-knowledge-file-row')?.textContent].join('|');
    if (id === 'assignments') proof = index === 0 ? book.seen.has('file-picker') && book.seen.has('cancel-picker') && !text('[role="dialog"]', '取消选择文件') : index === 1 ? text('button', '准备提交本地文件') && book.seen.has('choose-file') : text('.submission-success[role="status"]', '演示提交已验证（隔离状态）');
    if (id === 'messages') {
      const recipient = node('.mail-compose-dialog label input')?.value.trim(), subject = node('.mail-compose-dialog input[maxlength="200"]')?.value.trim(), body = node('.mail-compose-dialog textarea')?.value.trim();
      const draft = recipient && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(recipient) && subject && body;
      proof = index === 0 ? draft : index === 1 ? draft && book.seen.has('mail-review') && book.seen.has('return-draft') && !node('.mail-compose-review') : book.seen.has('mail-sent');
      fingerprint = [recipient, subject, body, node('.mail-compose-result')?.textContent].join('|');
    }
    if (id === 'cloud') proof = index === 0 ? book.seen.has('share-target') : index === 1 ? book.seen.has('share-created') : text('.drive-share-row', '仿真分享');
    if (id === 'media') {
      const video = node('video');
      proof = index === 0 ? video?.readyState >= 1 && node('.video-transcript-segment[aria-current="true"]') && book.seen.has('subtitle-seek') : index === 1 ? book.seen.has('lecture') && book.seen.has('slides') && book.seen.has('media-pdf') : video?.readyState >= 2 && !video.paused && book.seen.has('subtitle-return') && node('.video-transcript-segment:first-child[aria-current="true"]');
    }
    if (id === 'web') proof = index === 0 ? node('#ai-side-tab-community[aria-selected="true"]') && text('aside[aria-label="AI 辅助侧栏"]', '社区阅读') : index === 1 ? node('input[aria-label="搜索水源话题"]')?.value.trim() && book.seen.has('more-replies') && text('.shuiyuan-panel', '独立完成') : book.seen.has('original-web') && book.seen.has('topic-list') && node('.shuiyuan-title') && node('#ai-side-tab-community[aria-selected="true"]');
    if (id === 'mcp') proof = index === 0 ? text('.extension-rows', '本机只读资料') && text('.extension-library', 'DuckDuckGo') : index === 1 ? text('[aria-label="MCP 搜索结果"]', 'AI/MCP 仿真搜索结果') && node('input[aria-label="MCP 测试搜索词"]')?.value.trim() : book.seen.has('mcp-config') && !node('.extension-modal[role="dialog"]') && text('.extension-rows', '本机只读资料');
    if (taskIsSurvey(id)) {
      const state = window.__SJTU_SURVEY_STORY__?.snapshot(), host = node('.ss-survey-host');
      proof = index === 0 ? doc.querySelectorAll('.ss-info[aria-label="问卷内容提要"] .ss-question-outline > li').length === 22 : index === 1 ? state?.sourceTime >= 277 && state.toolCount === 7 && node('.ss-result') && !state.error : state?.panelOpen && state.surveyReady && !state.error && window.__SJTU_SURVEY_PREVIEW__?.snapshot(host)?.questionCount === 22 && host?.querySelectorAll('.sjtu-survey-question').length === 22;
      fingerprint = [state?.phase, state?.panelOpen, state?.surveyReady].join('|');
    }
    if (id === 'assistant' && book.scene === 'system-ai-artworks') {
      const card = node('.ai-file-change[aria-label="文件修改提议：课程复习计划.docx"]');
      const closedPreview = !node('button[aria-label="关闭文件预览"]');
      const valid = card && !card.querySelector('[role="alert"]') && card.querySelector('small')?.textContent.includes('DOCX');
      proof = valid && (index === 0 ? card.classList.contains('is-pending') && closedPreview && book.seen.has('artwork-preview-body') : index === 1 ? card.classList.contains('is-applied') && closedPreview && book.seen.has('artwork-open-body') : book.seen.has('artwork-download') && card.querySelector('[role="status"]')?.textContent.includes('已另存为 课程复习计划.docx') && !node('[role="dialog"][aria-label="文件操作反馈"]'));
      fingerprint = [card?.className, card?.querySelector('[role="status"]')?.textContent].join('|');
    }
    return { verified: Boolean(proof), fingerprint: fingerprint || 'completed', message: id === 'assistant' && book.scene === 'system-ai-artworks' && index === 2 ? '已发起课程复习计划.docx 下载。' : '已根据当前预览中的实际结果核验完成。' };
  }
  function taskWatch(id, target = taskCurrent(id)) {
    const book = taskBook(id);
    if (!target || book.watch === target) return;
    book.cleanup?.(); book.watch = target;
    const handler = event => {
      if (!event.isTrusted || runningTask || taskCurrent(id) !== target) return;
      const element = event.target?.closest ? event.target : event.target?.parentElement;
      if (!element) return;
      book.manualSerial++;
      const label = element.closest('button,summary')?.textContent || '';
      if (event.type === 'click' && element.closest('button[aria-label="下一个匹配"]')) book.seen.add('next-match');
      if (label.includes('取消选择文件')) book.seen.add('cancel-picker');
      if (element.closest('[role="dialog"]') && /\.(pdf|docx?|xlsx?)\b/i.test(label)) book.seen.add('choose-file');
      if (label.includes('返回修改')) book.seen.add('return-draft');
      if (label.includes('读取更多回复')) book.seen.add('more-replies');
      if (label.includes('返回话题列表')) book.seen.add('topic-list');
      if (element.closest('.video-transcript-segment')) book.seen.add('subtitle-seek');
      if (element.closest('.video-transcript-segment:first-child')) book.seen.add('subtitle-return');
      if (id === 'overview') {
        if (element.closest('.v2-summary')) book.seen.add('overview-0');
        if (element.closest('.v2-agenda-scroll')) book.seen.add('overview-2');
        if (element.closest('.v2-section')?.querySelector('h2')?.textContent === '最近截止') book.seen.add('overview-1');
      }
      if (id === 'calendar') book.eventTitle = target.querySelector('.v2-event-form label:first-child input')?.value.trim() || book.eventTitle;
      const inputChanged = event.type === 'input' || event.type === 'change';
      const action = (index, matches) => { if (matches && ['click', 'input', 'change'].includes(event.type)) book.actions.set(index, book.manualSerial); };
      action(2, element.closest('button[aria-label="下一个匹配"]'));
      if (id === 'calendar') { action(0, label.includes('连接 Mac 日历')); action(1, element.closest('.v2-event-form')); action(2, label.includes('查看日程时段') || element.closest('[aria-label="日历视图"]')); }
      if (id === 'materials') { action(0, /秋季学期|文本分析与大模型|课件/.test(label) || element.closest('.v2-material-row')); action(1, element.closest('.v2-material-row') || inputChanged && element.closest('input[aria-label="搜索文档正文"]')); }
      if (id === 'knowledge') {
        const submitted = event.type === 'submit' && element.matches('form[aria-label="知识点搜索"]') || event.type === 'click' && element.closest('button[aria-label="搜索正文"]');
        if (submitted) {
          const query = target.querySelector('input[placeholder="课程名、知识点或公式关键词"]')?.value.trim();
          book.seen.delete('knowledge-query-result');
          book.actions.delete(0);
          book.knowledgeSearch = query ? { query, serial: book.manualSerial, loading: false } : null;
          if (query) book.actions.set(0, book.manualSerial);
        }
        action(1, element.closest('.v2-knowledge-file-row') || inputChanged && element.closest('input[aria-label="搜索文档"]'));
      }
      if (id === 'settings') { action(0, element.closest('.config-dialog,.school-model-connection')); action(1, element.closest('.speech-config-dialog')); action(2, element.closest('.theme-option')); }
      if (id === 'assignments') { action(0, /选择本地文件|取消选择文件/.test(label)); action(1, element.closest('[role="dialog"]')); action(2, /确认提交|准备提交/.test(label)); }
      if (id === 'messages') { action(0, element.closest('.mail-compose-dialog input,.mail-compose-dialog textarea')); action(1, /确认邮件|返回修改/.test(label)); action(2, /确认发送/.test(label)); }
      if (id === 'cloud') { action(0, element.closest('.drive-share-target') || /分享/.test(label)); action(1, element.closest('.drive-share-body')); action(2, label.includes('管理分享')); }
      if (id === 'media') { action(0, element.closest('.video-transcript-segment')); action(1, /讲义|课件|文件预览/.test(label)); action(2, element.closest('.video-transcript-segment:first-child')); }
      if (id === 'web') { action(0, element.closest('#ai-side-tab-community')); action(1, element.closest('.shuiyuan-panel')); action(2, /原始主题|返回话题列表|最新话题/.test(label)); }
      if (id === 'mcp') { action(0, /导入配置/.test(label)); action(1, element.closest('input[aria-label="MCP 测试搜索词"]') || /测试搜索|重新连接/.test(label)); action(2, element.closest('button[aria-label="关闭配置窗口"]')); }
      if (taskIsSurvey(id)) {
        const suggestion = element.closest('.ss-suggestion');
        const suggestionIndex = suggestion ? [...target.querySelectorAll('.ss-suggestion')].indexOf(suggestion) : -1;
        action(0, suggestionIndex === 0 || element.closest('.ss-input-filename,.ss-attachment-message'));
        action(1, suggestionIndex === 1 || element.closest('.ss-control-primary,.ss-controls .ss-control-button:not(.ss-fullscreen)'));
        action(2, suggestionIndex === 2 || element.closest('.ss-fill-link,.sjtu-survey-form'));
      }
      if (id === 'assistant' && book.scene === 'system-ai-artworks') {
        const card = element.closest('.ai-file-change[aria-label="文件修改提议：课程复习计划.docx"]');
        const preview = element.closest('button[aria-label="关闭文件预览"]');
        action(0, card?.classList.contains('is-pending') && /预览文件/.test(label) || preview && !book.seen.has('artwork-open-body'));
        action(1, card && /确认写入|打开文件/.test(label) || card?.classList.contains('is-applied') && /预览文件/.test(label) || preview && book.seen.has('artwork-open-body'));
        action(2, card && /另存为/.test(label));
      }
      if (id === 'overview') for (let index = 0; index < 3; index++) action(index, book.seen.has('overview-' + index));
      taskFacts(id, target, book);
    };
    const events = ['pointerdown', 'click', 'input', 'change', 'wheel', 'keydown', 'submit'];
    events.forEach(type => target.addEventListener(type, handler, true));
    const browser = id === 'knowledge' && target.querySelector('.compiled-knowledge');
    const observer = browser ? new MutationObserver(records => {
      if (runningTask || taskCurrent(id) !== target || !book.knowledgeSearch || book.actions.get(0) !== book.knowledgeSearch.serial) return;
      if (records.some(record => record.target === browser && record.attributeName === 'aria-busy' && record.oldValue === 'true')) book.knowledgeSearch.loading = true;
      taskObserve(id);
    }) : null;
    observer?.observe(browser, { subtree: true, childList: true, attributes: true, attributeFilter: ['aria-busy'], attributeOldValue: true });
    book.cleanup = () => { events.forEach(type => target.removeEventListener(type, handler, true)); observer?.disconnect(); };
  }
  function taskObserve(id) {
    const target = taskCurrent(id), book = taskBook(id);
    if (!target || runningTask || book.observing) return;
    taskWatch(id, target);
    if (!book.manualSerial) return;
    book.observing = true;
    try {
      taskFacts(id, target, book);
      for (let index = 0; index < 3; index++) {
        const evidence = taskManualEvidence(id, index, target, book);
        if (!evidence.verified || !(book.actions.get(index) > 0)) continue;
        const previous = book.fingerprints.get(index);
        const serial = book.actions.get(index);
        // 同一次动作只发布一次；后续真实操作可以再次完成已取消的项目。
        if (previous && previous.serial >= serial) continue;
        book.fingerprints.set(index, { fingerprint: evidence.fingerprint, serial });
        taskPublish(id, index, { ok: true, verified: true, source: 'manual-observed', message: evidence.message });
      }
      book.observedSerial = book.manualSerial;
    } finally {
      book.observing = false;
    }
  }
  function taskCanContinue(id, index) {
    const doc = taskCurrent(id);
    if (!doc) return false;
    const node = selector => taskNode(doc, selector);
    if (id === 'assistant' && taskScene(id) === 'system-ai-artworks') {
      const card = node('.ai-file-change[aria-label="文件修改提议：课程复习计划.docx"]');
      return Boolean(card && !node('button[aria-label="关闭文件预览"]') && card.classList.contains(index === 1 ? 'is-pending' : 'is-applied'));
    }
    if (id === 'materials' || id === 'knowledge') {
      if (index === 1) return Boolean(node(id === 'materials' ? '.v2-material-row' : '.v2-knowledge-file-row'));
      return /^1\s*\//.test(node('.content-search-count')?.textContent.trim() || '') && Boolean(node('mark[data-search-current="true"]')) && Boolean(node('button[aria-label="下一个匹配"]:enabled'));
    }
    if (id === 'calendar') return index === 1 ? !node('.v2-event-form,[role="dialog"]') && taskText(doc, 'button[aria-label="配置 Mac 日历连接"]', '双向连接') : taskText(doc, '[role="dialog"]', '课件复习 · 手动添加');
    if (id === 'settings') return Boolean(node('.configuration-grid')) && !node('.config-dialog,.speech-config-dialog');
    if (id === 'assignments') return index === 2 && taskText(doc, 'button', '准备提交本地文件');
    if (id === 'messages') return taskPostcondition(id, 0) && !node('.mail-compose-review');
    if (id === 'cloud') return Boolean(node(index === 1 ? '.drive-share-target' : '.drive-share-body input[readonly][value^="https://example.invalid/share/"]'));
    if (id === 'mcp') return index === 1 ? !node('.extension-modal[role="dialog"]') && taskText(doc, '.extension-rows', '本机只读资料') : taskText(doc, '[aria-label="MCP 搜索结果"]', 'AI/MCP 仿真搜索结果');
    return false;
  }
  function overviewEvidence(index) {
    const doc = frameDocument;
    const view = doc?.querySelector('.workspace-scene[data-workspace-state="active"] .v2-overview');
    if (!taskVisible(view) || doc.defaultView.location.hash !== '#/overview') return null;
    let node, message;
    if (index === 0) {
      node = view.querySelector('.v2-summary[aria-label="学习概览"]');
      const values = [...(node?.querySelectorAll('button strong') || [])].map(item => item.textContent.trim());
      if (values.length < 3 || values.some(value => !/^\d+\+?$/.test(value))) return null;
      message = '已读取截止事项、未读邮件与今日日程数量。';
    } else if (index === 1) {
      node = [...view.querySelectorAll('.v2-section')].find(item => item.querySelector('h2')?.textContent === '最近截止');
      if (!node || !(node.querySelector('.v2-content-row') || node.textContent.includes('暂无待截止事项'))) return null;
      message = '已确认最近截止事项，保持首页概览。';
    } else {
      node = view.querySelector('.v2-agenda-scroll[aria-label="今日日程，可上下滚动"]');
      if (!node || !(node.querySelector('.v2-agenda-item') || node.textContent.includes('今天暂无日程'))) return null;
      if (/正在读取日程|尚未完整读取/.test(node.textContent)) return null;
      message = '已确认今日日程，保持首页概览。';
    }
    if (!taskVisible(node)) return null;
    return { node, message };
  }
  function taskPostcondition(id, index) {
    if (taskIsSurvey(id)) {
      const target = taskCurrent(id);
      return Boolean(target && taskManualEvidence(id, index, target, taskBook(id)).verified);
    }
    const doc = frameDocument;
    if (!doc) return false;
    if (id === 'assistant' && taskScene(id) === 'system-ai-artworks') {
      const card = taskNode(doc, '.ai-file-change[aria-label="文件修改提议：课程复习计划.docx"]');
      if (!card || card.querySelector('[role="alert"]') || !card.querySelector('small')?.textContent.includes('DOCX')) return false;
      if (index === 2) return Boolean(card.querySelector('[role="status"]')?.textContent.includes('已另存为 课程复习计划.docx') && !taskNode(doc, '[role="dialog"][aria-label="文件操作反馈"]'));
      return card.classList.contains(index === 0 ? 'is-pending' : 'is-applied') && !taskNode(doc, 'button[aria-label="关闭文件预览"]');
    }
    if (id === 'messages' && index === 0) {
      return doc.querySelector('.mail-compose-dialog label input')?.value === 'student@example.invalid' &&
        doc.querySelector('.mail-compose-dialog input[maxlength="200"]')?.value === '本机课件阅读问题清单' &&
        Boolean(doc.querySelector('.mail-compose-dialog textarea')?.value.includes('此邮件只用于演示'));
    }
    if (id === 'assignments' && index === 0) return ![...doc.querySelectorAll('[role="dialog"]')].some(node => taskVisible(node) && node.textContent.includes('取消选择文件'));
    if (id === 'mcp' && index === 2) return doc.querySelector('.extension-rows')?.textContent.includes('本机只读资料') === true;
    return true;
  }
  async function taskPrepareGallery(id, index, scene, check, waitFor) {
    const mount = window.__SJTU_TASK_GALLERY_MOUNT__, previous = window.__SJTU_TASK_GALLERY_INSTANCE__;
    if (!mount || !previous) throw new Error('独立任务预览暂未准备好。');
    const previousApi = previous.getApi() || api();
    const container = document.createElement('div');
    container.className = 'task-gallery-container';
    container.dataset.taskPreparation = 'true';
    container.style.cssText = 'position:fixed;left:-24000px;top:0;width:1280px;height:900px;pointer-events:none';
    document.getElementById('root').append(container);
    const next = mount(container);
    previous.container.inert = true;
    let committed = false;
    try {
      const preparedApi = await waitFor(() => next.getApi());
      check(); preparedApi.select(scene, { reveal: false });
      await waitFor(() => taskFrameReady(container.querySelector('iframe.gallery-frame'), next.getApi()?.snapshot(), scene));
      const plan = taskPlan(id, scene), first = plan[1][index][0];
      const prefix = Array.from({ length: first }, (_, step) => step).filter(step => id !== 'cloud' || scene !== 'workflow-cloud-share' || step !== 13 && step !== 14);
      if (prefix.length) {
        let result, preparationError, settled = false;
        next.getApi().run(scene, .05, { stepIndices: prefix }).then(rows => {
          result = rows; settled = true;
        }, error => {
          preparationError = error; settled = true;
        });
        // 持续检查取消和切页，及时由 finally 清理实例，不等待准备自然结束。
        await waitFor(() => settled);
        check();
        if (preparationError) throw preparationError;
        if (result.length !== prefix.length || result.some(row => row.status !== 'passed')) throw new Error('这项任务的起点暂未准备好，请重试。');
      }
      const doc = container.querySelector('iframe.gallery-frame')?.contentDocument;
      if (!doc || doc.readyState !== 'complete') throw new Error('独立任务页面暂未加载完成。');
      check();
      previous.dispose();
      window.__SJTU_TASK_GALLERY_INSTANCE__ = next;
      window.__SJTU_GALLERY__ = next.getApi();
      container.style.cssText = 'width:100%;min-width:0';
      delete container.dataset.taskPreparation;
      frameDocument = doc;
      listenManual(doc);
      taskReset(id); taskWatch(id, doc);
      committed = true;
    } finally {
      if (!committed) {
        next.dispose();
        previous.container.inert = false;
        if (!previous.disposed) window.__SJTU_GALLERY__ = previousApi;
      }
    }
  }
  async function runTask(id, index, options = {}) {
    const module = modules.find(item => item.id === id), signal = options.signal;
    const rejected = message => ({ ok: false, verified: false, scene: taskScene(id), message });
    if (!module || !Number.isInteger(index) || index < 0 || index > 2 || active !== module || closed || document.hidden || signal?.aborted) return rejected('请在当前功能页执行这项操作。');
    if (runningTask) return rejected('请等待当前操作完成。');
    taskObserve(id);
    const current = taskCurrent(id), existing = current && taskManualEvidence(id, index, current, taskBook(id));
    if (existing?.verified && taskBook(id).tasks[index].ok && taskBook(id).tasks[index].verified) return { ...taskBook(id).tasks[index], scene: taskScene(id) };
    const operation = {}; runningTask = operation;
    let token, scene = taskScene(id);
    const aborted = () => closed || document.hidden || active !== module || signal?.aborted || token !== sequence || states.get(id).scene !== scene;
    const check = () => { if (aborted()) throw new DOMException('已停止操作', 'AbortError'); };
    const cancel = () => {
      if (runningTask === operation && active === module && token === sequence) {
        if (taskIsSurvey(id)) window.__SJTU_SURVEY_STORY__?.pause();
        else api()?.pause();
      }
    };
    async function waitFor(read, timeout = 18000) {
      const limit = performance.now() + timeout;
      while (performance.now() < limit) {
        check(); const result = read(); if (result) return result;
        await new Promise(resolve => setTimeout(resolve, 80));
      }
      throw new Error('操作暂未完成，请重试或手动体验。');
    }
    try {
      if (id !== 'overview' && !taskIsSurvey(id) && !taskPlan(id, scene)) throw new Error('当前 AI 场景尚未提供这三项任务，请切换到问卷或 Word 作品。');
      const galleryTask = id !== 'overview' && !taskIsSurvey(id);
      const retry = galleryTask && taskBook(id).attempted.has(index);
      const prepare = galleryTask && (retry || index > 0 && !taskCanContinue(id, index) || index === 0 && taskBook(id).manualSerial > 0);
      if (states.get(id).scene !== scene) {
        halt('切换到任务对应的预览', false);
        states.get(id).scene = scene; activate(module, false, true);
      } else {
        states.get(id).manualRequested = true;
        halt('逐项执行操作');
      }
      token = sequence;
      taskBook(id).manualSerial = taskBook(id).observedSerial = 0;
      taskBook(id).seen.clear(); taskBook(id).actions.clear(); taskBook(id).fingerprints.clear();
      taskBook(id).attempted.add(index);
      taskPublish(id, index, { invalidated: true, ok: false, verified: false, message: '' });
      signal?.addEventListener('abort', cancel, { once: true });
      if (taskIsSurvey(id)) {
        await waitFor(() => window.__SJTU_SURVEY_STORY__?.snapshot().ready);
        const story = window.__SJTU_SURVEY_STORY__;
        if (index === 0) {
          const button = [...states.get(id).slot.querySelectorAll('button[aria-label="查看问卷内容提要"],.ss-attachment-message')].find(taskVisible);
          if (!button) throw new Error('问卷附件入口暂未打开。');
          button.click();
          await waitFor(() => states.get(id).slot.querySelectorAll('.ss-info[aria-label="问卷内容提要"] .ss-question-outline > li').length === 22);
          states.get(id).slot.querySelector('.ss-info-close')?.click();
        } else {
          states.get(id).slot.querySelector('.ss-info-close')?.click();
          if (!story.prepareTask?.(index, { signal })) throw new Error('问卷任务起点暂未准备好。');
          await waitFor(() => { const state = story.snapshot(); return state.sourceTime >= 277 && state.toolCount === 7 && taskVisible(states.get(id).slot.querySelector('.ss-result')); });
          story.pause();
          if (index === 2) {
            states.get(id).slot.querySelector('.ss-fill-link')?.click();
            await waitFor(() => {
              const state = story.snapshot(), host = states.get(id).slot.querySelector('.ss-survey-host');
              if (state.error) throw new Error(state.error);
              return state.panelOpen && state.surveyReady && window.__SJTU_SURVEY_PREVIEW__?.snapshot(host)?.questionCount === 22;
            });
          }
        }
        check();
        return taskPublish(id, index, { ok: true, verified: true, message: ['已读取附件中的 22 道问题。', '已核对回放中的会话、工具调用和创建结果。', '22 题问卷已打开，可直接填写。'][index] });
      }
      if (prepare) {
        await taskPrepareGallery(id, index, scene, check, waitFor);
        taskBook(id).attempted.add(index);
      }
      const galleryReady = () => {
        const frame = root.querySelector('iframe.gallery-frame');
        return taskFrameReady(frame, api()?.snapshot(), scene) && frameDocument === frame?.contentDocument;
      };
      await waitFor(galleryReady);
      live.inert = false; live.dataset.manual = 'true';
      taskWatch(id, frameDocument);
      if (id === 'overview') {
        const evidence = await waitFor(() => overviewEvidence(index));
        evidence.node.animate?.([{ opacity: .5 }, { opacity: 1 }], { duration: reduced() ? 0 : 360, easing: 'ease-out' });
        check();
        return taskPublish(id, index, { ok: true, verified: true, message: evidence.message });
      }
      const plan = taskPlan(id, scene), book = taskBook(id);
      const sceneData = api().scenes.find(item => item.id === scene);
      if (!sceneData) throw new Error('任务对应预览暂不可用。');
      {
        const part = index;
        check();
        book.attempted.add(part);
        const [first, last] = plan[1][part];
        const indices = Array.from({ length: last - first + 1 }, (_, offset) => first + offset);
        if (indices.some(step => !sceneData.steps[step])) throw new Error('预览步骤不完整。');
        setStatus(module, 'playing', '正在执行第 ' + (part + 1) + ' 项操作');
        const result = await api().run(scene, .65, { stepIndices: indices });
        check(); updateRecords(module, result);
        if (!galleryReady()) throw new Error('当前任务预览已更换或尚未准备好，请重试。');
        const verified = result.length === indices.length && result.every(row => row.status === 'passed') && taskPostcondition(id, part);
        const message = verified ? id === 'assistant' && scene === 'system-ai-artworks' && part === 2 ? '已发起课程复习计划.docx 下载。' : '已完成并核验：' + result.at(-1).label : result.find(row => row.status === 'failed')?.detail || '结果未能确认，可以重试或手动完成。';
        if (verified) {
          const evidence = taskManualEvidence(id, part, frameDocument, book);
          book.fingerprints.set(part, { fingerprint: evidence.fingerprint, serial: book.actions.get(part) || 0 });
        }
        taskPublish(id, part, { ok: verified, verified, message });
        if (!verified) {
          setStatus(module, 'paused', '这项操作未完成，可重试或自己操作');
          return { ...book.tasks[index], scene };
        }
      }
      setStatus(module, 'ready', '这项操作已完成，可以继续体验');
      return { ...book.tasks[index], scene };
    } catch (error) {
      cancel();
      if (aborted() || error.name === 'AbortError') {
        if (active === module && token === sequence && !closed) setStatus(module, 'paused', '已停止操作，可以重试');
        return rejected('已停止操作，返回后可以重试。');
      }
      setStatus(module, 'paused', '这项操作未完成，可重试或自己操作');
      return taskPublish(id, index, { ok: false, verified: false, message: String(error.message || error) });
    } finally {
      signal?.removeEventListener('abort', cancel);
      if (runningTask === operation) runningTask = null;
    }
  }


  /* sjtu-task-api-end */
  async function play(module, token) {
    const state = states.get(module.id);
    if (closed || active !== module || token !== sequence || document.hidden) return;
    live.dataset.manual = "true";
    live.inert = false;
    setStatus(module, "playing", "演示中");
    try {
      const plan = playbackFactory(api().scenes.find(scene => scene.id === state.scene),module);
      const results = await api().run(state.scene, 1.25, {stepIndices:plan.stepIndices});
      if (closed || active !== module || token !== sequence) return;
      updateRecords(module, results);
      const expected = plan.total;
      if (results.length === expected && results.every(row => row.status === "passed")) {
        setStatus(module, "complete", "已完成");
        live.inert = false;
        live.dataset.manual = "true";
      }
      else if (results.some(row => row.status === "failed")) setStatus(module, "failed", "此流程未完成：" + results.filter(row=>row.status==="failed").map(row=>row.detail || row.label).join("；") + "。可在此重试");
      else setStatus(module, "paused", "演示已暂停 · 可继续操作当前页面");
    } catch (error) {
      if (active === module && token === sequence) setStatus(module, "failed", "演示失败：" + String(error.message || error));
    }
  }
  function activate(module, autoplay, force = false) {
    if (closed || document.hidden || active === module && !force) return;
    const enteringModule = activate.lastModuleId !== module.id;
    activate.lastModuleId = module.id;
    halt("滚离模块，演示已暂停", false);
    active = module;
    currentPage = module.id;
    const state = states.get(module.id);
    /* sjtu-task-context */ if (module.id !== 'assistant' || enteringModule || force) taskReset(module.id);
    /* sjtu-task-autoplay-policy */
    autoplay ??= module.id === "assistant" && state.scene === "survey-story" && !reduced() && !state.manualRequested;
    if (module.id === "assistant" && !enteringModule) autoplay = false;
    if (module.id === "overview") {autoplay = false;state.scene = "product-overview";}
    state.manualRequested = !autoplay;
    const token = ++sequence;
    state.page.classList.add("is-current", "is-revealed");
    document.querySelectorAll(".story-nav a").forEach(link => {if (link.hash === "#" + module.id) link.setAttribute("aria-current", "page"); else link.removeAttribute("aria-current");});
    shell.querySelector(".story-position").textContent = String(modules.indexOf(module)+(landing ? 2 : 1)).padStart(2,"0") + " / " + (modules.length + (landing ? 2 : 0));
    shell.querySelector(".story-page-prev").disabled = !landing && modules.indexOf(module) === 0;
    shell.querySelector(".story-page-next").disabled = false;
    /* sjtu-survey-animation-adapter */
    if (module.id === "assistant") {
      const artworks = state.scene === 'system-ai-artworks';
      const headline = artworks ? '从对话到 Word 作品' : module.headline;
      const description = artworks ? '阅读生成的 Word 正文，确认后再次打开作品，或发起文件下载。作品保存在隔离演示工作区。' : module.description;
      const heading = state.page.querySelector('.story-copy h1,.story-copy h2');
      if (heading && heading.getAttribute('aria-label') !== headline) {
        heading.setAttribute('aria-label', headline); heading.replaceChildren();
        for (const [index, letter] of Array.from(headline).entries()) {
          if (letter === '\n') { heading.append(document.createElement('br')); continue; }
          const part = document.createElement('span'); part.className = 'story-letter'; part.textContent = letter; part.setAttribute('aria-hidden', 'true'); part.style.setProperty('--story-letter-index', index); heading.append(part);
        }
      }
      state.page.querySelector('.story-copy>p').textContent = description;
      const title = state.page.querySelector('.story-windowbar span');
      if (title) title.textContent = artworks ? 'AI 对话到 Word 作品' : module.title;
      state.page.querySelectorAll('.ai-demo-picker').forEach(picker => picker.remove());
    }
    const isSurvey=module.id==="assistant" && state.scene==="survey-story";
    if(isSurvey){
      live.hidden=true;live.inert=true;frameDocument=null;
      state.renderer="survey";state.page.dataset.domDemo=state.renderer;
      updateRecords(module,[]);const started=performance.now();
      function openDomDemo(){
        if(closed || active!==module || token!==sequence)return;
        const demo=window.__SJTU_SURVEY_STORY__;
        if(!demo){if(performance.now()-started>15000)setStatus(module,"failed","演示暂未打开，请重试");else readyTimer=setTimeout(openDomDemo,80);return;}
        try{
          const className="survey-story-host";let host=state.slot.querySelector("."+className);
          if(!host){host=document.createElement("div");host.className=className;state.slot.append(host);}host.hidden=false;
          demo.mount(host);demo.activate({autoplay:Boolean(autoplay)});/* sjtu-task-survey-watch */taskWatch(module.id,state.slot);state.slot.querySelector(".story-wait")?.setAttribute("hidden","");
          setStatus(module,"ready","AI 网页动画与问卷已就绪");
        }catch(error){setStatus(module,"failed",String(error.message||error));}
      }
      openDomDemo();return;
    }
    state.renderer="gallery";delete state.page.dataset.domDemo;
    const surveyHost=state.slot.querySelector(".survey-story-host");if(surveyHost)surveyHost.hidden=true;
    live.inert = true;
    live.dataset.manual = String(!autoplay);
    align();
    live.hidden = false;
    setStatus(module, "loading", "准备中");
    updateRecords(module, []);
    frameDocument = null;
    api().select(state.scene, {reveal: false});
    const started = performance.now();
    function check() {
      if (closed || active !== module || token !== sequence) return;
      const snapshot = api()?.snapshot();
      const frame = root.querySelector("iframe.gallery-frame");
      const doc = frame?.contentDocument;
      const alert = root.querySelector(".gallery-stage [role=alert]");
      if (alert) { setStatus(module, "failed", alert.textContent.trim()); return; }
      if (snapshot?.id === state.scene && snapshot.ready && doc?.readyState === "complete" && frame?.dataset.ready === "true") {
        frameDocument = doc;
        /* sjtu-task-watch */ taskWatch(module.id, doc);
        listenManual(doc);
        const automatic = autoplay && !state.manualRequested;
        setStatus(module, "ready", automatic ? "即将开始" : "手动模式");
        if (automatic) readyTimer = setTimeout(() => void play(module, token), 600);
        else {live.inert = false; live.dataset.manual = "true";}
      } else if (performance.now() - started > 18000) setStatus(module, "failed", "当前预览启动超时 · 可在此重试，或继续浏览其他模块");
      else readyTimer = setTimeout(check, 80);
    }
    readyTimer = setTimeout(check, 40);
  }
  /* sjtu-flow-layout */
  function arbitrate(layoutOnly = false) {
    if (closed || document.hidden || !modules.length) return;
    const header = shell.querySelector(".story-header").getBoundingClientRect().height || (innerWidth <= 900 ? 60 : 72);
    if (navigationTarget) {
      const target = navigationPage(navigationTarget);
      if (target && performance.now() - navigationStartedAt < (navigationRestoring ? 1400 : 1200)) {
        if (Math.abs(target.getBoundingClientRect().top - header) > 3) {
          if (navigationRestoring) scrollToPage(target);
          else return;
        }
        // 历史恢复保留到 FLOW 转换锁结束；晚到的滚动先纠正位置再仲裁。
        if (!navigationRestoring) {navigationTarget = null; clearTimeout(navigationTimer);}
      } else {navigationTarget = null; navigationRestoring = false; clearTimeout(navigationTimer);}
    }
    if (layoutOnly && active) {
      const box = states.get(active.id).page.getBoundingClientRect();
      const readingPoint = header + (innerHeight - header) * .35;
      if (box.top <= readingPoint && box.bottom > readingPoint) {syncPageHistory(active.id);align();return;}
    }
    if (landing) {
      const welcome = shell.querySelector(".story-landing").getBoundingClientRect();
      if (welcome.bottom > header + (innerHeight-header)*.55) {showLanding("welcome"); return;}
    }
    const end = shell.querySelector(".story-footer").getBoundingClientRect();
    if (end.top < header + (innerHeight-header)*.35) { if (landing) {showLanding("story-end"); return;} if(active) halt("已到页尾",false); currentPage='story-end';syncPageHistory('story-end');shell.querySelector(".story-position").textContent="完成"; shell.querySelector(".story-page-next").disabled=true; shell.querySelector(".story-page-prev").disabled=false; return; }
    let candidate = null, best = -Infinity;
    for (const module of modules) {
      const state = states.get(module.id), box = state.slot.getBoundingClientRect();
      const visible = Math.max(0, Math.min(box.bottom, innerHeight - 25) - Math.max(box.top, header));
      const ratio = visible / Math.min(box.height, innerHeight - header - 25);
      const distance = Math.abs((box.top + box.bottom) / 2 - (innerHeight + header) / 2) / innerHeight;
      const score = ratio - distance * .3 + (active === module ? .14 : 0);
      if (ratio >= .42 && score > best) {candidate = module; best = score;}
    }
    if (candidate) {activate(candidate);syncPageHistory(candidate.id);}
    else if (active) halt("滚离模块，演示已暂停", false);
  }
  function showLanding(id) {
    if (active) halt("已离开功能展示", false);
    currentPage = id; live.hidden = true; live.inert = true; frameDocument = null;
    syncPageHistory(id);
    shell.querySelector(".story-position").textContent = (id === "welcome" ? "01" : String(modules.length+2).padStart(2,"0")) + " / " + (modules.length+2);
    shell.querySelector(".story-page-prev").disabled = id === "welcome";
    shell.querySelector(".story-page-next").disabled = id === "story-end";
    shell.querySelectorAll(".story-nav a").forEach(link => {if(link.hash === "#"+id)link.setAttribute("aria-current","page");else link.removeAttribute("aria-current");});
  }
  let historyRestoration = null, navigationRestoring = false;
  const previousScrollRestoration = history.scrollRestoration;
  // 模块定位由运行时负责，避免浏览器在 popstate 后再恢复旧像素位置。
  history.scrollRestoration = 'manual';
  function navigationPage(id) {
    return id === 'story-end' ? shell.querySelector('.story-footer') : id === 'welcome' && landing ? shell.querySelector('.story-landing') : states.get(id)?.page;
  }
  function scrollToPage(target, behavior = 'instant') {
    const header = shell.querySelector('.story-header').getBoundingClientRect().height;
    window.scrollTo({ top: Math.max(0, target.getBoundingClientRect().top + window.scrollY - header), left: window.scrollX, behavior });
  }
  function syncPageHistory(id, mode = 'replace') {
    const url = new URL(location.href); url.hash = id;
    const previous = history.state && typeof history.state === 'object' ? history.state : {};
    const route = { page: id, scene: states.get(id)?.scene || null };
    if (location.hash === url.hash && previous.sjtuStory?.page === route.page && previous.sjtuStory?.scene === route.scene) return;
    const state = { ...previous, sjtuStory: route };
    if (location.hash !== url.hash || historyRestoration && historyRestoration !== id + '|' + (route.scene || '')) historyRestoration = null;
    if (mode === 'push' && location.hash !== url.hash) history.pushState(state, '', url.href);
    else history.replaceState(state, '', url.href);
  }
  function restoreHistory() {
    if (closed || !modules.length) return;
    const id = location.hash.slice(1) || (landing ? 'welcome' : modules[0].id);
    const module = modules.find(item => item.id === id);
    if (!module && id !== 'story-end' && !(landing && id === 'welcome')) return;
    const saved = history.state?.sjtuStory;
    const scene = saved?.page === id && module?.scenes.some(item => item.id === saved.scene) ? saved.scene : states.get(id)?.scene || null;
    const key = id + '|' + (scene || '');
    if (historyRestoration === key) return;
    historyRestoration = key;
    if (module) {
      const state = states.get(id); state.manualRequested = true;
      if (scene && scene !== state.scene) {state.scene = scene;if (active === module) activate(module, false, true);}
    }
    navigate(id, { history: 'none', behavior: 'instant' });
  }
  function navigate(id, options = {}) {
    const target = navigationPage(id);
    if (!target || closed) return;
    if (options.history !== 'none') {historyRestoration = null;syncPageHistory(id, 'push');}
    /* sjtu-flow-chapter-control */
    window.__SJTU_FLOW__?.beginNavigation(id);
    navigationTarget=id; navigationStartedAt=performance.now(); clearTimeout(navigationTimer);
    navigationRestoring = options.history === 'none';
    navigationTimer=setTimeout(()=>{
      if (navigationRestoring) scrollToPage(target);
      navigationTarget=null; navigationRestoring=false; arbitrate();
    },navigationRestoring ? 1400 : 1200);
    if(active && active.id!==id)halt("切换模块，已停止旧操作",false);
    // 先取消上一段 smooth，再定位新目标；快速 Back/Forward 不留下旧动画。
    window.scrollTo({ top: window.scrollY, left: window.scrollX, behavior: 'instant' });
    scrollToPage(target, options.behavior || (reduced()?"instant":"smooth"));
  }
  function nextPage(direction) {
    if (landing) {
      const pages = ["welcome", ...modules.map(module=>module.id), "story-end"];
      const index = pages.indexOf(navigationTarget || active?.id || currentPage);
      navigate(pages[Math.max(0, Math.min(pages.length-1, index+direction))]); return;
    }
    const index = navigationTarget ? navigationTarget==="story-end"?modules.length:modules.findIndex(module=>module.id===navigationTarget) : active ? modules.indexOf(active) : modules.length;
    const target = Math.max(0, Math.min(modules.length, index + direction));
    navigate(target === modules.length ? "story-end" : modules[target].id);
  }
  function createContent() {
    const content = shell.querySelector(".story-pages");
    content.replaceChildren();
    modules = moduleFactory(api().scenes);

    if (landing) {
      const link = document.createElement("a"); link.href="#welcome"; link.textContent="介绍与下载"; shell.querySelector("nav").append(link);
    }
    for (const [index, module] of modules.entries()) {
      const section = document.createElement("section");
      section.id = module.id;
      section.className = "story-page";
      section.dataset.module = module.id;
      section.innerHTML = `<div class="story-inner"><div class="story-copy"><div class="story-kicker"><span>${String(index+1).padStart(2,"0")}</span><b></b></div><${index || landing?"h2":"h1"}></${index || landing?"h2":"h1"}><p></p><a class="story-next">下一个功能 <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M12 4v16m-6-6 6 6 6-6"/></svg></a></div><div class="story-demobox"><div class="story-windowbar"><i></i><i></i><i></i><span></span></div><div class="story-preview"><div class="story-wait"><strong></strong><span>进入后开始演示</span></div></div></div></div>`;
      section.setAttribute("aria-label", module.title);
      const errorNode = document.createElement("div");
      errorNode.setAttribute("role", "alert");
      errorNode.hidden = true;
      errorNode.style.cssText = "position:absolute;bottom:0;left:0;right:0;z-index:5;background:#fff;color:#333;padding:14px;font-size:12px;line-height:1.7;margin:0;pointer-events:auto";
      const errorText=document.createElement("p");
      const retry=document.createElement("button");retry.textContent="重新打开";retry.addEventListener("click",()=>activate(module,true,true));
      errorNode.append(errorText,retry);
      section.querySelector(".story-preview").append(errorNode);
      const statusNode=document.createElement("span");statusNode.className="story-status";statusNode.setAttribute("role","status");section.querySelector(".story-preview").append(statusNode);
      section.querySelector(".story-kicker b").remove();
      const heading=section.querySelector("h1,h2");heading.setAttribute("aria-label",module.headline);
      for(const [letterIndex,letter] of Array.from(module.headline).entries()){if(letter==="\n"){heading.append(document.createElement("br"));continue;}const part=document.createElement("span");part.className="story-letter";part.textContent=letter;part.style.setProperty("--story-letter-index",letterIndex);part.setAttribute("aria-hidden","true");heading.append(part);}
      section.querySelector(".story-copy>p").textContent = module.description;
      section.querySelector(".story-windowbar span").textContent = module.title;
      section.querySelector(".story-wait strong").textContent = module.title;
      const next = section.querySelector(".story-next");
      const nextText=next.firstChild;nextText.textContent=index===modules.length-1?(landing?"前往下载 ":"继续向下 "):index===0&&!landing?"开始体验 ":"下一个功能 ";
      next.href = index + 1 < modules.length ? "#" + modules[index + 1].id : "#story-end";
      states.set(module.id, {page:section,slot:section.querySelector(".story-preview"),scene:module.scene,records:[],status:"waiting",manualRequested:false,statusNode,errorNode,errorText,waitText:section.querySelector(".story-wait span")});
      content.append(section);
      const link = document.createElement("a"); link.href = "#" + module.id; link.textContent = module.title; shell.querySelector("nav").append(link);
    }
    if (landing) {
      const link = document.createElement("a"); link.href="#story-end"; link.textContent="下载应用"; shell.querySelector("nav").append(link);
    }
    shell.classList.add("story-enhanced");
    // 空内容时页尾也会参与吸附；等全部模块就位再启用整页定位。
    document.documentElement.classList.add("story-ready");
    observer = new IntersectionObserver(entries => {
      for (const entry of entries) if (entry.isIntersecting) entry.target.closest(".story-page").classList.add("is-revealed");
      arbitrate(true);
    }, {rootMargin: "-10% 0px -10% 0px", threshold: [0,.2,.4,.6,.8,1]});
    resizer = new ResizeObserver(() => {
      // 窗口几何变化可能先由 ResizeObserver 报告，先锁当前页再判断可见模块。
      if (innerWidth !== viewportWidth || innerHeight !== viewportHeight) {onResize(); return;}
      align(); arbitrate(true);
    });
    for (const state of states.values()) {observer.observe(state.slot); resizer.observe(state.slot); resizer.observe(state.page);}
    if(landing){resizer.observe(shell.querySelector(".story-landing"));resizer.observe(shell.querySelector(".story-footer"));}
    shell.addEventListener("click", event => {const link = event.target.closest('a[href^="#"]'); if (link) {event.preventDefault(); navigate(link.hash.slice(1)); closeMenu(Boolean(link.closest(".story-menu")));}});
    timer = setInterval(() => {if (active && states.get(active.id).status === "playing") updateRecords(active, api()?.snapshot().steps || []);},250);
    shell.querySelector(".story-page-prev").addEventListener("click",()=>nextPage(-1));
    shell.querySelector(".story-page-next").addEventListener("click",()=>nextPage(1));
    const requested = location.hash.slice(1);
    if (modules.some(module => module.id === requested) || landing && ["welcome","story-end"].includes(requested)) navigate(requested);
    else {states.get(modules[0].id).page.classList.add("is-revealed"); arbitrate();}
    window.__SJTU_SCROLL_SHOWCASE__ = {
      modules: modules.map(module => ({id:module.id,title:module.title,scene:module.scene,scenes:module.scenes.map(scene=>scene.id)})),
      plan: (id,sceneId) => {const module=modules.find(item=>item.id===id);return module ? playbackFactory(module.scenes.find(scene=>scene.id===(sceneId||states.get(id).scene)),module) : null;},
      snapshot: () => ({page:active?.id || currentPage,totalPages:modules.length+(landing?2:0),plannedStepCount:active?.id==="assistant" && states.get("assistant").scene==="survey-story" ? 0 : active ? playbackFactory(api().scenes.find(scene=>scene.id===states.get(active.id).scene),active).total : 0,active:active?.id || null, scene:active ? states.get(active.id).scene : null, status:active ? states.get(active.id).status : "paused", expanded:false, sequence, renderer:active?states.get(active.id).renderer||"gallery":"none",survey:window.__SJTU_SURVEY_STORY__?.snapshot()||null,previewDocumentReady:active?.id==="assistant"&&states.get("assistant").scene==="survey-story"?Boolean(window.__SJTU_SURVEY_STORY__?.snapshot().ready):!!frameDocument && frameDocument === root.querySelector("iframe.gallery-frame")?.contentDocument && Boolean(api()?.snapshot().ready), gallery:api()?.snapshot(), states:modules.map(module=>({id:module.id,scene:states.get(module.id).scene,status:states.get(module.id).status,steps:states.get(module.id).records})), instances:document.querySelectorAll("iframe.gallery-frame").length}),
      /* sjtu-task-methods */ runTask, taskSnapshot,
      navigate, cancelNavigation:interruptNavigation, pause:() => halt(), select:(id,sceneId,autoplay=true)=>{const module=modules.find(item=>item.id===id);if(!module?.scenes.some(scene=>scene.id===sceneId))return false;if(active===module)halt("切换场景，已停止旧操作",false);states.get(id).scene=sceneId;activate(module,autoplay,true);return true;}, cleanup,
    };
  }
  function visibility() {if (document.hidden) halt("窗口进入后台，动画已暂停");}
  function keydown(event) {
    if (event.key === "Escape" && menu.open && !event.defaultPrevented) {
      event.preventDefault();
      closeMenu(true);
      return;
    }
    if(event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || /INPUT|TEXTAREA|SELECT/.test(event.target.tagName) || event.target.isContentEditable) return;
    if (["PageDown","ArrowDown","PageUp","ArrowUp"].includes(event.key) && (event.target===document.body || event.target===document.documentElement || event.target.closest(".story-pagination"))) {event.preventDefault();nextPage(["PageDown","ArrowDown"].includes(event.key)?1:-1);}
  }
  function onScroll() { if(scrollFrame)return;scrollFrame=requestAnimationFrame(()=>{scrollFrame=0;align();arbitrate();}); }
  function onResize() {
    const id = navigationTarget || active?.id || currentPage;
    viewportWidth = innerWidth; viewportHeight = innerHeight;
    const target = id === 'welcome' ? shell.querySelector('.story-landing') : id === 'story-end' ? shell.querySelector('.story-footer') : states.get(id)?.page;
    if (target) {
      const header = shell.querySelector('.story-header').getBoundingClientRect().height;
      navigationTarget = id; navigationStartedAt = performance.now();
      clearTimeout(navigationTimer);
      window.scrollTo({top: Math.max(0, target.getBoundingClientRect().top + window.scrollY - header), left: 0, behavior: 'instant'});
    }
    align(); onScroll();
  }
  function interruptNavigation(){navigationTarget=null;navigationRestoring=false;historyRestoration=null;clearTimeout(navigationTimer);}
  window.addEventListener("sjtu-flow-input",interruptNavigation);
  window.addEventListener("scroll",onScroll,{passive:true});
  window.addEventListener("resize",onResize,{passive:true});
  window.addEventListener('hashchange', restoreHistory);
  window.addEventListener('popstate', restoreHistory);
  // wheel 手势锁由 flow.js 统一持有，惯性不会解除正在进行的导航。
  // 窗口外 touch 控制章节，窗口内部始终隔离。
  document.addEventListener("visibilitychange",visibility);
  document.addEventListener("keydown",keydown);
  document.addEventListener("pointerdown",dismissMenu);
  function cleanup() {/* sjtu-task-cleanup */taskDispose();bfcachePage=null;history.scrollRestoration=previousScrollRestoration;closed=true;halt();window.__SJTU_SURVEY_STORY__?.cleanup();cancelAnimationFrame(scrollFrame);window.removeEventListener("scroll",onScroll);window.removeEventListener("resize",onResize);window.removeEventListener('hashchange',restoreHistory);window.removeEventListener('popstate',restoreHistory);window.removeEventListener("wheel",interruptNavigation);window.removeEventListener("sjtu-flow-input",interruptNavigation);clearTimeout(navigationTimer);window.__SJTU_FLOW__?.cleanup();window.removeEventListener("touchstart",interruptNavigation);navigationTarget=null;clearInterval(timer);clearTimeout(readyTimer);clearTimeout(startupTimer);observer?.disconnect();resizer?.disconnect();manualCleanup();document.removeEventListener("visibilitychange",visibility);document.removeEventListener("keydown",keydown);document.removeEventListener("pointerdown",dismissMenu);document.documentElement.classList.remove("story-ready");window.removeEventListener("pagehide",pageHide);window.removeEventListener("pageshow",pageShow);}
  /* sjtu-flow-page-restore */
  let bfcachePage = null;
  function pageHide(event) {
    if (!event.persisted) {cleanup();return;}
    const requested = location.hash.slice(1);
    bfcachePage = navigationTarget || (navigationPage(requested) ? requested : active?.id || currentPage);
    halt();interruptNavigation();cancelAnimationFrame(scrollFrame);scrollFrame=0;
  }
  function pageShow(event) {
    if (!event.persisted || closed || !bfcachePage) return;
    const id = bfcachePage; bfcachePage = null;
    const state = states.get(id); if (state) state.manualRequested = true;
    viewportWidth = innerWidth; viewportHeight = innerHeight;
    navigate(id, { history: 'none', behavior: 'instant' });
    align(); arbitrate();
  }
  window.addEventListener("pagehide",pageHide);
  window.addEventListener("pageshow",pageShow);
  const started = performance.now();
  let startupTimer;
  function start() {
    if (closed) return;
    if (api()) createContent();
    else if (performance.now()-started>18000) shell.querySelector(".story-pages").innerHTML='<p role="alert" style="padding:50px">本机功能演示未能启动，请重新打开本文件。应用资源与错误反馈保留在预览区域。</p>';
    else startupTimer=setTimeout(start,80);
  }
  start();
})(modules,plan,style,(function getDownloadContent() {
  const repository = 'https://github.com/Augety-silence/sjtu-learning-assistant';
  const release = repository + '/releases/tag/v2.1.5';
  const asset = name => repository + '/releases/download/v2.1.5/SJTU-Learning-Assistant-2.1.5-' + name;
  const link = (href, text, className = '') => `<a class="${className}" href="${href}" target="_blank" rel="noopener noreferrer">${text}<span aria-hidden="true"> ↗</span></a>`;
  const channels = `<div class="download-channels" aria-label="下载渠道"><div class="download-heading"><span>下载桌面应用</span><span>v2.1.5</span></div><article class="download-platform"><div><h2>macOS</h2><p>Apple Silicon · DMG 安装包</p></div>${link(asset('macOS-arm64.dmg'), '下载 Mac 版', 'download-primary')}</article><article class="download-platform"><div><h2>Windows</h2><p>Windows 10 / 11 · x64</p></div>${link(asset('Windows-x64-Setup.exe'), '下载 Windows 版', 'download-primary')}</article><div class="download-alternatives">${link(asset('Windows-x64-portable.zip'), 'Windows 便携版')}${link(asset('macOS-arm64.zip'), 'Mac ZIP 版')}</div><p class="download-compatibility">Mac 版适用于 M 系列芯片，暂不提供 Intel 安装包。</p><div class="download-resources">${link(release, '全部下载与发行说明')}${link(repository + '/blob/v2.1.5/docs/user-guide/README.md', '安装与使用指南')}${link(repository, '开源项目')}${link('./components.html', '组件库')}</div></div>`;
  return {
    welcomeHtml: `<div class="download-layout"><div class="download-copy"><h1 id="welcome-title">把学习安排，<br>放在一起。</h1><p class="download-description">课程、资料、作业和消息，集中在你的桌面。需要时，再用 AI 继续阅读、整理和创作。</p><a class="download-explore" href="#overview">向下了解功能 <span aria-hidden="true">↓</span></a></div>${channels}</div>`,
    closingHtml: `<div class="download-layout"><div class="download-copy"><p class="download-eyebrow">开始你的学习流程</p><h2 id="download-title">下一次学习，<br>从这里开始。</h2><p class="download-description">选择适合电脑的版本。安装后连接课程与资料，按自己的节奏开始使用。</p><a class="download-explore" href="#welcome">返回首页 <span aria-hidden="true">↑</span></a></div>${channels}</div><div class="download-bottom"><span>功能使用演示数据 · 问卷内容来自公开填写页</span><a href="#overview">重新浏览功能</a></div>`,
    style: `
      .story-landing, .story-footer.story-download { position:relative; display:flex; flex-direction:column; justify-content:center; min-height:calc(100svh - var(--story-header)); padding:52px 5vw; box-sizing:border-box; scroll-snap-align:start; text-align:left; color:var(--story-ink); background:#fff; }
      .story-landing { border-bottom:1px solid var(--story-line); }
      .download-layout { display:grid; grid-template-columns:minmax(0,1fr) minmax(360px,.9fr); align-items:center; gap:clamp(40px,7vw,120px); width:100%; max-width:1380px; margin:auto; }
      .download-eyebrow { margin:0 0 28px; color:var(--story-muted); font-size:14px; letter-spacing:.02em; }
      .download-copy h1, .download-copy h2 { margin:0 0 26px; font-size:clamp(38px,4.8vw,68px); font-weight:550; line-height:1.16; letter-spacing:-.04em; }
      .download-description { margin:0; max-width:430px; color:var(--story-muted); font-size:16px; line-height:1.85; }
      .download-explore { display:inline-flex; align-items:center; gap:22px; margin-top:36px; min-height:44px; font-size:15px; text-decoration:none; color:var(--story-ink); }
      .download-channels { min-width:0; width:100%; }
      .download-heading { display:flex; justify-content:space-between; gap:16px; color:var(--story-muted); font-size:13px; padding-bottom:20px; border-bottom:1px solid var(--story-line); }
      .download-heading span:last-child { font-family:Menlo,monospace; }
      .download-platform { display:flex; align-items:center; justify-content:space-between; gap:20px; padding:26px 0; border-bottom:1px solid var(--story-line); }
      .download-platform :is(h2,h3) { margin:0 0 8px; font-size:22px; font-weight:550; letter-spacing:-.02em; }
      .download-platform p { margin:0; color:var(--story-muted); font-size:13px; line-height:1.6; }
      .download-primary { display:inline-flex; flex-shrink:0; justify-content:center; align-items:center; gap:8px; min-height:46px; padding:0 18px; background:var(--story-ink); color:#fff; border-radius:6px; font-size:14px; text-decoration:none; }
      .download-alternatives, .download-resources { display:flex; flex-wrap:wrap; column-gap:24px; row-gap:8px; font-size:13px; }
      .download-alternatives { margin-top:20px; }
      .download-alternatives a, .download-resources a, .download-bottom a { color:var(--story-ink); text-underline-offset:4px; text-decoration-color:#aaa; line-height:1.9; }
      .download-compatibility { margin:16px 0 24px; font-size:12px; line-height:1.7; color:var(--story-muted); }
      .download-resources { padding-top:20px; border-top:1px solid var(--story-line); }
      .download-bottom { display:flex; justify-content:space-between; gap:20px; width:100%; max-width:1380px; margin:40px auto 0; font-size:12px; line-height:1.8; color:var(--story-muted); }
      .download-primary:hover { background:#373737; }
      @media(max-width:760px) { .story-landing, .story-footer.story-download { padding:32px 24px 24px; } .download-layout { grid-template-columns:minmax(0,1fr); gap:32px; } .download-eyebrow { margin-bottom:18px; } .download-copy h1, .download-copy h2 { font-size:38px; margin-bottom:18px; } .download-description { font-size:14px; line-height:1.7; } .download-explore { margin-top:16px; } .download-heading { padding-bottom:14px; } .download-platform { padding:18px 0; } .download-bottom { margin-top:28px; } }
      @media(max-width:420px) { .story-landing, .story-footer.story-download { padding:28px 18px 20px; } .download-platform { align-items:flex-start; flex-direction:column; gap:12px; } .download-primary { width:100%; box-sizing:border-box; } .download-copy h1, .download-copy h2 { font-size:34px; } .download-bottom { flex-direction:column; gap:6px; } }
      @media(max-height:660px) { .story-landing, .story-footer.story-download { padding-top:28px; padding-bottom:24px; } html.story-ready:has(.story-landing) { scroll-snap-type:y proximity; } }
    `
  };
}));})),((function(scenes){(function prepareExperienceScenes(scenes) {
  const scene=scenes.find(item=>item.id==='workflow-media-cancel');
  if(!scene || scene.experienceRecovery)return scenes;
  const index=scene.steps.findIndex(step=>step.label==='等待材料回读');
  if(index<0)return scenes;
  scene.steps.splice(index,0,
    {kind:'click',label:'展开任务恢复操作',selector:'.transcript-drawer-actions summary'},
    {kind:'click',label:'取消当前整理任务',text:'取消任务',selector:'button',scope:'.transcript-detail-drawer',exact:true},
    {kind:'observe',label:'取消后详情关闭',selector:'.transcript-detail-drawer',absent:true},
    {kind:'click',label:'重新打开录像操作',selector:'.video-more button'},
    {kind:'click',label:'重新查看取消后的任务',text:'查看处理详情',selector:"[role='menuitem']"},
    {kind:'click',label:'展开重新生成操作',selector:'.transcript-drawer-actions summary'},
    {kind:'observe',label:'取消后可以重新生成',text:'重新生成课堂材料',selector:'.transcript-detail-drawer'},
    {kind:'click',label:'重新生成课堂材料',text:'重新生成课堂材料',selector:'button',scope:'.transcript-detail-drawer',exact:true},
    {kind:'observe',label:'提交重试后详情关闭',selector:'.transcript-detail-drawer',absent:true},
    {kind:'click',label:'打开重试后的录像操作',selector:'.video-more button'},
    {kind:'click',label:'回读重新生成的材料',text:'查看处理详情',selector:"[role='menuitem']"},
  );
  scene.name='媒体整理 · 取消与恢复';
  scene.description='取消正在整理的仿真任务，再重新生成并回读字幕与讲义。';
  scene.experienceRecovery=true;
  return scenes;
})(scenes);return (function getScrollModules(scenes) {
  const groups = [
    ["overview", "学习概览", "课程、资料与日程，一个入口就能找到。", "product-overview", ["product-overview", "product-loading"]],
    ["settings", "交大 AI 与语音", "连接交大 AI 与语音，打开学习新方式。", "system-settings-ai", ["product-settings", "system-settings-general", "system-settings-ai"]],
    ["calendar", "日程安排", "连接本机课表，再添一项自己的计划。", "product-calendar-connect", ["product-calendar-connect", "product-calendar", "product-timetable-import"]],
    ["materials", "课程资料", "打开讲义，搜索关键词并定位下一处。", "product-materials", ["product-materials"]],
    ["knowledge", "课程知识库", "搜索知识，再跳到下一处相关段落。", "product-knowledge", ["product-knowledge", "workflow-knowledge-sync", "fixture-content-search", "fixture-knowledge-reader-audit", "fixture-knowledge-results-smoke", "fixture-slide-search-check"]],
    ["assignments", "作业中心", "读清任务要求，准备文件并预演提交。", "system-assignment-file", ["product-assignments", "system-assignment-file", "system-assignment-url"]],
    ["messages", "消息与邮件", "读完课程通知，接着写好一封回复。", "system-mail-send", ["product-messages", "system-mail-send", "fixture-message-center"]],
    ["cloud", "交大云盘", "选好资料，创建分享并复制链接。", "workflow-cloud-share", ["workflow-cloud-share", "product-backup", "workflow-cloud-backup", "fixture-current-term-md", "fixture-markdown-progress"]],
    ["media", "视频与字幕", "播放课程视频，查看字幕与仿真讲义。", "workflow-media-results", ["product-videos", "workflow-media-cancel", "workflow-media-results", "fixture-subtitle-player", "fixture-transcript-reader-audit"]],
    ["assistant", "AI 与作品", "把附件交给 AI，从读取、整理到问卷发布；也可以继续体验聊天与作品。", "survey-story", ["product-ai-chat", "system-ai-artworks", "system-ai-workspace", "fixture-ai-execution", "fixture-aime-execution", "fixture-chat-steering", "fixture-office-output", "fixture-financial-excel"]],
    ["web", "网页与水源", "点开网页，在 AI 右侧继续阅读。", "system-ai-community-sidebar", ["product-campus-web", "system-ai-community-sidebar"]],
    ["mcp", "MCP 接入", "连接学习工具，马上查询课程资料。", "system-ai-mcp", ["system-ai-mcp", "fixture-mcp-config"]],
  ];
  const headlines = {
    overview: "上海交通大学\n学习助手",
    calendar: "课表和计划\n一起安排",
    materials: "课程资料\n打开就能学",
    knowledge: "关键词\n带你找到答案",
    assignments: "作业要求\n读清再提交",
    messages: "课程通知\n读完就能回复",
    cloud: "课程资料\n轻松分享",
    media: "课堂内容\n再听一遍",
    assistant: "从一份附件\n到一份问卷",
    web: "网页和水源\n放进AI右侧",
    mcp: "学习工具\n连接就能查",
    settings: "交大AI和语音\n先连接再体验",
  };
  const used = new Set();
  const modules = groups.map(([id, title, description, preferred, ids]) => {
    const items = scenes.filter(scene => ids.includes(scene.id) || id === "resources" && scene.id.startsWith("resource-"));
    if(id==="assistant")items.unshift({id:"survey-story",name:"附件生成问卷 · 实际流程还原",description:"读取附件、整理题目、保存发布与问卷试看",steps:[],renderer:"dom"});
    for (const item of items) used.add(item.id);
    return {
      id,
      title,
      headline: headlines[id],
      description,
      scene: items.find(item => item.id === preferred)?.id || items[0]?.id,
      scenes: items,
      documentSearch: id === "materials" || id === "knowledge",
      documentAppearance: id === "materials" ? 1 : id === "resources" ? 2 : id === "knowledge" ? 3 : null,
    };
  });
  const final = modules.find(module => module.id === "settings");
  final.scenes.push(...scenes.filter(scene => !used.has(scene.id)));
  return modules.filter(module => module.id !== "resources" && module.scenes.length);
})(scenes);})),(function getScrollPlaybackPlan(scene, module) {
  if (!scene || scene.id === "survey-story") return {sceneId:scene?.id || "survey-story",stepIndices:[],total:0};
  // 金融模型的 D4 核验依赖完整搜索、清空和再次定位；裁掉搜索会留下无法完成的断言。
  // 新增场景也可声明 completeSearch，保留完整的有序依赖链。
  if (scene.id === "fixture-financial-excel" || scene.completeSearch === true) {
    return {sceneId:scene.id,stepIndices:scene.steps.map((_,index)=>index),total:scene.steps.length};
  }
  const searchSelector = /content-search-count|data-search-current|aria-label=["'](?:搜索文档(?:正文)?|下一个匹配|上一个匹配|清除搜索)["']/;
  const inputSelector = /aria-label=["']搜索文档(?:正文)?["']/;
  const nextSelector = /aria-label=["']下一个匹配["']/;
  const resetSelector = /aria-label=["'](?:上一个匹配|清除搜索)["']/;
  const stepIndices = [];
  let started = false, advanced = false, finished = false;
  for (const [index, step] of scene.steps.entries()) {
    const selector = step.selector || "";
    // 分享停在管理结果；系统剪贴板由用户真实点击，不自动触发。
    if(module.id === "cloud" && scene.id === "workflow-cloud-share" && ((step.kind === "click" && ["复制链接","完成"].includes(step.text)) || (step.kind === "observe" && (step.text === "已复制" || step.absent === true && selector === "[role='dialog']")))) continue;
    if (module.id === "web") {
      const closesSidebar = step.kind === "click" && /^button\[aria-label=["']关闭辅助侧栏["']\]$/.test(selector.trim());
      const assertsSidebarClosed = step.kind === "observe" && step.absent === true && /^aside\[aria-label=["']AI 辅助侧栏["']\]$/.test(selector.trim());
      if (closesSidebar || assertsSidebarClosed) continue;
    }
    if (!searchSelector.test(selector)) {
      stepIndices.push(index);
      continue;
    }
    if (!module.documentSearch || finished) continue;
    if (step.kind === "input" && inputSelector.test(selector)) {
      if (started) {finished = true; continue;}
      started = true;
    }
    if (step.kind === "click" && resetSelector.test(selector)) {finished = true; continue;}
    if (step.kind === "click" && nextSelector.test(selector)) {
      if (advanced) {finished = true; continue;}
      advanced = true;
    }
    stepIndices.push(index);
  }
  return {sceneId: scene.id, stepIndices, total: stepIndices.length};
}),(function getScrollShowcaseStyle() {
  return `
    :root {
      --story-header: 72px;
      --story-paper: #fff;
      --story-ink: #171717;
      --story-muted: #6c6c6c;
      --story-line: #1717171a;
      --story-enter: cubic-bezier(.12,.23,.5,1);
    }
    html { scroll-padding-top: var(--story-header); }
    html.story-ready { scroll-snap-type: none; }
    body {
      margin: 0 !important;
      background: var(--story-paper) !important;
      color: var(--story-ink);
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans CJK SC", sans-serif;
    }
    .story-shell { position: relative; }
    .story-header {
      position: sticky; top: 0; z-index: 20; height: var(--story-header);
      display: flex; align-items: center; justify-content: space-between;
      gap: 24px; padding: 0 5vw; box-sizing: border-box;
      background: var(--story-paper); border-bottom: 1px solid var(--story-line);
    }
    .story-brand { display: flex; align-items: center; gap: 12px; flex-shrink: 0; color: var(--story-ink); text-decoration: none; font-size: 16px; font-weight: 600; letter-spacing: -.3px; }
    .story-brand span { font-size: 14px; font-weight: 500; }
    .story-brand b {
      display: inline-grid; place-items: center; width: 30px; height: 30px;
      margin-right: 10px; color: var(--story-paper); background: var(--story-ink);
      border-radius: 50%; font-size: 12px; font-weight: 500;
    }
    .story-menu { position: relative; flex-shrink: 0; }
    .story-menu > summary {
      display: flex; align-items: center; gap: 14px; list-style: none; cursor: pointer;
      padding: 12px 0 12px 14px; font-size: 14px; user-select: none;
    }
    .story-menu > summary::-webkit-details-marker { display: none; }
    .story-menu > summary::after { content: "+"; font-family: Menlo, monospace; font-size: 20px; line-height: 1; }
    .story-menu[open] > summary::after { content: "−"; }
    .story-nav {
      position: absolute; right: 0; top: calc(100% + 8px); z-index: 21;
      display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
      width: min(370px, calc(100vw - 36px)); max-height: calc(100svh - 100px);
      gap: 2px; padding: 12px; box-sizing: border-box; overflow-y: auto;
      border: 1px solid var(--story-line); border-radius: 14px;
      background: var(--story-paper); box-shadow: 0 18px 45px #17171712;
    }
    .story-nav a {
      display: block; padding: 12px; border-radius: 8px;
      color: var(--story-muted); font-size: 14px; line-height: 1.5;
      text-decoration: none; overflow-wrap: anywhere;
      transition: background-color 160ms ease-out, color 160ms ease-out;
    }
    .story-nav a[aria-current] { color: var(--story-paper); background: var(--story-ink); }
    .story-page {
      position: relative; height: calc(100svh - var(--story-header)); min-height: 480px; box-sizing: border-box;
      display: flex; align-items: center; padding: 40px 5vw;
      scroll-margin-top: 0; scroll-snap-align: start;
      border-bottom: 1px solid var(--story-line);
    }
    .story-texture {
      position: absolute; inset: auto auto 12px 4vw; width: min(360px, 38vw);
      height: 150px; z-index: -1; opacity: .42; pointer-events: none; filter: grayscale(1);
    }
    .story-inner {
      display: grid; grid-template-columns: minmax(230px, .82fr) minmax(0, 1.86fr);
      align-items: center; gap: clamp(32px, 4vw, 68px);
      width: 100%; max-width: 1480px; margin: auto; min-width: 0;
      transition: opacity 500ms var(--story-enter);
    }
    .story-enhanced .story-page:not(.is-revealed) .story-inner { opacity: 0; }
    .story-copy { min-width: 0; }
    .story-kicker {
      display: flex; align-items: center; flex-wrap: wrap; gap: 14px;
      font-size: 14px; line-height: 1.5; color: var(--story-muted);
    }
    .story-kicker span { font-family: "SFMono-Regular", Menlo, monospace; font-variant-numeric: tabular-nums; }
    .story-kicker b { color: var(--story-ink); font-weight: 500; }
    .story-copy h1, .story-copy h2 {
      margin: 24px 0; max-width: 460px; font-size: 58px; font-weight: 500;
      line-height: 1.14; letter-spacing: -.045em; overflow-wrap: anywhere;
    }
    .story-letter { display: inline-block; }
    .story-enhanced .story-page:not(.is-revealed) .story-letter { opacity: 0; filter: blur(6px); }
    .story-page.is-revealed .story-letter {
      animation: story-letter-reveal 650ms var(--story-enter) both;
      animation-delay: calc(var(--story-letter-index, var(--i, 0)) * 22ms);
    }
    @keyframes story-letter-reveal { from { opacity: 0; filter: blur(6px); } to { opacity: 1; filter: blur(0); } }
    .story-copy > p { max-width: 360px; margin: 0; color: var(--story-muted); font-size: 16px; line-height: 1.85; }
    .story-local, .story-tags, .story-footnote { display: none; }
    .story-demobox { width: 100%; max-width: min(900px, calc((100svh - var(--story-header) - 114px) * 1.616161)); min-width: 0; position: relative; justify-self: center; }
    .story-windowbar {
      height: 34px; display: flex; align-items: center; gap: 6px;
      padding: 0 14px; box-sizing: border-box; background: #fff;
      border: 1px solid var(--story-line); border-bottom: 0; border-radius: 14px 14px 0 0;
    }
    .story-windowbar i { width: 6px; height: 6px; border-radius: 50%; background: #d3d3d3; }
    .story-windowbar span { margin: auto; padding-right: 30px; font-size: 13px; color: var(--story-muted); }
    .story-windowbar em { display: none; }
    .story-preview {
      position: relative; width: 100%; aspect-ratio: 1280 / 792;
      overflow: hidden; box-sizing: border-box; background: #fff;
      border: 1px solid var(--story-line); border-radius: 0 0 13px 13px;
      box-shadow: 0 20px 55px #1717170b;
    }
    .story-wait {
      position: absolute; inset: 0; display: flex; flex-direction: column;
      align-items: center; justify-content: center; gap: 12px;
      padding: 24px; box-sizing: border-box; text-align: center; background: #fff;
      color: var(--story-muted);
    }
    .story-wait strong { font-size: 18px; color: var(--story-ink); font-weight: 500; }
    .story-wait span { max-width: 380px; font-size: 14px; line-height: 1.7; }
    .story-page.is-current .story-wait { visibility: hidden; }
    .story-shell button {
      box-sizing:border-box; font:inherit; border:0; border-radius:6px;
      background:transparent; color:var(--story-ink); cursor:pointer; min-width:36px; min-height:36px;
    }
    .story-shell button:disabled { opacity:.3; cursor:default; }
    .story-shell :focus-visible { outline:2px solid #5c5c5c; outline-offset:3px; }
    .story-pagination { display:flex;align-items:center;gap:10px;margin-left:auto; }
    .story-position { min-width:56px;font:12px Menlo,monospace;white-space:nowrap;color:var(--story-muted); }
    .story-status { position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%); }
    .story-next { display: inline-flex; align-items: center; gap: 14px; margin-top: 30px; color: var(--story-ink); font-size: 14px; text-decoration: none; }
    .story-next svg { width: 17px; height: 17px; }
    .story-footer { scroll-margin-top: 0; scroll-snap-align: start; min-height:calc(100svh - var(--story-header)); display: flex; flex-direction:column; align-items:center; justify-content:center; padding: 72px 5vw; box-sizing: border-box; font-size: 14px; line-height: 1.6; color: var(--story-muted); text-align: center; }
    .story-footer > p { max-width: 650px; margin: 0; font-size: 32px; font-weight: 500; line-height: 1.35; letter-spacing: -.035em; color: var(--story-ink); overflow-wrap: anywhere; }
    .story-end-action {
      display: inline-flex; align-items: center; justify-content: center;
      min-height: 48px; max-width: 100%; padding: 13px 24px; margin-top: 24px;
      box-sizing: border-box; border: 1px solid var(--story-ink); border-radius: 9px;
      background: var(--story-ink); color: #fff; font-size: 16px; line-height: 1.35;
      text-decoration: none; text-align: center; overflow-wrap: anywhere;
      cursor: pointer; touch-action: manipulation;
      transition: background-color 160ms ease-out, transform 120ms ease-out;
    }
    .story-end-action:active { transform: scale(.98); }
    .story-footer > small { display: block; max-width: 100%; margin-top: 20px; font-size: 14px; line-height: 1.7; overflow-wrap: anywhere; }
    .story-live {
      --story-base: 1280px; position: absolute; z-index: 3; overflow: hidden;
      border-radius: 0 0 12px 12px; background: #fff; pointer-events: auto;
    }
    .story-live[data-manual="true"] { pointer-events: auto; }
    .story-live[hidden] { display: none; }
    .story-live #root { width: var(--story-base); height: var(--story-preview-height, 792px); transform-origin: 0 0; }
    .story-live .gallery { padding: 0 !important; margin: 0 !important; width: var(--story-base); max-width: none !important; background: #fff; }
    .story-live .gallery-layout { display: block !important; padding: 0 !important; margin: 0 !important; }
    .story-live .gallery-workspace { padding: 0 !important; margin: 0 !important; border: 0 !important; border-radius: 0 !important; }
    .story-live .gallery-stage, .story-live .gallery-extent, .story-live .gallery-viewport, .story-live iframe.gallery-frame { height: var(--story-preview-height, 792px) !important; }
    .story-live .gallery-stage { min-height: 0 !important; margin: 0 !important; border: 0 !important; border-radius: 0 !important; overflow: hidden !important; }
    .story-live .gallery-header, .story-live .gallery-local, .story-live .gallery-local-empty,
    .story-live .gallery-originals, .story-live .gallery-directory, .story-live .gallery-toolbar,
    .story-live .gallery-playback, .story-live .gallery-steps, .story-live .gallery-source { display: none !important; }
    @media (hover: hover) and (pointer: fine) {
      .story-shell button:not(:disabled):hover { background: #17171709; }
      .story-nav a:not([aria-current]):hover { background: #17171708; color: var(--story-ink); }
      .story-end-action:hover { background: #373737; }
    }
    @media (max-width: 1200px) and (min-width: 761px) {
      .story-inner { grid-template-columns: minmax(220px, .8fr) minmax(0, 1.75fr); gap: 28px; }
      .story-copy h1, .story-copy h2 { font-size: 48px; }
    }
    @media (max-width: 760px) {
      :root { --story-header: 60px; }
      html.story-ready { scroll-snap-type: none; }
      .story-header { height: var(--story-header); padding: 0 24px; }
      .story-page { height:auto; min-height:calc(100svh - var(--story-header)); padding:16px 24px; scroll-margin-top:0; }
      .story-inner { grid-template-columns: minmax(0, 1fr); max-width: 760px; gap: 16px; }
      .story-kicker { font-size: 12px; margin-bottom: 12px; }
      .story-copy h1, .story-copy h2 { max-width: 650px; font-size: 30px; line-height: 1.1; margin: 0 0 12px; }
      .story-copy > p { max-width: 600px; font-size: 14px; line-height: 1.5; margin-bottom: 12px; }
      .story-demobox { max-width:760px; }
      .story-copy .story-next { margin-top:0; font-size: 14px; }
      .story-texture { width: 250px; height: 100px; opacity: .3; }
    }
    @media (max-width: 480px) {
      .story-header { padding: 0 18px; gap: 12px; }
      .story-brand { font-size: 14px; gap:6px; }
      .story-pagination { gap:0; }
      .story-position { min-width:48px;font-size:11px; }
      .story-menu > summary { gap:6px;font-size:12px;padding-left:4px; }
      .story-brand b { width: 26px; height: 26px; margin-right: 8px; }
      .story-page { padding: 16px 18px; }
      .story-copy h1, .story-copy h2 { letter-spacing: -.035em; }
      .story-windowbar { height: 30px; padding: 0 12px; }
      .story-footer { padding: 48px 18px; }
      .story-footer > p { font-size: 28px; }
    }
    @media (max-width: 360px) {
      .story-header { padding: 0 12px; gap: 6px; }
      .story-brand { flex-direction: column; align-items: flex-start; gap: 0; line-height: 1.25; }
      .story-menu > summary { gap: 4px; padding-left: 0; }
    }
    @media (max-height: 560px) { html.story-ready { scroll-snap-type:none; } .story-page { height:auto; min-height:calc(100svh - var(--story-header)); } .story-demobox { max-width:900px; } }
    @media (prefers-reduced-motion: reduce) {
      html { scroll-behavior: auto; }
      .story-inner, .story-letter, .story-live, .story-shell button, .story-nav a, .story-end-action { animation: none !important; transition: none !important; }
      .story-enhanced .story-page:not(.is-revealed) .story-inner,
      .story-enhanced .story-page:not(.is-revealed) .story-letter { opacity: 1; filter: none; }
      .story-texture { display: none; }
      .story-shell button:active, .story-end-action:active { transform: none; }
    }
  `;
}),{"ok":true,"capturedAt":"2026-12-15T00:00:00Z","source":"合成社区阅读演示，内容不是原帖引用","query":"高数复习","topics":[{"topic_id":264946,"title":"高数复习方法 · 演示话题","author":"演示同学","created_at":"2026-12-15T00:00:00Z","posts_count":2,"url":"https://shuiyuan.sjtu.edu.cn/t/264946","excerpt":"公开合成阅读示例"},{"topic_id":225954,"title":"线代复习方法 · 演示话题","author":"演示同学","created_at":"2026-12-15T00:00:00Z","posts_count":2,"url":"https://shuiyuan.sjtu.edu.cn/t/225954","excerpt":"公开合成阅读示例"}],"reads":[{"topic":{"topic_id":264946,"title":"高数复习方法 · 演示话题","author":"演示同学","created_at":"2026-12-15T00:00:00Z","posts_count":2,"url":"https://shuiyuan.sjtu.edu.cn/t/264946","excerpt":"公开合成阅读示例"},"posts":[{"post_id":26494601,"post_number":1,"author":"演示回复","created_at":"2026-12-15T00:00:00Z","text":"演示内容：先整理高数定义和公式，再独立完成例题。","url":"https://shuiyuan.sjtu.edu.cn/t/264946/1"},{"post_id":26494630,"post_number":30,"author":"演示回复","created_at":"2026-12-15T00:00:00Z","text":"演示内容：错题分组记录，每次复习核对步骤与条件。","url":"https://shuiyuan.sjtu.edu.cn/t/264946/30"}]},{"topic":{"topic_id":225954,"title":"线代复习方法 · 演示话题","author":"演示同学","created_at":"2026-12-15T00:00:00Z","posts_count":2,"url":"https://shuiyuan.sjtu.edu.cn/t/225954","excerpt":"公开合成阅读示例"},"posts":[{"post_id":22595401,"post_number":1,"author":"演示回复","created_at":"2026-12-15T00:00:00Z","text":"演示内容：复习线代时先核对概念，再比较不同解法。","url":"https://shuiyuan.sjtu.edu.cn/t/225954/1"},{"post_id":22595402,"post_number":2,"author":"演示回复","created_at":"2026-12-15T00:00:00Z","text":"演示内容：把不理解的定义记到笔记里。","url":"https://shuiyuan.sjtu.edu.cn/t/225954/2"}]}]});
