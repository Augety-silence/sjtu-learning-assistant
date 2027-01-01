// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AIChatView } from "@/components/AIChatView";
import { AI_CHAT_STREAM_EVENT } from "@/lib/api";
import type { AIChatSession } from "@/lib/types";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/render";

const original = { id: "original", role: "user", content: "原始问题" } as const;
const base: AIChatSession = {
  id: "resume-session",
  title: "中断的对话",
  model: "auto",
  thinking_depth: "standard",
  preset_id: "general",
  messages: [original],
  traces: [],
};
const other: AIChatSession = {
  ...base,
  id: "other-session",
  title: "另一段对话",
  resumable_output_task_id: null,
};
const taskId = "old-task";
const revision = "a".repeat(64);
const candidate = {
  ...base,
  resumable_output_task_id: taskId,
  resumable_output_revision: revision,
};
const completed = {
  session: base,
  user_message: original,
  assistant_message: {
    id: "final",
    role: "assistant",
    content: "恢复后的回答",
  },
  trace: {
    id: "trace",
    status: "completed",
    steps: 1,
    preset_id: "general",
    tool_runs: [],
  },
};

function fakeBridge(
  session: AIChatSession,
  handle: (action: string, args: Record<string, unknown>) => unknown = () => ({
    ok: false,
    error: "未预期的请求",
  }),
) {
  const bridge = vi.fn((action: string, args: Record<string, unknown> = {}) => {
    switch (action) {
      case "ai_presets":
        return {
          ok: true,
          data: {
            default_preset_id: "general",
            items: [
              {
                id: "general",
                name: "学习 Agent",
                description: "测试",
                allowed_tools: [],
              },
            ],
          },
        };
      case "ai_chat_sessions":
        return { ok: true, data: { items: [session, other] } };
      case "ai_chat_session":
        return {
          ok: true,
          data: args.session_id === other.id ? other : session,
        };
      case "settings_status":
        return {
          ok: true,
          data: { ai_key_saved: true, ai_chat_send_shortcut: "enter" },
        };
      case "ai_workspace_status":
        return { ok: true, data: { ready: false } };
      default:
        return handle(action, args);
    }
  });
  vi.stubGlobal("pywebview", { api: { invoke: bridge } });
  return bridge;
}

beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("只在点击候选按钮时发起原任务续写，跳过旧轮次事件", async () => {
  const bridge = fakeBridge(candidate, (action) => {
    if (action === "ai_chat_stream_start")
      return {
        ok: true,
        data: {
          task: { id: taskId, status: "running" },
          after_sequence: 7,
          next_sequence: 7,
          events: [
            {
              kind: "content_delta",
              sequence: 6,
              payload: { delta: "旧文本" },
            },
          ],
        },
      };
    return {
      ok: true,
      data: {
        task: {
          id: taskId,
          status: "completed",
          result: { chat_result: completed },
        },
        next_sequence: 9,
        events: [],
      },
    };
  });
  const deltas: unknown[] = [];
  const listen = (event: Event) => {
    const { type, delta } = (event as CustomEvent).detail;
    if (type === "content_delta") deltas.push(delta);
  };
  window.addEventListener(AI_CHAT_STREAM_EVENT, listen);
  try {
    render(<AIChatView onBack={vi.fn()} />);
    const button = await screen.findByRole("button", { name: "继续回答" });
    expect(bridge).not.toHaveBeenCalledWith(
      "ai_chat_stream_start",
      expect.anything(),
    );
    fireEvent.click(button);
    await screen.findByText("恢复后的回答");
    expect(
      bridge.mock.calls.filter(([action]) => action === "ai_chat_stream_start"),
    ).toEqual([
      [
        "ai_chat_stream_start",
        {
          session_id: base.id,
          content: "继续",
          resume_task_id: taskId,
          resume_revision: revision,
        },
      ],
    ]);
    expect(bridge).toHaveBeenCalledWith("ai_task_status", {
      task_id: taskId,
      after_sequence: 7,
    });
    expect(deltas).not.toContain("旧文本");
    expect(screen.getAllByText(original.content)).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "继续回答" })).toBeNull();
  } finally {
    window.removeEventListener(AI_CHAT_STREAM_EVENT, listen);
  }
});

