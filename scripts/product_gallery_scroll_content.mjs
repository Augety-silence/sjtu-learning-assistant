/** 展示文案与入口归属。自包含，供单文件 HTML 序列化使用。 */
export function getScrollModules(scenes) {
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

/** 仅裁剪自动演示步骤；原场景与应用的手动搜索能力保持原样。 */
export function getScrollPlaybackPlan(scene, module) {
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
}
