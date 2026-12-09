import { getLocalExcerpts } from "./localExcerptPreview";
import type { GalleryScene } from "./productGalleryScenes";

export const academicGalleryScenes: GalleryScene[] = [
  {
    id: "product-calendar-connect",
    name: "连接本地日程与课程增量",
    category: "教学工具闭环",
    path: "tests/fixtures/product-page.html",
    view: "calendar",
    scenario: "ready",
    content: "未连接",
    description:
      "点击连接后一次展示本机课程名称；课程时段明确为演示编排，不写入系统日历",
    steps: [
      {
        kind: "observe",
        selector: "button[aria-label='配置 Mac 日历连接']",
        text: "未连接",
        label: "连接前查看空的本地日程入口",
      },
      {
        kind: "click",
        selector: "button[aria-label='配置 Mac 日历连接']",
        label: "展开本地日程连接",
      },
      {
        kind: "click",
        text: "连接 Mac 日历",
        exact: true,
        label: "连接并读取演示课程安排",
      },
      {
        kind: "observe",
        selector: "button[aria-label='配置 Mac 日历连接']",
        text: "双向连接",
        label: "连接状态明确成功",
      },
      {
        kind: "observe",
        selector: "[aria-label='演示连接结果']",
        text: `新增 ${new Set(getLocalExcerpts()?.courses.map((course) => course.name) || ["文本分析与大模型"]).size} 门课程安排`,
        label: "查看一次新增的课程数量与时间说明",
      },
      {
        kind: "click",
        selector: "button[aria-label='配置 Mac 日历连接']",
        label: "收起配置观看课程日程",
      },
      {
        kind: "click",
        selector: "[role='tablist'][aria-label='日历视图'] button",
        text: "周",
        exact: true,
        label: "切到周视图观看新增课程",
      },
      {
        kind: "observe",
        text: getLocalExcerpts()?.courses[0]?.name || "文本分析与大模型",
        label: "本机课程名称实际进入日历",
      },
    ],
  },
  {
    id: "product-timetable-import",
    name: "课表ICS导入与回读",
    category: "教学工具闭环",
    path: "tests/fixtures/product-page.html",
    view: "calendar",
    scenario: "ready",
    description: "点击导入ICS，解析两门合成课程，日程页展示导入数量与结果。",
    content: "导入 ICS",
    steps: [
      {
        kind: "observe",
        selector: "button",
        text: "导入 ICS",
        label: "看到生产课表导入入口",
      },
      {
        kind: "click",
        selector: "button",
        text: "导入 ICS",
        exact: true,
        label: "解析并导入合成ICS课表",
      },
      {
        kind: "observe",
        text: "已导入 2 门课程、2 节课",
        label: "确认数量反馈与隔离提示",
      },
      { kind: "observe", text: "合成课表示例", label: "识别合成来源" },
    ],
  },
];

export function getAcademicGalleryScenes() {
  return academicGalleryScenes;
}
