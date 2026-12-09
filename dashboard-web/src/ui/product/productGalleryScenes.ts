import type { ViewName } from "@/lib/types";
import { getAcademicGalleryScenes } from "./academicGalleryScenes";
import { getGalleryLocalResources } from "./galleryLocalResources";
import { getLocalExcerpts, type LocalExcerpts } from "./localExcerptPreview";
import type { PreviewScenario } from "./PreviewBridge";
import { systemGalleryScenes } from "./systemGalleryScenes";
import { workflowGalleryScenes } from "./workflowGalleryScenes";
export type GalleryStep = {
  kind: "observe" | "click" | "input" | "explore" | "explore-input";
  label: string;
  selector?: string;
  text?: string;
  scope?: string;
  value?: string;
  exact?: boolean;
  absent?: boolean;
  readiness?: "video-loaded" | "video-playing" | "pdf-painted";
};
export type GalleryScene = {
  id: string;
  name: string;
  category: string;
  path: string;
  view?: ViewName;
  scenario?: PreviewScenario;
  description: string;
  content?: string;
  steps: GalleryStep[];
};
const existingGalleryScenes: GalleryScene[] = [
  {
    id: "product-overview",
    name: "学习概览",
    category: "完整产品",
    path: "tests/fixtures/product-page.html",
    view: "overview",
    scenario: "ready",
    content: "本周课程讨论安排",
    description: "点击消息卡片展开正文",
    steps: [
      {
        kind: "observe",
        text: "本周课程讨论安排",
        label: "打开实际生产页面",
      },
      {
        kind: "click",
        selector: "button[aria-label^='打开消息详情']",
        label: "打开课程消息",
      },
      {
        kind: "observe",
        text: "阅读材料",
        label: "阅读课程要求",
        selector: "[role='document'],[role='dialog']",
      },
    ],
  },
  {
    id: "product-calendar",
    name: "日程与个人安排",
    category: "完整产品",
    path: "tests/fixtures/product-page.html",
    view: "calendar",
    scenario: "ready",
    content: "整理文本分类实验报告",
    description: "月历、周视图和个人日程",
    steps: [
      {
        kind: "observe",
        label: "呈现个人日程",
        text: "整理文本分类实验报告",
      },
      {
        kind: "click",
        label: "切换到月视图",
        selector: "[aria-label='日历视图'] button",
        text: "月",
        exact: true,
      },
      {
        kind: "observe",
        label: "确认月视图已选择",
        selector: "[aria-label='日历视图'] button[aria-selected='true']",
        text: "月",
        exact: true,
      },
      {
        kind: "click",
        label: "切回周视图",
        selector: "[aria-label='日历视图'] button",
        text: "周",
        exact: true,
      },
      {
        kind: "observe",
        label: "确认周视图已选择",
        selector: "[aria-label='日历视图'] button[aria-selected='true']",
        text: "周",
        exact: true,
      },
    ],
  },
  {
    id: "product-messages",
    name: "消息与邮件阅读",
    category: "完整产品",
    path: "tests/fixtures/product-page.html",
    view: "messages",
    scenario: "ready",
    content: "本周课程讨论安排",
    description: "搜索并阅读邮件正文",
    steps: [
      {
        kind: "observe",
        text: "本周课程讨论安排",
        label: "打开实际生产页面",
      },
      {
        kind: "input",
        selector: "input[aria-label='搜索消息']",
        value: "课程",
        label: "输入课程关键词",
      },
      {
        kind: "click",
        selector: "[role='list'] button",
        label: "选择匹配消息",
      },
      {
        kind: "observe",
        text: "阅读材料",
        label: "查看正文与来源",
        selector: "[role='document'],[role='dialog']",
      },
    ],
  },
  {
    id: "product-assignments",
    name: "作业中心",
    category: "完整产品",
    path: "tests/fixtures/product-page.html",
    view: "assignments",
    scenario: "ready",
    content: "实验报告：文本分类基线",
    description: "任务筛选、截止时间与详情",
    steps: [
      {
        kind: "observe",
        label: "呈现实验报告",
        text: "实验报告：文本分类基线",
      },
      {
        kind: "click",
        label: "选择课程实验报告",
        text: "实验报告：文本分类基线",
      },
      {
        kind: "observe",
        label: "显示实验提交要求",
        text: "比较两种文本分类",
      },
    ],
  },
  {
    id: "product-materials",
    name: "课程资料与文件树",
    category: "完整产品",
    path: "tests/fixtures/product-page.html",
    view: "materials",
    scenario: "ready",
    content: "全部资料",
    description: "进入课程目录并预览PDF",
    steps: [
      {
        kind: "observe",
        label: "呈现课程资料树",
        text: "全部资料",
      },
      {
        kind: "click",
        label: "展开秋季学期",
        text: "2026 秋季学期",
      },
      {
        kind: "click",
        label: "进入文本分析课程",
        text: "文本分析与大模型",
      },
      {
        kind: "click",
        label: "进入课件目录",
        text: "课件",
      },
      {
        kind: "observe",
        label: "查看PDF文件",
        text: "文本表示与分类",
      },
      {
        kind: "click",
        label: "打开实际PDF阅读器",
        selector: ".v2-material-row button",
        text: "文本表示",
      },
      {
        kind: "observe",
        label: "确认PDF正文实际绘制",
        selector: ".pdf-rendered-page canvas",
        readiness: "pdf-painted",
      },
    ],
  },
  {
    id: "product-videos",
    name: "课程视频与字幕",
    category: "完整产品",
    path: "tests/fixtures/product-page.html",
    view: "videos",
    scenario: "ready",
    content: "第3周",
    description: "播放视频、字幕定位与课件",
    steps: [
      {
        kind: "observe",
        label: "呈现课程录像",
        text: "第3周",
      },
      {
        kind: "click",
        label: "打开第3讲课程",
        selector: ".video-recording-play-target",
        text: "第3周 · 周二 · 第1节",
      },
      {
        kind: "observe",
        label: "确认课程视频加载完成",
        selector: "video",
        readiness: "video-loaded",
      },
    ],
  },
  {
    id: "product-backup",
    name: "交大云盘",
    category: "完整产品",
    path: "tests/fixtures/product-page.html",
    view: "backup",
    scenario: "ready",
    content: "文本分类学习计划.md",
    description: "创建文件夹后立即出现在内存列表",
    steps: [
      {
        kind: "observe",
        text: "文本分类学习计划.md",
        label: "打开实际生产页面",
      },
      {
        kind: "click",
        text: "新建文件夹",
        label: "打开创建窗口",
      },
      {
        kind: "input",
        selector: "[role='dialog'] input",
        value: "本周复习",
        label: "输入文件夹名称",
      },
      {
        kind: "click",
        text: "创建",
        scope: "[role='dialog']",
        label: "创建演示文件夹",
      },
      {
        kind: "observe",
        text: "本周复习",
        label: "检查新文件夹",
      },
    ],
  },
  {
    id: "product-knowledge",
    name: "课程知识库",
    category: "完整产品",
    path: "tests/fixtures/product-page.html",
    view: "knowledge",
    scenario: "ready",
    content: "文本分析与大模型",
    description: "搜索知识条目与阅读来源",
    steps: [
      {
        kind: "observe",
        label: "呈现课程知识库",
        text: "文本分析与大模型",
      },
      {
        kind: "input",
        label: "搜索文本表示笔记",
        selector: "input[placeholder='课程名、知识点或公式关键词']",
        value: "文本表示",
      },
      {
        kind: "click",
        selector: "button[aria-label='搜索正文']",
        label: "提交实际知识检索",
      },
      {
        kind: "observe",
        label: "检查搜索结果",
        text: "文本表示",
      },
    ],
  },
  {
    id: "product-ai-chat",
    name: "AI 对话工作区",
    category: "完整产品",
    path: "tests/fixtures/product-page.html",
    view: "ai-chat",
    scenario: "ready",
    content: "如何比较文本分类基线",
    description: "输入、生成、停止、再次提问，观察仿真输出与来源",
    steps: [
      {
        kind: "observe",
        text: "如何比较文本分类基线",
        label: "打开实际生产页面",
      },
      {
        kind: "input",
        selector:
          "textarea[aria-label='输入问题'],input[aria-label='输入问题']",
        value: "水源关于高数复习的建议",
        label: "输入社区复习问题",
      },
      {
        kind: "click",
        selector: "button[aria-label='发送消息']",
        label: "发送并显示读取反馈",
      },
      {
        kind: "click",
        selector: "button[aria-label='停止本次任务']",
        label: "停止本次仿真生成",
      },
      {
        kind: "observe",
        selector:
          "button[aria-label='停止本次任务'],button[aria-label='正在停止本次任务']",
        absent: true,
        label: "确认停止完成且没有旧任务继续输出",
      },
      {
        kind: "input",
        selector:
          "textarea[aria-label='输入问题'],input[aria-label='输入问题']",
        value: "水源关于高数复习的建议",
        label: "停止后再次提问",
      },
      {
        kind: "click",
        selector: "button[aria-label='发送消息']",
        label: "重新生成带来源的仿真建议",
      },
      {
        kind: "observe",
        text: "其余 2 条",
        label: "查看完整仿真建议、主题链接和未读范围",
      },
    ],
  },
  {
    id: "product-settings",
    name: "设置与服务接入",
    category: "完整产品",
    path: "tests/fixtures/product-page.html",
    view: "settings",
    scenario: "ready",
    content: "AI 偏好",
    description: "设置分类、搜索与AI回复偏好",
    steps: [
      {
        kind: "observe",
        text: "AI 偏好",
        label: "打开实际生产页面",
      },
      {
        kind: "input",
        selector: "input[aria-label='搜索设置']",
        value: "AI",
        label: "搜索AI设置",
      },
      {
        kind: "observe",
        text: "AI",
        label: "查看匹配设置",
      },
    ],
  },
  {
    id: "product-campus-web",
    name: "校园平台与水源社区",
    category: "完整产品",
    path: "tests/fixtures/product-page.html",
    view: "campus-web",
    scenario: "ready",
    content: "交大邮箱",
    description: "社区搜索、主题详情、回复续读",
    steps: [
      {
        kind: "observe",
        text: "交大邮箱",
        label: "打开实际生产页面",
      },
      {
        kind: "click",
        text: "读取社区内容",
        label: "展开社区阅读",
      },
      {
        kind: "input",
        selector: "input[aria-label='搜索水源话题']",
        value: "高数",
        label: "输入高数关键词",
      },
      {
        kind: "click",
        text: "搜索",
        scope: ".shuiyuan-panel",
        label: "搜索合成社区内容",
      },
      {
        kind: "click",
        selector: ".shuiyuan-title",
        label: "打开高数复习主题",
      },
      {
        kind: "click",
        text: "读取更多回复",
        label: "读取其余回复",
      },
      {
        kind: "observe",
        text: "独立完成",
        label: "检查完整回复和来源",
      },
      {
        kind: "click",
        selector: ".shuiyuan-source",
        text: "原始主题",
        label: "打开原文来源的仿真窗口",
      },
      {
        kind: "observe",
        selector: ".preview-campus-document",
        text: "https://shuiyuan.sjtu.edu.cn/t/",
        label: "检查原文来源地址与仿真标记",
      },
      {
        kind: "click",
        selector: "[role='dialog'] button",
        text: "返回",
        exact: true,
        label: "关闭来源窗口继续阅读",
      },
      {
        kind: "observe",
        selector: ".preview-campus-document",
        absent: true,
        label: "来源窗口已关闭且不残留内容",
      },
      {
        kind: "click",
        text: "返回话题列表",
        label: "返回搜索结果并保留关键词",
      },
      {
        kind: "observe",
        selector: "input[aria-label='搜索水源话题']",
        value: "高数",
        label: "回读保留的搜索关键词",
      },
      {
        kind: "input",
        selector: "input[aria-label='搜索水源话题']",
        value: "不存在的演示关键词",
        label: "搜索没有匹配的话题",
      },
      {
        kind: "click",
        text: "搜索",
        scope: ".shuiyuan-panel",
        label: "提交空结果查询",
      },
      {
        kind: "observe",
        selector: ".shuiyuan-title",
        absent: true,
        label: "确认旧话题结果已经清除",
      },
      {
        kind: "input",
        selector: "input[aria-label='搜索水源话题']",
        value: "",
        label: "清空搜索并恢复最新话题",
      },
      {
        kind: "click",
        text: "最新话题",
        scope: ".shuiyuan-panel",
        label: "重新读取可操作的话题列表",
      },
      {
        kind: "observe",
        selector: ".shuiyuan-title",
        label: "重新呈现话题入口",
      },
    ],
  },
  {
    id: "product-empty",
    name: "消息 · 空结果",
    category: "反馈状态",
    path: "tests/fixtures/product-page.html",
    view: "messages",
    scenario: "empty",
    description: "空列表仍保留搜索与筛选",
    steps: [
      {
        kind: "observe",
        label: "显示空消息反馈",
        text: "消息",
      },
      {
        kind: "input",
        label: "输入新的消息关键词",
        selector: "input[aria-label='搜索消息']",
        value: "课程",
      },
      {
        kind: "observe",
        label: "保留可继续搜索的输入",
        selector: "input[aria-label='搜索消息']",
        value: "课程",
      },
    ],
  },
  {
    id: "product-error",
    name: "消息 · 读取失败",
    category: "反馈状态",
    path: "tests/fixtures/product-page.html",
    view: "messages",
    scenario: "error",
    description: "展示故障与可重试入口",
    steps: [
      {
        kind: "observe",
        label: "显示读取故障",
        text: "演示：数据暂时无法读取",
      },
      {
        kind: "click",
        label: "点击故障恢复入口",
        text: "重试",
      },
      {
        kind: "observe",
        label: "重试后保留真实故障信息",
        text: "演示：数据暂时无法读取",
      },
    ],
  },
  {
    id: "product-loading",
    name: "概览 · 加载与完成",
    category: "反馈状态",
    path: "tests/fixtures/product-page.html",
    view: "overview",
    scenario: "loading",
    description: "展示请求加载后呈现课程内容",
    steps: [
      {
        kind: "observe",
        label: "等待请求完成并呈现概览",
        text: "本周课程讨论安排",
      },
      {
        kind: "click",
        label: "从概览打开消息详情",
        selector: "button[aria-label^='打开消息详情']",
      },
      {
        kind: "observe",
        label: "检查课程消息正文",
        text: "本周课程讨论",
      },
    ],
  },
  {
    id: "fixture-bugfix-native-check",
    name: "原生修复综合夹具",
    category: "专项仿真",
    path: "bugfix-native-check.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现原生AI工作区",
      },
      {
        kind: "input",
        label: "填写AI问题",
        selector: "textarea[aria-label='输入问题']",
        value: "安排本周复习",
      },
      {
        kind: "observe",
        label: "回读草稿",
        selector: "textarea[aria-label='输入问题']",
        value: "安排本周复习",
      },
    ],
  },
  {
    id: "fixture-control-audit-check",
    name: "控件尺寸与键盘",
    category: "专项仿真",
    path: "control-audit-check.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现共享控件样本",
        text: "控件尺寸验收",
      },
      {
        kind: "input",
        label: "输入实际普通字段",
        selector: "input[aria-label='普通输入']",
        value: "本周复习",
      },
      {
        kind: "observe",
        label: "回读普通输入值",
        selector: "input[aria-label='普通输入']",
        value: "本周复习",
      },
    ],
  },
  {
    id: "fixture-form-audit-check",
    name: "表单输入与说明",
    category: "专项仿真",
    path: "form-audit-check.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现新建文件夹窗口",
        selector: "[role='dialog']",
      },
      {
        kind: "input",
        label: "填写新文件夹",
        selector: "[role='dialog'] input",
        value: "本周复习",
      },
      {
        kind: "click",
        label: "确认内存操作",
        text: "创建",
        scope: "[role='dialog']",
      },
      {
        kind: "observe",
        label: "返回文件操作页面",
        selector: "[role='dialog']",
        absent: true,
      },
    ],
  },
  {
    id: "fixture-knowledge-reader-audit",
    name: "知识目录与阅读浮层",
    category: "专项仿真",
    path: "knowledge-reader-audit.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现数据库知识目录",
        text: "数据库",
      },
      {
        kind: "input",
        label: "检索数据库笔记",
        selector: "input[placeholder='课程名、知识点或公式关键词']",
        value: "数据库",
      },
      {
        kind: "click",
        selector: "button[aria-label='搜索正文']",
        label: "提交实际知识检索",
      },
      {
        kind: "click",
        label: "打开第1讲知识条目",
        text: "第1讲：数据库资料.md",
      },
      {
        kind: "observe",
        label: "显示知识正文",
        text: "关系代数",
      },
    ],
  },
  {
    id: "fixture-knowledge-results-smoke",
    name: "知识结果和分页",
    category: "专项仿真",
    path: "knowledge-results-smoke.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现知识查询结果",
        text: "数据库",
      },
      {
        kind: "input",
        label: "检索知识正文",
        selector: "input[placeholder='课程名、知识点或公式关键词']",
        value: "关系",
      },
      {
        kind: "click",
        selector: "button[aria-label='搜索正文']",
        label: "提交实际知识检索",
      },
      {
        kind: "click",
        label: "打开第1讲资料",
        text: "第 1 讲.pptx.md",
      },
      {
        kind: "observe",
        label: "显示关系模型正文",
        text: "关系模型",
      },
    ],
  },
  {
    id: "fixture-preview-native-check",
    name: "原生页面兼容预览",
    category: "专项仿真",
    path: "preview-native-check.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现原生AI技能配置",
        text: "内置技能",
      },
      {
        kind: "click",
        label: "切换外部技能",
        text: "外部技能",
      },
      {
        kind: "observe",
        label: "确认外部技能页签已选中",
        selector:
          "[role='tab'][aria-selected='true'],button[aria-pressed='true']",
        text: "外部技能",
        exact: true,
      },
    ],
  },
  {
    id: "fixture-refinement-check",
    name: "工作区与浮层细化",
    category: "专项仿真",
    path: "refinement-check.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现消息工作区",
      },
      {
        kind: "click",
        label: "切换深色主题",
        text: "深色验收",
      },
      {
        kind: "observe",
        label: "确认深色主题实际生效",
        selector: "html[data-theme='dark']",
      },
    ],
  },
  {
    id: "fixture-scroll-motion-check",
    name: "滚动与页面切换",
    category: "专项仿真",
    path: "scroll-motion-check.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现界面风格",
      },
      {
        kind: "click",
        label: "切换加载与任务状态",
        text: "加载与状态",
      },
      {
        kind: "observe",
        label: "呈现加载与会话反馈",
        text: "测试会话",
      },
      {
        kind: "click",
        label: "切换日历与图标",
        text: "日历与图标",
      },
      {
        kind: "observe",
        label: "呈现周日历",
        selector: "section[aria-label='周视图']",
        text: "GMT+8",
      },
    ],
  },
  {
    id: "fixture-slide-search-check",
    name: "课件定位与检索",
    category: "专项仿真",
    path: "slide-search-check.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现课程视频与课件",
      },
      {
        kind: "click",
        label: "打开文档预览",
        text: "文档预览验收",
      },
      {
        kind: "observe",
        label: "显示优化方法正文",
        text: "优化第一段",
      },
      {
        kind: "input",
        label: "搜索文档正文",
        selector: "input[aria-label='搜索文档']",
        value: "优化",
      },
      {
        kind: "observe",
        label: "回读文档搜索关键词",
        selector: "input[aria-label='搜索文档']",
        value: "优化",
      },
    ],
  },
  {
    id: "fixture-transcript-reader-audit",
    name: "字幕阅读与搜索",
    category: "专项仿真",
    path: "transcript-reader-audit.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现字幕页签",
        text: "字幕与页签隔离验收",
      },
      {
        kind: "click",
        label: "打开合成字幕",
        text: "打开合成字幕",
      },
      {
        kind: "observe",
        label: "显示字幕学习正文",
        text: "机会成本",
      },
    ],
  },
  {
    id: "fixture-v2-matrix",
    name: "宽窗口视口",
    category: "专项仿真",
    path: "v2-matrix.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现1440宽窗口概览",
        text: "本周课程讨论安排",
      },
      {
        kind: "click",
        label: "打开嵌套实际应用中的消息",
        selector: "button[aria-label^='打开消息详情']",
      },
      {
        kind: "observe",
        label: "检查消息正文",
        text: "阅读材料",
        selector: "[role='document'],[role='dialog']",
      },
    ],
  },
  {
    id: "fixture-v2-visual-audit",
    name: "完整页面视觉夹具",
    category: "专项仿真",
    path: "v2-visual-audit.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现完整学习概览",
        text: "本周课程讨论安排",
      },
      {
        kind: "click",
        label: "打开课程消息",
        selector: "button[aria-label^='打开消息详情']",
      },
      {
        kind: "observe",
        label: "检查消息正文",
        text: "阅读材料",
        selector: "[role='document'],[role='dialog']",
      },
    ],
  },
  {
    id: "fixture-ai-execution",
    name: "AI工具执行与轨迹",
    category: "专项仿真",
    path: "tests/fixtures/ai-execution.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现AI课程成绩输出",
        text: "课堂参与 15%",
      },
      {
        kind: "click",
        label: "展开实际工具调用",
        selector: "button[aria-expanded='false']",
      },
      {
        kind: "observe",
        label: "确认执行详情已展开",
        selector: "button[aria-expanded='true']",
      },
    ],
  },
  {
    id: "fixture-aime-execution",
    name: "综合助手执行反馈",
    category: "专项仿真",
    path: "tests/fixtures/aime-execution.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现课程资料执行记录",
        text: "课程资料核对",
      },
      {
        kind: "click",
        label: "切换浅色主题",
        text: "浅色",
        exact: true,
      },
      {
        kind: "observe",
        label: "确认浅色主题实际生效",
        selector: "html[data-theme='light']",
      },
      {
        kind: "click",
        label: "切换Aime主题",
        text: "Aime 风格",
        exact: true,
      },
      {
        kind: "observe",
        label: "确认Aime主题实际生效",
        selector: "html[data-theme='light'][data-theme-mode='aime']",
      },
    ],
  },
  {
    id: "fixture-chat-steering",
    name: "AI中断与追加问题",
    category: "专项仿真",
    path: "tests/fixtures/chat-steering.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现AI对话",
      },
      {
        kind: "input",
        label: "填写续接问题",
        selector: "textarea[aria-label='输入问题']",
        value: "水源关于高数复习的建议",
      },
      {
        kind: "click",
        label: "发送续接问题",
        selector: "button[aria-label='发送消息']",
      },
      {
        kind: "observe",
        label: "呈现带来源的演示建议",
        text: "按知识点整理错题",
      },
    ],
  },
  {
    id: "fixture-content-search",
    name: "文档与字幕内容搜索",
    category: "专项仿真",
    path: "tests/fixtures/content-search.html",
    description:
      "正文内查找：输入关键词、核验36处匹配并定位下一处；本流程不作PDF跨页验收。",
    steps: [
      {
        kind: "observe",
        label: "呈现文档与字幕搜索",
        text: "第一段课程导入",
      },
      {
        kind: "click",
        label: "打开实际文档浮层",
        selector: "#open-document",
      },
      {
        kind: "observe",
        label: "显示Markdown正文",
        text: "对偶理论",
      },
      {
        kind: "input",
        label: "输入文档搜索关键词",
        selector: "input[aria-label='搜索文档']",
        value: "优化",
      },
      {
        kind: "observe",
        label: "回读文档搜索关键词",
        selector: "input[aria-label='搜索文档']",
        value: "优化",
      },
      {
        kind: "observe",
        label: "观察正文搜索的36处匹配",
        selector: "[role='dialog'] .content-search-count",
        text: "1 / 36",
        exact: true,
      },
      {
        kind: "click",
        label: "跳到下一个文档匹配",
        selector: "[role='dialog'] button[aria-label='下一个匹配']",
      },
      {
        kind: "observe",
        label: "确认匹配序号变为第二处",
        selector: "[role='dialog'] .content-search-count",
        text: "2 / 36",
        exact: true,
      },
      {
        kind: "observe",
        label: "确认第二处正文实际高亮",
        selector: "[role='dialog'] mark[data-search-current='true']",
        text: "优化",
        exact: true,
      },
    ],
  },
  {
    id: "fixture-current-term-md",
    name: "本学期资料同步",
    category: "专项仿真",
    path: "tests/fixtures/current-term-md.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现本学期同步结果",
        text: "同步",
      },
      {
        kind: "click",
        label: "展开同步明细",
        selector: "button",
        text: "同步进度",
        exact: true,
      },
      {
        kind: "observe",
        label: "查看本学期补齐范围",
        selector: "#markdown-sync-progress",
        text: "本学期",
      },
    ],
  },
  {
    id: "fixture-financial-excel",
    name: "金融表格阅读",
    category: "专项仿真",
    path: "tests/fixtures/financial-excel.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现金融模型单元格",
        text: "金融模型",
      },
      {
        kind: "click",
        label: "选择合计公式单元格",
        selector: "#learning [aria-label^='B4']",
      },
      {
        kind: "observe",
        label: "显示SUM公式",
        text: "SUM",
      },
    ],
  },
  {
    id: "fixture-markdown-progress",
    name: "Markdown同步进度",
    category: "专项仿真",
    path: "tests/fixtures/markdown-progress.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现实际同步进度",
        selector: "button",
        text: "同步进度",
        exact: true,
      },
      {
        kind: "click",
        label: "展开同步进度",
        selector: "button",
        text: "同步进度",
        exact: true,
      },
      {
        kind: "observe",
        label: "查看异常统计",
        selector: "#markdown-sync-progress",
        text: "异常",
      },
      {
        kind: "click",
        label: "展开同步异常明细",
        selector: "#markdown-sync-progress summary",
        text: "查看异常",
      },
      {
        kind: "observe",
        label: "呈现具体异常文件",
        selector: "#markdown-sync-progress li",
        text: "第三章课件.pdf",
      },
    ],
  },
  {
    id: "fixture-mcp-config",
    name: "MCP服务与权限",
    category: "专项仿真",
    path: "tests/fixtures/mcp-config.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现AI与MCP工作区",
      },
      {
        kind: "click",
        label: "打开MCP服务工作区",
        text: "MCP 服务",
        exact: true,
      },
      {
        kind: "observe",
        label: "查看MCP服务工作区",
        selector: "section[aria-label='MCP 服务']",
        text: "课程知识库",
      },
      {
        kind: "click",
        label: "打开只读知识库配置",
        selector: "button[aria-label='课程知识库服务配置']",
      },
      {
        kind: "observe",
        label: "确认只读工具与stdio配置",
        selector: "[role='dialog'] textarea",
        value: undefined,
      },
      {
        kind: "observe",
        label: "确认知识库只读工具",
        selector: "[role='dialog'] code",
        text: "search_compiled_knowledge",
      },
    ],
  },
  {
    id: "fixture-message-center",
    name: "消息中心与正文",
    category: "专项仿真",
    path: "tests/fixtures/message-center.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈現合成消息中心",
        text: "本周课程讨论安排",
      },
      {
        kind: "click",
        label: "从侧栏打开消息",
        text: "消息",
      },
      {
        kind: "observe",
        label: "呈现邮件正文",
        text: "阅读材料",
        selector: "[role='document'],[role='dialog']",
      },
    ],
  },
  {
    id: "fixture-office-output",
    name: "AI文件输出与差异确认",
    category: "专项仿真",
    path: "tests/fixtures/office-output.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现自编学习笔记修改卡",
        text: "AI 文件输出",
      },
      {
        kind: "click",
        label: "展开学习笔记差异",
        text: "查看差异",
        exact: true,
      },
      {
        kind: "observe",
        label: "呈现实际学习笔记差异",
        selector: "pre",
        text: "词袋",
      },
    ],
  },
  {
    id: "fixture-subtitle-player",
    name: "字幕与播放器",
    category: "专项仿真",
    path: "tests/fixtures/subtitle-player.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "确认本项目测试录像加载",
        selector: "video",
        readiness: "video-loaded",
      },
      {
        kind: "click",
        label: "开始播放录像",
        text: "播放",
      },
      {
        kind: "observe",
        label: "确认实际视频开始播放",
        selector: "output[aria-label='播放状态']",
        text: "播放中",
      },
      {
        kind: "observe",
        label: "确认视频时间真实推进",
        selector: "video",
        readiness: "video-playing",
      },
    ],
  },
  {
    id: "fixture-ui-hardening",
    name: "界面边界与快捷操作",
    category: "专项仿真",
    path: "tests/fixtures/ui-hardening.html",
    description: "复用仓库既有夹具及实际内容，点击控件观察窗口、状态与输出。",
    steps: [
      {
        kind: "observe",
        label: "呈现邮件和页面切换控件",
        text: "短邮件",
      },
      {
        kind: "click",
        label: "打开短邮件",
        text: "短邮件",
      },
      {
        kind: "observe",
        label: "呈现消息阅读窗口",
        selector: "[role='dialog']",
      },
      {
        kind: "click",
        label: "关闭消息窗口",
        selector: "[role='dialog'] button[aria-label*='关闭']",
      },
      {
        kind: "click",
        label: "切换页面",
        text: "切换页面",
      },
      {
        kind: "observe",
        label: "保留页面切换控件",
        text: "长邮件",
      },
      {
        kind: "click",
        label: "触发普通通知",
        text: "普通通知",
        exact: true,
      },
      {
        kind: "observe",
        label: "看到普通通知",
        selector: ".toast",
        text: "演示资料已刷新",
      },
      {
        kind: "observe",
        label: "普通通知自然关闭",
        selector: ".toast",
        absent: true,
      },
      {
        kind: "click",
        label: "触发故障通知",
        text: "故障通知",
        exact: true,
      },
      {
        kind: "observe",
        label: "看到故障通知",
        selector: ".toast",
        text: "演示连接暂时失败",
      },
      {
        kind: "observe",
        label: "故障通知自然关闭",
        selector: ".toast",
        absent: true,
      },
    ],
  },
];

