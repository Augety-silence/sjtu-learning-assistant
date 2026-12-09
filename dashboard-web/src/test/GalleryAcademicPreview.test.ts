// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import type {
  ExportResult,
  GradingUpdateResult,
  TimetableImportPreview,
} from "@/lib/types";
import { createProductData } from "@/ui/product/fixtures";
import {
  createGalleryAcademicPreview,
  galleryTimetableSample,
} from "@/ui/product/galleryAcademicPreview";

afterEach(() => vi.restoreAllMocks());
const course = { course_id: 1001 };
const grading = { ...course, assignment_id: 42, student_id: 2002 };
const decode = (url: string) =>
  new TextDecoder().decode(
    Uint8Array.from(atob(url.split(",")[1]), (char) => char.charCodeAt(0)),
  );

it("合成资料移动后目录回读，重复操作稳定，恢复原分类且本机真实资料拒绝移动", () => {
  const data = createProductData(),
    reader = createGalleryAcademicPreview(data);
  const courseNode = data.materialTree.root.children![0].children![0];
  const original = courseNode.children![0],
    target = courseNode.children![1];
  const source = original.children![0],
    path = source.local_path;
  expect(
    reader("material_move", {
      source_id: source.source_id,
      target_node_id: target.id,
    }),
  ).toMatchObject({ status: "moved" });
  expect(original.children).toHaveLength(0);
  expect(target.children?.[0]).toBe(source);
  expect(
    reader("material_move", {
      source_id: source.source_id,
      target_node_id: target.id,
    }),
  ).toMatchObject({ status: "unchanged" });
  expect(target.children).toHaveLength(1);
  expect(
    reader("material_restore_auto", { source_id: source.source_id }),
  ).toMatchObject({ status: "moved", local_path: path });
  expect(original.children?.[0]).toBe(source);
  const before = JSON.stringify(data.materialTree);
  expect(() =>
    reader("material_move", {
      source_id: "local-duality",
      target_node_id: target.id,
    }),
  ).toThrow("真实资料只读");
  expect(() =>
    reader("material_move", {
      source_id: source.source_id,
      target_node_id: "local-course-1",
    }),
  ).toThrow("合成课程");
  expect(JSON.stringify(data.materialTree)).toBe(before);
});

it("评分和评语保存后详情、成绩表同步回读，错误输入完全不改状态", () => {
  const data = createProductData(),
    reader = createGalleryAcademicPreview(data);
  const result = reader("grading_update", {
    ...grading,
    grade: "93",
    comment: "请保留验证集划分。",
  }) as GradingUpdateResult;
  expect(result).toMatchObject({
    grade_verified: true,
    comment_verified: true,
    submission: { score: 93, grade: "93", workflow_state: "graded" },
  });
  expect(reader("grading", grading)).toMatchObject({
    score: 93,
    submission_comments: [{ comment: "请保留验证集划分。" }],
  });
  expect(data.gradebook.rows[1].grades?.["42"]).toBe("93");
  const before = JSON.stringify(reader("grading", grading));
  expect(() => reader("grading_update", { ...grading, grade: 101 })).toThrow(
    "有效分数",
  );
  expect(() =>
    reader("grading_update", { ...grading, grade: 95, comment: " " }),
  ).toThrow("评语");
  expect(JSON.stringify(reader("grading", grading))).toBe(before);
});

