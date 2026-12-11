import { getGalleryShuiyuanExcerpts } from "./communityPreview";
import { documentSearchSteps } from "./galleryResourceScenes";
import type { GalleryScene, GalleryStep } from "./productGalleryScenes";

const click = (
  label: string,
  selector: string,
  text?: string,
): GalleryStep => ({
  kind: "click",
  label,
  selector,
  ...(text ? { text, exact: true } : {}),
});
const observe = (
  label: string,
  selector: string,
  text?: string,
): GalleryStep => ({
  kind: "observe",
  label,
  selector,
  ...(text ? { text } : {}),
});
const input = (
  label: string,
  selector: string,
  value: string,
): GalleryStep => ({ kind: "input", label, selector, value });
const closedPreview = (): GalleryStep => ({
  kind: "observe",
  label: "确认预览已经关闭",
  selector: ".material-preview-dialog[role='dialog']",
  absent: true,
});
const card = ".ai-file-change[aria-label='文件修改提议：课程复习计划.docx']";
const openNavigation = (): GalleryStep => ({
  ...click("打开统一AI导航", "button[aria-label='打开对话导航']"),
  skipIfVisible: ".ai-sidebar",
});
const navigate = (text: string) =>
  click(
    "进入" + text,
    ".ai-sidebar .ui2-config-bars button,.ai-sidebar .ui2-all-tasks",
    text,
  );
const scene = (
  value: Omit<GalleryScene, "category" | "path" | "scenario">,
): GalleryScene => ({
  category: "系统功能",
  path: "tests/fixtures/product-page.html",
  scenario: "ready",
  ...value,
});

const localCommunity = getGalleryShuiyuanExcerpts();
const communityQuery = localCommunity?.query || "高数";
const communityTitle = localCommunity?.topics[0]?.title || "高数期末复习";
const communityReply =
  localCommunity?.reads[0]?.posts[1]?.text.split("\n")[0] || "独立完成";

export const aiCommunityReadingSteps: GalleryStep[] = [
  {
    ...click("展开AI网页菜单", ".ai-websites summary"),
    skipIfVisible:
      ".sidebar-websites button[aria-label='在AI侧栏打开水源社区']",
  },
  click("点击左侧网页栏水源入口", "button[aria-label='在AI侧栏打开水源社区']"),
  observe("水源贴入统一AI侧栏", "aside[aria-label='AI 辅助侧栏']", "社区阅读"),
  observe("顶部社区阅读已选中", "#ai-side-tab-community[aria-selected='true']"),
  input(
    "在侧栏输入高数关键词",
    "input[aria-label='搜索水源话题']",
    communityQuery,
  ),
  click("在侧栏提交只读搜索", ".shuiyuan-panel button", "搜索"),
  observe("呈现匹配主题", ".shuiyuan-title", communityTitle),
  click("打开搜索主题正文", ".shuiyuan-title"),
  click("读取下一批回复", ".shuiyuan-panel button", "读取更多回复"),
  observe("新增回复有可读结果", ".shuiyuan-panel", communityReply),
  click("原文切至统一浏览器页签", ".shuiyuan-source", "原始主题"),
  observe(
    "原文由同一侧栏浏览器承载",
    "#ai-side-tab-browser[aria-selected='true']",
  ),
  observe("核验原始主题地址", "input[aria-label='当前网页地址']", undefined),
  click("返回社区阅读顶部页签", "#ai-side-tab-community"),
  click("返回话题列表保留搜索", ".shuiyuan-panel button", "返回话题列表"),
  {
    kind: "observe",
    selector: "input[aria-label='搜索水源话题']",
    value: communityQuery,
    label: "回读保留的搜索关键词",
  },
  click("快速切到执行轨迹", "#ai-side-tab-activity"),
  click("重新切回社区阅读", "#ai-side-tab-community"),
  observe("切回仍显示搜索主题", ".shuiyuan-title", communityTitle),
  input(
    "输入没有匹配的话题",
    "input[aria-label='搜索水源话题']",
    "不存在的演示关键词",
  ),
  click("提交空结果搜索", ".shuiyuan-panel button", "搜索"),
  {
    kind: "observe",
    selector: ".shuiyuan-title",
    absent: true,
    label: "空结果清理旧列表",
  },
  input("清空话题搜索", "input[aria-label='搜索水源话题']", ""),
  click("恢复最新话题", ".shuiyuan-panel button", "最新话题"),
  observe("最新话题重新可操作", ".shuiyuan-title"),
  click("关闭统一辅助侧栏", "button[aria-label='关闭辅助侧栏']"),
  {
    kind: "observe",
    selector: "aside[aria-label='AI 辅助侧栏']",
    absent: true,
    label: "关闭后没有可见旧阅读器",
  },
];

