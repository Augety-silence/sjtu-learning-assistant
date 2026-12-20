// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  type AITaskNotice,
  AITaskNotifications,
  type AITaskNotificationsProps,
} from "@/components/AITaskNotifications";
import { ToastProvider } from "@/components/Toast";

const completed: AITaskNotice = {
  id: "task-1:completed",
  taskId: "task-1",
  sessionId: "session-1",
  status: "completed",
};
const options: AITaskNotificationsProps = {
  notices: [completed],
  isAIViewActive: false,
  activeSessionId: null,
  onOpenSession: vi.fn(),
};
function surface(props: AITaskNotificationsProps) {
  return (
    <ToastProvider>
      <AITaskNotifications {...props} />
    </ToastProvider>
  );
}
beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(document, "hasFocus").mockReturnValue(true);
  vi.spyOn(document, "hidden", "get").mockReturnValue(false);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});
function restoreWindow() {
  fireEvent(window, new Event("focus"));
  fireEvent(document, new Event("visibilitychange"));
  act(() => {
    vi.advanceTimersByTime(0);
  });
}

it("对话外完成有右下角通知，返回操作只打开对应会话一次", () => {
  const open = vi.fn();
  render(surface({ ...options, onOpenSession: open }));
  expect(screen.getByRole("status").textContent).toContain("AI 回复已就绪");
  expect(screen.getByRole("status").closest(".toast-viewport")).toBeTruthy();
  const button = screen.getByRole("button", { name: "返回对话" });
  act(() => {
    fireEvent.click(button);
    fireEvent.click(button);
  });
  expect(open).toHaveBeenCalledOnce();
  expect(open).toHaveBeenCalledWith("session-1");
  restoreWindow();
  expect(screen.queryByRole("status")).toBeNull();
});

it.each([
  ["needs_input", "status", "需要补充信息"],
  ["failed", "alert", "任务出错"],
  ["unavailable", "status", "无法读取"],
] as const)(
  "%s 有可操作提示，不将失败或未知状态宣称完成",
  (status, role, message) => {
    render(
      surface({
        ...options,
        notices: [{ ...completed, id: `task-1:${status}`, status }],
      }),
    );
    expect(screen.getByRole(role).textContent).toContain(message);
    expect(screen.getByRole("button", { name: "返回对话" })).toBeTruthy();
  },
);

it("当前实际可见会话不提醒，离开后不补弹已查看事件", () => {
  const view = render(
    surface({ ...options, isAIViewActive: true, activeSessionId: "session-1" }),
  );
  expect(screen.queryByRole("status")).toBeNull();
  view.rerender(surface(options));
  restoreWindow();
  expect(screen.queryByRole("status")).toBeNull();
});

it("另一AI会话内仍提醒，并采用最新返回回调", () => {
  const before = vi.fn(),
    after = vi.fn();
  const view = render(
    surface({
      ...options,
      isAIViewActive: true,
      activeSessionId: "session-other",
      onOpenSession: before,
    }),
  );
  view.rerender(
    surface({
      ...options,
      isAIViewActive: true,
      activeSessionId: "session-other",
      onOpenSession: after,
    }),
  );
  fireEvent.click(screen.getByRole("button", { name: "返回对话" }));
  expect(before).not.toHaveBeenCalled();
  expect(after).toHaveBeenCalledWith("session-1");
});

it("重复事件不重置倒计时，同任务状态变化只替换一条", () => {
  const view = render(
    surface({
      ...options,
      notices: [
        { ...completed, id: "task-1:needs_input", status: "needs_input" },
      ],
    }),
  );
  view.rerender(surface(options));
  expect(screen.getAllByRole("status")).toHaveLength(1);
  expect(screen.getByRole("status").textContent).toContain("已就绪");
  act(() => {
    vi.advanceTimersByTime(10_000);
  });
  view.rerender(surface({ ...options, notices: [{ ...completed }] }));
  act(() => {
    vi.advanceTimersByTime(5000);
  });
  expect(screen.queryByRole("status")).toBeNull();
});

it("未查看通知过期后在窗口恢复时重展一次，focus和visibility不重复刷屏", () => {
  render(surface(options));
  act(() => {
    vi.advanceTimersByTime(15_000);
  });
  expect(screen.queryByRole("status")).toBeNull();
  restoreWindow();
  expect(screen.getAllByRole("status")).toHaveLength(1);
  act(() => {
    vi.advanceTimersByTime(15_000);
  });
  restoreWindow();
  expect(screen.queryByRole("status")).toBeNull();
});

