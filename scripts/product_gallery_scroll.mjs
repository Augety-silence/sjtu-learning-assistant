export {getScrollModules} from "./product_gallery_scroll_content.mjs";

/** 此函数会序列化进单文件；依赖全部通过参数或本机 Gallery 提供。 */
export function mountScrollShowcase(moduleFactory, playbackFactory, styleFactory, landingFactory = null) {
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
    live.style.left = box.left + window.scrollX + "px";
    live.style.top = box.top + window.scrollY + "px";
    live.style.width = box.width + "px";
    live.style.height = box.height + "px";
    root.style.transform = `scale(${box.width / 1280})`;
  }

  function halt(reason = "已暂停 · 可继续操作当前页面", retain = true) {
    const keepLoading = retain && active && states.get(active.id).status === "loading" && !closed;
    if (keepLoading) states.get(active.id).manualRequested = true;
    else {sequence++; clearTimeout(readyTimer);}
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
    halt("滚离模块，演示已暂停", false);
    active = module;
    currentPage = module.id;
    const state = states.get(module.id);
    autoplay ??= !reduced() && !state.manualRequested;
    state.manualRequested = !autoplay;
    const token = ++sequence;
    state.page.classList.add("is-current", "is-revealed");
    document.querySelectorAll(".story-nav a").forEach(link => {if (link.hash === "#" + module.id) link.setAttribute("aria-current", "page"); else link.removeAttribute("aria-current");});
    shell.querySelector(".story-position").textContent = String(modules.indexOf(module)+(landing ? 2 : 1)).padStart(2,"0") + " / " + (modules.length + (landing ? 2 : 0));
    shell.querySelector(".story-page-prev").disabled = !landing && modules.indexOf(module) === 0;
    shell.querySelector(".story-page-next").disabled = false;
    live.hidden = false;
    live.inert = true;
    live.dataset.manual = String(!autoplay);
    align();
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
  function arbitrate() {
    if (closed || document.hidden || !modules.length) return;
    const header = shell.querySelector(".story-header").getBoundingClientRect().height || (innerWidth <= 900 ? 60 : 72);
    if(navigationTarget) {const target=navigationTarget==="story-end"?shell.querySelector(".story-footer"):navigationTarget==="welcome"?shell.querySelector(".story-landing"):states.get(navigationTarget)?.page;if(target && Math.abs(target.getBoundingClientRect().top-header)>3)return;navigationTarget=null;}
    if (landing) {
      const welcome = shell.querySelector(".story-landing").getBoundingClientRect();
      if (welcome.bottom > header + (innerHeight-header)*.55) {showLanding("welcome"); return;}
    }
    const end = shell.querySelector(".story-footer").getBoundingClientRect();
    if (end.top < header + (innerHeight-header)*.35) { if (landing) {showLanding("story-end"); return;} if(active) halt("已到页尾",false); shell.querySelector(".story-position").textContent="完成"; shell.querySelector(".story-page-next").disabled=true; shell.querySelector(".story-page-prev").disabled=false; return; }
    let candidate = null, best = -Infinity;
    for (const module of modules) {
      const state = states.get(module.id), box = state.slot.getBoundingClientRect();
      const visible = Math.max(0, Math.min(box.bottom, innerHeight - 25) - Math.max(box.top, header));
      const ratio = visible / Math.min(box.height, innerHeight - header - 25);
      const distance = Math.abs((box.top + box.bottom) / 2 - (innerHeight + header) / 2) / innerHeight;
      const score = ratio - distance * .3 + (active === module ? .14 : 0);
      if (ratio >= .42 && score > best) {candidate = module; best = score;}
    }
    if (candidate) activate(candidate);
    else if (active) halt("滚离模块，演示已暂停", false);
  }
  function showLanding(id) {
    if (active) halt("已离开功能展示", false);
    currentPage = id; live.hidden = true; live.inert = true; frameDocument = null;
    shell.querySelector(".story-position").textContent = (id === "welcome" ? "01" : String(modules.length+2).padStart(2,"0")) + " / " + (modules.length+2);
    shell.querySelector(".story-page-prev").disabled = id === "welcome";
    shell.querySelector(".story-page-next").disabled = id === "story-end";
    shell.querySelectorAll(".story-nav a").forEach(link => {if(link.hash === "#"+id)link.setAttribute("aria-current","page");else link.removeAttribute("aria-current");});
  }
  function navigate(id) {
    const target = id === "story-end" ? shell.querySelector(".story-footer") : id === "welcome" && landing ? shell.querySelector(".story-landing") : states.get(id)?.page;
    if (!target || closed) return;
    navigationTarget=id;
    if(active && active.id!==id)halt("切换模块，已停止旧操作",false);
    target.scrollIntoView({block:"start",behavior:reduced()?"instant":"smooth"});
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
      arbitrate();
    }, {rootMargin: "-10% 0px -10% 0px", threshold: [0,.2,.4,.6,.8,1]});
    resizer = new ResizeObserver(() => {
      // 窗口几何变化可能先由 ResizeObserver 报告，先锁当前页再判断可见模块。
      if (innerWidth !== viewportWidth || innerHeight !== viewportHeight) {onResize(); return;}
      align(); arbitrate();
    });
    for (const state of states.values()) {observer.observe(state.slot); resizer.observe(state.slot);}
    shell.addEventListener("click", event => {const link = event.target.closest('a[href^="#"]'); if (link) {event.preventDefault(); navigate(link.hash.slice(1)); closeMenu(Boolean(link.closest(".story-menu")));}});
    timer = setInterval(() => {if (active && states.get(active.id).status === "playing") updateRecords(active, api()?.snapshot().steps || []);},250);
    shell.querySelector(".story-page-prev").addEventListener("click",()=>nextPage(-1));
    shell.querySelector(".story-page-next").addEventListener("click",()=>nextPage(1));
    const requested = location.hash.slice(1);
    if (modules.some(module => module.id === requested) || landing && ["welcome","story-end"].includes(requested)) navigate(requested);
    else {states.get(modules[0].id).page.classList.add("is-revealed"); arbitrate();}
    window.__SJTU_SCROLL_SHOWCASE__ = {
      modules: modules.map(module => ({id:module.id,title:module.title,scene:module.scene,scenes:module.scenes.map(scene=>scene.id)})),
      plan: (id,sceneId) => {const module=modules.find(item=>item.id===id);return module ? playbackFactory(api().scenes.find(scene=>scene.id===(sceneId||states.get(id).scene)),module) : null;},
      snapshot: () => ({page:active?.id || currentPage,totalPages:modules.length+(landing?2:0),plannedStepCount:active ? playbackFactory(api().scenes.find(scene=>scene.id===states.get(active.id).scene),active).total : 0,active:active?.id || null, scene:active ? states.get(active.id).scene : null, status:active ? states.get(active.id).status : "paused", expanded:false, sequence, previewDocumentReady:!!frameDocument && frameDocument === root.querySelector("iframe.gallery-frame")?.contentDocument && Boolean(api()?.snapshot().ready), gallery:api()?.snapshot(), states:modules.map(module=>({id:module.id,scene:states.get(module.id).scene,status:states.get(module.id).status,steps:states.get(module.id).records})), instances:document.querySelectorAll("iframe.gallery-frame").length}),
      navigate, pause:() => halt(), select:(id,sceneId,autoplay=true)=>{const module=modules.find(item=>item.id===id);if(!module?.scenes.some(scene=>scene.id===sceneId))return false;states.get(id).scene=sceneId;activate(module,autoplay,true);return true;}, cleanup,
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
    viewportWidth = innerWidth; viewportHeight = innerHeight;
    if (active) navigate(active.id);
    else if (landing && currentPage) navigate(currentPage);
    onScroll();
  }
  function interruptNavigation(){navigationTarget=null;}
  window.addEventListener("scroll",onScroll,{passive:true});
  window.addEventListener("resize",onResize,{passive:true});
  window.addEventListener("wheel",interruptNavigation,{passive:true});
  window.addEventListener("touchstart",interruptNavigation,{passive:true});
  document.addEventListener("visibilitychange",visibility);
  document.addEventListener("keydown",keydown);
  document.addEventListener("pointerdown",dismissMenu);
  function cleanup() {closed=true;halt();cancelAnimationFrame(scrollFrame);window.removeEventListener("scroll",onScroll);window.removeEventListener("resize",onResize);window.removeEventListener("wheel",interruptNavigation);window.removeEventListener("touchstart",interruptNavigation);navigationTarget=null;clearInterval(timer);clearTimeout(readyTimer);clearTimeout(startupTimer);observer?.disconnect();resizer?.disconnect();manualCleanup();document.removeEventListener("visibilitychange",visibility);document.removeEventListener("keydown",keydown);document.removeEventListener("pointerdown",dismissMenu);document.documentElement.classList.remove("story-ready");window.removeEventListener("pagehide",cleanup);}
  window.addEventListener("pagehide",cleanup,{once:true});
  const started = performance.now();
  let startupTimer;
  function start() {
    if (closed) return;
    if (api()) createContent();
    else if (performance.now()-started>18000) shell.querySelector(".story-pages").innerHTML='<p role="alert" style="padding:50px">本机功能演示未能启动，请重新打开本文件。应用资源与错误反馈保留在预览区域。</p>';
    else startupTimer=setTimeout(start,80);
  }
  start();
}
