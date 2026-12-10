import { getLocalExcerpts } from "./localExcerptPreview";
import type { GalleryScene } from "./productGalleryScenes";

// 手动新增放在同周周五空档，课程名称真实，时段仍是演示编排。
function manualStudyDate() {
  const day = new Date();
  day.setDate(day.getDate() - ((day.getDay() + 6) % 7) + 4);
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
}

export const academicGalleryScenes: GalleryScene[] = [
  {
    id: "product-calendar-connect",
    name: "日程 · 双向连接与手动添加",
    category: "教学工具闭环",
    path: "tests/fixtures/product-page.html",
    view: "calendar",
    scenario: "ready",
    content: "未连接",
    description:
      "双向连接后出现多项蓝色本地同步安排，再输入并保留绿色学习日程；时段为演示编排",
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
      {
        kind: "click",
        text: "查看日程时段",
        exact: true,
        label: "定位本地同步的课程时段",
      },
      {
        kind: "observe",
        selector: ".v2-time-grid [data-schedule-source='local-sync']",
        text: getLocalExcerpts()?.courses[0]?.name || "文本分析与大模型",
        label: "看到蓝色本地同步格子",
      },
      {
        kind: "click",
        text: "添加日程",
        exact: true,
        label: "在同步日程旁增加个人学习安排",
      },
      {
        kind: "input",
        selector: ".v2-event-form label:first-child input",
        value: "课件复习 · 手动添加",
        label: "人为输入新增日程标题",
      },
      {
        kind: "input",
        selector: "input[aria-label='日期']",
        value: manualStudyDate(),
        label: "选择同周周五的独立学习空档",
      },
      {
        kind: "input",
        selector: ".v2-event-form>div label:first-child input[type='time']",
        value: "10:15",
        label: "设置手动日程开始时间",
      },
      {
        kind: "input",
        selector: ".v2-event-form>div label:last-child input[type='time']",
        value: "10:45",
        label: "设置手动日程结束时间",
      },
      {
        kind: "click",
        selector: ".v2-event-form button[type='submit']",
        label: "保存新增的绿色日程",
      },
      {
        kind: "observe",
        selector: "[role='dialog']",
        text: "课件复习 · 手动添加",
        label: "回读手动添加的详情和时间",
      },
      {
        kind: "click",
        selector: "[role='dialog'] button[aria-label^='关闭']",
        label: "关闭详情，保留新增日程",
      },
      {
        kind: "click",
        text: "查看日程时段",
        exact: true,
        label: "回到同周课程与手动日程的对照时段",
      },
      {
        kind: "observe",
        selector: ".v2-time-grid [data-schedule-source='manual']",
        text: "课件复习 · 手动添加",
        label: "看到绿色的手动输入日程格子",
      },
      {
        kind: "observe",
        selector: "[aria-label='日程同步结果']",
        text: "1 项手动添加",
        label: "数量反馈区分同步与手动增量",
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
