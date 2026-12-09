// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { createProductData } from "@/ui/product/fixtures";
import { GalleryHeader } from "@/ui/product/GalleryHeader";
import {
  getLocalExcerpts,
  type LocalExcerpts,
  localAssignmentItems,
} from "@/ui/product/localExcerptPreview";
import { createProductReader } from "@/ui/product/readProductData";

const sample: LocalExcerpts = {
  capturedAt: "2026-12-09T12:00:00+08:00",
  source: "本机缓存节选",
  profile: "2.1",
  scope: "仅元数据",
  counts: { courses: 5, assignments: 12, files: 28, emails: 31 },
  courses: [
    { source_id: "sample-1", name: "行为测试课程", term_name: "2025 Fall" },
  ],
  assignments: [
    {
      name: "缓存中的HW1",
      course: "行为测试课程",
      due_at: "2025-10-27 15:59:59.000000",
      submission_state: "graded",
    },
  ],
  files: [
    {
      name: "lecture01.pdf",
      course: "行为测试课程",
      size: 100,
      download_status: "pending",
    },
  ],
  announcements: [
    {
      title: "缓存课程公告",
      course: "行为测试课程",
      posted_at: "2026-12-09 08:52:56.000000",
    },
  ],
};
afterEach(() => {
  delete window.__SJTU_LOCAL_EXCERPTS__;
  cleanup();
});
it("普通预览不冒称使用本机数据", () => {
  expect(getLocalExcerpts()).toBeNull();
  expect(createProductData().overview.courses).toBe(1);
});
it("真实节选合入资料树和消息并保留合成演示入口", () => {
  window.__SJTU_LOCAL_EXCERPTS__ = sample;
  const data = createProductData();
  expect(data.messages[0].title).toBe("本周课程讨论安排");
  expect(data.messages.some((item) => item.title === "缓存课程公告")).toBe(
    true,
  );
  expect(JSON.stringify(data.materialTree)).toContain("lecture01.pdf");
  expect(data.overview.courses).toBe(5);
});
it("缓存作业使用可转换为数值的隔离ID并正确打开自己详情", () => {
  window.__SJTU_LOCAL_EXCERPTS__ = sample;
  const data = createProductData();
  const item = localAssignmentItems(data.assignment)[0];
  expect(Number.isSafeInteger(Number(item.id))).toBe(true);
  expect(Number.isSafeInteger(Number(item.course_id))).toBe(true);
  const read = createProductReader(data);
  const detail = read("detail", {
    course_id: Number(item.course_id),
    assignment_id: Number(item.id),
  }) as typeof item;
  expect(detail.name).toBe("缓存中的HW1");
  expect(detail.can_submit).toBe(false);
  expect(detail.due_at).toBe("2025-10-27T15:59:59.000000Z");
});
it("读取节选消息明确说明未导出正文", () => {
  window.__SJTU_LOCAL_EXCERPTS__ = sample;
  const data = createProductData();
  const read = createProductReader(data);
  expect(
    read("message_detail", {
      kind: "announcement",
      source_id: "local-announcement-0",
    }),
  ).toMatchObject({
    title: "缓存课程公告",
    body: expect.stringContaining("未导出公告正文"),
    attachments: [],
  });
});
it("本机数据面板可展开与切换资料类别", () => {
  window.__SJTU_LOCAL_EXCERPTS__ = sample;
  render(<GalleryHeader offline onSelect={() => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "查看实际数据" }));
  fireEvent.click(screen.getByRole("tab", { name: "资料 1" }));
  expect(screen.getByRole("tabpanel").textContent).toContain("lecture01.pdf");
  fireEvent.click(screen.getByRole("button", { name: "收起节选" }));
  expect(screen.queryByRole("tabpanel")).toBeNull();
});

it("本机作业节选的提交能力必须保持只读", () => {
  window.__SJTU_LOCAL_EXCERPTS__ = sample;
  const data = createProductData();
  const item = localAssignmentItems(data.assignment)[0];
  const read = createProductReader(data);
  expect(
    read("can_submit", {
      course_id: Number(item.course_id),
      assignment_id: Number(item.id),
    }),
  ).toMatchObject({ can_submit: false });
});