/** 本机节选只增加只读观察，不把缓存正文缺失说成原文可用。 */
export function withLocalGallerySteps(
  scenes: GalleryScene[],
  excerpts: LocalExcerpts | null,
): GalleryScene[] {
  if (!excerpts) return scenes;
  return scenes.map((scene) => {
    const local: GalleryStep[] = [];
    if (scene.id === "product-messages" && excerpts.announcements[0]) {
      const title = excerpts.announcements[0].title;
      local.push(
        {
          kind: "input",
          selector: "input[aria-label='搜索消息']",
          value: title,
          label: "检索本机缓存中的课程公告",
        },
        {
          kind: "click",
          selector: "[role='list'] button",
          text: title,
          label: "打开本机公告节选",
        },
        {
          kind: "observe",
          text: "此次未导出公告正文",
          label: "核实节选范围与正文缺失说明",
        },
      );
      return { ...scene, steps: [...scene.steps, ...local] };
    }
    if (scene.id === "product-assignments" && excerpts.assignments[0]) {
      local.push(
        {
          kind: "click",
          text: excerpts.assignments[0].name,
          label: "查看本机缓存的真实作业名称",
        },
        {
          kind: "observe",
          text: "本机缓存节选",
          label: "检查截止时间与只读范围",
        },
      );
    }
    if (scene.id === "product-materials" && excerpts.files[0]) {
      local.push(
        {
          kind: "click",
          text: "本机课程资料节选",
          label: "展开本机真实资料目录",
        },
        {
          kind: "click",
          text: excerpts.files[0].course,
          label: "打开真实课程的资料节选",
        },
        {
          kind: "observe",
          text: excerpts.files[0].name,
          label: "查看真实文件名称与缓存状态",
        },
        {
          kind: "click",
          selector: "[aria-label='资料路径'] .v2-file-breadcrumb button",
          text: "全部资料",
          exact: true,
          label: "从资料路径返回全部资料",
        },
      );
    }
    return local.length
      ? { ...scene, steps: [scene.steps[0], ...local, ...scene.steps.slice(1)] }
      : scene;
  });
}
const legacyScenes = withLocalGallerySteps(
  existingGalleryScenes,
  getLocalExcerpts(),
);

