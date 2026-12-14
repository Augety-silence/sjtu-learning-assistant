// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";

beforeEach(() => {
  vi.resetModules();
  localStorage.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
});

function snapshot(status = "completed") {
  return {
    task: {
      id: "task-replay",
      status,
      result:
        status === "completed"
          ? {
              chat_result: {
                session: { id: "session-replay", title: "附件问卷" },
                assistant_message: {
                  id: "answer",
                  role: "assistant",
                  content: "已读取附件，回复已就绪。",
                },
              },
            }
          : {
              failure: {
                message: "上游不可用",
                category: "upstream",
                retryable: false,
              },
            },
    },
    next_sequence: 2,
    events: [
      { sequence: 1, kind: "content_delta", payload: { delta: "已读取附件" } },
    ],
  };
}

it("恢复同一任务的重复事件不会再次追加已经显示的正文", async () => {
  const { AI_CHAT_STREAM_EVENT, sendAiChatMessage, resumeAiChatMessageTask } =
    await import("@/lib/api");
  const received: Record<string, unknown>[] = [];
  const listen = (event: Event) => received.push((event as CustomEvent).detail);
  window.addEventListener(AI_CHAT_STREAM_EVENT, listen);
  const bridge = vi.fn().mockResolvedValue({ ok: true, data: snapshot() });
  vi.stubGlobal("pywebview", { api: { invoke: bridge } });
  try {
    await sendAiChatMessage(
      "session-replay",
      "按附件处理",
      "auto",
      "standard",
      "general",
    );
    await resumeAiChatMessageTask("session-replay", "task-replay");
    expect(
      received
        .filter((event) => event.type === "content_delta")
        .map((event) => event.delta),
    ).toEqual(["已读取附件"]);
    expect(received.find((event) => event.type === "complete")).toMatchObject({
      task_id: "task-replay",
      session_id: "session-replay",
      session_title: "附件问卷",
      summary: "已读取附件，回复已就绪。",
    });
    expect(bridge.mock.calls.map((call) => call[0])).toEqual([
      "ai_chat_stream_start",
      "ai_task_status",
    ]);
  } finally {
    window.removeEventListener(AI_CHAT_STREAM_EVENT, listen);
  }
});

it("后端失败广播对应任务状态，而不是只让离开页面后的promise拒绝", async () => {
  const { AI_CHAT_STREAM_EVENT, resumeAiChatMessageTask } = await import(
    "@/lib/api"
  );
  const received: Record<string, unknown>[] = [];
  const listen = (event: Event) => received.push((event as CustomEvent).detail);
  window.addEventListener(AI_CHAT_STREAM_EVENT, listen);
  vi.stubGlobal("pywebview", {
    api: {
      invoke: vi.fn().mockResolvedValue({ ok: true, data: snapshot("failed") }),
    },
  });
  try {
    await expect(
      resumeAiChatMessageTask("session-replay", "task-replay"),
    ).rejects.toMatchObject({ category: "upstream" });
    expect(received).toContainEqual({
      type: "failed",
      task_id: "task-replay",
      session_id: "session-replay",
    });
  } finally {
    window.removeEventListener(AI_CHAT_STREAM_EVENT, listen);
  }
});
