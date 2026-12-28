import { useCallback, useEffect, useRef } from "react";
import { type ToastKind, useToast } from "@/components/Toast";
import { aiTaskSummary } from "@/lib/aiTaskSummary";
import { uiClock } from "@/lib/uiClock";

export interface AITaskNotice {
  id: string;
  taskId: string;
  sessionId: string;
  status: "completed" | "needs_input" | "failed" | "unavailable";
  sessionTitle?: string;
  message?: string;
}

export interface AITaskNotificationOptions {
  notices: readonly AITaskNotice[];
  isAIViewActive: boolean;
  activeSessionId?: string | null;
  onOpenSession: (sessionId: string) => void;
}

interface UnreadNotice {
  notice: AITaskNotice;
  replayed: boolean;
}

const noticePresentation: Record<
  AITaskNotice["status"],
  { kind: ToastKind; message: string }
> = {
  completed: { kind: "success", message: "AI 回复已就绪。" },
  needs_input: { kind: "info", message: "AI 任务需要补充信息。" },
  failed: { kind: "error", message: "AI 任务出错，请回到对话查看。" },
  unavailable: { kind: "info", message: "暂时无法读取 AI 任务状态。" },
};
const MAX_RESTORED_NOTICES = 4;
const MAX_SEEN_NOTICES = 256;
const MAX_UNREAD_NOTICES = 64;

function noticeText(value: string | undefined, limit: number) {
  if (typeof value !== "string") return "";
  const text = value.replace(/\s+/g, " ").trim();
  return text.length > limit ? `${text.slice(0, limit)}…` : text;
}

// 全局任务宿主提供状态变化；这里只负责通知，不轮询或重新发送任务。
export function useAITaskNotifications(options: AITaskNotificationOptions) {
  const { showToast, dismissToast } = useToast();
  const latest = useRef(options);
  latest.current = options;
  const seen = useRef(new Set<string>());
  const unread = useRef(new Map<string, UnreadNotice>());

  const show = useCallback(
    (record: UnreadNotice) => {
      const { notice } = record;
      const presentation = noticePresentation[notice.status];
      const title = noticeText(notice.sessionTitle, 12);
      const message = aiTaskSummary(notice.message) || presentation.message;
      const toastId = `ai-task:${notice.taskId}`;
      showToast({
        id: toastId,
        kind: presentation.kind,
        message: noticeText(title ? `${title}：${message}` : message, 56),
        duration: 15_000,
        action: {
          label: "返回对话",
          onClick: () => {
            unread.current.delete(toastId);
            latest.current.onOpenSession(notice.sessionId);
          },
        },
      });
    },
    [showToast],
  );

  useEffect(() => {
    const { notices, isAIViewActive, activeSessionId } = options;
    if (isAIViewActive && activeSessionId) {
      for (const [id, record] of unread.current) {
        if (record.notice.sessionId === activeSessionId) {
          unread.current.delete(id);
          dismissToast(id);
        }
      }
    }
    for (const notice of notices) {
      if (
        !notice ||
        typeof notice.id !== "string" ||
        !notice.id ||
        typeof notice.taskId !== "string" ||
        !notice.taskId ||
        typeof notice.sessionId !== "string" ||
        !notice.sessionId ||
        !Object.hasOwn(noticePresentation, notice.status)
      )
        continue;
      const key = JSON.stringify([notice.id, notice.status]);
      if (seen.current.has(key)) continue;
      seen.current.add(key);
      if (seen.current.size > MAX_SEEN_NOTICES) {
        const oldest = seen.current.values().next().value;
        if (oldest !== undefined) seen.current.delete(oldest);
      }
      if (isAIViewActive && activeSessionId === notice.sessionId) continue;
      const record = { notice, replayed: false };
      const toastId = `ai-task:${notice.taskId}`;
      unread.current.delete(toastId);
      unread.current.set(toastId, record);
      if (unread.current.size > MAX_UNREAD_NOTICES) {
        const oldest = unread.current.keys().next().value;
        if (oldest !== undefined) unread.current.delete(oldest);
      }
      show(record);
    }
  }, [
    options.notices,
    options.isAIViewActive,
    options.activeSessionId,
    dismissToast,
    show,
  ]);

  useEffect(() => {
    let timer: number | null = null;
    const restore = () => {
      if (timer !== null) return;
      // 等 App 同步实际可见会话，避免刚返回目标对话时重复提醒。
      timer = uiClock.setTimeout(() => {
        timer = null;
        if (document.hidden || !document.hasFocus()) return;
        const { isAIViewActive, activeSessionId } = latest.current;
        let restored = 0;
        for (const [id, record] of unread.current) {
          if (isAIViewActive && activeSessionId === record.notice.sessionId) {
            unread.current.delete(id);
            dismissToast(id);
          } else if (!record.replayed && restored < MAX_RESTORED_NOTICES) {
            // 与 Toast 可见容量一致，其余保留后续窗口恢复机会。
            restored += 1;
            record.replayed = true;
            show(record);
          }
        }
      }, 0);
    };
    window.addEventListener("focus", restore);
    document.addEventListener("visibilitychange", restore);
    return () => {
      window.removeEventListener("focus", restore);
      document.removeEventListener("visibilitychange", restore);
      if (timer !== null) uiClock.clearTimeout(timer);
    };
  }, [dismissToast, show]);
}
