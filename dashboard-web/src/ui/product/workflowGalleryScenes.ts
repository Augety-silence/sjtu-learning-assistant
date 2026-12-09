import {
  type GalleryLocalResource,
  getGalleryLocalResources,
} from "./galleryLocalResources";
import type { GalleryScene, GalleryStep } from "./productGalleryScenes";

const page = "tests/fixtures/product-page.html";
const observe = (
  label: string,
  text?: string,
  selector?: string,
): GalleryStep => ({
  kind: "observe",
  label,
  ...(text ? { text } : {}),
  ...(selector ? { selector } : {}),
});
const click = (
  label: string,
  text?: string,
  selector?: string,
  scope?: string,
): GalleryStep => ({
  kind: "click",
  label,
  ...(text ? { text } : {}),
  ...(selector ? { selector } : {}),
  ...(scope ? { scope } : {}),
});
const openVideo: GalleryStep[] = [
  observe("打开课程录像列表", "第3周"),
  click("连续移动到课程录像并打开", undefined, ".video-recording-play-target"),
  {
    kind: "observe",
    label: "确认课程视频实际加载",
    selector: "video",
    readiness: "video-loaded",
  },
];
export function createWorkflowGalleryScenes(
  resources: GalleryLocalResource[] = getGalleryLocalResources()?.resources ||
    [],
): GalleryScene[] {
  const originalIndex = resources.findIndex((resource) =>
    Boolean(
      resource.text?.trim() ||
        resource.searchPages?.some((page) => page.text.trim()),
    ),
  );
  const original = resources[originalIndex];
  const knowledgeSteps: GalleryStep[] = [
    observe("打开生产知识库页面", undefined, "[aria-label='编译结果与知识点']"),
    click("打开课件自动同步配置", "自动同步"),
    observe("读取同步状态与原文范围", "同步进度", "[role='dialog']"),
    click("开启演示课件同步", "开启课件自动同步", undefined, "[role='dialog']"),
    observe("确认同步开关回读", "部分课件需要处理", "[role='dialog']"),
    click("暂停演示自动同步", "暂停自动同步", undefined, "[role='dialog']"),
    observe("确认暂停即时生效", "未开启", "[role='dialog']"),
    click("重新开启同步", "开启课件自动同步", undefined, "[role='dialog']"),
    observe("确认恢复同步状态", "部分课件需要处理", "[role='dialog']"),
  ];
  if (original)
    knowledgeSteps.push(
      observe("展示本机文件真实名称", original.name, ".course-sync-issues"),
      click(
        "保留这份本机原文",
        "保留本地正文",
        ".course-sync-issues li:nth-child(" + (originalIndex + 1) + ") button",
      ),
      observe(
        "检查本机原文整理反馈",
        "本机原文已在演示知识库保留",
        ".course-sync-issues li:nth-child(" + (originalIndex + 1) + ")",
      ),
    );
  knowledgeSteps.push(
    click(
      "关闭同步配置窗口",
      undefined,
      "[role='dialog'] button[aria-label='关闭配置窗口']",
    ),
    {
      kind: "observe",
      label: "确认配置浮层已关闭",
      selector: "[role='dialog']",
      absent: true,
    },
    click("刷新知识库回读整理结果", undefined, "button[aria-label='刷新结果']"),
  );
  if (original)
    knowledgeSteps.push(
      {
        kind: "input",
        label: "按本机资源名称搜索整理结果",
        selector: "input[placeholder='课程名、知识点或公式关键词']",
        value: original.name.replace(/\.[^.]+$/, ""),
      },
      click("提交本机原文搜索", undefined, "button[aria-label='搜索正文']"),
      observe("显示原文整理结果", "原文节选.md", ".v2-knowledge-file-scroll"),
      click("打开实际知识阅读器", "原文节选.md", ".v2-knowledge-file-row"),
      observe("核实原文来源与未调用模型的说明", "未调用模型"),
    );
  return [
    {
      id: "workflow-cloud-backup",
      name: "本地同步与备份进度",
      category: "完整产品",
      path: page,
      view: "backup",
      scenario: "ready",
      description: "启动、刷新并回读仿真归档结果；保留本机原文件。",
      steps: [
        observe("打开交大云盘", undefined, "[aria-label='交大云盘视图']"),
        click("切换到生产本地同步页", "本地同步", "[role='tab']"),
        observe("查看备份候选统计", "全部候选", ".backup-page"),
        click("提交内存仿真备份", "归档至云端", "button", ".backup-page"),
        observe("确认请求已接受", "归档请求已接受", ".backup-page"),
        click(
          "主动刷新备份进度",
          undefined,
          "button[aria-label='刷新归档状态']",
        ),
        observe("核对完成结果", "归档已完成", ".backup-page"),
        observe("回读上传与保留原文件的结果", "最近完成结果", ".backup-result"),
        click("返回文件列表", "我的文件", "[role='tab']"),
        observe(
          "确认列表重新可操作",
          undefined,
          "[aria-label='交大云盘视图'] [aria-selected='true']",
        ),
      ],
    },
    {
      id: "workflow-archive-restore",
      name: "云盘档案与恢复对照",
      category: "完整产品",
      path: page,
      view: "backup",
      scenario: "ready",
      description: "归档本机节选，建立恢复计划、取消、重新核对再完成对照。",
      steps: [
        observe("打开云盘统一入口", undefined, "[aria-label='交大云盘视图']"),
        click("进入生产云盘档案组件", "云盘档案", "[role='tab']"),
        observe("读取档案与任务", "云盘档案"),
        click("模拟归档已导出的本机资源", "选择文件归档"),
        observe("检查归档完成反馈", "文件归档完成"),
        click("打开第一份档案恢复窗口", "恢复", "tbody tr:first-child button"),
        observe("查看恢复计划入口", "先核对目标与文件指纹", "[role='dialog']"),
        click(
          "取消恢复并返回列表",
          undefined,
          "button[aria-label='关闭恢复对话框']",
        ),
        {
          kind: "observe",
          label: "确认恢复窗口关闭",
          selector: "[role='dialog']",
          absent: true,
        },
        click("重新打开恢复窗口", "恢复", "tbody tr:first-child button"),
        click("检查恢复原路径", "检查原路径", undefined, "[role='dialog']"),
        observe(
          "核对现有与归档文件",
          undefined,
          "[aria-label='本地与云端文件对照']",
        ),
        click("选择仅对照策略", "仅对照", "[role='dialog'] label"),
        click("执行内存对照", "执行对照", undefined, "[role='dialog']"),
        observe("确认恢复任务反馈", "恢复任务已完成"),
        {
          kind: "observe",
          label: "恢复完成后窗口关闭",
          selector: "[role='dialog']",
          absent: true,
        },
      ],
    },
    {
      id: "workflow-knowledge-sync",
      name: "本机资源编译与同步",
      category: "完整产品",
      path: page,
      view: "knowledge",
      scenario: "ready",
      description: original
        ? "同步开关、暂停重启和本机原文整理：" + original.name
        : "同步开关、暂停重启；没有正文时明确保留待验。",
      steps: knowledgeSteps,
    },
    {
      id: "workflow-media-cancel",
      name: "媒体整理取消与重试",
      category: "完整产品",
      path: page,
      view: "videos",
      scenario: "ready",
      description: "打开真实任务详情，取消、重试并阅读仿真字幕与讲义。",
      steps: [
        ...openVideo,
        click("打开录像更多操作", undefined, ".video-more button"),
        click("查看正在整理的任务", "查看处理详情", "[role='menuitem']"),
        observe(
          "查看运行状态",
          "课堂材料正在生成",
          ".transcript-detail-drawer",
        ),
        click("展开任务动作", "更多操作", ".transcript-drawer-actions summary"),
        click(
          "取消本次内存整理",
          "取消任务",
          undefined,
          ".transcript-detail-drawer",
        ),
        observe("确认取消反馈", "任务已取消"),
        click(
          "重新生成仿真材料",
          "重新生成课堂材料",
          undefined,
          ".transcript-detail-drawer",
        ),
        observe("等待材料回读", "课堂材料已就绪", ".transcript-detail-drawer"),
        observe("核实字幕的仿真标记", "仿真字幕", ".transcript-detail-drawer"),
        click(
          "关闭详情返回视频",
          undefined,
          ".transcript-detail-drawer button[aria-label='关闭字幕详情']",
        ),
        {
          kind: "observe",
          label: "旧详情不残留",
          selector: ".transcript-detail-drawer",
          absent: true,
        },
      ],
    },
    {
      id: "workflow-media-results",
      name: "字幕定位、讲义与PDF结果",
      category: "完整产品",
      path: page,
      view: "videos",
      scenario: "ready",
      description: "点击字幕定位，切换讲义与课件，打开PDF实际字节。",
      steps: [
        ...openVideo,
        click("切换字幕工具", "字幕", "[aria-label='学习工具'] [role='tab']"),
        observe("看到可点的仿真字幕", "仿真字幕", "[aria-label='字幕时间轴']"),
        click(
          "定位下一段字幕",
          undefined,
          ".video-transcript-segment:nth-child(2)",
        ),
        observe(
          "核实字幕定位高亮",
          undefined,
          ".video-transcript-segment[aria-current='true']",
        ),
        click("切换仿真讲义", "讲义", "[aria-label='学习工具'] [role='tab']"),
        observe("核对讲义输出", "仿真课程讲义"),
        click("切换课程课件", "课件", "[aria-label='学习工具'] [role='tab']"),
        observe("确认课件画面读取", undefined, "img[alt='录像课件第 1 页']"),
        click("打开仿真PDF作品", "打开课件 PDF"),
        observe("确认PDF作品窗口", undefined, "[role='dialog']"),
        {
          kind: "observe",
          label: "PDF字节实际绘制",
          selector: ".pdf-rendered-page canvas",
          readiness: "pdf-painted",
        },
      ],
    },
  ];
}
export const workflowGalleryScenes: GalleryScene[] =
  createWorkflowGalleryScenes();
