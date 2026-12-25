/**
 * P1–P7 国际编辑式状态驱动幻灯片（1920×1080）
 * 视觉纪律：纯白画布 · 仅交大主蓝 (#0B4F9C) + 交大深红 (#C0262D) + 中性灰黑；
 * 零装饰性卡片、零胶囊标签、零渐变阴影（仅 P2 依要求用 6 张圆角图文实拍表现网页孤岛聚合）。
 */
(function () {
  const { C, esc, el, put, slide, createVideoWidget, showTip, hideTip, bindLightbox } = window.DeckCore;

  /* ==========================================================================
     P1 · 封面：国际杂志非对称编辑式构图（左：极简主标题、小组成员与项目入口；右：主工作台 + 官网双图）
     ========================================================================== */
  slide("cover", "", "", 1, (f, html) => {
    // 左侧舒展编辑式主排印区 (x: 110..816)
    f.t(110, 204, "上海交通大学", "serif b c", undefined, 99, { style: "font-size:86px;letter-spacing:2px" });
    f.t(110, 314, "学习助手", "serif b c", undefined, 99, { style: "font-size:86px;letter-spacing:2px" });
    f.t(478, 306, "v2.1.7", "mono b h", undefined, 99, { style: "font-size:34px" });

    f.t(110, 392, "本地优先的校园多源聚合与受控大模型工作台", "l m", undefined, 99, { style: "font-size:30px" });
    f.line(110, 444, 816, 444, C.ink, 2.2);
    const accentRule = f.add("rect", { x: 0, y: 0, width: 92, height: 5, fill: C.red, class: "mv" });

    f.t(110, 514, "汇报人：周济睿", "s b", undefined, 99, { style: "font-size:27px" });
    f.t(110, 568, "小组成员：胡凌恺、姜一展、汪胜洋、柳越卿", "s m", undefined, 99, { style: "font-size:23.5px" });
    f.line(110, 610, 816, 610, C.line, 1.4);

    const links = document.createElement("div");
    links.className = "cover-links";
    links.innerHTML = `
      <div class="r"><span class="l">项目源码</span><a href="https://github.com/Augety-silence/sjtu-learning-assistant" target="_blank" rel="noopener">github.com/Augety-silence/sjtu-learning-assistant</a></div>
      <div class="r"><span class="l">展示官网</span><a href="https://augety.top/sjtu-learning-assistant/" target="_blank" rel="noopener">augety.top/sjtu-learning-assistant/</a></div>
      <div class="r"><span class="l">评估报告</span><a href="https://my.feishu.cn/docx/SaqNdz2rHoofdsxBmIlcNHwMnhh" target="_blank" rel="noopener">飞书 · 完整项目评估与提效证据报告</a></div>
    `;

    const qrBlock = document.createElement("div");
    qrBlock.className = "cover-qr";
    qrBlock.innerHTML = `
      <img src="./media/shots/site_qr.png" alt="扫码访问展示官网 augety.top/sjtu-learning-assistant/" data-zoomable>
      <div class="cover-qr-info">
        <div class="cover-qr-title">扫码访问项目展示官网</div>
        <div class="cover-qr-url">https://augety.top/sjtu-learning-assistant/</div>
        <div class="cover-qr-sub">手机扫码直达 · 支持查看功能演示与下载双端安装包</div>
      </div>
    `;
    html.append(links, qrBlock);

    // 右侧：纯双图展示（上：软件首页截图；下：项目官网动态 GIF）
    f.line(874, 96, 874, 984, C.line, 1.5);

    const shotMain = document.createElement("div");
    shotMain.className = "cover-visual";
    shotMain.style.cssText = "left:916px;top:96px;width:894px;";
    shotMain.innerHTML = `
      <img src="./media/shots/overview.jpg" alt="学习助手首页截图" data-zoomable style="height:430px;object-fit:cover;object-position:top">
    `;

    const shotWeb = document.createElement("div");
    shotWeb.className = "cover-visual accent";
    shotWeb.style.cssText = "left:916px;top:548px;width:894px;";
    shotWeb.innerHTML = `
      <img src="./media/gifs/00_website_demo.gif" alt="学习助手展示官网动态演示" data-zoomable style="height:448px;object-fit:cover;object-position:top">
    `;

    html.append(shotMain, shotWeb);
    bindLightbox();

    return (k, fwd) => {
      if (fwd) {
        put(accentRule, 110, 441, { sx: 0.05, o: 0 });
        shotMain.style.transition = "none";
        shotWeb.style.transition = "none";
        shotMain.style.opacity = "0";
        shotMain.style.transform = "translateY(24px)";
        shotWeb.style.opacity = "0";
        shotWeb.style.transform = "translateX(36px)";
        shotMain.getBoundingClientRect();
        requestAnimationFrame(() => requestAnimationFrame(() => {
          put(accentRule, 110, 441, { sx: 1, o: 1 });
          shotMain.style.transition = "transform 0.85s cubic-bezier(0.22,1,0.36,1), opacity 0.65s ease";
          shotWeb.style.transition = "transform 0.85s cubic-bezier(0.22,1,0.36,1) 0.16s, opacity 0.65s ease 0.16s";
          shotMain.style.opacity = "1";
          shotMain.style.transform = "translateY(0)";
          shotWeb.style.opacity = "1";
          shotWeb.style.transform = "translateX(0)";
        }));
      } else {
        put(accentRule, 110, 441, { sx: 1, o: 1 });
        shotMain.style.opacity = "1";
        shotMain.style.transform = "translateY(0)";
        shotWeb.style.opacity = "1";
        shotWeb.style.transform = "translateX(0)";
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

    // Step 0：直接展示 6 张散落倾角卡片，无多余痛点导语行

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
    shot.innerHTML = `<img src="./media/shots/overview.jpg" alt="学习助手主界面" data-zoomable style="height:534px;object-fit:cover;object-position:top">`;
    html.append(shot);

    // Step 2+ 底部三步演进轴（附三阶段真实缩略图，去掉冗余人物提及）
    f.line(110, 738, 1810, 738, C.line, 1.5, 2, 99);

    const stages = [
      {
        x: 110, code: "V0 · 邮箱连通",
        desc1: "自主编写 SMTP 邮箱收发脚本",
        desc2: "验证交大账号体系可编程接入",
        col: C.base, img: "./media/sites/mail.jpg", alt: "V0 邮箱连通"
      },
      {
        x: 695, code: "V1 · 多源本地基座",
        desc1: "拉通交大云盘与 Canvas 课件",
        desc2: "完成原始资料的本机统一落盘",
        col: C.blue, img: "./media/versions/v1.0.0-overview.jpg", alt: "V1 多源本地基座"
      },
      {
        x: 1280, code: "V2 · AI 深度加工",
        desc1: "切入《文本分析与大模型》命题",
        desc2: "将 PPT 与录播加工成结构化知识",
        col: C.red, img: "./media/versions/v2.1.7-wiki.jpg", alt: "V2 AI 深度加工"
      }
    ];
    const stageThumbEls = stages.map((st, idx) => {
      if (idx > 0) f.arrow(st.x - 38, 816, st.x - 10, 816, C.blueMid, 2.8, 2, 99);
      f.t(st.x + 164, 796, st.code, "s b", 2, 99, { fill: st.col, style: "font-size:24px" });
      f.t(st.x + 164, 834, st.desc1, "xs", 2, 99, { style: "font-size:20px" });
      f.t(st.x + 164, 864, st.desc2, "xs m", 2, 99, { style: "font-size:18.5px" });

      const thumb = document.createElement("div");
      thumb.className = "p2-stage-img";
      thumb.style.cssText = `left:${st.x}px;top:768px;opacity:0;transform:translateY(14px)`;
      thumb.innerHTML = `<img src="${st.img}" alt="${esc(st.alt)}" data-zoomable>`;
      html.append(thumb);
      return thumb;
    });

    // Step 3：无框编辑式核心问题线
    f.line(110, 916, 1810, 916, C.red, 2.2, 3, 99);
    f.t(110, 968, "核心问题：如何将交大内容生态全局聚合？", "s b h", 3, 99, { style: "font-size:29px" });

    bindLightbox();

    // Step 0 散乱倾角布局坐标（向上微调利用空间，Step 1 物理回正并聚拢至左侧 2×3）
    const scatterCoords = [
      { x: 118,  y: 174, rot: -2.4 },
      { x: 706,  y: 212, rot:  1.9 },
      { x: 1292, y: 170, rot: -1.7 },
      { x: 158,  y: 576, rot:  2.2 },
      { x: 730,  y: 604, rot: -2.1 },
      { x: 1272, y: 570, rot:  2.4 }
    ];

    return (k) => {
      cardEls.forEach((card, i) => {
        const col2 = i % 2, row3 = Math.floor(i / 2);
        card.style.transitionDelay = (i * 45) + "ms";
        if (k === 0) {
          const sc = scatterCoords[i];
          card.style.transform = `translate(${sc.x}px,${sc.y}px) rotate(${sc.rot}deg) scale(0.94)`;
          card.classList.remove("compact");
        } else {
          card.style.transform = `translate(${110 + col2 * 260}px,${172 + row3 * 178}px) rotate(0deg) scale(0.475)`;
          card.classList.add("compact");
        }
      });
      shot.style.opacity = k >= 1 ? "1" : "0";
      shot.style.transform = k >= 1 ? "translateX(0px)" : "translateX(44px)";
      shot.style.pointerEvents = k >= 1 ? "auto" : "none";

      stageThumbEls.forEach((th, idx) => {
        th.style.transitionDelay = (idx * 70) + "ms";
        th.style.opacity = k >= 2 ? "1" : "0";
        th.style.transform = k >= 2 ? "translateY(0px)" : "translateY(14px)";
        th.style.pointerEvents = k >= 2 ? "auto" : "none";
      });
    };
  });

  /* ==========================================================================
     P3 · 版本演进：项目自9月开始历经4次大版本迭代（去冗余副标与角标，拉大模块标题）
     ========================================================================== */
  slide("versions", "项目自9月开始历经4次大版本迭代", "", 3, (f, html) => {
    const data = window.VERSIONS_DATA;
    const shell = document.createElement("div");
    shell.className = "p3-shell";

    shell.innerHTML = `
      <div class="p3-sticky">
        <div class="p3-pills">
          <button class="vmod-pill active" data-target="mod-overview">01 主工作台概览 (4)</button>
          <button class="vmod-pill" data-target="mod-wiki">02 课程知识库与 Wiki (4)</button>
          <button class="vmod-pill" data-target="mod-ai">03 AI 助手 (4)</button>
        </div>
        <div class="p3-prog"><span id="p3-prog-bar"></span></div>
      </div>
      <div class="p3-viewport" id="p3-viewport"></div>
    `;
    html.append(shell);

    const vp = shell.querySelector("#p3-viewport");
    const pills = [...shell.querySelectorAll(".vmod-pill")];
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
            <h3>${esc(m.title)}</h3>
          </div>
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

    window.stopVersionCruise = () => {};

    const secIds = ["mod-overview", "mod-wiki", "mod-ai"];
    const setActivePill = idx => pills.forEach((p, i) => p.classList.toggle("active", i === idx));

    pills.forEach((p, i) => {
      p.addEventListener("click", ev => {
        ev.stopPropagation();
        setActivePill(i);
        const target = vp.querySelector("#" + secIds[i]);
        if (target) vp.scrollTo({ top: target.offsetTop - 4, behavior: "smooth" });
      });
    });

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

    bindLightbox();

    return (k) => {
      const idx = Math.min(2, k);
      setActivePill(idx);
      const target = vp.querySelector("#" + secIds[idx]);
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
    };
  });

  /* ==========================================================================
     P4 · 完整系统架构：直接从最上层开始自上而下构建 5 步（精简：去除右上冗余操作按钮）
     ========================================================================== */
  slide("architecture", "完整系统架构：自上而下逐步构建四层本地优先体系", "", 5, (f, html) => {
    const NARR = [
      ["1/5 · 桌面交互层", "LAYER 01（React）：聚合五大高频入口，前端通过 window.pywebview.api 下发任务并按游标 GET 增量事件流。"],
      ["2/5 · 安全桥接层", "pywebview IPC 安全桥：不开公网端口、白名单放行指令，拆分「同步直读」与「后台长任务线程」双通道。"],
      ["3/5 · 确定性编排大脑", "LAYER 02（Python）：多源文本清洗、DeepSeek 识别文字 + Qwen 视觉识图、LLM Wiki 索引与受控智能体编排。"],
      ["4/5 · 本机隐私存储", "LAYER 03（本地落盘）：SQLite 四类业务账本、全量矫正知识库与 LLM Wiki 知识树、本机加密密钥盒。"],
      ["5/5 · 外部模型与闭环", "LAYER 04（零成本复现）：按 10 RPM / 300K TPM 限流接入交大免费 DeepSeek、Qwen 视觉、交大语音转录与 MCP。"]
    ];

    const ctrl = document.createElement("div");
    ctrl.className = "p4-ctrl";
    ctrl.innerHTML = `
      <div class="p4-bar">
        <div class="p4-steps">
          ${["1 桌面交互层", "2 安全桥接", "3 编排大脑", "4 本机存储", "5 外部模型"].map((lbl, i) =>
            `<button class="p4-sbtn" data-step="${i}">${lbl}</button>`
          ).join("")}
        </div>
      </div>
      <div class="p4-narrator">
        <span class="ntag" id="p4-ntag"></span>
        <span class="ntxt" id="p4-ntxt"></span>
      </div>
    `;
    html.append(ctrl);

    const sBtns = [...ctrl.querySelectorAll(".p4-sbtn")];
    const ntag = ctrl.querySelector("#p4-ntag");
    const ntxt = ctrl.querySelector("#p4-ntxt");

    window.stopArchAuto = () => {};
    sBtns.forEach(b => b.addEventListener("click", ev => { ev.stopPropagation(); window.DeckAPI?.go(3, Number(b.dataset.step)); }));

    // ---------- 纯瑞士编辑式四层架构舞台（纵向拉满至 y=1024） ----------
    // 1. LAYER 01 · 顶部 React 桌面交互层 (k >= 0，入页即现)
    const l1 = f.add("g", { class: "mv" });
    l1.append(el("line", { x1: 0, y1: 0, x2: 1700, y2: 0, stroke: C.blue, "stroke-width": 3.5 }));
    l1.append(el("line", { x1: 0, y1: 132, x2: 1700, y2: 132, stroke: C.line, "stroke-width": 1.5 }));
    l1.append(el("text", { x: 0, y: 40, class: "s b c" }, "LAYER 01  ·  React 桌面交互工作台"));
    l1.append(el("text", { x: 1700, y: 40, class: "xs m end mono", style: "font-size:19.5px" }, "window.pywebview.api.start_ai_task()  /  GET get_ai_task_events(after_seq)"));

    [
      ["01 学习概览", "截止 / 邮件 / 日程聚合", C.ink],
      ["02 讲义与 Wiki", "结构化知识点快速定位", C.ink],
      ["03 Canvas录播", "原生嵌入网页端流畅体验", C.ink],
      ["04 AI 智能体助手", "流式推理 / 自主创造", C.red],
      ["05 问卷与日历", "原生交互与外部联动", C.ink]
    ].forEach(([t, sub, col], i) => {
      const ex = i * 340;
      if (i > 0) l1.append(el("line", { x1: ex - 18, y1: 62, x2: ex - 18, y2: 116, stroke: C.line, "stroke-width": 1.4 }));
      l1.append(el("text", { x: ex, y: 84, class: "xs b", fill: col, style: "font-size:23px" }, t));
      l1.append(el("text", { x: ex, y: 116, class: "xs m", style: "font-size:19px" }, sub));
    });

    // 2. pywebview 安全桥接层 (k >= 1)
    f.arrow(510, 418, 510, 470, C.blue, 3, 1, 99, { flow: true });
    f.t(528, 450, "POST 任务 / 同步快读", "xs c", 1, 99, { style: "font-size:20px" });
    f.arrow(1410, 470, 1410, 418, C.red, 3, 1, 99, { flow: true });
    f.t(1428, 450, "GET 增量事件流回传", "xs h", 1, 99, { style: "font-size:20px" });

    const bridge = f.add("g", { class: "mv" });
    bridge.append(el("rect", { x: -850, y: -28, width: 1700, height: 56, fill: C.blue }));
    bridge.append(el("text", { x: -826, y: 9, class: "xs b w", style: "font-size:23px" }, "pywebview 桌面 IPC 安全桥接"));
    bridge.append(el("text", { x: 826, y: 9, class: "xs w end", opacity: 0.92, style: "font-size:20.5px" }, "白名单方法放行  ·  零公网监听端口  ·  同步直读 & 后台长任务双线程"));

    // 3. LAYER 02 · Python 确定性编排大脑 (k >= 2)
    f.arrow(510, 528, 510, 584, C.blue, 3, 2, 99, { flow: true });
    f.arrow(1410, 584, 1410, 528, C.red, 3, 2, 99, { flow: true });

    const l2 = f.add("g", { class: "mv" });
    l2.append(el("line", { x1: 0, y1: 0, x2: 1700, y2: 0, stroke: C.ink, "stroke-width": 2.5 }));
    l2.append(el("line", { x1: 0, y1: 196, x2: 1700, y2: 196, stroke: C.line, "stroke-width": 1.5 }));
    l2.append(el("text", { x: 0, y: 40, class: "s b c" }, "LAYER 02  ·  Python 确定性编排大脑"));
    l2.append(el("text", { x: 1700, y: 40, class: "xs m end" }, "用确定性文本工程与状态机，补齐免费慢模型吞吐与上下文短板"));

    [
      { t: "01 多源采集与文本清洗", l1: "Canvas 课件 · 录播字幕 · 云盘 · SMTP 邮箱", l2: "按字符预算提取 PDF/Word · 敏感凭据正则脱敏", col: C.blue },
      { t: "02 多模态分流与知识索引", l1: "DeepSeek 识别文字 + Qwen 视觉识图", l2: "数值改写置信度 ≥0.95 · LLM Wiki 索引与全文检索", col: C.red },
      { t: "03 受控智能体与安全闸门", l1: "按需加载 Skill / MCP · max_steps 与哈希缓存", l2: "24 位问卷版本指纹 · 10 RPM / 300K TPM 限流", col: C.ink }
    ].forEach((pl, i) => {
      const px = i * 574;
      if (i > 0) l2.append(el("line", { x1: px - 24, y1: 62, x2: px - 24, y2: 176, stroke: C.line, "stroke-width": 1.5 }));
      l2.append(el("text", { x: px, y: 92, class: "s b", fill: pl.col, style: "font-size:25px" }, pl.t));
      l2.append(el("text", { x: px, y: 132, class: "xs", fill: C.ink, style: "font-size:21px" }, pl.l1));
      l2.append(el("text", { x: px, y: 168, class: "xs m", style: "font-size:20px" }, pl.l2));
    });

    // 4. LAYER 03 · 本机隐私存储 (左下，k >= 3)
    f.arrow(510, 784, 510, 854, C.blue, 3, 3, 99, { flow: true });
    f.t(528, 826, "SQLite 事务落盘 / Wiki 索引直读", "xs c", 3, 99, { style: "font-size:20px" });

    const l3 = f.add("g", { class: "mv" });
    l3.append(el("line", { x1: 0, y1: 0, x2: 816, y2: 0, stroke: C.blue, "stroke-width": 3 }));
    l3.append(el("line", { x1: 0, y1: 158, x2: 816, y2: 158, stroke: C.line, "stroke-width": 1.2 }));
    l3.append(el("text", { x: 0, y: 42, class: "s b c" }, "LAYER 03  ·  本机隐私存储（原文永不外传）"));
    [
      [0,   "SQLite 四类账本", "sessions/tasks/traces/usage"],
      [256, "Markdown & Wiki", "全量矫正知识库 · LLM Wiki知识树"],
      [584, "本机加密密钥盒", "Cookie / 邮箱凭据隔离"]
    ].forEach(([bx, t1, t2], i) => {
      if (i > 0) l3.append(el("line", { x1: bx - 16, y1: 68, x2: bx - 16, y2: 138, stroke: C.ghost, "stroke-width": 1.5 }));
      l3.append(el("text", { x: bx, y: 94, class: "xs b", fill: C.ink, style: "font-size:22px" }, t1));
      l3.append(el("text", { x: bx, y: 130, class: "xs m", style: "font-size:16px" }, t2));
    });

    // 5. LAYER 04 · 外部模型与校园网 + 实时流动闭环 (右下，k >= 4)
    f.arrow(1410, 784, 1410, 854, C.red, 3, 4, 99, { flow: true });
    f.t(1428, 826, "10 RPM 限流外发 / 写后平台回读", "xs h", 4, 99, { style: "font-size:20px" });

    const l4 = f.add("g", { class: "mv" });
    l4.append(el("line", { x1: 0, y1: 0, x2: 816, y2: 0, stroke: C.red, "stroke-width": 3 }));
    l4.append(el("line", { x1: 0, y1: 158, x2: 816, y2: 158, stroke: C.line, "stroke-width": 1.2 }));
    l4.append(el("text", { x: 0, y: 42, class: "s b h" }, "LAYER 04  ·  外部模型与校园网（零成本复现）"));
    [
      ["交大 DeepSeek", "主力推理 / 函数调用"],
      ["Qwen 视觉", "公式图表页识图"],
      ["交大语音转录", "免费语音接口"],
      ["校园网 / MCP", "问卷 / 水源 / 日历"]
    ].forEach(([t1, t2], i) => {
      const bx = i * 206;
      if (i > 0) l4.append(el("line", { x1: bx - 12, y1: 68, x2: bx - 12, y2: 138, stroke: C.ghost, "stroke-width": 1.5 }));
      l4.append(el("text", { x: bx, y: 94, class: "xs b", fill: C.ink, style: "font-size:22px" }, t1));
      l4.append(el("text", { x: bx, y: 130, class: "xs m", style: "font-size:17.5px" }, t2));
    });

    const liveG = f.add("g", {}, "", 4, 99);
    [
      { d: "M 510,418 L 510,584 L 510,784 L 510,856", col: C.blue, dur: "2.8s", begin: "0s" },
      { d: "M 510,784 L 1410,784 L 1410,856", col: C.red, dur: "2.4s", begin: "0.5s" },
      { d: "M 1410,856 L 1410,584 L 1410,418", col: C.red, dur: "2.6s", begin: "1.1s" }
    ].forEach(pp => {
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

      put(l1, 110, 284, { o: 1 });
      put(bridge, 960, 498, { sx: k >= 1 ? 1 : 0.04, o: k >= 1 ? 1 : 0 });
      put(l2, 110, k >= 2 ? 588 : 558, { o: k >= 2 ? 1 : 0 });
      put(l3, 110, k >= 3 ? 858 : 828, { o: k >= 3 ? 1 : 0 });
      put(l4, 994, k >= 4 ? 858 : 828, { o: k >= 4 ? 1 : 0 });
    };
  });

  /* ==========================================================================
     P5 · 多模态知识加工：左自动播放 GIF（无小字条）+ 右纵向饱满 5 步物理分流与拦截
     ========================================================================== */
  slide("multimodal", "多模态知识加工：免费慢模型下的分流、分块与 Critic 审校", "", 5, (f, html) => {
    html.append(createVideoWidget({
      left: 110, top: 168, width: 890,
      file: "01_media_jump.mp4",
      badge: "实录 01 · 自动循环"
    }));

    f.line(110, 824, 1000, 824, C.ink, 1.8);
    [
      ["字幕提取课程总结", "与后续课件总结互相配合", C.blue],
      ["字幕定向搜索跳转", "支持关键词定位与时间秒跳", C.ink],
      ["原生迁移观看体验", "复刻 Canvas 网页，保留快捷键", C.red]
    ].forEach(([t1, t2, col], i) => {
      const x = 110 + i * 304;
      f.t(x, 886, t1, "l b", undefined, 99, { fill: col, style: "font-size:27px" });
      f.t(x, 932, t2, "xs m", undefined, 99, { style: "font-size:20.5px" });
    });

    f.line(1028, 168, 1028, 998, C.line, 1.5);

    f.line(1060, 208, 1810, 208, C.ink, 2, 0, 99);
    f.t(1060, 194, "01 输入 42 页混合 PPT/PDF（蓝=纯文字，红=公式图表）", "xs b c", 0, 99);

    f.line(1060, 352, 1498, 352, C.blue, 2.5, 1, 99);
    f.t(1060, 338, "02a 纯文本直接提取", "xs b c", 1, 99);
    f.line(1522, 352, 1810, 352, C.red, 2.5, 1, 99);
    f.t(1522, 338, "02b Qwen 识图 + 断点", "xs b h", 1, 99);

    f.t(1060, 496, "03 考虑上下文窗口分段处理 + 注入专项课程知识点", "xs b", 2, 99);
    [0, 1, 2].forEach(c => {
      const cx = 1060 + c * 256;
      f.line(cx, 512, cx + 234, 512, C.blueMid, 2, 2, 99);
      f.t(cx, 540, `窗口分段 ${c + 1} · 知识点注入`, "xs m", 2, 99, { style: "font-size:19.5px" });
    });

    f.t(1060, 650, "04 多轮 Critic 审校 + 确定性数值改写核验（防改错数据/公式）", "xs b h", 3, 99, { style: "font-size:21px" });
    f.line(1060, 666, 1510, 666, C.blue, 2.5, 3, 99);
    f.t(1060, 696, "✓ 改动回指原文编号 · 证据匹配放行", "xs b c", 3, 99, { style: "font-size:20px" });
    f.line(1528, 660, 1528, 796, C.red, 3.5, 3, 99, { "stroke-dasharray": "6 5" });
    f.line(1546, 666, 1810, 666, C.red, 2.5, 3, 99);
    f.t(1678, 696, "✗ 数值置信度 <0.95 回退", "xs b h mid", 3, 99, { style: "font-size:19.5px" });

    f.line(1060, 846, 1810, 846, C.ink, 2.5, 4, 99);
    f.t(1060, 882, "05 最终底座：PPT 精炼讲义 + 课堂字幕二合一（md 格式归档）", "xs b c", 4, 99, { style: "font-size:21px" });

    const visualIdx = new Set([2, 5, 8, 10]);
    const blueList = [0, 1, 3, 4, 6, 7, 9, 11];
    const redList = [2, 5, 8, 10];
    const pages = Array.from({ length: 12 }, (_, i) => {
      const isVis = visualIdx.has(i);
      return { el: f.bar(46, 24, isVis ? C.red : C.blue, 0), isVis, i };
    });

    const audioBars = [0, 1, 2].map(() => f.bar(86, 24, C.ink, 0));
    f.t(1622, 976, "课堂录屏口述考点 ×3 合流", "xs b mid", 4, 99, { style: "font-size:20px" });

    return (k) => {
      pages.forEach(({ el: b, isVis, i }) => {
        let x, y, fill = isVis ? C.red : C.blue, sx = 1;
        if (k === 0) {
          x = 1090 + i * 62;
          y = 256;
        } else if (k === 1) {
          if (!isVis) { x = 1090 + blueList.indexOf(i) * 53; y = 404; }
          else { x = 1554 + redList.indexOf(i) * 68; y = 404; }
        } else if (k === 2) {
          x = 1090 + Math.floor(i / 4) * 256 + (i % 4) * 56;
          y = 580;
        } else if (k === 3) {
          if (i === 8) { x = 1695; y = 744; fill = C.red; sx = 1.45; }
          else {
            const pIdx = i > 8 ? i - 1 : i;
            x = 1098 + (pIdx % 6) * 74;
            y = 730 + Math.floor(pIdx / 6) * 36;
            fill = C.blue;
          }
        } else {
          x = 1094 + (i % 6) * 60;
          y = 922 + Math.floor(i / 6) * 36;
          fill = C.blue;
          sx = 0.92;
        }
        put(b, x, y, { fill, sx, o: 1, delay: i * 26 });
      });

      audioBars.forEach((ab, i) => {
        put(ab, k >= 4 ? 1522 + i * 100 : 1960, 932, { o: k >= 4 ? 1 : 0, delay: 140 + i * 70 });
      });
    };
  });

  /* ==========================================================================
     P6 · 检索演进：聚焦「传统实时 RAG vs 预编译 LLM Wiki」架构与速度对照（零 BM25）
     ========================================================================== */
  slide("retrieval", "检索演进：从传统慢 RAG 到离线预编译 LLM Wiki", "", 3, (f, html) => {
    f.t(110, 186, "检索范式转向：常规慢 RAG  →  离线预编译 LLM Wiki", "s b c");
    f.line(110, 204, 900, 204, C.ink, 2);

    // Step 0：右侧深红瓶颈竖线
    f.line(540, 224, 540, 444, C.red, 3, 0, 0, { "stroke-dasharray": "7 6" });
    f.t(568, 266, "常规实时 RAG 瓶颈", "s b h", 0, 0);
    f.t(568, 314, "· 每次提问实时切片 + 慢模型重排", "xs", 0, 0);
    f.t(568, 354, "· 跨页语义断裂，检索响应延迟高", "xs h b", 0, 0);
    f.t(568, 394, "· 碎片拼装杂乱导致回答幻觉", "xs m", 0, 0);

    // Step 1+：真实生产级 CourseWiki (course-wiki-v1) 目录树骨架
    const tree = f.add("g", {}, "", 1, 99);
    tree.append(el("text", { x: 110, y: 244, class: "xs b c mono", style: "font-size:20.5px" }, "CourseWiki (course-wiki-v1) · 离线预编译 + 独立审校"));
    tree.append(el("line", { x1: 126, y1: 258, x2: 126, y2: 422, stroke: C.blue, "stroke-width": 2 }));
    [
      [292, "overview 课程知识地图", "900 字内连贯主线 + 考核要点"],
      [352, "concepts + aliases（647 词条）", "跨课件聚合概念、同义词与关联"],
      [412, "强制 [source:文档id] 溯源", "validate_wiki 核验 100% 覆盖"]
    ].forEach(([ty, pathTxt, desc]) => {
      tree.append(el("line", { x1: 126, y1: ty - 6, x2: 160, y2: ty - 6, stroke: C.blue, "stroke-width": 2 }));
      tree.append(el("text", { x: 174, y: ty, class: "xs b", fill: C.ink, style: "font-size:20.5px" }, pathTxt));
      tree.append(el("text", { x: 540, y: ty, class: "xs m", style: "font-size:19.5px" }, desc));
    });

    const scatterPos = [
      [190, 248], [355, 236], [248, 298], [415, 286],
      [175, 350], [330, 344], [430, 392], [235, 412]
    ];
    const rawStrips = scatterPos.map((_, i) => f.bar(i % 2 ? 128 : 96, 14, i % 3 === 0 ? C.red : C.base, 0));

    // 左下：v2.1.7 课程 Wiki 真机实拍
    const wikiShot = document.createElement("div");
    wikiShot.className = "shot-card";
    wikiShot.style.cssText = "left:110px;top:464px;width:796px;opacity:0;transform:translateY(28px)";
    wikiShot.innerHTML = `<img src="./media/versions/v2.1.7-wiki.jpg" alt="647 知识点课程 Wiki 实拍" data-zoomable style="height:530px;object-fit:cover;object-position:top">`;
    html.append(wikiShot);

    // 右侧上区（k >= 1）：传统实时 RAG vs 预编译 LLM Wiki 速度与机制直比（4 维度大字清晰对照）
    f.line(938, 166, 938, 994, C.line, 1.5);
    f.t(972, 186, "一、核心对比：传统实时 RAG  vs  预编译 LLM Wiki", "s b c", 1, 99, { style: "font-size:26px" });
    f.line(972, 206, 1810, 206, C.ink, 2, 1, 99);

    f.t(972, 246, "对比维度", "xs b m", 1, 99, { style: "font-size:20px" });
    f.t(1118, 246, "传统实时 RAG（早期方案）", "xs b m", 1, 99, { style: "font-size:20px" });
    f.t(1468, 246, "预编译 LLM Wiki（v2.1.7 线上）", "xs b h", 1, 99, { style: "font-size:20px" });
    f.line(972, 264, 1810, 264, C.line, 1.5, 1, 99);

    [
      ["响应速度", "提问实时切块 + 重排，慢模型延迟高", "离线建好索引，提问直读词条快查"],
      ["上下文质量", "按固定长度硬切片，跨页前提易断裂", "跨课件按概念聚合，自带同义词关系"],
      ["溯源防幻觉", "碎片拼装杂乱，难以核验原始出处", "强制 [source:id] 引用 + 独立审校"],
      ["慢模型适配", "每次查询重耗上下文，低吞吐易超时", "离线一次增量编译，后续问答低耗时"]
    ].forEach(([dim, rag, wiki], i) => {
      const ry = 316 + i * 82;
      if (i > 0) f.line(972, ry - 42, 1810, ry - 42, C.ghost, 1.5, 1, 99);
      f.t(972, ry, dim, "xs b", 1, 99, { style: "font-size:21px" });
      f.t(1118, ry, rag, "xs m", 1, 99, { style: "font-size:19px" });
      f.t(1468, ry, wiki, "xs b c", 1, 99, { style: "font-size:19px" });
    });

    // 右侧下区（k >= 2）：v2.1.7 生产级 LLM Wiki 三步运行闭环（纯瑞士三栏细线规格表）
    f.line(972, 628, 1810, 628, C.ink, 2, 2, 99);
    f.t(972, 676, "二、v2.1.7 线上 LLM Wiki 构建与检索闭环", "s b h", 2, 99, { style: "font-size:26px" });

    const wikiStages = [
      {
        num: "01 · 离线增量建库",
        kpi: "8 门课 · 647 知识点",
        l1: "仅对新增/改动讲义重编",
        l2: "沉淀概念、同义词与关系",
        col: C.blue
      },
      {
        num: "02 · 独立审校放行",
        kpi: "validate_wiki()",
        l1: "硬校验 100% 文档覆盖",
        l2: "缺引用或越界则保留旧页",
        col: C.red
      },
      {
        num: "03 · 提问直读快查",
        kpi: "knowledge_wiki()",
        l1: "先读 Wiki 秒定课程考点",
        l2: "按需回读对应原文 MD",
        col: C.ink
      }
    ];
    const wsGroups = wikiStages.map((ws, i) => {
      const wx = 972 + i * 288;
      const g = f.add("g", { class: "mv" });
      g.append(el("line", { x1: 0, y1: 0, x2: 262, y2: 0, stroke: ws.col, "stroke-width": 3.5 }));
      if (i > 0) g.append(el("line", { x1: -14, y1: 12, x2: -14, y2: 218, stroke: C.line, "stroke-width": 1.4 }));
      g.append(el("text", { x: 0, y: 42, class: "xs b", fill: ws.col, style: "font-size:21px" }, ws.num));
      g.append(el("text", { x: 0, y: 86, class: "xs b mono", fill: C.ink, style: "font-size:20px" }, ws.kpi));
      g.append(el("text", { x: 0, y: 138, class: "xs m", style: "font-size:19.5px" }, ws.l1));
      g.append(el("text", { x: 0, y: 174, class: "xs m", style: "font-size:19.5px" }, ws.l2));
      g.append(el("line", { x1: 0, y1: 212, x2: 262, y2: 212, stroke: C.ghost, "stroke-width": 1.5 }));
      return { g, x: wx };
    });

    return (k) => {
      rawStrips.forEach((bar, i) => {
        if (k === 0) {
          put(bar, scatterPos[i][0], scatterPos[i][1], { sx: 1, o: 0.9, fill: i % 3 === 0 ? C.red : C.base, delay: i * 25 });
        } else {
          const row = i % 3;
          put(bar, 126, 286 + row * 60, { sx: 0.08, o: 0, delay: i * 22 });
        }
      });

      wikiShot.style.opacity = k >= 1 ? "1" : "0";
      wikiShot.style.transform = k >= 1 ? "translateY(0px)" : "translateY(28px)";
      wikiShot.style.pointerEvents = k >= 1 ? "auto" : "none";

      wsGroups.forEach((w, i) => put(w.g, w.x, k >= 2 ? 726 : 756, { o: k >= 2 ? 1 : 0, delay: i * 80 }));
    };
  });

  /* ==========================================================================
     P7 · 能力跃迁：MCP / Skill / 底层基座 + 特定站点 API 封装（参数直注替代低效网页点击）
     ========================================================================== */
  slide("agent-leap", "能力跃迁：MCP / Skill 与站点 API 封装，赋予 AI 超越只读的控制力", "", 3, (f, html) => {
    html.append(createVideoWidget({
      left: 110, top: 162, width: 832,
      file: "02_survey_agent.mp4",
      badge: "实录 02 · 自然语言新建交大问卷",
      badgeCls: "red"
    }));
    html.append(createVideoWidget({
      left: 978, top: 162, width: 832,
      file: "03_shuiyuan_agent.mp4",
      badge: "实录 03 · 水源社区多轮选课调研"
    }));

    f.line(110, 760, 1810, 760, C.line, 1.5);
    const sx = [250, 710, 1205, 1670];
    const cy = 860;

    f.line(sx[0], cy, sx[3], cy, C.ghost, 5);
    f.line(sx[0], cy, sx[1], cy, C.blue, 4.5, 0, 99);
    f.line(sx[1], cy, sx[2], cy, C.red, 4.5, 1, 99);
    f.line(sx[2], cy, sx[3], cy, C.ink, 4.5, 2, 99);

    f.path(`M ${sx[1]},${cy - 18} Q ${(sx[1] + sx[2]) / 2},${cy - 82} ${sx[2]},${cy - 18}`, {
      fill: "none", stroke: C.red, "stroke-width": 2.5, "stroke-dasharray": "7 6", class: "flow-dash"
    }, 1, 99);
    f.t((sx[1] + sx[2]) / 2, cy - 58, "免去低效网页点选 · 参数直注驱动业务", "xs b h mid halo", 1, 99, { style: "font-size:22px" });

    const stations = [
      { t: "01 MCP / Skill 基座", d: "赋予 AI 超越只读检索的控制力", col: C.blue, from: 0 },
      { t: "02 特定站点 API 封装", d: "封装校内网址接口，绕开繁琐网页操作", col: C.blue, from: 0 },
      { t: "03 参数直注多业务", d: "问卷生成 · 图书馆预约 · 水源找内容", col: C.red, from: 1 },
      { t: "04 执行回读核验", d: "自动回查平台数据，确认写入准确", col: C.ink, from: 2 }
    ];
    stations.forEach((st, i) => {
      f.circle(sx[i], cy, 16, C.white, 0, 99, { stroke: C.line, "stroke-width": 3.5 });
      f.circle(sx[i], cy, 16, C.white, st.from, 99, { stroke: st.col, "stroke-width": 4.5 });
      f.t(sx[i], cy + 58, st.t, "s b mid", st.from, 99, { fill: st.col, style: "font-size:26px" });
      f.t(sx[i], cy + 98, st.d, "xs m mid", st.from, 99, { style: "font-size:21px" });
    });

    const halo = f.circle(0, 0, 26, "none", undefined, 99, { stroke: C.blue, "stroke-width": 2.2, class: "dot pulse-halo" });
    const runner = f.dot(11, C.blue);

    return (k) => {
      const targetX = k === 0 ? sx[1] : k === 1 ? sx[2] : sx[3];
      const col = k === 0 ? C.blue : k === 1 ? C.red : C.ink;
      put(runner, targetX, cy, { fill: col });
      put(halo, targetX, cy, { stroke: col, fill: "none" });
    };
  });
})();
