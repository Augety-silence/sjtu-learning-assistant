/**
 * 状态驱动幻灯片核心引擎（深度参考 SplitJoin PVLDB 2026 交互范式）
 * - 1920×1080 逻辑画幅自适应缩放
 * - 每一页支持多步语义状态推进 (step 0..n-1)，真正让数据条、模块、节点、粒子发生物理位移与状态变形
 * - 底部比例模块进度条、弹出式讲者视图 (S，含实时节奏计时器与［按键］提示)、内嵌讲稿 (N)、总览网格 (G)、全屏 (F)、在线编辑导出 (E)
 * - 页内滚轮智能识别（在 P3 滚动台内平滑滚动，不误触翻页）
 */
(function () {
  const NS = "http://www.w3.org/2000/svg";
  const C = {
    ink: "#16202E",
    mute: "#556070",
    faint: "#B4BCC8",
    line: "#DCE1E8",
    ghost: "#EDF0F4",
    blue: "#0B4F9C",
    blueMid: "#4E84BF",
    blueSoft: "#E8F0FA",
    red: "#C0262D",
    redSoft: "#FCECEC",
    green: "#0B8A6F",
    greenSoft: "#E1F2EE",
    base: "#8A94A3",
    white: "#FFFFFF"
  };

  const range = (a, b) => Array.from({ length: b - a + 1 }, (_, i) => a + i);
  const esc = s => String(s).replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));

  function el(tag, attrs = {}, html = "") {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (html) e.innerHTML = html;
    return e;
  }

  class Fig {
    constructor(slide) {
      this.svg = el("svg", { viewBox: "0 0 1920 1080", "aria-hidden": "true" });
      slide.append(this.svg);
      this.at = [];
      this.p = this.svg;
    }
    add(tag, attrs = {}, html = "", from, to = 99) {
      const e = el(tag, attrs, html);
      this.p.append(e);
      if (from !== undefined) this.when(e, from, to);
      return e;
    }
    when(e, from, to = 99) {
      e.dataset.a = "";
      this.at.push([e, from, to]);
      return e;
    }
    t(x, y, txt, cls = "", from, to = 99, extra = {}) {
      return this.add("text", { x, y, class: cls, ...extra }, esc(txt), from, to);
    }
    tHtml(x, y, html, cls = "", from, to = 99, extra = {}) {
      return this.add("text", { x, y, class: cls, ...extra }, html, from, to);
    }
    line(x1, y1, x2, y2, stroke = C.faint, w = 3, from, to = 99, extra = {}) {
      return this.add("line", { x1, y1, x2, y2, stroke, "stroke-width": w, "stroke-linecap": "round", ...extra }, "", from, to);
    }
    rect(x, y, width, height, fill, from, to = 99, extra = {}) {
      return this.add("rect", { x, y, width, height, fill, ...extra }, "", from, to);
    }
    circle(cx, cy, r, fill, from, to = 99, extra = {}) {
      return this.add("circle", { cx, cy, r, fill, ...extra }, "", from, to);
    }
    path(d, attrs = {}, from, to = 99) {
      return this.add("path", { d, ...attrs }, "", from, to);
    }
    arrow(x1, y1, x2, y2, color = C.mute, w = 3.5, from, to = 99, extra = {}) {
      const L = Math.hypot(x2 - x1, y2 - y1) || 1;
      const ux = (x2 - x1) / L, uy = (y2 - y1) / L, h = 15;
      const bx = x2 - ux * h, by = y2 - uy * h;
      const g = this.add("g", { ...extra }, "", from, to);
      g.append(el("line", { x1, y1, x2: bx, y2: by, stroke: color, "stroke-width": w, "stroke-linecap": "round", ...(extra.dash ? { "stroke-dasharray": extra.dash } : {}), ...(extra.flow ? { class: "flow-dash" } : {}) }));
      g.append(el("polygon", { points: `${x2},${y2} ${bx - uy * 7.5},${by + ux * 7.5} ${bx + uy * 7.5},${by - ux * 7.5}`, fill: color }));
      return g;
    }
    bar(w, h, fill, rx = 3) {
      return this.add("rect", { x: -w / 2, y: -h / 2, width: w, height: h, rx, fill, class: "mv" });
    }
    dot(r, fill = C.ink, extra = {}) {
      return this.add("circle", { r, fill, class: "dot", stroke: fill, "stroke-width": 3, ...extra });
    }
    show(step) {
      for (const [e, f, t] of this.at) {
        e.classList.toggle("hide", step < f || step > t);
      }
    }
  }

  function put(e, x, y, o = {}) {
    e.style.transitionDelay = (o.delay || 0) + "ms";
    const sx = o.sx !== undefined ? o.sx : (o.s !== undefined ? o.s : 1);
    const sy = o.sy !== undefined ? o.sy : (o.s !== undefined ? o.s : 1);
    e.style.transform = `translate(${x}px,${y}px) scale(${sx},${sy})`;
    e.style.opacity = o.o !== undefined ? o.o : 1;
    if (o.fill) {
      e.setAttribute("fill", o.fill);
      if (o.stroke !== false) e.setAttribute("stroke", o.stroke || o.fill);
    }
  }

  const stage = document.getElementById("stage");
  const DECK = [];

  function slide(id, title, src, nSteps, build) {
    const s = document.createElement("section");
    s.className = "slide";
    s.id = "s-" + id;
    if (title) {
      const h1 = document.createElement("h1");
      h1.setAttribute("data-editable", "");
      h1.textContent = title;
      s.append(h1);
    }
    if (src) {
      const foot = document.createElement("div");
      foot.className = "src";
      foot.textContent = src;
      s.append(foot);
    }
    stage.append(s);
    const f = new Fig(s);
    const htmlLayer = document.createElement("div");
    htmlLayer.className = "html-layer";
    s.append(htmlLayer);

    const up = build(f, htmlLayer, s) || (() => {});
    const entry = {
      id,
      title: title || "封面 · 上海交通大学学习助手",
      n: nSteps,
      el: s,
      go(k, fwd) {
        f.show(k);
        up(k, fwd);
        updateStepDots(s, k, nSteps);
      }
    };
    DECK.push(entry);
    return entry;
  }

  function updateStepDots(slideEl, k, n) {
    const wrap = slideEl.querySelector(".step-dots");
    if (!wrap) return;
    wrap.querySelectorAll(".step-dot").forEach((d, i) => {
      d.classList.toggle("past", i < k);
      d.classList.toggle("now", i === k);
    });
  }

  function attachDualSourceVideo(frameEl, file) {
    const cfg = window.DECK_CONFIG || {};
    const mode = cfg.VIDEO_SOURCE_MODE || "local-first";
    const localBase = (cfg.LOCAL_VIDEO_BASE || "./media/videos").replace(/\/$/, "");
    const remoteBase = (cfg.REMOTE_VIDEO_BASE || "").replace(/\/$/, "");
    const video = frameEl.querySelector("video");
    if (!video || !file) return;

    const urls = mode === "remote-only" && remoteBase
      ? [`${remoteBase}/${file}`]
      : mode === "remote-first" && remoteBase
        ? [`${remoteBase}/${file}`, `${localBase}/${file}`]
        : remoteBase ? [`${localBase}/${file}`, `${remoteBase}/${file}`] : [`${localBase}/${file}`];

    let idx = 0;
    const setSrc = i => {
      if (i >= urls.length) return;
      idx = i;
      video.src = urls[i];
      video.load();
    };
    video.addEventListener("error", () => { if (idx + 1 < urls.length) setSrc(idx + 1); });
    setSrc(0);
    video.addEventListener("play", () => frameEl.classList.add("playing"));
    video.addEventListener("pause", () => frameEl.classList.remove("playing"));
    video.addEventListener("ended", () => frameEl.classList.remove("playing"));

    const bar = frameEl.parentElement?.querySelector(".speed-group");
    bar?.querySelectorAll(".spd-btn").forEach(btn => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        video.playbackRate = parseFloat(btn.dataset.rate || "1");
        bar.querySelectorAll(".spd-btn").forEach(b => b.classList.toggle("active", b === btn));
      });
    });
    video.addEventListener("click", e => e.stopPropagation());
  }

  function createVideoWidget({ left, top, width, file, poster, badge, badgeCls = "", caption }) {
    const box = document.createElement("div");
    box.className = "vid-box";
    box.style.cssText = `left:${left}px;top:${top}px;width:${width}px`;
    box.innerHTML = `
      <div class="video-frame" data-video="${file}">
        <video controls playsinline preload="metadata" poster="${poster}"></video>
        <div class="video-play-overlay"><span class="video-badge ${badgeCls}">${badge}</span></div>
      </div>
      <div class="video-bar">
        <span class="shot-cap" data-editable>${caption}</span>
        <span class="speed-group">
          <button class="spd-btn active" data-rate="1">1×</button>
          <button class="spd-btn" data-rate="1.25">1.25×</button>
          <button class="spd-btn" data-rate="1.5">1.5×</button>
        </span>
      </div>
    `;
    attachDualSourceVideo(box.querySelector(".video-frame"), file);
    box.addEventListener("click", e => e.stopPropagation());
    return box;
  }

  /* ========================================================================
     Tooltip & Lightbox Helpers
     ======================================================================== */
  function showTip(ev, html) {
    const t = document.getElementById("chart-tooltip");
    if (!t) return;
    t.innerHTML = html;
    t.style.display = "block";
    t.style.left = Math.min(window.innerWidth - 360, ev.clientX + 16) + "px";
    t.style.top = Math.max(14, ev.clientY - 64) + "px";
  }
  function hideTip() {
    const t = document.getElementById("chart-tooltip");
    if (t) t.style.display = "none";
  }
  function bindLightbox() {
    const lb = document.getElementById("lightbox");
    const imgEl = lb?.querySelector("img");
    if (!lb || !imgEl) return;
    document.querySelectorAll("[data-zoomable]").forEach(img => {
      if (img.dataset.lbBound) return;
      img.dataset.lbBound = "1";
      img.addEventListener("click", e => {
        e.stopPropagation();
        imgEl.src = img.src;
        lb.classList.add("open");
      });
    });
    lb.onclick = () => lb.classList.remove("open");
  }

  /* ========================================================================
     Playback Controller (Start after all slides register)
     ======================================================================== */
  let cur = 0, step = 0, pop = null, t0 = 0, SECT = [];

  function bootDeck() {
    const NOTES = window.SLIDE_NOTES || [];
    const nav = document.getElementById("nav");
    const memo = document.getElementById("memo");

    DECK.forEach((d, i) => {
      if (i) {
        const p = document.createElement("div");
        p.className = "pg";
        p.textContent = `${i + 1} / ${DECK.length}`;
        d.el.append(p);
      }
      if (d.n > 1) {
        const dots = document.createElement("div");
        dots.className = "step-dots";
        dots.title = "点击圆点直跳本页动画步骤";
        for (let s = 0; s < d.n; s++) {
          const dot = document.createElement("span");
          dot.className = "step-dot";
          dot.onclick = e => { e.stopPropagation(); show(i, s, false); };
          dots.append(dot);
        }
        d.el.append(dots);
      }
    });

    const secDef = [
      ["缘起基座", "origin"],
      ["课内加工", "multimodal"],
      ["能力与细节", "agent-leap"],
      ["透视与实测", "xray-ui"]
    ];
    SECT = secDef.map(([label, startId]) => {
      const idx = DECK.findIndex(d => d.id === startId);
      const b = document.createElement("button");
      b.textContent = label;
      b.title = `跳到第 ${idx + 1} 页 · ${label}`;
      b.onclick = e => {
        e.stopPropagation();
        if (!t0 && idx) t0 = Date.now();
        show(idx, 0, true);
        if (e.detail) b.blur();
      };
      nav.append(b);
      return { label, i: idx, b };
    });
    nav.addEventListener("click", e => e.stopPropagation());

    function pauseSideEffects() {
      document.querySelectorAll("video").forEach(v => { if (!v.paused) v.pause(); });
      window.stopVersionCruise?.();
      window.stopArchAuto?.();
      hideTip();
    }

    function show(i, k, fwd) {
      const ch = i !== cur || !DECK[cur].el.classList.contains("on");
      const d = DECK[i];
      if (ch) {
        pauseSideEffects();
        DECK[cur].el.classList.remove("on");
        d.el.classList.add("still");
        d.go(k, false);
        d.el.getBoundingClientRect();
        d.el.classList.remove("still");
        d.el.classList.add("on");
        if (fwd && d.id === "cover" && !document.body.classList.contains("still")) d.go(k, true);
      } else {
        d.go(k, false);
      }
      cur = i;
      step = k;
      nav.classList.toggle("cover", i === 0);
      const activeSec = SECT.filter(x => x.i <= i).pop();
      SECT.forEach(x => {
        x.b.classList.toggle("past", !!activeSec && x.i < activeSec.i);
        if (x === activeSec) x.b.setAttribute("aria-current", "true");
        else x.b.removeAttribute("aria-current");
      });
      try { history.replaceState(null, "", "#" + (i + 1) + (k ? "-" + k : "")); } catch {}
      updateNotes();
    }

    function next(forceSlide = false) {
      if (!t0 && (cur || step)) t0 = Date.now();
      if (!forceSlide && step < DECK[cur].n - 1) show(cur, step + 1, false);
      else if (cur < DECK.length - 1) { if (!t0) t0 = Date.now(); show(cur + 1, 0, true); }
    }
    function prev(forceSlide = false) {
      if (!forceSlide && step > 0) show(cur, step - 1, false);
      else if (cur > 0) show(cur - 1, forceSlide ? 0 : DECK[cur - 1].n - 1, false);
    }

    const mm = s => Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0");
    const noteHtml = () => {
      const n = NOTES[cur];
      if (!n) return "";
      return n.steps.map((t, i) => `<p class="${i === step ? "now" : i < step ? "old" : ""}">${i ? "<b>［按键］</b> " : ""}${esc(t).replace(/\n/g, "<br>")}</p>`).join("");
    };
    function updateNotes() {
      const n = NOTES[cur];
      memo.textContent = n ? (n.steps[step] || n.steps[0] || "") : "";
      if (pop && !pop.closed && n) {
        const D = pop.document;
        const plan = NOTES.slice(0, cur).reduce((a, x) => a + (x.sec || 40), 0);
        D.getElementById("h").textContent = `${cur + 1} / ${DECK.length}　${n.name}　第 ${step + 1} / ${DECK[cur].n} 步`;
        D.getElementById("b").innerHTML = noteHtml();
        D.getElementById("n").textContent = cur < DECK.length - 1 ? "下一页：" + (NOTES[cur + 1]?.name || "") : "最后一页";
        D.getElementById("p").textContent = "计划累计 " + mm(plan);
        D.querySelector(".now")?.scrollIntoView({ block: "center" });
      }
    }

    function openPresenter() {
      try { pop = window.open("", "sjtu-presenter", "width=980,height=760"); } catch { pop = null; }
      if (!pop) { memo.classList.toggle("show"); return; }
      pop.document.open();
      pop.document.write(`<!DOCTYPE html><meta charset="utf-8"><title>讲者视图 · 上海交通大学学习助手</title><style>body{margin:0;background:#16202E;color:#E8ECF2;font:21px/1.75 "PingFang SC","Microsoft YaHei",sans-serif}header{position:sticky;top:0;background:#0F1722;padding:14px 28px;display:flex;gap:24px;align-items:baseline;flex-wrap:wrap}#t{font:700 38px/1 monospace;color:#fff}#b{padding:10px 28px 60px;max-width:900px}p{color:#8f9bad;margin:14px 0}p.now{color:#fff;background:#1E3A5F;padding:12px 16px;border-radius:6px;font-size:24px}p.old{opacity:.5}b{color:#6FD0B8}button{font:inherit;font-size:16px;background:#22314a;color:#fff;border:0;border-radius:6px;padding:6px 14px;cursor:pointer}</style><header><div id="t">0:00</div><div id="q"></div><div id="p"></div><div id="h"></div><div id="n"></div><button id="z">计时归零</button></header><div id="b"></div>`);
      pop.document.close();
      pop.document.addEventListener("keydown", onKey);
      pop.document.getElementById("z").onclick = () => { t0 = Date.now(); };
      updateNotes();
    }
    setInterval(() => {
      if (pop && !pop.closed) {
        const e = pop.document.getElementById("t");
        if (e) {
          const elapsed = t0 ? (Date.now() - t0) / 1000 : 0;
          const a = NOTES.slice(0, cur).reduce((x, y) => x + (y.sec || 40), 0);
          const b = a + (NOTES[cur]?.sec || 40);
          const q = pop.document.getElementById("q");
          e.textContent = mm(elapsed);
          q.textContent = !t0 ? "" : elapsed > b + 6 ? "比计划慢 " + mm(elapsed - b) : elapsed < a - 6 ? "比计划快 " + mm(a - elapsed) : "节奏正常";
          q.style.color = t0 && elapsed > b + 6 ? "#FFB454" : "#6FD0B8";
        }
      }
    }, 500);

    function buildGrid() {
      const inner = document.querySelector("#grid-modal .grid-inner");
      if (!inner) return;
      inner.innerHTML = DECK.map((d, i) => `
        <div class="grid-card" data-goto="${i}">
          <div class="g-num">P${i + 1} · ${d.n} 步</div>
          <div class="g-title">${esc(d.title)}</div>
        </div>
      `).join("");
      inner.querySelectorAll(".grid-card").forEach(c => {
        c.onclick = () => {
          show(Number(c.dataset.goto), 0, true);
          document.getElementById("grid-modal").classList.remove("open");
        };
      });
    }
    function toggleGrid() {
      const m = document.getElementById("grid-modal");
      m.classList.toggle("open");
      m.querySelectorAll(".grid-card").forEach((c, i) => c.classList.toggle("current", i === cur));
    }
    function toggleEdit() {
      const on = document.body.classList.toggle("editing");
      document.getElementById("bedit")?.classList.toggle("active", on);
      document.querySelectorAll("[data-editable]").forEach(el => { el.contentEditable = on ? "true" : "false"; });
    }
    function exportHTML() {
      const was = document.body.classList.contains("editing");
      if (was) toggleEdit();
      const blob = new Blob(["<!DOCTYPE html>\n" + document.documentElement.outerHTML], { type: "text/html;charset=utf-8" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "index.html";
      a.click();
      URL.revokeObjectURL(a.href);
      if (was) toggleEdit();
    }
    const toggleFull = () => {
      document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen?.().catch(() => {});
    };

    function onKey(e) {
      if (document.body.classList.contains("editing") && document.activeElement?.isContentEditable) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const k = e.key;
      if (["ArrowRight", "ArrowDown", "Enter"].includes(k) || (k === " " && e.target.tagName !== "VIDEO" && e.target.tagName !== "BUTTON")) {
        e.preventDefault(); next(e.shiftKey);
      } else if (k === "PageDown") { e.preventDefault(); next(true); }
      else if (["ArrowLeft", "ArrowUp", "Backspace"].includes(k)) { e.preventDefault(); prev(e.shiftKey); }
      else if (k === "PageUp") { e.preventDefault(); prev(true); }
      else if (k === "Home") show(0, 0, true);
      else if (k === "End") show(DECK.length - 1, 0, true);
      else if (k === "r" || k === "R") show(cur, 0, true);
      else if (k === "f" || k === "F") toggleFull();
      else if (k === "s" || k === "S") openPresenter();
      else if (k === "n" || k === "N") memo.classList.toggle("show");
      else if (k === "g" || k === "G") toggleGrid();
      else if (k === "e" || k === "E") toggleEdit();
      else if (k === "Escape") {
        document.getElementById("grid-modal")?.classList.remove("open");
        document.getElementById("lightbox")?.classList.remove("open");
      }
    }

    addEventListener("keydown", onKey);
    stage.addEventListener("click", e => {
      if (getSelection().toString()) return;
      if (e.target.closest?.("button, a, video, input, .p3-shell, .p4-ctrl, .xray-stage, .p10-right, #ctl, #nav")) return;
      e.clientX < innerWidth * 0.25 ? prev(false) : next(false);
    });

    // Wheel navigation (respects P3 inner scroll viewport & memo!)
    let wT = 0, wGo = 0, wD = 0, used = false;
    addEventListener("wheel", e => {
      if (e.ctrlKey || e.metaKey || e.target.closest?.("#memo, #grid-modal, .p3-viewport")) return;
      e.preventDefault();
      const now = performance.now(), d = Math.abs(e.deltaY) >= Math.abs(e.deltaX) ? e.deltaY : 0;
      if (!d) return;
      const notch = e.deltaMode === 1 || (Math.abs(e.deltaY) >= 50 && Math.abs(e.wheelDeltaY || 0) % 120 === 0);
      const fresh = now - wT > 180 || Math.sign(d) !== Math.sign(wD) || Math.abs(d) > Math.abs(wD) * 2 + 20;
      if (fresh) used = false;
      const go = notch ? now - wGo > 220 : !used && now - wGo > 360 && Math.abs(d) >= 2;
      wT = now; wD = d;
      if (go) { wGo = now; used = true; d > 0 ? next(false) : prev(false); }
    }, { passive: false });

    document.getElementById("bprev").onclick = e => { e.stopPropagation(); prev(false); };
    document.getElementById("bnext").onclick = e => { e.stopPropagation(); next(false); };
    document.getElementById("breplay").onclick = e => { e.stopPropagation(); show(cur, 0, true); };
    document.getElementById("bgrid").onclick = e => { e.stopPropagation(); toggleGrid(); };
    document.getElementById("bedit").onclick = e => { e.stopPropagation(); toggleEdit(); };
    document.getElementById("bexport").onclick = e => { e.stopPropagation(); exportHTML(); };
    document.getElementById("bfull").onclick = e => { e.stopPropagation(); toggleFull(); };
    document.getElementById("bnote").onclick = e => { e.stopPropagation(); openPresenter(); };
    document.getElementById("grid-modal").onclick = e => { if (e.target.id === "grid-modal") e.target.classList.remove("open"); };

    const ctl = document.getElementById("ctl");
    ctl.addEventListener("click", e => e.stopPropagation());
    let hid;
    addEventListener("mousemove", () => {
      ctl.classList.add("show");
      clearTimeout(hid);
      hid = setTimeout(() => ctl.classList.remove("show"), 1600);
    });

    function fit() {
      const s = Math.min(innerWidth / 1920, innerHeight / 1080);
      stage.style.transform = `translate(${(innerWidth - 1920 * s) / 2}px,${(innerHeight - 1080 * s) / 2}px) scale(${s})`;
    }
    addEventListener("resize", fit);
    fit();
    buildGrid();
    bindLightbox();

    const parseHash = () => {
      const m = /^#(?:slide-)?(\d+)(?:-(\d+))?$/.exec(location.hash);
      const i = m ? Math.min(DECK.length, Math.max(1, +m[1])) - 1 : 0;
      return [i, m ? Math.min(DECK[i].n - 1, +(m[2] || 0)) : 0];
    };
    const [si, sk] = parseHash();
    show(si, sk, !si && !sk);

    window.DeckAPI = {
      steps: DECK.map(d => d.n),
      show: (i, k) => { document.body.classList.add("still"); show(i, k, false); },
      go: (i, k) => show(i, k, false)
    };
  }

  window.DeckCore = { NS, C, range, esc, el, Fig, put, slide, createVideoWidget, showTip, hideTip, bindLightbox, bootDeck };
})();
