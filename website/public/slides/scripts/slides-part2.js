/**
 * P8–P14 国际编辑式状态驱动幻灯片（1920×1080）
 * 视觉纪律：纯白画布 · 仅交大主蓝 (#0B4F9C) + 交大深红 (#C0262D) + 中性灰黑；
 * 零卡片边框、零侧边色条、零胶囊标签；P9 采用 5 组真实机制微交互，P11 补全前端 GET 与文本分析/大模型参数。
 */
(function () {
  const { C, esc, el, put, slide, createVideoWidget, showTip, hideTip } = window.DeckCore;

  /* ==========================================================================
     P8 · 生态细节（上）：双真机录屏 + 底部三柱游标聚焦 + 免费语音声波
     ========================================================================== */
  slide("eco-media", "注重细节的生态打磨（上）：PDF 预览、字幕秒跳与免费语音", "", 3, (f, html) => {
    html.append(createVideoWidget({
      left: 110, top: 158, width: 825,
      file: "04_pdf_preview.mp4",
      poster: "./media/posters/04_pdf_preview.jpg",
      badge: "▶ 实录 04 · 17 s",
      caption: "内置 PDF 预览：魏老师《10-提示工程.pdf》搜“大模型”命中 5/16 页内秒跳"
    }));
    html.append(createVideoWidget({
      left: 985, top: 158, width: 825,
      file: "05_voice_calendar.mp4",
      poster: "./media/posters/05_voice_calendar.jpg",
      badge: "▶ 实录 05 · 26 s",
      badgeCls: "red",
      caption: "真人口述实拍：交大免费 AI 语音站 0 成本返回中文并直接写入 Mac 日历"
    }));

    f.line(110, 778, 1810, 778, C.line, 1.5);
    const slider = f.bar(536, 4, C.blue, 0);

    const cols = [
      { cx: 378, t: "01 常见文件内置预览", d1: "PDF / PPT / Word 软件内直开", d2: "免切外部应用 · 关键词高亮溯源", col: C.blue },
      { cx: 960, t: "02 录播字幕秒跳定位", d1: "复刻并增强 Canvas 录播体验", d2: "搜任意考点，一键跳播老师原话", col: C.blue },
      { cx: 1542, t: "03 交大免费 AI 语音转文字", d1: "录音直传校内免费站 · 0 成本", d2: "口述灵感秒返中文，直写日程对话", col: C.red }
    ];

    const colGroups = cols.map((c, i) => {
      const g = f.add("g", { class: "mv" });
      if (i > 0) f.line(110 + i * 580 - 14, 798, 110 + i * 580 - 14, 956, C.ghost, 1.5);
      g.append(el("text", { x: 0, y: 0, class: "s b mid", fill: c.col }, c.t));
      g.append(el("text", { x: 0, y: 42, class: "xs mid", fill: C.ink }, c.d1));
      g.append(el("text", { x: 0, y: 78, class: "xs m mid" }, c.d2));
      return g;
    });

    const waveHeights = [14, 28, 42, 22, 46, 30, 16];
    const waves = waveHeights.map((h, i) => ({ el: f.bar(6, h, C.red, 0), x: 1732 + i * 13, y: 822 }));

    return (k) => {
      put(slider, cols[k].cx, 778, { fill: k === 2 ? C.red : C.blue });
      colGroups.forEach((g, i) => put(g, cols[i].cx, 834, { o: i === k ? 1 : (i < k ? 0.65 : 0.28) }));
      waves.forEach((w, i) => put(w.el, w.x, w.y, { sy: k === 2 ? 1 : 0.15, o: k === 2 ? 0.92 : 0.16, delay: i * 45 }));
    };
  });

  /* ==========================================================================
     P9 · 注重细节的工程优化：零人机矩形！5 组真实底层工程机制微互动演示
     ========================================================================== */
  slide("eco-engineering", "注重细节的工程优化：五项打通日常学习闭环的关键打磨", "", 5, (f) => {
    const meta = [
      { num: "01", title: "本机日程双向联动", sub: "Canvas 截止时间戳直写 macOS 日历时间槽", col: C.blue },
      { num: "02", title: "交大云盘增量备份", sub: "SHA-256 指纹比对：未改动跳过，仅变更项上传", col: C.blue },
      { num: "03", title: "切页不断 + 中途纠偏", sub: "前台自由切页，后台线程续跑且支持中途发话改向", col: C.red },
      { num: "04", title: "四步引导 + 凭据直连", sub: "自动读取本机密钥，9 步繁琐手配压缩为 4 步", col: C.blue },
      { num: "05", title: "双端原生包 + 角色隔离", sub: "只读检索免确认直通，写操作强制过安全确认闸", col: C.ink }
    ];

    const y0 = 224, dy = 158;
    const rowGs = [];

    // 顶部分栏标题（纯编辑式细线表头）
    f.t(110, 164, "工程打磨项", "xs b m");
    f.t(740, 164, "真实底层机制动态演示（按 → 逐项触发机制运行）", "xs b c");
    f.line(110, 178, 1810, 178, C.ink, 2);

    meta.forEach((m, i) => {
      const y = y0 + i * dy;
      if (i > 0) f.line(110, y - 48, 1810, y - 48, C.line, 1.2);
      const g = f.add("g", { class: "mv" });
      g.append(el("text", { x: 110, y: 26, class: "serif xl b", fill: m.col }, m.num));
      g.append(el("text", { x: 196, y: 10, class: "s b", fill: m.col === C.red ? C.red : C.ink }, m.title));
      g.append(el("text", { x: 196, y: 46, class: "xs m", style: "font-size:20px" }, m.sub));
      rowGs.push({ g, y });
    });

    // ---- 机制 01 (y0=224): Canvas 作业事件块物理落入 macOS 日历 16:00-17:00 时间槽 ----
    const r0 = f.add("g", { class: "mv" });
    r0.append(el("line", { x1: 740, y1: 52, x2: 1810, y2: 52, stroke: C.line, "stroke-width": 2 }));
    ["14:00", "15:00", "16:00", "17:00", "18:00"].forEach((t, idx) => {
      const tx = 1120 + idx * 165;
      r0.append(el("line", { x1: tx, y1: 42, x2: tx, y2: 60, stroke: C.faint, "stroke-width": 1.8 }));
      r0.append(el("text", { x: tx, y: 80, class: "xs m mid mono", style: "font-size:17px" }, t));
    });
    r0.append(el("text", { x: 740, y: 12, class: "xs m" }, "Canvas 截止事件"));
    r0.append(el("text", { x: 1790, y: 12, class: "xs b c end" }, "macOS Apple Calendar 时间轴"));
    // 物理滑入 16:00-17:00 时间槽的实体日程块
    const calEvt = f.add("g", { class: "mv" });
    calEvt.append(el("rect", { x: 0, y: -16, width: 165, height: 34, fill: C.blue }));
    calEvt.append(el("text", { x: 82, y: 7, class: "xs b w mid", style: "font-size:17.5px" }, "提交课程报告"));

    // ---- 机制 02 (y1=382): 4 份本地讲义 SHA-256 指纹比对：3 份灰跳过，仅 1 份红增量上传 ----
    const r1 = f.add("g", { class: "mv" });
    r1.append(el("text", { x: 740, y: 8, class: "xs m" }, "本地 4 份讲义指纹比对（SHA-256）"));
    r1.append(el("line", { x1: 1275, y1: -10, x2: 1275, y2: 76, stroke: C.ink, "stroke-width": 2, "stroke-dasharray": "5 5" }));
    r1.append(el("text", { x: 1805, y: 8, class: "xs b c end" }, "交大云盘增量同步 & 外链"));
    const hashDocs = ["讲义 01 · 一致跳过", "讲义 02 · 一致跳过", "讲义 03 · 已变更", "讲义 04 · 一致跳过"].map((lbl, idx) => {
      const changed = idx === 2;
      const dg = f.add("g", { class: "mv" });
      dg.append(el("rect", { x: 0, y: -12, width: 112, height: 26, fill: changed ? C.red : "#D5DCE6" }));
      dg.append(el("text", { x: 56, y: 6, class: "xs mid", fill: changed ? C.white : C.mute, style: "font-size:15.5px;font-weight:700" }, changed ? "变更 Δ 上传" : "指纹一致"));
      return { g: dg, changed, idx };
    });

    // ---- 机制 03 (y2=540): 双线程并行（上：UI 自由切页，下：后台 Agent 续跑 + 红箭中途纠偏）----
    const r2 = f.add("g", { class: "mv" });
    r2.append(el("text", { x: 740, y: 2, class: "xs m" }, "前台 UI 切页"));
    r2.append(el("line", { x1: 938, y1: -4, x2: 1805, y2: -4, stroke: C.line, "stroke-width": 2 }));
    ["概览页", "课程资料页", "录播页", "返回 AI 助手"].forEach((tab, idx) => {
      const tx = 985 + idx * 242;
      r2.append(el("circle", { cx: tx, cy: -4, r: 5, fill: C.base }));
      r2.append(el("text", { x: tx, y: -18, class: "xs m mid", style: "font-size:17.5px" }, tab));
    });
    r2.append(el("text", { x: 740, y: 54, class: "xs b h" }, "后台 Agent 线程"));
    r2.append(el("line", { x1: 938, y1: 48, x2: 1805, y2: 48, stroke: C.red, "stroke-width": 3 }));
    r2.append(el("line", { x1: 1330, y1: 12, x2: 1330, y2: 42, stroke: C.red, "stroke-width": 2.5 }));
    r2.append(el("text", { x: 1344, y: 31, class: "xs b h", style: "font-size:18.5px" }, "↓ 中途发话纠偏 (Steering) → 实时改向"));
    const bgRun = f.bar(260, 14, C.red, 0);

    // ---- 机制 04 (y3=698): 旧 9 步手工配置 vs 新 4 步自动读取本机密钥 真实条形压缩 ----
    const r3 = f.add("g", { class: "mv" });
    r3.append(el("text", { x: 740, y: 10, class: "xs m" }, "旧方式：手抓 Cookie / 配 IMAP / 填端口"));
    r3.append(el("rect", { x: 1185, y: -10, width: 520, height: 22, fill: "#D5DCE6" }));
    r3.append(el("text", { x: 1718, y: 8, class: "xs m mono", style: "font-size:19px" }, "9 步"));
    r3.append(el("text", { x: 740, y: 58, class: "xs b c" }, "新向导：自动抓取本机密钥一键直连"));
    const setupBar = f.add("rect", { x: 0, y: -11, width: 520, height: 22, fill: C.blue, class: "mv" });
    const setupLbl = f.t(1426, y0 + 3 * dy + 56, "4 步直连（-55%）", "xs b c mono", undefined, 99, { class: "mv", style: "font-size:19.5px" });

    // ---- 机制 05 (y4=856): 只读检索角色（免确认直通）vs 写操作角色（强制过安全闸）+ 双端签名 ----
    const r4 = f.add("g", { class: "mv" });
    r4.append(el("text", { x: 740, y: 6, class: "xs b c" }, "只读检索角色"));
    r4.append(el("line", { x1: 910, y1: 0, x2: 1520, y2: 0, stroke: C.blue, "stroke-width": 2.5 }));
    r4.append(el("text", { x: 1542, y: 6, class: "xs c", style: "font-size:19px" }, "免打扰直通 · macOS .dmg / Win .exe"));

    r4.append(el("text", { x: 740, y: 54, class: "xs b h" }, "外部写操作角色"));
    r4.append(el("line", { x1: 910, y1: 48, x2: 1290, y2: 48, stroke: C.red, "stroke-width": 2.5 }));
    r4.append(el("line", { x1: 1296, y1: 30, x2: 1296, y2: 66, stroke: C.ink, "stroke-width": 4 }));
    r4.append(el("line", { x1: 1304, y1: 48, x2: 1520, y2: 48, stroke: C.line, "stroke-width": 2, "stroke-dasharray": "6 5" }));
    r4.append(el("text", { x: 1542, y: 54, class: "xs h b", style: "font-size:19px" }, "强制人工确认 + SHA-256 校验"));
    const roDot = f.dot(8, C.blue);
    const rwDot = f.dot(8, C.red);

    const mechGs = [r0, r1, r2, r3, r4];

    return (k) => {
      const all = k === 4;
      meta.forEach((_, i) => {
        const active = all || i === k;
        const op = active ? 1 : (i < k ? 0.45 : 0.22);
        put(rowGs[i].g, 0, rowGs[i].y, { o: op });
        put(mechGs[i], 0, rowGs[i].y, { o: op });
      });

      // 01: 日程块从 Canvas 滑入 16:00-17:00 时间槽
      const f0 = all || k >= 0;
      put(calEvt, f0 ? 1450 : 760, y0 + 34, { o: all || k === 0 ? 1 : 0.45 });

      // 02: 仅变更的第 3 份文档穿过比对线上传至交大云盘，其余 3 份原地跳过
      const f1 = all || k >= 1;
      hashDocs.forEach(d => {
        const baseX = 740 + d.idx * 126;
        const tx = d.changed && f1 ? 1560 : baseX;
        put(d.g, tx, y0 + dy + 42, { o: all || k === 1 ? 1 : (k > 1 ? 0.45 : 0.22), delay: d.idx * 45 });
      });

      // 03: 后台 Agent 持续推进跨越切页与红箭纠偏节点
      const f2 = all || k >= 2;
      put(bgRun, f2 ? 1620 : 1040, y0 + 2 * dy + 48, { sx: f2 ? 1.3 : 0.4, o: all || k === 2 ? 1 : (k > 2 ? 0.45 : 0.22) });

      // 04: 9 步压缩为 4 步
      const f3 = all || k >= 3;
      put(setupBar, 1185, y0 + 3 * dy + 50, { sx: f3 ? 4 / 9 : 1, o: all || k === 3 ? 1 : (k > 3 ? 0.45 : 0.22) });
      put(setupLbl, 0, 0, { o: f3 ? (all || k === 3 ? 1 : 0.45) : 0 });

      // 05: 只读点直通右端，写操作点停在安全确认闸前
      const f4 = all || k >= 4;
      put(roDot, f4 ? 1495 : 930, y0 + 4 * dy, { o: f4 ? 1 : 0.22 });
      put(rwDot, f4 ? 1278 : 930, y0 + 4 * dy + 48, { o: f4 ? 1 : 0.22, delay: 90 });
    };
  });

  /* ==========================================================================
     P10 · AI 业务层透视（上）：界面四区热区与底层 SQLite 表联动（纯编辑式无框右侧）
     ========================================================================== */
  slide("xray-ui", "AI 大模型业务层透视（上）：界面四区背后的本地数据支撑", "", 5, (f, html) => {
    const zones = window.XRAY_ZONES;

    const left = document.createElement("div");
    left.className = "p10-left";
    left.innerHTML = `
      <div class="xray-stage" id="xray-stage">
        <img src="./media/shots/assistant_live.jpg" alt="AI 助手执行界面实拍">
      </div>
      <div class="shot-cap" style="margin-top:12px">真机界面：AI 助手创建交大问卷执行中 · 按 → 或悬停热区透视底层数据表</div>
    `;
    const right = document.createElement("div");
    right.className = "p10-right";
    right.id = "p10-right";

    html.append(left, right);
    const stageEl = left.querySelector("#xray-stage");
    const boxMap = new Map();
    const itemMap = new Map();
    let stepFocusId = 0;

    function applyFocus(id) {
      stageEl.classList.toggle("has-focus", !!id);
      right.classList.toggle("has-focus", !!id);
      zones.forEach(z => {
        boxMap.get(z.id).classList.toggle("focused", z.id === id);
        itemMap.get(z.id).classList.toggle("focused", z.id === id);
      });
    }

    zones.forEach(z => {
      const box = document.createElement("div");
      box.className = `xray-box ${z.color === "red" ? "red" : ""}`;
      box.style.cssText = `left:${z.rect.left}%;top:${z.rect.top}%;width:${z.rect.width}%;height:${z.rect.height}%`;
      box.innerHTML = `<span class="x-badge">${z.badge}</span>`;
      box.addEventListener("mouseenter", () => applyFocus(z.id));
      box.addEventListener("mouseleave", () => applyFocus(stepFocusId));
      box.addEventListener("click", ev => { ev.stopPropagation(); stepFocusId = stepFocusId === z.id ? 0 : z.id; applyFocus(stepFocusId); });
      stageEl.append(box);
      boxMap.set(z.id, box);

      const item = document.createElement("div");
      item.className = `xray-item ${z.color === "red" ? "red-item" : ""}`;
      item.innerHTML = `
        <h3 class="${z.color}">${z.badge} ${esc(z.title)}</h3>
        <div class="x-sup">${esc(z.support)}</div>
        <div class="x-tbl">${esc(z.tables)}</div>
        <p>${esc(z.desc)}</p>
      `;
      item.addEventListener("mouseenter", () => applyFocus(z.id));
      item.addEventListener("mouseleave", () => applyFocus(stepFocusId));
      item.addEventListener("click", ev => { ev.stopPropagation(); stepFocusId = stepFocusId === z.id ? 0 : z.id; applyFocus(stepFocusId); });
      right.append(item);
      itemMap.set(z.id, item);
    });

    return (k) => { stepFocusId = k; applyFocus(k); };
  });

  /* ==========================================================================
     P11 · AI 业务层透视（下）：五站真实前后端 GET/POST 接口 + 文本分析/大模型参数 + 无框四栏 SQLite 规格表
     ========================================================================== */
  slide("xray-flow", "AI 大模型业务层透视（下）：前后端 GET 链路与核心参数", "", 6, (f) => {
    const xs = [245, 602, 960, 1318, 1675];
    const cy = 354;

    // 主轨（严格蓝 + 红 + 深墨）
    f.line(xs[0], cy, xs[4], cy, C.ghost, 6);
    f.line(xs[0], cy, xs[1], cy, C.blue, 5, 1, 99);
    f.line(xs[1], cy, xs[2], cy, C.blue, 5, 2, 99);
    f.line(xs[2], cy, xs[3], cy, C.red, 5, 3, 99);
    f.line(xs[3], cy, xs[4], cy, C.ink, 5, 4, 99);

    const stations = [
      {
        code: "STEP 01 · React 前端",
        t: "发起任务与游标 GET",
        p1: "POST start_ai_task(prompt, files)",
        p2: "GET get_ai_task_events(after_seq)",
        p3: "重启 GET get_session_messages()",
        col: C.blue
      },
      {
        code: "STEP 02 · IPC & 文本清洗",
        t: "白名单建账与脱敏",
        p1: "pywebview IPC 签发唯一 task_id",
        p2: "PDF/Word 按字符预算提取正文",
        p3: "敏感 Cookie / 凭据正则脱敏",
        col: C.blue
      },
      {
        code: "STEP 03 · 文本分析与 LLM",
        t: "BM25 + Wiki 编排推理",
        p1: "BM25(k1=1.5, b=0.75) + 647 Wiki",
        p2: "DeepSeek-V3/Flash Function Call",
        p3: "max_steps 硬上限 + 工具哈希缓存",
        col: C.red
      },
      {
        code: "STEP 04 · 本地持久化",
        t: "四类 SQLite 账本落盘",
        p1: "任务状态机 + 增量事件序号 seq",
        p2: "全量工具入参 / 返回结果留痕",
        p3: "真实 prompt / completion tokens",
        col: C.red
      },
      {
        code: "STEP 05 · 限流与回读",
        t: "令牌桶外发 + 写后核验",
        p1: "硬限流 10 RPM / 300K TPM",
        p2: "写问卷校验 24 位版本指纹",
        p3: "必调 campus_survey_read 回读",
        col: C.ink
      }
    ];

    stations.forEach((st, i) => {
      const x = xs[i];
      f.circle(x, cy, 22, C.white, 0, 99, { stroke: C.line, "stroke-width": 3.5 });
      f.circle(x, cy, 22, C.white, i, 99, { stroke: st.col, "stroke-width": 4.5 });
      f.t(x, cy + 7, String(i + 1), "xs b mid mono", i, 99, { fill: st.col });

      f.t(x, cy + 50, st.code, "xs b mid mono", i, 99, { fill: st.col, style: "font-size:17.5px" });
      f.t(x, cy + 86, st.t, "s b mid", i, 99, { fill: st.col === C.red ? C.red : C.ink, style: "font-size:24px" });
      f.t(x, cy + 122, st.p1, "xs mid mono", i, 99, { fill: C.ink, style: "font-size:16.5px" });
      f.t(x, cy + 150, st.p2, "xs m mid", i, 99, { style: "font-size:18px" });
      f.t(x, cy + 178, st.p3, "xs m mid", i, 99, { style: "font-size:18px" });
    });

    // 锐角编辑式指令游标（零圆角胶囊！）
    const pkt = f.add("g", { class: "mv" });
    pkt.append(el("rect", { x: -116, y: -40, width: 232, height: 36, fill: C.blue }));
    pkt.append(el("text", { x: 0, y: -15, class: "xs b w mid", style: "font-size:18.5px" }, "任务：新建交大问卷"));
    pkt.append(el("polygon", { points: "-7,-4 7,-4 0,7", fill: C.blue }));

    // Step 5：顶部前端 GET 增量回流弧（STEP 05/04 → STEP 01）
    const loopPath = `M ${xs[4]},${cy - 30} C ${xs[4]},188 ${xs[0]},188 ${xs[0]},${cy - 30}`;
    f.path(loopPath, { fill: "none", stroke: C.red, "stroke-width": 3, "stroke-dasharray": "9 7", class: "flow-dash" }, 5, 99);
    f.t(960, 212, "← 写后回执入库 ai_task_events(seq)，前端按游标 GET 增量刷新（软件重启完整回读终态）", "xs b h mid halo", 5, 99, { style: "font-size:20px" });
    const loopBead = f.circle(0, 0, 7, C.red, 5, 99, { stroke: "#FFF", "stroke-width": 2.5 });
    loopBead.append(el("animateMotion", { dur: "3.2s", repeatCount: "indefinite", path: loopPath }));

    // 下半区：纯瑞士编辑式四栏 SQLite 规格表（仅顶线 + 竖线，彻底去除 AI 味圆角卡片！）
    f.line(110, 624, 1810, 624, C.ink, 2.2, 3, 99);
    f.t(110, 666, "STEP 04 实时落盘的四类本地 SQLite 账本与前端 GET 映射", "s b h halo", 3, 99);

    const ledgers = [
      { tbl: "ai_chat_sessions / messages", col: C.blue, l1: "对话历史与脱敏附件池", l2: "GET get_session_messages(sid)" },
      { tbl: "ai_tasks / ai_task_events", col: C.blue, l1: "后台状态机与增量序号 seq", l2: "GET get_ai_task_events(after_seq)" },
      { tbl: "ai_agent_traces", col: C.red, l1: "每步 Prompt / Tool 入参与回执", l2: "供前端展开工具调用证据链" },
      { tbl: "ai_usage_records / runtime", col: C.ink, l1: "prompt / completion tokens", l2: "10 RPM / 300K TPM 令牌桶状态" }
    ];
    const cols = ledgers.map((lg, i) => {
      const lx = 110 + i * 432;
      f.path(`M ${xs[3]},${cy + 190} C ${xs[3]},682 ${lx + 185},666 ${lx + 185},714`, {
        fill: "none", stroke: lg.col, "stroke-width": 1.8, "stroke-dasharray": "5 5", opacity: 0.45
      }, 3, 99);

      const g = f.add("g", { class: "mv" });
      g.append(el("line", { x1: 0, y1: 0, x2: 398, y2: 0, stroke: lg.col, "stroke-width": 3.5 }));
      if (i > 0) g.append(el("line", { x1: -18, y1: 12, x2: -18, y2: 180, stroke: C.line, "stroke-width": 1.4 }));
      g.append(el("text", { x: 0, y: 40, class: "xs b mono", fill: lg.col, style: "font-size:19.5px" }, lg.tbl));
      g.append(el("text", { x: 0, y: 86, class: "xs", fill: C.ink, style: "font-size:21px" }, lg.l1));
      g.append(el("text", { x: 0, y: 128, class: "xs m mono", style: "font-size:17.5px" }, lg.l2));
      g.append(el("line", { x1: 0, y1: 174, x2: 398, y2: 174, stroke: C.ghost, "stroke-width": 1.5 }));
      return { g, x: lx };
    });

    return (k) => {
      const idx = Math.min(4, k);
      const col = idx === 2 || idx === 3 ? C.red : idx === 4 ? C.ink : C.blue;
      put(pkt, xs[idx], cy - 42);
      pkt.querySelector("rect").setAttribute("fill", col);
      pkt.querySelector("polygon").setAttribute("fill", col);

      cols.forEach((dc, i) => put(dc.g, dc.x, k >= 3 ? 722 : 636, { o: k >= 3 ? 1 : 0, delay: i * 70 }));
    };
  });

  /* ==========================================================================
     P12 · 四道确定性安全闸门：纯编辑式双色（去侧边色条、去胶囊、去绿色）
     ========================================================================== */
  slide("safety", "四道确定性安全闸门：绝不指望 Prompt“自觉遵守规则”", "", 5, (f) => {
    const gates = [
      {
        num: "01",
        title: "改本地文件",
        rules: "预览备份  ·  SHA-256 指纹核对  ·  确认落盘",
        passTxt: "✓ 指纹一致 · 落盘",
        blockTxt: "✗ 原稿改动 · 拒写",
        col: C.blue
      },
      {
        num: "02",
        title: "发校园邮件",
        rules: "独立草稿箱  ·  一次性确认令牌  ·  状态留痕",
        passTxt: "✓ 令牌核验 · 发 1 次",
        blockTxt: "✗ 断网未知 · 禁重发",
        col: C.blue
      },
      {
        num: "03",
        title: "写交大问卷（重点）",
        rules: "跳题校验  ·  24 位版本指纹  ·  写后平台回读",
        passTxt: "✓ 指纹匹配 · 回读一致",
        blockTxt: "✗ 队友已改 · 拦截旧稿",
        col: C.red
      },
      {
        num: "04",
        title: "隐私与防幻觉",
        rules: "本机加密密钥  ·  回执脱敏  ·  数字门槛 ≥0.95",
        passTxt: "✓ 脱敏达标 · 放行",
        blockTxt: "✗ 数字 <0.95 · 转人工",
        col: C.ink
      }
    ];

    const y0 = 258, dy = 186;
    const gateX = 1235;
    const laneGroups = [];
    const tokens = [];

    f.t(110, 174, "高风险动作与确定性校验规则", "xs b m");
    f.t(gateX, 174, "确定性代码闸门", "xs b h mid");
    f.line(110, 190, 1810, 190, C.ink, 2);

    gates.forEach((g, i) => {
      const y = y0 + i * dy;
      if (i > 0) f.line(110, y - 90, 1810, y - 90, C.line, 1.2);

      const lg = f.add("g", { class: "mv" });
      lg.append(el("text", { x: 110, y: 12, class: "serif xl b", fill: g.col }, g.num));
      lg.append(el("text", { x: 186, y: -12, class: "s b", fill: g.col, style: "font-size:28px" }, g.title));
      lg.append(el("text", { x: 186, y: 28, class: "xs m", style: "font-size:21px" }, g.rules));

      // 锐利双轨（上：主蓝合法放行轨，下：深红冲突拦截轨）
      lg.append(el("line", { x1: 760, y1: -26, x2: 1478, y2: -26, stroke: "#DCE6F2", "stroke-width": 6 }));
      lg.append(el("line", { x1: 760, y1: 30, x2: gateX - 6, y2: 30, stroke: "#F5D9DB", "stroke-width": 6 }));
      lg.append(el("line", { x1: gateX + 6, y1: 30, x2: 1478, y2: 30, stroke: C.ghost, "stroke-width": 3, "stroke-dasharray": "6 6" }));

      // 竖向确定性代码挡板（锐角无圆角）
      lg.append(el("rect", { x: gateX - 5, y: -54, width: 10, height: 110, fill: g.col === C.red ? C.red : C.ink }));

      lg.append(el("text", { x: 1502, y: -18, class: "xs b c", style: "font-size:22px" }, g.passTxt));
      lg.append(el("text", { x: 1502, y: 38, class: "xs b h", style: "font-size:22px" }, g.blockTxt));

      laneGroups.push({ g: lg, y });

      // 锐角指令滑块（非胶囊）
      const passTok = f.add("g", { class: "mv" });
      passTok.append(el("rect", { x: -48, y: -14, width: 96, height: 28, fill: C.blue }));
      passTok.append(el("text", { x: 0, y: 6, class: "xs b w mid", style: "font-size:16.5px" }, "合法请求"));

      const blkTok = f.add("g", { class: "mv" });
      blkTok.append(el("rect", { x: -48, y: -14, width: 96, height: 28, fill: C.red }));
      blkTok.append(el("text", { x: 0, y: 6, class: "xs b w mid", style: "font-size:16.5px" }, "冲突/异常"));

      const hitX = f.t(gateX - 18, y + 38, "×", "s b h end", undefined, 99, { class: "mv", style: "font-size:28px" });
      tokens.push({ passTok, blkTok, hitX, y });
    });

    return (k) => {
      gates.forEach((_, i) => {
        const allOn = k === 4;
        const fired = allOn || i <= k;
        const focus = allOn || i === k;
        put(laneGroups[i].g, 0, laneGroups[i].y, { o: focus ? 1 : (i < k ? 0.50 : 0.24) });

        const t = tokens[i];
        put(t.passTok, fired ? 1405 : 815, t.y - 26, { o: focus ? 1 : (fired ? 0.50 : 0.24), delay: allOn ? i * 60 : 60 });
        put(t.blkTok, fired ? gateX - 66 : 815, t.y + 30, { o: focus ? 1 : (fired ? 0.50 : 0.24), delay: allOn ? i * 60 + 90 : 140 });
        put(t.hitX, 0, 0, { o: fired && focus ? 1 : 0, delay: 300 });
      });
    };
  });

  /* ==========================================================================
     P13 · 迭代前后效率实测：纯双色编辑式矢量对照（去红圆角框、去第三色）
     ========================================================================== */
  slide("efficiency", "迭代前后效率实测：只汇报可复现数据，绝不虚构“提效 X%”", "", 3, (f) => {
    const eff = window.CHARTS_DATA.efficiency;

    f.t(110, 190, eff.leftTitle, "s b c");
    f.rect(110, 216, 20, 14, "#BAC8DB");
    f.t(140, 230, "迭代前基线", "xs m", undefined, 99, { style: "font-size:19px" });
    f.rect(285, 216, 20, 14, C.blue);
    f.t(315, 230, "预算收口后", "xs b c", undefined, 99, { style: "font-size:19px" });
    f.rect(460, 216, 20, 14, C.red);
    f.t(490, 230, "0 次新增（断点复用）", "xs b h", undefined, 99, { style: "font-size:19px" });

    const xBase = 345, maxW = 430;
    const leftBeforeBars = [], leftAfterBars = [];

    eff.leftItems.forEach((it, i) => {
      const y = 304 + i * 116;
      f.t(110, y - 2, it.label, "xs b");
      f.t(110, y + 26, `(${it.unit})`, "xs m", undefined, 99, { style: "font-size:18px" });
      f.line(xBase, y - 34, xBase, y + 42, C.line, 1.8);

      const bBefore = f.add("rect", { x: 0, y: -14, width: maxW, height: 28, fill: "#BAC8DB", class: "mv", style: "cursor:pointer" });
      const bAfter = f.add("rect", { x: 0, y: -14, width: maxW, height: 28, fill: it.accent === "red" ? C.red : C.blue, class: "mv", style: "cursor:pointer" });

      const tip = `<b>${esc(it.label)}</b><br>优化前：${esc(it.beforeText)}<br>优化后：<b>${esc(it.afterText)}</b>`;
      [bBefore, bAfter].forEach(r => {
        r.addEventListener("mousemove", ev => showTip(ev, tip));
        r.addEventListener("mouseleave", hideTip);
      });

      const wBefore = Math.max(20, (it.before / it.max) * maxW);
      f.t(xBase + wBefore + 12, y - 8, it.beforeText, "xs m mono", 0, 99, { style: "font-size:19px" });

      const wAfter = it.after === 0 ? 12 : Math.max(20, (it.after / it.max) * maxW);
      f.t(xBase + wAfter + 12, y + 28, it.afterText, `xs b mono ${it.accent === "red" ? "h" : "c"}`, 1, 99, { style: "font-size:20px" });

      leftBeforeBars.push({ el: bBefore, y: y - 16, ratio: Math.max(0.05, it.before / it.max) });
      leftAfterBars.push({ el: bAfter, y: y + 20, ratio: it.after === 0 ? 0.025 : Math.max(0.05, it.after / it.max) });
    });

    f.line(110, 778, 930, 778, C.ink, 1.8, 1, 99);
    f.t(110, 822, "百级真实课程资料库增量同步验证（实机复测）", "xs b c", 1, 99);
    [
      ["字幕预取", "22 → 75 堂", "+53 堂"],
      ["课件同步", "70 → 73 份", "100% 断点复用"],
      ["课程总结", "189 → 195 堂", "零重复编译"]
    ].forEach(([l, v, sub], i) => {
      const bx = 110 + i * 282;
      f.t(bx, 868, l, "xs m", 1, 99);
      f.t(bx, 910, v, "s b c mono", 1, 99, { style: "font-size:27px" });
      f.t(bx, 946, sub, "xs", 1, 99, { style: "font-size:18.5px" });
    });

    // 右侧：官网 FCP 拆包实测
    f.line(962, 166, 962, 956, C.line, 1.5);
    f.t(995, 190, eff.rightTitle, "s b c");

    const yBase = 838, maxH = 540, maxVal = 35;
    [0, 10, 20, 30].forEach(v => {
      const y = yBase - (v / maxVal) * maxH;
      f.line(1055, y, 1805, y, v === 0 ? C.ink : C.ghost, v === 0 ? 2 : 1.5);
      f.t(1042, y + 6, v + " s", "xs m end mono", undefined, 99, { style: "font-size:18px" });
    });

    const rightBars = [];
    eff.rightItems.forEach((it, i) => {
      const cx = 1152 + i * 195;
      const b = f.add("rect", { x: -46, y: -maxH, width: 92, height: maxH, fill: it.color, class: "mv", style: "cursor:pointer" });
      b.addEventListener("mousemove", ev => showTip(ev, `<b>${esc(it.label)}</b> ${esc(it.sub)}<br>首屏 FCP：<b>${esc(it.text)}</b>`));
      b.addEventListener("mouseleave", hideTip);

      const hPx = (it.value / maxVal) * maxH;
      const fromStep = i === 0 ? 0 : 2;
      f.t(cx, yBase - hPx - 14, it.text, `xs b mid mono ${i === 3 ? "h" : (i === 0 ? "m" : "c")}`, fromStep, 99, { style: "font-size:21px" });
      f.t(cx, yBase + 40, it.label, `xs b mid ${i === 3 ? "h" : ""}`, fromStep, 99, { style: "font-size:20px" });
      f.t(cx, yBase + 72, it.sub, "xs m mid", fromStep, 99, { style: "font-size:18px" });

      rightBars.push({ el: b, x: cx, ratio: it.value / maxVal, isOld: i === 0 });
    });

    // 无框编辑式红顶线结论标注 + 干净下绕曲线
    f.line(1306, 268, 1805, 268, C.red, 3, 2, 99);
    f.t(1306, 314, "首页 HTML 体积：-99.90%", "l b h", 2, 99, { style: "font-size:32px" });
    f.t(1306, 358, "20.13 MB  →  21.1 KB（首屏秒开 0.86 s）", "xs b", 2, 99);
    f.t(1306, 396, "完整 19.9 MB 字典改由后台异步加载，不阻塞首屏", "xs m", 2, 99, { style: "font-size:19px" });
    f.path("M 1206,368 C 1270,545 1475,672 1712,772", { fill: "none", stroke: C.red, "stroke-width": 2.8, "stroke-dasharray": "8 7", class: "flow-dash" }, 2, 99);

    return (k) => {
      leftBeforeBars.forEach((b, i) => put(b.el, xBase, b.y, { sx: b.ratio, o: 1, delay: i * 45 }));
      leftAfterBars.forEach((b, i) => put(b.el, xBase, b.y, { sx: k >= 1 ? b.ratio : 0.002, o: k >= 1 ? 1 : 0, delay: i * 65 }));
      rightBars.forEach((b, i) => {
        const showBar = b.isOld ? true : k >= 2;
        put(b.el, b.x, yBase, { sy: showBar ? b.ratio : 0.002, o: showBar ? 1 : 0, delay: b.isOld ? 0 : i * 95 });
      });
    };
  });

  /* ==========================================================================
     P14 · 下一步演进与总结：纯粹瑞士编辑式（去胶囊标签、去圆角代码框、严格双色）
     ========================================================================== */
  slide("roadmap", "下一步演进与总结：走向可复现、可实证的校园 AI 工作台", "", 3, (f) => {
    const sx = [180, 745, 1310];
    const axisY = 264;
    f.line(140, axisY, 1780, axisY, C.blueMid, 3.5, 0, 99);

    const stages = [
      {
        code: "STAGE 01",
        title: "混合检索与拒答并轨",
        lines: ["BM25 + 本地向量检索合入产品", "补齐 2/14 同义词漏检缺口", "接入置信门槛实现无答案拒答"],
        col: C.blue
      },
      {
        code: "STAGE 02",
        title: "真题盲评与端到端账单",
        lines: ["抽取 30–50 道真实课程考题", "构建双人盲评金标准评测集", "公开端到端 Token 与耗时账单"],
        col: C.red
      },
      {
        code: "STAGE 03",
        title: "同学配对实测验证",
        lines: ["邀请 8–12 名交大同学参与", "纯人工 vs 用助手（含核对修正）", "以配对样本衡量真实端到端增益"],
        col: C.ink
      }
    ];
    stages.forEach((st, i) => {
      const x = sx[i];
      f.circle(x, axisY, 14, C.white, 0, 99, { stroke: st.col, "stroke-width": 4.5 });
      f.t(x + 28, axisY - 12, st.code, "xs b mono", 0, 99, { fill: st.col });
      f.t(x + 28, axisY + 38, st.title, "s b", 0, 99, { fill: st.col === C.red ? C.red : C.ink, style: "font-size:29px" });
      st.lines.forEach((ln, j) => f.t(x + 28, axisY + 92 + j * 44, "·  " + ln, "xs m", 0, 99));
    });

    f.line(110, 578, 1810, 578, C.ink, 2.2, 1, 99);

    // 左下：核心交付宣言（纯排版 + 底部细线关键词，零胶囊！）
    f.t(110, 642, "核心交付定位", "xs b h", 1, 99);
    f.t(110, 718, "它不是一个套壳聊天框，", "serif b c", 1, 99, { style: "font-size:44px" });
    f.t(110, 782, "而是可安装、可复现、守住隐私的校园 AI 工作台。", "serif b", 1, 99, { style: "font-size:38px" });
    f.line(110, 836, 980, 836, C.line, 1.5, 1, 99);
    f.t(110, 878, "交大免费模型实跑   ·   本机 SQLite + 647 Wiki   ·   确定性安全闸门   ·   全流程开源可验", "xs b c", 1, 99, { style: "font-size:20px" });

    // 右下：7 组待执行 A/B 实验（无圆角框，纯等宽编号 + 细横线表）
    f.line(1056, 608, 1056, 944, C.line, 1.5, 2, 99);
    f.t(1094, 642, "7 组待执行 A/B 对照实验（已入评估报告）", "xs b c", 2, 99);

    const exps = [
      ["AB01–03", "BM25 vs 混合检索 · 无答案拒答 · LLM Wiki vs RAG", C.blue],
      ["AB04–05", "纯文/视觉分流阈值 · Critic ≥0.95 数字核验灵敏度", C.red],
      ["AB06–07", "8–12 名同学配对实测 · 问卷与备考端到端耗时", C.ink]
    ];
    const expGroups = exps.map(([code, desc, col]) => {
      const g = f.add("g", { class: "mv" });
      g.append(el("line", { x1: 0, y1: 24, x2: 716, y2: 24, stroke: C.ghost, "stroke-width": 1.5 }));
      g.append(el("text", { x: 0, y: 2, class: "xs b mono", fill: col, style: "font-size:21px" }, code));
      g.append(el("text", { x: 118, y: 2, class: "xs", fill: C.ink, style: "font-size:20.5px" }, desc));
      return g;
    });

    return (k) => {
      expGroups.forEach((g, i) => put(g, 1094, k >= 2 ? 718 + i * 86 : 748 + i * 86, { o: k >= 2 ? 1 : 0, delay: i * 90 }));
    };
  });
})();
