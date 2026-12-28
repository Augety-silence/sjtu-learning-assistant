import type { PendingChatRequest } from "./chatTaskRecovery";
import type { AIChatPreferences } from "./types";

export interface CompletedResultIssue {
  request?: PendingChatRequest;
  taskId: string | null;
  message: string;
}
const COMPLETED_RESULTS_KEY = "ai-chat-completed-results";
const COMPLETED_RESULT_NOTICE =
  "任务已完成，但回复数据不完整。已保留已有内容和执行记录。";
export function readCompletedResultIssues(): Map<string, CompletedResultIssue> {
  try {
    const saved: unknown = JSON.parse(
      window.localStorage.getItem(COMPLETED_RESULTS_KEY) || "[]",
    );
    if (!Array.isArray(saved)) return new Map();
    return new Map(
      saved
        .slice(-20)
        .flatMap((item) =>
          item &&
          typeof item.sessionId === "string" &&
          item.sessionId.length > 0 &&
          item.sessionId.length <= 256 &&
          typeof item.taskId === "string" &&
          item.taskId.length > 0 &&
          item.taskId.length <= 256
            ? [
                [
                  item.sessionId,
                  { taskId: item.taskId, message: COMPLETED_RESULT_NOTICE },
                ] as const,
              ]
            : [],
        ),
    );
  } catch {
    return new Map();
  }
}
export function persistCompletedResultIssues(
  issues: Map<string, CompletedResultIssue>,
) {
  try {
    const saved = [...issues]
      .flatMap(([sessionId, issue]) =>
        sessionId.length <= 256 && issue.taskId && issue.taskId.length <= 256
          ? [{ sessionId, taskId: issue.taskId }]
          : [],
      )
      .slice(-20);
    if (saved.length)
      window.localStorage.setItem(COMPLETED_RESULTS_KEY, JSON.stringify(saved));
    else window.localStorage.removeItem(COMPLETED_RESULTS_KEY);
    return true;
  } catch {
    return false;
  }
}
export function chatPreferences(
  settings: AIChatPreferences,
): AIChatPreferences {
  return {
    ai_chat_send_shortcut: settings.ai_chat_send_shortcut,
    ai_reply_language: settings.ai_reply_language,
    ai_attachment_context_budget: settings.ai_attachment_context_budget,
    ai_auto_open_activity: settings.ai_auto_open_activity,
    ai_code_line_numbers: settings.ai_code_line_numbers,
  };
}
