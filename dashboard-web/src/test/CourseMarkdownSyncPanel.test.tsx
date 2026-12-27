// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { CourseMarkdownSyncPanel } from "@/components/CourseMarkdownSyncPanel";
import {
  getCourseMarkdownStatus,
  recoverCourseMarkdown,
  updateSettings,
} from "@/lib/api";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@/test/render";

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
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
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
  fireEvent.focus(info);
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

it("课件全部完成时仍显示 Wiki 部分发布与未覆盖来源", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    status: "completed",
    completed: 87,
    pending: 0,
    wiki: {
      status: "partial",
      built: 1,
      cached: 0,
      failed: 1,
      total_courses: 2,
      published_courses: 1,
      total_sources: 87,
      covered_sources: 50,
      pending_sources: 37,
      catalog_complete: true,
      issues: ["建模课程 Wiki 发布失败"],
    },
  });
  render(<CourseMarkdownSyncPanel />);
  await screen.findByText(/课件 Markdown 已完成/);
  expect(screen.queryByText(/已完成当前同步/)).toBeNull();
  expect(screen.getByLabelText("Wiki 发布进度").textContent).toContain(
    "部分已发布 · 可阅读",
  );
  expect(screen.getByLabelText("Wiki 发布进度").textContent).toContain(
    "来源覆盖 50/87",
  );
  expect(screen.getByLabelText("Wiki 发布进度").textContent).toContain(
    "已发布课程 1/2",
  );
  expect(screen.getByLabelText("Wiki 发布进度").textContent).toContain(
    "待发布 37",
  );
  expect(screen.getByRole("alert").textContent).toContain(
    "建模课程 Wiki 发布失败",
  );
  expect(
    screen
      .getByRole("progressbar", { name: "课件完成进度" })
      .getAttribute("value"),
  ).toBe("87");
  expect(
    screen
      .getByRole("progressbar", { name: "Wiki 来源覆盖进度" })
      .getAttribute("value"),
  ).toBe("50");
});

it("旧后端未提供 Wiki 状态时不从 Markdown 完成推断完整发布", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    status: "completed",
    completed: 87,
    pending: 0,
  });
  render(<CourseMarkdownSyncPanel />);
  await screen.findByText(/课件 Markdown 已完成/);
  expect(screen.getByLabelText("Wiki 发布进度").textContent).toContain(
    "发布状态未提供",
  );
  expect(screen.queryByText(/已完整发布/)).toBeNull();
});

it("只有目录已完整扫描且全部真实来源覆盖才显示 Wiki 完整发布", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    status: "completed",
    completed: 87,
    pending: 0,
    wiki: {
      status: "complete",
      built: 1,
      cached: 1,
      failed: 0,
      total_sources: 87,
      covered_sources: 87,
      pending_sources: 0,
      catalog_complete: true,
    },
  });
  render(<CourseMarkdownSyncPanel />);
  await screen.findByText(/已完整发布/);
  expect(screen.getByLabelText("Wiki 发布进度").textContent).toContain(
    "来源覆盖 87/87",
  );
});

it("目录扫描不完整时即使 Wiki 返回 complete 也保留覆盖边界", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    status: "completed",
    completed: 87,
    pending: 0,
    wiki: {
      status: "complete",
      built: 1,
      cached: 0,
      failed: 0,
      total_sources: 20,
      covered_sources: 20,
      catalog_complete: false,
    },
  });
  render(<CourseMarkdownSyncPanel />);
  await screen.findByText(/来源目录尚未完整扫描/);
  expect(screen.queryByText(/已完整发布/)).toBeNull();
});

it("Wiki 发布异常与课件完成分开反馈且已完成正文仍保留", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    status: "completed",
    completed: 87,
    pending: 0,
    wiki: {
      status: "failed",
      built: 0,
      cached: 0,
      failed: 1,
      error: "Wiki 审校未通过",
    },
  });
  render(<CourseMarkdownSyncPanel />);
  await screen.findByText(/课件 Markdown 已完成/);
  expect(screen.getByRole("alert").textContent).toContain("Wiki 审校未通过");
  expect(screen.getByLabelText("Wiki 发布进度").textContent).toContain(
    "发布失败",
  );
  expect(screen.getByRole("alert").textContent).toContain(
    "已生成的 Markdown 仍可阅读",
  );
  expect(recoverCourseMarkdown).not.toHaveBeenCalled();
});