it("成绩与名单导出产生实际UTF8 CSV字节，选择范围、再次下载及失效token都有结果", () => {
  const reader = createGalleryAcademicPreview(createProductData()),
    listener = vi.fn();
  window.addEventListener("sjtu-gallery-artwork-export", listener);
  try {
    reader("grading_update", { ...grading, grade: 93 });
    const grades = reader("gradebook_export", course) as ExportResult;
    expect(grades).toMatchObject({ row_count: 2, status: "created" });
    expect(decode(listener.mock.calls[0][0].detail.data_url)).toContain(
      '"周同学","93",""',
    );
    const roster = reader("roster_export", {
      ...course,
      user_ids: [2002],
    }) as ExportResult;
    const csv = decode(listener.mock.calls[1][0].detail.data_url);
    expect(roster.row_count).toBe(1);
    expect(csv).toContain("周同学");
    expect(csv).not.toContain("林同学");
    reader("academic_export_reveal", { token: roster.reveal_token });
    expect(listener.mock.calls[2][0].detail.data_url).toBe(
      listener.mock.calls[1][0].detail.data_url,
    );
    expect(() =>
      reader("academic_export_reveal", { token: "unknown.csv" }),
    ).toThrow("不存在或已过期");
  } finally {
    window.removeEventListener("sjtu-gallery-artwork-export", listener);
  }
});

it("花名册搜索和角色筛选只返回匹配合成成员，越界课程和所选ID失败", () => {
  const reader = createGalleryAcademicPreview(createProductData());
  expect(
    reader("roster", { ...course, query: "周", roles: ["student"] }),
  ).toMatchObject({ items: [{ id: 2002 }] });
  expect(reader("roster", { ...course, roles: ["teacher"] })).toMatchObject({
    items: [],
  });
  expect(() =>
    reader("roster_export", { ...course, user_ids: [9876] }),
  ).toThrow("成员无效");
  expect(() =>
    reader("grading_update", { ...grading, course_id: 9876, grade: 93 }),
  ).toThrow("真实课程");
  expect(reader("grading_export", course)).toBeUndefined();
  expect(reader("unknown_action")).toBeUndefined();
});

it("课表预览不提前写入，提交后读回两门课，再次提交或导入不增加重复事件", () => {
  const data = createProductData(),
    reader = createGalleryAcademicPreview(data);
  const before = JSON.stringify(data.timetableSchedule);
  const preview = reader(
    "timetable_load_bundled_sample",
  ) as TimetableImportPreview;
  expect(preview).toMatchObject({ format: "ics", sessions: 2 });
  expect(JSON.stringify(data.timetableSchedule)).toBe(before);
  expect(
    reader("timetable_commit_preview", { previewId: preview.previewId }),
  ).toMatchObject({ importedCourses: 2, importedSessions: 2 });
  expect(
    data.timetableSchedule.events.filter(
      (item) => item.source === "gallery-ics",
    ),
  ).toHaveLength(2);
  expect(
    reader("timetable_commit_preview", { previewId: preview.previewId }),
  ).toMatchObject({ status: "unchanged", importedSessions: 0 });
  expect(reader("timetable_import_ics")).toMatchObject({
    importedSessions: 0,
    updatedSessions: 0,
  });
  expect(
    data.timetableSchedule.events.filter(
      (item) => item.source === "gallery-ics",
    ),
  ).toHaveLength(2);
  expect(reader("timetable_status")).toMatchObject({
    hasLocalData: true,
    provider: "ICS · 隔离演示",
  });
});

it("取消和无效ICS不改课表，过期预览给出重试反馈，样例是真实可解析ICS文本", () => {
  const data = createProductData(),
    reader = createGalleryAcademicPreview(data),
    before = JSON.stringify(data.timetableSchedule);
  const sample = galleryTimetableSample(data);
  expect(sample).toContain("BEGIN:VCALENDAR\r\n");
  expect(sample).toContain("建模与优化");
  expect(reader("timetable_import_ics", { cancelled: true })).toEqual({
    cancelled: true,
  });
  expect(() => reader("timetable_import_ics", { content: "invalid" })).toThrow(
    "ICS内容无效",
  );
  expect(() =>
    reader("timetable_import_ics", {
      content: sample.replace("DTSTART:", "DTSTART;TZID=Asia/Shanghai:"),
    }),
  ).toThrow("本地时区");
  expect(() =>
    reader("timetable_commit_preview", { previewId: "expired" }),
  ).toThrow("过期或不存在");
  expect(JSON.stringify(data.timetableSchedule)).toBe(before);
});
