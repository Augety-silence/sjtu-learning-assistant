// @vitest-environment jsdom

import {
  Activity,
  Component,
  type ReactElement,
  type ReactNode,
  StrictMode,
} from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AIChatView } from "@/components/AIChatView";
import { CampusWorkspace } from "@/components/CampusWorkspace";
import {
  type AIComposerDraft,
  AIComposerDraftContext,
  composerDrafts,
} from "@/lib/aiDrafts";
import {
  createAiChatSession,
  getAiChatSession,
  getAiChatSessions,
  getAiWorkspaceStatus,
  getSettings,
  ingestAiAttachment,
  maskAiConfigInput,
  pickAiAttachment,
  pickAiWorkspace,
  resumeAiChatMessageTask,
  sendAiChatMessage,
  steerAiChatTask,
  updateSettings,
} from "@/lib/api";
import { takeSchoolModelSetupRequest } from "@/lib/schoolModelSetup";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@/test/render";

function renderCampus(ui: ReactElement) {
  return render(<CampusWorkspace>{ui}</CampusWorkspace>);
}

vi.mock("@/components/AIBrowserPanel", () => ({
  AIBrowserPanel: ({ onClose }: { onClose: () => void }) => (
    <aside aria-label="Agent 浏览器">
      <button type="button" onClick={onClose}>
        隐藏浏览器栏
      </button>
    </aside>
  ),
}));

const preset = {
  id: "general",
  name: "学习数据 Agent",
  description: "检索本地同步的课程与学习资料",
  allowed_tools: [
    "list_courses",
    "search_course_files",
    "list_course_files",
    "get_deadlines",
    "search_messages",
    "get_message_detail",
    "get_material_tree",
  ],
  is_default: true,
};

const defaultSettings = {
  archive_root_ready: true,
  archive_root: "/tmp/archive",
  auto_download_current_term: true,
  organize_by_category: true,
  mail_account: "",
  canvas_token_saved: false,
  mail_password_saved: false,
  cloud_token_saved: false,
  credential_storage_name: "Windows Credential Manager",
  credential_status_error: null,
  ai_enabled: true,
  course_markdown_enabled: false,
  course_markdown_daily_calls: 0,
  ai_base_url: "https://example.test",
  ai_model: "deepseek-chat",
  ai_key_saved: true,
  ai_chat_send_shortcut: "enter" as const,
  ai_reply_language: "auto" as const,
  ai_attachment_context_budget: "balanced" as const,
  ai_auto_open_activity: true,
  ai_code_line_numbers: false,
  theme_mode: "system" as const,
};

const trace = {
  id: "trace-1",
  preset_id: "general",
  status: "completed",
  steps: 2,
  created_at: "2026-09-23T14:20:00+08:00",
  tool_runs: [
    {
      tool_name: "get_deadlines",
      phase: "prefetch" as const,
      status: "ok" as const,
      arguments_summary: { hours: 168, limit: 30 },
      result_summary: { count: 3 },
    },
  ],
};

vi.mock("@/lib/api", () => ({
  AI_CHAT_STREAM_EVENT: "sjtu-ai-chat-stream",
  getAiPresets: vi.fn(async () => ({
    default_preset_id: "general",
    items: [preset],
  })),
  getAiChatSessions: vi.fn(async () => ({ items: [] })),
  getAiChatSession: vi.fn(),
  getSettings: vi.fn(async () => defaultSettings),
  maskAiConfigInput: vi.fn(async () => ({
    text: "API Key: [masked_config_" + "a".repeat(32) + "]",
  })),
  updateSettings: vi.fn(async (change) => ({ ...defaultSettings, ...change })),
  createAiChatSession: vi.fn(async () => ({
    id: "session-1",
    title: "新对话",
    model: "auto",
    thinking_depth: "standard",
    preset_id: "general",
    messages: [],
    traces: [],
  })),
  sendAiChatMessage: vi.fn(async () => ({
    session: {
      id: "session-1",
      title: "最近一周待办",
      model: "auto",
      thinking_depth: "deep",
      preset_id: "general",
    },
    trace,
    user_message: {
      id: "1",
      role: "user",
      content: "最近有什么消息？",
      trace_id: "trace-1",
      tool_runs: trace.tool_runs,
    },
    assistant_message: {
      id: "2",
      role: "assistant",
      content: "## 优先事项\n\n- 完成明天截止的作业",
      reasoning_content: "先比较截止时间。",
      model: "deepseek-reasoner",
      trace_id: "trace-1",
      tool_runs: trace.tool_runs,
    },
  })),
  pickAiAttachment: vi.fn(async () => ({
    cancelled: false,
    attachment: {
      id: 7,
      name: "复习提纲.txt",
      size: 128,
      sha256: "a".repeat(64),
      status: "local",
      cloud_ready: false,
      summary: "机器学习复习重点",
      tags: ["txt", "机器学习"],
      text_status: "ready",
    },
  })),
  ingestAiAttachment: vi.fn(async () => ({
    id: 8,
    name: "拖入笔记.md",
    size: 256,
    sha256: "b".repeat(64),
    status: "local",
    cloud_ready: false,
    summary: "拖入的课程笔记",
    tags: ["md"],
    text_status: "ready",
  })),
  revealAiAttachment: vi.fn(async () => ({ status: "revealed" })),
  deleteAiChatSession: vi.fn(async () => ({ deleted: true })),
  resumeAiChatMessageTask: vi.fn(),
  steerAiChatTask: vi.fn(async (_session, taskId, content) => ({
    task_id: taskId,
    user_message: { id: "steering-ack", role: "user", content },
  })),
  getAiWorkspaceStatus: vi.fn(async () => ({
    configured: false,
    available: false,
    name: null,
    path: null,
    reason: null,
  })),
  getKnowledgeMCPConfig: vi.fn(async () => ({
    command: "/tmp/python",
    args: ["--mcp-stdio"],
  })),
  pickAiWorkspace: vi.fn(),
  clearAiWorkspace: vi.fn(),
  listAiAttachments: vi.fn(async () => ({ items: [] })),
  saveAiSkill: vi.fn(),
  deleteAiSkill: vi.fn(),
  getAiFileChange: vi.fn(),
  applyAiFileChange: vi.fn(),
  rejectAiFileChange: vi.fn(),
}));

const originalMocks = [
  createAiChatSession,
  sendAiChatMessage,
  resumeAiChatMessageTask,
  steerAiChatTask,
  getAiChatSession,
  getAiChatSessions,
].map((fn) => [vi.mocked(fn), vi.mocked(fn).getMockImplementation()] as const);
beforeEach(() => {
  for (const [fn, implementation] of originalMocks) {
    fn.mockReset();
    if (implementation) fn.mockImplementation(implementation as never);
  }
  composerDrafts.clear();
  vi.mocked(createAiChatSession).mockReset();
  vi.mocked(createAiChatSession).mockResolvedValue({
    id: "session-1",
    title: "新对话",
    model: "auto",
    thinking_depth: "standard",
    preset_id: "general",
    messages: [],
    traces: [],
  });
  document.documentElement.dataset.uiRelease = "classic";
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  window.localStorage.clear();
  takeSchoolModelSetupRequest();
  window.sessionStorage.clear();
  window.location.hash = "";
});

class ChatErrorBoundary extends Component<
  { children: ReactNode },
  { failed: boolean }
> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? <p>聊天界面崩溃</p> : this.props.children;
  }
}
function completedResponse(content: string) {
  return {
    session: {
      id: "session-1",
      title: "资料分析",
      model: "auto",
      thinking_depth: "standard" as const,
      preset_id: "general",
    },
    trace,
    user_message: {
      id: "completed-user",
      role: "user" as const,
      content: "分析这份课程资料",
      attachments: [
        {
          id: 7,
          name: "课程资料.docx",
          size: 128,
          sha256: "a".repeat(64),
          summary: null,
          tags: [],
          status: "local" as const,
          cloud_ready: false,
          text_status: "ready" as const,
        },
      ],
    },
    assistant_message: {
      id: "completed-answer",
      role: "assistant" as const,
      content,
      model: "deepseek-chat",
      trace_id: trace.id,
    },
  };
}

