// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AI_CHAT_STREAM_EVENT } from "@/lib/api";
import {
  taskNoticeFromEvent,
  useAIBackgroundTasks,
} from "@/lib/useAIBackgroundTasks";

afterEach(() => {
  vi.restoreAllMocks();
});

it("只有明确完成、失败、状态未知或等待确认事件产生通知", () => {
  const base = { task_id: "task", session_id: "session" };
  expect(
    taskNoticeFromEvent({
      ...base,
      type: "status",
      status: { state: "model_call" },
    }),
  ).toBeNull();
  expect(
    taskNoticeFromEvent({
      ...base,
      type: "status",
      status: { state: "waiting_confirmation" },
    }),
  ).toMatchObject({ status: "needs_input", sessionId: "session" });
  expect(taskNoticeFromEvent({ ...base, type: "failed" })).toMatchObject({
    status: "failed",
  });
  expect(taskNoticeFromEvent({ ...base, type: "unavailable" })).toMatchObject({
    status: "unavailable",
  });
  expect(
    taskNoticeFromEvent({
      ...base,
      type: "complete",
      summary: "# 已有回复",
      session_title: "任务标题",
    }),
  ).toMatchObject({
    status: "completed",
    message: "已有回复",
    sessionTitle: "任务标题",
  });
  expect(
    taskNoticeFromEvent({ ...base, task_id: "", type: "failed" }),
  ).toBeNull();
});

it("App后台观察不会因失焦停止；状态更新按任务替换，窗口返回恢复可见状态", () => {
  let focused = true;
  vi.spyOn(document, "hasFocus").mockImplementation(() => focused);
  const { result, unmount } = renderHook(() => useAIBackgroundTasks());
  act(() => {
    focused = false;
    window.dispatchEvent(new Event("blur"));
    window.dispatchEvent(
      new CustomEvent(AI_CHAT_STREAM_EVENT, {
        detail: {
          type: "status",
          task_id: "task",
          session_id: "session",
          status: { state: "waiting_confirmation" },
        },
      }),
    );
  });
  expect(result.current.foreground).toBe(false);
  expect(result.current.notices).toHaveLength(1);
  expect(result.current.notices[0].status).toBe("needs_input");
  act(() => {
    window.dispatchEvent(
      new CustomEvent(AI_CHAT_STREAM_EVENT, {
        detail: {
          type: "complete",
          task_id: "task",
          session_id: "session",
          summary: "处理结果可查看",
        },
      }),
    );
    focused = true;
    window.dispatchEvent(new Event("focus"));
  });
  expect(result.current.foreground).toBe(true);
  expect(result.current.notices).toHaveLength(1);
  expect(result.current.notices[0]).toMatchObject({
    status: "completed",
    message: "处理结果可查看",
  });
  unmount();
});

it("长期任务观察保存最多64条状态，旧任务被有界淘汰", () => {
  const { result } = renderHook(() => useAIBackgroundTasks());
  act(() => {
    for (let i = 0; i < 66; i++)
      window.dispatchEvent(
        new CustomEvent(AI_CHAT_STREAM_EVENT, {
          detail: {
            type: "failed",
            task_id: "task-" + i,
            session_id: "session-" + i,
          },
        }),
      );
  });
  expect(result.current.notices).toHaveLength(64);
  expect(result.current.notices[0].taskId).toBe("task-2");
});