it.each([
  ["running", "正在构建"],
  ["paused", "已暂停发布"],
  ["unavailable", "暂不可发布"],
])("Wiki %s 状态独立于已完成课件显示", async (status, label) => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    status: "completed",
    completed: 87,
    pending: 0,
    wiki: { status, built: 0, cached: 0, failed: 0 },
  });
  render(<CourseMarkdownSyncPanel />);
  await screen.findByText(/课件 Markdown 已完成/);
  expect(screen.getByLabelText("Wiki 发布进度").textContent).toContain(label);
  expect(screen.queryByText(/已完整发布/)).toBeNull();
});

it("旧后端只有 Wiki 构建次数时明确发布状态未提供并保留计数", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    status: "completed",
    completed: 87,
    pending: 0,
    wiki: { built: 2, cached: 1, failed: 0 } as never,
  });
  render(<CourseMarkdownSyncPanel />);
  await screen.findByText(/课件 Markdown 已完成/);
  expect(screen.getByLabelText("Wiki 发布进度").textContent).toContain(
    "发布状态未提供",
  );
  expect(screen.getByLabelText("Wiki 发布进度").textContent).toContain(
    "本轮新建 2",
  );
  expect(
    screen.queryByRole("progressbar", { name: "Wiki 来源覆盖进度" }),
  ).toBeNull();
});

it("缺少目录完整性字段时全部已发现来源覆盖仍不等于完整 Wiki", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    status: "completed",
    completed: 87,
    pending: 0,
    wiki: {
      status: "complete",
      built: 1,
      cached: 0,
      failed: 0,
      total_sources: 87,
      covered_sources: 87,
    },
  });
  render(<CourseMarkdownSyncPanel />);
  await screen.findByText(/来源目录完整性尚未确认/);
  expect(screen.queryByText(/已完整发布/)).toBeNull();
});

it("暂停受理后较早发起的轮询晚到不会恢复旧的运行状态", async () => {
  let poll!: () => void;
  const setInterval = window.setInterval.bind(window);
  vi.spyOn(window, "setInterval").mockImplementation(((
    callback: TimerHandler,
    delay?: number,
  ) => {
    if (delay === 2000) poll = callback as () => void;
    return setInterval(callback, delay);
  }) as typeof window.setInterval);
  const running = { ...state, enabled: true, status: "running" };
  let resolvePoll!: (value: typeof running) => void;
  vi.mocked(getCourseMarkdownStatus)
    .mockResolvedValueOnce(running)
    .mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolvePoll = resolve;
        }),
    )
    .mockResolvedValue({ ...state, enabled: false, status: "paused" });
  render(<CourseMarkdownSyncPanel />);
  const pause = await screen.findByRole("button", { name: "暂停自动同步" });
  await waitFor(() => expect(pause.hasAttribute("disabled")).toBe(false));
  await act(async () => {});
  act(() => poll());
  await waitFor(() => expect(getCourseMarkdownStatus).toHaveBeenCalledTimes(2));
  fireEvent.click(pause);
  await waitFor(() => expect(getCourseMarkdownStatus).toHaveBeenCalledTimes(3));
  await act(async () => {
    resolvePoll(running);
  });
  expect(pause.hasAttribute("disabled")).toBe(true);
  expect(screen.getByRole("button", { name: "继续自动同步" })).toBeTruthy();
});

function pendingRecoveryState() {
  return {
    ...state,
    enabled: true,
    issue_items: [
      {
        source_id: "slow",
        name: "分批课件.pdf",
        course: "建模",
        status: "failed",
        reason: "上次未完成",
        advice: "保留已有稿",
        text_ready: true,
        last_recovery: {
          request_id: "old-request",
          action: "retry",
          status: "failed",
          phase: "failed",
        },
      },
    ],
  };
}

