/** 补齐取消与重试的操作链；直接更新 Gallery 使用的场景，保留模拟任务和断言。 */
export function prepareExperienceScenes(scenes) {
  const scene=scenes.find(item=>item.id==='workflow-media-cancel');
  if(!scene || scene.experienceRecovery)return scenes;
  const index=scene.steps.findIndex(step=>step.label==='等待材料回读');
  if(index<0)return scenes;
  scene.steps.splice(index,0,
    {kind:'click',label:'展开任务恢复操作',selector:'.transcript-drawer-actions summary'},
    {kind:'click',label:'取消当前整理任务',text:'取消任务',selector:'button',scope:'.transcript-detail-drawer',exact:true},
    {kind:'observe',label:'取消后详情关闭',selector:'.transcript-detail-drawer',absent:true},
    {kind:'click',label:'重新打开录像操作',selector:'.video-more button'},
    {kind:'click',label:'重新查看取消后的任务',text:'查看处理详情',selector:"[role='menuitem']"},
    {kind:'click',label:'展开重新生成操作',selector:'.transcript-drawer-actions summary'},
    {kind:'observe',label:'取消后可以重新生成',text:'重新生成课堂材料',selector:'.transcript-detail-drawer'},
    {kind:'click',label:'重新生成课堂材料',text:'重新生成课堂材料',selector:'button',scope:'.transcript-detail-drawer',exact:true},
    {kind:'observe',label:'提交重试后详情关闭',selector:'.transcript-detail-drawer',absent:true},
    {kind:'click',label:'打开重试后的录像操作',selector:'.video-more button'},
    {kind:'click',label:'回读重新生成的材料',text:'查看处理详情',selector:"[role='menuitem']"},
  );
  scene.name='媒体整理 · 取消与恢复';
  scene.description='取消正在整理的仿真任务，再重新生成并回读字幕与讲义。';
  scene.experienceRecovery=true;
  return scenes;
}