const calendarClosure: GalleryStep[] = [
  { kind: "click", text: "添加日程", label: "打开创建日程表单" },
  {
    kind: "input",
    selector: ".v2-event-form label:first-child input",
    value: "本机课件阅读与问题清单",
    label: "输入日程标题",
  },
  {
    kind: "input",
    selector: ".v2-event-form input[aria-label='地点']",
    value: "图书馆二楼",
    label: "设置学习地点",
  },
  {
    kind: "input",
    selector: ".v2-event-form textarea",
    value: "阅读本机课件，整理三条问题",
    label: "填写学习备注",
  },
  {
    kind: "click",
    selector: ".v2-event-form button[type='submit']",
    label: "保存到演示个人日程",
  },
  {
    kind: "observe",
    selector: "[role='dialog']",
    text: "本机课件阅读与问题清单",
    label: "检查已保存详情",
  },
  {
    kind: "click",
    text: "编辑",
    scope: "[role='dialog']",
    exact: true,
    label: "编辑刚创建的日程",
  },
  {
    kind: "input",
    selector: ".v2-event-form label:first-child input",
    value: "本机课件阅读与问题清单 · 已调整",
    label: "调整日程标题",
  },
  {
    kind: "click",
    selector: ".v2-event-form button[type='submit']",
    label: "保存调整并回读",
  },
  {
    kind: "observe",
    text: "本机课件阅读与问题清单 · 已调整",
    selector: "[role='dialog']",
    label: "核验修改结果",
  },
  {
    kind: "click",
    text: "删除",
    scope: "[role='dialog']",
    exact: true,
    label: "显示删除确认",
  },
  { kind: "click", text: "取消删除", exact: true, label: "取消删除恢复详情" },
  {
    kind: "observe",
    text: "本机课件阅读与问题清单 · 已调整",
    selector: "[role='dialog']",
    label: "确认取消未删除",
  },
  {
    kind: "click",
    text: "删除",
    scope: "[role='dialog']",
    exact: true,
    label: "再次请求删除",
  },
  {
    kind: "click",
    selector: "[role='dialog'] button",
    text: "确认删除日程",
    exact: true,
    label: "确认删除日程",
  },
  {
    kind: "observe",
    selector: "[role='dialog']",
    absent: true,
    label: "确认删除窗口已关闭",
  },
  {
    kind: "observe",
    selector: "button",
    text: "本机课件阅读与问题清单 · 已调整",
    absent: true,
    label: "确认日程从日历移除",
  },
];
const assignmentClosure: GalleryStep[] = [
  {
    kind: "input",
    selector: "textarea[aria-label='文本内容']",
    value: "比较词袋与TF-IDF基线，固定训练划分，记录宏平均F1和误分类来源。",
    label: "填写实验报告内容",
  },
  {
    kind: "click",
    text: "准备提交文本",
    exact: true,
    label: "打开作业提交确认",
  },
  {
    kind: "click",
    scope: "[role='alertdialog']",
    text: "取消",
    exact: true,
    label: "取消提交保留草稿",
  },
  {
    kind: "observe",
    selector: "textarea[aria-label='文本内容']",
    value: "比较词袋与TF-IDF基线，固定训练划分，记录宏平均F1和误分类来源。",
    label: "核验取消后草稿仍在",
  },
  { kind: "click", text: "准备提交文本", exact: true, label: "再次准备提交" },
  {
    kind: "click",
    scope: "[role='alertdialog']",
    text: "确认提交",
    exact: true,
    label: "确认仿真提交",
  },
  {
    kind: "observe",
    text: "演示提交已验证（隔离状态）",
    label: "核验回执与提交记录",
  },
];
const resources = getGalleryLocalResources();
const resourceScenes: GalleryScene[] = (resources?.resources || []).map(
  (file) => ({
    id: `resource-${file.id}`,
    name: `本机原文件 · ${file.name}`,
    category: "本机真实资源",
    path: "tests/fixtures/product-page.html",
    view: "materials",
    scenario: "ready",
    content: file.name,
    description: `来自${file.course}，实际${file.bytes.toLocaleString()}字节；可预览与下载原文件。`,
    steps: [
      { kind: "observe", text: "本机原始学习资料", label: "打开实际资源目录" },
      {
        kind: "click",
        text: "本机原始学习资料",
        exact: true,
        label: "进入本机已读取文件列表",
      },
      {
        kind: "click",
        selector: ".v2-material-row button",
        text: file.name,
        label: "打开本机原文件预览",
      },
      ...(file.kind === "pdf"
        ? [
            {
              kind: "observe" as const,
              selector: ".pdf-rendered-page canvas",
              readiness: "pdf-painted" as const,
              label: "核验7页原PDF实际绘制",
            },
          ]
        : [
            {
              kind: "observe" as const,
              text:
                file.kind === "spreadsheet"
                  ? "科目"
                  : file.kind === "image"
                    ? file.name
                    : file.kind === "office"
                      ? file.name.endsWith(".pptx")
                        ? "宏观经济学"
                        : "建模与优化"
                      : "数据库",
              label: "核验实际文件内容",
            },
          ]),
      {
        kind: "click",
        selector: "button[aria-label='关闭文件预览']",
        label: "关闭原文件预览",
      },
      {
        kind: "observe",
        selector: "[aria-label='关闭文件预览']",
        absent: true,
        label: "确认预览关闭",
      },
    ],
  }),
);
const mailSteps: GalleryStep[] = [
  { kind: "observe", text: "本周课程讨论安排", label: "打开消息页" },
  { kind: "click", text: "写邮件", exact: true, label: "创建演示邮件草稿" },
  {
    kind: "input",
    selector: ".mail-compose-dialog label input",
    value: "student@example.invalid",
    label: "填写演示收件人",
  },
  {
    kind: "input",
    selector: ".mail-compose-dialog input[maxlength='200']",
    value: "本机课件阅读问题清单",
    label: "填写邮件主题",
  },
  {
    kind: "input",
    selector: ".mail-compose-dialog textarea",
    value:
      "已阅读本机学习文件，请讨论原问题与对偶问题的关系。此邮件只用于演示。",
    label: "填写邮件正文",
  },
  { kind: "click", text: "确认邮件", exact: true, label: "查看发送前确认" },
  {
    kind: "observe",
    text: "本机课件阅读问题清单",
    selector: ".mail-compose-review",
    label: "检查收件人与正文",
  },
  { kind: "click", text: "返回修改", exact: true, label: "返回草稿继续编辑" },
  { kind: "click", text: "确认邮件", exact: true, label: "再次确认草稿" },
  { kind: "click", text: "确认发送", exact: true, label: "执行隔离仿真发送" },
  {
    kind: "observe",
    text: "未发送真实邮件",
    selector: ".mail-compose-result",
    label: "核验清楚的仿真回执",
  },
  {
    kind: "click",
    selector: ".mail-compose-dialog button[aria-label='关闭写邮件']",
    label: "关闭邮件结果",
  },
];
export const galleryScenes: GalleryScene[] = [
  ...legacyScenes.map((scene) =>
    scene.id === "product-calendar"
      ? {
          ...scene,
          description: "创建、编辑、取消与删除完整日程",
          steps: [...scene.steps, ...calendarClosure],
        }
      : scene.id === "product-assignments"
        ? {
            ...scene,
            description: "填写报告、取消确认、仿真提交并回读结果",
            steps: [...scene.steps, ...assignmentClosure],
          }
        : scene,
  ),
  {
    id: "system-mail-send",
    name: "邮件草稿与仿真发送",
    category: "完整功能闭环",
    path: "tests/fixtures/product-page.html",
    view: "messages",
    description: "草稿、确认、返回修改与明确仿真回执",
    steps: mailSteps,
  },
  ...resourceScenes,
  ...systemGalleryScenes,
  ...workflowGalleryScenes,
  ...getAcademicGalleryScenes(),
];

