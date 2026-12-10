/** 纵向展示壳：复用唯一生产 Gallery，不复制业务组件或资源。 */
export function getScrollModules(scenes) {
  const groups = [
    ["overview", "学习概览", "把今天的学习，放在同一页", "课程消息与本周任务汇聚在一个入口，点开即可阅读课程要求。", "product-overview", ["product-overview", "product-loading"]],
    ["calendar", "日程安排", "连接课表，再添加自己的计划", "双向连接后，本机课程以蓝色格子出现；手动创建的计划以绿色区分，日期与时段清楚呈现。", "product-calendar-connect", ["product-calendar-connect", "product-calendar", "product-timetable-import"]],
    ["materials", "课程资料", "从课程目录，走进一份讲义", "展开课程资料树、搜索文件并打开正文，阅读和定位连成一个流程。", "product-materials", ["product-materials"]],
    ["resources", "本机原文件", "真实资料，也可以直接翻阅", "嵌入本机原文件的字节，支持正文搜索、下一处匹配与返回；复杂版式可保存原文件。", "", []],
    ["knowledge", "课程知识库", "让关键词带你找到下一处答案", "从搜索结果进入文档，输入关键词，再点击下一个匹配定位正文。", "fixture-content-search", ["product-knowledge", "workflow-knowledge-sync", "fixture-content-search", "fixture-knowledge-reader-audit", "fixture-knowledge-results-smoke", "fixture-slide-search-check"]],
    ["assignments", "作业中心", "读清要求，再准备提交", "查看课程任务、填写提交网址或选择文件，演示明确显示仿真回执。", "system-assignment-file", ["product-assignments", "system-assignment-file", "system-assignment-url"]],
    ["messages", "消息与邮件", "从课程通知，到一封完整邮件", "搜索、阅读正文、撰写草稿与仿真发送，操作结果清楚可见。", "system-mail-send", ["product-messages", "system-mail-send", "fixture-message-center"]],
    ["cloud", "交大云盘", "整理资料，看到同步过程", "沿用本机已有的我的文件与本地同步入口，展示备份进度与资料阅读。", "workflow-cloud-backup", ["product-backup", "workflow-cloud-backup", "fixture-current-term-md", "fixture-markdown-progress"]],
    ["media", "视频与字幕", "把一段课程，变成学习材料", "视频播放、字幕定位、讲义与 PDF 结果在同一工作流中呈现。", "workflow-media-results", ["product-videos", "workflow-media-cancel", "workflow-media-results", "fixture-subtitle-player", "fixture-transcript-reader-audit"]],
    ["assistant", "AI 与作品", "从一次提问，到可阅读的作品", "仿真回答逐步生成，Word 作品可以预览、确认与保存；输出始终带仿真标识。", "system-ai-artworks", ["product-ai-chat", "system-ai-artworks", "system-ai-workspace", "fixture-ai-execution", "fixture-aime-execution", "fixture-chat-steering", "fixture-office-output", "fixture-financial-excel"]],
    ["web", "网页与水源", "把网页带到 AI 的右侧", "点击左侧网页入口，水源以过渡动画进入 AI 侧栏；可搜索、阅读与返回，社区保持只读。", "system-ai-community-sidebar", ["product-campus-web", "system-ai-community-sidebar"]],
    ["mcp", "MCP 接入", "把工具连接到学习工作区", "配置服务、查看权限并测试资料查询，清楚呈现连接状态与结果。", "system-ai-mcp", ["system-ai-mcp", "fixture-mcp-config"]],
    ["settings", "个性化设置", "调整偏好，立即看到变化", "字号、邮件阅读策略与 AI 回复偏好可编辑并回读，配置保存只在演示内进行。", "system-settings-general", ["product-settings", "system-settings-general", "system-settings-ai"]],
    ["details", "交互细节", "每一步，都有清楚的反馈", "加载、空结果、重试、通知与键盘路径都有对应演示，也可以选择其他专项流程。", "fixture-ui-hardening", []],
  ];
  const used = new Set();
  const modules = groups.map(([id, title, headline, description, preferred, ids]) => {
    const items = scenes.filter(scene => ids.includes(scene.id) || id === "resources" && scene.id.startsWith("resource-"));
    for (const item of items) used.add(item.id);
    return {id, title, headline, description, scene: items.find(item => item.id === preferred)?.id || items[0]?.id, scenes: items};
  });
  const final = modules.at(-1);
  final.scenes = scenes.filter(scene => !used.has(scene.id));
  final.scene = final.scenes.find(scene => scene.id === "fixture-ui-hardening")?.id || final.scenes[0]?.id;
  return modules.filter(module => module.scenes.length);
}

