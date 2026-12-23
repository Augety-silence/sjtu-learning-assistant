/**
 * P1–P7 国际编辑式状态驱动幻灯片（1920×1080）
 * 视觉纪律：纯白画布 · 仅交大主蓝 (#0B4F9C) + 交大深红 (#C0262D) + 中性灰黑；
 * 零装饰性卡片、零胶囊标签、零渐变阴影（仅 P2 依要求用 6 张圆角图文实拍表现网页孤岛聚合）。
 */
(function () {
  const { C, esc, el, put, slide, createVideoWidget, showTip, hideTip, bindLightbox } = window.DeckCore;

  /* ==========================================================================
     P1 · 封面：国际杂志非对称编辑式构图（左：强张力排印与三联实证数；右：双真机生产界面）
     ========================================================================== */
  slide("cover", "", "", 1, (f, html) => {
    // 顶部细蓝线压边（呼应内页红蓝页签的色彩体系，克制不喧宾）
    f.rect(0, 0, 1920, 8, C.blue);
    f.rect(0, 0, 320, 8, C.red);

    // 左侧编辑式主排印区 (x: 110..840)
    const accentRule = f.add("rect", { x: 0, y: 0, width: 56, height: 4, fill: C.red, class: "mv" });
    f.t(182, 134, "MGTS3605 · 文本分析与大模型 课堂实证汇报", "s b c", undefined, 99, { style: "font-size:23px" });

    f.t(110, 268, "上海交通大学", "serif b c", undefined, 99, { style: "font-size:84px;letter-spacing:2px" });
    f.t(110, 372, "学习助手", "serif b c", undefined, 99, { style: "font-size:84px;letter-spacing:2px" });
    f.t(466, 366, "v2.1.7", "mono b h", undefined, 99, { style: "font-size:32px" });

    f.t(110, 448, "本地优先的校园多源聚合与受控大模型工作台", "l m", undefined, 99, { style: "font-size:30px" });
    f.line(110, 492, 820, 492, C.ink, 2.2);

    f.t(110, 548, "汇报人：周济睿", "s b", undefined, 99, { style: "font-size:26px" });
    f.t(110, 594, "全程交大免费 DeepSeek  ·  隐私零离机  ·  确定性安全闸门", "xs m", undefined, 99, { style: "font-size:21px" });

    const links = document.createElement("div");
    links.className = "cover-links";
    links.innerHTML = `
      <div class="r"><span class="l">项目源码</span><a href="https://github.com/Augety-silence/sjtu-learning-assistant" target="_blank" rel="noopener">github.com/Augety-silence/sjtu-learning-assistant</a></div>
      <div class="r"><span class="l">展示官网</span><a href="https://augety.top/sjtu-learning-assistant/" target="_blank" rel="noopener">augety.top/sjtu-learning-assistant/</a></div>
      <div class="r"><span class="l">评估报告</span><a href="https://my.feishu.cn/docx/SaqNdz2rHoofdsxBmIlcNHwMnhh" target="_blank" rel="noopener">飞书 · 完整项目评估与提效证据报告</a></div>
    `;
    html.append(links);

    // 左下：三联无框实证核心指标 (y: 800..965)
    f.line(110, 792, 820, 792, C.line, 1.5);
    const kpis = [
      { x: 110, val: "647", cls: "c", label: "课程知识点", sub: "8 门课 LLM Wiki" },
      { x: 356, val: "85.7%", cls: "h", label: "BM25 P@1", sub: "较基线 +42.86 pp" },
      { x: 618, val: "0 次", cls: "", label: "热恢复重调", sub: "FCP 32.1s → 0.86s" }
    ];
    kpis.forEach((k, idx) => {
      if (idx > 0) f.line(k.x - 24, 818, k.x - 24, 962, C.line, 1.4);
      f.t(k.x, 886, k.val, `serif b ${k.cls}`, undefined, 99, { style: "font-size:60px" });
      f.t(k.x, 930, k.label, "xs b", undefined, 99, { style: "font-size:21px" });
      f.t(k.x, 962, k.sub, "xs m", undefined, 99, { style: "font-size:18px" });
    });

    // 右侧：非对称双真机界面画廊（真实工作台为主、AI 自主建问卷界面错落叠放于右下）
    f.line(876, 108, 876, 972, C.line, 1.5);

    const shotMain = document.createElement("div");
    shotMain.className = "cover-visual";
    shotMain.style.cssText = "left:918px;top:106px;width:892px;";
    shotMain.innerHTML = `
      <div class="cv-label"><em>01</em> <span>高信息密度桌面主工作台 · 聚合截止事项、邮件、公告与 Apple 日历</span></div>
      <img src="./media/shots/overview.jpg" alt="学习助手主界面" data-zoomable style="height:412px;object-fit:cover;object-position:top">
    `;

    const shotAi = document.createElement("div");
    shotAi.className = "cover-visual accent";
    shotAi.style.cssText = "left:1022px;top:562px;width:788px;";
    shotAi.innerHTML = `
      <div class="cv-label"><em>02</em> <span>受控 AI 智能体实时执行 · 自主新建交大问卷与 647 知识点检索</span></div>
      <img src="./media/shots/assistant_live.jpg" alt="AI 助手执行界面" data-zoomable style="height:376px;object-fit:cover;object-position:top">
    `;

    html.append(shotMain, shotAi);
    bindLightbox();

    return (k, fwd) => {
      if (fwd) {
        put(accentRule, 110, 123, { sx: 0.05, o: 0 });
        shotMain.style.transition = "none";
        shotAi.style.transition = "none";
        shotMain.style.opacity = "0";
        shotMain.style.transform = "translateY(24px)";
        shotAi.style.opacity = "0";
        shotAi.style.transform = "translateX(36px)";
        shotMain.getBoundingClientRect();
        requestAnimationFrame(() => requestAnimationFrame(() => {
          put(accentRule, 110, 123, { sx: 1, o: 1 });
          shotMain.style.transition = "transform 0.85s cubic-bezier(0.22,1,0.36,1), opacity 0.65s ease";
          shotAi.style.transition = "transform 0.85s cubic-bezier(0.22,1,0.36,1) 0.16s, opacity 0.65s ease 0.16s";
          shotMain.style.opacity = "1";
          shotMain.style.transform = "translateY(0)";
          shotAi.style.opacity = "1";
          shotAi.style.transform = "translateX(0)";
        }));
      } else {
        put(accentRule, 110, 123, { sx: 1, o: 1 });
        shotMain.style.opacity = "1";
        shotMain.style.transform = "translateY(0)";
        shotAi.style.opacity = "1";
        shotAi.style.transform = "translateX(0)";
      }
    };
  });

  /* ==========================================================================
     P2 · 出发点与演进：6 张真实校园网页圆角隔离卡片（图文）→ 物理聚拢工作台 + V0→V2
     ========================================================================== */
  slide("origin", "出发点与演进：从 6+ 割裂网页到电脑版聚合工作台", "", 4, (f, html) => {
    const sites = [
      { name: "Canvas 教学网", sub: "课件 / 作业 / 录播", cls: "blue", col: C.blue, img: "./media/sites/canvas.jpg" },
      { name: "交大邮箱", sub: "1208 封邮件 / SMTP", cls: "blue", col: C.blue, img: "./media/sites/mail.jpg" },
      { name: "教学信息服务网", sub: "课表 / 选课 / 考试", cls: "base", col: C.base, img: "./media/sites/jwc.jpg" },
      { name: "交大云盘", sub: "个人空间 235 GB", cls: "blue", col: C.blue, img: "./media/sites/pan.jpg" },
      { name: "交大问卷平台", sub: "调研创建与回收", cls: "red", col: C.red, img: "./media/sites/survey.jpg" },
      { name: "图书馆座位预约", sub: "多馆余位 / 手机切屏", cls: "red", col: C.red, img: "./media/sites/library.jpg" }
    ];

    // Step 0：极简编辑式痛点导语（无底框）+ 孤岛隔离红虚线
    f.line(110, 174, 1810, 174, C.line, 1.5, 0, 0);
    f.t(110, 158, "痛点出发点：每天在 6+ 互相隔离的校园网页与手机端间反复切换，缺乏电脑版统一高密度工作台", "xs b h", 0, 0);
    f.line(662, 198, 662, 976, C.red, 1.8, 0, 0, { "stroke-dasharray": "9 8", opacity: 0.42 });
    f.line(1258, 198, 1258, 976, C.red, 1.8, 0, 0, { "stroke-dasharray": "9 8", opacity: 0.42 });
    f.line(110, 580, 1810, 580, C.red, 1.8, 0, 0, { "stroke-dasharray": "9 8", opacity: 0.42 });

    // Step 1+ 汇流线 + 无圆角编辑式聚合中枢
    [256, 434, 612].forEach((rowY, idx) => {
      f.path(`M 616,${rowY} C 668,${rowY} 668,434 714,434`, {
        fill: "none",
        stroke: idx === 2 ? C.red : C.blue,
        "stroke-width": 3,
        opacity: 0.72,
        class: "flow-dash"
      }, 1, 99);
    });

    const hub = f.add("g", {}, "", 1, 99);
    hub.append(el("rect", { x: 714, y: 350, width: 146, height: 168, fill: C.blue }));
    hub.append(el("text", { x: 787, y: 412, class: "s b w mid" }, "电脑版"));
    hub.append(el("text", { x: 787, y: 448, class: "s b w mid" }, "聚合工作台"));
    hub.append(el("text", { x: 787, y: 486, class: "xs w mid", opacity: 0.85, style: "font-size:19px" }, "高信息密度"));
    f.arrow(860, 434, 906, 434, C.blue, 3.5, 1, 99);

    const cardEls = sites.map(s => {
      const card = document.createElement("div");
      card.className = `origin-card ${s.cls}`;
      card.innerHTML = `
        <div class="oc-shot"><img src="${s.img}" alt="${esc(s.name)}" data-zoomable></div>
        <div class="oc-foot">
          <div class="oc-left">
            <span class="oc-dot" style="background:${s.col}"></span>
            <span class="oc-title">${esc(s.name)}</span>
          </div>
          <span class="oc-sub">${esc(s.sub)}</span>
        </div>
      `;
      html.append(card);
      return card;
    });

    const shot = document.createElement("div");
    shot.className = "shot-card";
    shot.style.cssText = "left:918px;top:172px;width:892px;opacity:0;transform:translateX(44px)";
    shot.innerHTML = `
      <img src="./media/shots/overview.jpg" alt="学习助手主界面" data-zoomable style="height:500px;object-fit:cover;object-position:top">
      <div class="shot-cap">v2.1.7 实机工作台：截止事项、邮件、公告、Apple 日历与「AI 整理」一屏直达</div>
    `;
    html.append(shot);

    // Step 2+ 底部三步演进轴
    f.line(110, 744, 1810, 744, C.line, 1.5, 2, 99);
    f.line(180, 822, 1720, 822, C.blueMid, 3, 2, 99);

    const stages = [
      { x: 180, code: "V0 · 邮箱连通", desc1: "《程序分析》与魏老师探讨写 SMTP 脚本", desc2: "验证交大账号体系可编程接入", col: C.base },
      { x: 740, code: "V1 · 多源本地基座", desc1: "拉通交大云盘与 Canvas 课件自动下载", desc2: "完成原始资料的本机统一落盘", col: C.blue },
      { x: 1320, code: "V2 · AI 深度加工（本课核心）", desc1: "切入《文本分析与大模型》命题", desc2: "将本地 PPT 与录播加工成结构化知识", col: C.red }
    ];
    stages.forEach(st => {
      f.circle(st.x, 822, 12, C.white, 2, 99, { stroke: st.col, "stroke-width": 4 });
      f.t(st.x + 26, 812, st.code, "s b", 2, 99, { fill: st.col });
      f.t(st.x + 26, 860, st.desc1, "xs", 2, 99);
      f.t(st.x + 26, 894, st.desc2, "xs m", 2, 99);
    });

    // Step 3：无框编辑式红色脉冲与工程命题线
    f.circle(1320, 822, 22, "none", 3, 99, { stroke: C.red, "stroke-width": 2.5, class: "pulse-halo" });
    f.line(110, 948, 1265, 948, C.red, 2.5, 3, 99);
    f.t(110, 992, "本课工程命题：全程坚持交大免费慢模型（低吞吐、有限上下文），如何加工出 AI 可信引用的本地知识？", "xs b h", 3, 99);
    f.arrow(1265, 948, 1316, 846, C.red, 2.5, 3, 99, { dash: "7 6", flow: true });

    bindLightbox();

    return (k) => {
      cardEls.forEach((card, i) => {
        const col3 = i % 3, row2 = Math.floor(i / 3);
        const col2 = i % 2, row3 = Math.floor(i / 2);
        card.style.transitionDelay = (i * 45) + "ms";
        if (k === 0) {
          card.style.transform = `translate(${110 + col3 * 595}px,${202 + row2 * 408}px) scale(1)`;
          card.classList.remove("compact");
        } else {
          card.style.transform = `translate(${110 + col2 * 260}px,${172 + row3 * 178}px) scale(0.475)`;
          card.classList.add("compact");
        }
      });
      shot.style.opacity = k >= 1 ? "1" : "0";
      shot.style.transform = k >= 1 ? "translateX(0px)" : "translateX(44px)";
      shot.style.pointerEvents = k >= 1 ? "auto" : "none";
    };
  });

  /* ==========================================================================
     P3 · 五代版本演进：左拖拽对照 + 右无框编辑式迭代实拍
     ========================================================================== */
  slide("versions", "五代版本演进（v1.0.0 → v2.1.7）：一页滚动细看三大模块迭代", "", 4, (f, html) => {
    const data = window.VERSIONS_DATA;
    const shell = document.createElement("div");
    shell.className = "p3-shell";

    shell.innerHTML = `
      <div class="p3-sticky">
        <div class="p3-pills">
          <button class="vmod-pill active" data-target="mod-overview">01 主工作台概览 (5)</button>
          <button class="vmod-pill" data-target="mod-wiki">02 课程知识库与 Wiki (5)</button>
          <button class="vmod-pill" data-target="mod-ai">03 AI 助手 (4)</button>
        </div>
        <div class="p3-tools">
          <button class="p3-btn" id="p3-cruise">▶ 自动巡航滚动</button>
          <button class="p3-btn" id="p3-toggle">四代总览网格</button>
        </div>
        <div class="p3-prog"><span id="p3-prog-bar"></span></div>
      </div>
      <div class="p3-viewport" id="p3-viewport"></div>
      <div class="p3-quad" id="p3-quad"></div>
    `;
    html.append(shell);

    const vp = shell.querySelector("#p3-viewport");
    const quad = shell.querySelector("#p3-quad");
    const pills = [...shell.querySelectorAll(".vmod-pill")];
    const cruiseBtn = shell.querySelector("#p3-cruise");
    const toggleBtn = shell.querySelector("#p3-toggle");
    const progBar = shell.querySelector("#p3-prog-bar");

    data.scrollModules.forEach(m => {
      const sec = document.createElement("section");
      sec.className = "vmod-sec";
      sec.id = m.id;
      const gridCls = m.steps.length <= 4 ? "n4" : "n5";
      sec.innerHTML = `
        <div class="vmod-head">
          <div class="vmod-title-row">
            <span class="vmod-num">${m.num}</span>
            <div>
              <h3>${esc(m.title)}</h3>
              <p>${esc(m.subtitle)}</p>
            </div>
          </div>
          <span class="vmod-badge">共 ${m.steps.length} 代实拍 · 点击图片放大</span>
        </div>
        <div class="vmod-split">
          <div class="vmod-left">
            <div class="diff-box" data-pct="50">
              <img src="${m.compare.afterImg}" alt="${esc(m.compare.afterVer)}">
              <div class="diff-clip" style="width:50%">
                <img src="${m.compare.beforeImg}" alt="${esc(m.compare.beforeVer)}">
              </div>
              <div class="diff-handle" style="left:50%"><div class="diff-knob">↔</div></div>
              <span class="diff-tag l">${esc(m.compare.beforeVer)}</span>
              <span class="diff-tag r">${esc(m.compare.afterVer)}</span>
            </div>
            <div class="diff-foot">
              <p>${esc(m.compare.summary)}</p>
              <div class="dq-row">
                <span class="dq-kicker">↔ 拖拽红线首尾对比</span>
                <button class="dq-btn" data-set="12">看定型</button>
                <button class="dq-btn" data-set="50">对半</button>
                <button class="dq-btn" data-set="88">看原型</button>
              </div>
            </div>
          </div>
          <div class="vsteps-right ${gridCls}">
            ${m.steps.map(st => `
              <div class="vstep ${st.accent === "red" ? "featured" : ""}">
                <img src="${st.img}" alt="${esc(st.ver)}" data-zoomable>
                <div>
                  <div class="vstep-h">
                    <span class="vstep-ver ${st.accent}">${esc(st.ver)}</span>
                    <span class="vstep-tag">${esc(st.tag)}</span>
                  </div>
                  <div class="vstep-ln"><em class="add">+</em>${esc(st.added)}</div>
                  <div class="vstep-ln"><em class="chg">△</em>${esc(st.changed)}</div>
                </div>
              </div>
            `).join("")}
          </div>
        </div>
      `;
      vp.append(sec);

      const box = sec.querySelector(".diff-box");
      const clip = sec.querySelector(".diff-clip");
      const handle = sec.querySelector(".diff-handle");
      const setPct = pct => {
        const p = Math.max(4, Math.min(96, pct));
        clip.style.width = p + "%";
        handle.style.left = p + "%";
      };
      const moveFromEvent = ev => {
        const r = box.getBoundingClientRect();
        setPct(((ev.clientX - r.left) / r.width) * 100);
      };
      let dragging = false;
      box.addEventListener("pointerdown", ev => { ev.stopPropagation(); dragging = true; box.setPointerCapture(ev.pointerId); moveFromEvent(ev); });
      box.addEventListener("pointermove", ev => { if (dragging) moveFromEvent(ev); });
      box.addEventListener("pointerup", () => { dragging = false; });
      box.addEventListener("pointercancel", () => { dragging = false; });
      sec.querySelectorAll(".dq-btn").forEach(b => {
        b.addEventListener("click", ev => { ev.stopPropagation(); setPct(Number(b.dataset.set)); });
      });
    });

    quad.innerHTML = data.quadrants.map(q => `
      <div class="q-cell">
        <img src="${q.img}" alt="${esc(q.ver)}" data-zoomable>
        <div>
          <h3 class="${q.color}">${esc(q.ver)}</h3>
          <p>${esc(q.desc)}</p>
        </div>
      </div>
    `).join("");

    let cruiseRaf = 0;
    function stopCruise() {
      if (cruiseRaf) cancelAnimationFrame(cruiseRaf);
      cruiseRaf = 0;
      cruiseBtn.classList.remove("active");
      cruiseBtn.textContent = "▶ 自动巡航滚动";
    }
    window.stopVersionCruise = stopCruise;

    function startCruise() {
      setQuadMode(false);
      if (vp.scrollTop >= vp.scrollHeight - vp.clientHeight - 4) vp.scrollTop = 0;
      cruiseBtn.classList.add("active");
      cruiseBtn.textContent = "❚❚ 暂停巡航";
      let last = performance.now();
      const tick = now => {
        const dt = Math.min(48, now - last);
        last = now;
        vp.scrollTop += dt * 0.145;
        if (vp.scrollTop >= vp.scrollHeight - vp.clientHeight - 2) { stopCruise(); return; }
        cruiseRaf = requestAnimationFrame(tick);
      };
      cruiseRaf = requestAnimationFrame(tick);
    }

    function setQuadMode(on) {
      stopCruise();
      quad.classList.toggle("show", on);
      vp.classList.toggle("hide", on);
      toggleBtn.classList.toggle("active", on);
      toggleBtn.textContent = on ? "返回滚动详览" : "四代总览网格";
    }

    const secIds = ["mod-overview", "mod-wiki", "mod-ai"];
    const setActivePill = idx => pills.forEach((p, i) => p.classList.toggle("active", i === idx));

    pills.forEach((p, i) => {
      p.addEventListener("click", ev => {
        ev.stopPropagation();
        setQuadMode(false);
        setActivePill(i);
        const target = vp.querySelector("#" + secIds[i]);
        if (target) vp.scrollTo({ top: target.offsetTop - 4, behavior: "smooth" });
      });
    });
    cruiseBtn.addEventListener("click", ev => { ev.stopPropagation(); cruiseRaf ? stopCruise() : startCruise(); });
    toggleBtn.addEventListener("click", ev => { ev.stopPropagation(); setQuadMode(!quad.classList.contains("show")); });

    vp.addEventListener("scroll", () => {
      const maxS = Math.max(1, vp.scrollHeight - vp.clientHeight);
      progBar.style.width = Math.min(100, (vp.scrollTop / maxS) * 100) + "%";
      let active = 0;
      secIds.forEach((id, i) => {
        const elSec = vp.querySelector("#" + id);
        if (elSec && vp.scrollTop >= elSec.offsetTop - 160) active = i;
      });
      setActivePill(active);
    });
    vp.addEventListener("wheel", () => { if (cruiseRaf) stopCruise(); }, { passive: true });

    bindLightbox();

    return (k) => {
      if (k === 3) {
        setQuadMode(true);
      } else {
        setQuadMode(false);
        setActivePill(k);
        const target = vp.querySelector("#" + secIds[k]);
        if (target) {
          const slideEl = vp.closest(".slide");
          const instant = document.body.classList.contains("still") || slideEl?.classList.contains("still");
          const doScroll = () => {
            const top = Math.max(0, target.offsetTop - 4);
            if (instant) {
              const prev = vp.style.scrollBehavior;
              vp.style.scrollBehavior = "auto";
              vp.scrollTop = top;
              vp.style.scrollBehavior = prev;
            } else {
              vp.scrollTo({ top, behavior: "smooth" });
            }
          };
          doScroll();
          if (instant) requestAnimationFrame(doScroll);
        }
      }
    };
  });

  /* ==========================================================================
     P4 · 完整系统架构：自上而下构建（0→6）+ 纯编辑式无框排印（去 AI 卡片味）
     ========================================================================== */
  slide("architecture", "完整系统架构：自上而下逐步构建四层本地优先体系", "", 7, (f, html) => {
    const NARR = [
      ["0/6 · 架构起点", "从用户每天打开的桌面窗口出发，自上而下拆解：全程交大免费慢模型 · 隐私原文零离机 · 写操作全过确定性代码闸门。"],
      ["1/6 · 桌面交互层", "LAYER 01（React）：聚合五大高频入口，前端通过 window.pywebview.api 下发任务并按游标 GET 增量事件流。"],
      ["2/6 · 安全桥接层", "pywebview IPC 安全桥：不开公网端口、白名单放行指令，拆分「同步直读」与「后台长任务线程」双通道。"],
      ["3/6 · 确定性编排大脑", "LAYER 02（Python）：多源文本清洗、多模态分流与 Critic ≥0.95、BM25 + 647 Wiki 检索与受控智能体编排。"],
      ["4/6 · 本机隐私存储", "LAYER 03（本地落盘）：SQLite 四类业务账本、Markdown 讲义与 647 Wiki、本机加密密钥盒，凭据与原文不离本机。"],
      ["5/6 · 外部模型与校园网", "LAYER 04（零成本复现）：按 10 RPM / 300K TPM 限流接入交大免费 DeepSeek、Qwen 视觉、免费语音站与 MCP。"],
      ["6/6 · 全链路双向贯通", "指令自上而下直达大脑、存储与校内 API，写后回读核验并经游标 GET 实时回传桌面界面。"]
    ];

    const ctrl = document.createElement("div");
    ctrl.className = "p4-ctrl";
    ctrl.innerHTML = `
      <div class="p4-bar">
        <div class="p4-steps">
          ${["0 起点", "1 桌面交互层", "2 安全桥接", "3 编排大脑", "4 本机存储", "5 外部模型", "6 全链路"].map((lbl, i) =>
            `<button class="p4-sbtn" data-step="${i}">${lbl}</button>`
          ).join("")}
        </div>
        <div class="p4-acts">
          <button class="p4-abtn primary" id="p4-auto">▶ 自上而下演示</button>
          <button class="p4-abtn" id="p4-reset">↺ 重置</button>
          <button class="p4-abtn" id="p4-all">全览</button>
        </div>
      </div>
      <div class="p4-narrator">
        <span class="ntag" id="p4-ntag"></span>
        <span class="ntxt" id="p4-ntxt"></span>
      </div>
    `;
    html.append(ctrl);

    const sBtns = [...ctrl.querySelectorAll(".p4-sbtn")];
    const autoBtn = ctrl.querySelector("#p4-auto");
    const resetBtn = ctrl.querySelector("#p4-reset");
    const allBtn = ctrl.querySelector("#p4-all");
    const ntag = ctrl.querySelector("#p4-ntag");
    const ntxt = ctrl.querySelector("#p4-ntxt");

    let archTimer = 0;
    function stopAuto() {
      if (archTimer) clearInterval(archTimer);
      archTimer = 0;
      autoBtn.classList.remove("running");
      autoBtn.textContent = "▶ 自上而下演示";
    }
    window.stopArchAuto = stopAuto;

    sBtns.forEach(b => b.addEventListener("click", ev => { ev.stopPropagation(); stopAuto(); window.DeckAPI?.go(3, Number(b.dataset.step)); }));
    resetBtn.addEventListener("click", ev => { ev.stopPropagation(); stopAuto(); window.DeckAPI?.go(3, 0); });
    allBtn.addEventListener("click", ev => { ev.stopPropagation(); stopAuto(); window.DeckAPI?.go(3, 6); });
    autoBtn.addEventListener("click", ev => {
      ev.stopPropagation();
      if (archTimer) { stopAuto(); return; }
      let curS = 0;
      window.DeckAPI?.go(3, 0);
      autoBtn.classList.add("running");
      autoBtn.textContent = "❚❚ 暂停演示";
      archTimer = setInterval(() => {
        curS++;
        if (curS > 6) { stopAuto(); return; }
        window.DeckAPI?.go(3, curS);
      }, 1700);
    });

    // ---------- 纯瑞士编辑式四层架构舞台 (x: 110..1810, y: 274..985) ----------
    // Step 0：无圆角极简坐标基线蓝图
    const bp = f.add("g", {}, "", 0, 0);
    bp.append(el("line", { x1: 110, y1: 286, x2: 1810, y2: 286, stroke: C.ink, "stroke-width": 2 }));
    bp.append(el("line", { x1: 110, y1: 966, x2: 1810, y2: 966, stroke: C.line, "stroke-width": 1.5 }));
    bp.append(el("text", { x: 110, y: 510, class: "serif xl b c" }, "自上而下构建四层本地优先体系"));
    bp.append(el("text", { x: 110, y: 580, class: "s m" }, "① 全程交大免费慢模型（零成本可复现）    ·    ② 隐私原文永不离机    ·    ③ 写操作全过确定性代码闸门"));
    bp.append(el("text", { x: 110, y: 642, class: "xs b h" }, "按 → 键或点击「▶ 自上而下演示」，从用户桌面逐层向下穿透至存储与校内模型 →"));

    // 1. LAYER 01 · 顶部 React 桌面交互层 (k >= 1) — 纯编辑式横排，零圆角小盒！
    const l1 = f.add("g", { class: "mv" });
    l1.append(el("line", { x1: 0, y1: 0, x2: 1700, y2: 0, stroke: C.blue, "stroke-width": 3.5 }));
    l1.append(el("line", { x1: 0, y1: 122, x2: 1700, y2: 122, stroke: C.line, "stroke-width": 1.5 }));
    l1.append(el("text", { x: 0, y: 38, class: "s b c" }, "LAYER 01  ·  React 桌面交互工作台"));
    l1.append(el("text", { x: 1700, y: 38, class: "xs m end mono", style: "font-size:19px" }, "window.pywebview.api.start_ai_task()  /  GET get_ai_task_events(after_seq)"));

    const entries = [
      ["01 学习概览", "截止 / 邮件 / 日程聚合", C.ink],
      ["02 讲义与 Wiki", "647 知识点秒搜定位", C.ink],
      ["03 录播字幕", "关键词定位时间戳秒跳", C.ink],
      ["04 AI 智能体助手", "流式推理 / 自主创造", C.red],
      ["05 问卷与日历", "原生交互与外部联动", C.ink]
    ];
    entries.forEach(([t, sub, col], i) => {
      const ex = i * 340;
      if (i > 0) l1.append(el("line", { x1: ex - 18, y1: 60, x2: ex - 18, y2: 108, stroke: C.line, "stroke-width": 1.4 }));
      l1.append(el("text", { x: ex, y: 80, class: "xs b", fill: col, style: "font-size:22px" }, t));
      l1.append(el("text", { x: ex, y: 108, class: "xs m", style: "font-size:18.5px" }, sub));
    });

    // 2. pywebview 安全桥接层 (k >= 2) — 利落锐角水平主带
    f.arrow(510, 404, 510, 452, C.blue, 3, 2, 99, { flow: true });
    f.t(528, 434, "POST 任务 / 同步快读", "xs c", 2, 99, { style: "font-size:19px" });
    f.arrow(1410, 452, 1410, 404, C.red, 3, 2, 99, { flow: true });
    f.t(1428, 434, "GET 增量事件流回传", "xs h", 2, 99, { style: "font-size:19px" });

    const bridge = f.add("g", { class: "mv" });
    bridge.append(el("rect", { x: -850, y: -26, width: 1700, height: 52, fill: C.blue }));
    bridge.append(el("text", { x: -826, y: 8, class: "xs b w", style: "font-size:22px" }, "pywebview 桌面 IPC 安全桥接"));
    bridge.append(el("text", { x: 826, y: 8, class: "xs w end", opacity: 0.9, style: "font-size:20px" }, "白名单方法放行  ·  零公网监听端口  ·  同步直读 & 后台长任务双线程"));

    // 3. LAYER 02 · Python 确定性编排大脑 (k >= 3) — 顶部深蓝线 + 两条竖线，零外框卡片！
    f.arrow(510, 506, 510, 560, C.blue, 3, 3, 99, { flow: true });
    f.arrow(1410, 560, 1410, 506, C.red, 3, 3, 99, { flow: true });

    const l2 = f.add("g", { class: "mv" });
    l2.append(el("line", { x1: 0, y1: 0, x2: 1700, y2: 0, stroke: C.ink, "stroke-width": 2.5 }));
    l2.append(el("line", { x1: 0, y1: 186, x2: 1700, y2: 186, stroke: C.line, "stroke-width": 1.5 }));
    l2.append(el("text", { x: 0, y: 38, class: "s b c" }, "LAYER 02  ·  Python 确定性编排大脑"));
    l2.append(el("text", { x: 1700, y: 38, class: "xs m end" }, "用确定性文本工程与状态机，补齐免费慢模型吞吐与上下文短板"));

    const pillars = [
      { t: "01 多源采集与文本清洗", l1: "Canvas 课件 · 录播字幕 · 云盘 · SMTP 邮箱", l2: "按字符预算提取 PDF/Word · 敏感凭据正则脱敏", col: C.blue },
      { t: "02 多模态分流与知识索引", l1: "纯文本地直提 vs Qwen 视觉识图 · 逐页断点", l2: "Critic 数字门槛 ≥0.95 · BM25(k1=1.5,b=0.75) + Wiki", col: C.red },
      { t: "03 受控智能体与安全闸门", l1: "按需加载 Skill / MCP · max_steps 与哈希缓存", l2: "24 位问卷版本指纹 · 10 RPM / 300K TPM 限流", col: C.ink }
    ];
    pillars.forEach((pl, i) => {
      const px = i * 574;
      if (i > 0) l2.append(el("line", { x1: px - 24, y1: 60, x2: px - 24, y2: 168, stroke: C.line, "stroke-width": 1.5 }));
      l2.append(el("text", { x: px, y: 88, class: "s b", fill: pl.col, style: "font-size:24px" }, pl.t));
      l2.append(el("text", { x: px, y: 126, class: "xs", fill: C.ink, style: "font-size:20.5px" }, pl.l1));
      l2.append(el("text", { x: px, y: 160, class: "xs m", style: "font-size:19.5px" }, pl.l2));
    });

    // 4. LAYER 03 · 本机隐私存储 (左下，k >= 4) — 纯顶线 + 三列排印，零盒子！
    f.arrow(510, 750, 510, 818, C.blue, 3, 4, 99, { flow: true });
    f.t(528, 790, "SQLite 事务落盘 / Wiki 索引直读", "xs c", 4, 99, { style: "font-size:19px" });

    const l3 = f.add("g", { class: "mv" });
    l3.append(el("line", { x1: 0, y1: 0, x2: 816, y2: 0, stroke: C.blue, "stroke-width": 3 }));
    l3.append(el("line", { x1: 0, y1: 152, x2: 816, y2: 152, stroke: C.line, "stroke-width": 1.2 }));
    l3.append(el("text", { x: 0, y: 38, class: "s b c" }, "LAYER 03  ·  本机隐私存储（原文永不外传）"));
    [
      ["SQLite 四类账本", "sessions/tasks/traces/usage"],
      ["Markdown & Wiki", "全量校正讲义 · 647 词条"],
      ["本机加密密钥盒", "Cookie / 邮箱凭据隔离"]
    ].forEach(([t1, t2], i) => {
      const bx = i * 278;
      if (i > 0) l3.append(el("line", { x1: bx - 14, y1: 64, x2: bx - 14, y2: 132, stroke: C.ghost, "stroke-width": 1.5 }));
      l3.append(el("text", { x: bx, y: 88, class: "xs b", fill: C.ink, style: "font-size:21px" }, t1));
      l3.append(el("text", { x: bx, y: 122, class: "xs m", style: "font-size:16.5px" }, t2));
    });

    // 5. LAYER 04 · 外部模型与校园网 (右下，k >= 5) — 纯深红顶线 + 四列排印，零盒子！
    f.arrow(1410, 750, 1410, 818, C.red, 3, 5, 99, { flow: true });
    f.t(1428, 790, "10 RPM 限流外发 / 写后平台回读", "xs h", 5, 99, { style: "font-size:19px" });

    const l4 = f.add("g", { class: "mv" });
    l4.append(el("line", { x1: 0, y1: 0, x2: 816, y2: 0, stroke: C.red, "stroke-width": 3 }));
    l4.append(el("line", { x1: 0, y1: 152, x2: 816, y2: 152, stroke: C.line, "stroke-width": 1.2 }));
    l4.append(el("text", { x: 0, y: 38, class: "s b h" }, "LAYER 04  ·  外部模型与校园网（零成本复现）"));
    [
      ["交大 DeepSeek", "主力推理 / 函数调用"],
      ["Qwen 视觉", "公式图表页识图"],
      ["免费语音站", "0 成本口述转写"],
      ["校园网 / MCP", "问卷 / 水源 / 日历"]
    ].forEach(([t1, t2], i) => {
      const bx = i * 206;
      if (i > 0) l4.append(el("line", { x1: bx - 12, y1: 64, x2: bx - 12, y2: 132, stroke: C.ghost, "stroke-width": 1.5 }));
      l4.append(el("text", { x: bx, y: 88, class: "xs b", fill: C.ink, style: "font-size:21px" }, t1));
      l4.append(el("text", { x: bx, y: 122, class: "xs m", style: "font-size:17.5px" }, t2));
    });

    // 6. Step 6：纯净双色实时闭环数据流微粒（绝不穿越文字，沿主轨与箭头精准运动）
    const liveG = f.add("g", {}, "", 6, 99);
    const paths = [
      { d: "M 510,404 L 510,560 L 510,750 L 510,820", col: C.blue, dur: "2.8s", begin: "0s" },
      { d: "M 510,750 L 1410,750 L 1410,820", col: C.red, dur: "2.4s", begin: "0.5s" },
      { d: "M 1410,820 L 1410,560 L 1410,404", col: C.red, dur: "2.6s", begin: "1.1s" }
    ];
    paths.forEach(pp => {
      const c = el("circle", { r: 7, fill: pp.col, stroke: "#FFF", "stroke-width": 2.5 });
      c.append(el("animateMotion", { dur: pp.dur, begin: pp.begin, repeatCount: "indefinite", path: pp.d }));
      liveG.append(c);
    });

    return (k) => {
      sBtns.forEach((b, i) => {
        b.classList.toggle("active", i === k);
        b.classList.toggle("done", i < k);
      });
      ntag.textContent = NARR[k][0];
      ntxt.textContent = NARR[k][1];

      // 严格自上而下依次装配：1 Layer01 -> 2 Bridge -> 3 Layer02 -> 4 Layer03 -> 5 Layer04 -> 6 全链路
      put(l1, 110, k >= 1 ? 280 : 252, { o: k >= 1 ? 1 : 0 });
      put(bridge, 960, 480, { sx: k >= 2 ? 1 : 0.04, o: k >= 2 ? 1 : 0 });
      put(l2, 110, k >= 3 ? 564 : 536, { o: k >= 3 ? 1 : 0 });
      put(l3, 110, k >= 4 ? 822 : 792, { o: k >= 4 ? 1 : 0 });
      put(l4, 994, k >= 5 ? 822 : 792, { o: k >= 5 ? 1 : 0 });
    };
  });

  /* ==========================================================================
     P5 · 多模态知识加工：去圆角卡片化！用纯锐角阶段轨 + 12 页实体物理分流与拦截
     ========================================================================== */
  slide("multimodal", "多模态知识加工：免费慢模型下的分流、分块与 Critic 审校", "", 5, (f, html) => {
    html.append(createVideoWidget({
      left: 110, top: 170, width: 880,
      file: "01_media_jump.mp4",
      poster: "./media/posters/01_media_jump.jpg",
      badge: "▶ 实录 01 · 23 s",
      caption: "《管理会计》上院 202：搜“案例”命中 1/2 → 12:00 秒跳录播并切看讲义"
    }));

    f.line(110, 838, 990, 838, C.line, 1.5);
    [
      ["42 页课件基准", "纯文字直提 + 视觉分流", C.blue],
      ["10 条课程术语", "分块精炼锁定专业名词", C.ink],
      ["≥0.95 数字门槛", "漂移草稿程序硬拦截", C.red]
    ].forEach(([t1, t2, col], i) => {
      const x = 110 + i * 300;
      f.t(x, 886, t1, "s b", undefined, 99, { fill: col });
      f.t(x, 924, t2, "xs m");
    });

    f.line(1022, 166, 1022, 956, C.line, 1.5);

    // 阶段 1–5：纯编辑式顶部细线划分（零圆角盒、零淡彩填充背景、严格蓝+红+中性灰！）
    f.line(1055, 206, 1810, 206, C.ink, 2, 0, 99);
    f.t(1055, 194, "01 输入 42 页混合 PPT/PDF（蓝=纯文字，红=公式图表）", "xs b c", 0, 99);

    f.line(1055, 336, 1498, 336, C.blue, 2.5, 1, 99);
    f.t(1055, 324, "02a 纯文字本地直提（零模型开销）", "xs b c", 1, 99);
    f.line(1522, 336, 1810, 336, C.red, 2.5, 1, 99);
    f.t(1522, 324, "02b Qwen 识图 + 断点", "xs b h", 1, 99);

    f.t(1055, 474, "03 按免费模型上下文切 3 块 + 注入 10 条课程术语", "xs b", 2, 99);
    [0, 1, 2].forEach(c => {
      const cx = 1055 + c * 258;
      f.line(cx, 488, cx + 236, 488, C.blueMid, 2, 2, 99);
      f.t(cx, 514, `上下文块 ${c + 1} · 术语锁定`, "xs m", 2, 99, { style: "font-size:19px" });
    });

    f.t(1055, 620, "04 多轮 Critic 审校 + 确定性数字核验（防模型改错）", "xs b h", 3, 99);
    f.line(1055, 634, 1540, 634, C.blue, 2.5, 3, 99);
    f.t(1055, 662, "✓ 改动回指原编号 · 核验放行", "xs b c", 3, 99, { style: "font-size:20px" });
    f.line(1560, 628, 1560, 760, C.red, 3.5, 3, 99, { "stroke-dasharray": "6 5" });
    f.line(1580, 634, 1810, 634, C.red, 2.5, 3, 99);
    f.t(1695, 662, "✗ 数字 <0.95 拦截", "xs b h mid", 3, 99, { style: "font-size:20px" });

    f.line(1055, 810, 1810, 810, C.ink, 2.5, 4, 99);
    f.t(1055, 844, "05 最终底座：PPT 精炼讲义 + 课堂录屏口述合一（校正 Markdown）", "xs b c", 4, 99);

    // 12 个锐角真实文档页条 (rx=0，完全匹配 SplitJoin 的锐利几何感)
    const visualIdx = new Set([2, 5, 8, 10]);
    const blueList = [0, 1, 3, 4, 6, 7, 9, 11];
    const redList = [2, 5, 8, 10];
    const pages = Array.from({ length: 12 }, (_, i) => {
      const isVis = visualIdx.has(i);
      return { el: f.bar(46, 22, isVis ? C.red : C.blue, 0), isVis, i };
    });

    // 3 条深墨录屏口述考点条（Step 4 合流）
    const audioBars = [0, 1, 2].map(() => f.bar(86, 22, C.ink, 0));
    f.t(1622, 930, "课堂录屏口述考点 ×3 合流", "xs b mid", 4, 99, { style: "font-size:19px" });

    return (k) => {
      pages.forEach(({ el: b, isVis, i }) => {
        let x, y, fill = isVis ? C.red : C.blue, sx = 1;
        if (k === 0) {
          x = 1086 + i * 62;
          y = 248;
        } else if (k === 1) {
          if (!isVis) { x = 1086 + blueList.indexOf(i) * 54; y = 382; }
          else { x = 1554 + redList.indexOf(i) * 68; y = 382; }
        } else if (k === 2) {
          x = 1086 + Math.floor(i / 4) * 258 + (i % 4) * 56;
          y = 550;
        } else if (k === 3) {
          if (i === 8) { x = 1695; y = 708; fill = C.red; sx = 1.45; }
          else {
            const pIdx = i > 8 ? i - 1 : i;
            x = 1094 + (pIdx % 6) * 74;
            y = 696 + Math.floor(pIdx / 6) * 34;
            fill = C.blue;
          }
        } else {
          x = 1090 + (i % 6) * 60;
          y = 880 + Math.floor(i / 6) * 32;
          fill = C.blue;
          sx = 0.92;
        }
        put(b, x, y, { fill, sx, o: 1, delay: i * 26 });
      });

      audioBars.forEach((ab, i) => {
        put(ab, k >= 4 ? 1522 + i * 100 : 1960, 888, { o: k >= 4 ? 1 : 0, delay: 140 + i * 70 });
      });
    };
  });

  /* ==========================================================================
     P6 · 检索演进：彻底去圆角人机卡片！原始碎片条 → 真实 Markdown 树形目录 + 双色 BM25
     ========================================================================== */
  slide("retrieval", "检索演进：从慢 RAG 到 LLM Wiki 与 BM25 实证对照", "", 4, (f, html) => {
    f.t(110, 186, "检索范式转向：常规慢 RAG  →  离线预编译 LLM Wiki", "s b c");
    f.line(110, 204, 900, 204, C.ink, 2);

    // Step 0：右侧深红瓶颈竖线（无圆角框）
    f.line(540, 224, 540, 444, C.red, 3, 0, 0, { "stroke-dasharray": "7 6" });
    f.t(568, 266, "常规 RAG 向量检索瓶颈", "s b h", 0, 0);
    f.t(568, 314, "· 实时切片 + 免费慢模型重排", "xs", 0, 0);
    f.t(568, 354, "· 跨页语义断裂，检索延迟高", "xs h b", 0, 0);
    f.t(568, 394, "· 上下文拼装杂乱导致回答幻觉", "xs m", 0, 0);

    // Step 1+：真实层级 Markdown Wiki 目录树骨架（纯排印细线，零圆角按钮！）
    const tree = f.add("g", {}, "", 1, 99);
    tree.append(el("text", { x: 110, y: 244, class: "xs b c mono", style: "font-size:21px" }, "course_wiki/  （离线预编译结构化目录 · 提问直达考点）"));
    tree.append(el("line", { x1: 126, y1: 258, x2: 126, y2: 422, stroke: C.blue, "stroke-width": 2 }));
    [
      [292, "课程概览与考核方式.md", "锁定期末占比与作业要求"],
      [352, "概念词条库（647 知识点）.md", "跨 8 门课结构化标签索引"],
      [412, "讲义与录播双锚点.md", "精准回指原页码与时间戳"]
    ].forEach(([ty, pathTxt, desc]) => {
      tree.append(el("line", { x1: 126, y1: ty - 6, x2: 160, y2: ty - 6, stroke: C.blue, "stroke-width": 2 }));
      tree.append(el("text", { x: 174, y: ty, class: "xs b", fill: C.ink, style: "font-size:21px" }, pathTxt));
      tree.append(el("text", { x: 540, y: ty, class: "xs m", style: "font-size:20px" }, desc));
    });

    // 8 条原始文本切片条（Step 0 杂乱碰撞瓶颈 → Step 1 物理滑行收束为目录左侧的 3 组结构化索引刻度条）
    const scatterPos = [
      [190, 248], [355, 236], [248, 298], [415, 286],
      [175, 350], [330, 344], [430, 392], [235, 412]
    ];
    const rawStrips = scatterPos.map((_, i) => f.bar(i % 2 ? 128 : 96, 14, i % 3 === 0 ? C.red : C.base, 0));

    // 左下：v2.1.7 课程 Wiki 真机实拍（Step 1+ 滑入）
    const wikiShot = document.createElement("div");
    wikiShot.className = "shot-card";
    wikiShot.style.cssText = "left:110px;top:466px;width:790px;opacity:0;transform:translateY(28px)";
    wikiShot.innerHTML = `
      <img src="./media/versions/v2.1.7-wiki.jpg" alt="647 知识点课程 Wiki 实拍" data-zoomable style="height:460px;object-fit:cover;object-position:top">
      <div class="shot-cap">v2.1.7 真机实拍：8 门课程自动沉淀 647 个知识点，按课程与标签秒级定位</div>
    `;
    html.append(wikiShot);

    // 右侧：纯双色 BM25 实证对照图 (k1=1.5, b=0.75)
    f.line(938, 166, 938, 960, C.line, 1.5);
    const bm = window.CHARTS_DATA.bm25;
    f.t(972, 186, "BM25 排序实证对照（k1=1.5, b=0.75 · 14 查询宏平均）", "s b c");

    f.rect(972, 212, 22, 14, "#BAC8DB");
    f.t(1004, 226, "现行基线（字面 OR + 目录序）", "xs m", undefined, 99, { style: "font-size:19.5px" });
    f.rect(1340, 212, 22, 14, C.blue);
    f.t(1372, 226, "BM25 排序", "xs b c", undefined, 99, { style: "font-size:19.5px" });
    f.rect(1515, 212, 22, 14, C.red);
    f.t(1547, 226, "首条翻倍突破", "xs b h", undefined, 99, { style: "font-size:19.5px" });

    const yBase = 640, maxH = 350;
    [0, 25, 50, 75, 100].forEach(v => {
      const y = yBase - (v / 100) * maxH;
      f.line(1036, y, 1805, y, v === 0 ? C.ink : C.ghost, v === 0 ? 2 : 1.5);
      f.t(1024, y + 6, v + "%", "xs m end mono", undefined, 99, { style: "font-size:18.5px" });
    });

    const baseBars = [], bmBars = [];
    bm.metrics.forEach((m, i) => {
      const gx = 1134 + i * 190;
      f.t(gx, yBase + 40, m.key, `xs b mid ${m.highlight ? "h" : ""}`);

      const b1 = f.add("rect", { x: -32, y: -maxH, width: 64, height: maxH, fill: "#BAC8DB", class: "mv", style: "cursor:pointer" });
      const b2 = f.add("rect", { x: -32, y: -maxH, width: 64, height: maxH, fill: m.highlight ? C.red : C.blue, class: "mv", style: "cursor:pointer" });

      const tipHtml = `<b>${esc(m.key)}</b><br>现行基线：${m.baseline.toFixed(2)}%<br>BM25 排序：<b>${m.bm25.toFixed(2)}%</b>（${esc(m.delta)}）<br>${esc(m.note)}`;
      [b1, b2].forEach(rect => {
        rect.addEventListener("mousemove", ev => showTip(ev, tipHtml));
        rect.addEventListener("mouseleave", hideTip);
      });

      f.t(gx - 36, yBase - (m.baseline / 100) * maxH - 12, m.baseline.toFixed(1) + "%", "xs m mid mono", 2, 99, { style: "font-size:18.5px" });
      f.t(gx + 36, yBase - (m.bm25 / 100) * maxH - 12, m.bm25.toFixed(1) + "%", `xs b mid mono ${m.highlight ? "h" : "c"}`, 3, 99, { style: "font-size:20px" });

      baseBars.push({ el: b1, x: gx - 36, val: m.baseline });
      bmBars.push({ el: b2, x: gx + 36, val: m.bm25 });
    });

    // 无胶囊标注：纯红色高对比度字标 + 细横线
    f.line(1086, 294, 1252, 294, C.red, 2, 3, 99);
    f.t(1169, 284, "+42.86 pp 首条翻倍", "xs b h mid", 3, 99, { style: "font-size:21px" });

    // 右下：严格双色三栏误差诊断
    f.line(972, 722, 1810, 722, C.ink, 1.8, 3, 99);
    [
      ["精确术语翻倍", "Precision@1 85.71%", "20 次乱序均保持稳定", C.blue],
      ["同义词 2/14 漏检", "纯字面难覆近义词", "需本地向量检索补齐", C.red],
      ["无答案拒答缺口", "2 条无答案仍返回", "下一步接入置信拒答阈值", C.ink]
    ].forEach(([h, l1, l2, col], i) => {
      const x = 972 + i * 284;
      f.t(x, 770, h, "s b", 3, 99, { fill: col, style: "font-size:24px" });
      f.t(x, 814, l1, "xs", 3, 99);
      f.t(x, 850, l2, "xs m", 3, 99, { style: "font-size:20px" });
    });

    return (k) => {
      rawStrips.forEach((bar, i) => {
        if (k === 0) {
          put(bar, scatterPos[i][0], scatterPos[i][1], { sx: 1, o: 0.9, fill: i % 3 === 0 ? C.red : C.base, delay: i * 25 });
        } else {
          // 原始杂乱碎片直接缩收并归入 3 行 Wiki 树主干左侧的蓝点/细标，彻底让位给真实树形目录！
          const row = i % 3;
          put(bar, 126, 286 + row * 60, { sx: 0.08, o: 0, delay: i * 22 });
        }
      });

      wikiShot.style.opacity = k >= 1 ? "1" : "0";
      wikiShot.style.transform = k >= 1 ? "translateY(0px)" : "translateY(28px)";
      wikiShot.style.pointerEvents = k >= 1 ? "auto" : "none";

      baseBars.forEach((b, i) => put(b.el, b.x, yBase, { sy: k >= 2 ? b.val / 100 : 0.002, o: k >= 2 ? 1 : 0, delay: i * 55 }));
      bmBars.forEach((b, i) => put(b.el, b.x, yBase, { sy: k >= 3 ? b.val / 100 : 0.002, o: k >= 3 ? 1 : 0, delay: i * 65 }));
    };
  });

  /* ==========================================================================
     P7 · 能力跃迁：双真机录屏 + 严格双色 4 站跃迁轨
     ========================================================================== */
  slide("agent-leap", "能力跃迁：接入 Skill / MCP，从“只读查资料”迈向“自主创造”", "", 3, (f, html) => {
    html.append(createVideoWidget({
      left: 110, top: 158, width: 825,
      file: "02_survey_agent.mp4",
      poster: "./media/posters/02_survey_agent.jpg",
      badge: "▶ 实录 02 · 15 s",
      badgeCls: "red",
      caption: "自主创造：自然语言新建《文本分析课程体验》交大问卷并回读确认"
    }));
    html.append(createVideoWidget({
      left: 985, top: 158, width: 825,
      file: "03_shuiyuan_agent.mp4",
      poster: "./media/posters/03_shuiyuan_agent.jpg",
      badge: "▶ 实录 03 · 13 s",
      caption: "校园调研：水源社区多轮检索《线性代数》经验，产出结构化汇总"
    }));

    f.line(110, 774, 1810, 774, C.line, 1.5);
    const sx = [230, 685, 1195, 1680];
    const cy = 846;

    f.line(sx[0], cy, sx[3], cy, C.ghost, 5);
    f.line(sx[0], cy, sx[1], cy, C.blue, 4.5, 0, 99);
    f.line(sx[1], cy, sx[2], cy, C.red, 4.5, 1, 99);
    f.line(sx[2], cy, sx[3], cy, C.ink, 4.5, 2, 99);

    f.path(`M ${sx[1]},${cy - 18} Q ${(sx[1] + sx[2]) / 2},${cy - 76} ${sx[2]},${cy - 18}`, {
      fill: "none", stroke: C.red, "stroke-width": 2.5, "stroke-dasharray": "7 6", class: "flow-dash"
    }, 1, 99);
    f.t((sx[1] + sx[2]) / 2, cy - 52, "能力跃迁：只读查询 → 受控写操作", "xs b h mid halo", 1, 99);

    const stations = [
      { t: "01 自然语言任务", d: "“新建一份课程体验问卷”", col: C.blue, from: 0 },
      { t: "02 按需 Skill / MCP", d: "只读优先 · 最小工具权限锁", col: C.blue, from: 0 },
      { t: "03 自主创造闭环", d: "交大问卷 · 水源 · 图书馆 · Office", col: C.red, from: 1 },
      { t: "04 写后平台回读", d: "campus_survey_read 强制核验", col: C.ink, from: 2 }
    ];
    stations.forEach((st, i) => {
      f.circle(sx[i], cy, 15, C.white, 0, 99, { stroke: C.line, "stroke-width": 3.5 });
      f.circle(sx[i], cy, 15, C.white, st.from, 99, { stroke: st.col, "stroke-width": 4.5 });
      f.t(sx[i], cy + 50, st.t, "s b mid", st.from, 99, { fill: st.col });
      f.t(sx[i], cy + 84, st.d, "xs m mid", st.from, 99);
    });

    const halo = f.circle(0, 0, 25, "none", undefined, 99, { stroke: C.blue, "stroke-width": 2.2, class: "dot pulse-halo" });
    const runner = f.dot(10, C.blue);

    return (k) => {
      const targetX = k === 0 ? sx[1] : k === 1 ? sx[2] : sx[3];
      const col = k === 0 ? C.blue : k === 1 ? C.red : C.ink;
      put(runner, targetX, cy, { fill: col });
      put(halo, targetX, cy, { stroke: col, fill: "none" });
    };
  });
})();
