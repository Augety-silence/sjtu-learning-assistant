// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AIChatSession, AITaskSnapshot, MessageDetail } from "@/lib/types";
import { createPreviewBridge } from "@/ui/product/PreviewBridge";
import { installPreviewEnvironment } from "@/ui/product/PreviewEnvironment";
import { version } from "../../package.json";

afterEach(() => vi.useRealTimers());
describe("产品展示与生产接口一致性", () => {
  it("释放预览后恢复宿主历史状态和原有预览标记", () => {
    const previousState = window.history.state;
    const previousMarker = document.documentElement.dataset.productPreview;
    window.history.replaceState({ previewHostSentinel: "保留" }, "");
    document.documentElement.dataset.productPreview = "host-value";
    const runtime = installPreviewEnvironment("overview", "light", "ready");
    try {
      runtime.restore();
      expect(window.history.state).toEqual({ previewHostSentinel: "保留" });
      expect(document.documentElement.dataset.productPreview).toBe(
        "host-value",
      );
    } finally {
      runtime.restore();
      window.history.replaceState(previousState, "");
      if (previousMarker === undefined)
        delete document.documentElement.dataset.productPreview;
      else document.documentElement.dataset.productPreview = previousMarker;
    }
  });
  it("更新状态读取当前包版本", async () => {
    const response = await createPreviewBridge().invoke<{ version: string }>(
      "update_status",
    );
    expect(response.data!.version).toBe(version);
  });
  it("同类型消息详情按source_id定位，不回读另一封邮件", async () => {
    const bridge = createPreviewBridge();
    bridge.data.messages.push({
      ...bridge.data.messages[0],
      source_id: "preview-second-mail",
      title: "第二封课程邮件",
    });
    const response = await bridge.invoke<MessageDetail>("message_detail", {
      kind: "email",
      source_id: "preview-second-mail",
    });
    expect(response.data!.title).toBe("第二封课程邮件");
    const missing = await bridge.invoke<MessageDetail>("message_detail", {
      kind: "email",
      source_id: "absent",
    });
    expect(missing.ok).toBe(false);
  });
  it("预览AI任务在运行时可恢复，停止后不再生成回复", async () => {
    vi.useFakeTimers();
    const bridge = createPreviewBridge(),
      sessionId = bridge.data.aiSession.id;
    const initial = await bridge.invoke<AITaskSnapshot>(
      "ai_chat_stream_start",
      { session_id: sessionId, content: "停止演示任务" },
    );
    expect(initial.data!.task.status).toBe("running");
    const restored = await bridge.invoke<AIChatSession>("ai_chat_session", {
      session_id: sessionId,
    });
    expect(restored.data!.active_task!.id).toBe(initial.data!.task.id);
    const stopped = await bridge.invoke<AITaskSnapshot>("ai_task_cancel", {
      task_id: initial.data!.task.id,
    });
    expect(stopped.data!.task.status).toBe("cancelled");
    expect(stopped.data!.task.cancel_requested).toBe(true);
    vi.advanceTimersByTime(10000);
    const snapshot = await bridge.invoke<AITaskSnapshot>("ai_task_status", {
      task_id: initial.data!.task.id,
      after_sequence: stopped.data!.next_sequence,
    });
    expect(snapshot.data!.task.status).toBe("cancelled");
    expect(snapshot.data!.events).toEqual([]);
    const session = await bridge.invoke<AIChatSession>("ai_chat_session", {
      session_id: sessionId,
    });
    expect(session.data!.active_task).toBeNull();
    expect(
      session.data!.messages.filter((m) => m.role === "assistant"),
    ).toHaveLength(1);
  });
  it("流式事件游标不重复，完成后回复只持久化一次", async () => {
    vi.useFakeTimers();
    const bridge = createPreviewBridge();
    const initial = await bridge.invoke<AITaskSnapshot>(
      "ai_chat_stream_start",
      { session_id: bridge.data.aiSession.id, content: "演示流式回答" },
    );
    const taskId = initial.data!.task.id;
    vi.advanceTimersByTime(750);
    const middle = await bridge.invoke<AITaskSnapshot>("ai_task_status", {
      task_id: taskId,
      after_sequence: initial.data!.next_sequence,
    });
    expect(
      middle.data!.events.some((event) => event.kind === "content_delta"),
    ).toBe(true);
    const repeat = await bridge.invoke<AITaskSnapshot>("ai_task_status", {
      task_id: taskId,
      after_sequence: middle.data!.next_sequence,
    });
    expect(repeat.data!.events).toEqual([]);
    vi.advanceTimersByTime(2000);
    const completed = await bridge.invoke<AITaskSnapshot>("ai_task_status", {
      task_id: taskId,
      after_sequence: middle.data!.next_sequence,
    });
    expect(completed.data!.task.status).toBe("completed");
    expect(
      completed.data!.task.result!.chat_result!.assistant_message.content,
    ).toContain("这是组件库中的演示回复");
    await bridge.invoke("ai_task_status", { task_id: taskId });
    const session = await bridge.invoke<AIChatSession>("ai_chat_session", {
      session_id: bridge.data.aiSession.id,
    });
    expect(
      session.data!.messages.filter((m) => m.role === "assistant"),
    ).toHaveLength(2);
    expect(session.data!.active_task).toBeNull();
  });
});
