import type { GalleryScene } from "./productGalleryScenes";

export const academicGalleryScenes: GalleryScene[] = [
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
