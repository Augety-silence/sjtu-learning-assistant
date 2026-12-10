export {getScrollModules} from "./product_gallery_scroll_content.mjs";

/** 此函数会序列化进单文件；依赖全部通过参数或本机 Gallery 提供。 */
export function mountScrollShowcase(moduleFactory, playbackFactory, styleFactory) {
  document.title = "上海交通大学学习助手 · 向下探索功能";
  const root = document.getElementById("root");
  if (!root) return;
  const style = document.createElement("style");
  style.textContent = styleFactory();
  document.head.append(style);
  const shell = document.createElement("main");
  shell.className = "story-shell";
  shell.innerHTML = '<header class="story-header"><a class="story-brand" href="#overview">SJTU<span>学习助手</span></a><details class="story-menu"><summary>功能目录</summary><nav class="story-nav" aria-label="功能模块"></nav></details></header><div class="story-pages"><p role="status" style="padding:50px">正在准备本机功能演示…</p></div><footer class="story-footer">AI 与写操作为演示仿真</footer>';
  document.body.prepend(shell);
  const live = document.createElement("div");
  live.className = "story-live";
  live.hidden = true;
  live.inert = true;
  live.append(root);
  document.body.append(live);
  const close = document.createElement("button");
  close.className = "story-close";
  close.textContent = "收起 ×";
  close.hidden = true;
  document.body.append(close);
  let modules = [], active = null, sequence = 0, timer = 0, readyTimer = 0, observer, resizer, closed = false, expanded = false, baseWidth = 1280, frameDocument = null, lastFocus = null, manualCleanup = () => {};
  const states = new Map();
  let textureFrame=0;
  const point={x:0,y:0};
  const api = () => window.__SJTU_GALLERY__;
  const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function setStatus(module, value, text) {
    const state = states.get(module.id);
    state.status = value;
    state.statusNode.dataset.state = value;
    state.statusNode.textContent = text;
    state.errorNode.hidden = value !== "failed";
    state.errorNode.textContent = value === "failed" ? text : "";
  }
  function updateRecords(module, records) {
    const state = states.get(module.id);
    state.records = records;
    const passed = records.filter(row => row.status === "passed").length;
    const scene = api()?.scenes.find(scene => scene.id === state.scene);
    const total = scene ? playbackFactory(scene,module).total : 0;
    state.progress.style.width = "100%";
    state.progress.style.transform = `scaleX(${total ? passed / total : 0})`;
    state.recordSummary.textContent = `操作前 → 操作后 · ${passed} / ${total} 步`;
    const list = document.createElement("ol");
    for (const row of records) {
      const item = document.createElement("li");
      item.dataset.state = row.status;
      item.textContent = (row.status === "passed" ? "✓ " : row.status === "failed" ? "! " : "· ") + row.label;
      if (row.before) {const before = document.createElement("p"); before.textContent = "操作前：" + row.before; item.append(before);}
      if (row.after || row.detail) { const text = document.createElement("p"); text.textContent = "操作后：" + (row.after || row.detail); item.append(text); }
      list.append(item);
    }
    state.recordList.replaceChildren(list);
  }
  function align() {
    if (!active || closed) return;
    const slot = states.get(active.id).slot;
    const box = slot.getBoundingClientRect();
    if (expanded) {
      const width = live.clientWidth || baseWidth;
      const factor = Math.min(1, width / baseWidth);
      live.style.setProperty("--story-height", Math.floor((live.clientHeight || 900) / factor) + "px");
      root.style.transform = `scale(${factor})`;
    } else {
      live.style.removeProperty("--story-height");
      live.style.left = box.left + window.scrollX + "px";
      live.style.top = box.top + window.scrollY + "px";
      live.style.width = box.width + "px";
      live.style.height = box.height + "px";
      root.style.transform = `scale(${box.width / 1280})`;
    }
  }
  function halt(reason = "已暂停 · 点击重播会从头开始", retain = true) {
    const keepLoading = retain && active && states.get(active.id).status === "loading" && !closed;
    if (keepLoading) states.get(active.id).manualRequested = true;
    else {sequence++; clearTimeout(readyTimer);}
    api()?.pause();
    cancelAnimationFrame(textureFrame);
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
        state.waitText.textContent = state.status === "complete" ? "本模块已演示完成；滚回这里将重新开始。" : "离开时已暂停；滚回这里可重新播放，也可亲自操作。";
        active = null;
        live.hidden = true;
        live.inert = true;
        manualCleanup();
        manualCleanup = () => {};
      }
    }
  }
  function exitExpanded() {
    expanded = false;
    live.classList.remove("is-expanded");
    document.body.classList.remove("story-open");
    close.hidden = true;
    shell.inert = false;
    live.removeAttribute("role");
    live.removeAttribute("aria-modal");
    setBaseWidth(1280);
    align();
    arbitrate();
    lastFocus?.focus({preventScroll: true});
  }
  close.addEventListener("click", exitExpanded);
  function setBaseWidth(width) {
    baseWidth = width;
    live.style.setProperty("--story-base", width + "px");
    const control = root.querySelector(".gallery-toolbar select");
    if (control) {control.value = String(width); control.dispatchEvent(new Event("change", {bubbles: true}));}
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
      const knownDialogs = new WeakSet(current.querySelectorAll("[role=dialog],[role=alertdialog]"));
      const dialogs = new current.defaultView.MutationObserver(() => {
        if (!expanded || !active || frameDocument !== doc) return;
        for (const dialog of current.querySelectorAll("[role=dialog],[role=alertdialog]")) {
          if (knownDialogs.has(dialog)) continue;
          const box = dialog.getBoundingClientRect();
          if (!box.width || !box.height) continue;
          knownDialogs.add(dialog);
          live.scrollTo({top:0,left:0,behavior:"instant"});
        }
      });
      dialogs.observe(current.body, {childList:true,subtree:true});
      listeners.push(() => dialogs.disconnect());
      for (const child of current.querySelectorAll("iframe")) try { if (child.contentDocument) visit(child.contentDocument); } catch { /* 原组件显示来源失败。 */ }
    }
    visit(doc);
    manualCleanup = () => listeners.forEach(remove => remove());
  }
  async function play(module, token) {
    const state = states.get(module.id);
    if (closed || active !== module || token !== sequence || document.hidden) return;
    live.dataset.manual = "false";
    live.inert = true;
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
      else if (results.some(row => row.status === "failed")) setStatus(module, "failed", "此流程未完成 · 展开记录查看原因，点击重播重试");
      else setStatus(module, "paused", "演示已暂停 · 点击重播会从头开始");
    } catch (error) {
      if (active === module && token === sequence) setStatus(module, "failed", "演示失败：" + String(error.message || error));
    }
  }
  function activate(module, autoplay, force = false) {
    if (closed || document.hidden || expanded || active === module && !force) return;
    halt("滚离模块，演示已暂停", false);
    active = module;
    const state = states.get(module.id);
    autoplay ??= !reduced() && !state.manualRequested;
    state.manualRequested = !autoplay;
    const token = ++sequence;
    state.page.classList.add("is-current", "is-revealed");
    if(module.id==="overview") paintTexture();
    document.querySelectorAll(".story-nav a").forEach(link => {if (link.hash === "#" + module.id) link.setAttribute("aria-current", "page"); else link.removeAttribute("aria-current");});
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
      } else if (performance.now() - started > 18000) setStatus(module, "failed", "当前预览启动超时 · 点击重播重新打开，其他模块仍可继续");
      else readyTimer = setTimeout(check, 80);
    }
    readyTimer = setTimeout(check, 40);
  }
  function arbitrate() {
    if (expanded || closed || document.hidden || !modules.length) return;
    let candidate = null, best = -Infinity;
    for (const module of modules) {
      const state = states.get(module.id), box = state.slot.getBoundingClientRect();
      const visible = Math.max(0, Math.min(box.bottom, innerHeight - 25) - Math.max(box.top, 70));
      const ratio = visible / Math.min(box.height, innerHeight - 95);
      const distance = Math.abs((box.top + box.bottom) / 2 - innerHeight * .55) / innerHeight;
      const score = ratio - distance * .3 + (active === module ? .14 : 0);
      if (ratio >= .42 && score > best) {candidate = module; best = score;}
    }
    if (candidate) activate(candidate);
    else if (active) halt("滚离模块，演示已暂停", false);
  }
  function navigate(id) {
    const module = modules.find(item => item.id === id);
    if (!module) return;
    if (expanded) exitExpanded();
    states.get(id).page.scrollIntoView({block: "start", behavior: "instant"});
  }
  function createContent() {
    const content = shell.querySelector(".story-pages");
    content.replaceChildren();
    modules = moduleFactory(api().scenes);

    for (const [index, module] of modules.entries()) {
      const section = document.createElement("section");
      section.id = module.id;
      section.className = "story-page";
      section.dataset.module = module.id;
      section.innerHTML = `<div class="story-inner"><div class="story-copy"><div class="story-kicker"><span>${String(index+1).padStart(2,"0")}</span><b></b></div><${index?"h2":"h1"}></${index?"h2":"h1"}><p></p><a class="story-next">下一个功能 <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M12 4v16m-6-6 6 6 6-6"/></svg></a></div><div class="story-demobox"><div class="story-windowbar"><i></i><i></i><i></i><span></span></div><div class="story-preview"><div class="story-wait"><strong></strong><span>进入后开始演示</span></div></div><div class="story-controls"><button class="primary" data-action="replay">重播</button><button data-action="pause">暂停</button><button data-action="manual">亲自操作</button><button data-action="expand">放大</button><details class="story-flow"><summary>更多流程</summary><div class="story-flow-content"><select aria-label="选择流程"></select><details class="story-records"><summary>操作记录</summary><div></div></details></div></details><span class="story-status" role="status">等待开始</span></div><div class="story-progress"><i style="transform:scaleX(0)"></i></div></div></div>`;
      section.setAttribute("aria-label", module.title);
      const errorNode = document.createElement("p");
      errorNode.setAttribute("role", "alert");
      errorNode.hidden = true;
      errorNode.style.cssText = "position:absolute;bottom:0;left:0;right:0;z-index:5;background:#fff2ed;color:#9d2738;padding:14px;font-size:12px;line-height:1.7;margin:0;pointer-events:none";
      section.querySelector(".story-preview").append(errorNode);
      section.querySelector(".story-kicker b").remove();
      const heading=section.querySelector("h1,h2");heading.setAttribute("aria-label",module.headline);
      for(const [letterIndex,letter] of Array.from(module.headline).entries()){const part=document.createElement("span");part.className="story-letter";part.textContent=letter;part.style.setProperty("--story-letter-index",letterIndex);part.setAttribute("aria-hidden","true");heading.append(part);}
      if(index===0){const texture=document.createElement("canvas");texture.className="story-texture";texture.width=640;texture.height=280;texture.setAttribute("aria-hidden","true");section.querySelector(".story-copy").append(texture);}
      section.querySelector(".story-copy>p").textContent = module.description;
      section.querySelector(".story-windowbar span").textContent = module.title;
      section.querySelector(".story-wait strong").textContent = module.title;
      const next = section.querySelector(".story-next");
      next.href = index + 1 < modules.length ? "#" + modules[index + 1].id : "#overview";
      const select = section.querySelector("select");
      select.setAttribute("aria-label", module.title + " · 选择流程");
      for (const scene of module.scenes) {const option = document.createElement("option"); option.value = scene.id; option.textContent = scene.name; select.append(option);}
      select.value = module.scene;
      states.set(module.id, {page: section, slot: section.querySelector(".story-preview"), scene: module.scene, records: [], status: "waiting", manualRequested: false, statusNode: section.querySelector(".story-status"), errorNode, progress: section.querySelector(".story-progress i"), recordSummary: section.querySelector(".story-records>summary"), recordList: section.querySelector(".story-records>div"), waitText: section.querySelector(".story-wait span")});
      section.querySelector("[data-action=replay]").addEventListener("click", () => {if (active !== module) navigate(module.id); activate(module, true, true);});
      section.querySelector("[data-action=pause]").addEventListener("click", () => {if (active === module) halt();});
      section.querySelector("[data-action=manual]").addEventListener("click", () => {
        states.get(module.id).manualRequested = true;
        if (active !== module) {navigate(module.id); activate(module, false, true);} else {halt("已交给你操作 · 点击重播会从头开始"); live.dataset.manual = "true"; live.inert = !frameDocument;}
      });
      section.querySelector("[data-action=expand]").addEventListener("click", event => {
        states.get(module.id).manualRequested = true;
        if (active !== module) activate(module, false, true);
        halt("已放大 · 可亲自操作，收起后继续翻页");
        lastFocus = event.currentTarget;
        expanded = true;
        setBaseWidth(innerWidth < 600 ? 390 : 1280);
        live.dataset.manual = "true";
        live.inert = !frameDocument;
        live.classList.add("is-expanded");
        document.body.classList.add("story-open");
        shell.inert = true;
        live.setAttribute("role", "dialog");
        live.setAttribute("aria-modal", "true");
        live.setAttribute("aria-label", module.title + " · 应用预览");
        close.hidden = false;
        align();
        live.scrollTo({top:0,left:0,behavior:"instant"});
        close.focus();
      });
      select.addEventListener("change", () => {states.get(module.id).scene = select.value; activate(module, !reduced(), true);});
      content.append(section);
      const link = document.createElement("a"); link.href = "#" + module.id; link.textContent = module.title; shell.querySelector("nav").append(link);
    }
    shell.classList.add("story-enhanced");
    observer = new IntersectionObserver(entries => {
      for (const entry of entries) if (entry.isIntersecting) entry.target.closest(".story-page").classList.add("is-revealed");
      arbitrate();
    }, {rootMargin: "-10% 0px -10% 0px", threshold: [0,.2,.4,.6,.8,1]});
    resizer = new ResizeObserver(() => {align(); arbitrate();});
    for (const state of states.values()) {observer.observe(state.slot); resizer.observe(state.slot);}
    shell.addEventListener("click", event => {const link = event.target.closest('a[href^="#"]'); if (link) {event.preventDefault(); navigate(link.hash.slice(1)); shell.querySelector(".story-menu").open=false;}});
    timer = setInterval(() => {if (active && states.get(active.id).status === "playing") updateRecords(active, api()?.snapshot().steps || []);},250);
    const requested = location.hash.slice(1);
    if (modules.some(module => module.id === requested)) navigate(requested);
    else {states.get(modules[0].id).page.classList.add("is-revealed"); arbitrate();}
    window.__SJTU_SCROLL_SHOWCASE__ = {
      modules: modules.map(module => ({id:module.id,title:module.title,scene:module.scene,scenes:module.scenes.map(scene=>scene.id)})),
      plan: (id,sceneId) => {const module=modules.find(item=>item.id===id);return module ? playbackFactory(api().scenes.find(scene=>scene.id===(sceneId||states.get(id).scene)),module) : null;},
      snapshot: () => ({plannedStepCount:active ? playbackFactory(api().scenes.find(scene=>scene.id===states.get(active.id).scene),active).total : 0,active:active?.id || null, scene:active ? states.get(active.id).scene : null, status:active ? states.get(active.id).status : "paused", expanded, sequence, previewDocumentReady:!!frameDocument && frameDocument === root.querySelector("iframe.gallery-frame")?.contentDocument && Boolean(api()?.snapshot().ready), gallery:api()?.snapshot(), states:modules.map(module=>({id:module.id,scene:states.get(module.id).scene,status:states.get(module.id).status,steps:states.get(module.id).records})), instances:document.querySelectorAll("iframe.gallery-frame").length}),
      navigate, pause:() => halt(), cleanup,
    };
  }
  function paintTexture() {
    cancelAnimationFrame(textureFrame);
    const canvas=shell.querySelector("canvas.story-texture");
    if(!canvas||!window.CanvasRenderingContext2D||reduced())return;
    const context=canvas.getContext("2d");if(!context)return;
    let last=0;
    const draw=time=>{
      if(closed||active?.id!=="overview"||document.hidden||reduced())return;
      if(time-last>45){last=time;context.clearRect(0,0,640,280);context.font="11px monospace";
        for(let y=0;y<24;y++)for(let x=0;x<57;x++){
          const nx=(x-28)/29,ny=(y-13)/14;
          const curve=Math.sin(nx*3.2+ny*1.4+time*.00006)*.2;
          const distance=nx*nx+Math.pow(ny-curve,2);
          if(distance>.95)continue;
          const lift=Math.max(0,1-Math.hypot(x/57-point.x,y/24-point.y)*2);
          context.fillStyle=`rgba(18,18,21,${(.02+(1-distance)*.12+lift*.07).toFixed(3)})`;
          context.fillText("·:01+"[(x*7+y*3)%5],x*11,y*11+11);
        }
      }
      textureFrame=requestAnimationFrame(draw);
    };textureFrame=requestAnimationFrame(draw);
  }
  function texturePointer(event){const box=shell.querySelector("canvas.story-texture")?.getBoundingClientRect();if(box){point.x=(event.clientX-box.left)/box.width;point.y=(event.clientY-box.top)/box.height;}}
  window.addEventListener("pointermove",texturePointer,{passive:true});
  function visibility() {if (document.hidden) halt("窗口进入后台，动画已暂停");}
  function keydown(event) {if (event.key === "Escape" && expanded && event.target === close) {event.preventDefault();exitExpanded();}}
  document.addEventListener("visibilitychange",visibility);
  document.addEventListener("keydown",keydown);
  function cleanup() {closed=true;halt();clearInterval(timer);clearTimeout(readyTimer);clearTimeout(startupTimer);observer?.disconnect();resizer?.disconnect();manualCleanup();document.removeEventListener("visibilitychange",visibility);document.removeEventListener("keydown",keydown);window.removeEventListener("pagehide",cleanup);window.removeEventListener("pointermove",texturePointer);cancelAnimationFrame(textureFrame);}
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
