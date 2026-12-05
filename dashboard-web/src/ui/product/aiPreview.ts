import type { AIChatSession, AITaskSnapshot } from "@/lib/types";
import type { ProductData } from "./fixtures";
export function createAIPreview(data: ProductData) {
  let sessions: AIChatSession[] = [data.aiSession];
  const tasks = new Map<string, AITaskSnapshot>();
  return (action: string, payload: Record<string, unknown>): unknown => {
    if (action === "ai_chat_sessions")
      return {
        items: sessions.map(
          ({ messages: _messages, traces: _traces, ...summary }) => summary,
        ),
      };
    if (action === "ai_chat_session") {
      const session = sessions.find((s) => s.id === payload.session_id);
      if (!session) throw new Error("演示会话不存在");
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
      };
      sessions.unshift(session);
      return session;
    }
    if (action === "ai_chat_delete") {
      sessions = sessions.filter((s) => s.id !== payload.session_id);
      return { deleted: true };
    }
    if (action === "ai_chat_task_current") return { task: null };
    if (action === "ai_chat_stream_start") {
      const session = sessions.find((s) => s.id === payload.session_id);
      if (!session) throw new Error("请先选择演示会话");
      const now = new Date().toISOString(),
        taskId = crypto.randomUUID();
      const prompt = String(payload.content || "");
      const user = {
        id: crypto.randomUUID(),
        role: "user" as const,
        content: prompt,
        created_at: now,
      };
      const reply =
        data.settings.ai_reply_language === "en"
          ? "This preview uses the production chat interface with in-memory course data. Your next deadline is the text classification report; compare bag-of-words and TF-IDF with macro F1."
          : "这是组件库中的演示回复。我已查询合成课程资料：本周需完成文本分类实验报告，比较词袋与 TF-IDF 基线，并报告宏平均 F1 和误分类分析。\n\n来源：文本分析与大模型 / 第3讲 · 文本表示与分类.md";
      const trace = {
        ...data.aiSession.traces![0],
        id: crypto.randomUUID(),
        created_at: now,
        tool_runs: data.aiSession.traces![0].tool_runs.slice(0, 2),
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
      session.messages.push(user, assistant);
      session.traces?.push(trace);
      session.title = prompt.slice(0, 25) || session.title;
      session.updated_at = now;
      const { messages: _messages, traces: _traces, ...summary } = session;
      const snapshot: AITaskSnapshot = {
        task: {
          id: taskId,
          page_id: "ai-chat",
          capability_id: "chat",
          status: "completed",
          model: session.model,
          context: { page_id: "ai-chat" },
          result: {
            chat_result: {
              session: summary,
              trace,
              user_message: user,
              assistant_message: assistant,
            },
          },
          created_at: now,
          started_at: now,
          finished_at: now,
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
      tasks.set(taskId, snapshot);
      return snapshot;
    }
    if (action === "ai_task_status") {
      const task = tasks.get(String(payload.task_id));
      if (!task) throw new Error("演示任务不存在");
      return task;
    }
    return undefined;
  };
}