const assignmentExtra: GalleryScene[] = [
  {
    id: "system-assignment-url",
    name: "作业 · 网址提交",
    category: "完整功能闭环",
    path: "tests/fixtures/product-page.html",
    view: "assignments",
    description: "有效网址、提交确认和隔离回执",
    steps: [
      {
        kind: "click",
        text: "实验报告：文本分类基线",
        label: "进入可演示提交的作业",
      },
      {
        kind: "input",
        selector: "input[aria-label='作业网址']",
        value: "https://example.invalid/course-report",
        label: "填写报告网址",
      },
      {
        kind: "click",
        text: "准备提交网址",
        exact: true,
        label: "查看网址提交确认",
      },
      {
        kind: "click",
        scope: "[role='alertdialog']",
        text: "确认提交",
        exact: true,
        label: "确认网址仿真提交",
      },
      {
        kind: "observe",
        text: "演示提交已验证（隔离状态）",
        label: "核验网址提交回执",
      },
    ],
  },
];
if (resources?.resources.length)
  assignmentExtra.push({
    id: "system-assignment-file",
    name: "作业 · 本机文件提交",
    category: "完整功能闭环",
    path: "tests/fixtures/product-page.html",
    view: "assignments",
    description: "选择真实文件、取消、重新选择与隔离提交",
    steps: [
      {
        kind: "click",
        text: "实验报告：文本分类基线",
        label: "进入可提交作业",
      },
      {
        kind: "click",
        text: "选择本地文件",
        exact: true,
        label: "打开实际资源选择窗口",
      },
      {
        kind: "click",
        text: "取消选择文件",
        exact: true,
        label: "取消本机文件选择",
      },
      {
        kind: "click",
        text: "选择本地文件",
        exact: true,
        label: "重新选择本机文件",
      },
      {
        kind: "click",
        scope: "[role='dialog']",
        text: resources.resources[0].name,
        label: "选中真实PDF附件",
      },
      {
        kind: "observe",
        text: resources.resources[0].name,
        label: "核验已选择文件名与大小",
      },
      {
        kind: "click",
        text: "准备提交本地文件",
        exact: true,
        label: "显示本机文件提交确认",
      },
      {
        kind: "click",
        scope: "[role='alertdialog']",
        text: "确认提交",
        exact: true,
        label: "确认隔离仿真提交",
      },
      {
        kind: "observe",
        text: "演示提交已验证（隔离状态）",
        label: "核验实际文件名与提交回执",
      },
    ],
  });
galleryScenes.push(...assignmentExtra);
