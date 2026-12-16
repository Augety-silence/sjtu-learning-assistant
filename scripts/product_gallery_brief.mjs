/** 迭代前纵向 Brief Introduction 的原文案与样式。 */
export function getBriefModules(scenes) {
  const groups = [
    ["overview", "学习概览", "课程、资料与日程，一个入口就能找到。", "product-overview", ["product-overview", "product-loading"]],
    ["settings", "交大 AI 与语音", "连接交大 AI 与语音，打开学习新方式。", "system-settings-ai", ["product-settings", "system-settings-general", "system-settings-ai"]],
    ["calendar", "日程安排", "连接本机课表，再添一项自己的计划。", "product-calendar-connect", ["product-calendar-connect", "product-calendar", "product-timetable-import"]],
    ["materials", "课程资料", "打开讲义，搜索关键词并定位下一处。", "product-materials", ["product-materials"]],
    ["resources", "本机资料", "把真实文件带进来，直接打开阅读。", "", []],
    ["knowledge", "课程知识库", "搜索知识，再跳到下一处相关段落。", "product-knowledge", ["product-knowledge", "workflow-knowledge-sync", "fixture-content-search", "fixture-knowledge-reader-audit", "fixture-knowledge-results-smoke", "fixture-slide-search-check"]],
    ["assignments", "作业中心", "读清任务要求，准备文件并预演提交。", "system-assignment-file", ["product-assignments", "system-assignment-file", "system-assignment-url"]],
    ["messages", "消息与邮件", "读完课程通知，接着写好一封回复。", "system-mail-send", ["product-messages", "system-mail-send", "fixture-message-center"]],
    ["cloud", "交大云盘", "选好资料，创建分享并复制链接。", "workflow-cloud-share", ["workflow-cloud-share", "product-backup", "workflow-cloud-backup", "fixture-current-term-md", "fixture-markdown-progress"]],
    ["media", "视频与字幕", "播放课程视频，查看字幕与仿真讲义。", "workflow-media-results", ["product-videos", "workflow-media-cancel", "workflow-media-results", "fixture-subtitle-player", "fixture-transcript-reader-audit"]],
    ["assistant", "AI 与作品", "AI 仿真生成作品，预览后可确认保存。", "system-ai-artworks", ["product-ai-chat", "system-ai-artworks", "system-ai-workspace", "fixture-ai-execution", "fixture-aime-execution", "fixture-chat-steering", "fixture-office-output", "fixture-financial-excel"]],
    ["web", "网页与水源", "点开网页，在 AI 右侧继续阅读。", "system-ai-community-sidebar", ["product-campus-web", "system-ai-community-sidebar"]],
    ["mcp", "MCP 接入", "连接学习工具，马上查询课程资料。", "system-ai-mcp", ["system-ai-mcp", "fixture-mcp-config"]],
  ];
  const headlines = {
    overview: "上海交通大学\n学习助手",
    calendar: "课表和计划\n一起安排",
    materials: "课程资料\n打开就能学",
    resources: "本机文件\n直接接着读",
    knowledge: "关键词\n带你找到答案",
    assignments: "作业要求\n读清再提交",
    messages: "课程通知\n读完就能回复",
    cloud: "课程资料\n轻松分享",
    media: "课堂内容\n再听一遍",
    assistant: "从一个问题\n到一份作品",
    web: "网页和水源\n放进AI右侧",
    mcp: "学习工具\n连接就能查",
    settings: "交大AI和语音\n先连接再体验",
  };
  const used = new Set();
  const modules = groups.map(([id, title, description, preferred, ids]) => {
    const items = scenes.filter(scene => ids.includes(scene.id) || id === "resources" && scene.id.startsWith("resource-"));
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
  return modules.filter(module => module.scenes.length);
}

export function getBriefStyle() {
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
    html.story-ready { scroll-snap-type: y mandatory; }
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
    .story-live:not([hidden]) { animation: story-window-reveal 420ms var(--story-enter) both; }
    @keyframes story-window-reveal { from { opacity: .001; } to { opacity: 1; } }
    .story-live[data-manual="true"] { pointer-events: auto; }
    .story-live[hidden] { display: none; }
    .story-live #root { width: var(--story-base); height: 792px; transform-origin: 0 0; }
    .story-live .gallery { padding: 0 !important; margin: 0 !important; width: var(--story-base); max-width: none !important; background: #fff; }
    .story-live .gallery-layout { display: block !important; padding: 0 !important; margin: 0 !important; }
    .story-live .gallery-workspace { padding: 0 !important; margin: 0 !important; border: 0 !important; border-radius: 0 !important; }
    .story-live .gallery-stage, .story-live .gallery-extent, .story-live .gallery-viewport, .story-live iframe.gallery-frame { height: 792px !important; }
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
}