it("恢复已受理但状态仍是旧请求时保留队列反馈并防止重复提交", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue(pendingRecoveryState());
  vi.mocked(recoverCourseMarkdown).mockResolvedValue({ status: "queued" });
  vi.spyOn(window, "confirm").mockReturnValue(true);
  render(<CourseMarkdownSyncPanel />);
  const retry = await screen.findByRole("button", { name: "重试该课件" });
  fireEvent.click(retry);
  await waitFor(() => expect(getCourseMarkdownStatus).toHaveBeenCalledTimes(2));
  await waitFor(() =>
    expect(retry.closest("li")?.textContent).toContain("已加入队列"),
  );
  expect(retry.hasAttribute("disabled")).toBe(true);
});

it("取消人工稿选择后明确反馈取消结果并保留原失败项目", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue(pendingRecoveryState());
  vi.mocked(recoverCourseMarkdown).mockResolvedValue({ cancelled: true });
  render(<CourseMarkdownSyncPanel />);
  const importButton = await screen.findByRole("button", {
    name: "导入人工 Markdown",
  });
  fireEvent.click(importButton);
  await waitFor(() => expect(getCourseMarkdownStatus).toHaveBeenCalledTimes(2));
  await waitFor(() =>
    expect(importButton.closest("li")?.textContent).toContain("已取消选择"),
  );
  expect(importButton.hasAttribute("disabled")).toBe(false);
  expect(importButton.closest("li")?.textContent).toContain("上次未完成");
});

it("恢复受理后的状态刷新失败不把受理结果改成恢复失败", async () => {
  vi.mocked(getCourseMarkdownStatus)
    .mockResolvedValueOnce(pendingRecoveryState())
    .mockRejectedValue(new Error("状态连接暂不可用"));
  vi.mocked(recoverCourseMarkdown).mockResolvedValue({ status: "queued" });
  vi.spyOn(window, "confirm").mockReturnValue(true);
  render(<CourseMarkdownSyncPanel />);
  const retry = await screen.findByRole("button", { name: "重试该课件" });
  fireEvent.click(retry);
  await waitFor(() =>
    expect(retry.closest("li")?.textContent).toContain("已加入队列"),
  );
  await waitFor(() =>
    expect(screen.getByRole("alert").textContent).toContain("状态连接暂不可用"),
  );
  expect(retry.hasAttribute("disabled")).toBe(true);
  expect(retry.closest("li")?.textContent).not.toContain("本次恢复未完成");
});

const batchedWiki = {
  status: "partial",
  built: 0,
  cached: 1,
  failed: 0,
  total_courses: 2,
  published_courses: 1,
  total_sources: 332,
  covered_sources: 2,
  pending_sources: 330,
  catalog_complete: true,
  reviewed_sources: 332,
  completed_batches: 56,
  total_batches: 56,
  current_course: "建模与优化",
  current_batch: 56,
};

it("全部批次已审校但尚未发布时仍按实际Wiki页面计算覆盖", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    status: "completed",
    wiki: batchedWiki,
  });
  render(<CourseMarkdownSyncPanel />);
  const wiki = await screen.findByLabelText("Wiki 发布进度");
  await waitFor(() => expect(wiki.textContent).toContain("已审校批次 56/56"));
  expect(wiki.textContent).toContain("已审校来源 332/332");
  expect(wiki.textContent).toContain("来源覆盖 2/332");
  expect(wiki.textContent).toContain("已审校来源尚未全部发布");
  expect(screen.queryByText(/已完整发布/)).toBeNull();
  expect(
    screen
      .getByRole("progressbar", { name: "Wiki 来源覆盖进度" })
      .getAttribute("value"),
  ).toBe("2");
});

