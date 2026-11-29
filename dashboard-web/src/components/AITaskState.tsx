import { Check, ClipboardList, LoaderCircle, X } from "lucide-react";
import type { AIChatSessionSummary } from "@/lib/types";

export function AITaskState({
  state = "unknown",
}: {
  state?: AIChatSessionSummary["task_state"];
}) {
  const labels = {
    running: "正在执行",
    completed: "本轮执行完成",
    failed: "执行失败",
    incomplete: "未完成",
    unknown: "完成状态待核实",
  };
  return (
    <span
      className="ai-session-task-icon"
      data-task-state={state}
      role="img"
      aria-label={labels[state]}
      title={labels[state]}
    >
      <ClipboardList size={17} aria-hidden="true" />
      <span className="ai-session-task-badge" aria-hidden="true">
        {state === "running" ? (
          <LoaderCircle className="animate-spin" />
        ) : state === "completed" ? (
          <Check />
        ) : state === "failed" ? (
          <X />
        ) : (
          <span className="ai-session-task-exclamation">!</span>
        )}
      </span>
    </span>
  );
}
