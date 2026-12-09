import type {
  AIChatSendResult,
  AIChatSession,
  AITaskSnapshot,
} from "@/lib/types";
import type { ProductData } from "./fixtures";

/** 只推进内存任务；不建立计时器、真实模型请求或后台进程。 */
export function createAIPreview(data: ProductData, durationMs = 1500) {
  let sessions: AIChatSession[] = [data.aiSession];
  const tasks = new Map<
    string,
    {
      snapshot: AITaskSnapshot;
      result: AIChatSendResult;
      session: AIChatSession;
      started: number;
    }
  >();
  const appendEvent = (
    snapshot: AITaskSnapshot,
    kind: string,
    payload: Record<string, unknown>,
  ) => {
    const sequence = snapshot.next_sequence + 1;
    snapshot.events.push({
      sequence,
      kind,
      payload,
      created_at: new Date().toISOString(),
    });
    snapshot.next_sequence = sequence;
  };
  const advance = (
    entry: typeof tasks extends Map<string, infer T> ? T : never,
  ) => {
    const { snapshot, result, session, started } = entry;
    if (snapshot.task.status !== "running") return;
    const elapsed = Date.now() - started;
    const split = Math.ceil(result.assistant_message.content.length / 2);
    if (elapsed >= 500 && snapshot.next_sequence < 2)
      appendEvent(snapshot, "content_delta", {
        delta: result.assistant_message.content.slice(0, split),
      });
    if (elapsed < durationMs) return;
    appendEvent(snapshot, "content_delta", {
      delta: result.assistant_message.content.slice(split),
    });
    snapshot.task.status = "completed";
    snapshot.task.finished_at = new Date().toISOString();
    snapshot.task.result = { chat_result: result };
    session.messages.push(result.assistant_message);
    session.traces.push(result.trace);
    session.active_task = null;
    session.task_state = "completed";
    session.updated_at = snapshot.task.finished_at;
  };
  const read = (
    entry: typeof tasks extends Map<string, infer T> ? T : never,
    after = 0,
  ) => {
    advance(entry);
    return {
      ...entry.snapshot,
      events: entry.snapshot.events.filter((event) => event.sequence > after),
    };
  };
  return (action: string, payload: Record<string, unknown>): unknown => {
    if (action === "ai_chat_sessions") {
      for (const task of tasks.values()) advance(task);
      return {
        items: sessions.map(
          ({
            messages: _messages,
            traces: _traces,
            active_task: _active,
            ...summary
          }) => summary,
        ),
      };
    }
    if (action === "ai_chat_session") {
      const session = sessions.find((s) => s.id === payload.session_id);
      if (!session) throw new Error("演示会话不存在");
      if (session.active_task) {
        const task = tasks.get(session.active_task.id);
        if (task) advance(task);
      }
      return session;
    }
    if (action === "ai_chat_new") {
      const session: AIChatSession = {
        id: crypto.randomUUID(),
        title: "新对话",
        model: String(payload.model || "deepseek-chat"),
        preset_id: String(payload.preset_id || "general"),
        thinking_depth: "standard",
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
        messages: [],
        traces: [],
        active_task: null,
      };
      sessions.unshift(session);
      return session;
    }
    if (action === "ai_chat_delete") {
      for (const [id, task] of tasks)
        if (task.session.id === payload.session_id) tasks.delete(id);
      sessions = sessions.filter((s) => s.id !== payload.session_id);
      return { deleted: true };
    }
    if (action === "ai_chat_task_current") {
      const entry = Array.from(tasks.values()).find(
        (task) =>
          task.session.id === payload.session_id &&
          task.snapshot.task.status === "running",
      );
      return { task: entry ? read(entry).task : null };
    }
    if (action === "ai_chat_stream_start") {
      const session = sessions.find((s) => s.id === payload.session_id);
      if (!session) throw new Error("请先选择演示会话");
      if (session.active_task) {
        const active = tasks.get(session.active_task.id);
        if (active) advance(active);
        if (session.active_task) throw new Error("此演示会话仍有任务在运行");
      }
      const now = new Date().toISOString(),
        taskId = crypto.randomUUID();
      const prompt = String(payload.content || "");
      const user = {
        id: crypto.randomUUID(),
        role: "user" as const,
        content: prompt,
        created_at: now,
      };
      const reply = /水[源苑]|高数|微积分/.test(prompt)
        ? "以下为本项目自编合成帖子中的建议：\n\n1. 按知识点整理错题，区分概念、计算与题型问题。\n2. 复习极限、导数和积分的基本方法，保留适用条件。\n3. 用限时整卷检验时间分配，再独立重做错题。\n\n来源：[高数期末复习：从错题到整卷](https://shuiyuan.sjtu.edu.cn/t/101) · 演示同学甲 · 2026-12-08。演示仅展示引用格式，链接不代表真实已读取的社区帖子。当前读取 2 条合成回复，其余 2 条可在社区阅读中继续读取。 "
        : data.settings.ai_reply_language === "en"
          ? "This preview uses the production chat interface with in-memory course data. Your next deadline is the text classification report; compare bag-of-words and TF-IDF with macro F1."
          : "这是组件库中的演示回复。我已查询合成课程资料：本周需完成文本分类实验报告，比较词袋与 TF-IDF 基线，并报告宏平均 F1 和误分类分析。\n\n来源：文本分析与大模型 / 第3讲 · 文本表示与分类.md";
      const trace = {
        ...data.aiSession.traces[0],
        id: crypto.randomUUID(),
        created_at: now,
        tool_runs: data.aiSession.traces[0].tool_runs.slice(0, 2),
      };
      const assistant = {
        id: crypto.randomUUID(),
        role: "assistant" as const,
        content: reply,
        model: session.model,
        trace_id: trace.id,
        tool_runs: trace.tool_runs,
        created_at: now,
      };
      session.messages.push(user);
      session.title = prompt.slice(0, 25) || session.title;
      session.updated_at = now;
      session.active_task = {
        id: taskId,
        status: "running",
        user_message_id: user.id,
        cancel_requested: false,
      };
      session.task_state = "running";
      const {
        messages: _messages,
        traces: _traces,
        active_task: _active,
        ...summary
      } = session;
      const result: AIChatSendResult = {
        session: { ...summary, task_state: "completed" },
        trace,
        user_message: user,
        assistant_message: assistant,
      };
      const snapshot: AITaskSnapshot = {
        task: {
          id: taskId,
          page_id: "ai-chat",
          capability_id: "chat",
          status: "running",
          model: session.model,
          context: { page_id: "ai-chat" },
          created_at: now,
          started_at: now,
          cancel_requested: false,
          budget: { input_tokens: 0, output_tokens: 0, max_model_calls: 0 },
          usage: {
            model_calls: 0,
            prompt_tokens: 0,
            completion_tokens: 0,
            total_tokens: 0,
            charged_output_tokens: 0,
            unknown_usage_calls: 0,
            status: "demo",
          },
        },
        events: [],
        next_sequence: 0,
      };
      appendEvent(snapshot, "status", {
        state: "running",
        message: "正在读取合成课程资料…",
      });
      const entry = { snapshot, result, session, started: Date.now() };
      tasks.set(taskId, entry);
      return read(entry);
    }
    if (action === "ai_task_status" || action === "ai_task_cancel") {
      const task = tasks.get(String(payload.task_id));
      if (!task) throw new Error("演示任务不存在");
      advance(task);
      if (
        action === "ai_task_cancel" &&
        task.snapshot.task.status === "running"
      ) {
        task.snapshot.task.cancel_requested = true;
        task.snapshot.task.status = "cancelled";
        task.snapshot.task.finished_at = new Date().toISOString();
        task.session.active_task = null;
        task.session.task_state = "incomplete";
        appendEvent(task.snapshot, "status", {
          state: "cancelled",
          message: "演示任务已停止",
        });
      }
      return read(task, Number(payload.after_sequence ?? 0));
    }
    return undefined;
  };
}