it("暂停和继续保留批次进度，暂停期间不承诺自动重试", async () => {
  const pausedWiki = {
    ...batchedWiki,
    status: "paused",
    reviewed_sources: 6,
    completed_batches: 1,
    current_batch: 2,
    next_retry_at: "2026-12-12T03:00:00Z",
  };
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: false,
    status: "paused",
    wiki: pausedWiki,
  });
  render(<CourseMarkdownSyncPanel />);
  const start = await screen.findByRole("button", { name: "继续自动同步" });
  await waitFor(() => expect(start.hasAttribute("disabled")).toBe(false));
  expect(screen.getByLabelText("Wiki 发布进度").textContent).toContain(
    "已审校批次 1/56",
  );
  expect(screen.getByLabelText("Wiki 发布进度").textContent).toContain(
    "恢复后继续未完成批次",
  );
  expect(screen.queryByText(/下次自动重试/)).toBeNull();
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    status: "running",
    wiki: { ...pausedWiki, status: "running" },
  });
  fireEvent.click(start);
  await screen.findByRole("button", { name: "继续自动同步" });
  expect(screen.getByLabelText("Wiki 发布进度").textContent).toContain(
    "已审校批次 1/56",
  );
  expect(screen.getByLabelText("Wiki 发布进度").textContent).toContain(
    "当前课程：建模与优化",
  );
  expect(screen.getByLabelText("Wiki 发布进度").textContent).toContain(
    "第 2 批",
  );
});

it("失败退避保留已审校来源并显示真实重试时间", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    status: "completed",
    wiki: {
      ...batchedWiki,
      status: "failed",
      failed: 1,
      reviewed_sources: 6,
      completed_batches: 1,
      current_batch: 2,
      next_retry_at: "2026-12-12T03:00:00Z",
      error: "第二批审校暂未通过",
    },
  });
  render(<CourseMarkdownSyncPanel />);
  const wiki = await screen.findByLabelText("Wiki 发布进度");
  await waitFor(() => expect(wiki.textContent).toContain("下次自动重试"));
  expect(wiki.querySelector("time")?.getAttribute("datetime")).toBe(
    "2026-12-12T03:00:00Z",
  );
  expect(wiki.textContent).toContain("已审校来源 6/332");
  expect(screen.getByRole("alert").textContent).toContain("第二批审校暂未通过");
  expect(
    screen
      .getByRole("button", { name: "暂停自动同步" })
      .hasAttribute("disabled"),
  ).toBe(false);
});

it("畸形批次计数和时间不制造审校完成或自动重试承诺", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    status: "completed",
    wiki: {
      ...batchedWiki,
      status: "complete",
      completed_batches: 57,
      reviewed_sources: 333,
      current_batch: -1,
      next_retry_at: "invalid",
    },
  });
  render(<CourseMarkdownSyncPanel />);
  await screen.findByLabelText("Wiki 发布进度");
  expect(
    screen.queryByRole("progressbar", { name: "Wiki 批次审校进度" }),
  ).toBeNull();
  expect(screen.queryByText(/已审校来源 333/)).toBeNull();
  expect(screen.queryByText(/下次自动重试/)).toBeNull();
  expect(screen.queryByText(/已完整发布/)).toBeNull();
});

it("开启设置被拒绝时保持原状态且不显示成功反馈", async () => {
  vi.mocked(updateSettings).mockRejectedValue(new Error("设置保存被拒绝"));
  render(<CourseMarkdownSyncPanel />);
  const start = await screen.findByRole("button", { name: "开启课件自动同步" });
  await waitFor(() => expect(start.hasAttribute("disabled")).toBe(false));
  fireEvent.click(start);
  await screen.findByText("设置保存被拒绝");
  expect(screen.queryByText(/自动同步已开启/)).toBeNull();
  expect(
    screen
      .getByRole("button", { name: "暂停自动同步" })
      .hasAttribute("disabled"),
  ).toBe(true);
});

it("部分发布课程单独计数，不把已发布课程当作完整课程", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    status: "completed",
    wiki: {
      status: "partial",
      built: 1,
      cached: 0,
      failed: 0,
      total_courses: 2,
      published_courses: 2,
      completed_courses: 1,
      partial_courses: 1,
      total_sources: 12,
      covered_sources: 9,
      pending_sources: 3,
      reviewed_sources: 10,
      catalog_complete: true,
    },
  });
  render(<CourseMarkdownSyncPanel />);
  const progress = await screen.findByLabelText("Wiki 发布进度");
  await waitFor(() => expect(progress.textContent).toContain("完整课程 1/2"));
  expect(progress.textContent).toContain("部分发布课程 1");
  expect(progress.textContent).toContain("部分已发布 · 可阅读");
  expect(progress.textContent).toContain("来源覆盖 9/12");
  expect(progress.textContent).toContain("已审校来源 10/12");
  expect(progress.textContent).not.toContain("已完整发布");
});
it("即使旧总状态称完整，也不能把部分课程计入完整课程", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    wiki: {
      status: "complete",
      built: 1,
      cached: 0,
      failed: 0,
      total_courses: 1,
      published_courses: 1,
      completed_courses: 0,
      partial_courses: 1,
      total_sources: 6,
      covered_sources: 6,
      pending_sources: 0,
      catalog_complete: true,
    },
  });
  render(<CourseMarkdownSyncPanel />);
  const progress = await screen.findByLabelText("Wiki 发布进度");
  await waitFor(() => expect(progress.textContent).toContain("完整课程 0/1"));
  expect(progress.textContent).not.toContain("已完整发布");
});

