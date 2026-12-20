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

it("完成事件提取一句短摘要，不保留长正文、代码块或原始链接", () => {
  const notice = taskNoticeFromEvent({
    task_id: "task",
    session_id: "session",
    type: "complete",
    summary:
      '```json\n{"debug":true}\n```\n[项目说明](https://example.com/project)通过Canvas提交。\n' +
      "详细资料".repeat(300),
  });
  expect(notice?.message).toBe("项目说明通过Canvas提交。");
  const long = taskNoticeFromEvent({
    task_id: "task",
    session_id: "session",
    type: "complete",
    summary: "摘要".repeat(300),
  });
  expect(long?.message?.length).toBeLessThanOrEqual(40);
  expect(long?.message?.endsWith("…")).toBe(true);
  const structured = taskNoticeFromEvent({
    task_id: "task",
    session_id: "session",
    type: "complete",
    summary:
      "我找到了答案。\n\n## 提交方式\n- 通过邮件发送至 instructor@example.edu\n- 大附件使用交大云盘\n" +
      "说明".repeat(300),
  });
  expect(structured?.message).toBe("通过邮件发送至 instructor@example.edu");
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