/** 此函数会序列化进单文件；依赖全部通过参数或本机 Gallery 提供。 */
export function mountScrollShowcase(moduleFactory) {
  document.title = "上海交通大学学习助手 · 向下探索功能";
  const root = document.getElementById("root");
  if (!root) return;
  const style = document.createElement("style");
  style.textContent = `
    html{scroll-padding-top:76px;scroll-snap-type:y proximity}body{margin:0!important;background:#f7f4ee!important;color:#282b32;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif}
    .story-shell{position:relative}.story-header{position:sticky;top:0;z-index:20;height:64px;display:flex;align-items:center;gap:24px;padding:0 5vw;background:#f7f4eef5;border-bottom:1px solid #e6dfd4;backdrop-filter:blur(8px)}
    .story-brand{flex-shrink:0;font-size:14px;font-weight:650;letter-spacing:.3px}.story-brand b{display:inline-grid;place-items:center;width:29px;height:29px;background:#9d2738;color:white;border-radius:9px;font-size:10px;margin-right:9px}
    .story-nav{display:flex;gap:4px;overflow:auto;scrollbar-width:none;min-width:0}.story-nav a{white-space:nowrap;padding:8px 11px;border-radius:18px;font-size:11px;color:#82776b;text-decoration:none}.story-nav a[aria-current]{background:#9d2738;color:white}
    .story-page{min-height:calc(100svh - 64px);box-sizing:border-box;scroll-snap-align:start;scroll-margin-top:64px;display:flex;align-items:center;padding:48px 5vw 42px;border-bottom:1px solid #e3ddd3;position:relative}
    .story-page:nth-child(2n){background:#edeae3}.story-inner{max-width:1390px;width:100%;margin:auto;display:grid;grid-template-columns:minmax(230px,.78fr) minmax(0,1.8fr);align-items:center;gap:clamp(30px,4vw,70px);transition:opacity 420ms cubic-bezier(.22,1,.36,1)}
    .story-enhanced .story-page:not(.is-revealed) .story-inner{opacity:0}.story-kicker{font-size:11px;color:#9d2738;letter-spacing:2px;text-transform:uppercase;display:flex;align-items:center;gap:12px}.story-kicker span{font-variant-numeric:tabular-nums;color:#aa9181}
    .story-copy h1,.story-copy h2{font-size:clamp(28px,3vw,44px);line-height:1.22;font-weight:600;letter-spacing:-1.2px;margin:19px 0 20px;max-width:430px}.story-copy p{font-size:13px;line-height:1.95;color:#82776c;max-width:380px;margin:0 0 20px}
    .story-local{font-size:11px;line-height:1.85;color:#897d70;border-top:1px solid #dcd2c5;padding-top:15px;margin-top:24px;overflow-wrap:anywhere}.story-local strong{color:#67564a;font-weight:500}.story-tags{display:flex;gap:6px;flex-wrap:wrap;margin-top:12px}.story-tags span{border:1px solid #ddd1c6;padding:4px 8px;border-radius:5px;font-size:10px;color:#897362}
    .story-demobox{min-width:0;position:relative}.story-windowbar{height:32px;box-sizing:border-box;background:#fffdf9;border:1px solid #ded8d0;border-bottom:0;border-radius:12px 12px 0 0;display:flex;align-items:center;gap:5px;padding:0 13px}.story-windowbar i{width:5px;height:5px;border-radius:50%;background:#d5cbc2}.story-windowbar span{margin:auto;font-size:10px;color:#a5988b;letter-spacing:.3px}.story-windowbar em{font-style:normal;font-size:9px;color:#b19b82}
    .story-preview{width:100%;max-width:850px;aspect-ratio:1280/900;background:#fff;border:1px solid #ded8d0;box-sizing:border-box;border-radius:0 0 10px 10px;overflow:hidden;position:relative;box-shadow:0 20px 45px #5942300b}
    .story-wait{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;padding:28px;text-align:center;background:linear-gradient(150deg,#fffdf9,#f2eee6);box-sizing:border-box;color:#a09589}.story-wait strong{font-size:17px;font-weight:500;color:#857365}.story-wait span{font-size:12px;line-height:1.8;max-width:380px}.story-page.is-current .story-wait{visibility:hidden}
    .story-controls{display:flex;flex-wrap:wrap;align-items:center;gap:7px;margin-top:14px}.story-shell button,.story-shell select{font:inherit;font-size:11px;border:1px solid #dcd2c7;background:#fffdf9;color:#63564b;border-radius:6px;padding:8px 10px;cursor:pointer;touch-action:manipulation}.story-shell button.primary{background:#9d2738;border-color:#9d2738;color:white}.story-shell button:active{transform:scale(.98)}.story-shell :focus-visible{outline:2px solid #9d2738;outline-offset:3px}.story-shell button:disabled{opacity:.5;cursor:default}.story-shell select{max-width:220px;min-width:0}.story-status{font-size:10px;color:#987e68;line-height:1.7;flex:1 0 160px}.story-status[data-state=failed]{color:#a53742}
    .story-progress{height:2px;background:#e3dacf;margin-top:12px;border-radius:2px;overflow:hidden}.story-progress>i{height:100%;display:block;background:#a33749;width:0;transition:transform 200ms ease-out;transform-origin:left}
    .story-records{margin-top:10px;font-size:11px;color:#8a7968}.story-records summary{cursor:pointer}.story-records ol{max-height:170px;overflow:auto;padding-left:20px;line-height:1.9}.story-records li[data-state=failed]{color:#ad3544}.story-records p{font-size:10px;white-space:pre-wrap;line-height:1.8;max-height:80px;overflow:auto;margin:3px 0}
    .story-next{display:inline-flex;gap:10px;align-items:center;text-decoration:none;font-size:11px;color:#9d2738;margin-top:22px}.story-next svg{width:14px;height:14px}.story-footnote{font-size:10px;color:#9c8f81;line-height:1.8;margin:14px 0 0}.story-footer{padding:36px 5vw;color:#8f8070;font-size:12px;text-align:center}
    .story-live{--story-base:1280px;position:absolute;z-index:3;overflow:hidden;border-radius:0 0 9px 9px;background:#fff;pointer-events:none}.story-live[data-manual=true]{pointer-events:auto}.story-live[hidden]{display:none}.story-live #root{width:var(--story-base);height:900px;transform-origin:0 0}.story-live .gallery{padding:0!important;margin:0!important;width:var(--story-base);max-width:none!important;background:white}.story-live .gallery-layout{display:block!important;padding:0!important;margin:0!important}.story-live .gallery-workspace{padding:0!important;border:0!important;border-radius:0!important;margin:0!important}.story-live .gallery-stage{height:900px!important;min-height:0!important;margin:0!important;border:0!important;border-radius:0!important;overflow:hidden!important}.story-live .gallery-header,.story-live .gallery-local,.story-live .gallery-local-empty,.story-live .gallery-originals,.story-live .gallery-directory,.story-live .gallery-toolbar,.story-live .gallery-playback,.story-live .gallery-steps,.story-live .gallery-source{display:none!important}
    .story-live.is-expanded{position:fixed!important;inset:70px 16px 48px!important;width:auto!important;height:auto!important;z-index:32;overflow:auto;border:1px solid #d5c5b9;border-radius:10px;pointer-events:auto;box-shadow:0 0 0 100vmax #29201e99}.story-close{position:fixed;right:20px;top:19px;z-index:35;padding:9px 15px!important;background:#fff!important}.story-close[hidden]{display:none}.story-open{overflow:hidden}
    .story-live.is-expanded #root,.story-live.is-expanded .gallery-stage,.story-live.is-expanded .gallery-extent,.story-live.is-expanded .gallery-viewport,.story-live.is-expanded iframe.gallery-frame{height:var(--story-height,900px)!important}
    @media(hover:hover) and (pointer:fine){.story-shell button:not(:disabled):hover{background:#ede3d8}.story-shell button.primary:hover{background:#822336}.story-nav a:hover{color:#9d2738}}
    @media(max-width:900px){.story-page{padding:36px 5vw;min-height:calc(100svh - 58px)}.story-header{height:58px;padding:0 5vw;gap:14px}.story-brand{font-size:11px}.story-brand b{width:24px;height:24px;margin-right:6px}.story-inner{grid-template-columns:1fr;gap:22px;max-width:730px}.story-copy h1,.story-copy h2{font-size:30px;max-width:600px;margin:12px 0}.story-copy p{max-width:600px;margin-bottom:8px;font-size:12px}.story-local{margin-top:12px;padding-top:9px}.story-tags{display:none}.story-preview{max-width:none}.story-copy .story-next{display:none}.story-controls select{max-width:190px}.story-controls{gap:6px}.story-footnote{font-size:9px}.story-page{scroll-margin-top:58px}}
    @media(max-width:480px){.story-header{gap:8px}.story-brand{font-size:10px}.story-nav a{font-size:10px;padding:7px 8px}.story-page{padding:27px 18px 30px}.story-copy h1,.story-copy h2{font-size:26px;letter-spacing:-.5px}.story-windowbar{height:25px}.story-local{font-size:10px}.story-controls button,.story-controls select{font-size:10px;padding:8px}.story-status{flex-basis:100%;font-size:10px}.story-records{font-size:10px}.story-preview{box-shadow:0 12px 30px #5942300b}.story-live.is-expanded{inset:60px 8px 25px!important}}
    @media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}.story-inner,.story-progress>i{transition:none!important}.story-enhanced .story-page:not(.is-revealed) .story-inner{opacity:1;transform:none}.story-shell button:active{transform:none}}
  `;
  document.head.append(style);
  const shell = document.createElement("main");
  shell.className = "story-shell";
  shell.innerHTML = '<header class="story-header"><div class="story-brand"><b>交大</b>学习助手</div><nav class="story-nav" aria-label="功能模块"></nav></header><div class="story-pages"><p role="status" style="padding:50px">正在准备本机功能演示…</p></div><footer class="story-footer">向下滚动，继续探索 · 本机资料节选 · AI 与写操作均为隔离仿真</footer>';
  document.body.prepend(shell);
  const live = document.createElement("div");
  live.className = "story-live";
  live.hidden = true;
  live.inert = true;
  live.append(root);
  document.body.append(live);
  const close = document.createElement("button");
  close.className = "story-close";
  close.textContent = "收起应用 ×";
  close.hidden = true;
  document.body.append(close);
  let modules = [], active = null, sequence = 0, timer = 0, readyTimer = 0, observer, resizer, closed = false, expanded = false, baseWidth = 1280, frameDocument = null, lastFocus = null, manualCleanup = () => {};
  const states = new Map();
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
    const total = api()?.scenes.find(scene => scene.id === state.scene)?.steps.length || 0;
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
    setStatus(module, "playing", "正在演示 · 连续定位、输入与点击");
    try {
      const results = await api().run(state.scene, 1.25);
      if (closed || active !== module || token !== sequence) return;
      updateRecords(module, results);
      const expected = api().scenes.find(scene => scene.id === state.scene).steps.length;
      if (results.length === expected && results.every(row => row.status === "passed")) setStatus(module, "complete", "演示完成 · 可亲自操作，或继续向下滚动");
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
    document.querySelectorAll(".story-nav a").forEach(link => {if (link.hash === "#" + module.id) link.setAttribute("aria-current", "page"); else link.removeAttribute("aria-current");});
    live.hidden = false;
    live.inert = true;
    live.dataset.manual = String(!autoplay);
    align();
    setStatus(module, "loading", "正在打开实际应用页面…");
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
        setStatus(module, "ready", automatic ? "页面就绪 · 即将开始动画" : "手动模式 · 可直接操作或点击重播");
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
    const excerpts = window.__SJTU_LOCAL_EXCERPTS__;
    for (const [index, module] of modules.entries()) {
      const section = document.createElement("section");
      section.id = module.id;
      section.className = "story-page";
      section.dataset.module = module.id;
      section.innerHTML = `<div class="story-inner"><div class="story-copy"><div class="story-kicker"><span>${String(index + 1).padStart(2,"0")} / ${modules.length}</span><b></b></div><${index ? "h2" : "h1"}></${index ? "h2" : "h1"}><p></p><div class="story-tags"><span>实际组件</span><span>可手动操作</span><span>进入后播放</span></div><div class="story-local"></div><a class="story-next">继续向下 <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M12 4v16m-6-6 6 6 6-6"/></svg></a></div><div class="story-demobox"><div class="story-windowbar"><i></i><i></i><i></i><span></span><em>演示</em></div><div class="story-preview"><div class="story-wait"><strong></strong><span>滚动进入这里，实际功能演示会自动开始。</span></div></div><div class="story-controls"><button class="primary" data-action="replay">重播动画</button><button data-action="pause">暂停</button><button data-action="manual">亲自操作</button><button data-action="expand">放大查看</button><select aria-label="选择流程"></select><span class="story-status" role="status">等待进入模块</span></div><div class="story-progress"><i style="transform:scaleX(0)"></i></div><details class="story-records"><summary>操作前 → 操作后</summary><div></div></details><p class="story-footnote">滚动翻页 · 重播将恢复初始状态 · AI 与写操作为仿真，水源只读</p></div></div>`;
      section.setAttribute("aria-label", module.title);
      const errorNode = document.createElement("p");
      errorNode.setAttribute("role", "alert");
      errorNode.hidden = true;
      errorNode.style.cssText = "position:absolute;bottom:0;left:0;right:0;z-index:5;background:#fff2ed;color:#9d2738;padding:14px;font-size:12px;line-height:1.7;margin:0;pointer-events:none";
      section.querySelector(".story-preview").append(errorNode);
      section.querySelector(".story-kicker b").textContent = module.title;
      section.querySelector("h1,h2").textContent = module.headline;
      section.querySelector(".story-copy>p").textContent = module.description;
      section.querySelector(".story-windowbar span").textContent = "SJTU LEARNING ASSISTANT / " + module.title;
      section.querySelector(".story-wait strong").textContent = module.title;
      const local = section.querySelector(".story-local");
      const names = (excerpts?.courses || []).slice(0,3).map(course => course.name || course.title).filter(Boolean);
      local.textContent = module.id === "resources" ? `${window.__SJTU_LOCAL_RESOURCES__?.resources?.length || 0} 件本机原文件 · ${window.__SJTU_LOCAL_RESOURCES__?.capturedAt || "保留原采集日期"}` : module.id === "overview" ? `本机缓存节选：${excerpts?.courses?.length || 0} 门课程 / ${excerpts?.assignments?.length || 0} 份作业 / ${excerpts?.files?.length || 0} 份资料。采集：${excerpts?.capturedAt || "保留原采集日期"}` : names.length ? "本机课程节选：" + names.join(" · ") : "复用本机学习环境的实际组件与既有夹具。";
      const next = section.querySelector(".story-next");
      next.href = index + 1 < modules.length ? "#" + modules[index + 1].id : "#overview";
      const select = section.querySelector("select");
      select.setAttribute("aria-label", module.title + " · 选择流程");
      for (const scene of module.scenes) {const option = document.createElement("option"); option.value = scene.id; option.textContent = scene.name; select.append(option);}
      select.value = module.scene;
      states.set(module.id, {page: section, slot: section.querySelector(".story-preview"), scene: module.scene, records: [], status: "waiting", manualRequested: false, statusNode: section.querySelector(".story-status"), errorNode, progress: section.querySelector(".story-progress i"), recordSummary: section.querySelector("summary"), recordList: section.querySelector(".story-records>div"), waitText: section.querySelector(".story-wait span")});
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
    shell.addEventListener("click", event => {const link = event.target.closest('a[href^="#"]'); if (link) {event.preventDefault(); navigate(link.hash.slice(1));}});
    timer = setInterval(() => {if (active && states.get(active.id).status === "playing") updateRecords(active, api()?.snapshot().steps || []);},250);
    const requested = location.hash.slice(1);
    if (modules.some(module => module.id === requested)) navigate(requested);
    else {states.get(modules[0].id).page.classList.add("is-revealed"); arbitrate();}
    window.__SJTU_SCROLL_SHOWCASE__ = {
      modules: modules.map(module => ({id:module.id,title:module.title,scene:module.scene,scenes:module.scenes.map(scene=>scene.id)})),
      snapshot: () => ({active:active?.id || null, scene:active ? states.get(active.id).scene : null, status:active ? states.get(active.id).status : "paused", expanded, sequence, previewDocumentReady:!!frameDocument && frameDocument === root.querySelector("iframe.gallery-frame")?.contentDocument && Boolean(api()?.snapshot().ready), gallery:api()?.snapshot(), states:modules.map(module=>({id:module.id,scene:states.get(module.id).scene,status:states.get(module.id).status,steps:states.get(module.id).records})), instances:document.querySelectorAll("iframe.gallery-frame").length}),
      navigate, pause:() => halt(), cleanup,
    };
  }
  function visibility() {if (document.hidden) halt("窗口进入后台，动画已暂停");}
  function keydown(event) {if (event.key === "Escape" && expanded && event.target === close) {event.preventDefault();exitExpanded();}}
  document.addEventListener("visibilitychange",visibility);
  document.addEventListener("keydown",keydown);
  function cleanup() {closed=true;halt();clearInterval(timer);clearTimeout(readyTimer);clearTimeout(startupTimer);observer?.disconnect();resizer?.disconnect();manualCleanup();document.removeEventListener("visibilitychange",visibility);document.removeEventListener("keydown",keydown);window.removeEventListener("pagehide",cleanup);}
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