it.each(["running", "building"])(
  "模型构建阶段与正式发布阶段分开显示：%s",
  async (phase) => {
    vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
      ...state,
      enabled: true,
      status: "running",
      wiki: {
        ...batchedWiki,
        status: phase,
        total_courses: 1,
        published_courses: 0,
        total_sources: 6,
        covered_sources: 0,
        pending_sources: 6,
        reviewed_sources: 0,
        completed_batches: 0,
        total_batches: 1,
        current_course: "马克思主义基本原理",
        current_batch: 1,
      },
    });
    render(<CourseMarkdownSyncPanel />);
    const progress = await screen.findByLabelText("Wiki 发布进度");
    await waitFor(() =>
      expect(progress.textContent).toContain("课程 Wiki · 正在构建"),
    );
    expect(progress.textContent).toContain("来源覆盖 0/6");
    expect(progress.textContent).toContain("已审校批次 0/1");
    expect(progress.textContent).not.toContain("正在发布");
    expect(updateSettings).not.toHaveBeenCalled();
  },
);

it("仅正式发布阶段使用正在发布，审校完成不代表已经发布", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    status: "completed",
    wiki: {
      ...batchedWiki,
      status: "publishing",
      total_courses: 1,
      published_courses: 0,
      total_sources: 6,
      covered_sources: 0,
      pending_sources: 6,
      reviewed_sources: 6,
      completed_batches: 1,
      total_batches: 1,
    },
  });
  render(<CourseMarkdownSyncPanel />);
  const progress = await screen.findByLabelText("Wiki 发布进度");
  await waitFor(() =>
    expect(progress.textContent).toContain("课程 Wiki · 正在发布"),
  );
  expect(progress.textContent).toContain("已审校批次 1/1");
  expect(progress.textContent).toContain("来源覆盖 0/6");
  expect(progress.textContent).not.toContain("已完整发布");
  expect(progress.textContent).not.toContain("正在构建");
});

it("批量重试只提交用户确认的、筛选范围内可恢复的课件", async () => {
  const file = {
    source_id: "abc1",
    name: "讲义.pdf",
    course: "物理",
    reason: "超时",
    advice: "",
    status: "failed",
    text_ready: true,
    retryable: true,
  };
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...state,
    enabled: true,
    issue_items: [
      file,
      { ...file, course: "英语", source_id: "abc2" },
      { ...file, retryable: false, source_id: "abc3" },
    ],
  });
  vi.mocked(recoverCourseMarkdown).mockResolvedValue({
    status: "queued",
  } as never);
  const confirm = vi
    .spyOn(window, "confirm")
    .mockReturnValueOnce(false)
    .mockReturnValueOnce(true);
  render(<CourseMarkdownSyncPanel />);
  fireEvent.change(await screen.findByPlaceholderText("课程或文件名"), {
    target: { value: "物理" },
  });
  const button = screen.getByText("重试可恢复项（1）");
  fireEvent.click(button);
  expect(recoverCourseMarkdown).not.toHaveBeenCalled();
  fireEvent.click(button);
  await screen.findByText(/已受理 1 \/ 1/);
  expect(confirm).toHaveBeenCalledTimes(2);
  expect(recoverCourseMarkdown).toHaveBeenCalledTimes(1);
  expect(recoverCourseMarkdown).toHaveBeenCalledWith("abc1", "retry");
});
