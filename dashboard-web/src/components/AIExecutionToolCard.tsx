import { ChevronRight, CircleSlash2, Wrench } from "lucide-react";
import { memo, useState } from "react";
import { ExecutionNote } from "@/components/AIExecutionNote";
import { ToolResultPreview } from "@/components/AIExecutionToolPreview";
import {
  compactJson,
  formatToolDuration,
  toolArgumentHint,
  toolIcons,
  toolLabel,
  toolResultLabel,
} from "@/components/AIExecutionTools";
import type { AIToolRun } from "@/lib/types";

export const TraceRun = memo(function TraceRun({
  run,
  defaultOpen = false,
}: {
  run: AIToolRun;
  defaultOpen?: boolean;
}) {
  const ok = run.status === "ok";
  const [userOpen, setOpen] = useState<boolean | null>(null);
  const open = userOpen ?? defaultOpen;
  const Icon = toolIcons[run.tool_name] ?? Wrench;
  const hint = toolArgumentHint(run);
  const duration = formatToolDuration(run.duration_ms);
  const recordedAt = run.started_at ?? run.created_at;
  const normalizedTime = recordedAt?.replace(
    /^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)$/,
    "$1Z",
  );
  const date = normalizedTime ? new Date(normalizedTime) : null;
  const validDate = date && Number.isFinite(date.getTime()) ? date : null;
  const summary =
    run.result_summary && typeof run.result_summary === "object"
      ? (run.result_summary as Record<string, unknown>)
      : {};
  const campus =
    run.tool_name.startsWith("campus_") ||
    run.tool_name.startsWith("propose_campus_");
  const businessStatus = summary.business_status ?? summary.status;
  const resultLabel = campus
    ? [
        `调用：${run.status}`,
        typeof businessStatus === "string"
          ? `${typeof summary.business_status === "string" ? "业务状态" : "结果状态"}：${businessStatus}`
          : "",
        typeof summary.verified === "boolean"
          ? `业务核验 verified=${summary.verified}`
          : "",
        typeof summary.error === "string" ? summary.error : "",
      ]
        .filter(Boolean)
        .join(" · ")
    : toolResultLabel(run);
  return (
    <>
      <ExecutionNote text={run.progress_text} />
      <details
        className={ok ? "ai-tool-run" : "ai-tool-run is-rejected"}
        open={open}
        onToggle={(event) => {
          if (event.target === event.currentTarget)
            setOpen(event.currentTarget.open);
        }}
      >
        <summary>
          <span
            className={ok ? "ai-tool-icon is-ok" : "ai-tool-icon is-rejected"}
          >
            {ok ? <Icon aria-hidden /> : <CircleSlash2 aria-hidden="true" />}
          </span>
          <span className="ai-tool-run-copy">
            <strong>
              {toolLabel(run.tool_name)}
              {hint && <em className="ai-tool-hint">{hint}</em>}
            </strong>
            <span>
              {resultLabel}
              {validDate ? (
                <time
                  className="ai-tool-duration"
                  dateTime={validDate.toISOString()}
                  title={`${run.started_at ? "执行时间" : "记录时间"}（本地）：${validDate.toLocaleString("zh-CN")}`}
                >
                  {" · "}
                  {validDate.toLocaleString("zh-CN", {
                    month: "2-digit",
                    day: "2-digit",
                    hour: "2-digit",
                    minute: "2-digit",
                    second: "2-digit",
                    hour12: false,
                  })}
                </time>
              ) : null}
              {duration && (
                <span className="ai-tool-duration"> · {duration}</span>
              )}
            </span>
          </span>
          <span
            className={
              run.phase === "prefetch"
                ? "ai-tool-phase is-prefetch"
                : "ai-tool-phase is-model"
            }
          >
            {run.phase === "prefetch" ? "预检索" : "模型调用"}
          </span>
          <ChevronRight className="ai-tool-caret" aria-hidden="true" />
        </summary>
        {campus && !ok ? null : <ToolResultPreview run={run} />}
        <details className="ai-tool-technical">
          <summary>查看技术详情</summary>
          <div className="ai-tool-detail">
            {Boolean(
              run.task_id || run.sequence !== undefined || run.call_id,
            ) && (
              <div>
                <span>任务事件</span>
                <pre>
                  {compactJson({
                    task_id: run.task_id,
                    session_id: run.session_id,
                    sequence: run.sequence,
                    call_id: run.call_id,
                    created_at: run.created_at,
                    started_at: run.started_at,
                    finished_at: run.finished_at,
                  })}
                </pre>
              </div>
            )}
            <div>
              <span>安全参数</span>
              <pre>{compactJson(run.arguments_summary)}</pre>
            </div>
            <div>
              <span>结果摘要</span>
              <pre>{compactJson(run.result_summary)}</pre>
            </div>
          </div>
        </details>
      </details>
    </>
  );
});
