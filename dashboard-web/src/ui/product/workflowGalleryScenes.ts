import {
  type GalleryLocalResource,
  getGalleryLocalResources,
} from "./galleryLocalResources";
import {
  documentSearchSteps,
  resourceSearchKeyword,
} from "./galleryResourceScenes";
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
  const shareFile = resources[0]?.name || "第3讲课件.pdf";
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
      ...(() => {
        const query = resourceSearchKeyword(original);
        const text =
          original.text ||
          original.searchPages?.map((page) => page.text).join("\n") ||
          "";
        return query
          ? documentSearchSteps(
              query,
              "text",
              text.toLowerCase().split(query.toLowerCase()).length > 2,
            )
          : [];
      })(),
    );
  return [
    {
      id: "workflow-cloud-share",
      name: "交大云盘文件分享",
      category: "完整产品",
      path: page,
      view: "backup",
      scenario: "ready",
      description: resources.length
        ? "用本机文件元数据演示分享、提取码与复制；链接为仿真。"
        : "演示文件分享、提取码与复制；链接为仿真。",
      steps: [
        observe("打开交大云盘文件页", undefined, "[aria-label='交大云盘视图']"),
        click("切换我的文件", "我的文件", "[role='tab']"),
        observe("展示所选文件名称", shareFile, ".drive-table"),
        click(
          "选择要分享的课程文件",
          undefined,
          "input[aria-label=" + JSON.stringify("选择“" + shareFile + "”") + "]",
        ),
        click(
          "打开生产分享窗口",
          undefined,
          "button[aria-label='分享']",
          "[aria-label='批量操作']",
        ),
        observe("核实分享目标", shareFile, ".drive-share-target"),
        {
          kind: "input",
          label: "选择30天有效期",
          selector: "[role='dialog'] select",
          value: "30",
        },
        {
          kind: "input",
          label: "输入分享提取码",
          selector: "[role='dialog'] input[placeholder='可留空']",
          value: "SJTU2026",
        },
        click(
          "允许接收者保存文件",
          "保存到云盘",
          ".drive-share-permissions label",
        ),
        click("创建内存仿真分享", "创建分享", "button", "[role='dialog']"),
        observe("核对生成结果", "分享已创建并核验", "[role='dialog']"),
        observe("显示30天有效期", "有效期至", ".drive-share-body p"),
        {
          kind: "observe",
          label: "核实可复制的仿真链接",
          selector:
            ".drive-share-body input[readonly][value^='https://example.invalid/share/']",
        },
        click(
          "复制生成的链接与提取码",
          "复制链接",
          "button",
          "[role='dialog']",
        ),
        observe("显示复制成功反馈", "已复制", "[role='dialog']"),
        click("打开我的分享管理", "管理分享", "button", "[role='dialog']"),
        observe("回读同一课程文件的分享", shareFile, ".drive-share-row"),
        observe("明确分享为仿真", "仿真分享", ".drive-share-row"),
        click("完成分享返回文件页", "完成", "button", "[role='dialog']"),
        {
          kind: "observe",
          label: "分享窗口关闭无残留",
          selector: "[role='dialog']",
          absent: true,
        },
      ],
    },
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
      name: "媒体整理与新增学习材料",
      category: "完整产品",
      path: page,
      view: "videos",
      scenario: "ready",
      description: "打开任务详情，生成字幕与讲义并回读可用学习材料。",
      steps: [
        ...openVideo,
        click("打开录像更多操作", undefined, ".video-more button"),
        click("查看正在整理的任务", "查看处理详情", "[role='menuitem']"),
        observe(
          "查看运行状态",
          "课堂材料正在生成",
          ".transcript-detail-drawer",
        ),
        observe("等待材料回读", "课堂材料已就绪", ".transcript-detail-drawer"),
        click(
          "阅读原始字幕",
          "原始字幕",
          "[role='tab']",
          ".transcript-detail-drawer",
        ),
        observe("核实字幕的仿真标记", "课堂仿真", ".transcript-detail-drawer"),
        click(
          "阅读新增内容提纲",
          "当堂老师讲了什么",
          "[role='tab']",
          ".transcript-detail-drawer",
        ),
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
        observe("看到可点的仿真字幕", "课堂仿真", "[aria-label='字幕时间轴']"),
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
        observe("核对讲义输出", "从问题到模型"),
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
        click(
          "关闭PDF回到课堂动画",
          undefined,
          "button[aria-label='关闭文件预览']",
        ),
        {
          kind: "observe",
          label: "确认PDF窗口关闭",
          selector: "[role='dialog']",
          absent: true,
        },
        click("返回课堂字幕", "字幕", "[aria-label='学习工具'] [role='tab']"),
        observe("确认三章课堂字幕", "课堂仿真", "[aria-label='字幕时间轴']"),
        click(
          "回到动画首章",
          undefined,
          ".video-transcript-segment:first-child",
        ),
        {
          kind: "observe",
          label: "课堂动画正在播放",
          selector: "video",
          readiness: "video-playing",
        },
      ],
    },
  ];
}
export const workflowGalleryScenes: GalleryScene[] =
  createWorkflowGalleryScenes();