/** 系统操作复用生产App与原演示播放器；所有修改均在当前HTML会话内存中。 */
export const systemGalleryScenes: GalleryScene[] = [
  scene({
    id: "system-ai-community-sidebar",
    name: "AI 网页栏与水源侧栏",
    view: "ai-chat",
    content: localCommunity ? "水源关于高数复习的建议" : "如何比较文本分类基线",
    description:
      "从左侧网页入口渐显贴入AI侧栏，完成搜索、主题、回复、原文与顶部切换",
    steps: aiCommunityReadingSteps,
  }),
  scene({
    id: "system-ai-artworks",
    name: "AI 对话到 Word 作品",
    view: "ai-chat",
    content: "如何比较文本分类基线",
    description:
      "输入真实资料关联问题，生成Word正文，完成预览、确认、打开和实际下载",
    steps: [
      observe("展示已有AI会话", ".ai-chat-thread", "如何比较文本分类基线"),
      input(
        "输入作品需求",
        "textarea[aria-label='输入问题']",
        "根据建模课程资料生成一份 Word 课程复习计划文档作品",
      ),
      click("发送仿真作品任务", "button[aria-label='发送消息']"),
      observe("作品完成后显示独立提议卡", card, "课程复习计划.docx"),
      click("阅读生成的Word文件", card + " button", "预览文件"),
      observe(
        "查看实际Word正文与仿真标记",
        "body",
        "AI 仿真作品 · 隔离演示工作区",
      ),
      ...documentSearchSteps("作品"),
      click("关闭预览保留待确认作品", "button[aria-label='关闭文件预览']"),
      closedPreview(),
      click("确认到隔离演示工作区", card + " button", "确认写入"),
      observe("确认状态已回读", card, "已写入"),
      click("打开已确认作品", card + " button", "打开文件"),
      observe("再次打开仍显示生成正文", "body", "三个阶段"),
      ...documentSearchSteps("作品"),
      click("关闭已确认作品", "button[aria-label='关闭文件预览']"),
      closedPreview(),
      click("导出实际Word文件字节", card + " button", "另存为"),
      observe(
        "下载操作显示明确反馈",
        "[role='dialog'][aria-label='文件操作反馈']",
        "已发起下载",
      ),
      click(
        "关闭下载反馈",
        "[role='dialog'][aria-label='文件操作反馈'] button",
        "关闭反馈",
      ),
      observe("卡片保留导出结果", card, "已另存为 课程复习计划.docx"),
    ],
  }),
  scene({
    id: "system-settings-general",
    name: "字号与邮件阅读策略",
    view: "settings",
    content: "通用",
    description: "搜索设置、修改字号与开关，观察选择状态、预览及保存反馈",
    steps: [
      observe(
        "展示通用偏好",
        "section[aria-labelledby='general-settings-title']",
        "对话字号",
      ),
      input("搜索字号设置", "input[aria-label='搜索设置']", "字号"),
      observe(
        "定位通用设置类别",
        "nav[aria-label='设置分类'] button[aria-current='page']",
        "通用",
      ),
      click("将对话字号调整为大", ".settings-preference-choices label", "大"),
      observe(
        "大字号选择已生效",
        ".settings-preference-choices label.is-selected",
        "大",
      ),
      observe("查看字号示例", "[aria-label='对话字号预览']", "课程资料"),
      input("清空设置搜索", "input[aria-label='搜索设置']", ""),
      click("开启代码行号", "input[role='switch'][aria-label='代码块行号']"),
      observe(
        "代码行号开关已回读",
        "input[role='switch'][aria-label='代码块行号']:checked",
      ),
      click(
        "切换邮件外部资源策略",
        "input[role='switch'][aria-label='阻止邮件外部资源']",
      ),
      observe(
        "邮件策略开关已回读",
        "input[role='switch'][aria-label='阻止邮件外部资源']:not(:checked)",
      ),
      observe("显示保存成功反馈", ".toast-viewport", "设置已保存"),
    ],
  }),
  scene({
    id: "system-settings-ai",
    name: "AI 与语音模型配置 · 黑白主题",
    view: "settings",
    content: "账户与连接",
    description: "配置AI与语音服务，保存并检查仿真结果，再平滑切换深浅主题",
    steps: [
      click(
        "打开账户与连接",
        "nav[aria-label='设置分类'] button",
        "账户与连接",
      ),
      observe("展示可配置的模型服务", ".configuration-grid", "AI 模型"),
      click(
        "打开AI模型配置窗口",
        ".configuration-card:has(.lucide-bot) .configuration-edit-button",
      ),
      observe("呈现AI模型配置", "#config-dialog-title", "AI 模型 配置"),
      click("选择自定义AI接口", "#custom-source-choice"),
      input(
        "输入演示AI服务地址",
        "#ai-config-source-panel input[inputmode='url']",
        "https://models.example.invalid/v1",
      ),
      input("选择Qwen模型", "#ai-config-source-panel select", "qwen"),
      input(
        "填写演示AI密钥",
        "input[aria-label='API Key']",
        "gallery-ai-demo-key",
      ),
      click("保存AI模型配置", ".config-dialog button", "保存配置"),
      observe("AI配置已保存并反馈", ".toast-viewport", "AI 模型 配置已保存"),
      click(
        "重新打开已保存AI配置",
        ".configuration-card:has(.lucide-bot) .configuration-edit-button",
      ),
      {
        kind: "observe",
        label: "回读保存的AI服务地址",
        selector: "#ai-config-source-panel input[inputmode='url']",
        value: "https://models.example.invalid/v1",
      },
      {
        kind: "observe",
        label: "回读保存的Qwen模型",
        selector: "#ai-config-source-panel select",
        value: "qwen",
      },
      click("运行仿真AI连接检查", ".config-dialog button", "测试连接"),
      observe(
        "显示仿真连接检查反馈",
        ".toast-viewport",
        "AI 连接测试成功：qwen",
      ),
      click(
        "关闭AI配置窗口",
        ".config-dialog button[aria-label='关闭配置窗口']",
      ),
      click(
        "打开语音模型配置窗口",
        ".configuration-card:has(.lucide-audio-lines) .configuration-edit-button",
      ),
      observe("呈现语音识别配置", ".speech-config-dialog", "语音识别配置"),
      click("选择自定义语音接口", "#speech-custom-choice"),
      input(
        "输入演示语音服务地址",
        "input[aria-label='语音识别接口地址']",
        "https://speech.example.invalid/v1/audio/transcriptions",
      ),
      input(
        "输入Qwen语音模型",
        "input[aria-label='语音识别模型']",
        "Qwen/Qwen3-ASR-1.7B",
      ),
      input(
        "填写演示语音密钥",
        "input[aria-label='语音识别 API Key']",
        "gallery-speech-demo-key",
      ),
      click("保存语音模型配置", ".speech-config-dialog button", "保存语音配置"),
      {
        kind: "observe",
        label: "回读已保存的语音模型",
        selector: "input[aria-label='语音识别模型']",
        value: "Qwen/Qwen3-ASR-1.7B",
      },
      observe(
        "保存后可运行仿真转写",
        ".speech-config-dialog button:not(:disabled)",
        "选择音频并转写",
      ),
      click(
        "打开仿真转写确认",
        ".speech-config-dialog button",
        "选择音频并转写",
      ),
      observe(
        "呈现转写确认窗口",
        "[role='dialog'][aria-label='确认选择音频并转写']",
        "确认选择音频",
      ),
      click(
        "确认演示转写",
        "[role='dialog'][aria-label='确认选择音频并转写'] button",
        "确认选择音频",
      ),
      {
        kind: "observe",
        label: "呈现明确标注的仿真识别结果",
        selector: "textarea[aria-label='语音识别结果，可选择复制']",
        value:
          "【仿真转写结果】先阅读本机课件节选，再整理课程问题与本周学习日程。此文字为演示样例，未选择或上传真实音频。",
      },
      click(
        "关闭语音配置窗口",
        ".speech-config-dialog button[aria-label='关闭配置窗口']",
      ),
      click("打开外观主题", "nav[aria-label='设置分类'] button", "外观"),
      observe(
        "显示主题预览",
        "section[aria-labelledby='appearance-title']",
        "浅色",
      ),
      click("切换深色主题", ".theme-option", "深色"),
      observe(
        "深色选项已经保存",
        "input[name='theme-mode'][value='dark']:checked",
      ),
      observe("生产App进入深色主题", "html[data-theme='dark']"),
      click("自然过渡回浅色主题", ".theme-option", "浅色"),
      observe(
        "浅色选项已经保存",
        "input[name='theme-mode'][value='light']:checked",
      ),
      observe("生产App恢复白色主题", "html[data-theme='light']"),
      click("返回模型配置", "nav[aria-label='设置分类'] button", "账户与连接"),
      click(
        "再次打开已配置AI模型",
        ".configuration-card:has(.lucide-bot) .configuration-edit-button",
      ),
      {
        kind: "observe",
        label: "主题切换后AI模型仍为Qwen",
        selector: "#ai-config-source-panel select",
        value: "qwen",
      },
      {
        kind: "observe",
        label: "主题切换后AI接口地址保留",
        selector: "#ai-config-source-panel input[inputmode='url']",
        value: "https://models.example.invalid/v1",
      },
      {
        kind: "observe",
        label: "已保存密钥不回显",
        selector: "input[aria-label='API Key']",
        value: "",
      },
    ],
  }),
  scene({
    id: "system-ai-workspace",
    name: "AI 菜单与工作区切换",
    view: "ai-chat",
    content: "如何比较文本分类基线",
    description: "切换助手、选择资料工作区，再通过任务搜索回到已有学习会话",
    steps: [
      openNavigation(),
      click("展开助手切换菜单", "button[aria-label^='当前 Agent：']"),
      observe(
        "呈现助手选项",
        "[role='listbox'][aria-label='切换 Agent']",
        "资料库助手",
      ),
      click("切换为资料库助手", "[role='option']", "资料库助手"),
      observe(
        "助手菜单反映当前选择",
        "button[aria-label='当前 Agent：资料库助手']",
        "资料库助手",
      ),
      navigate("工作区"),
      observe(
        "展示隔离工作区路径",
        ".ui2-config-page[aria-label='工作区']",
        "/演示工作区/本机资料节选",
      ),
      observe(
        "保留已选择的资料工作区",
        ".ui2-config-page[aria-label='工作区']",
        "/演示工作区/本机资料节选",
      ),
      click("返回对话", "button[aria-label='返回对话']"),
      openNavigation(),
      navigate("全部任务"),
      input("搜索现有学习会话", "input[aria-label='搜索全部任务']", "文本分类"),
      observe("任务搜索显示实际会话", ".ui2-task-list", "文本分类实验思路"),
      {
        kind: "click",
        label: "从搜索结果返回会话",
        selector: ".ui2-task-list button",
        text: "文本分类实验思路",
      },
      observe("返回会话内容保留", ".ai-chat-thread", "如何比较文本分类基线"),
    ],
  }),
  scene({
    id: "system-ai-mcp",
    name: "MCP 配置与资料测试",
    view: "ai-chat",
    content: "如何比较文本分类基线",
    description: "导入隔离MCP配置，准备仿真工具并用本机资料关键词获得可读结果",
    steps: [
      openNavigation(),
      navigate("MCP 服务"),
      observe("呈现已有MCP服务", ".extension-library", "DuckDuckGo"),
      click("打开MCP配置导入", ".extension-toolbar button", "添加 / 导入"),
      observe("呈现配置窗口", "[role='dialog']", "添加 MCP 服务"),
      click("展开标准JSON输入", ".mcp-manual-import summary"),
      input(
        "输入隔离演示服务配置",
        "textarea[aria-label='MCP JSON 配置']",
        '{"mcpServers":{"本机只读资料":{"command":"gallery-preview","transport":"stdio"}}}',
      ),
      click("保存到演示内存", "[role='dialog'] button", "导入配置"),
      observe(
        "新服务出现在列表且保留原服务",
        ".extension-rows",
        "本机只读资料",
      ),
      {
        kind: "click",
        label: "打开新服务配置",
        selector: ".extension-row-info",
        text: "本机只读资料",
      },
      observe("查看服务配置窗口", "[role='dialog']", "本机只读资料 服务配置"),
      click("准备仿真只读工具", "[role='dialog'] button", "重新连接"),
      observe("仿真工具描述清楚", "[role='dialog']", "仿真只读资料搜索"),
      input("输入实际课程关键词", "input[aria-label='MCP 测试搜索词']", "建模"),
      click("执行隔离资料测试", "[role='dialog'] button", "测试搜索"),
      observe(
        "测试呈现可读结果",
        "[aria-label='MCP 搜索结果']",
        "AI/MCP 仿真搜索结果",
      ),
      click("关闭MCP配置窗口", "button[aria-label='关闭配置窗口']"),
      {
        kind: "observe",
        label: "配置窗口关闭且列表保留",
        selector: ".extension-modal[role='dialog']",
        absent: true,
      },
    ],
  }),
];