it("输入普通文本继续时不携带候选任务 ID", async () => {
  const bridge = fakeBridge(candidate);
  render(<AIChatView onBack={vi.fn()} />);
  await screen.findByRole("button", { name: "继续回答" });
  const input = screen.getByRole("textbox", { name: "输入问题" });
  fireEvent.change(input, { target: { value: "继续" } });
  fireEvent.keyDown(input, { key: "Enter", code: "Enter" });
  await waitFor(() =>
    expect(
      bridge.mock.calls.filter(([action]) => action === "ai_chat_stream_start"),
    ).toHaveLength(1),
  );
  const args = bridge.mock.calls.find(
    ([action]) => action === "ai_chat_stream_start",
  )?.[1];
  expect(args).toMatchObject({ session_id: base.id, content: "继续" });
  expect(args).not.toHaveProperty("resume_task_id");
});

it.each([
  ["resume_cancelled", "已取消：原任务不能继续。"],
  [
    "resume_unavailable",
    "已失效：此续写入口不再可用。请重新打开对话查看当前状态。",
  ],
  ["bridge_failed", "无法确认连接。"],
])("按结构化错误 %s 分类，既不猜取消也不新建任务", async (code, expected) => {
  const bridge = fakeBridge(candidate, () => ({
    ok: false,
    error: { code, message: "无法确认连接。", retryable: false },
  }));
  render(<AIChatView onBack={vi.fn()} />);
  fireEvent.click(await screen.findByRole("button", { name: "继续回答" }));
  await screen.findByText(expected);
  expect(screen.queryByRole("button", { name: "继续回答" })).toBeNull();
  expect(screen.queryByRole("button", { name: "重试本次" })).toBeNull();
  expect(
    bridge.mock.calls.filter(([action]) => action === "ai_chat_stream_start"),
  ).toHaveLength(1);
});

it.each([undefined, null, "", "a".repeat(63), "A".repeat(64)])(
  "仅有任务 ID 或错误 revision 时无续写入口，也不推断取消或失效",
  async (badRevision) => {
    const bridge = fakeBridge({
      ...candidate,
      resumable_output_revision: badRevision,
    });
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByText(original.content);
    expect(screen.queryByRole("button", { name: "继续回答" })).toBeNull();
    expect(screen.queryByText(/已失效|已取消/)).toBeNull();
    expect(
      bridge.mock.calls.some(([action]) => action === "ai_chat_stream_start"),
    ).toBe(false);
  },
);

it("同一任务产生新 revision 后，旧窗口点击只尝试旧版本，不偷偷换用新版本", async () => {
  let serverRevision = revision;
  const bridge = fakeBridge({ ...candidate }, (_action, args) => ({
    ok: false,
    error: {
      code:
        args.resume_revision !== serverRevision
          ? "resume_unavailable"
          : "unexpected",
      message: "版本已更改",
    },
  }));
  render(<AIChatView onBack={vi.fn()} />);
  const oldButton = await screen.findByRole("button", { name: "继续回答" });
  expect(screen.getByText("可继续")).toBeTruthy();
  serverRevision = "b".repeat(64);
  fireEvent.click(oldButton);
  await screen.findByText(/已失效：/);
  expect(
    bridge.mock.calls.filter(([action]) => action === "ai_chat_stream_start"),
  ).toEqual([
    [
      "ai_chat_stream_start",
      {
        session_id: base.id,
        content: "继续",
        resume_task_id: taskId,
        resume_revision: revision,
      },
    ],
  ]);
});

it("两个已打开的视图竞争同一 revision，失败视图不会创建第二个任务", async () => {
  let consumed = false;
  let resolveWinner!: (value: unknown) => void;
  const bridge = fakeBridge({ ...candidate }, (action, args) => {
    if (action !== "ai_chat_stream_start" || args.resume_revision !== revision)
      throw new Error("未预期的启动请求");
    if (consumed)
      return {
        ok: false,
        error: { code: "resume_unavailable", message: "入口已使用" },
      };
    consumed = true;
    return new Promise((resolve) => {
      resolveWinner = resolve;
    });
  });
  render(<AIChatView onBack={vi.fn()} />);
  render(<AIChatView onBack={vi.fn()} />);
  await waitFor(() =>
    expect(screen.getAllByRole("button", { name: "继续回答" })).toHaveLength(2),
  );
  const [first, second] = screen.getAllByRole("button", { name: "继续回答" });
  fireEvent.click(first);
  fireEvent.click(second);
  await screen.findByText(/已失效：/);
  resolveWinner({
    ok: true,
    data: {
      after_sequence: 0,
      task: {
        id: taskId,
        status: "completed",
        result: { chat_result: completed },
      },
      next_sequence: 1,
      events: [],
    },
  });
  await screen.findByText("恢复后的回答");
  const starts = bridge.mock.calls.filter(
    ([action]) => action === "ai_chat_stream_start",
  );
  expect(starts).toHaveLength(2);
  expect(
    starts.every(
      ([, args]) =>
        args?.resume_revision === revision &&
        args.resume_task_id === taskId &&
        args.session_id === base.id,
    ),
  ).toBe(true);
  expect(screen.queryByRole("button", { name: "继续回答" })).toBeNull();
});

