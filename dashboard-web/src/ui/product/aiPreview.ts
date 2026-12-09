import type {
  AIChatSendResult,
  AIChatSession,
  AIChatSteerResult,
  AITaskSnapshot,
} from "@/lib/types";
import type { ProductData } from "./fixtures";
import {
  createGalleryArtworks,
  getGalleryAIContext,
} from "./galleryArtworkPreview";

import { galleryManagedAttachments } from "./galleryResourceReader";

/** 只推进内存任务；不建立计时器、真实模型请求或后台进程。 */
export function createAIPreview(data: ProductData, durationMs = 1500) {
  let sessions: AIChatSession[] = [data.aiSession];
  const artworks = createGalleryArtworks(data);
  const tasks = new Map<
    string,
    {
      snapshot: AITaskSnapshot;
      result: AIChatSendResult;
      session: AIChatSession;
      started: number;
      artwork: ReturnType<typeof artworks.prepare>;
      prompt: string;
      emittedLength: number;
      attachmentIds: number[];
      steering: Map<string, AIChatSteerResult>;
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
    if (elapsed >= 500 && entry.emittedLength === 0) {
      appendEvent(snapshot, "content_delta", {
        delta: result.assistant_message.content.slice(0, split),
      });
      entry.emittedLength = split;
    }
    if (elapsed < durationMs) return;
    appendEvent(snapshot, "content_delta", {
      delta: result.assistant_message.content.slice(entry.emittedLength),
    });
    snapshot.task.status = "completed";
    snapshot.task.finished_at = new Date().toISOString();
    snapshot.task.result = { chat_result: result };
    artworks.publish(entry.artwork);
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
    const artworkResult = artworks.dispatch(action, payload);
    if (artworkResult !== undefined) return artworkResult;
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
      const prompt = String(payload.content || "").trim();
      if (!prompt) throw new Error("请输入演示消息");
      const attachmentIds = Array.isArray(payload.attachment_ids)
        ? payload.attachment_ids.filter(
            (id): id is number => typeof id === "number",
          )
        : [];
      const attachments = galleryManagedAttachments().filter((item) =>
        attachmentIds.includes(item.id),
      );
      if (attachmentIds.length !== attachments.length)
        throw new Error("部分演示附件已不可用，请移除后重试");
      const artwork = artworks.prepare(prompt, now, attachmentIds);
      const source = getGalleryAIContext(prompt, attachmentIds);
      const user = {
        id: crypto.randomUUID(),
        role: "user" as const,
        content: prompt,
        attachments,
        created_at: now,
      };
      const reply = artwork
        ? "AI 仿真输出：已生成「" +
          artwork.change.path +
          "」。请在下方作品卡片阅读正文、预览文件并确认或放弃。\n\n作品仅保存在隔离演示内存；可以继续提问生成独立版本。"
        : /水[源苑]|高数|微积分/.test(prompt)
          ? "以下为本项目自编合成帖子中的建议：\n\n1. 按知识点整理错题，区分概念、计算与题型问题。\n2. 复习极限、导数和积分的基本方法，保留适用条件。\n3. 用限时整卷检验时间分配，再独立重做错题。\n\n来源：[高数期末复习：从错题到整卷](https://shuiyuan.sjtu.edu.cn/t/101) · 演示同学甲 · 2026-12-08。演示仅展示引用格式，链接不代表真实已读取的社区帖子。当前读取 2 条合成回复，其余 2 条可在社区阅读中继续读取。 "
          : source
            ? "AI 仿真输出：以下为本机已导出资料的实际正文节选，没有调用真实模型。\n\n来源：" +
              source.course +
              " / " +
              source.name +
              "\n\n" +
              source.text!.slice(0, 900) +
              "\n\n可以继续输入“生成 Word 复习计划”，查看可预览的作品。"
            : data.settings.ai_reply_language === "en"
              ? "This preview uses the production chat interface with in-memory course data. Your next deadline is the text classification report; compare bag-of-words and TF-IDF with macro F1."
              : "这是组件库中的演示回复。我已查询合成课程资料：本周需完成文本分类实验报告，比较词袋与 TF-IDF 基线，并报告宏平均 F1 和误分类分析。\n\n来源：文本分析与大模型 / 第3讲 · 文本表示与分类.md";
      const trace = {
        ...data.aiSession.traces[0],
        id: crypto.randomUUID(),
        created_at: now,
        tool_runs: [
          ...(source && !/水[源苑]|高数|微积分/.test(prompt)
            ? [
                {
                  tool_name: "read_local_resource",
                  phase: "prefetch" as const,
                  status: "ok" as const,
                  arguments_summary: {
                    resource_id: source.id,
                    source: "本机已导出课程资料",
                  },
                  result_summary: {
                    name: source.name,
                    course: source.course,
                    excerpt_chars: Math.min(
                      source.text!.length,
                      artwork ? 1400 : 900,
                    ),
                    simulation: false,
                  },
                  duration_ms: 0,
                },
              ]
            : artwork
              ? []
              : data.aiSession.traces[0].tool_runs.slice(0, 2)),
          ...(artwork ? [artwork.run] : []),
        ],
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
        message: artwork
          ? "AI 仿真：正在整理隔离学习作品…"
          : source
            ? "AI 仿真：正在读取本机已导出课程资料…"
            : "AI 仿真：正在读取合成课程资料…",
      });
      const entry = {
        snapshot,
        result,
        session,
        started: Date.now(),
        artwork,
        prompt,
        emittedLength: 0,
        attachmentIds,
        steering: new Map<string, AIChatSteerResult>(),
      };
      tasks.set(taskId, entry);
      return read(entry);
    }
    if (action === "ai_chat_steer") {
      const entry = tasks.get(String(payload.task_id));
      if (!entry || entry.session.id !== payload.session_id)
        throw new Error("演示任务与会话不匹配");
      const requestId = String(payload.request_id || "");
      const previous = entry.steering.get(requestId);
      if (previous) return previous;
      advance(entry);
      if (entry.snapshot.task.status !== "running")
        throw new Error("演示任务已结束，补充内容请作为新消息发送");
      const content = String(payload.content || "").trim();
      if (!content || !requestId)
        throw new Error("请输入补充指令并提供请求编号");
      const incomingIds = Array.isArray(payload.attachment_ids)
        ? payload.attachment_ids.filter(
            (id): id is number => typeof id === "number",
          )
        : [];
      const attachments = galleryManagedAttachments().filter((item) =>
        incomingIds.includes(item.id),
      );
      if (attachments.length !== incomingIds.length)
        throw new Error("部分演示附件已不可用，请移除后重试");
      const user = {
        id: crypto.randomUUID(),
        role: "user" as const,
        content,
        attachments,
        created_at: new Date().toISOString(),
      };
      entry.session.messages.push(user);
      entry.prompt += "\n补充指令：" + content;
      entry.attachmentIds = [
        ...new Set([...entry.attachmentIds, ...incomingIds]),
      ];
      entry.artwork = artworks.prepare(
        entry.prompt,
        user.created_at,
        entry.attachmentIds,
      );
      entry.result.assistant_message.content +=
        "\n\n已纳入补充指令（AI 仿真）：" + content;
      entry.result.trace.tool_runs = [
        ...entry.result.trace.tool_runs.filter(
          (run) =>
            !["propose_file_change", "propose_office_document"].includes(
              run.tool_name,
            ),
        ),
        ...(entry.artwork ? [entry.artwork.run] : []),
      ];
      entry.result.assistant_message.tool_runs = entry.result.trace.tool_runs;
      entry.started = Date.now();
      entry.emittedLength = 0;
      appendEvent(entry.snapshot, "response_reset", {});
      appendEvent(entry.snapshot, "status", {
        state: "continuing",
        message: "AI 仿真：补充指令已纳入，正在更新作品",
      });
      const result = { task_id: entry.snapshot.task.id, user_message: user };
      entry.steering.set(requestId, result);
      return result;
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
