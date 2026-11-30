// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { CourseMarkdownSyncPanel } from "@/components/CourseMarkdownSyncPanel";
import {
  getCourseMarkdownStatus,
  recoverCourseMarkdown,
  updateSettings,
} from "@/lib/api";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/render";

vi.mock("@/lib/api", () => ({
  getCourseMarkdownStatus: vi.fn(),
  updateSettings: vi.fn(),
  recoverCourseMarkdown: vi.fn(),
}));
const state = {
  enabled: false,
  status: "disabled",
  output_root: "/archive/Knowledge Markdown",
  daily_limit: 100,
  calls_today: 0,
  total: 87,
  completed: 0,
  pending: 87,
  failed: 0,
  issues: [],
};
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue(state);
  vi.mocked(updateSettings).mockResolvedValue({} as never);
});
afterEach(cleanup);
it("使用已配置目录开启自动同步，不要求选目录", async () => {
  render(<CourseMarkdownSyncPanel />);
  const button = await screen.findByRole("button", {
    name: "开启课件自动同步",
  });
  await waitFor(() => expect(button.hasAttribute("disabled")).toBe(false));
  fireEvent.click(button);
  await waitFor(() =>
    expect(updateSettings).toHaveBeenCalledWith({
      course_markdown_enabled: true,
      course_markdown_daily_calls: 0,
    }),
  );
  expect(
    screen.getByText("开启后，课件图文将发送至所配置的 AI 接口。"),
  ).toBeTruthy();
  expect(screen.queryByRole("button", { name: "选择目录" })).toBeNull();
});
it("已启用时没有每日额度控件，仍可暂停并显示问题", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    status: "completed_with_warnings",
    calls_today: 100,
    issues: ["bad.ppt：需导出 PDF"],
  });
  render(<CourseMarkdownSyncPanel />);
  const button = await screen.findByRole("button", { name: "暂停自动同步" });
  await waitFor(() => expect(button.hasAttribute("disabled")).toBe(false));
  expect(screen.queryByRole("spinbutton")).toBeNull();
  fireEvent.click(button);
  await waitFor(() =>
    expect(updateSettings).toHaveBeenCalledWith({
      course_markdown_enabled: false,
    }),
  );
  expect(screen.queryByText(/今日调用/)).toBeNull();
  const info = screen.getByRole("button", { name: "课件同步说明" });
  expect(
    document.getElementById(info.getAttribute("aria-describedby") || "")
      ?.textContent,
  ).toContain("没有每日调用上限");
  expect(screen.getByText("bad.ppt：需导出 PDF")).toBeTruthy();
});

it("按课件名称区分相同失败原因，只重试所选课件", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    issue_items: [
      {
        source_id: "a",
        name: "讲义A.pdf",
        course: "本学期",
        status: "failed",
        reason: "预算已用尽",
        advice: "保留本地正文",
        text_ready: true,
      },
      {
        source_id: "b",
        name: "讲义B.pdf",
        course: "本学期",
        status: "failed",
        reason: "预算已用尽",
        advice: "保留本地正文",
        text_ready: true,
      },
    ],
  });
  vi.spyOn(window, "confirm").mockReturnValue(true);
  vi.mocked(recoverCourseMarkdown).mockResolvedValue({ status: "queued" });
  render(<CourseMarkdownSyncPanel />);
  const buttons = await screen.findAllByRole("button", { name: "重试该课件" });
  fireEvent.click(buttons[1]);
  await waitFor(() =>
    expect(recoverCourseMarkdown).toHaveBeenCalledWith("b", "retry"),
  );
  expect(recoverCourseMarkdown).toHaveBeenCalledOnce();
});

it("重试受理和模型进度只出现在对应课件下，已完成项目仍可核对", async () => {
  const items = ["A", "B"].map((name) => ({
    source_id: name,
    name: `讲义${name}.pdf`,
    course: "本学期",
    status: "failed",
    reason: "相同错误",
    advice: "保留原文",
    text_ready: true,
  }));
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    issue_items: items,
  });
  vi.spyOn(window, "confirm").mockReturnValue(true);
  let accept!: (value: { status: string }) => void;
  vi.mocked(recoverCourseMarkdown).mockReturnValue(
    new Promise((resolve) => {
      accept = resolve;
    }),
  );
  render(<CourseMarkdownSyncPanel />);
  const buttons = await screen.findAllByRole("button", { name: "重试该课件" });
  fireEvent.click(buttons[1]);
  const row = buttons[1].closest("li")!;
  expect(row.querySelector(".course-recovery-progress")?.textContent).toContain(
    "正在提交",
  );
  expect(
    buttons[0].closest("li")!.querySelector(".course-recovery-progress"),
  ).toBeNull();
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    issue_items: [
      items[0],
      {
        ...items[1],
        status: "pending",
        last_recovery: {
          request_id: "new-request",
          action: "retry",
          status: "running",
          phase: "waiting_model",
          calls: 2,
          max_calls: 10,
          total_pages: 5,
          completed_pages: 3,
        },
      },
    ],
  });
  accept({ status: "queued" });
  await waitFor(() => expect(row.textContent).toContain("等待模型响应"));
  expect(row.textContent).toContain("已保存页稿 3/5");
  expect(row.textContent).toContain("本次模型请求 2/10");
});

it("退出后重开仍显示服务持久化的该课件步骤和降级结果", async () => {
  const recovery = {
    request_id: "persisted-progress",
    action: "retry",
    status: "running",
    phase: "waiting_model",
    calls: 2,
    max_calls: 10,
    strategy: "正文优先 → 内容修复",
  };
  const issue = {
    source_id: "a",
    name: "持久化课件.pdf",
    course: "本学期",
    status: "failed",
    reason: "原失败",
    advice: "恢复中",
    text_ready: true,
    last_recovery: recovery,
  };
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    issue_items: [issue],
  });
  const first = render(<CourseMarkdownSyncPanel />);
  await screen.findByText("本次模型请求 2/10");
  first.unmount();
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    issue_items: [
      {
        ...issue,
        status: "source_only",
        last_recovery: {
          ...recovery,
          status: "source_only",
          phase: "source_only",
          outcome: "可阅读正文已保存",
        },
      },
    ],
  });
  render(<CourseMarkdownSyncPanel />);
  await screen.findByText("可阅读正文已保存");
  expect(screen.getByText("正文优先 → 内容修复")).toBeTruthy();
  expect(screen.getByText("本次模型请求 2/10")).toBeTruthy();
  expect(recoverCourseMarkdown).not.toHaveBeenCalled();
});
