/**
 * P8–P13 国际编辑式状态驱动幻灯片（1920×1080）
 * 视觉纪律：纯白画布 · 仅交大主蓝 (#0B4F9C) + 交大深红 (#C0262D) + 中性灰黑；
 * P9 2×2 图文+代码证据网格；P10 极简数字锚点（零彩色矩形框与色条）；P11 全五站动态摊开；P12 通俗化实测；P13 未来规划与诚实 Bad Case。
 */
(function () {
  const { C, esc, el, put, slide, createVideoWidget, showTip, hideTip, bindLightbox } = window.DeckCore;

  /* ==========================================================================
     P8 · 生态细节（上）：双自动播放 GIF + 纵向饱满大字三柱聚焦 + 免费语音声波
     ========================================================================== */
  slide("eco-media", "注重细节的生态打磨（上）：PDF 预览、字幕快搜与免费语音", "", 3, (f, html) => {
    html.append(createVideoWidget({
      left: 110, top: 162, width: 832,
      file: "04_pdf_preview.mp4",
      badge: "实录 04 · 《10-提示工程.pdf》页内检索"
    }));
    html.append(createVideoWidget({
      left: 978, top: 162, width: 832,
      file: "05_voice_calendar.mp4",
      badge: "实录 05 · 口述走交大免费语音站写 Mac 日历",
      badgeCls: "red"
    }));

    f.line(110, 772, 1810, 772, C.line, 1.5);
    const slider = f.bar(536, 4.5, C.blue, 0);

    const cols = [
      { cx: 378, t: "01 常见文件内置预览", d1: "PDF / PPT / Word 软件内直开", d2: "免切外部应用 · 关键词高亮溯源", col: C.blue },
      { cx: 960, t: "02 录播字幕快速搜索", d1: "复刻并增强 Canvas 录播体验", d2: "按关键词快速检索课堂原话与时间点", col: C.blue },
      { cx: 1542, t: "03 交大免费 AI 语音转文字", d1: "录音直传校内免费站 · 0 成本", d2: "口述灵感秒返中文，直写日程对话", col: C.red }
    ];

    const colGroups = cols.map((c, i) => {
      const g = f.add("g", { class: "mv" });
      if (i > 0) f.line(110 + i * 580 - 14, 798, 110 + i * 580 - 14, 996, C.ghost, 1.5);
      g.append(el("text", { x: 0, y: 0, class: "s b mid", fill: c.col, style: "font-size:29px" }, c.t));
      g.append(el("text", { x: 0, y: 52, class: "xs mid", fill: C.ink, style: "font-size:24px" }, c.d1));
      g.append(el("text", { x: 0, y: 94, class: "xs m mid", style: "font-size:22px" }, c.d2));
      return g;
    });

    const waveHeights = [16, 32, 48, 24, 52, 34, 18];
    const waves = waveHeights.map((h, i) => ({ el: f.bar(6.5, h, C.red, 0), x: 1732 + i * 13, y: 844 }));

    return (k) => {
      put(slider, cols[k].cx, 772, { fill: k === 2 ? C.red : C.blue });
      colGroups.forEach((g, i) => put(g, cols[i].cx, 854, { o: i === k ? 1 : (i < k ? 0.65 : 0.28) }));
      waves.forEach((w, i) => put(w.el, w.x, w.y, { sy: k === 2 ? 1 : 0.15, o: k === 2 ? 0.92 : 0.16, delay: i * 45 }));
    };
  });

  /* ==========================================================================
     P9 · 注重细节的工程优化（下）：2×2 国际编辑式四项实证图文 + 真实 Python 接口参数
     ========================================================================== */
  slide("eco-engineering", "注重细节的工程优化（下）：四项打通跨端与稳定运行的关键打磨", "", 4, (f, html) => {
    const grid = document.createElement("div");
    grid.className = "p9-grid";
    grid.innerHTML = `
      <div class="p9-cell" data-idx="0">
        <div class="p9-media">
          <img src="./media/details/mac_calendar.jpg" alt="macOS 系统日历双向同步实拍（敏感信息已打码）" data-zoomable>
        </div>
        <div class="p9-body">
          <div class="p9-head">
            <span class="p9-num">01</span>
            <h3 class="p9-title">平台与本地日历双向同步</h3>
          </div>
          <p class="p9-desc">Canvas 作业截止、课表与 AI 口述日程双向写入本地系统日历，修改实时同步。</p>
          <div class="p9-specs">
            <div class="p9-spec"><strong>macOS</strong><code>native_calendar.py</code> → <code>EventKitAdapter</code>（直连 Apple <code>EventKit / EKEventStore</code> 读写与变更监听）</div>
            <div class="p9-spec"><strong>Windows</strong><code>local_calendar.py</code> → <code>LocalCalendarAdapter</code>（应用内置 SQLite 独立存储，零 Outlook 依赖，按需导出 <code>.ics</code>）</div>
          </div>
        </div>
      </div>

      <div class="p9-cell" data-idx="1">
        <div class="p9-media">
          <img src="./media/details/pan_backup.jpg" alt="交大云盘分层目录备份实拍" data-zoomable>
        </div>
        <div class="p9-body">
          <div class="p9-head">
            <span class="p9-num">02</span>
            <h3 class="p9-title">交大云盘备份与跨端记忆平移</h3>
          </div>
          <p class="p9-desc">支持将 Canvas 原始课件、录播转写及本地 AI 加工讲义上传至交大云盘分层备份。</p>
          <div class="p9-specs">
            <div class="p9-spec"><strong>分层目录</strong>自动归档 <code>Canvas / Mail / Transcripts / AI Attachments / Archive</code></div>
            <div class="p9-spec"><strong>跨端平移</strong>更换电脑或重装后从云盘恢复，即可完整承接学习资料与历史处理记忆</div>
          </div>
        </div>
      </div>

      <div class="p9-cell accent" data-idx="2">
        <div class="p9-code-panel">
          <div class="p9-code-head">sjtu_learning_assistant / ai_tasks.py</div>
          <pre class="p9-code-block"><b>class</b> <em>AITask</em> / <em>AITaskEvent</em>:
  _ACTIVE_EXECUTIONS: dict[str, Thread]
  <b>normalize_page_context</b>(page_id, entity_ids)
<b># ai_stream_buffer.py</b>
<b>class</b> <em>AIStreamEventBuffer</em>:
  interval = 0.1s  # RLock 写入 SQLite WAL
<b># 切回原页按游标回读（缓存零重置）</b>
GET <b>get_ai_task_events</b>(task_id, <em>after_seq</em>)</pre>
          <div class="p9-code-foot">后台线程与 SQLite WAL 独立托管 · 切页不销毁</div>
        </div>
        <div class="p9-body">
          <div class="p9-head">
            <span class="p9-num">03</span>
            <h3 class="p9-title">多页面进程独立 · 切页不重置缓存</h3>
          </div>
          <p class="p9-desc">AI 运行、课件编译与资料浏览各自独立保活；切换到别的页面再返回，进度与缓存完整保留。</p>
          <div class="p9-specs">
            <div class="p9-spec"><strong>独立任务</strong><code>ai_tasks.py</code> 用 <code>_ACTIVE_EXECUTIONS</code> 与 <code>page_context</code> 在后台续跑并持久化事件序号</div>
            <div class="p9-spec"><strong>零重置恢复</strong>返回原页面仅按 <code>after_seq</code> 增量拉取 <code>AIStreamEventBuffer</code>，杜绝刷新丢进度</div>
          </div>
        </div>
      </div>

      <div class="p9-cell" data-idx="3">
        <div class="p9-media">
          <img src="./media/details/onboarding.jpg" alt="首次使用 4 步引导配置实拍" data-zoomable>
        </div>
        <div class="p9-body">
          <div class="p9-head">
            <span class="p9-num">04</span>
            <h3 class="p9-title">初次使用引导配置优化</h3>
          </div>
          <p class="p9-desc">针对新同学上手门槛最高的环节重构 4 步交互向导，开箱即可完成初始化。</p>
          <div class="p9-specs">
            <div class="p9-spec"><strong>模型直引</strong>内置交大免费 AI 密钥申请指引与一键连通测试，无需手改配置文件</div>
            <div class="p9-spec"><strong>本机登录</strong>Canvas / 云盘支持调用本机登录态直连，大幅减轻首次授权与抓包困难</div>
          </div>
        </div>
      </div>
    `;
    html.append(grid);
    bindLightbox();

    const cells = [...grid.querySelectorAll(".p9-cell")];
    return (k) => {
      cells.forEach((cell, i) => {
        const show = i <= k;
        cell.classList.toggle("active", show);
        cell.classList.toggle("dim", !show);
      });
    };
  });

  /* ==========================================================================
     P10 · AI 业务层透视（上）：含右侧内嵌浏览器侧栏的真实界面 + 极简数字锚点
     ========================================================================== */
  slide("xray-ui", "AI 大模型业务层透视（上）：界面四区背后的本地数据支撑", "", 5, (f, html) => {
    const zones = window.XRAY_ZONES;
    // 四个极简数字锚点（精准落在带内嵌浏览器侧栏的新截屏留白处，不遮挡界面任何文字）
    const pinPos = {
      1: { left: 15.0, top: 38.0 },
      2: { left: 53.5, top: 7.8  },
      3: { left: 53.5, top: 44.0 },
      4: { left: 93.0, top: 16.5 }
    };

    const left = document.createElement("div");
    left.className = "p10-left";
    left.innerHTML = `
      <div class="xray-stage" id="xray-stage">
        <img src="./media/shots/assistant_sidebar.jpg" alt="AI 助手与右侧内嵌浏览器侧栏实拍">
      </div>
    `;
    const right = document.createElement("div");
    right.className = "p10-right";
    right.id = "p10-right";

    html.append(left, right);
    const stageEl = left.querySelector("#xray-stage");
    const pinMap = new Map();
    const itemMap = new Map();
    let stepFocusId = 0;

    function applyFocus(id) {
      stageEl.classList.toggle("has-focus", !!id);
      right.classList.toggle("has-focus", !!id);
      zones.forEach(z => {
        pinMap.get(z.id).classList.toggle("focused", z.id === id);
        itemMap.get(z.id).classList.toggle("focused", z.id === id);
      });
    }

    zones.forEach(z => {
      const p = pinPos[z.id];
      const pin = document.createElement("button");
      pin.type = "button";
      pin.className = `xray-pin ${z.color === "red" ? "red" : ""}`;
      pin.style.cssText = `left:${p.left}%;top:${p.top}%`;
      pin.textContent = z.badge;
      pin.title = z.title;
      pin.addEventListener("mouseenter", () => applyFocus(z.id));
      pin.addEventListener("mouseleave", () => applyFocus(stepFocusId));
      pin.addEventListener("click", ev => { ev.stopPropagation(); stepFocusId = stepFocusId === z.id ? 0 : z.id; applyFocus(stepFocusId); });
      stageEl.append(pin);
      pinMap.set(z.id, pin);

      const item = document.createElement("div");
      item.className = "xray-item";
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
     P11 · AI 业务层透视（下）：全部 5 个 STEP 均可向下动态摊开 4 栏详细业务参数
     ========================================================================== */
  slide("xray-flow", "AI 大模型业务层透视（下）：五站前后端链路与业务参数全展开", "", 6, (f) => {
    const xs = [245, 602, 960, 1318, 1675];
    const cy = 368;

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
        p3: "切页 GET get_session_messages()",
        col: C.blue,
        detailTitle: "STEP 01 展开 · 前端请求参数、游标 GET 轮询与页面上下文透传",
        details: [
          { tbl: "POST start_ai_task()", col: C.blue, l1: "提交自然语言指令与附件路径", l2: "入参：session_id / prompt / attachments" },
          { tbl: "page_context 透传", col: C.blue, l1: "自动携带当前所在页与课程 ID", l2: "入参：page_id / source / entity_ids" },
          { tbl: "GET get_ai_task_events()", col: C.red, l1: "按递增游标 after_seq 增量拉流", l2: "仅拉取新增推理块，切页绝不丢进度" },
          { tbl: "GET get_session_messages()", col: C.ink, l1: "软件重启或切回会话完整恢复", l2: "与前端渲染状态彻底解耦、随时回读" }
        ]
      },
      {
        code: "STEP 02 · IPC & 文本清洗",
        t: "白名单建账与脱敏",
        p1: "pywebview IPC 签发唯一 task_id",
        p2: "PDF/Word 按字符预算提取正文",
        p3: "敏感 Cookie / 凭据正则脱敏",
        col: C.blue,
        detailTitle: "STEP 02 展开 · IPC 安全桥接校验、附件正文清洗与隐私脱敏规则",
        details: [
          { tbl: "pywebview 白名单路由", col: C.blue, l1: "零公网端口，仅放行注册方法", l2: "校验参数合法性并分配后台工作线程" },
          { tbl: "唯一 task_id 与状态建账", col: C.blue, l1: "写入 ai_tasks 初始 queued 状态", l2: "绑定 session_id 与 _ACTIVE_EXECUTIONS" },
          { tbl: "多格式附件正文提取", col: C.red, l1: "PDF / Word / PPT 按字符预算切片", l2: "防超长附件撑爆交大免费模型上下文" },
          { tbl: "敏感信息入模前脱敏", col: C.ink, l1: "正则清洗 Cookie / Token / 密码", l2: "确保隐私原文与账号凭据绝不外传" }
        ]
      },
      {
        code: "STEP 03 · 知识检索与 LLM",
        t: "LLM Wiki + 多词编排推理",
        p1: "knowledge_wiki() + knowledge_search()",
        p2: "DeepSeek-V3/Flash Function Call",
        p3: "max_steps 硬上限 + 工具哈希缓存",
        col: C.red,
        detailTitle: "STEP 03 展开 · 预编译 LLM Wiki 检索与交大免费大模型受控工具编排",
        details: [
          { tbl: "CourseWiki (course-wiki-v1)", col: C.blue, l1: "直读预编译概念地图与同义词表", l2: "每条结论绑定 [source:文档id] 溯源" },
          { tbl: "knowledge_search() / read()", col: C.blue, l1: "按课程范围多词全文定位原文片段", l2: "按 max_chars 预算直读对应 MD 讲义" },
          { tbl: "DeepSeek Function Calling", col: C.red, l1: "多轮 ReAct 规划与参数结构化生成", l2: "实时输出 reasoning / progress 增量流" },
          { tbl: "max_steps + 哈希防重", col: C.ink, l1: "硬上限拦截死循环，防免费额度耗尽", l2: "同参数只读工具直接命中本地结果缓存" }
        ]
      },
      {
        code: "STEP 04 · 本地持久化",
        t: "四类 SQLite 账本落盘",
        p1: "任务状态机 + 增量事件序号 seq",
        p2: "全量工具入参 / 返回结果留痕",
        p3: "真实 prompt / completion tokens",
        col: C.red,
        detailTitle: "STEP 04 展开 · 实时落盘的四类本地 SQLite 账本与前端 GET 映射",
        details: [
          { tbl: "ai_chat_sessions / messages", col: C.blue, l1: "对话历史与脱敏附件池", l2: "GET get_session_messages(sid)" },
          { tbl: "ai_tasks / ai_task_events", col: C.blue, l1: "后台状态机与增量序号 seq", l2: "GET get_ai_task_events(after_seq)" },
          { tbl: "ai_agent_traces", col: C.red, l1: "每步 Prompt / Tool 入参与回执", l2: "供前端展开工具调用证据链" },
          { tbl: "ai_usage_records / runtime", col: C.ink, l1: "prompt / completion tokens", l2: "10 RPM / 300K TPM 令牌桶状态" }
        ]
      },
      {
        code: "STEP 05 · 限流与回读",
        t: "令牌桶外发 + 写后核验",
        p1: "硬限流 10 RPM / 300K TPM",
        p2: "写问卷校验 24 位版本指纹",
        p3: "必调 campus_survey_read 回读",
        col: C.ink,
        detailTitle: "STEP 05 展开 · 外发令牌桶限流、版本指纹校验与写后强制回读闭环",
        details: [
          { tbl: "10 RPM / 300K TPM 限流", col: C.blue, l1: "本地令牌桶平滑排队外发请求", l2: "避免触发交大免费接口 429 限频报错" },
          { tbl: "写前人工确认闸门", col: C.blue, l1: "改文件 / 发邮件 / 写问卷前预览", l2: "需用户点击确认后才真正落盘或提交" },
          { tbl: "24 位版本指纹防覆盖", col: C.red, l1: "提交前比对平台当前 SHA 指纹", l2: "若队友已修改则立即拦截旧草稿" },
          { tbl: "写后强制平台回读", col: C.ink, l1: "必调 campus_survey_read 复查", l2: "核验回执写入 ai_task_events 推回前端" }
        ]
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

    // 锐角编辑式指令游标
    const pkt = f.add("g", { class: "mv" });
    pkt.append(el("rect", { x: -116, y: -40, width: 232, height: 36, fill: C.blue }));
    pkt.append(el("text", { x: 0, y: -15, class: "xs b w mid", style: "font-size:18.5px" }, "任务：新建交大问卷"));
    pkt.append(el("polygon", { points: "-7,-4 7,-4 0,7", fill: C.blue }));

    // Step 5：顶部前端 GET 增量回流弧（STEP 05 → STEP 01）
    const loopPath = `M ${xs[4]},${cy - 30} C ${xs[4]},184 ${xs[0]},184 ${xs[0]},${cy - 30}`;
    f.path(loopPath, { fill: "none", stroke: C.red, "stroke-width": 3, "stroke-dasharray": "9 7", class: "flow-dash" }, 5, 99);
    f.t(960, 206, "← 写后回执入库 ai_task_events(seq)，前端按游标 GET 增量刷新（软件重启完整回读终态）", "xs b h mid halo", 5, 99, { style: "font-size:20px" });
    const loopBead = f.circle(0, 0, 7, C.red, 5, 99, { stroke: "#FFF", "stroke-width": 2.5 });
    loopBead.append(el("animateMotion", { dur: "3.2s", repeatCount: "indefinite", path: loopPath }));

    // 下半区公共顶分隔线
    f.line(110, 650, 1810, 650, C.ink, 2.2);

    // 为全部 5 个 STEP 各建一组向下扇出展开的 4 栏规格视图（先画扇出虚线，再叠白描边标题，彻底杜绝穿字！）
    const detailLayers = stations.map((st, sIdx) => {
      const layer = f.add("g", { class: "mv" });
      const titleCol = st.col === C.red ? C.red : (st.col === C.ink ? C.ink : C.blue);

      st.details.forEach((d, i) => {
        const lx = 110 + i * 432;
        layer.append(el("path", {
          d: `M ${xs[sIdx]},${cy + 188} C ${xs[sIdx]},712 ${lx + 185},696 ${lx + 185},748`,
          fill: "none",
          stroke: d.col,
          "stroke-width": 1.8,
          "stroke-dasharray": "5 5",
          opacity: 0.45
        }));

        const colG = el("g", { transform: `translate(${lx},756)` });
        colG.append(el("line", { x1: 0, y1: 0, x2: 398, y2: 0, stroke: d.col, "stroke-width": 3.5 }));
        if (i > 0) colG.append(el("line", { x1: -18, y1: 12, x2: -18, y2: 204, stroke: C.line, "stroke-width": 1.4 }));
        colG.append(el("text", { x: 0, y: 46, class: "xs b mono", fill: d.col, style: "font-size:19.5px" }, d.tbl));
        colG.append(el("text", { x: 0, y: 98, class: "xs", fill: C.ink, style: "font-size:21.5px" }, d.l1));
        colG.append(el("text", { x: 0, y: 146, class: "xs m mono", style: "font-size:17.5px" }, d.l2));
        colG.append(el("line", { x1: 0, y1: 196, x2: 398, y2: 196, stroke: C.ghost, "stroke-width": 1.5 }));
        layer.append(colG);
      });
      layer.append(el("text", { x: 110, y: 698, class: "s b halo", fill: titleCol }, st.detailTitle));
      return layer;
    });

    return (k) => {
      const idx = Math.min(4, k);
      const col = idx === 2 || idx === 3 ? C.red : idx === 4 ? C.ink : C.blue;
      put(pkt, xs[idx], cy - 42);
      pkt.querySelector("rect").setAttribute("fill", col);
      pkt.querySelector("polygon").setAttribute("fill", col);

      detailLayers.forEach((layer, sIdx) => {
        const active = sIdx === idx;
        put(layer, 0, active ? 0 : 18, { o: active ? 1 : 0 });
        layer.style.pointerEvents = active ? "auto" : "none";
      });
    };
  });

  /* ==========================================================================
     P12 · 迭代前后实测：通俗化表达（断点复用省免费额度 + 优化官网加载速度）
     ========================================================================== */
  slide("efficiency", "迭代前后实测：断点复用省大模型额度，优化官网加载速度", "", 3, (f) => {
    const eff = window.CHARTS_DATA.efficiency;

    f.t(110, 190, eff.leftTitle, "s b c");
    f.rect(110, 216, 20, 14, "#BAC8DB");
    f.t(140, 230, "优化前", "xs m", undefined, 99, { style: "font-size:19px" });
    f.rect(240, 216, 20, 14, C.blue);
    f.t(270, 230, "篇幅压缩后", "xs b c", undefined, 99, { style: "font-size:19px" });
    f.rect(410, 216, 20, 14, C.red);
    f.t(440, 230, "0 次重调（直接复用缓存）", "xs b h", undefined, 99, { style: "font-size:19px" });

    const xBase = 365, maxW = 400;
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

    f.line(110, 816, 930, 816, C.ink, 1.8, 1, 99);
    f.t(110, 864, "真实课内资料库增量同步实测（零重复编译）", "xs b c", 1, 99);
    [
      ["课堂字幕同步", "22 → 75 堂", "新增 +53 堂"],
      ["课件讲义同步", "70 → 73 份", "已有断点全复用"],
      ["课程知识点总结", "189 → 195 堂", "旧课零重复扣费"]
    ].forEach(([l, v, sub], i) => {
      const bx = 110 + i * 282;
      f.t(bx, 912, l, "xs m", 1, 99);
      f.t(bx, 956, v, "s b c mono", 1, 99, { style: "font-size:28px" });
      f.t(bx, 994, sub, "xs", 1, 99, { style: "font-size:19.5px" });
    });

    // 右侧：项目官网打开速度对比
    f.line(962, 166, 962, 996, C.line, 1.5);
    f.t(995, 190, eff.rightTitle, "s b c");

    const yBase = 892, maxH = 580, maxVal = 35;
    [0, 10, 20, 30].forEach(v => {
      const y = yBase - (v / maxVal) * maxH;
      f.line(1055, y, 1805, y, v === 0 ? C.ink : C.ghost, v === 0 ? 2 : 1.5);
      f.t(1042, y + 6, v + " s", "xs m end mono", undefined, 99, { style: "font-size:18px" });
    });

    const rightBars = [];
    eff.rightItems.forEach((it, i) => {
      const cx = 1152 + i * 195;
      const b = f.add("rect", { x: -46, y: -maxH, width: 92, height: maxH, fill: it.color, class: "mv", style: "cursor:pointer" });
      b.addEventListener("mousemove", ev => showTip(ev, `<b>${esc(it.label)}</b>（${esc(it.sub)}）<br>打开耗时：<b>${esc(it.text)}</b>`));
      b.addEventListener("mouseleave", hideTip);

      const hPx = (it.value / maxVal) * maxH;
      const fromStep = i === 0 ? 0 : 2;
      f.t(cx, yBase - hPx - 14, it.text, `xs b mid mono ${i === 3 ? "h" : (i === 0 ? "m" : "c")}`, fromStep, 99, { style: "font-size:21px" });
      f.t(cx, yBase + 40, it.label, `xs b mid ${i === 3 ? "h" : ""}`, fromStep, 99, { style: "font-size:20px" });
      f.t(cx, yBase + 72, it.sub, "xs m mid", fromStep, 99, { style: "font-size:18px" });

      rightBars.push({ el: b, x: cx, ratio: it.value / maxVal, isOld: i === 0 });
    });

    f.line(1306, 268, 1805, 268, C.red, 3, 2, 99);
    f.t(1306, 314, "首页文件体积直降 99.90%", "l b h", 2, 99, { style: "font-size:32px" });
    f.t(1306, 358, "20.13 MB  →  21.1 KB（最快 0.86 s 打开）", "xs b", 2, 99);
    f.t(1306, 396, "完整 19.9 MB 词典改由后台静默加载，不再卡住页面", "xs m", 2, 99, { style: "font-size:19px" });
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
     P13 · 未来迭代方案：邀请更多同学测试、优化 AI 调用，客观正视 3 类典型 Bad Case
     ========================================================================== */
  slide("roadmap", "未来迭代方案：邀请同学实测打磨，正视短板持续改进", "", 3, (f) => {
    const sx = [165, 740, 1315];
    const axisY = 258;
    f.line(120, axisY, 1795, axisY, C.blueMid, 3.5, 0, 99);

    const plans = [
      {
        code: "PLAN 01",
        title: "邀请更多同学真实测试",
        lines: ["走出开发者单机环境，开放校内试用", "覆盖多专业课表与 Win / macOS 机型", "收集真实高频痛点与端到端使用反馈"],
        col: C.blue
      },
      {
        code: "PLAN 02",
        title: "优化 AI 调用与编排流程",
        lines: ["精简多步工具往返链路，减少空转", "引入语义检索补齐同义词召回能力", "提升免费慢模型下的响应稳定度"],
        col: C.red
      },
      {
        code: "PLAN 03",
        title: "补齐输出约束与长期记忆",
        lines: ["为关键指令与工具参数建立强校验", "构建跨周次、跨课程的个人学习记忆", "让助手随使用逐步熟悉个人习惯"],
        col: C.ink
      }
    ];
    plans.forEach((st, i) => {
      const x = sx[i];
      f.circle(x, axisY, 14, C.white, 0, 99, { stroke: st.col, "stroke-width": 4.5 });
      f.t(x + 28, axisY - 12, st.code, "xs b mono", 0, 99, { fill: st.col });
      f.t(x + 28, axisY + 38, st.title, "s b", 0, 99, { fill: st.col === C.red ? C.red : C.ink, style: "font-size:29px" });
      st.lines.forEach((ln, j) => f.t(x + 28, axisY + 92 + j * 44, "·  " + ln, "xs m", 0, 99));
    });

    // 下半区：客观承认当前真实存在的 3 类典型 Bad Case（克制坦诚，瑞士三栏细线表）
    f.line(110, 548, 1810, 548, C.ink, 2.2, 1, 99);
    f.t(110, 602, "客观正视当前存在的 3 类典型 Bad Case（下一阶段重点攻克）", "s b h", 1, 99);

    const badCases = [
      {
        num: "BAD CASE 01",
        title: "浏览器缓存读取尚不够稳定",
        l1: "跨系统与多浏览器环境下，登录态与",
        l2: "本地缓存路径偶发读取失效或过期。",
        fix: "改进：增强读取异常自愈与一键重连引导"
      },
      {
        num: "BAD CASE 02",
        title: "对 AI 输出尚未建立严格约束",
        l1: "交大免费慢模型偶发偏离指定格式、",
        l2: "遗漏字段或产生冗余工具调用。",
        fix: "改进：引入 Schema 硬校验与失败自动重试"
      },
      {
        num: "BAD CASE 03",
        title: "长期记忆存储功能尚未完善",
        l1: "跨课程偏好、易错知识点与过往批注",
        l2: "尚未沉淀为可持续检索的结构化记忆。",
        fix: "改进：建立独立记忆账本与按需召回机制"
      }
    ];

    const bcGroups = badCases.map((bc, i) => {
      const bx = 110 + i * 586;
      const g = f.add("g", { class: "mv" });
      g.append(el("line", { x1: 0, y1: 0, x2: 528, y2: 0, stroke: i === 1 ? C.red : C.blue, "stroke-width": 3.5 }));
      if (i > 0) g.append(el("line", { x1: -28, y1: 12, x2: -28, y2: 244, stroke: C.line, "stroke-width": 1.4 }));
      g.append(el("text", { x: 0, y: 40, class: "xs b mono", fill: i === 1 ? C.red : C.blue, style: "font-size:19px" }, bc.num));
      g.append(el("text", { x: 0, y: 84, class: "s b", fill: C.ink, style: "font-size:27px" }, bc.title));
      g.append(el("text", { x: 0, y: 136, class: "xs m", style: "font-size:21px" }, bc.l1));
      g.append(el("text", { x: 0, y: 172, class: "xs m", style: "font-size:21px" }, bc.l2));
      g.append(el("line", { x1: 0, y1: 204, x2: 528, y2: 204, stroke: C.ghost, "stroke-width": 1.5 }));
      g.append(el("text", { x: 0, y: 242, class: "xs b", fill: i === 1 ? C.red : C.blue, style: "font-size:20px" }, bc.fix));
      return { g, x: bx };
    });

    f.line(110, 944, 1810, 944, C.line, 1.4, 2, 99);
    f.t(110, 990, "汇报人：周济睿  ·  github.com/Augety-silence/sjtu-learning-assistant", "xs m", 2, 99, { style: "font-size:20px" });
    f.t(1810, 990, "感谢各位老师与同学聆听，欢迎提问与批评指正！", "s b c end", 2, 99, { style: "font-size:25px" });

    return (k) => {
      bcGroups.forEach((b, i) => put(b.g, b.x, k >= 1 ? 644 : 676, { o: k >= 1 ? 1 : 0, delay: i * 85 }));
    };
  });
})();