it("回到目标会话实际查看后移除提醒和未读队列", () => {
  const view = render(surface(options));
  view.rerender(
    surface({ ...options, isAIViewActive: true, activeSessionId: "session-1" }),
  );
  expect(screen.queryByRole("status")).toBeNull();
  view.rerender(surface(options));
  restoreWindow();
  expect(screen.queryByRole("status")).toBeNull();
});

it("后台窗口不消耗恢复机会，长说明作为有界纯文本显示", () => {
  const message = "<b>待查看</b> ".repeat(100);
  render(surface({ ...options, notices: [{ ...completed, message }] }));
  expect(screen.getByRole("status").querySelector("b")).toBeNull();
  expect(
    screen.getByRole("status").querySelector("p")?.textContent?.length,
  ).toBeLessThanOrEqual(57);
  act(() => {
    vi.advanceTimersByTime(15_000);
  });
  vi.mocked(document.hasFocus).mockReturnValue(false);
  restoreWindow();
  expect(screen.queryByRole("status")).toBeNull();
  vi.mocked(document.hasFocus).mockReturnValue(true);
  restoreWindow();
  expect(screen.getByRole("status")).toBeTruthy();
});

it("完成通知只展示短摘要，正文和链接留在对话，仍能准确返回", () => {
  const open = vi.fn();
  const message =
    "[大作业](https://example.com/project)通过Canvas提交。" +
    "详细说明".repeat(300);
  render(
    surface({
      ...options,
      onOpenSession: open,
      notices: [{ ...completed, sessionTitle: "文本分析", message }],
    }),
  );
  const toast = screen.getByRole("status");
  expect(toast.querySelector("p")?.textContent).toBe(
    "文本分析：大作业通过Canvas提交。",
  );
  expect(toast.textContent).not.toContain("详细说明");
  expect(toast.textContent).not.toContain("https://");
  fireEvent.click(screen.getByRole("button", { name: "返回对话" }));
  expect(open).toHaveBeenCalledWith("session-1");
});

it("多任务超过浮层容量时，未展出的提醒保留后续恢复机会", () => {
  const notices = Array.from({ length: 6 }, (_, index) => ({
    ...completed,
    id: `task-${index}:completed`,
    taskId: `task-${index}`,
    sessionId: `session-${index}`,
  }));
  render(surface({ ...options, notices }));
  act(() => {
    vi.advanceTimersByTime(15_000);
  });
  restoreWindow();
  expect(screen.getAllByRole("status")).toHaveLength(4);
  act(() => {
    vi.advanceTimersByTime(15_000);
  });
  restoreWindow();
  expect(screen.getAllByRole("status")).toHaveLength(2);
  act(() => {
    vi.advanceTimersByTime(15_000);
  });
  restoreWindow();
  expect(screen.queryByRole("status")).toBeNull();
});

it("未读队列容量为64并按FIFO淘汰，保留任务仍可准确返回", () => {
  const notices = Array.from({ length: 66 }, (_, index) => ({
    ...completed,
    id: `task-${index}:completed`,
    taskId: `task-${index}`,
    sessionId: `session-${index}`,
  }));
  const open = vi.fn();
  render(surface({ ...options, notices, onOpenSession: open }));
  act(() => {
    vi.advanceTimersByTime(15_000);
  });
  restoreWindow();
  for (const button of screen.getAllByRole("button", { name: "返回对话" }))
    fireEvent.click(button);
  expect(open.mock.calls.map((call) => call[0])).toEqual([
    "session-2",
    "session-3",
    "session-4",
    "session-5",
  ]);
});

it("已见事件只保留256条，近期重复静默，过旧事件按新通知处理", () => {
  const notices = Array.from({ length: 257 }, (_, index) => ({
    ...completed,
    id: `task-${index}:completed`,
    taskId: `task-${index}`,
    sessionId: `session-${index}`,
    sessionTitle: `对话 ${index}`,
  }));
  const view = render(surface({ ...options, notices }));
  act(() => {
    vi.advanceTimersByTime(15_000);
  });
  view.rerender(surface({ ...options, notices: [notices[256]] }));
  expect(screen.queryByRole("status")).toBeNull();
  view.rerender(surface({ ...options, notices: [notices[0]] }));
  expect(screen.getByRole("status").textContent).toContain("对话 0");
});