describe("AIChatView", () => {
  it.each(["accepted", "failed", "steering_unconfirmed"])(
    "卸载后迟到的%s补充响应保留新实例的待提交缓存",
    async (outcome) => {
      vi.mocked(sendAiChatMessage).mockImplementationOnce(
        (_s, _t, _m, _d, _p, _a, options) => {
          options?.onTaskStart?.("task-steer-detached");
          return new Promise(() => undefined);
        },
      );
      let accept!: (
        result: Awaited<ReturnType<typeof steerAiChatTask>>,
      ) => void;
      let fail!: (reason: Error) => void;
      vi.mocked(steerAiChatTask).mockImplementationOnce(
        () =>
          new Promise((resolve, reject) => {
            accept = resolve;
            fail = reject;
          }),
      );
      const view = render(<AIChatView onBack={vi.fn()} />);
      const input = await screen.findByRole("textbox", { name: "输入问题" });
      fireEvent.change(input, { target: { value: "筛选本周课程" } });
      fireEvent.keyDown(input, { key: "Enter" });
      await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledOnce());
      fireEvent.change(input, { target: { value: "只看安泰课程" } });
      fireEvent.keyDown(input, { key: "Enter" });
      await waitFor(() => expect(accept).toBeDefined());
      view.unmount();
      const key = "ai-chat-pending-steering:session-1";
      const pending = JSON.parse(window.localStorage.getItem(key)!);
      const nextPending = JSON.stringify([
        ...pending,
        {
          ...pending[0],
          optimisticId: "pending-new-instance",
          text: "新实例追加的筛选条件",
        },
      ]);
      window.localStorage.setItem(key, nextPending);
      const storage = vi.spyOn(Storage.prototype, "removeItem");
      const timers = vi.spyOn(window, "setTimeout");
      try {
        await act(async () => {
          if (outcome === "accepted")
            accept({
              task_id: "task-steer-detached",
              user_message: {
                id: "ack-detached",
                role: "user",
                content: "只看安泰课程",
              },
            });
          else
            fail(
              Object.assign(new Error("补充响应迟到"), {
                category: outcome === "failed" ? undefined : outcome,
              }),
            );
        });
        expect(window.localStorage.getItem(key)).toBe(nextPending);
        expect(storage).not.toHaveBeenCalled();
        expect(timers).not.toHaveBeenCalled();
        expect(steerAiChatTask).toHaveBeenCalledOnce();
      } finally {
        storage.mockRestore();
        timers.mockRestore();
      }
    },
  );

  it("Activity重建后接管同一补充请求，旧ACK不能清新生命周期的执行标记", async () => {
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_s, _t, _m, _d, _p, _a, options) => {
        options?.onTaskStart?.("task-steer-replay");
        return new Promise(() => undefined);
      },
    );
    vi.mocked(resumeAiChatMessageTask).mockImplementation(
      () => new Promise(() => undefined),
    );
    const accepts: Array<
      (result: Awaited<ReturnType<typeof steerAiChatTask>>) => void
    > = [];
    vi.mocked(steerAiChatTask).mockImplementation(
      () =>
        new Promise((resolve) => {
          accepts.push(resolve);
        }),
    );
    const ui = (mode: "visible" | "hidden") => (
      <StrictMode>
        <Activity mode={mode}>
          <AIChatView onBack={vi.fn()} />
        </Activity>
      </StrictMode>
    );
    const view = render(ui("visible"));
    let input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "筛选本周课程" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledOnce());
    fireEvent.change(input, { target: { value: "只看安泰课程" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(accepts).toHaveLength(1));
    const session = completedResponse("").session;
    vi.mocked(getAiChatSessions).mockResolvedValue({ items: [session] });
    vi.mocked(getAiChatSession).mockResolvedValue({
      ...session,
      active_task: {
        id: "task-steer-replay",
        status: "running",
        user_message_id: "running-user",
        cancel_requested: false,
      },
      messages: [{ id: "running-user", role: "user", content: "筛选本周课程" }],
      traces: [],
    });
    view.rerender(ui("hidden"));
    view.rerender(ui("visible"));
    await waitFor(() => expect(accepts).toHaveLength(3));
    await waitFor(() => expect(resumeAiChatMessageTask).toHaveBeenCalled());
    expect(vi.mocked(steerAiChatTask).mock.calls[1]).toEqual(
      vi.mocked(steerAiChatTask).mock.calls[0],
    );
    expect(vi.mocked(steerAiChatTask).mock.calls[2]).toEqual(
      vi.mocked(steerAiChatTask).mock.calls[0],
    );
    input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "排除已截止课程" } });
    fireEvent.keyDown(input, { key: "Enter" });
    const key = "ai-chat-pending-steering:session-1";
    const beforeOldAck = window.localStorage.getItem(key);
    await act(async () => {
      accepts[0]({
        task_id: "task-steer-replay",
        user_message: {
          id: "ack-first",
          role: "user",
          content: "只看安泰课程",
        },
      });
      accepts[1]({
        task_id: "task-steer-replay",
        user_message: {
          id: "ack-first",
          role: "user",
          content: "只看安泰课程",
        },
      });
    });
    expect(window.localStorage.getItem(key)).toBe(beforeOldAck);
    fireEvent.change(input, { target: { value: "按时间排序" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(steerAiChatTask).toHaveBeenCalledTimes(3);
    await act(async () => {
      accepts[2]({
        task_id: "task-steer-replay",
        user_message: {
          id: "ack-first",
          role: "user",
          content: "只看安泰课程",
        },
      });
    });
    expect(steerAiChatTask).toHaveBeenCalledTimes(4);
    expect(vi.mocked(steerAiChatTask).mock.calls[3][2]).toBe("排除已截止课程");
    const remaining = JSON.parse(window.localStorage.getItem(key)!);
    expect(remaining.map((request: { text: string }) => request.text)).toEqual([
      "排除已截止课程",
      "按时间排序",
    ]);
    expect(sendAiChatMessage).toHaveBeenCalledOnce();
  });

  it("隐藏但仍挂载时处理补充ACK，不丢消息且继续提交下一条", async () => {
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_s, _t, _m, _d, _p, _a, options) => {
        options?.onTaskStart?.("task-steer-hidden");
        return new Promise(() => undefined);
      },
    );
    let accept!: (result: Awaited<ReturnType<typeof steerAiChatTask>>) => void;
    vi.mocked(steerAiChatTask).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          accept = resolve;
        }),
    );
    const view = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "筛选本周课程" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledOnce());
    fireEvent.change(input, { target: { value: "只看安泰课程" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(accept).toBeDefined());
    fireEvent.change(input, { target: { value: "排除已截止课程" } });
    fireEvent.keyDown(input, { key: "Enter" });
    view.rerender(<AIChatView onBack={vi.fn()} visible={false} />);
    await act(async () => {
      accept({
        task_id: "task-steer-hidden",
        user_message: {
          id: "ack-first",
          role: "user",
          content: "只看安泰课程",
        },
      });
    });
    expect(steerAiChatTask).toHaveBeenCalledTimes(2);
    expect(
      window.localStorage.getItem("ai-chat-pending-steering:session-1"),
    ).toBeNull();
    view.rerender(<AIChatView onBack={vi.fn()} visible />);
    expect(screen.getByText("只看安泰课程")).toBeTruthy();
    expect(screen.getByText("排除已截止课程")).toBeTruthy();
    expect(sendAiChatMessage).toHaveBeenCalledOnce();
  });

  it.each(["completed", "failed", "detached", "resume_unconfirmed"])(
    "卸载后迟到的%s响应保留后台任务，不再刷新、读取存储或排队焦点",
    async (outcome) => {
      let settle!: (result: ReturnType<typeof completedResponse>) => void;
      let fail!: (reason: Error) => void;
      let stopSignal: AbortSignal | undefined;
      let pollSignal: AbortSignal | undefined;
      vi.mocked(sendAiChatMessage).mockImplementationOnce(
        (_s, _t, _m, _d, _p, _a, options) => {
          stopSignal = options?.signal;
          pollSignal = options?.pollSignal;
          options?.onTaskStart?.("task-late-response");
          return new Promise((resolve, reject) => {
            settle = resolve;
            fail = reject;
          });
        },
      );
      const view = render(<AIChatView onBack={vi.fn()} />);
      const input = await screen.findByRole("textbox", { name: "输入问题" });
      fireEvent.change(input, { target: { value: "分析这份课程资料" } });
      fireEvent.keyDown(input, { key: "Enter" });
      await waitFor(() => expect(settle).toBeDefined());
      const refreshCount = vi.mocked(getAiChatSessions).mock.calls.length;
      view.unmount();
      expect(pollSignal?.aborted).toBe(true);
      expect(stopSignal?.aborted).toBe(false);
      const storage = vi.spyOn(Storage.prototype, "getItem");
      const timers = vi.spyOn(window, "setTimeout");
      try {
        await act(async () => {
          if (outcome === "completed") settle(completedResponse("迟到的答案"));
          else
            fail(
              Object.assign(new Error("迟到的响应"), {
                category: outcome === "failed" ? undefined : outcome,
              }),
            );
        });
        expect(getAiChatSessions).toHaveBeenCalledTimes(refreshCount);
        expect(storage).not.toHaveBeenCalled();
        expect(timers).not.toHaveBeenCalled();
      } finally {
        storage.mockRestore();
        timers.mockRestore();
      }
      expect(
        window.localStorage.getItem("ai-chat-running-task:session-1"),
      ).toContain("task-late-response");
      expect(resumeAiChatMessageTask).not.toHaveBeenCalled();
    },
  );

  it.each(["completed", "failed", "detached"])(
    "读取完成结果时卸载，迟到的%s响应保持同任务读取记录",
    async (outcome) => {
      vi.mocked(sendAiChatMessage).mockImplementationOnce(
        async (_s, _t, _m, _d, _p, _a, options) => {
          options?.onTaskStart?.("task-late-read");
          return completedResponse("");
        },
      );
      let settle!: (result: ReturnType<typeof completedResponse>) => void;
      let fail!: (reason: Error) => void;
      vi.mocked(resumeAiChatMessageTask).mockImplementationOnce(
        () =>
          new Promise((resolve, reject) => {
            settle = resolve;
            fail = reject;
          }),
      );
      const view = render(<AIChatView onBack={vi.fn()} />);
      const input = await screen.findByRole("textbox", { name: "输入问题" });
      fireEvent.change(input, { target: { value: "分析这份课程资料" } });
      fireEvent.keyDown(input, { key: "Enter" });
      const read = await screen.findByRole("button", { name: "读取结果" });
      await waitFor(() => expect(read).toHaveProperty("disabled", false));
      fireEvent.click(read);
      await waitFor(() => expect(settle).toBeDefined());
      view.unmount();
      const retained = window.localStorage.getItem("ai-chat-completed-results");
      const refreshCount = vi.mocked(getAiChatSessions).mock.calls.length;
      const storage = vi.spyOn(Storage.prototype, "getItem");
      const timers = vi.spyOn(window, "setTimeout");
      try {
        await act(async () => {
          if (outcome === "completed")
            settle(completedResponse("读取到的答案"));
          else
            fail(
              Object.assign(new Error("读取响应迟到"), {
                category: outcome === "detached" ? outcome : undefined,
              }),
            );
        });
        expect(storage).not.toHaveBeenCalled();
        expect(timers).not.toHaveBeenCalled();
        expect(getAiChatSessions).toHaveBeenCalledTimes(refreshCount);
      } finally {
        storage.mockRestore();
        timers.mockRestore();
      }
      expect(window.localStorage.getItem("ai-chat-completed-results")).toBe(
        retained,
      );
      expect(sendAiChatMessage).toHaveBeenCalledOnce();
    },
  );

  it.each([false, true])(
    "回复后列表刷新尚未结束时卸载，刷新失败=%s不再访问旧界面",
    async (fails) => {
      const view = render(<AIChatView onBack={vi.fn()} />);
      const input = await screen.findByRole("textbox", { name: "输入问题" });
      let settle!: (result: { items: [] }) => void;
      let fail!: (reason: Error) => void;
      vi.mocked(getAiChatSessions).mockImplementationOnce(
        () =>
          new Promise((resolve, reject) => {
            settle = resolve;
            fail = reject;
          }),
      );
      fireEvent.change(input, { target: { value: "分析这份课程资料" } });
      fireEvent.keyDown(input, { key: "Enter" });
      await screen.findByText("优先事项");
      await waitFor(() => expect(settle).toBeDefined());
      view.unmount();
      const storage = vi.spyOn(Storage.prototype, "getItem");
      const timers = vi.spyOn(window, "setTimeout");
      try {
        await act(async () => {
          if (fails) fail(new Error("列表刷新迟到"));
          else settle({ items: [] });
        });
        expect(storage).not.toHaveBeenCalled();
        expect(timers).not.toHaveBeenCalled();
      } finally {
        storage.mockRestore();
        timers.mockRestore();
      }
    },
  );

  it("StrictMode复用实例恢复effect后，旧生命周期的列表刷新不能覆盖新列表", async () => {
    const ui = (mode: "visible" | "hidden") => (
      <StrictMode>
        <Activity mode={mode}>
          <AIChatView onBack={vi.fn()} />
        </Activity>
      </StrictMode>
    );
    const view = render(ui("visible"));
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    let settle!: (result: {
      items: ReturnType<typeof completedResponse>["session"][];
    }) => void;
    vi.mocked(getAiChatSessions).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          settle = resolve;
        }),
    );
    fireEvent.change(input, { target: { value: "分析这份课程资料" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(settle).toBeDefined());
    view.rerender(ui("hidden"));
    view.rerender(ui("visible"));
    await screen.findByRole("textbox", { name: "输入问题" });
    await act(async () => {});
    await act(async () => {
      settle({
        items: [
          { ...completedResponse("").session, title: "过期生命周期的对话" },
        ],
      });
    });
    expect(
      screen.queryByRole("button", { name: "过期生命周期的对话" }),
    ).toBeNull();
  });

  it("完成后的焦点回调在卸载后不再读取document或抢回焦点", async () => {
    const view = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      fireEvent.change(input, { target: { value: "分析这份课程资料" } });
      fireEvent.keyDown(input, { key: "Enter" });
      await act(async () => {});
      expect(vi.getTimerCount()).toBeGreaterThan(0);
      view.unmount();
      const focused = vi.spyOn(document, "activeElement", "get");
      try {
        await vi.advanceTimersByTimeAsync(0);
        expect(focused).not.toHaveBeenCalled();
      } finally {
        focused.mockRestore();
      }
    } finally {
      vi.useRealTimers();
    }
  });

  it("隐藏但仍挂载的问卷任务继续完成，返回时保留答案且不重新发送", async () => {
    let settle!: (result: ReturnType<typeof completedResponse>) => void;
    let pollSignal: AbortSignal | undefined;
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_s, _t, _m, _d, _p, _a, options) => {
        options?.onTaskStart?.("task-hidden-completion");
        pollSignal = options?.pollSignal;
        return new Promise((resolve) => {
          settle = resolve;
        });
      },
    );
    const view = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "分析这份课程资料" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(settle).toBeDefined());
    view.rerender(<AIChatView onBack={vi.fn()} visible={false} />);
    await act(async () => settle(completedResponse("隐藏期间完成的问卷结果")));
    expect(pollSignal?.aborted).toBe(false);
    expect(
      window.localStorage.getItem("ai-chat-running-task:session-1"),
    ).toBeNull();
    view.rerender(<AIChatView onBack={vi.fn()} visible />);
    expect(await screen.findByText("隐藏期间完成的问卷结果")).toBeTruthy();
    expect(sendAiChatMessage).toHaveBeenCalledOnce();
    expect(resumeAiChatMessageTask).not.toHaveBeenCalled();
  });

  it("离开页面只结束订阅，不中止任务状态读取或取消后台任务", async () => {
    let pollSignal: AbortSignal | undefined;
    let stopSignal: AbortSignal | undefined;
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_s, _t, _m, _d, _p, _a, options) => {
        options?.onTaskStart?.("task-owner-away");
        pollSignal = options?.pollSignal;
        stopSignal = options?.signal;
        return new Promise(() => undefined);
      },
    );
    const view = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "离开后继续读取任务" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(pollSignal).toBeDefined());
    view.rerender(<AIChatView onBack={vi.fn()} visible={false} />);
    expect(pollSignal?.aborted).toBe(false);
    view.rerender(<AIChatView onBack={vi.fn()} visible />);
    expect(stopSignal?.aborted).toBe(false);
    expect(sendAiChatMessage).toHaveBeenCalledOnce();
  });

  it("返回页面立即保留任务已见正文和执行记录，不重新发送问题", async () => {
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_s, _t, _m, _d, _p, _a, options) => {
        options?.onTaskStart?.("task-owner-stream");
        return new Promise(() => undefined);
      },
    );
    vi.mocked(resumeAiChatMessageTask).mockImplementation(
      () => new Promise(() => undefined),
    );
    const first = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "保留已显示的分析" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledOnce());
    act(() => {
      window.dispatchEvent(
        new CustomEvent("sjtu-ai-chat-stream", {
          detail: {
            type: "tool",
            session_id: "session-1",
            task_id: "task-owner-stream",
            run: trace.tool_runs[0],
          },
        }),
      );
      window.dispatchEvent(
        new CustomEvent("sjtu-ai-chat-stream", {
          detail: {
            type: "content_delta",
            session_id: "session-1",
            task_id: "task-owner-stream",
            delta: "已经完成的第一段分析",
          },
        }),
      );
    });
    await waitFor(() =>
      expect(
        first.container.querySelector(".ai-message-assistant .ai-markdown")
          ?.textContent,
      ).toBe("已经完成的第一段分析"),
    );
    first.rerender(<AIChatView onBack={vi.fn()} visible={false} />);
    const session = completedResponse("").session;
    vi.mocked(getAiChatSessions).mockResolvedValue({ items: [session] });
    vi.mocked(getAiChatSession).mockResolvedValue({
      ...session,
      messages: [
        { id: "stream-user", role: "user", content: "保留已显示的分析" },
      ],
      traces: [],
      active_task: {
        id: "task-owner-stream",
        status: "running",
        user_message_id: "stream-user",
        cancel_requested: false,
      },
    });
    first.rerender(<AIChatView onBack={vi.fn()} visible />);
    await screen.findByRole("textbox", { name: "输入问题" });
    await waitFor(() =>
      expect(
        first.container.querySelector(".ai-message-assistant .ai-markdown")
          ?.textContent,
      ).toBe("已经完成的第一段分析"),
    );
    expect(screen.getAllByText("检索截止日期").length).toBeGreaterThan(0);
    expect(sendAiChatMessage).toHaveBeenCalledOnce();
    expect(createAiChatSession).toHaveBeenCalledOnce();
    expect(screen.getByRole("textbox", { name: "输入问题" })).toHaveProperty(
      "value",
      "",
    );
  });

  it("离开页面期间任务完成时返回仍保留完成结果，不恢复原请求", async () => {
    let finish!: (
      result: Awaited<ReturnType<typeof sendAiChatMessage>>,
    ) => void;
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_s, _t, _m, _d, _p, _a, options) => {
        options?.onTaskStart?.("task-owner-completed-away");
        return new Promise((resolve) => {
          finish = resolve;
        });
      },
    );
    const first = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "分析这份课程资料" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledOnce());
    first.rerender(<AIChatView onBack={vi.fn()} visible={false} />);
    const result = completedResponse("离开时已经完成的分析结果");
    vi.mocked(getAiChatSessions).mockResolvedValue({ items: [result.session] });
    vi.mocked(getAiChatSession).mockResolvedValue({
      ...result.session,
      messages: [result.user_message],
      traces: [],
    });
    await act(async () => {
      finish(result);
    });
    first.rerender(<AIChatView onBack={vi.fn()} visible />);
    await screen.findByText("离开时已经完成的分析结果");
    expect(screen.queryByRole("button", { name: "停止本次任务" })).toBeNull();
    expect(screen.queryByRole("button", { name: "重试本次" })).toBeNull();
    expect(sendAiChatMessage).toHaveBeenCalledOnce();
    expect(resumeAiChatMessageTask).not.toHaveBeenCalled();
    expect(screen.getByRole("textbox", { name: "输入问题" })).toHaveProperty(
      "value",
      "",
    );
  });

  it("任务状态读取暂时失败时保留已见正文，不退回空白进行中", async () => {
    let fail!: (reason: Error) => void;
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_s, _t, _m, _d, _p, _a, options) => {
        options?.onTaskStart?.("task-owner-read-failed");
        return new Promise((_resolve, reject) => {
          fail = reject;
        });
      },
    );
    vi.mocked(resumeAiChatMessageTask).mockImplementation(
      () => new Promise(() => undefined),
    );
    const { container } = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "读取时保留分析" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledOnce());
    act(() =>
      window.dispatchEvent(
        new CustomEvent("sjtu-ai-chat-stream", {
          detail: {
            type: "content_delta",
            session_id: "session-1",
            task_id: "task-owner-read-failed",
            delta: "读取中已经显示的正文",
          },
        }),
      ),
    );
    await waitFor(() =>
      expect(
        container.querySelector(".ai-message-assistant .ai-markdown")
          ?.textContent,
      ).toBe("读取中已经显示的正文"),
    );
    await act(async () => {
      fail(
        Object.assign(new Error("状态暂时不可读取"), {
          category: "resume_unconfirmed",
        }),
      );
    });
    expect(
      container.querySelector(".ai-message-assistant .ai-markdown")
        ?.textContent,
    ).toBe("读取中已经显示的正文");
    expect(sendAiChatMessage).toHaveBeenCalledOnce();
    expect(input).toHaveProperty("value", "");
  });
  it("切到其他会话时在途任务覆盖旧的完成标记，真实完成后才恢复绿色", async () => {
    const a = {
      ...completedResponse("").session,
      title: "会话 A",
      task_state: "completed" as const,
    };
    const b = { ...a, id: "session-b", title: "会话 B" };
    let started = false;
    let finish!: (
      result: Awaited<ReturnType<typeof sendAiChatMessage>>,
    ) => void;
    let taskSignal: AbortSignal | undefined;
    vi.mocked(getAiChatSessions).mockResolvedValue({ items: [a, b] });
    let loadInitialSessions!: (
      result: Awaited<ReturnType<typeof getAiChatSessions>>,
    ) => void;
    vi.mocked(getAiChatSessions).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          loadInitialSessions = resolve;
        }),
    );
    vi.mocked(getAiChatSession).mockImplementation(async (id) => ({
      ...(id === b.id ? b : a),
      messages: [],
      traces: [],
      active_task:
        id === a.id && started
          ? {
              id: "task-background-state",
              status: "running",
              user_message_id: "server-user",
              cancel_requested: false,
            }
          : null,
    }));
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_s, _t, _m, _d, _p, _a, options) => {
        started = true;
        options?.onTaskStart?.("task-background-state");
        taskSignal = options?.signal;
        return new Promise((resolve) => {
          finish = resolve;
        });
      },
    );
    const view = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    // 输入框在初始化期间也存在；等到本人会话真正加载并选中，再开始任务。
    expect(screen.queryByRole("button", { name: "会话 A" })).toBeNull();
    await act(async () => loadInitialSessions({ items: [a, b] }));
    const sessionA = await screen.findByRole("button", { name: "会话 A" });
    await screen.findByRole("button", { name: "会话 B" });
    await waitFor(() =>
      expect(sessionA.getAttribute("aria-current")).toBe("true"),
    );
    const stateOf = (title: string) =>
      screen
        .getByRole("button", { name: title })
        .querySelector("[data-task-state]")
        ?.getAttribute("data-task-state");
    expect(stateOf("会话 A")).toBe("completed");
    fireEvent.change(input, { target: { value: "分析这份课程资料" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(stateOf("会话 A")).toBe("running"));
    fireEvent.click(screen.getByRole("button", { name: "会话 B" }));
    await waitFor(() =>
      expect(
        view.container.querySelector(".ai-conversation-heading strong")
          ?.textContent,
      ).toBe("会话 B"),
    );
    expect(stateOf("会话 A")).toBe("running");
    expect(stateOf("会话 B")).toBe("completed");
    expect(taskSignal?.aborted).toBe(false);
    await act(async () => {
      finish({ ...completedResponse("A 的真实完成结果"), session: a });
    });
    await waitFor(() => expect(stateOf("会话 A")).toBe("completed"));
    expect(view.container.textContent).not.toContain("A 的真实完成结果");
    fireEvent.click(screen.getByRole("button", { name: "会话 A" }));
    await screen.findByText("A 的真实完成结果");
    expect(sendAiChatMessage).toHaveBeenCalledOnce();
    expect(resumeAiChatMessageTask).not.toHaveBeenCalled();
    expect(taskSignal?.aborted).toBe(false);
  });
  it("同一宿主切换会话时保留后台流式内容和最终结果，不中止或重新发送", async () => {
    let finish!: (
      result: Awaited<ReturnType<typeof sendAiChatMessage>>,
    ) => void;
    let pollSignal: AbortSignal | undefined;
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_s, _t, _m, _d, _p, _a, options) => {
        options?.onTaskStart?.("task-session-background");
        pollSignal = options?.pollSignal;
        return new Promise((resolve) => {
          finish = resolve;
        });
      },
    );
    vi.mocked(resumeAiChatMessageTask).mockImplementation(
      () => new Promise(() => undefined),
    );
    const a = completedResponse("").session;
    const b = { ...a, id: "session-b", title: "会话 B" };
    vi.mocked(getAiChatSession).mockImplementation(async (id) => ({
      ...(id === "session-b" ? b : a),
      messages:
        id === "session-b"
          ? []
          : [{ id: "server-user", role: "user", content: "分析这份课程资料" }],
      traces: [],
      active_task:
        id === "session-b"
          ? null
          : {
              id: "task-session-background",
              status: "running",
              user_message_id: "server-user",
              cancel_requested: false,
            },
    }));
    const view = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "分析这份课程资料" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledOnce());
    const emit = (delta: string) =>
      window.dispatchEvent(
        new CustomEvent("sjtu-ai-chat-stream", {
          detail: {
            type: "content_delta",
            session_id: "session-1",
            task_id: "task-session-background",
            delta,
          },
        }),
      );
    act(() => emit("第一段"));
    await waitFor(() =>
      expect(
        view.container.querySelector(".ai-message-assistant .ai-markdown")
          ?.textContent,
      ).toBe("第一段"),
    );
    view.rerender(
      <AIChatView
        onBack={vi.fn()}
        requestedSession={{ sessionId: "session-b", revision: 1 }}
      />,
    );
    await waitFor(() =>
      expect(
        view.container.querySelector(".ai-conversation-heading strong")
          ?.textContent,
      ).toBe("会话 B"),
    );
    act(() => emit("与后台后续内容"));
    expect(view.container.textContent).not.toContain("与后台后续内容");
    view.rerender(
      <AIChatView
        onBack={vi.fn()}
        requestedSession={{ sessionId: "session-1", revision: 2 }}
      />,
    );
    await waitFor(() =>
      expect(
        view.container.querySelector(".ai-message-assistant .ai-markdown")
          ?.textContent,
      ).toBe("第一段与后台后续内容"),
    );
    expect(pollSignal?.aborted).toBe(false);
    view.rerender(
      <AIChatView
        onBack={vi.fn()}
        requestedSession={{ sessionId: "session-b", revision: 3 }}
      />,
    );
    await waitFor(() =>
      expect(
        view.container.querySelector(".ai-conversation-heading strong")
          ?.textContent,
      ).toBe("会话 B"),
    );
    await act(async () => {
      finish(completedResponse("后台完成的最终分析"));
    });
    expect(view.container.textContent).not.toContain("后台完成的最终分析");
    view.rerender(
      <AIChatView
        onBack={vi.fn()}
        requestedSession={{ sessionId: "session-1", revision: 4 }}
      />,
    );
    await screen.findByText("后台完成的最终分析");
    expect(screen.queryByRole("button", { name: "停止本次任务" })).toBeNull();
    expect(sendAiChatMessage).toHaveBeenCalledOnce();
    expect(resumeAiChatMessageTask).not.toHaveBeenCalled();
    expect(screen.getAllByRole("article", { name: "你的消息" })).toHaveLength(
      1,
    );
  });

  it.each([true, false])(
    "状态未知后读取历史完成=%s时只在确认最终回答后清理旧流和未知状态",
    async (completed) => {
      let fail!: (reason: Error) => void;
      vi.mocked(sendAiChatMessage).mockImplementationOnce(
        (_s, _t, _m, _d, _p, _a, options) => {
          options?.onTaskStart?.("task-confirmed-history");
          return new Promise((_resolve, reject) => {
            fail = reject;
          });
        },
      );
      const failure = Object.assign(new Error("状态读取失败"), {
        category: "resume_unconfirmed",
      });
      vi.mocked(resumeAiChatMessageTask).mockRejectedValue(failure);
      const view = render(<AIChatView onBack={vi.fn()} />);
      const input = await screen.findByRole("textbox", { name: "输入问题" });
      fireEvent.change(input, { target: { value: "分析这份课程资料" } });
      fireEvent.keyDown(input, { key: "Enter" });
      await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledOnce());
      act(() =>
        window.dispatchEvent(
          new CustomEvent("sjtu-ai-chat-stream", {
            detail: {
              type: "content_delta",
              task_id: "task-confirmed-history",
              session_id: "session-1",
              delta: "已见的部分分析",
            },
          }),
        ),
      );
      await waitFor(() =>
        expect(
          view.container.querySelector(".ai-message-assistant .ai-markdown")
            ?.textContent,
        ).toBe("已见的部分分析"),
      );
      vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
      try {
        await act(async () => {
          fail(failure);
          await vi.advanceTimersByTimeAsync(4500);
        });
        expect(
          screen.getByRole("button", { name: "读取任务状态" }),
        ).toBeTruthy();
        const result = completedResponse("后台确认的最终答案");
        const user = { ...result.user_message, id: "confirmed-user" };
        vi.mocked(getAiChatSession).mockResolvedValue({
          ...result.session,
          active_task: null,
          messages: completed ? [user, result.assistant_message] : [user],
          traces: completed ? [result.trace] : [],
        });
        view.rerender(
          <AIChatView
            onBack={vi.fn()}
            requestedSession={{ sessionId: "session-1", revision: 1 }}
          />,
        );
        await act(async () => {
          await vi.advanceTimersByTimeAsync(0);
        });
        expect(getAiChatSession).toHaveBeenCalledWith("session-1");
        if (completed) {
          expect(
            screen.queryByRole("button", { name: "读取任务状态" }),
          ).toBeNull();
          expect(
            view.container.querySelectorAll(".ai-message-assistant"),
          ).toHaveLength(1);
          expect(
            view.container.querySelector(".ai-message-assistant .ai-markdown")
              ?.textContent,
          ).toBe("后台确认的最终答案");
          expect(view.container.textContent).not.toContain("已见的部分分析");
          expect(
            window.localStorage.getItem("ai-chat-running-task:session-1"),
          ).toBeNull();
        } else {
          expect(
            screen.getByRole("button", { name: "读取任务状态" }),
          ).toBeTruthy();
          expect(
            view.container.querySelector(".ai-message-assistant .ai-markdown")
              ?.textContent,
          ).toBe("已见的部分分析");
          expect(
            window.localStorage.getItem("ai-chat-running-task:session-1"),
          ).toContain("task-confirmed-history");
        }
        await act(async () => {
          await vi.advanceTimersByTimeAsync(15000);
        });
        expect(resumeAiChatMessageTask).toHaveBeenCalledTimes(3);
        expect(sendAiChatMessage).toHaveBeenCalledOnce();
        expect(input).toHaveProperty("value", "");
        view.unmount();
      } finally {
        vi.useRealTimers();
      }
    },
  );

  it("自动恢复最多三次后明确状态未知，手动只读取同一任务", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
    try {
      const failure = () =>
        Object.assign(new Error("状态读取失败"), {
          category: "resume_unconfirmed",
        });
      vi.mocked(sendAiChatMessage).mockImplementationOnce(
        async (_s, _t, _m, _d, _p, _a, options) => {
          options?.onTaskStart?.("task-owner-paused");
          throw failure();
        },
      );
      vi.mocked(resumeAiChatMessageTask).mockRejectedValue(failure());
      const view = render(<AIChatView onBack={vi.fn()} />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      const input = screen.getByRole("textbox", { name: "输入问题" });
      fireEvent.change(input, { target: { value: "有界状态读取" } });
      fireEvent.keyDown(input, { key: "Enter" });
      await act(async () => {
        await vi.advanceTimersByTimeAsync(4500);
      });
      expect(
        screen.getByText("暂时无法确认任务状态，已保留已有内容。"),
      ).toBeTruthy();
      expect(resumeAiChatMessageTask).toHaveBeenCalledTimes(3);
      expect(screen.queryByRole("button", { name: "停止本次任务" })).toBeNull();
      await act(async () => {
        await vi.advanceTimersByTimeAsync(15000);
      });
      expect(resumeAiChatMessageTask).toHaveBeenCalledTimes(3);
      fireEvent.change(input, { target: { value: "有界状态读取" } });
      fireEvent.keyDown(input, { key: "Enter" });
      expect(sendAiChatMessage).toHaveBeenCalledOnce();
      expect(input).toHaveProperty("value", "有界状态读取");
      fireEvent.click(screen.getByRole("button", { name: "读取任务状态" }));
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(resumeAiChatMessageTask).toHaveBeenCalledTimes(4);
      expect(resumeAiChatMessageTask).toHaveBeenLastCalledWith(
        "session-1",
        "task-owner-paused",
        expect.anything(),
      );
      await act(async () => {
        await vi.advanceTimersByTimeAsync(15000);
      });
      expect(resumeAiChatMessageTask).toHaveBeenCalledTimes(4);
      view.unmount();
    } finally {
      vi.useRealTimers();
    }
  });

  it("宿主恢复可见后消费新问题请求，同页请求按revision处理且不重复发送", async () => {
    const changed = vi.fn();
    const view = render(
      <AIChatView onBack={vi.fn()} onActiveSessionChange={changed} />,
    );
    await screen.findByRole("textbox", { name: "输入问题" });
    view.rerender(
      <AIChatView
        onBack={vi.fn()}
        visible={false}
        onActiveSessionChange={changed}
      />,
    );
    window.localStorage.setItem("ai-chat-new-session", "true");
    window.localStorage.setItem(
      "ai-chat-pending-prompt",
      "从课程页带来的新问题",
    );
    window.localStorage.setItem("ai-chat-auto-submit", "true");
    view.rerender(
      <AIChatView onBack={vi.fn()} visible onActiveSessionChange={changed} />,
    );
    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledOnce());
    expect(sendAiChatMessage).toHaveBeenLastCalledWith(
      expect.anything(),
      "从课程页带来的新问题",
      expect.anything(),
      expect.anything(),
      expect.anything(),
      undefined,
      expect.anything(),
    );
    window.localStorage.setItem("ai-chat-pending-prompt", "同页第二条问题");
    window.localStorage.setItem("ai-chat-auto-submit", "true");
    view.rerender(
      <AIChatView
        onBack={vi.fn()}
        visible
        requestRevision={1}
        onActiveSessionChange={changed}
      />,
    );
    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledTimes(2));
    view.rerender(
      <AIChatView
        onBack={vi.fn()}
        visible
        requestRevision={1}
        onActiveSessionChange={changed}
      />,
    );
    await act(async () => {});
    expect(sendAiChatMessage).toHaveBeenCalledTimes(2);
    expect(changed).toHaveBeenCalledWith(null);
    expect(changed).toHaveBeenCalledWith("session-1");
  });

  it.each(["技能配置", "MCP 服务", "工作区", "全部任务"])(
    "内部%s全页遮住聊天时不报告可见会话，返回后恢复报告",
    async (page) => {
      const result = completedResponse("现有会话的回答");
      vi.mocked(getAiChatSessions).mockResolvedValue({
        items: [result.session],
      });
      vi.mocked(getAiChatSession).mockResolvedValue({
        ...result.session,
        messages: [result.user_message, result.assistant_message],
        traces: [result.trace],
      });
      const changed = vi.fn();
      render(<AIChatView onBack={vi.fn()} onActiveSessionChange={changed} />);
      await screen.findByText("现有会话的回答");
      expect(changed).toHaveBeenLastCalledWith("session-1");
      changed.mockClear();
      fireEvent.click(screen.getByRole("button", { name: page }));
      await screen.findByRole("region", { name: page });
      await waitFor(() => expect(changed).toHaveBeenLastCalledWith(null));
      fireEvent.click(screen.getByRole("button", { name: "返回对话" }));
      await screen.findByText("现有会话的回答");
      await waitFor(() =>
        expect(changed).toHaveBeenLastCalledWith("session-1"),
      );
      expect(sendAiChatMessage).not.toHaveBeenCalled();
      expect(resumeAiChatMessageTask).not.toHaveBeenCalled();
    },
  );

  it.each(["requestedSession", "requestRevision"] as const)(
    "内部配置页通过%s成功返回指定对话并报告可见会话",
    async (path) => {
      const result = completedResponse("配置返回后的最终回答");
      const initial = { ...result.session, messages: [], traces: [] };
      const target = {
        ...result.session,
        id: "session-returned",
        messages: [result.user_message, result.assistant_message],
        traces: [result.trace],
      };
      vi.mocked(getAiChatSessions).mockResolvedValue({ items: [initial] });
      vi.mocked(getAiChatSession)
        .mockResolvedValueOnce(initial)
        .mockResolvedValueOnce(target);
      const changed = vi.fn();
      const view = render(
        <AIChatView onBack={vi.fn()} onActiveSessionChange={changed} />,
      );
      await screen.findByRole("textbox", { name: "输入问题" });
      fireEvent.click(screen.getByRole("button", { name: "技能配置" }));
      await screen.findByRole("region", { name: "技能配置" });
      await waitFor(() => expect(changed).toHaveBeenLastCalledWith(null));
      if (path === "requestRevision")
        window.localStorage.setItem("ai-chat-pending-session", target.id);
      view.rerender(
        <AIChatView
          onBack={vi.fn()}
          requestedSession={
            path === "requestedSession"
              ? { sessionId: target.id, revision: 1 }
              : undefined
          }
          requestRevision={path === "requestRevision" ? 1 : 0}
          onActiveSessionChange={changed}
        />,
      );
      await waitFor(() =>
        expect(screen.queryByRole("region", { name: "技能配置" })).toBeNull(),
      );
      const answer = await screen.findByText("配置返回后的最终回答");
      expect(answer.closest("[hidden]")).toBeNull();
      expect(screen.getByRole("textbox", { name: "输入问题" })).toBeTruthy();
      await waitFor(() => expect(changed).toHaveBeenLastCalledWith(target.id));
      expect(getAiChatSession).toHaveBeenCalledTimes(2);
      expect(sendAiChatMessage).not.toHaveBeenCalled();
      expect(resumeAiChatMessageTask).not.toHaveBeenCalled();
    },
  );

  it.each(["requestedSession", "requestRevision"] as const)(
    "内部配置页通过%s返回失败时保留页面并显示读取错误",
    async (path) => {
      const result = completedResponse("旧会话的回答");
      const initial = { ...result.session, messages: [], traces: [] };
      vi.mocked(getAiChatSessions).mockResolvedValue({ items: [initial] });
      vi.mocked(getAiChatSession)
        .mockResolvedValueOnce(initial)
        .mockRejectedValueOnce(new Error("指定对话暂时不可读取"));
      const changed = vi.fn();
      const view = render(
        <AIChatView onBack={vi.fn()} onActiveSessionChange={changed} />,
      );
      await screen.findByRole("textbox", { name: "输入问题" });
      fireEvent.click(screen.getByRole("button", { name: "技能配置" }));
      await screen.findByRole("region", { name: "技能配置" });
      await waitFor(() => expect(changed).toHaveBeenLastCalledWith(null));
      if (path === "requestRevision")
        window.localStorage.setItem(
          "ai-chat-pending-session",
          "session-return-failed",
        );
      view.rerender(
        <AIChatView
          onBack={vi.fn()}
          requestedSession={
            path === "requestedSession"
              ? { sessionId: "session-return-failed", revision: 1 }
              : undefined
          }
          requestRevision={path === "requestRevision" ? 1 : 0}
          onActiveSessionChange={changed}
        />,
      );
      const alert = await screen.findByRole("alert");
      expect(alert.textContent).toContain("指定对话暂时不可读取");
      expect(alert.closest("[hidden]")).toBeNull();
      expect(screen.getByRole("region", { name: "技能配置" })).toBeTruthy();
      expect(changed).toHaveBeenLastCalledWith(null);
      expect(getAiChatSession).toHaveBeenCalledTimes(2);
      expect(sendAiChatMessage).not.toHaveBeenCalled();
      expect(resumeAiChatMessageTask).not.toHaveBeenCalled();
    },
  );

  it("右侧辅助浏览器展开时聊天仍可见，继续报告当前会话", async () => {
    const result = completedResponse("聊天仍在浏览器旁可见");
    vi.mocked(getAiChatSessions).mockResolvedValue({ items: [result.session] });
    vi.mocked(getAiChatSession).mockResolvedValue({
      ...result.session,
      messages: [result.user_message, result.assistant_message],
      traces: [result.trace],
    });
    let reported: string | null = null;
    const changed = vi.fn((id: string | null) => {
      reported = id;
    });
    renderCampus(
      <AIChatView onBack={vi.fn()} onActiveSessionChange={changed} />,
    );
    await screen.findByText("聊天仍在浏览器旁可见");
    expect(reported).toBe("session-1");
    fireEvent.click(screen.getByRole("button", { name: "浏览器" }));
    await screen.findByRole("complementary", { name: "校园侧栏" });
    expect(reported).toBe("session-1");
    expect(screen.getByText("聊天仍在浏览器旁可见")).toBeTruthy();
    expect(sendAiChatMessage).not.toHaveBeenCalled();
    expect(resumeAiChatMessageTask).not.toHaveBeenCalled();
  });

  it("提醒请求只切到指定会话，不恢复或重发原消息", async () => {
    const result = completedResponse("指定会话的回答");
    vi.mocked(getAiChatSession).mockResolvedValue({
      ...result.session,
      id: "session-requested",
      messages: [result.assistant_message],
      traces: [result.trace],
    });
    const changed = vi.fn();
    const view = render(
      <AIChatView onBack={vi.fn()} onActiveSessionChange={changed} />,
    );
    await screen.findByRole("textbox", { name: "输入问题" });
    view.rerender(
      <AIChatView
        onBack={vi.fn()}
        requestedSession={{ sessionId: "session-requested", revision: 1 }}
        onActiveSessionChange={changed}
      />,
    );
    await screen.findByText("指定会话的回答");
    expect(getAiChatSession).toHaveBeenCalledWith("session-requested");
    expect(changed).toHaveBeenCalledWith("session-requested");
    expect(sendAiChatMessage).not.toHaveBeenCalled();
    expect(resumeAiChatMessageTask).not.toHaveBeenCalled();
  });

  it("历史最后一条只有用户消息时提示暂无回复，执行记录入口不发送或恢复请求", async () => {
    const result = completedResponse("");
    vi.mocked(getAiChatSessions).mockResolvedValue({ items: [result.session] });
    vi.mocked(getAiChatSession).mockResolvedValue({
      ...result.session,
      messages: [{ ...result.user_message, model: "deepseek-chat" }],
      traces: [],
    });
    const { container } = render(<AIChatView onBack={vi.fn()} />);
    await screen.findByText("这条消息暂无回复。");
    expect(screen.getAllByRole("article", { name: "你的消息" })).toHaveLength(
      1,
    );
    expect(container.querySelector(".ai-message-assistant")).toBeNull();
    expect(screen.getByRole("textbox", { name: "输入问题" })).toHaveProperty(
      "value",
      "",
    );
    fireEvent.click(screen.getByRole("button", { name: "查看执行记录" }));
    await waitFor(() =>
      expect(
        screen
          .getByRole("tab", { name: "执行轨迹" })
          .getAttribute("aria-selected"),
      ).toBe("true"),
    );
    expect(sendAiChatMessage).not.toHaveBeenCalled();
    expect(resumeAiChatMessageTask).not.toHaveBeenCalled();
    expect(createAiChatSession).not.toHaveBeenCalled();
  });

  it("历史用户消息仍有运行任务时不提示暂无回复", async () => {
    const result = completedResponse("");
    vi.mocked(getAiChatSessions).mockResolvedValue({ items: [result.session] });
    vi.mocked(getAiChatSession).mockResolvedValue({
      ...result.session,
      messages: [result.user_message],
      traces: [],
      active_task: {
        id: "task-history-running",
        status: "running",
        user_message_id: result.user_message.id,
        cancel_requested: false,
      },
    });
    vi.mocked(resumeAiChatMessageTask).mockImplementationOnce(
      () => new Promise(() => undefined),
    );
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByRole("button", { name: "停止本次任务" });
    expect(screen.queryByText("这条消息暂无回复。")).toBeNull();
    expect(screen.queryByRole("button", { name: "查看执行记录" })).toBeNull();
    expect(sendAiChatMessage).not.toHaveBeenCalled();
  });

  it("历史用户消息已有完成结果异常提示时不重复提示暂无回复", async () => {
    const result = completedResponse("");
    window.localStorage.setItem(
      "ai-chat-completed-results",
      JSON.stringify([
        { sessionId: result.session.id, taskId: "task-history-completed" },
      ]),
    );
    vi.mocked(getAiChatSessions).mockResolvedValue({ items: [result.session] });
    vi.mocked(getAiChatSession).mockResolvedValue({
      ...result.session,
      messages: [result.user_message],
      traces: [],
    });
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByRole("button", { name: "读取结果" });
    expect(screen.queryByText("这条消息暂无回复。")).toBeNull();
    expect(sendAiChatMessage).not.toHaveBeenCalled();
    expect(resumeAiChatMessageTask).not.toHaveBeenCalled();
  });

  it("历史用户消息已有错误提示时不重复提示暂无回复", async () => {
    const result = completedResponse("");
    vi.mocked(getAiChatSessions).mockResolvedValue({ items: [result.session] });
    vi.mocked(getAiChatSession).mockResolvedValue({
      ...result.session,
      messages: [result.user_message],
      traces: [],
    });
    vi.mocked(getSettings).mockRejectedValueOnce(new Error("设置暂时不可读取"));
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByText("设置读取失败：设置暂时不可读取");
    await screen.findByRole("article", { name: "你的消息" });
    expect(screen.queryByText("这条消息暂无回复。")).toBeNull();
    expect(sendAiChatMessage).not.toHaveBeenCalled();
    expect(resumeAiChatMessageTask).not.toHaveBeenCalled();
  });
  it("完成结果正文为空时保留同任务已显示的流式正文和执行记录", async () => {
    let finish!: (
      result: Awaited<ReturnType<typeof sendAiChatMessage>>,
    ) => void;
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_s, _t, _m, _d, _p, _a, options) => {
        options?.onTaskStart?.("task-completed-stream");
        return new Promise((resolve) => {
          finish = resolve;
        });
      },
    );
    const { container } = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "分析这份课程资料" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledOnce());
    act(() => {
      window.dispatchEvent(
        new CustomEvent("sjtu-ai-chat-stream", {
          detail: {
            type: "content_delta",
            session_id: "session-1",
            task_id: "task-completed-stream",
            delta: "已经读取的资料结论",
          },
        }),
      );
    });
    await waitFor(() =>
      expect(
        container.querySelector(".ai-message-assistant .ai-markdown")
          ?.textContent,
      ).toBe("已经读取的资料结论"),
    );
    await act(async () => {
      finish(completedResponse(""));
    });
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "停止本次任务" })).toBeNull(),
    );
    expect(
      container.querySelector(".ai-message-assistant .ai-markdown")
        ?.textContent,
    ).toBe("已经读取的资料结论");
    expect(screen.getByRole("button", { name: "读取结果" })).toBeTruthy();
    expect(
      container
        .querySelector("[data-completed-task-id]")
        ?.getAttribute("data-completed-task-id"),
    ).toBe("task-completed-stream");
    expect(screen.getAllByText("检索截止日期").length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: "重试本次" })).toBeNull();
    expect(sendAiChatMessage).toHaveBeenCalledOnce();
  });

  it.each(["", " \n "])(
    "完成结果正文为%s时只读取同一任务，不重发原问题或附件",
    async (content) => {
      vi.mocked(sendAiChatMessage).mockImplementationOnce(
        async (_s, _t, _m, _d, _p, _a, options) => {
          options?.onTaskStart?.("task-empty-result");
          return completedResponse(content);
        },
      );
      vi.mocked(resumeAiChatMessageTask)
        .mockRejectedValueOnce(new Error("结果暂时不可读取"))
        .mockResolvedValueOnce(completedResponse("已读取本次完成结果"));
      vi.mocked(pickAiAttachment).mockResolvedValueOnce({
        cancelled: false,
        attachment: completedResponse("").user_message.attachments[0],
      });
      render(<AIChatView onBack={vi.fn()} />);
      const input = await screen.findByRole("textbox", { name: "输入问题" });
      fireEvent.click(screen.getByRole("button", { name: "唤起技能与工具" }));
      fireEvent.click(screen.getByRole("menuitem", { name: "添加本地文件" }));
      await screen.findByText("课程资料.docx");
      fireEvent.change(input, { target: { value: "分析这份课程资料" } });
      fireEvent.keyDown(input, { key: "Enter" });
      const read = await screen.findByRole("button", { name: "读取结果" });
      await waitFor(() => expect(read.hasAttribute("disabled")).toBe(false));
      expect(screen.queryByRole("button", { name: "重试本次" })).toBeNull();
      expect(input).toHaveProperty("value", "");
      fireEvent.change(input, { target: { value: "分析这份课程资料" } });
      fireEvent.keyDown(input, { key: "Enter" });
      await act(async () => {});
      expect(sendAiChatMessage).toHaveBeenCalledOnce();
      expect(input).toHaveProperty("value", "分析这份课程资料");
      fireEvent.click(read);
      await screen.findByText("完成结果读取失败：结果暂时不可读取");
      expect(screen.queryByRole("button", { name: "重试本次" })).toBeNull();
      fireEvent.click(screen.getByRole("button", { name: "读取结果" }));
      await screen.findByText("已读取本次完成结果");
      expect(
        screen.queryByText("完成结果读取失败：结果暂时不可读取"),
      ).toBeNull();
      expect(resumeAiChatMessageTask).toHaveBeenCalledWith(
        "session-1",
        "task-empty-result",
        expect.anything(),
      );
      expect(sendAiChatMessage).toHaveBeenCalledOnce();
      expect(createAiChatSession).toHaveBeenCalledOnce();
      expect(screen.getAllByRole("article", { name: "你的消息" })).toHaveLength(
        1,
      );
      expect(screen.queryByRole("button", { name: "读取结果" })).toBeNull();
    },
  );

  it("完成数据缺少用户消息、会话和轨迹时保留界面与同任务读取入口", async () => {
    let finish!: (result: unknown) => void;
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_s, _t, _m, _d, _p, _a, options) => {
        options?.onTaskStart?.("task-missing-result");
        return new Promise((resolve) => {
          finish = resolve;
        }) as never;
      },
    );
    render(
      <ChatErrorBoundary>
        <AIChatView onBack={vi.fn()} />
      </ChatErrorBoundary>,
    );
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "分析这份课程资料" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledOnce());
    act(() => {
      window.dispatchEvent(
        new CustomEvent("sjtu-ai-chat-stream", {
          detail: {
            type: "tool",
            session_id: "session-1",
            task_id: "task-missing-result",
            run: trace.tool_runs[0],
          },
        }),
      );
    });
    await act(async () => {
      finish({
        assistant_message: completedResponse("已有回答").assistant_message,
      });
    });
    expect(
      await screen.findByRole("button", { name: "读取结果" }),
    ).toBeTruthy();
    expect(screen.queryByText("聊天界面崩溃")).toBeNull();
    expect(screen.getByRole("textbox", { name: "输入问题" })).toHaveProperty(
      "value",
      "",
    );
    expect(screen.getByRole("article", { name: "你的消息" })).toBeTruthy();
    expect(screen.getAllByText("检索截止日期").length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: "重试本次" })).toBeNull();
    expect(sendAiChatMessage).toHaveBeenCalledOnce();
  });

  it("完成结果异常后可以发送新问题并解除旧结果提示", async () => {
    vi.mocked(sendAiChatMessage)
      .mockImplementationOnce(async (_s, _t, _m, _d, _p, _a, options) => {
        options?.onTaskStart?.("task-new-question");
        return completedResponse("");
      })
      .mockResolvedValueOnce({
        ...completedResponse("新问题的回答"),
        user_message: {
          ...completedResponse("").user_message,
          id: "new-user",
          content: "再列出本周作业",
        },
        assistant_message: {
          ...completedResponse("新问题的回答").assistant_message,
          id: "new-answer",
        },
      });
    render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "分析这份课程资料" } });
    fireEvent.keyDown(input, { key: "Enter" });
    const read = await screen.findByRole("button", { name: "读取结果" });
    await waitFor(() => expect(read.hasAttribute("disabled")).toBe(false));
    fireEvent.change(input, { target: { value: "再列出本周作业" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await screen.findByText("新问题的回答");
    expect(sendAiChatMessage).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("button", { name: "读取结果" })).toBeNull();
    expect(window.localStorage.getItem("ai-chat-completed-results")).toBeNull();
  });

  it("缺整个完成结果时保留已见正文和任务，不恢复原问题或附件", async () => {
    let fail!: (reason: Error) => void;
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_s, _t, _m, _d, _p, _a, options) => {
        options?.onTaskStart?.("task-no-chat-result");
        return new Promise((_resolve, reject) => {
          fail = reject;
        });
      },
    );
    const { container } = render(
      <ChatErrorBoundary>
        <AIChatView onBack={vi.fn()} />
      </ChatErrorBoundary>,
    );
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "分析这份课程资料" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledOnce());
    act(() =>
      window.dispatchEvent(
        new CustomEvent("sjtu-ai-chat-stream", {
          detail: {
            type: "content_delta",
            session_id: "session-1",
            task_id: "task-no-chat-result",
            delta: "已见资料摘要",
          },
        }),
      ),
    );
    await act(async () =>
      fail(
        Object.assign(new Error("完成结果不可读取"), {
          category: "completed_result_unavailable",
          retryable: false,
          task_id: "task-no-chat-result",
        }),
      ),
    );
    await screen.findByRole("button", { name: "读取结果" });
    expect(
      container.querySelector(".ai-message-assistant .ai-markdown")
        ?.textContent,
    ).toBe("已见资料摘要");
    expect(
      container
        .querySelector("[data-completed-task-id]")
        ?.getAttribute("data-completed-task-id"),
    ).toBe("task-no-chat-result");
    expect(input).toHaveProperty("value", "");
    expect(screen.queryByRole("button", { name: "重试本次" })).toBeNull();
    expect(screen.queryByText("聊天界面崩溃")).toBeNull();
  });

  it("完成提示存储配额异常时仍保留同任务读取且不会自动重连", async () => {
    const setItem = Storage.prototype.setItem;
    const storage = vi
      .spyOn(Storage.prototype, "setItem")
      .mockImplementation(function (this: Storage, key, value) {
        if (key === "ai-chat-completed-results")
          throw new DOMException("存储已满", "QuotaExceededError");
        setItem.call(this, key, value);
      });
    try {
      vi.mocked(sendAiChatMessage).mockImplementationOnce(
        async (_s, _t, _m, _d, _p, _a, options) => {
          options?.onTaskStart?.("task-quota-result");
          return completedResponse("");
        },
      );
      render(
        <ChatErrorBoundary>
          <AIChatView onBack={vi.fn()} />
        </ChatErrorBoundary>,
      );
      const input = await screen.findByRole("textbox", { name: "输入问题" });
      fireEvent.change(input, { target: { value: "分析这份课程资料" } });
      fireEvent.keyDown(input, { key: "Enter" });
      const read = await screen.findByRole("button", { name: "读取结果" });
      await waitFor(() => expect(read.hasAttribute("disabled")).toBe(false));
      await act(async () => {});
      expect(resumeAiChatMessageTask).not.toHaveBeenCalled();
      expect(
        window.localStorage.getItem("ai-chat-running-task:session-1"),
      ).toContain("task-quota-result");
      expect(screen.queryByText("聊天界面崩溃")).toBeNull();
      expect(input).toHaveProperty("value", "");
    } finally {
      storage.mockRestore();
    }
  });

  it("完成结果异常跨页面恢复时保留任务标识，只在点击后读取同一结果", async () => {
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      async (_s, _t, _m, _d, _p, _a, options) => {
        options?.onTaskStart?.("task-retained-result");
        return completedResponse("");
      },
    );
    const first = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "分析这份课程资料" } });
    fireEvent.keyDown(input, { key: "Enter" });
    const read = await screen.findByRole("button", { name: "读取结果" });
    await waitFor(() => expect(read.hasAttribute("disabled")).toBe(false));
    expect(
      JSON.parse(window.localStorage.getItem("ai-chat-completed-results")!),
    ).toEqual([{ sessionId: "session-1", taskId: "task-retained-result" }]);
    first.unmount();
    const result = completedResponse("");
    vi.mocked(getAiChatSessions).mockResolvedValue({ items: [result.session] });
    vi.mocked(getAiChatSession).mockResolvedValue({
      ...result.session,
      messages: [result.user_message, result.assistant_message],
      traces: [result.trace],
    });
    vi.mocked(resumeAiChatMessageTask).mockResolvedValueOnce(
      completedResponse("跨页面读取结果"),
    );
    const second = render(<AIChatView onBack={vi.fn()} />);
    const restored = await screen.findByRole("button", { name: "读取结果" });
    await waitFor(() => expect(restored.hasAttribute("disabled")).toBe(false));
    expect(
      second.container
        .querySelector("[data-completed-task-id]")
        ?.getAttribute("data-completed-task-id"),
    ).toBe("task-retained-result");
    expect(resumeAiChatMessageTask).not.toHaveBeenCalled();
    expect(sendAiChatMessage).toHaveBeenCalledOnce();
    fireEvent.click(restored);
    await screen.findByText("跨页面读取结果");
    expect(resumeAiChatMessageTask).toHaveBeenCalledWith(
      "session-1",
      "task-retained-result",
      expect.anything(),
    );
    expect(sendAiChatMessage).toHaveBeenCalledOnce();
  });

  it("完成回答后列表刷新失败只提示刷新错误，不恢复发送草稿或允许重发", async () => {
    vi.mocked(getAiChatSessions)
      .mockResolvedValueOnce({ items: [] })
      .mockResolvedValueOnce({ items: [] })
      .mockRejectedValueOnce(new Error("会话列表暂时不可读取"));
    vi.mocked(sendAiChatMessage).mockResolvedValueOnce(
      completedResponse("资料分析已完成"),
    );
    render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "分析这份课程资料" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await screen.findByText("资料分析已完成");
    await screen.findByText(
      "回复已完成，但对话列表刷新失败：会话列表暂时不可读取",
    );
    expect(input).toHaveProperty("value", "");
    expect(screen.queryByRole("button", { name: "重试本次" })).toBeNull();
    expect(screen.getAllByRole("article", { name: "你的消息" })).toHaveLength(
      1,
    );
    expect(sendAiChatMessage).toHaveBeenCalledOnce();
    expect(resumeAiChatMessageTask).not.toHaveBeenCalled();
  });

  it.each(["汉", "😀"])(
    "自动提交入口超过4000个%s码点时保留草稿且不创建任务",
    async (character) => {
      const content = character.repeat(4001);
      window.localStorage.setItem("ai-chat-pending-prompt", content);
      window.localStorage.setItem("ai-chat-auto-submit", "true");
      render(<AIChatView onBack={vi.fn()} />);
      await screen.findByText("超出 1 字，请精简或添加为附件");
      await act(async () => {});
      expect(screen.getByRole("textbox", { name: "输入问题" })).toHaveProperty(
        "value",
        content,
      );
      expect(createAiChatSession).not.toHaveBeenCalled();
      expect(sendAiChatMessage).not.toHaveBeenCalled();
    },
  );

  it("自动提交入口允许4000个emoji码点，不按UTF16长度误拒绝", async () => {
    const content = "😀".repeat(4000);
    window.localStorage.setItem("ai-chat-pending-prompt", content);
    window.localStorage.setItem("ai-chat-auto-submit", "true");
    render(<AIChatView onBack={vi.fn()} />);
    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledOnce());
    expect(sendAiChatMessage).toHaveBeenCalledWith(
      "session-1",
      content,
      "auto",
      "standard",
      "general",
      undefined,
      expect.anything(),
    );
  });

  it("页面任务缓存丢失时从后台绑定恢复，且不重复发送用户消息", async () => {
    window.localStorage.setItem("ai-chat-last-active", "session-recover");
    vi.mocked(getAiChatSessions).mockResolvedValue({
      items: [
        {
          id: "session-recover",
          title: "后台问卷",
          model: "auto",
          thinking_depth: "standard",
          preset_id: "general",
        },
      ],
    });
    vi.mocked(getAiChatSession).mockResolvedValue({
      id: "session-recover",
      title: "后台问卷",
      model: "auto",
      thinking_depth: "standard",
      preset_id: "general",
      active_task: {
        id: "task-server",
        status: "running",
        user_message_id: "42",
        cancel_requested: false,
      },
      messages: [{ id: "42", role: "user", content: "恢复后台问卷设置" }],
      traces: [],
    });
    vi.mocked(resumeAiChatMessageTask).mockImplementationOnce(
      () => new Promise(() => undefined),
    );
    render(<AIChatView onBack={vi.fn()} />);
    await waitFor(() =>
      expect(resumeAiChatMessageTask).toHaveBeenCalledWith(
        "session-recover",
        "task-server",
        expect.anything(),
      ),
    );
    expect(
      await screen.findByRole("button", { name: "停止本次任务" }),
    ).toBeTruthy();
    expect(screen.getAllByText("恢复后台问卷设置")).toHaveLength(1);
    expect(sendAiChatMessage).not.toHaveBeenCalled();
  });

  it("开始任务的响应在退出后才返回时，新页面自动接管", async () => {
    let taskStarted: ((id: string) => void) | undefined;
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_session, _content, _model, _depth, _preset, _attachments, options) => {
        taskStarted = options?.onTaskStart;
        return new Promise(() => undefined);
      },
    );
    const first = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "延迟开始的后台任务" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(taskStarted).toBeDefined());
    first.unmount();
    vi.mocked(getAiChatSessions).mockResolvedValue({
      items: [
        {
          id: "session-1",
          title: "后台任务",
          model: "auto",
          thinking_depth: "standard",
          preset_id: "general",
        },
      ],
    });
    vi.mocked(getAiChatSession).mockResolvedValue({
      id: "session-1",
      title: "后台任务",
      model: "auto",
      thinking_depth: "standard",
      preset_id: "general",
      messages: [],
      traces: [],
    });
    vi.mocked(resumeAiChatMessageTask).mockImplementationOnce(
      () => new Promise(() => undefined),
    );
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByRole("textbox", { name: "输入问题" });
    taskStarted?.("late-task");
    await waitFor(() =>
      expect(resumeAiChatMessageTask).toHaveBeenCalledWith(
        "session-1",
        "late-task",
        expect.anything(),
      ),
    );
    expect(sendAiChatMessage).toHaveBeenCalledTimes(1);
  });

  it("敏感消息在任务重试记录持久化之前已在本地脱敏", async () => {
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_session, _content, _model, _depth, _preset, _attachments, options) => {
        options?.onTaskStart?.("task-masked");
        return new Promise(() => undefined);
      },
    );
    render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, {
      target: {
        value:
          "把 AI 模型接口改成 https://example.invalid/v1，Key 改成 synthetic-frontend-private-value",
      },
    });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() =>
      expect(
        window.localStorage.getItem("ai-chat-running-task:session-1"),
      ).toContain("[masked_config_"),
    );
    expect(
      window.localStorage.getItem("ai-chat-running-task:session-1"),
    ).not.toContain("synthetic-frontend-private-value");
    expect(vi.mocked(sendAiChatMessage).mock.calls.at(-1)?.[1]).not.toContain(
      "synthetic-frontend-private-value",
    );
    expect(maskAiConfigInput).toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: "输入敏感配置" })).toBeNull();
  });
  it("loads presets and presents the workspace as a learning-data agent", async () => {
    render(<AIChatView onBack={vi.fn()} />);

    expect(
      await screen.findByRole("heading", {
        name: "今天想一起完成什么？",
      }),
    ).toBeTruthy();
    expect(createAiChatSession).not.toHaveBeenCalled();
    expect(
      screen.getByRole("button", { name: "当前 Agent：学习数据 Agent" }),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "MCP 服务" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "技能配置" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "模型：自动" }).textContent).toBe(
      "自动",
    );
    fireEvent.click(screen.getByRole("button", { name: "模型：自动" }));
    expect(screen.getByRole("listbox", { name: "推理强度" })).toBeTruthy();
  });

  it("opens a recent session selected from the workbench sidebar", async () => {
    window.localStorage.setItem("ai-chat-pending-session", "session-target");
    vi.mocked(getAiChatSessions).mockResolvedValueOnce({
      items: [
        {
          id: "session-recent",
          title: "最近对话",
          model: "auto",
          thinking_depth: "standard",
          preset_id: "general",
        },
      ],
    });
    vi.mocked(getAiChatSession).mockResolvedValueOnce({
      id: "session-target",
      title: "指定对话",
      model: "auto",
      thinking_depth: "standard",
      preset_id: "general",
      messages: [],
      traces: [],
    });

    render(<AIChatView onBack={vi.fn()} />);

    await waitFor(() =>
      expect(getAiChatSession).toHaveBeenCalledWith("session-target"),
    );
    expect(window.localStorage.getItem("ai-chat-pending-session")).toBeNull();
  });

  it("keeps the last clicked session when earlier loads resolve later", async () => {
    const session = (id: string, title: string) => ({
      id,
      title,
      model: "auto",
      thinking_depth: "standard" as const,
      preset_id: "general",
      messages: [],
      traces: [],
    });
    vi.mocked(getAiChatSessions).mockResolvedValueOnce({
      items: [
        {
          id: "session-a",
          title: "会话 A",
          model: "auto",
          thinking_depth: "standard",
          preset_id: "general",
        },
        {
          id: "session-b",
          title: "会话 B",
          model: "auto",
          thinking_depth: "standard",
          preset_id: "general",
        },
      ],
    });
    vi.mocked(getAiChatSession).mockResolvedValueOnce(
      session("session-a", "会话 A"),
    );
    let resolveA!: (value: ReturnType<typeof session>) => void;
    let resolveB!: (value: ReturnType<typeof session>) => void;
    vi.mocked(getAiChatSession)
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveB = resolve;
          }),
      )
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveA = resolve;
          }),
      );
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByRole("button", { name: "会话 A" });
    fireEvent.click(screen.getByRole("button", { name: "会话 B" }));
    fireEvent.click(screen.getByRole("button", { name: "会话 A" }));
    resolveA(session("session-a", "会话 A"));
    await waitFor(() =>
      expect(
        document.querySelector(".ai-history-item.active button")?.textContent,
      ).toBe("会话 A"),
    );
    resolveB(session("session-b", "会话 B"));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(
      screen
        .getByRole("button", { name: "会话 A" })
        .getAttribute("aria-current"),
    ).toBe("true");
  });

  it("moves focus to the visible composer after deleting the active session", async () => {
    const originalConfirm = window.confirm;
    window.confirm = vi.fn(() => true);
    const first = {
      id: "session-a",
      title: "会话 A",
      model: "auto",
      thinking_depth: "standard" as const,
      preset_id: "general",
      messages: [],
      traces: [],
    };
    const second = { ...first, id: "session-b", title: "会话 B" };
    vi.mocked(getAiChatSessions)
      .mockResolvedValueOnce({ items: [first, second] })
      .mockResolvedValueOnce({ items: [second] });
    vi.mocked(getAiChatSession)
      .mockResolvedValueOnce(first)
      .mockResolvedValueOnce(second);

    try {
      render(<AIChatView onBack={vi.fn()} />);
      const input = await screen.findByRole("textbox", { name: "输入问题" });
      fireEvent.click(
        await screen.findByRole("button", { name: "删除对话：会话 A" }),
      );

      await waitFor(() => expect(document.activeElement).toBe(input));
    } finally {
      window.confirm = originalConfirm;
    }
  });

  it("does not auto-send a pending prompt into a fallback session", async () => {
    window.localStorage.setItem("ai-chat-pending-session", "missing-session");
    window.localStorage.setItem("ai-chat-pending-prompt", "继续刚才的对话");
    window.localStorage.setItem("ai-chat-auto-submit", "true");
    vi.mocked(getAiChatSessions).mockResolvedValueOnce({
      items: [
        {
          id: "session-fallback",
          title: "最近对话",
          model: "auto",
          thinking_depth: "standard",
          preset_id: "general",
        },
      ],
    });
    vi.mocked(getAiChatSession)
      .mockRejectedValueOnce(new Error("会话不存在"))
      .mockResolvedValueOnce({
        id: "session-fallback",
        title: "最近对话",
        model: "auto",
        thinking_depth: "standard",
        preset_id: "general",
        messages: [],
        traces: [],
      });

    render(<AIChatView onBack={vi.fn()} />);
    expect(
      await screen.findByText(
        "指定的对话无法读取，已打开最近对话；请确认后再发送消息。",
        { exact: false },
      ),
    ).toBeTruthy();
    expect(screen.getByRole("textbox", { name: "输入问题" })).toHaveProperty(
      "value",
      "继续刚才的对话",
    );
    expect(sendAiChatMessage).not.toHaveBeenCalled();
  });

  it("creates a fresh session when requested from the sidebar", async () => {
    window.localStorage.setItem("ai-chat-new-session", "true");
    vi.mocked(getAiChatSessions).mockResolvedValueOnce({
      items: [
        {
          id: "session-recent",
          title: "最近对话",
          model: "auto",
          thinking_depth: "standard",
          preset_id: "general",
        },
      ],
    });

    render(<AIChatView onBack={vi.fn()} />);

    await screen.findByText("今天想一起完成什么？");
    expect(createAiChatSession).not.toHaveBeenCalled();
    expect(window.localStorage.getItem("ai-chat-new-session")).toBeNull();
  });

  it("automatically sends a prompt submitted from the workbench sidebar", async () => {
    window.localStorage.setItem("ai-chat-pending-prompt", "帮我梳理本周作业");
    window.localStorage.setItem("ai-chat-auto-submit", "true");

    render(<AIChatView onBack={vi.fn()} />);

    await waitFor(() =>
      expect(sendAiChatMessage).toHaveBeenCalledWith(
        "session-1",
        "帮我梳理本周作业",
        "auto",
        "standard",
        "general",
        undefined,
        expect.objectContaining({ signal: expect.any(AbortSignal) }),
      ),
    );
    expect(window.localStorage.getItem("ai-chat-auto-submit")).toBeNull();
  });

  it("requests soft cancellation from the composer while a task is running", async () => {
    let signal: AbortSignal | undefined;
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_session, _content, _model, _depth, _preset, _attachments, options) => {
        signal = options?.signal;
        return new Promise(() => undefined);
      },
    );
    render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "检查本周任务" } });
    fireEvent.keyDown(input, { key: "Enter" });
    const stop = await screen.findByRole("button", { name: "停止本次任务" });
    expect(signal?.aborted).toBe(false);
    fireEvent.click(stop);
    expect(signal?.aborted).toBe(true);
    expect(
      screen.getByRole("button", { name: "正在停止本次任务" }),
    ).toHaveProperty("disabled", true);
    expect(
      screen.getByRole("button", { name: "正在停止本次任务" }),
    ).toBeTruthy();
  });

  it("detaches on unmount and resumes the same task before allowing another send", async () => {
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_session, _content, _model, _depth, _preset, _attachments, options) => {
        options?.onTaskStart?.("task-reconnect");
        return new Promise((_resolve, reject) => {
          options?.pollSignal?.addEventListener(
            "abort",
            () =>
              reject(
                Object.assign(new Error("detached"), {
                  category: "detached",
                  retryable: false,
                }),
              ),
            { once: true },
          );
        });
      },
    );
    vi.mocked(resumeAiChatMessageTask).mockImplementationOnce(
      () => new Promise(() => undefined),
    );

    const first = render(<AIChatView onBack={vi.fn()} />);
    const firstInput = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(firstInput, { target: { value: "继续后台检索" } });
    fireEvent.keyDown(firstInput, { key: "Enter" });
    await waitFor(() =>
      expect(
        window.localStorage.getItem("ai-chat-running-task:session-1"),
      ).toContain("task-reconnect"),
    );
    first.unmount();
    vi.mocked(getAiChatSessions).mockResolvedValue({
      items: [
        {
          id: "session-1",
          title: "后台对话",
          model: "auto",
          thinking_depth: "standard",
          preset_id: "general",
        },
      ],
    });
    vi.mocked(getAiChatSession).mockResolvedValue({
      id: "session-1",
      title: "后台对话",
      model: "auto",
      thinking_depth: "standard",
      preset_id: "general",
      messages: [],
      traces: [],
    });

    render(<AIChatView onBack={vi.fn()} />);
    await waitFor(() =>
      expect(resumeAiChatMessageTask).toHaveBeenCalledWith(
        "session-1",
        "task-reconnect",
        expect.objectContaining({
          signal: expect.any(AbortSignal),
          pollSignal: expect.any(AbortSignal),
        }),
      ),
    );
    expect(
      await screen.findByRole("button", { name: "停止本次任务" }),
    ).toBeTruthy();
    expect(sendAiChatMessage).toHaveBeenCalledTimes(1);
  });

  it("keeps a task resumable when cancellation cannot be confirmed", async () => {
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_session, _content, _model, _depth, _preset, _attachments, options) => {
        options?.onTaskStart?.("task-cancel-unconfirmed");
        return Promise.reject(
          Object.assign(new Error("停止请求超时"), {
            category: "cancel_unconfirmed",
            retryable: true,
          }),
        );
      },
    );
    vi.mocked(resumeAiChatMessageTask).mockImplementationOnce(
      () => new Promise(() => undefined),
    );

    render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "保留仍在运行的任务" } });
    fireEvent.keyDown(input, { key: "Enter" });

    await waitFor(() =>
      expect(
        window.localStorage.getItem("ai-chat-running-task:session-1"),
      ).toContain("task-cancel-unconfirmed"),
    );
    expect(screen.getAllByText("保留仍在运行的任务")[0]).toBeTruthy();
    expect(screen.queryByText("停止请求超时")).toBeNull();
    await waitFor(() =>
      expect(resumeAiChatMessageTask).toHaveBeenCalledWith(
        "session-1",
        "task-cancel-unconfirmed",
        expect.objectContaining({
          signal: expect.any(AbortSignal),
          pollSignal: expect.any(AbortSignal),
        }),
      ),
    );
    expect(
      window.localStorage.getItem("ai-chat-running-task:session-1"),
    ).toContain("task-cancel-unconfirmed");
  });

  it("keeps a steering request in the same task while cancellation remains unconfirmed", async () => {
    let rejectFirst: ((reason: Error) => void) | undefined;
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_session, _content, _model, _depth, _preset, _attachments, options) => {
        options?.onTaskStart?.("task-first");
        return new Promise((_resolve, reject) => {
          rejectFirst = reject;
        });
      },
    );
    vi.mocked(resumeAiChatMessageTask).mockImplementationOnce(
      (_session, _task, options) => {
        void options?.signal;
        return new Promise(() => undefined);
      },
    );

    render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "第一项" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await screen.findByText("请求已发送，正在等待 Agent 返回");

    fireEvent.change(input, { target: { value: "第二项" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(steerAiChatTask).toHaveBeenCalledTimes(1));

    rejectFirst?.(
      Object.assign(new Error("停止请求超时"), {
        category: "cancel_unconfirmed",
        retryable: true,
      }),
    );

    await waitFor(() =>
      expect(resumeAiChatMessageTask).toHaveBeenCalledWith(
        "session-1",
        "task-first",
        expect.objectContaining({ signal: expect.any(AbortSignal) }),
      ),
    );
    expect(sendAiChatMessage).toHaveBeenCalledTimes(1);
  });

  it("shows tool activity as soon as a streaming tool event arrives", async () => {
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      () => new Promise(() => undefined),
    );
    render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "查课程截止日期" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await screen.findByRole("button", { name: "停止本次任务" });
    window.dispatchEvent(
      new CustomEvent("sjtu-ai-chat-stream", {
        detail: {
          type: "start",
          session_id: "session-1",
          task_id: "task-live",
        },
      }),
    );
    window.dispatchEvent(
      new CustomEvent("sjtu-ai-chat-stream", {
        detail: {
          type: "tool",
          session_id: "session-1",
          task_id: "task-live",
          run: {
            tool_name: "get_deadlines",
            phase: "prefetch",
            status: "ok",
            arguments_summary: { hours: 168 },
            result_summary: { count: 2 },
          },
        },
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: "切换辅助侧栏" }));
    expect(await screen.findByText(/调用 1 次/)).toBeTruthy();
  });

  it("keeps live per-turn execution details in the thread while the answer streams", async () => {
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      () => new Promise(() => undefined),
    );
    const { container } = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "读一下第 4 页课件" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await screen.findByRole("button", { name: "停止本次任务" });
    const emit = (detail: Record<string, unknown>) =>
      window.dispatchEvent(
        new CustomEvent("sjtu-ai-chat-stream", {
          detail: { session_id: "session-1", task_id: "task-turn", ...detail },
        }),
      );
    emit({
      type: "start",
      started_at: new Date(Date.now() - 65_000).toISOString(),
    });
    emit({
      type: "tool",
      run: {
        tool_name: "read_course_file_text",
        phase: "model",
        status: "ok",
        arguments_summary: { start_page: 1, max_chars: 6000 },
        result_summary: {
          status: "ok",
          count: 1,
          content_status: "ready",
          start_page: 1,
          end_page: 20,
          unit_count: 20,
          unit_label: "页",
        },
        duration_ms: 420,
      },
    });
    // 运行中默认展开，步骤直接出现在对话流里，而不只在 Activity 面板。
    const running = await waitFor(() => {
      const node = container.querySelector(
        ".ai-chat-messages > .ai-inline-execution .ai-turn-trace.is-running",
      );
      expect(node?.textContent).toContain("读取课件正文");
      return node as HTMLElement;
    });
    expect(running.textContent).toContain("已读第 1–20 页 / 共 20 页");
    expect(running.textContent).toContain("0.4 秒");
    expect(running.textContent).toMatch(
      /正在执行 · 已用 1 分 \d+ 秒 · 1 个工具调用/,
    );

    emit({ type: "content_delta", delta: "第 4 页介绍了开课概况。" });
    // 流式文字按节奏逐步渐显（被拆入渐显元素），最终完整显示在回复气泡中。
    await waitFor(() =>
      expect(
        container.querySelector(
          ".ai-message-assistant .ai-message-body > .ai-markdown",
        )?.textContent,
      ).toBe("第 4 页介绍了开课概况。"),
    );
    // 正文开始流式输出后，执行详情跟随到回复气泡顶部，不会消失。
    await waitFor(() =>
      expect(
        container.querySelector(
          ".ai-message-assistant .ai-turn-trace.is-running",
        )?.textContent,
      ).toContain("正在生成回答…"),
    );
    // 独立的运行卡片在退场动画结束后移除，不会与气泡内的详情重复出现。
    await waitFor(() =>
      expect(
        container.querySelector(".ai-chat-messages > .ai-inline-execution"),
      ).toBeNull(),
    );
  });

  it("keeps execution notes between tools and only the final result in the answer", async () => {
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      () => new Promise(() => undefined),
    );
    const { container } = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "查询课程" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await screen.findByRole("button", { name: "停止本次任务" });
    const emit = (detail: Record<string, unknown>) =>
      window.dispatchEvent(
        new CustomEvent("sjtu-ai-chat-stream", {
          detail: { session_id: "session-1", task_id: "task-notes", ...detail },
        }),
      );
    emit({ type: "start" });
    emit({ type: "progress_delta", delta: "正在查课程。" });
    await waitFor(() =>
      expect(container.querySelector(".ai-execution-note")?.textContent).toBe(
        "正在查课程。",
      ),
    );
    expect(
      container.querySelector(
        ".ai-message-assistant .ai-message-body > .ai-markdown",
      )?.textContent ?? "",
    ).not.toContain("正在查课程。");
    emit({
      type: "tool",
      run: {
        tool_name: "list_courses",
        phase: "model",
        status: "ok",
        progress_text: "正在查课程。",
        arguments_summary: {},
        result_summary: { count: 1 },
      },
    });
    emit({ type: "progress_delta", delta: "继续核对文件。" });
    await waitFor(() =>
      expect(container.querySelectorAll(".ai-execution-note").length).toBe(2),
    );
    emit({
      type: "tool",
      run: {
        tool_name: "list_course_files",
        phase: "model",
        status: "ok",
        progress_text: "继续核对文件。",
        arguments_summary: {},
        result_summary: { count: 1 },
      },
    });
    emit({ type: "progress_delta", delta: "临时候选答案" });
    emit({ type: "answer_start" });
    emit({ type: "content_delta", delta: "已找到一份课件。" });
    await waitFor(() =>
      expect(
        container.querySelector(
          ".ai-message-assistant .ai-message-body > .ai-markdown",
        )?.textContent,
      ).toBe("已找到一份课件。"),
    );
    expect(container.textContent).not.toContain("临时候选答案");
    await waitFor(() =>
      expect(
        container.querySelector(".ai-chat-messages > .ai-inline-execution"),
      ).toBeNull(),
    );
    const notes = container.querySelectorAll(
      ".ai-message-assistant .ai-turn-trace .ai-execution-note",
    );
    expect(Array.from(notes).map((note) => note.textContent)).toEqual([
      "正在查课程。",
      "继续核对文件。",
    ]);
  });

  it("removes a failed task's temporary running trace before the retry", async () => {
    let rejectFirst: ((reason: Error) => void) | undefined;
    vi.mocked(sendAiChatMessage)
      .mockImplementationOnce(
        () =>
          new Promise((_resolve, reject) => {
            rejectFirst = reject;
          }),
      )
      .mockImplementationOnce(() => new Promise(() => undefined));

    render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "先检索再失败" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await screen.findByRole("button", { name: "停止本次任务" });
    window.dispatchEvent(
      new CustomEvent("sjtu-ai-chat-stream", {
        detail: {
          type: "start",
          session_id: "session-1",
          task_id: "task-failed",
        },
      }),
    );
    window.dispatchEvent(
      new CustomEvent("sjtu-ai-chat-stream", {
        detail: {
          type: "tool",
          session_id: "session-1",
          task_id: "task-failed",
          run: {
            tool_name: "get_deadlines",
            phase: "prefetch",
            status: "ok",
            arguments_summary: {},
            result_summary: { count: 1 },
          },
        },
      }),
    );
    rejectFirst?.(new Error("检索失败"));
    expect(await screen.findByText("检索失败")).toBeTruthy();
    expect(screen.queryByText(/进行中 · 调用 1 次/)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "重试本次" }));
    fireEvent.click(screen.getByRole("button", { name: "切换辅助侧栏" }));
    expect(await screen.findByText("等待 Agent 返回")).toBeTruthy();
    expect(screen.queryByText(/调用 1 次/)).toBeNull();
  });

  it("supports arrow navigation, Escape, and focus return in compact choices", async () => {
    render(<AIChatView onBack={vi.fn()} />);
    const trigger = await screen.findByRole("button", { name: "模型：自动" });

    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    const selected = await screen.findByRole("option", { name: /^自动/ });
    await waitFor(() => expect(document.activeElement).toBe(selected));

    fireEvent.keyDown(selected, { key: "ArrowDown" });
    const next = screen.getByRole("option", { name: /^DeepSeek Flash/ });
    expect(document.activeElement).toBe(next);

    fireEvent.keyDown(next, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByRole("listbox", { name: "模型" })).toBeNull();
      expect(document.activeElement).toBe(trigger);
    });
  });

  it("sends model, depth and preset and renders the returned trace", async () => {
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.click(screen.getByRole("button", { name: "模型：自动" }));
    fireEvent.click(screen.getByRole("option", { name: /深度/ }));
    const input = screen.getByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "最近有什么消息？" } });
    fireEvent.keyDown(input, { key: "Enter" });

    // 完成后折叠为一行本轮摘要（耗时 · 工具调用数），点击可展开逐步核对。
    expect(await screen.findByText("已完成 · 1 个工具调用")).toBeTruthy();
    const animatedReply = document.querySelector(
      '[data-motion-entry="assistant"]',
    );
    expect(animatedReply?.textContent).toContain("优先事项");
    expect(document.querySelector('[data-motion-entry="user"]')).toBeNull();
    expect(sendAiChatMessage).toHaveBeenCalledWith(
      "session-1",
      "最近有什么消息？",
      "auto",
      "deep",
      "general",
      undefined,
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
    expect(screen.getAllByText("检索截止日期").length).toBeGreaterThan(0);
    expect(screen.getAllByText("命中 3 项").length).toBeGreaterThan(0);
    expect(screen.getByText("已完成 · 1 个工具调用")).toBeTruthy();
    expect(screen.getByRole("article", { name: "你的消息" })).toBeTruthy();
    expect(
      document.querySelector(".ai-message-user .ai-message-avatar"),
    ).toBeNull();
    expect(screen.queryByText("你", { exact: true })).toBeNull();
    expect(screen.getAllByText("预检索").length).toBeGreaterThan(0);
    expect(screen.queryByText("查看推理过程")).toBeNull();
    expect(screen.getAllByRole("button", { name: "复制消息" })).toHaveLength(2);
  });

  it("keeps generation feedback directly in the conversation flow", async () => {
    let resolveMessage:
      | ((value: Awaited<ReturnType<typeof sendAiChatMessage>>) => void)
      | undefined;
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveMessage = resolve;
        }),
    );

    const { container } = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "检索本学期课程" } });
    fireEvent.keyDown(input, { key: "Enter" });

    expect(
      await screen.findByText("请求已发送，正在等待 Agent 返回"),
    ).toBeTruthy();
    expect(
      container.querySelector(".ai-chat-messages > .ai-inline-execution"),
    ).toBeTruthy();
    expect(screen.queryByText("正在规划检索步骤")).toBeNull();

    resolveMessage?.({
      session: {
        id: "session-1",
        title: "最近一周待办",
        model: "auto",
        thinking_depth: "standard",
        preset_id: "general",
      },
      trace,
      user_message: { id: "1", role: "user", content: "检索本学期课程" },
      assistant_message: { id: "2", role: "assistant", content: "检索完成" },
    });
    expect(await screen.findByText("检索完成")).toBeTruthy();
  });

  it("picks, removes and sends local attachment chips", async () => {
    render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.click(screen.getByRole("button", { name: "唤起技能与工具" }));
    const attach = screen.getByRole("menuitem", { name: "添加本地文件" });

    fireEvent.click(attach);
    expect(await screen.findByText("复习提纲.txt")).toBeTruthy();
    expect(pickAiAttachment).toHaveBeenCalledTimes(1);
    fireEvent.click(
      screen.getByRole("button", { name: "移除附件 复习提纲.txt" }),
    );
    expect(screen.queryByText("复习提纲.txt")).toBeNull();
    expect(document.activeElement).toBe(input);

    fireEvent.click(screen.getByRole("button", { name: "唤起技能与工具" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "添加本地文件" }));
    await screen.findByText("复习提纲.txt");
    fireEvent.change(input, { target: { value: "总结附件" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(await screen.findByText("优先事项")).toBeTruthy();
    expect(sendAiChatMessage).toHaveBeenCalledWith(
      "session-1",
      "总结附件",
      "auto",
      "standard",
      "general",
      [7],
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
    expect(screen.queryByLabelText("待发送附件")).toBeNull();
  });

  it("expands a tool call to show safe arguments and result summaries", async () => {
    vi.mocked(getAiChatSessions).mockResolvedValueOnce({
      items: [
        {
          id: "existing",
          title: "复习计划",
          model: "deepseek-chat",
          thinking_depth: "standard",
          preset_id: "general",
        },
      ],
    });
    vi.mocked(getAiChatSession).mockResolvedValueOnce({
      id: "existing",
      title: "复习计划",
      model: "deepseek-chat",
      thinking_depth: "standard",
      preset_id: "general",
      messages: [
        {
          id: "3",
          role: "assistant",
          content: "历史回答",
          trace_id: "trace-1",
          tool_runs: trace.tool_runs,
        },
      ],
      traces: [trace],
    });

    const { container } = render(<AIChatView onBack={vi.fn()} />);
    expect(await screen.findByText("历史回答")).toBeTruthy();
    const inlineExecution = container.querySelector(
      ".ai-message-assistant .ai-turn-trace-toggle",
    );
    expect(inlineExecution).toBeTruthy();
    expect(inlineExecution?.getAttribute("aria-expanded")).toBe("false");
    expect(
      container.querySelector(".ai-message-assistant .ai-turn-trace-detail"),
    ).toBeNull();
    fireEvent.click(inlineExecution as HTMLElement);
    expect(inlineExecution?.getAttribute("aria-expanded")).toBe("true");
    const inlineTool = container.querySelector(
      ".ai-message-assistant .ai-turn-trace-detail .ai-tool-run > summary",
    );
    expect(inlineTool).toBeTruthy();
    expect((inlineTool?.parentElement as HTMLDetailsElement | null)?.open).toBe(
      false,
    );
    fireEvent.click(inlineTool as HTMLElement);
    expect((inlineTool?.parentElement as HTMLDetailsElement | null)?.open).toBe(
      true,
    );
    expect(inlineTool?.parentElement?.textContent).toContain("安全参数");
    expect(inlineTool?.parentElement?.textContent).toContain("结果摘要");
  });

  it("switches the active preset before creating a new conversation", async () => {
    const reviewPreset = {
      ...preset,
      id: "review-planner",
      name: "复习规划 Agent",
      is_default: false,
    };
    const { getAiPresets } = await import("@/lib/api");
    vi.mocked(getAiPresets).mockResolvedValueOnce({
      default_preset_id: "general",
      items: [preset, reviewPreset],
    });

    render(<AIChatView onBack={vi.fn()} />);
    fireEvent.click(
      await screen.findByRole("button", { name: "唤起技能与工具" }),
    );
    fireEvent.click(screen.getByRole("menuitem", { name: /选择助理/ }));
    fireEvent.click(screen.getByRole("option", { name: /复习规划 Agent/ }));
    fireEvent.click(screen.getByRole("button", { name: "新对话" }));
    expect(createAiChatSession).not.toHaveBeenCalled();
    const input = screen.getByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "复习计划" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() =>
      expect(createAiChatSession).toHaveBeenCalledWith(
        "auto",
        "standard",
        "review-planner",
      ),
    );
  });

  it("keeps the prompt and compact controls on separate semantic rows", async () => {
    const { container } = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    const toolbar = screen.getByRole("toolbar", { name: "Agent 与输入工具" });
    const box = container.querySelector(".ai-composer-box");
    expect(box?.children[0]).toBe(input);
    expect(box?.children[1]).toBe(toolbar);
  });

  it("keeps the textarea visually delegated to the rounded composer focus ring", async () => {
    const { container } = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    const box = container.querySelector(".ai-composer-box");
    expect(input.classList.contains("ai-composer-input")).toBe(true);
    expect(box?.contains(input)).toBe(true);
  });

  it("grows and caps the composer, then returns to one line when cleared", async () => {
    render(<AIChatView onBack={vi.fn()} />);
    const input = (await screen.findByRole("textbox", {
      name: "输入问题",
    })) as HTMLTextAreaElement;
    let measuredHeight = 42;
    Object.defineProperty(input, "scrollHeight", {
      configurable: true,
      get: () => measuredHeight,
    });

    expect(input.style.height).toBe("42px");
    expect(input.style.overflowY).toBe("hidden");

    fireEvent.change(input, { target: { value: "单行问题" } });
    expect(input.style.height).toBe("42px");
    expect(input.style.overflowY).toBe("hidden");

    measuredHeight = 92;
    fireEvent.change(input, { target: { value: "第一行\n第二行\n第三行" } });
    expect(input.style.height).toBe("92px");
    expect(input.style.overflowY).toBe("hidden");

    measuredHeight = 240;
    fireEvent.change(input, { target: { value: "很多行\n".repeat(20) } });
    expect(input.style.height).toBe("160px");
    expect(input.style.overflowY).toBe("auto");

    fireEvent.change(input, { target: { value: "" } });
    expect(input.style.height).toBe("42px");
    expect(input.style.overflowY).toBe("hidden");
  });

  it("uses 32vh as the textarea cap in a short viewport", async () => {
    const originalInnerHeight = window.innerHeight;
    Object.defineProperty(window, "innerHeight", {
      configurable: true,
      value: 400,
    });

    try {
      render(<AIChatView onBack={vi.fn()} />);
      const input = (await screen.findByRole("textbox", {
        name: "输入问题",
      })) as HTMLTextAreaElement;
      Object.defineProperty(input, "scrollHeight", {
        configurable: true,
        value: 240,
      });

      fireEvent.change(input, {
        target: { value: "短窗口中的多行内容\n".repeat(20) },
      });
      expect(input.style.height).toBe("128px");
      expect(input.style.overflowY).toBe("auto");
    } finally {
      Object.defineProperty(window, "innerHeight", {
        configurable: true,
        value: originalInnerHeight,
      });
    }
  });

  it("keeps the user message compact without a detached avatar", async () => {
    render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "检查消息布局" } });
    fireEvent.keyDown(input, { key: "Enter" });

    await waitFor(() => {
      expect((input as HTMLTextAreaElement).value).toBe("");
      expect((input as HTMLTextAreaElement).style.height).toBe("42px");
    });
    const article = await screen.findByRole("article", { name: "你的消息" });
    expect(article.querySelector(".ai-message-avatar")).toBeNull();
    expect(article.children[0].classList.contains("ai-message-body")).toBe(
      true,
    );
    expect(
      article.querySelector(
        ".ai-message-body > footer button[aria-label='复制消息']",
      ),
    ).toBeTruthy();
  });

  it("ingests dropped desktop files and sends a default attachment intent", async () => {
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByRole("textbox", { name: "输入问题" });
    const workspace = screen.getByRole("main");
    const file = new File(["# 复习"], "拖入笔记.md", { type: "text/markdown" });
    Object.defineProperty(file, "path", { value: "/tmp/拖入笔记.md" });
    const dataTransfer = {
      types: ["Files"],
      files: [file],
      dropEffect: "none",
    };

    fireEvent.dragEnter(workspace, { dataTransfer });
    expect(screen.getByText("将文件拖拽到这里")).toBeTruthy();
    expect(screen.getByText(/2GB 是摄取上限/)).toBeTruthy();
    fireEvent.drop(workspace, { dataTransfer });

    expect(await screen.findByText("拖入笔记.md")).toBeTruthy();
    expect(ingestAiAttachment).toHaveBeenCalledWith("/tmp/拖入笔记.md");
    fireEvent.click(screen.getByRole("button", { name: "发送消息" }));
    await waitFor(() =>
      expect(sendAiChatMessage).toHaveBeenCalledWith(
        "session-1",
        "请总结并分析这些附件。",
        "auto",
        "standard",
        "general",
        [8],
        expect.objectContaining({ signal: expect.any(AbortSignal) }),
      ),
    );
  });

  it("ingests native WebView drop paths without opening the file picker", async () => {
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByRole("textbox", { name: "输入问题" });
    const file = new File(["notes"], "notes.txt", { type: "text/plain" });
    fireEvent.drop(screen.getByRole("main"), {
      dataTransfer: { types: ["Files"], files: [file], dropEffect: "none" },
    });
    window.dispatchEvent(
      new CustomEvent("sjtu-native-file-drop", {
        detail: { paths: ["/tmp/拖入笔记.md"] },
      }),
    );
    expect(await screen.findByText("拖入笔记.md")).toBeTruthy();
    expect(ingestAiAttachment).toHaveBeenCalledWith("/tmp/拖入笔记.md");
    expect(pickAiAttachment).not.toHaveBeenCalled();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("pastes native file attachments into the focused composer and preserves draft text", async () => {
    render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "请分析这个文件" } });
    window.dispatchEvent(
      new CustomEvent("sjtu-native-file-drop", {
        detail: {
          source: "paste",
          target: "another-uploader",
          paths: ["/tmp/其他文件.md"],
        },
      }),
    );
    expect(ingestAiAttachment).not.toHaveBeenCalled();
    window.dispatchEvent(
      new CustomEvent("sjtu-native-file-drop", {
        detail: {
          source: "paste",
          target: "ai-attachments",
          paths: ["/tmp/粘贴文件.md"],
        },
      }),
    );
    expect(await screen.findByText("拖入笔记.md")).toBeTruthy();
    expect(ingestAiAttachment).toHaveBeenCalledWith("/tmp/粘贴文件.md");
    expect((input as HTMLTextAreaElement).value).toBe("请分析这个文件");
    expect(pickAiAttachment).not.toHaveBeenCalled();
  });

  it("accepts a native path that arrives before the DOM drop event", async () => {
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByRole("textbox", { name: "输入问题" });
    const workspace = screen.getByRole("main");
    const file = new File(["notes"], "notes.txt", { type: "text/plain" });
    const dataTransfer = {
      types: ["Files"],
      files: [file],
      dropEffect: "none",
    };

    fireEvent.dragEnter(workspace, { dataTransfer });
    window.dispatchEvent(
      new CustomEvent("sjtu-native-file-drop", {
        detail: { paths: ["/tmp/提前到达.md"] },
      }),
    );
    fireEvent.drop(workspace, { dataTransfer });

    expect(await screen.findByText("拖入笔记.md")).toBeTruthy();
    expect(ingestAiAttachment).toHaveBeenCalledWith("/tmp/提前到达.md");
    await new Promise((resolve) => setTimeout(resolve, 1_000));
    expect(screen.queryByText(/桌面文件路径尚未就绪/)).toBeNull();
  });

  it("explains how to add files when the native drop path event is missing", async () => {
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByRole("textbox", { name: "输入问题" });
    const file = new File(["notes"], "notes.txt", { type: "text/plain" });
    fireEvent.drop(screen.getByRole("main"), {
      dataTransfer: { types: ["Files"], files: [file], dropEffect: "none" },
    });
    expect(
      await screen.findByText(/桌面文件路径尚未就绪/, {}, { timeout: 1800 }),
    ).toBeTruthy();
  });

  it("全局设置更新后，既有会话立即使用新的发送快捷键", async () => {
    render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent(
      window,
      new CustomEvent("sjtu-settings-changed", {
        detail: {
          ai_chat_send_shortcut: "cmd_enter",
          ai_reply_language: "auto",
          ai_attachment_context_budget: "balanced",
          ai_auto_open_activity: false,
          ai_code_line_numbers: false,
        },
      }),
    );
    fireEvent.change(input, { target: { value: "保留换行" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(sendAiChatMessage).not.toHaveBeenCalled();
    fireEvent.keyDown(input, { key: "Enter", metaKey: true });
    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledTimes(1));
    expect(
      screen
        .getByRole("button", { name: "切换辅助侧栏" })
        .getAttribute("aria-expanded"),
    ).toBe("false");
  });

  it("keeps Activity non-modal and preserves composer focus and draft", async () => {
    const { container } = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "保持这段输入" } });
    input.focus();
    const activityToggle = screen.getByRole("button", {
      name: "切换辅助侧栏",
    });
    expect(activityToggle.getAttribute("aria-expanded")).toBe("false");
    fireEvent.pointerDown(activityToggle);
    fireEvent.click(activityToggle);

    await waitFor(() => expect(document.activeElement).toBe(input));
    expect((input as HTMLTextAreaElement).value).toBe("保持这段输入");
    expect(container.querySelector(".ai-activity-backdrop")).toBeNull();
    expect(
      screen.getByRole("complementary", { name: "执行轨迹" }),
    ).toBeTruthy();
    expect(input.hasAttribute("disabled")).toBe(false);

    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => {
      expect(activityToggle.getAttribute("aria-expanded")).toBe("false");
      expect(document.activeElement).toBe(activityToggle);
    });
  });

  it("立即将补充输入提交给执行中的任务，完成后不开第二轮", async () => {
    let resolveFirst:
      | ((value: Awaited<ReturnType<typeof sendAiChatMessage>>) => void)
      | undefined;
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_session, _content, _model, _depth, _preset, _attachments, options) => {
        options?.onTaskStart?.("task-first");
        return new Promise((resolve) => {
          resolveFirst = resolve;
        });
      },
    );
    render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "检索本学期课程" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await screen.findByText("请求已发送，正在等待 Agent 返回");
    fireEvent.change(input, { target: { value: "只看安泰的课程" } });
    expect(
      screen.getByRole("button", { name: "补充指令" }).hasAttribute("disabled"),
    ).toBe(false);
    expect(
      screen
        .getByRole("button", { name: "唤起技能与工具" })
        .hasAttribute("disabled"),
    ).toBe(false);
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() =>
      expect(steerAiChatTask).toHaveBeenCalledWith(
        "session-1",
        "task-first",
        "只看安泰的课程",
        expect.any(String),
        [],
      ),
    );
    expect(screen.queryByText("将在当前检索完成后执行")).toBeNull();
    expect(sendAiChatMessage).toHaveBeenCalledTimes(1);
    resolveFirst?.({
      session: {
        id: "session-1",
        title: "课程检索",
        model: "auto",
        thinking_depth: "standard",
        preset_id: "general",
      },
      trace,
      user_message: { id: "1", role: "user", content: "检索本学期课程" },
      assistant_message: {
        id: "2",
        role: "assistant",
        content: "已按补充要求处理",
      },
    });
    expect(await screen.findByText("已按补充要求处理")).toBeTruthy();
    expect(sendAiChatMessage).toHaveBeenCalledTimes(1);
    expect(screen.getByText("只看安泰的课程")).toBeTruthy();
  });

  it("任务标识返回后立即提交此前输入的补充指令", async () => {
    let onStart: ((taskId: string) => void) | undefined;
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_session, _content, _model, _depth, _preset, _attachments, options) => {
        onStart = options?.onTaskStart;
        return new Promise(() => undefined);
      },
    );
    render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "读取课件" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledTimes(1));
    fireEvent.change(input, { target: { value: "只解释第 4 页" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(steerAiChatTask).not.toHaveBeenCalled();
    expect(
      window.localStorage.getItem("ai-chat-pending-steering:session-1"),
    ).toContain("只解释第 4 页");
    onStart?.("task-delayed");
    await waitFor(() =>
      expect(steerAiChatTask).toHaveBeenCalledWith(
        "session-1",
        "task-delayed",
        "只解释第 4 页",
        expect.any(String),
        [],
      ),
    );
    await waitFor(() =>
      expect(
        window.localStorage.getItem("ai-chat-pending-steering:session-1"),
      ).toBeNull(),
    );
    expect(sendAiChatMessage).toHaveBeenCalledTimes(1);
  });

  it("执行中的会话可新建并启动另一个任务，后台完成不会清除当前停止状态", async () => {
    const first = {
      id: "session-1",
      title: "会话 A",
      model: "auto",
      thinking_depth: "standard" as const,
      preset_id: "general",
      messages: [],
      traces: [],
    };
    const second = { ...first, id: "session-2", title: "会话 B" };
    vi.mocked(createAiChatSession)
      .mockResolvedValueOnce(first)
      .mockResolvedValueOnce(second);
    let resolveFirst:
      | ((value: Awaited<ReturnType<typeof sendAiChatMessage>>) => void)
      | undefined;
    let signalA: AbortSignal | undefined;
    let signalB: AbortSignal | undefined;
    vi.mocked(sendAiChatMessage)
      .mockImplementationOnce(
        (
          _session,
          _content,
          _model,
          _depth,
          _preset,
          _attachments,
          options,
        ) => {
          options?.onTaskStart?.("task-a");
          signalA = options?.signal;
          return new Promise((resolve) => {
            resolveFirst = resolve;
          });
        },
      )
      .mockImplementationOnce(
        (
          _session,
          _content,
          _model,
          _depth,
          _preset,
          _attachments,
          options,
        ) => {
          options?.onTaskStart?.("task-b");
          signalB = options?.signal;
          return new Promise(() => undefined);
        },
      );
    const { container } = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "任务 A" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await screen.findByRole("button", { name: "停止本次任务" });
    const create = screen.getByRole("button", { name: "新对话" });
    expect(create.hasAttribute("disabled")).toBe(false);
    fireEvent.click(create);
    await waitFor(() =>
      expect(
        container.querySelector(".ai-conversation-heading strong")?.textContent,
      ).toBe("新对话"),
    );
    const inputB = screen.getByRole("textbox", { name: "输入问题" });
    fireEvent.change(inputB, { target: { value: "任务 B" } });
    fireEvent.keyDown(inputB, { key: "Enter" });
    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledTimes(2));
    expect(sendAiChatMessage).toHaveBeenLastCalledWith(
      "session-2",
      "任务 B",
      "auto",
      "standard",
      "general",
      undefined,
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
    window.dispatchEvent(
      new CustomEvent("sjtu-ai-chat-stream", {
        detail: {
          type: "content_delta",
          session_id: "session-1",
          task_id: "task-a",
          delta: "A 的旧消息",
        },
      }),
    );
    window.dispatchEvent(
      new CustomEvent("sjtu-ai-chat-stream", {
        detail: {
          type: "content_delta",
          session_id: "session-2",
          task_id: "old-b",
          delta: "旧 B 消息",
        },
      }),
    );
    expect(container.textContent).not.toContain("A 的旧消息");
    expect(container.textContent).not.toContain("旧 B 消息");
    fireEvent.click(screen.getByRole("button", { name: "停止本次任务" }));
    expect(signalB?.aborted).toBe(true);
    expect(signalA?.aborted).toBe(false);
    resolveFirst?.({
      session: first,
      trace,
      user_message: { id: "a-user", role: "user", content: "任务 A" },
      assistant_message: {
        id: "a-answer",
        role: "assistant",
        content: "A 完成",
      },
    });
    await waitFor(() =>
      expect(
        window.localStorage.getItem("ai-chat-running-task:session-1"),
      ).toBeNull(),
    );
    expect(
      container.querySelector(".ai-conversation-heading strong")?.textContent,
    ).toBe("会话 B");
    expect(
      screen
        .getByRole("button", { name: "正在停止本次任务" })
        .hasAttribute("disabled"),
    ).toBe(true);
    expect(container.textContent).not.toContain("A 完成");
  });

  it("终态拒绝的补充指令恢复草稿，不自动启动第二轮", async () => {
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_session, _content, _model, _depth, _preset, _attachments, options) => {
        options?.onTaskStart?.("task-ended");
        return new Promise(() => undefined);
      },
    );
    vi.mocked(steerAiChatTask).mockRejectedValueOnce(
      new Error("原任务已经结束，请重新确认补充内容"),
    );
    const { container } = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "读取课件" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledTimes(1));
    fireEvent.change(input, { target: { value: "补充条件" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(
      await screen.findByText("原任务已经结束，请重新确认补充内容"),
    ).toBeTruthy();
    expect((input as HTMLTextAreaElement).value).toBe("补充条件");
    expect(
      container.querySelector(".ai-chat-messages")?.textContent,
    ).not.toContain("补充条件");
    expect(sendAiChatMessage).toHaveBeenCalledTimes(1);
    expect(
      window.localStorage.getItem("ai-chat-pending-steering:session-1"),
    ).toBeNull();
  });

  it("补充指令 ACK 不明时重载仍使用同一请求标识", async () => {
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_session, _content, _model, _depth, _preset, _attachments, options) => {
        options?.onTaskStart?.("task-uncertain");
        return new Promise(() => undefined);
      },
    );
    vi.mocked(steerAiChatTask).mockRejectedValueOnce(
      Object.assign(new Error("桥接暂不可用"), {
        category: "steering_unconfirmed",
      }),
    );
    const view = render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "慢任务" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledTimes(1));
    fireEvent.change(input, { target: { value: "即时补充" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await screen.findByText(
      "补充指令暂未确认，已保留；重新连接后将按原标识重试。",
    );
    const requestId = vi.mocked(steerAiChatTask).mock.calls[0][3];
    expect(
      window.localStorage.getItem("ai-chat-pending-steering:session-1"),
    ).toContain(requestId);
    fireEvent.click(screen.getByRole("button", { name: "停止本次任务" }));
    expect(
      window.localStorage.getItem("ai-chat-pending-steering:session-1"),
    ).toContain(requestId);
    view.unmount();
    vi.mocked(getAiChatSessions).mockResolvedValue({
      items: [
        {
          id: "session-1",
          title: "后台对话",
          model: "auto",
          thinking_depth: "standard",
          preset_id: "general",
        },
      ],
    });
    vi.mocked(getAiChatSession).mockResolvedValue({
      id: "session-1",
      title: "后台对话",
      model: "auto",
      thinking_depth: "standard",
      preset_id: "general",
      messages: [],
      traces: [],
    });
    vi.mocked(resumeAiChatMessageTask).mockImplementationOnce(
      () => new Promise(() => undefined),
    );
    render(<AIChatView onBack={vi.fn()} />);
    await waitFor(() => expect(steerAiChatTask).toHaveBeenCalledTimes(2));
    expect(steerAiChatTask).toHaveBeenLastCalledWith(
      "session-1",
      "task-uncertain",
      "即时补充",
      requestId,
      [],
    );
    expect(sendAiChatMessage).toHaveBeenCalledTimes(1);
  });

  it("已落库的补充 ACK 重试保持消息顺序", async () => {
    const request = {
      sessionId: "session-1",
      text: "即时补充",
      optimisticId: "request-accepted",
      attachments: [],
      model: "auto",
      depth: "standard",
      presetId: "general",
      steeringTaskId: "task-completed",
    };
    window.localStorage.setItem(
      "ai-chat-pending-steering:session-1",
      JSON.stringify([request]),
    );
    vi.mocked(getAiChatSessions).mockResolvedValueOnce({
      items: [
        {
          id: "session-1",
          title: "已完成",
          model: "auto",
          thinking_depth: "standard",
          preset_id: "general",
        },
      ],
    });
    vi.mocked(getAiChatSession).mockResolvedValueOnce({
      id: "session-1",
      title: "已完成",
      model: "auto",
      thinking_depth: "standard",
      preset_id: "general",
      messages: [
        { id: "original", role: "user", content: "原始要求" },
        { id: "steering-ack", role: "user", content: "即时补充" },
        { id: "completed", role: "assistant", content: "完成答案" },
      ],
      traces: [],
    });
    const { container } = render(<AIChatView onBack={vi.fn()} />);
    await waitFor(() =>
      expect(steerAiChatTask).toHaveBeenCalledWith(
        "session-1",
        "task-completed",
        "即时补充",
        "request-accepted",
        [],
      ),
    );
    await waitFor(() =>
      expect(
        window.localStorage.getItem("ai-chat-pending-steering:session-1"),
      ).toBeNull(),
    );
    expect(
      Array.from(
        container.querySelectorAll(".ai-chat-messages .ai-message-body"),
      ).map((node) => node.textContent),
    ).toEqual(["原始要求", "即时补充", "学习数据 Agent完成答案"]);
    expect(sendAiChatMessage).not.toHaveBeenCalled();
  });

  it("切换执行中的会话保留各自的草稿", async () => {
    const first = {
      id: "session-a",
      title: "会话 A",
      model: "auto",
      thinking_depth: "standard" as const,
      preset_id: "general",
      messages: [],
      traces: [],
    };
    const second = { ...first, id: "session-b", title: "会话 B" };
    vi.mocked(getAiChatSessions).mockResolvedValueOnce({
      items: [first, second],
    });
    vi.mocked(getAiChatSession)
      .mockResolvedValueOnce(first)
      .mockResolvedValueOnce(second)
      .mockResolvedValueOnce(first);
    vi.mocked(sendAiChatMessage).mockImplementationOnce(
      (_session, _content, _model, _depth, _preset, _attachments, options) => {
        options?.onTaskStart?.("task-a-draft");
        return new Promise(() => undefined);
      },
    );
    render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "任务 A" } });
    fireEvent.keyDown(input, { key: "Enter" });
    fireEvent.change(input, { target: { value: "A 的待发草稿" } });
    fireEvent.click(screen.getByRole("button", { name: "会话 B" }));
    await waitFor(() =>
      expect(
        (
          screen.getByRole("textbox", {
            name: "输入问题",
          }) as HTMLTextAreaElement
        ).value,
      ).toBe(""),
    );
    fireEvent.change(screen.getByRole("textbox", { name: "输入问题" }), {
      target: { value: "B 的待发草稿" },
    });
    fireEvent.click(screen.getByRole("button", { name: "会话 A" }));
    await waitFor(() =>
      expect(
        (
          screen.getByRole("textbox", {
            name: "输入问题",
          }) as HTMLTextAreaElement
        ).value,
      ).toBe("A 的待发草稿"),
    );
    expect(screen.getByRole("button", { name: "补充指令" })).toBeTruthy();
    expect(sendAiChatMessage).toHaveBeenCalledTimes(1);
  });

  it.each(["steering_applied", "response_reset"])(
    "%s 清除旧流正文并保留工具结果",
    async (resetEvent) => {
      vi.mocked(sendAiChatMessage).mockImplementationOnce(
        (
          _session,
          _content,
          _model,
          _depth,
          _preset,
          _attachments,
          options,
        ) => {
          options?.onTaskStart?.("task-steer-stream");
          return new Promise(() => undefined);
        },
      );
      const { container } = render(<AIChatView onBack={vi.fn()} />);
      const input = await screen.findByRole("textbox", { name: "输入问题" });
      fireEvent.change(input, { target: { value: "读取课件" } });
      fireEvent.keyDown(input, { key: "Enter" });
      await screen.findByRole("button", { name: "停止本次任务" });
      const emit = (detail: Record<string, unknown>) =>
        window.dispatchEvent(
          new CustomEvent("sjtu-ai-chat-stream", {
            detail: {
              ...detail,
              session_id: "session-1",
              task_id: "task-steer-stream",
            },
          }),
        );
      await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledTimes(1));
      emit({
        type: "tool",
        run: {
          tool_name: "list_courses",
          phase: "model",
          status: "ok",
          arguments_summary: {},
          result_summary: { count: 2 },
        },
      });
      emit({ type: "content_delta", delta: "旧答案" });
      await waitFor(() =>
        expect(
          container.querySelector(".ai-message-assistant .ai-markdown")
            ?.textContent,
        ).toBe("旧答案"),
      );
      emit({ type: resetEvent, request_ids: ["supplement-1"] });
      await waitFor(() =>
        expect(
          container.querySelector(".ai-message-assistant .ai-markdown"),
        ).toBeNull(),
      );
      emit({ type: "content_delta", delta: "补充后的答案" });
      await waitFor(() =>
        expect(
          container.querySelector(".ai-message-assistant .ai-markdown")
            ?.textContent,
        ).toBe("补充后的答案"),
      );
      expect(
        container.querySelector(".ai-message-assistant .ai-turn-trace")
          ?.textContent,
      ).toContain("读取课程列表");
    },
  );

  it("restores the failed request and offers a real retry", async () => {
    const failure = new Error("AI 服务暂时不可用") as Error & {
      retryable?: boolean;
    };
    failure.retryable = true;
    vi.mocked(sendAiChatMessage).mockRejectedValueOnce(failure);

    render(<AIChatView onBack={vi.fn()} />);
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "重新检查本周任务" } });
    fireEvent.keyDown(input, { key: "Enter" });

    expect(await screen.findByText("AI 服务暂时不可用")).toBeTruthy();
    expect((input as HTMLTextAreaElement).value).toBe("重新检查本周任务");
    const retry = screen.getByRole("button", { name: "重试本次" });
    fireEvent.click(retry);

    await waitFor(() => expect(sendAiChatMessage).toHaveBeenCalledTimes(2));
    expect(await screen.findByText("优先事项")).toBeTruthy();
    expect((input as HTMLTextAreaElement).value).toBe("");
  });

  it("首次明确缺少密钥时直接申请学校模型，保留问题且不发送请求", async () => {
    vi.mocked(getSettings).mockResolvedValueOnce({
      ...defaultSettings,
      ai_key_saved: false,
      ai_enabled: false,
    });
    const onOpenSettings = vi.fn();
    render(<AIChatView onBack={vi.fn()} onOpenSettings={onOpenSettings} />);
    const apply = await screen.findByRole("button", {
      name: "申请并连接学校模型",
    });
    expect(
      screen.getByText("尚未连接 AI 模型。可以先填写问题，连接后再发送。"),
    ).toBeTruthy();
    const input = screen.getByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "连接后继续整理复习安排" } });
    expect(
      screen.getByRole("button", {
        name: "列出本周所有课程的截止事项，并按紧急程度排序",
      }),
    ).toBeTruthy();
    fireEvent.click(apply);
    expect(onOpenSettings).toHaveBeenCalledOnce();
    expect(takeSchoolModelSetupRequest()).toBe(true);
    expect(takeSchoolModelSetupRequest()).toBe(false);
    expect((input as HTMLTextAreaElement).value).toBe("连接后继续整理复习安排");
    expect(getSettings).toHaveBeenCalledTimes(1);
    expect(sendAiChatMessage).not.toHaveBeenCalled();
    expect(updateSettings).not.toHaveBeenCalled();
  });

  it("配置尚在读取时不把未知状态当作缺少密钥", async () => {
    let resolveSettings:
      | ((settings: typeof defaultSettings) => void)
      | undefined;
    vi.mocked(getSettings).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveSettings = resolve;
        }),
    );
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByText("今天想一起完成什么？");
    expect(
      screen.queryByRole("button", { name: "申请并连接学校模型" }),
    ).toBeNull();
    resolveSettings?.({ ...defaultSettings, ai_key_saved: false });
    expect(
      await screen.findByRole("button", { name: "申请并连接学校模型" }),
    ).toBeTruthy();
  });

  it("配置读取失败时显示真实错误，不宣称用户没有密钥", async () => {
    vi.mocked(getSettings).mockRejectedValueOnce(new Error("配置暂时不可读取"));
    render(<AIChatView onBack={vi.fn()} />);
    expect(
      await screen.findByText("设置读取失败：配置暂时不可读取"),
    ).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: "申请并连接学校模型" }),
    ).toBeNull();
    expect(screen.getByRole("textbox", { name: "输入问题" })).toBeTruthy();
  });

  it("已保存密钥但 AI 未开启时不展示首次申请入口", async () => {
    vi.mocked(getSettings).mockResolvedValueOnce({
      ...defaultSettings,
      ai_enabled: false,
    });
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByText("今天想一起完成什么？");
    expect(
      screen.queryByRole("button", { name: "申请并连接学校模型" }),
    ).toBeNull();
    expect(updateSettings).not.toHaveBeenCalled();
  });

  it("保存配置通知刷新首次申请入口且不重复读取设置", async () => {
    vi.mocked(getSettings).mockResolvedValueOnce({
      ...defaultSettings,
      ai_key_saved: false,
    });
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByRole("button", { name: "申请并连接学校模型" });
    const input = screen.getByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "配置完成再发送" } });
    fireEvent(
      window,
      new CustomEvent("sjtu-settings-changed", { detail: defaultSettings }),
    );
    await waitFor(() =>
      expect(
        screen.queryByRole("button", { name: "申请并连接学校模型" }),
      ).toBeNull(),
    );
    expect((input as HTMLTextAreaElement).value).toBe("配置完成再发送");
    expect(getSettings).toHaveBeenCalledTimes(1);
    expect(sendAiChatMessage).not.toHaveBeenCalled();
  });

  it("没有设置回调时学校申请仍导航到设置，保持问题", async () => {
    vi.mocked(getSettings).mockResolvedValueOnce({
      ...defaultSettings,
      ai_key_saved: false,
    });
    const onBack = vi.fn();
    render(<AIChatView onBack={onBack} />);
    const apply = await screen.findByRole("button", {
      name: "申请并连接学校模型",
    });
    const input = screen.getByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "返回后继续" } });
    fireEvent.click(apply);
    expect(window.location.hash).toBe("#/settings");
    expect(takeSchoolModelSetupRequest()).toBe(true);
    expect((input as HTMLTextAreaElement).value).toBe("返回后继续");
    expect(onBack).not.toHaveBeenCalled();
    expect(sendAiChatMessage).not.toHaveBeenCalled();
  });

  it("学校申请退出再返回时恢复问题和附件，不自动发送", async () => {
    vi.mocked(getSettings)
      .mockResolvedValueOnce({ ...defaultSettings, ai_key_saved: false })
      .mockResolvedValueOnce({ ...defaultSettings, ai_key_saved: false });
    const drafts = new Map<string, AIComposerDraft>();
    const onOpenSettings = vi.fn();
    const view = () => (
      <AIComposerDraftContext.Provider value={drafts}>
        <AIChatView onBack={vi.fn()} onOpenSettings={onOpenSettings} />
      </AIComposerDraftContext.Provider>
    );
    const first = render(view());
    const apply = await screen.findByRole("button", {
      name: "申请并连接学校模型",
    });
    fireEvent.change(screen.getByRole("textbox", { name: "输入问题" }), {
      target: { value: "带着资料继续复习" },
    });
    fireEvent.click(screen.getByRole("button", { name: "唤起技能与工具" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "添加本地文件" }));
    await screen.findByText("复习提纲.txt");
    fireEvent.click(apply);
    expect(onOpenSettings).toHaveBeenCalledOnce();
    expect(takeSchoolModelSetupRequest()).toBe(true);
    first.unmount();
    render(view());
    await screen.findByRole("button", { name: "申请并连接学校模型" });
    expect(
      (screen.getByRole("textbox", { name: "输入问题" }) as HTMLTextAreaElement)
        .value,
    ).toBe("带着资料继续复习");
    expect(screen.getByText("复习提纲.txt")).toBeTruthy();
    expect(sendAiChatMessage).not.toHaveBeenCalled();
    expect(updateSettings).not.toHaveBeenCalled();
  });

  it("配置卡无载荷通知重新读取已保存状态并移除首次入口", async () => {
    vi.mocked(getSettings)
      .mockResolvedValueOnce({ ...defaultSettings, ai_key_saved: false })
      .mockResolvedValueOnce(defaultSettings);
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByRole("button", { name: "申请并连接学校模型" });
    fireEvent(window, new Event("sjtu-settings-changed"));
    await waitFor(() => expect(getSettings).toHaveBeenCalledTimes(2));
    expect(
      screen.queryByRole("button", { name: "申请并连接学校模型" }),
    ).toBeNull();
    expect(screen.getByRole("textbox", { name: "输入问题" })).toBeTruthy();
    expect(sendAiChatMessage).not.toHaveBeenCalled();
  });

  it("迟到的初次配置读取不会覆盖最新保存通知", async () => {
    let resolveSettings:
      | ((settings: typeof defaultSettings) => void)
      | undefined;
    vi.mocked(getSettings).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveSettings = resolve;
        }),
    );
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByText("今天想一起完成什么？");
    fireEvent(
      window,
      new CustomEvent("sjtu-settings-changed", { detail: defaultSettings }),
    );
    resolveSettings?.({ ...defaultSettings, ai_key_saved: false });
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(
      screen.queryByRole("button", { name: "申请并连接学校模型" }),
    ).toBeNull();
    expect(getSettings).toHaveBeenCalledTimes(1);
  });

  it("迟到的初次配置读取失败不会覆盖已成功保存的状态", async () => {
    let rejectSettings: ((reason: Error) => void) | undefined;
    vi.mocked(getSettings).mockImplementationOnce(
      () =>
        new Promise((_resolve, reject) => {
          rejectSettings = reject;
        }),
    );
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByText("今天想一起完成什么？");
    fireEvent(
      window,
      new CustomEvent("sjtu-settings-changed", { detail: defaultSettings }),
    );
    await act(async () => {
      rejectSettings?.(new Error("旧配置读取已失败"));
    });
    expect(screen.queryByText("设置读取失败：旧配置读取已失败")).toBeNull();
    expect(
      screen.queryByRole("button", { name: "申请并连接学校模型" }),
    ).toBeNull();
    expect(screen.getByRole("textbox", { name: "输入问题" })).toBeTruthy();
    expect(getSettings).toHaveBeenCalledTimes(1);
    expect(sendAiChatMessage).not.toHaveBeenCalled();
  });

  it("设置入口直接打开总设置，不再弹出个性化面板", async () => {
    const onOpenSettings = vi.fn();
    render(<AIChatView onBack={vi.fn()} onOpenSettings={onOpenSettings} />);
    const trigger = await screen.findByRole("button", { name: "设置" });
    fireEvent.click(trigger);
    expect(onOpenSettings).toHaveBeenCalledOnce();
    expect(screen.queryByRole("button", { name: "个性化设置" })).toBeNull();
    expect(
      screen.queryByRole("dialog", { name: "AI 助手个性化设置" }),
    ).toBeNull();
  });

  it("keeps pane resizing within an accessible keyboard control", async () => {
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByRole("separator", { name: "调整历史会话栏宽度" });
    const leftResizer = screen.getByRole("separator", {
      name: "调整历史会话栏宽度",
    });
    expect(leftResizer.getAttribute("aria-valuenow")).toBe("248");
    fireEvent.keyDown(leftResizer, { key: "ArrowRight" });
    expect(leftResizer.getAttribute("aria-valuenow")).toBe("256");
  });
});

