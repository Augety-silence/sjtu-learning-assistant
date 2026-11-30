import { Check, CircleAlert, LoaderCircle } from "lucide-react";
import type { CourseRecoveryProgress as Progress } from "@/lib/types";

const phases: Record<string, string> = {
  repairing_content: "启用正文优先与内容结构修复",
  local_text_fallback: "AI复核未完成，正在保留可阅读正文",
  source_only: "已保存可阅读正文，AI总结与视觉复核未完成",
  submitting: "正在提交这份课件的恢复请求",
  queued: "已加入队列，等待当前处理结束",
  checking_source: "检查原课件与已有稿",
  checking_checkpoints: "核验并复用已保存的检查点",
  extracting_text: "提取本地正文",
  rendering_pages: "渲染并处理课件页面",
  waiting_model: "等待模型响应（含接口限流等待）",
  model_returned: "模型已返回，校验并保存结果",
  page_saved: "已保存页面检查点",
  summarizing: "整理正文并复核来源",
  saving_markdown: "写入 Markdown 并更新知识库",
  completed: "恢复已完成",
  paused: "本次处理已暂停，检查点已保留",
  failed: "本次恢复未完成",
  cancelled: "已取消选择",
};

export function CourseRecoveryProgress({ value }: { value: Progress }) {
  const active = ["submitting", "queued", "running"].includes(value.status);
  const phase = value.phase ?? value.status;
  const elapsed = value.started_at
    ? Math.max(
        0,
        Math.floor((Date.now() - Date.parse(value.started_at)) / 1000),
      )
    : 0;
  return (
    <div className="course-recovery-progress" data-status={value.status}>
      <p role="status">
        {active ? (
          <LoaderCircle className="ai-spin" aria-hidden="true" />
        ) : value.status === "completed" ? (
          <Check aria-hidden="true" />
        ) : (
          <CircleAlert aria-hidden="true" />
        )}
        <span>{phases[phase] ?? "正在处理这份课件"}</span>
        {active && elapsed > 0 && (
          <span className="course-recovery-time">{elapsed} 秒</span>
        )}
      </p>
      {value.strategy && (
        <p className="course-recovery-meta">{value.strategy}</p>
      )}
      {value.outcome && <p>{value.outcome}</p>}
      {value.fallback_error && (
        <p role="alert">本地正文保存也未完成：{value.fallback_error}</p>
      )}
      {value.total_pages !== undefined && (
        <div className="course-recovery-pages">
          <span>
            已保存页稿 {value.completed_pages ?? 0}/{value.total_pages}
          </span>
          <progress
            value={value.completed_pages ?? 0}
            max={Math.max(1, value.total_pages)}
            aria-label="此课件页稿进度"
          />
        </div>
      )}
      {(value.calls !== undefined || value.attempt) && (
        <p className="course-recovery-meta">
          {value.calls !== undefined && (
            <>
              本次模型请求 {value.calls}
              {value.max_calls ? `/${value.max_calls}` : ""}
            </>
          )}
          {Boolean(value.attempt) && <> · 累计第 {value.attempt} 次处理</>}
          {value.model && <> · {value.model}</>}
        </p>
      )}
      {value.error && <p role="alert">{value.error}</p>}
      {!!value.steps?.length && (
        <details className="course-recovery-steps">
          <summary>查看本次处理步骤</summary>
          <ol>
            {value.steps.map((step, index) => (
              <li key={`${step.at}-${index}`}>
                <span>
                  {phases[step.phase] ?? "处理检查点"}
                  {step.current_page ? ` · 第 ${step.current_page} 页` : ""}
                  {step.calls ? ` · 请求 ${step.calls}` : ""}
                </span>
                <time dateTime={step.at}>
                  {new Date(step.at).toLocaleTimeString("zh-CN", {
                    hour12: false,
                  })}
                </time>
              </li>
            ))}
          </ol>
        </details>
      )}
    </div>
  );
}