it.each([
  ["plain_text", "纯文本回答"],
  ["verified_read_only", "已经重新验证的只读中间证据"],
] as const)(
  "续写范围 %s 只读展示同次快照用量，不发请求",
  async (mode, label) => {
    const bridge = fakeBridge({
      ...candidate,
      resumable_output_mode: mode,
      resumable_output_usage: {
        output_limit: 800,
        output_charged: 100,
        output_pending_reserved: 200,
        output_remaining: 500,
        input_reported: 700,
        input_estimate: null,
        input_estimate_basis: "reported_only",
      },
    });
    render(<AIChatView onBack={vi.fn()} />);
    const area = await screen.findByLabelText("本次续写的范围和用量");
    expect(area.textContent).toContain(label);
    expect(area.textContent).toMatch(/已用\s*100\s*\/ 上限\s*800/);
    expect(area.textContent).toMatch(/未回执预留\s*200/);
    expect(area.textContent).toMatch(/可用余额\s*500/);
    expect(area.textContent).toMatch(/已上报\s*700/);
    expect(area.textContent).toMatch(/输入估算\s*未知/);
    expect(area.textContent).toContain("不是输入硬上限");
    expect(
      bridge.mock.calls.some(([action]) => action === "ai_chat_stream_start"),
    ).toBe(false);
  },
);

it("封存不等于零预留：未知保留为未知、不可用余额为零", async () => {
  fakeBridge({
    ...candidate,
    resumable_output_mode: "plain_text",
    resumable_output_usage: {
      output_limit: 800,
      output_charged: 30,
      output_pending_reserved: null,
      output_remaining: 0,
      input_reported: 0,
      input_estimate: null,
      input_estimate_basis: "reported_only",
    },
  });
  render(<AIChatView onBack={vi.fn()} />);
  const text = (await screen.findByLabelText("本次续写的范围和用量"))
    .textContent;
  expect(text).toMatch(/未回执预留\s*未核对 \/ 已封存/);
  expect(text).toMatch(/可用余额\s*0/);
  expect(text).not.toMatch(/未回执预留\s*0/);
});

it.each([0, 7])(
  "重开恢复中的同 ID 任务只读轮询（游标 %i）",
  async (afterSequence) => {
    const bridge = fakeBridge(
      {
        ...base,
        active_task: {
          id: taskId,
          status: "running",
          user_message_id: original.id,
          cancel_requested: false,
          after_sequence: afterSequence,
        },
      },
      () => ({
        ok: true,
        data: {
          task: {
            id: taskId,
            status: "completed",
            result: { chat_result: completed },
          },
          next_sequence: 9,
          events: [],
        },
      }),
    );
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByText("恢复后的回答");
    expect(bridge).toHaveBeenCalledWith("ai_task_status", {
      task_id: taskId,
      after_sequence: afterSequence,
    });
    expect(bridge).not.toHaveBeenCalledWith(
      "ai_chat_stream_start",
      expect.anything(),
    );
    expect(screen.queryByRole("button", { name: "继续回答" })).toBeNull();
  },
);

it("切换会话后不沿用旧会话候选", async () => {
  const bridge = fakeBridge(candidate);
  const view = render(<AIChatView onBack={vi.fn()} />);
  await screen.findByRole("button", { name: "继续回答" });
  view.rerender(
    <AIChatView
      onBack={vi.fn()}
      requestedSession={{ sessionId: other.id, revision: 1 }}
    />,
  );
  await waitFor(() =>
    expect(bridge).toHaveBeenCalledWith("ai_chat_session", {
      session_id: other.id,
    }),
  );
  await waitFor(() =>
    expect(screen.queryByRole("button", { name: "继续回答" })).toBeNull(),
  );
  expect(bridge).not.toHaveBeenCalledWith(
    "ai_chat_stream_start",
    expect.anything(),
  );
});