describe("2.0 workspace integration", () => {
  beforeEach(() => {
    document.documentElement.dataset.uiRelease = "2";
  });

  it("opens configuration centrally and preserves the conversation draft", async () => {
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByText("今天想一起完成什么？");
    const input = screen.getByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "未发送的复习安排" } });
    fireEvent.click(screen.getByRole("button", { name: "技能配置" }));
    expect(
      await screen.findByRole("region", { name: "技能配置" }),
    ).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: "输入问题" })).toBeNull();
    expect((input as HTMLTextAreaElement).value).toBe("未发送的复习安排");
    expect(screen.queryByRole("button", { name: "导入 ZIP" })).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "外部技能" }));
    expect(screen.getByRole("button", { name: "导入 ZIP" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "全部任务" }));
    const search = await screen.findByRole("searchbox", {
      name: "搜索全部任务",
    });
    expect(search.closest("aside")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "返回对话" }));
    expect(
      (screen.getByRole("textbox", { name: "输入问题" }) as HTMLTextAreaElement)
        .value,
    ).toBe("未发送的复习安排");
    expect(sendAiChatMessage).not.toHaveBeenCalled();
  });

  it("uses a portal for the agent menu and keeps drafts when switching interface", async () => {
    const { container } = render(<AIChatView onBack={vi.fn()} />);
    await screen.findByText("今天想一起完成什么？");
    fireEvent.click(
      screen.getByRole("button", { name: "当前 Agent：学习数据 Agent" }),
    );
    const list = screen.getByRole("listbox", { name: "切换 Agent" });
    expect(list.closest("[data-ai-floating-menu]")?.parentElement).toBe(
      document.body,
    );
    expect(container.querySelector('[role="listbox"]')).toBeNull();
    fireEvent.click(screen.getByRole("option", { name: "学习数据 Agent" }));
    expect(screen.queryByRole("listbox", { name: "切换 Agent" })).toBeNull();
    fireEvent.change(screen.getByRole("textbox", { name: "输入问题" }), {
      target: { value: "界面切换草稿" },
    });
    fireEvent.click(screen.getByRole("button", { name: "技能配置" }));
    fireEvent.click(screen.getByRole("button", { name: "返回对话" }));
    expect(await screen.findByText("今天想一起完成什么？")).toBeTruthy();
    expect(
      (screen.getByRole("textbox", { name: "输入问题" }) as HTMLTextAreaElement)
        .value,
    ).toBe("界面切换草稿");
  });

  it("selects the workspace through the original bridge callback", async () => {
    vi.mocked(pickAiWorkspace).mockResolvedValueOnce({
      configured: true,
      available: true,
      name: "练习",
      path: "/tmp/练习",
      reason: null,
    });
    render(<AIChatView onBack={vi.fn()} />);
    await screen.findByText("今天想一起完成什么？");
    await waitFor(() => expect(getAiWorkspaceStatus).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "工作区" }));
    fireEvent.click(await screen.findByRole("button", { name: "选择文件夹" }));
    expect(await screen.findByText("/tmp/练习")).toBeTruthy();
    expect(pickAiWorkspace).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "取消授权" })).toBeTruthy();
  });

  it("restores draft text and attachments after returning from the workbench", async () => {
    const drafts = new Map<string, AIComposerDraft>();
    const view = () => (
      <AIComposerDraftContext.Provider value={drafts}>
        <AIChatView onBack={vi.fn()} />
      </AIComposerDraftContext.Provider>
    );
    const first = render(view());
    await screen.findByText("今天想一起完成什么？");
    fireEvent.change(screen.getByRole("textbox", { name: "输入问题" }), {
      target: { value: "先保留这个计划" },
    });
    fireEvent.click(screen.getByRole("button", { name: "唤起技能与工具" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "添加本地文件" }));
    await screen.findByText("复习提纲.txt");
    first.unmount();
    render(view());
    await screen.findByText("今天想一起完成什么？");
    expect(
      (screen.getByRole("textbox", { name: "输入问题" }) as HTMLTextAreaElement)
        .value,
    ).toBe("先保留这个计划");
    expect(await screen.findByText("复习提纲.txt")).toBeTruthy();
    expect(sendAiChatMessage).not.toHaveBeenCalled();
  });
});