/** 展示文案与入口归属。自包含，供单文件 HTML 序列化使用。 */
export function getScrollModules(scenes) {
  const groups = [
    ["overview", "学习概览", "课程、资料与日程，一个入口看清安排。", "product-overview", ["product-overview", "product-loading"]],
    ["settings", "交大 AI 与语音", "配置交大 AI 与语音，预演连接和主题切换。", "system-settings-ai", ["product-settings", "system-settings-general", "system-settings-ai"]],
    ["calendar", "日程安排", "切换课表视图，预演连接和新增学习计划。", "product-calendar-connect", ["product-calendar-connect", "product-calendar", "product-timetable-import"]],
    ["materials", "课程资料", "选一门课，打开讲义并查找正文关键词。", "product-materials", ["product-materials"]],
    ["resources", "本机资料", "阅读本机原文件，比较文档、课件和表格。", "", []],
    ["knowledge", "课程知识库", "切换课程知识库，搜索并查看相关段落。", "product-knowledge", ["product-knowledge", "workflow-knowledge-sync", "fixture-content-search", "fixture-knowledge-reader-audit", "fixture-knowledge-results-smoke", "fixture-slide-search-check"]],
    ["assignments", "作业中心", "查看要求，尝试文件或链接的提交预演。", "system-assignment-file", ["product-assignments", "system-assignment-file", "system-assignment-url"]],
    ["messages", "消息与邮件", "筛选课程通知，读正文并预演邮件回复。", "system-mail-send", ["product-messages", "system-mail-send", "fixture-message-center"]],
    ["cloud", "交大云盘", "选择文件，预演分享期限和链接管理。", "workflow-cloud-share", ["workflow-cloud-share", "product-backup", "workflow-cloud-backup", "fixture-current-term-md", "fixture-markdown-progress"]],
    ["media", "视频与字幕", "播放课堂仿真视频，点字幕跳到对应片段。", "workflow-media-results", ["product-videos", "workflow-media-cancel", "workflow-media-results", "fixture-subtitle-player", "fixture-transcript-reader-audit"]],
    ["assistant", "AI 与作品", "体验 AI 仿真回复，再查看作品预览和确认。", "system-ai-artworks", ["product-ai-chat", "system-ai-artworks", "system-ai-workspace", "fixture-ai-execution", "fixture-aime-execution", "fixture-chat-steering", "fixture-office-output", "fixture-financial-excel"]],
    ["web", "网页与水源", "搜索水源节选，在 AI 右侧读帖并返回列表。", "system-ai-community-sidebar", ["product-campus-web", "system-ai-community-sidebar"]],
    ["mcp", "MCP 接入", "预演工具连接，查看可用工具与查询结果。", "system-ai-mcp", ["system-ai-mcp", "fixture-mcp-config"]],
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
  // 金融模型的 D4 核验依赖完整搜索、清空和再次定位；裁掉搜索会留下无法完成的断言。
  // 新增场景也可声明 completeSearch，保留完整的有序依赖链。
  if (scene.id === "fixture-financial-excel" || scene.completeSearch === true) {
    return {sceneId:scene.id,stepIndices:scene.steps.map((_,index)=>index),total:scene.steps.length};
  }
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

/** 任务提示属于体验站导览，不改变生产组件，也不推断操作已成功。 */
export function getExperienceMetadata(module) {
  const id = typeof module === "string" ? module : module?.id;
  const entries = {
    overview: {
      category: "开始使用",
      outcome: "从学习概览找到今天要处理的课程、资料和事项。",
      tasks: ["打开一门课程查看资料", "找到一项作业并读清截止要求", "从概览进入日程，查看自己的安排"],
      boundary: "课程 8 门、作业 8 项、资料 12 件、公告 4 条为 2026-12-09 本机节选，日期与数量不代表当前实时全量。",
      related: ["calendar", "materials", "assignments"],
    },
    settings: {
      category: "开始使用",
      outcome: "看清首次使用的连接步骤，并找到适合自己的外观。",
      tasks: ["浏览首次使用引导，尝试返回与稍后配置", "查看交大 AI 和语音连接入口", "切换浅色、深色或跟随系统外观"],
      boundary: "连接与配置只保存在本 HTML 内存中；学校 AI 仍需本人申请、获批及校园网条件，本页不申请或连接真实账号。",
      related: ["overview", "assistant", "mcp"],
    },
    calendar: {
      category: "学习任务",
      outcome: "把课表、作业截止与自建计划放在同一份日程里查看。",
      tasks: ["在日、周、月视图间切换", "预演连接本机日历或导入课表", "新增一项学习计划并回到日程查看"],
      boundary: "课表与日历连接、新增和修改为 HTML 内存模拟，不写入 macOS 日历或真实个人安排。",
      related: ["overview", "assignments", "materials"],
    },
    materials: {
      category: "课程与学习",
      outcome: "沿着课程找到讲义，在正文中定位需要复习的内容。",
      tasks: ["选择课程并打开一份讲义", "输入自己的关键词搜索正文", "尝试下一处、上一处或清除搜索"],
      boundary: "资料目录使用 2026-12-09 本机节选；本页只读取嵌入内容，不同步新的课程资料。未命中只表示本份内容没有匹配。",
      related: ["knowledge", "resources", "media"],
    },
    resources: {
      category: "课程与学习",
      outcome: "直接阅读实际嵌入的本机文件，观察不同格式的阅读方式。",
      tasks: ["打开一份 PDF 阅读原页", "尝试文档或课件预览", "查看表格或文本资料，比较内容结构"],
      boundary: "嵌入 6 件本机原文件；它们是导出时的固定副本，本页不读取或修改访客电脑上的其他文件。",
      related: ["materials", "knowledge", "assistant"],
    },
    knowledge: {
      category: "课程与学习",
      outcome: "从关键词进入课程知识，继续查看来源与相关段落。",
      tasks: ["切换课程知识库", "搜索一个概念并阅读命中的段落", "打开来源，尝试下一处相关内容"],
      boundary: "知识内容与搜索使用嵌入节选；同步和编译仅为演示。本页不代表生产知识库已经覆盖全部课程。",
      related: ["materials", "assistant", "media"],
    },
    assignments: {
      category: "学习任务",
      outcome: "先读清要求，再练习准备、确认与提交的完整路径。",
      tasks: ["打开作业，核对题目和提交要求", "切换文件提交或链接提交场景", "走到确认步骤，再查看演示回执"],
      boundary: "提交、草稿和回执为 HTML 内存模拟，不提交真实 Canvas 作业；真实截止与要求仍应以课程原页面为准。",
      related: ["materials", "resources", "calendar"],
    },
    messages: {
      category: "学习任务",
      outcome: "从一条课程消息发现要做的事，并准备下一步回复。",
      tasks: ["切换消息来源并搜索通知", "打开一条消息阅读正文", "预演填写邮件回复并检查确认结果"],
      boundary: "通知使用嵌入节选；邮件发送与已读修改只发生在 HTML 内存中，不发送邮件或改变真实消息状态。",
      related: ["assignments", "calendar", "assistant"],
    },
    cloud: {
      category: "学习任务",
      outcome: "为选定资料设置分享方式，并在生成后继续管理。",
      tasks: ["选择一份资料并创建演示分享", "调整有效期与提取码，查看生成结果", "手动复制演示链接或进入分享管理"],
      boundary: "云盘写入与分享为 HTML 内存模拟，example.invalid 链接无法访问真实文件；复制只由你点击触发。",
      related: ["resources", "assignments", "assistant"],
    },
    media: {
      category: "课程与学习",
      outcome: "把字幕当作视频目录，回到需要重听的课堂片段。",
      tasks: ["播放或暂停课堂仿真视频", "点击字幕时间跳到对应片段", "查看讲义与整理结果，再回到播放器"],
      boundary: "30 秒课堂视频、字幕和讲义整理为明确标注的仿真内容，不是原课程录像，也不调用实时转写服务。",
      related: ["materials", "knowledge", "assistant"],
    },
    assistant: {
      category: "AI 与连接",
      outcome: "从一个学习问题出发，体验回复、追问、作品预览与确认。",
      tasks: ["输入自己的问题，观察演示回复与执行轨迹", "尝试补充指令、停止或切换会话", "打开作品预览，查看写入前的确认步骤"],
      boundary: "AI 回复、工具调用与作品写入为 HTML 内存模拟，不发送付费模型请求；演示回复不构成真实知识回答或文件已保存的证明。",
      related: ["materials", "knowledge", "mcp"],
    },
    web: {
      category: "AI 与连接",
      outcome: "在 AI 旁边阅读水源原文，随时返回主题列表继续查找。",
      tasks: ["搜索水源主题节选", "打开命中主题并查看精选楼层", "在原文与 AI 摘要之间切换，再返回列表"],
      boundary: "水源为 2026-12-11 03:09 UTC 采集的 2 个主题、4 条精选帖；主题 264946 的 83 楼为元数据，未嵌入全量，AI 摘要为仿真。",
      related: ["assistant", "messages", "knowledge"],
    },
    mcp: {
      category: "AI 与连接",
      outcome: "看懂学习工具的接入、授权与查询如何配合 AI 使用。",
      tasks: ["打开服务配置，查看连接方式", "检查工具列表与授权范围", "预演查询课程资料并阅读结果"],
      boundary: "MCP 连接、授权与查询为 HTML 内存模拟，不启动访客电脑上的服务，也不授予真实文件或日历访问权限。",
      related: ["assistant", "settings", "knowledge"],
    },
  };
  const entry = entries[id] || {
    category: "更多探索",
    outcome: "选择一个入口，阅读说明后在产品窗口里亲自尝试。",
    tasks: ["阅读当前入口的操作提示", "尝试窗口中的可用控件", "返回目录继续探索相关能力"],
    boundary: "当前入口沿用 HTML 演示环境；界面完成不代表真实外部操作已经执行。",
    related: ["overview", "settings"],
  };
  return {...entry, tasks: [...entry.tasks], related: [...entry.related]};
}

/** 跨模块旅程只组织探索顺序，完成由用户检查，不替代服务回执。 */
export function getExperienceJourneys(modules) {
  const journeys = [
    {
      id: "semester-start", title: "开学连接", description: "从工作区开始，熟悉连接、课程与课表。",
      steps: [
        {moduleId: "overview", task: "看看工作区里有什么", hint: "从学习概览识别课程、资料和待办的入口。"},
        {moduleId: "settings", task: "走一遍首次使用引导", hint: "查看 Canvas、交大 AI 和语音连接；可返回或稍后配置。"},
        {moduleId: "materials", task: "打开一门课的讲义", hint: "先查看目录，再打开正文，确认自己能找到资料。"},
        {moduleId: "calendar", task: "把课表与个人计划放在一起", hint: "预演连接或导入，再尝试新增一项学习计划。"},
      ],
    },
    {
      id: "next-class", title: "准备下一次课", description: "看安排、查讲义，再用字幕与知识库复习。",
      steps: [
        {moduleId: "calendar", task: "先查看课程安排", hint: "切到周视图，找到要准备的学习时段。"},
        {moduleId: "materials", task: "在讲义里查一个关键词", hint: "输入自己的关键词，尝试下一处匹配。"},
        {moduleId: "media", task: "回听一个相关片段", hint: "点击字幕时间，观察视频是否跳到对应位置。"},
        {moduleId: "knowledge", task: "找一段补充解释", hint: "搜索课程概念，阅读相关段落与来源。"},
      ],
    },
    {
      id: "assignment-submit", title: "作业到提交", description: "先读要求、准备资料，再练习确认与提交。",
      steps: [
        {moduleId: "assignments", task: "读清作业要求", hint: "打开作业，确认要提交什么以及截止条件。"},
        {moduleId: "materials", task: "查找完成任务需要的资料", hint: "沿课程目录打开讲义，搜索题目相关概念。"},
        {moduleId: "resources", task: "检查准备好的文件", hint: "尝试原文件预览，检查文档、课件或表格内容。"},
        {moduleId: "cloud", task: "预演分享资料", hint: "选文件、设期限，查看演示链接与管理入口。"},
        {moduleId: "assignments", task: "走完一次提交预演", hint: "选择文件或链接场景，查看确认与模拟回执。"},
      ],
    },
    {
      id: "sources-to-artwork", title: "从资料到 AI 作品", description: "先找依据，再体验追问、作品预览与分享。",
      steps: [
        {moduleId: "materials", task: "打开问题相关的资料", hint: "选择课程讲义，读一段原文作为问题背景。"},
        {moduleId: "knowledge", task: "补充知识与来源", hint: "搜索相关概念，查看来源段落。"},
        {moduleId: "assistant", task: "提出问题并查看作品", hint: "输入自己的问题，体验仿真回复、追问和作品确认。"},
        {moduleId: "cloud", task: "了解作品的分享路径", hint: "用演示文件试一次分享和管理；这不会上传 AI 作品。"},
      ],
    },
    {
      id: "message-to-action", title: "消息到行动", description: "读一条通知，找到任务、安排时间并准备回复。",
      steps: [
        {moduleId: "messages", task: "读一条课程消息", hint: "筛选来源、打开正文，找出其中的行动要求。"},
        {moduleId: "assignments", task: "查看相应任务", hint: "浏览作业要求；模块间的数据不会自动关联，请自行核对。"},
        {moduleId: "calendar", task: "为处理任务留出时间", hint: "新增一项演示学习计划，回到日程检查。"},
        {moduleId: "assistant", task: "整理下一步或回复草稿", hint: "输入计划或回复问题，观察仿真结果；没有邮件被发送。"},
      ],
    },
  ];
  const available = Array.isArray(modules) ? new Set(modules.map(module => typeof module === "string" ? module : module.id)) : null;
  return journeys.map(journey => {
    const steps = journey.steps.filter(step => !available || available.has(step.moduleId));
    return {...journey, steps, moduleIds: [...new Set(steps.map(step => step.moduleId))]};
  }).filter(journey => journey.steps.length >= 3);
}
