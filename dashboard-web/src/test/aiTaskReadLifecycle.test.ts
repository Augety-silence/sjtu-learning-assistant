// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { resumeAiChatMessageTask, sendAiChatMessage } from "@/lib/api";

const never = () => new Promise<never>(() => {});
let serial = 0;
let taskId: string;
let bridge: ReturnType<typeof vi.fn>;
const snapshot = (status = "running", extra = {}) => ({
  ok: true,
  data: {
    task: { id: taskId, status, ...extra },
    events: [],
    next_sequence: 0,
  },
});
const start = (options = {}) =>
  sendAiChatMessage(
    "test-session",
    "合成问题",
    "auto",
    "standard",
    "general",
    [],
    options,
  ).catch((error: unknown) => error);

beforeEach(() => {
  vi.useFakeTimers();
  taskId = `bounded-task-${++serial}`;
  bridge = vi.fn(async (action: string) =>
    action === "ai_chat_stream_start" ? snapshot() : never(),
  );
  vi.stubGlobal("pywebview", { api: { invoke: bridge } });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("状态 RPC 不响应时移交结束旧等待且不取消后台", async () => {
  const poll = new AbortController();
  const result = start({ pollSignal: poll.signal });
  await vi.advanceTimersByTimeAsync(500);
  expect(bridge).toHaveBeenCalledWith("ai_task_status", expect.any(Object));
  poll.abort();
  await expect(result).resolves.toMatchObject({ category: "detached" });
  expect(
    bridge.mock.calls.some(([action]) => action === "ai_task_cancel"),
  ).toBe(false);
});

it("状态等待超时保留任务且重复恢复最多两条底层读取", async () => {
  for (let i = 0; i < 4; i++) {
    const result = resumeAiChatMessageTask("test-session", taskId).catch(
      (error: unknown) => error,
    );
    await vi.advanceTimersByTimeAsync(15_100);
    await expect(result).resolves.toMatchObject({
      category: "resume_unconfirmed",
    });
  }
  expect(
    bridge.mock.calls.filter(([action]) => action === "ai_task_status"),
  ).toHaveLength(2);
  expect(
    bridge.mock.calls.some(([action]) => action === "ai_task_cancel"),
  ).toBe(false);
});

it("卡住的状态读取被停止打断，独立发送取消并等待终态", async () => {
  let finishStatus: ((value: unknown) => void) | undefined;
  bridge.mockImplementation(async (action: string) => {
    if (action === "ai_chat_stream_start") return snapshot();
    if (action === "ai_task_cancel")
      return snapshot("running", { cancel_requested: true });
    return new Promise((resolve) => {
      finishStatus = resolve;
    });
  });
  const stop = new AbortController();
  const result = start({ signal: stop.signal });
  await vi.advanceTimersByTimeAsync(500);
  stop.abort();
  await vi.advanceTimersByTimeAsync(0);
  expect(bridge).toHaveBeenCalledWith("ai_task_cancel", { task_id: taskId });
  // Complete the shared status read; the consumed stop signal must not reject it again.
  await vi.advanceTimersByTimeAsync(200);
  finishStatus?.(snapshot("cancelled", { cancel_requested: true }));
  await vi.advanceTimersByTimeAsync(0);
  await expect(result).resolves.toMatchObject({ category: "cancelled" });
  expect(
    bridge.mock.calls.filter(([action]) => action === "ai_task_cancel"),
  ).toHaveLength(1);
});

it("取消 RPC 永不返回时明确未确认，不能谎报已取消", async () => {
  const stop = new AbortController();
  const result = start({ signal: stop.signal });
  await vi.advanceTimersByTimeAsync(500);
  stop.abort();
  await vi.advanceTimersByTimeAsync(15_200);
  await expect(result).resolves.toMatchObject({
    category: "cancel_unconfirmed",
  });
});

it("取消等待期间移交保留 detached 分类", async () => {
  const stop = new AbortController();
  const poll = new AbortController();
  const result = start({ signal: stop.signal, pollSignal: poll.signal });
  await vi.advanceTimersByTimeAsync(500);
  stop.abort();
  await vi.advanceTimersByTimeAsync(0);
  poll.abort();
  await expect(result).resolves.toMatchObject({ category: "detached" });
});

it("恢复首读被停止打断时也走独立取消", async () => {
  bridge.mockImplementation(async (action: string) =>
    action === "ai_task_cancel"
      ? snapshot("cancelled", { cancel_requested: true })
      : never(),
  );
  const stop = new AbortController();
  const result = resumeAiChatMessageTask("test-session", taskId, {
    signal: stop.signal,
  }).catch((error: unknown) => error);
  await vi.advanceTimersByTimeAsync(0);
  stop.abort();
  await expect(result).resolves.toMatchObject({ category: "cancelled" });
  expect(
    bridge.mock.calls.filter(([action]) => action === "ai_task_cancel"),
  ).toHaveLength(1);
});

it("旧页面的延迟结果不会重放流式事件", async () => {
  let resolve: ((value: unknown) => void) | undefined;
  bridge.mockImplementation(async (action: string) =>
    action === "ai_chat_stream_start"
      ? snapshot()
      : new Promise((done) => {
          resolve = done;
        }),
  );
  const events: unknown[] = [];
  const listener = (event: Event) => events.push((event as CustomEvent).detail);
  window.addEventListener("sjtu-ai-chat-stream", listener);
  try {
    const poll = new AbortController();
    const result = start({ pollSignal: poll.signal });
    await vi.advanceTimersByTimeAsync(500);
    poll.abort();
    await expect(result).resolves.toMatchObject({ category: "detached" });
    const count = events.length;
    resolve?.({
      ok: true,
      data: {
        task: { id: taskId, status: "running" },
        events: [{ kind: "content_delta", payload: { delta: "late" } }],
        next_sequence: 1,
      },
    });
    await vi.advanceTimersByTimeAsync(200);
    expect(events).toHaveLength(count);
  } finally {
    window.removeEventListener("sjtu-ai-chat-stream", listener);
  }
});

it("恢复从序列零读取，不能复用旧页面不同游标的在途状态", async () => {
  bridge.mockImplementation(
    async (action: string, args: { after_sequence?: number }) => {
      if (action === "ai_chat_stream_start") {
        const value = snapshot();
        value.data.next_sequence = 3;
        return value;
      }
      if (args.after_sequence === 0)
        return snapshot("completed", {
          result: { chat_result: { text: "full result" } },
        });
      return never();
    },
  );
  const oldPoll = new AbortController();
  const old = start({ pollSignal: oldPoll.signal });
  await vi.advanceTimersByTimeAsync(200);
  expect(bridge).toHaveBeenCalledWith("ai_task_status", {
    task_id: taskId,
    after_sequence: 3,
  });
  oldPoll.abort();
  await expect(old).resolves.toMatchObject({ category: "detached" });
  const newPoll = new AbortController();
  const resumed = resumeAiChatMessageTask("test-session", taskId, {
    pollSignal: newPoll.signal,
  }).catch((error: unknown) => error);
  try {
    await vi.advanceTimersByTimeAsync(0);
    expect(bridge).toHaveBeenCalledWith("ai_task_status", {
      task_id: taskId,
      after_sequence: 0,
    });
    await expect(resumed).resolves.toMatchObject({ text: "full result" });
  } finally {
    newPoll.abort();
    await resumed;
  }
});