it("配置卡片的无载荷通知会重新读取本地设置，保持会话可用", async () => {
  render(<AIChatView onBack={vi.fn()} />);
  await screen.findByRole("textbox", { name: "输入问题" });
  const before = vi.mocked(getSettings).mock.calls.length;
  fireEvent(window, new Event("sjtu-settings-changed"));
  await waitFor(() => expect(getSettings).toHaveBeenCalledTimes(before + 1));
  expect(screen.getByRole("textbox", { name: "输入问题" })).toBeTruthy();
});

it("浏览器入口从配置页返回原对话并展开侧栏，关闭后保留草稿", async () => {
  renderCampus(<AIChatView onBack={vi.fn()} />);
  const input = await screen.findByRole("textbox", { name: "输入问题" });
  fireEvent.change(input, { target: { value: "尚未发送的问卷要求" } });
  fireEvent.click(screen.getByRole("button", { name: "技能配置" }));
  expect(await screen.findByRole("region", { name: "技能配置" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "浏览器" }));
  expect(
    await screen.findByRole("complementary", { name: "Agent 浏览器" }),
  ).toBeTruthy();
  expect(screen.queryByRole("region", { name: "技能配置" })).toBeNull();
  expect(
    (screen.getByRole("textbox", { name: "输入问题" }) as HTMLTextAreaElement)
      .value,
  ).toBe("尚未发送的问卷要求");
  fireEvent.click(screen.getByRole("button", { name: "隐藏浏览器栏" }));
  expect(
    screen.queryByRole("complementary", { name: "Agent 浏览器" }),
  ).toBeNull();
  fireEvent(window, new Event("sjtu-open-ai-browser"));
  expect(
    await screen.findByRole("complementary", { name: "Agent 浏览器" }),
  ).toBeTruthy();
  expect(
    (screen.getByRole("textbox", { name: "输入问题" }) as HTMLTextAreaElement)
      .value,
  ).toBe("尚未发送的问卷要求");
});

