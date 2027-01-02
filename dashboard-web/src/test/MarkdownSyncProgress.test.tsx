// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MarkdownSyncProgress } from "@/components/MarkdownSyncProgress";
import { getMarkdownSyncProgress } from "@/lib/api";

vi.mock("@/lib/api", () => ({ getMarkdownSyncProgress: vi.fn() }));

const group = {
  total: 99,
  completed: 99,
  pending: 0,
  failed: 0,
  ai_completed: 10,
  ai_failed: 0,
  issues: [],
  truncated: false,
};

const state = {
  courses: group,
  transcripts: {
    ...group,
    total: 0,
    completed: 0,
    ai_completed: 0,
    ai_failed: 0,
    issues: [],
  },
  automatic: true,
  ai_ready: true,
  ai_model: "deepseek-chat",
  current: {
    status: "running",
    phase: "ai_summary",
    current_file: "第一讲.pdf",
  },
  updated_at: "2026-11-22",
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.useRealTimers();
});

describe("资料与字幕整理进度面板", () => {
  it("本学期后台补齐在开启时展示，在已暂停且为空时隐藏", async () => {
    vi.mocked(getMarkdownSyncProgress).mockResolvedValue({
      ...state,
      current_term_md: {
        enabled: true,
        status: "idle",
        total: 190,
        existing: 189,
        completed: 1,
        pending: 0,
        failed: 0,
      },
    });
    render(<MarkdownSyncProgress onNavigate={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "同步进度" }));
    expect(await screen.findByText("本学期后台补齐")).toBeTruthy();
    expect(screen.getByText("后台扫描已开启")).toBeTruthy();
    expect(screen.getByText(/本学期资料 190/)).toBeTruthy();
    expect(screen.getByText("AI 总结 10 / 99")).toBeTruthy();

    cleanup();
    vi.mocked(getMarkdownSyncProgress).mockResolvedValue({
      ...state,
      current_term_md: {
        enabled: false,
        status: "idle",
        total: 0,
        existing: 0,
        completed: 0,
        pending: 0,
        failed: 0,
        material_states: [],
        material_states_total: 0,
      },
    });
    render(<MarkdownSyncProgress embedded onNavigate={vi.fn()} />);
    await screen.findByText("资料与字幕整理");
    expect(screen.queryByText("本学期后台补齐")).toBeNull();
  });

  it("学校暂无字幕单独说明且不计入字幕进度分母", async () => {
    vi.mocked(getMarkdownSyncProgress).mockResolvedValue({
      ...state,
      transcripts: {
        ...state.transcripts,
        total: 441,
        completed: 194,
        pending: 0,
        unavailable: 247,
        ai_completed: 180,
      },
    });
    render(<MarkdownSyncProgress onNavigate={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "同步进度" }));
    expect(await screen.findByText("194 / 194")).toBeTruthy();
    expect(screen.getByText("暂无字幕 247")).toBeTruthy();
    const info = screen.getByRole("button", { name: "暂无字幕说明" });
    expect(screen.queryByText(/学校暂未提供/)).toBeNull();
    fireEvent.focus(info);
    expect(screen.getByRole("tooltip").textContent).toContain("学校暂未提供");
  });

  it("优先展示已同步托管课件的 tracked 进度，屏蔽陈旧恢复卡片与内部术语", async () => {
    vi.mocked(getMarkdownSyncProgress).mockResolvedValue({
      ...state,
      current: { status: "idle", phase: null, current_file: null },
      recoveries: [
        {
          source_id: "0123456789abcdef",
          name: "chapter8.pptx",
          course: "管理会计",
          status: "completed",
          reason: "",
          advice: "",
          text_ready: true,
          retryable: false,
          last_recovery: {
            request_id: "req-1",
            action: "retry",
            status: "failed",
            phase: "failed",
            error: "精炼总结来源审校未通过；草稿与旧正式稿均保留。",
          },
        },
      ],
      courses: {
        ...state.courses,
        total: 162,
        completed: 137,
        pending: 25,
        failed: 0,
        ai_completed: 128,
        tracked: {
          total: 137,
          completed: 137,
          pending: 0,
          failed: 0,
          ai_completed: 128,
          ai_failed: 0,
        },
        inventory: {
          downloaded_records: 137,
          local_originals: 309,
          supported: 162,
          unsupported_local: 147,
          untracked_local: 25,
          untracked_supported: 25,
          missing_local: 0,
          registered: 137,
          unregistered: 25,
          truncated: false,
        },
      },
    });
    render(<MarkdownSyncProgress embedded onNavigate={vi.fn()} />);
    await screen.findByText("137 / 137");
    expect(screen.getByText("已全部就绪")).toBeTruthy();
    expect(screen.queryByText(/未登记/)).toBeNull();
    expect(screen.queryByText(/精炼总结来源审校未通过/)).toBeNull();
    expect(screen.queryByText(/单份课件重试/)).toBeNull();
    expect(screen.queryByText(/查看异常/)).toBeNull();
  });

  it("默认不轮询，按需展示清晰整理状态并支持 Escape 关闭", async () => {
    vi.mocked(getMarkdownSyncProgress).mockResolvedValue(state);
    render(<MarkdownSyncProgress onNavigate={vi.fn()} />);
    expect(getMarkdownSyncProgress).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "同步进度" }));
    await screen.findByText("资料与字幕整理");
    await waitFor(() => expect(screen.getByText("99 / 99")).toBeTruthy());
    expect(screen.getByText("AI 总结 10 / 99")).toBeTruthy();
    expect(screen.getByText("暂无已保存字幕")).toBeTruthy();
    const progress = screen.getByLabelText("课件文本整理进度");
    expect(progress.getAttribute("value")).toBe("99");
    fireEvent.keyDown(screen.getByRole("button", { name: "关闭同步进度" }), {
      key: "Escape",
    });
    expect(screen.queryByText("资料与字幕整理")).toBeNull();
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "同步进度" }),
    );
  });

  it("读取失败可重试，设置及知识库入口可导航", async () => {
    const navigate = vi.fn();
    vi.mocked(getMarkdownSyncProgress)
      .mockRejectedValueOnce(Error("offline"))
      .mockResolvedValue(state);
    render(<MarkdownSyncProgress onNavigate={navigate} />);
    fireEvent.click(screen.getByRole("button", { name: "同步进度" }));
    await screen.findByRole("alert");
    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    await screen.findByText("99 / 99");
    fireEvent.click(screen.getByRole("button", { name: "查看知识库" }));
    expect(navigate).toHaveBeenCalledWith("knowledge");
    expect(screen.queryByText("资料与字幕整理")).toBeNull();
  });

  it("不重叠请求，关窗停止轮询，旧响应不改已关闭窗口", async () => {
    vi.useFakeTimers();
    let resolve: (value: typeof state) => void = () => {};
    vi.mocked(getMarkdownSyncProgress).mockImplementation(
      () =>
        new Promise((done) => {
          resolve = done;
        }),
    );
    render(<MarkdownSyncProgress onNavigate={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "同步进度" }));
    await act(() => vi.advanceTimersByTimeAsync(15_000));
    expect(getMarkdownSyncProgress).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "关闭同步进度" }));
    await act(async () => {
      resolve(state);
      await vi.advanceTimersByTimeAsync(15_000);
    });
    expect(getMarkdownSyncProgress).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("99 / 99")).toBeNull();
  });

  it("阻断任务不把旧文件名显示为正在整理", async () => {
    vi.mocked(getMarkdownSyncProgress).mockResolvedValue({
      ...state,
      current: { ...state.current, status: "blocked" },
    });
    render(<MarkdownSyncProgress onNavigate={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "同步进度" }));
    await screen.findByText(/课件整理暂不可用/);
    expect(screen.queryByText(/正在整理/)).toBeNull();
  });

  it("读取失败保留计数但停止动态文案并标记旧快照", async () => {
    vi.mocked(getMarkdownSyncProgress)
      .mockResolvedValueOnce(state)
      .mockRejectedValue(Error("offline"));
    render(<MarkdownSyncProgress onNavigate={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "同步进度" }));
    await screen.findByText(/正在整理/);
    fireEvent.click(screen.getByRole("button", { name: "关闭同步进度" }));
    fireEvent.click(screen.getByRole("button", { name: "同步进度" }));
    await screen.findByRole("alert");
    expect(screen.queryByText(/正在整理/)).toBeNull();
    expect(screen.getByText(/上次读取：/)).toBeTruthy();
    expect(screen.getByText("99 / 99")).toBeTruthy();
  });

  it("AI 关闭且已有部分总结时明确标注未开启，AI 开启自动续编时展示状态", async () => {
    vi.mocked(getMarkdownSyncProgress).mockResolvedValue({
      ...state,
      ai_ready: false,
      courses: {
        ...state.courses,
        total: 137,
        completed: 137,
        ai_completed: 128,
      },
    });
    render(<MarkdownSyncProgress embedded onNavigate={vi.fn()} />);
    expect(await screen.findByText("AI 总结 128 / 137（未开启）")).toBeTruthy();

    cleanup();
    vi.mocked(getMarkdownSyncProgress).mockResolvedValue({
      ...state,
      ai_ready: true,
      courses: {
        ...state.courses,
        total: 137,
        completed: 137,
        ai_completed: 128,
        ai_retrying: 2,
      },
    });
    render(<MarkdownSyncProgress embedded onNavigate={vi.fn()} />);
    expect(
      await screen.findByText("AI 总结 128 / 137 · 自动续编中"),
    ).toBeTruthy();
  });

  it("嵌入同步浮层时导航或按 Escape 会通知外层浮层关闭", async () => {
    const onClose = vi.fn();
    const onNavigate = vi.fn();
    vi.mocked(getMarkdownSyncProgress).mockResolvedValue(state);
    render(
      <MarkdownSyncProgress
        embedded
        onClose={onClose}
        onNavigate={onNavigate}
      />,
    );
    await screen.findByText("资料与字幕整理");
    fireEvent.click(screen.getByRole("button", { name: "同步设置" }));
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(onNavigate).toHaveBeenCalledWith("settings");
    fireEvent.keyDown(screen.getByRole("button", { name: "查看知识库" }), {
      key: "Escape",
    });
    expect(onClose).toHaveBeenCalledTimes(2);

    const css = readFileSync(
      resolve(process.cwd(), "src/v2/sync-loading.css"),
      "utf8",
    );
    expect(css).toContain("grid-template-columns: minmax(0, 1fr)");
    expect(css).toContain("overflow: hidden");
  });
});
