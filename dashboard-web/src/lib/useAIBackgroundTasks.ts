import { useEffect, useState } from "react";
import { AI_CHAT_STREAM_EVENT } from "@/lib/api";
import { mayContainCredential } from "@/lib/sensitiveConfig";
import type { AITaskNotice } from "@/lib/useAITaskNotifications";

export function taskNoticeFromEvent(
  detail: Record<string, unknown>,
): AITaskNotice | null {
  if (
    typeof detail.task_id !== "string" ||
    !detail.task_id ||
    detail.task_id.length > 256 ||
    typeof detail.session_id !== "string" ||
    !detail.session_id ||
    detail.session_id.length > 256
  )
    return null;
  let status: AITaskNotice["status"];
  let message: string | undefined;
  if (detail.type === "complete") {
    status = "completed";
    if (typeof detail.summary === "string" && detail.summary.trim()) {
      const text = detail.summary
        .replace(/[#*_\x60]/g, "")
        .replace(/\s+/g, " ")
        .trim();
      if (!mayContainCredential(text)) message = text.slice(0, 160);
    }
  } else if (detail.type === "failed") {
    status = "failed";
  } else if (detail.type === "unavailable") {
    status = "unavailable";
  } else if (
    detail.type === "status" &&
    (detail.status as { state?: unknown } | undefined)?.state ===
      "waiting_confirmation"
  ) {
    status = "needs_input";
    message = "有配置等待确认，返回对话继续。";
  } else return null;
  return {
    id: JSON.stringify([detail.task_id, status]),
    taskId: detail.task_id,
    sessionId: detail.session_id,
    status,
    ...(typeof detail.session_title === "string" &&
    !mayContainCredential(detail.session_title)
      ? { sessionTitle: detail.session_title.slice(0, 80) }
      : {}),
    ...(message ? { message } : {}),
  };
}

// App lives longer than an individual workspace and observes every task.
export function useAIBackgroundTasks() {
  const [notices, setNotices] = useState<AITaskNotice[]>([]);
  const [foreground, setForeground] = useState(
    () => !document.hidden && document.hasFocus(),
  );
  useEffect(() => {
    const receive = (event: Event) => {
      const detail = (event as CustomEvent).detail;
      if (!detail || typeof detail !== "object") return;
      const notice = taskNoticeFromEvent(detail);
      if (!notice) return;
      setNotices((current) =>
        [
          ...current.filter((item) => item.taskId !== notice.taskId),
          notice,
        ].slice(-64),
      );
    };
    const visibility = () =>
      setForeground(!document.hidden && document.hasFocus());
    window.addEventListener(AI_CHAT_STREAM_EVENT, receive);
    window.addEventListener("focus", visibility);
    window.addEventListener("blur", visibility);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      window.removeEventListener(AI_CHAT_STREAM_EVENT, receive);
      window.removeEventListener("focus", visibility);
      window.removeEventListener("blur", visibility);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, []);
  return { notices, foreground };
}