it("AI 执行轨迹与全局校园浏览器互斥，切换后保持对话草稿", async () => {
  renderCampus(<AIChatView onBack={vi.fn()} />);
  const input = await screen.findByRole("textbox", { name: "输入问题" });
  fireEvent.change(input, { target: { value: "这段复习问题尚未发送" } });
  const toggle = screen.getByRole("button", { name: "切换辅助侧栏" });
  fireEvent.click(toggle);
  expect(screen.getByRole("complementary", { name: "执行轨迹" })).toBeTruthy();
  expect(screen.queryByRole("tab", { name: "浏览器" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "浏览器" }));
  expect(screen.getByRole("complementary", { name: "校园侧栏" })).toBeTruthy();
  expect(screen.queryByRole("complementary", { name: "执行轨迹" })).toBeNull();
  fireEvent.click(toggle);
  expect(screen.getByRole("complementary", { name: "执行轨迹" })).toBeTruthy();
  expect(screen.queryByRole("complementary", { name: "校园侧栏" })).toBeNull();
  expect((input as HTMLTextAreaElement).value).toBe("这段复习问题尚未发送");
  expect(sendAiChatMessage).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "关闭辅助侧栏" }));
  expect(toggle.getAttribute("aria-expanded")).toBe("false");
});

it("消息轨迹入口必须切换到执行标签而不是保留浏览器", async () => {
  localStorage.setItem("ai-chat-last-active", "session-existing");
  vi.mocked(getAiChatSessions).mockResolvedValueOnce({
    items: [
      {
        id: "session-existing",
        title: "合成回归",
        model: "auto",
        thinking_depth: "standard",
        preset_id: "general",
      },
    ],
  });
  vi.mocked(getAiChatSession).mockResolvedValueOnce({
    id: "session-existing",
    title: "合成回归",
    model: "auto",
    thinking_depth: "standard",
    preset_id: "general",
    messages: [
      {
        id: "answer-1",
        role: "assistant",
        content: "合成轨迹入口",
        trace_id: trace.id,
        tool_runs: trace.tool_runs,
      },
    ],
    traces: [trace],
  });
  renderCampus(<AIChatView onBack={vi.fn()} />);
  await screen.findByText("合成轨迹入口");
  fireEvent(window, new Event("sjtu-open-ai-browser"));
  expect(
    screen.getByRole("tab", { name: "浏览器" }).getAttribute("aria-selected"),
  ).toBe("true");
  const detail = screen.getByRole("region", { name: /本轮执行详情/ });
  fireEvent.click(detail.querySelector("button")!);
  fireEvent.click(screen.getByRole("button", { name: "在侧栏查看完整记录" }));
  expect(
    screen.getByRole("tab", { name: "执行轨迹" }).getAttribute("aria-selected"),
  ).toBe("true");
  expect(screen.getByRole("complementary", { name: "执行轨迹" })).toBeTruthy();
});