it("A-05: 续写完成后收到带 after_sequence 的陈旧会话快照不再复活轮询", async () => {
  let staleSnapshot = false;
  const bridge = fakeBridge(candidate, (action) => {
    if (action === "ai_chat_stream_start") {
      return {
        ok: true,
        data: {
          task: {
            id: taskId,
            status: "completed",
            result: { chat_result: completed },
          },
          after_sequence: 7,
          next_sequence: 9,
          events: [],
        },
      };
    }
    return { ok: false, error: "未预期的轮询" };
  });
  const baseImpl = bridge.getMockImplementation()!;
  bridge.mockImplementation(
    (action: string, args: Record<string, unknown> = {}) => {
      if (
        action === "ai_chat_session" &&
        args.session_id === base.id &&
        staleSnapshot
      ) {
        return {
          ok: true,
          data: {
            ...base,
            active_task: {
              id: taskId,
              status: "running",
              user_message_id: original.id,
              cancel_requested: false,
              after_sequence: 7,
            },
          },
        };
      }
      return baseImpl(action, args);
    },
  );

  const view = render(<AIChatView onBack={vi.fn()} />);
  fireEvent.click(await screen.findByRole("button", { name: "继续回答" }));
  await screen.findByText("恢复后的回答");

  view.rerender(
    <AIChatView
      onBack={vi.fn()}
      requestedSession={{ sessionId: other.id, revision: 1 }}
    />,
  );
  await waitFor(() =>
    expect(bridge).toHaveBeenCalledWith("ai_chat_session", {
      session_id: other.id,
    }),
  );

  staleSnapshot = true;
  bridge.mockClear();
  view.rerender(
    <AIChatView
      onBack={vi.fn()}
      requestedSession={{ sessionId: base.id, revision: 2 }}
    />,
  );
  await waitFor(() =>
    expect(bridge).toHaveBeenCalledWith("ai_chat_session", {
      session_id: base.id,
    }),
  );
  await screen.findByText("恢复后的回答");
  expect(bridge).not.toHaveBeenCalledWith("ai_task_status", expect.anything());
  expect(screen.queryByRole("button", { name: "停止本次任务" })).toBeNull();
  expect(screen.getByRole("button", { name: "发送消息" })).toBeTruthy();
});

it("A-06: 切换会话失败时不擦除原会话的继续回答入口", async () => {
  const bridge = fakeBridge(candidate);
  const baseImpl = bridge.getMockImplementation()!;
  bridge.mockImplementation(
    (action: string, args: Record<string, unknown> = {}) => {
      if (action === "ai_chat_session" && args.session_id === other.id) {
        return {
          ok: false,
          error: { code: "not_found", message: "目标会话读取失败" },
        };
      }
      return baseImpl(action, args);
    },
  );

  const view = render(<AIChatView onBack={vi.fn()} />);
  await screen.findByRole("button", { name: "继续回答" });

  view.rerender(
    <AIChatView
      onBack={vi.fn()}
      requestedSession={{ sessionId: other.id, revision: 1 }}
    />,
  );
  await screen.findByText("目标会话读取失败");
  expect(screen.getByRole("button", { name: "继续回答" })).toBeTruthy();
});

it("A-07: 点击继续回答将焦点移回输入框，且启动窗口内提交补充不会静默滞留", async () => {
  let resolveStart!: (value: unknown) => void;
  const bridge = fakeBridge(candidate, (action) => {
    if (action === "ai_chat_stream_start") {
      return new Promise((resolve) => {
        resolveStart = resolve;
      });
    }
    return { ok: false, error: "未预期的请求" };
  });

  render(<AIChatView onBack={vi.fn()} />);
  const button = await screen.findByRole("button", { name: "继续回答" });
  button.focus();
  fireEvent.click(button);

  await waitFor(() =>
    expect(screen.queryByRole("button", { name: "继续回答" })).toBeNull(),
  );
  const input = screen.getByRole("textbox", {
    name: "输入问题",
  }) as HTMLTextAreaElement;
  expect(document.activeElement).toBe(input);
  expect(document.activeElement).not.toBe(document.body);

  fireEvent.change(input, { target: { value: "补充一句" } });
  fireEvent.keyDown(input, { key: "Enter", code: "Enter" });

  await screen.findByText(
    "当前正恢复纯文本回复，补充未发送；请等待结束后重新发送。",
  );
  expect(input.value).toBe("补充一句");
  expect(screen.getByRole("log").textContent).not.toContain("补充一句");
  expect(bridge).not.toHaveBeenCalledWith("ai_chat_steer", expect.anything());

  resolveStart({
    ok: true,
    data: {
      after_sequence: 0,
      task: {
        id: taskId,
        status: "completed",
        result: { chat_result: completed },
      },
      next_sequence: 1,
      events: [],
    },
  });
  await screen.findByText("恢复后的回答");
  expect(input.value).toBe("补充一句");
});
