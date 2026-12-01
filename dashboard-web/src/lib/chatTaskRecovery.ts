import type {
  AIChatSession,
  AIManagedAttachment,
  AIModel,
  AIThinkingDepth,
} from "@/lib/types";

export interface PendingChatRequest {
  sessionId: string;
  text: string;
  optimisticId: string;
  attachments: AIManagedAttachment[];
  model: AIModel;
  depth: AIThinkingDepth;
  presetId: string;
  skillIds?: string[];
  steeringTaskId?: string;
}
interface PersistedChatTask {
  taskId: string;
  request: PendingChatRequest;
}
const ACTIVE_CHAT_TASK_PREFIX = "ai-chat-running-task:";
export const CHAT_TASK_CHANGED_EVENT = "sjtu-chat-task-changed";
export function readPersistedChatTask(
  sessionId: string,
): PersistedChatTask | null {
  const key = `${ACTIVE_CHAT_TASK_PREFIX}${sessionId}`;
  const raw = window.localStorage.getItem(key);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as Partial<PersistedChatTask>;
    if (
      typeof parsed.taskId !== "string" ||
      !parsed.taskId ||
      !parsed.request ||
      parsed.request.sessionId !== sessionId
    ) {
      window.localStorage.removeItem(key);
      return null;
    }
    return parsed as PersistedChatTask;
  } catch {
    window.localStorage.removeItem(key);
    return null;
  }
}
export function persistChatTask(taskId: string, request: PendingChatRequest) {
  window.localStorage.setItem(
    `${ACTIVE_CHAT_TASK_PREFIX}${request.sessionId}`,
    JSON.stringify({ taskId, request } satisfies PersistedChatTask),
  );
  window.dispatchEvent(
    new CustomEvent(CHAT_TASK_CHANGED_EVENT, {
      detail: { sessionId: request.sessionId },
    }),
  );
}
export function clearPersistedChatTask(
  sessionId: string,
  taskId: string | null,
) {
  if (taskId && readPersistedChatTask(sessionId)?.taskId === taskId) {
    window.localStorage.removeItem(`${ACTIVE_CHAT_TASK_PREFIX}${sessionId}`);
  }
}
export function reconcileChatTask(session: AIChatSession) {
  const task = session.active_task;
  if (!task) return;
  const original = session.messages.find(
    (message) => message.id === task.user_message_id && message.role === "user",
  );
  if (!original) return;
  const saved = readPersistedChatTask(session.id);
  persistChatTask(task.id, {
    sessionId: session.id,
    text: original.content,
    optimisticId: original.id,
    attachments: original.attachments ?? [],
    model: session.model as AIModel,
    depth: session.thinking_depth,
    presetId: session.preset_id,
    skillIds: saved?.taskId === task.id ? saved.request.skillIds : undefined,
  });
}
