// @vitest-environment jsdom

import { act, cleanup, renderHook } from "@testing-library/react";
import { useEffect } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  type ChatSessionTask,
  useChatSessionTasks,
} from "@/lib/useChatSessionTasks";

const { dispatchRevision } = vi.hoisted(() => ({ dispatchRevision: vi.fn() }));
vi.mock("react", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react")>();
  return {
    ...actual,
    useState: <T,>(initial: T | (() => T)) => {
      const [value, setValue] = actual.useState(initial);
      return [
        value,
        (change: import("react").SetStateAction<T>) => {
          dispatchRevision(change);
          setValue(change);
        },
      ] as const;
    },
  };
});

beforeEach(() => dispatchRevision.mockClear());
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function beginTask(
  api: ReturnType<typeof useChatSessionTasks>,
  sessionId: string,
  taskId: string,
) {
  const task = api.begin(sessionId, taskId);
  if (!task) throw new Error("测试任务应创建成功");
  return task;
}

function currentTask(
  api: ReturnType<typeof useChatSessionTasks>,
  sessionId: string,
) {
  const task = api.tasks.current.get(sessionId);
  if (!task) throw new Error("测试任务应仍在运行");
  return task;
}

it("同步拒绝同一会话重复提交，其他会话可独立更新和完成", () => {
  const { result } = renderHook(useChatSessionTasks);
  const api = result.current;
  act(() => {
    const first = api.begin("first", null);
    expect(first).not.toBeNull();
    if (!first) throw new Error("测试任务应创建成功");
    expect(api.begin("first", "duplicate")).toBeNull();
    const second = api.begin("second", "second-task");
    expect(second).not.toBeNull();
    api.update("first", { taskId: "first-task", stopping: true });
    expect(first).toMatchObject({ taskId: "first-task", stopping: true });
    api.finish("first", first);
    expect(api.tasks.current.get("second")).toBe(second);
  });
  expect(api.tasks.current.has("first")).toBe(false);
  expect(api.tasks.current.size).toBe(1);
});

it("卸载清空所有本地任务并停止轮询，后端请求继续保留", () => {
  const { result, unmount } = renderHook(useChatSessionTasks);
  const api = result.current;
  const running: ChatSessionTask[] = [];
  act(() => {
    running.push(beginTask(api, "first", "first-task"));
    running.push(beginTask(api, "second", "second-task"));
  });
  unmount();
  expect(api.tasks.current.size).toBe(0);
  for (const task of running) {
    expect(task.pollController.signal.aborted).toBe(true);
    expect(task.controller.signal.aborted).toBe(false);
  }
});

it("卸载后的 update、finish 和 begin 不派发状态、不修改旧任务或重建任务", () => {
  const { result, unmount } = renderHook(useChatSessionTasks);
  const api = result.current;
  act(() => {
    beginTask(api, "session", "old-task");
  });
  const task = currentTask(api, "session");
  unmount();
  dispatchRevision.mockClear();
  api.update("session", { stopping: true, taskId: "late-task" });
  api.finish("session", task);
  expect(api.begin("session", "replacement")).toBeNull();
  expect(api.begin("other", "late-task")).toBeNull();
  expect(task).toMatchObject({ stopping: false, taskId: "old-task" });
  expect(api.tasks.current.size).toBe(0);
  expect(dispatchRevision).not.toHaveBeenCalled();
});

it("轮询 abort 的同步回调也不能在卸载清理中重建任务或派发状态", () => {
  const { result, unmount } = renderHook(useChatSessionTasks);
  const api = result.current;
  act(() => {
    beginTask(api, "session", "task");
  });
  const task = currentTask(api, "session");
  const detached = vi.fn(() => {
    api.update("session", { stopping: true });
    api.finish("session", task);
    expect(api.begin("late-session", null)).toBeNull();
  });
  task.pollController.signal.addEventListener("abort", detached);
  dispatchRevision.mockClear();
  unmount();
  expect(detached).toHaveBeenCalledOnce();
  expect(api.tasks.current.size).toBe(0);
  expect(task.stopping).toBe(false);
  expect(task.controller.signal.aborted).toBe(false);
  expect(dispatchRevision).not.toHaveBeenCalled();
});

it("旧任务晚到的 finish 不会删除同一会话的新任务或触发渲染", () => {
  const { result } = renderHook(useChatSessionTasks);
  const api = result.current;
  act(() => {
    beginTask(api, "session", "old-task");
  });
  const oldTask = currentTask(api, "session");
  act(() => {
    api.finish("session", oldTask);
    beginTask(api, "session", "new-task");
  });
  const replacement = currentTask(api, "session");
  dispatchRevision.mockClear();
  act(() => api.finish("session", oldTask));
  expect(api.tasks.current.get("session")).toBe(replacement);
  expect(replacement.pollController.signal.aborted).toBe(false);
  expect(dispatchRevision).not.toHaveBeenCalled();
  act(() => api.finish("session", replacement));
  expect(api.tasks.current.size).toBe(0);
});

it("StrictMode 清理后重新启用 hook，旧身份不能完成重新连接的任务", () => {
  const tasks: ChatSessionTask[] = [];
  const { result, unmount } = renderHook(
    () => {
      const api = useChatSessionTasks();
      const { begin } = api;
      useEffect(() => {
        const task = begin("session", "persisted-task");
        if (task) tasks.push(task);
      }, [begin]);
      return api;
    },
    { reactStrictMode: true },
  );
  expect(tasks).toHaveLength(2);
  expect(tasks[0].pollController.signal.aborted).toBe(true);
  expect(tasks[0].controller.signal.aborted).toBe(false);
  expect(tasks[1].pollController.signal.aborted).toBe(false);
  expect(tasks[1].controller.signal.aborted).toBe(false);
  dispatchRevision.mockClear();
  act(() => result.current.finish("session", tasks[0]));
  expect(result.current.tasks.current.get("session")).toBe(tasks[1]);
  expect(dispatchRevision).not.toHaveBeenCalled();
  unmount();
  expect(tasks[1].pollController.signal.aborted).toBe(true);
  expect(tasks[1].controller.signal.aborted).toBe(false);
});
