import { Check, KeyRound, LoaderCircle, Settings2, X } from "lucide-react";
import { useEffect, useState } from "react";
import { AI_CONFIG_RESOLVED_EVENT } from "@/lib/aiConfigEvents";
import { getAiConfigChange } from "@/lib/api";
import { SETTINGS_CHANGED_EVENT } from "@/lib/chatDisplay";
import type { AIConfigChange, AIToolRun } from "@/lib/types";
import { uiClock } from "@/lib/uiClock";

export function configChangeIds(runs: AIToolRun[] | undefined): string[] {
  return [
    ...new Set(
      (runs ?? []).flatMap((run) => {
        const id =
          run.result_summary && typeof run.result_summary === "object"
            ? (run.result_summary as Record<string, unknown>).proposal_id
            : undefined;
        return ["propose_system_config", "propose_campus_web_action"].includes(
          run.tool_name,
        ) &&
          run.status === "ok" &&
          typeof id === "string" &&
          /^(web-)?[a-f0-9]{32}$/.test(id)
          ? [id]
          : [];
      }),
    ),
  ];
}
const labels: Record<AIConfigChange["status"], string> = {
  pending: "待确认",
  applied: "已保存",
  rejected: "已放弃",
  expired: "密钥已过期",
  conflict: "设置已变化",
  applying: "请核对设置",
  failed: "保存未确认",
};
const webLabels: Record<AIConfigChange["status"], string> = {
  pending: "待确认",
  applied: "已执行，待核对",
  rejected: "已放弃",
  expired: "操作已过期",
  conflict: "页面已变化",
  applying: "正在执行",
  failed: "执行未确认",
};
const fields: Record<string, string> = {
  ai_base_url: "API 网址",
  ai_model: "模型",
  asr_endpoint: "语音 API 网址",
  asr_model: "语音模型",
  asr_provider: "语音输入来源",
  campus_web_access_mode: "浏览器访问权限",
  auto_download_current_term: "本学期自动下载",
  organize_by_category: "按资料类型归档",
  canvas_skipped_course_ids: "跳过同步的课程",
  ai_attachment_context_budget: "附件上下文用量",
  ai_auto_open_activity: "自动展开执行过程",
  ai_code_line_numbers: "显示代码行号",
  mail_account: "邮箱账号",
  theme_mode: "主题",
  ai_chat_font_size: "对话字号",
  ai_reply_language: "回复语言",
  ai_chat_send_shortcut: "发送快捷键",
  mail_block_external_resources: "阻止外部邮件资源",
};
function displayValue(
  key: string,
  value: AIConfigChange["changes"][string] | undefined,
): string {
  if (value === undefined) return "未设置";
  if (typeof value === "boolean") return value ? "开启" : "关闭";
  if (Array.isArray(value)) return value.length ? value.join("、") : "无";
  if (key === "asr_provider")
    return value === "sjtu" ? "交大转录" : "自定义 API";
  if (key === "campus_web_access_mode")
    return value === "full" ? "完全访问" : "先确认后执行";
  return value;
}
export function AIConfigChangeCard({
  sessionId,
  proposalId,
}: {
  sessionId: string;
  proposalId: string;
}) {
  const [value, setValue] = useState<AIConfigChange | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let alive = true;
    setError("");
    setValue(null);
    getAiConfigChange(sessionId, proposalId)
      .then((row) => {
        if (alive) setValue(row);
      })
      .catch(() => {
        if (alive) setError("无法读取配置提议。");
      });
    return () => {
      alive = false;
    };
  }, [sessionId, proposalId, revision]);
  useEffect(() => {
    let alive = true;
    const resolved = (event: Event) => {
      const row = (
        event as CustomEvent<AIConfigChange & { session_id: string }>
      ).detail;
      if (row?.session_id === sessionId && row.proposal_id === proposalId)
        setValue(row);
    };
    window.addEventListener(AI_CONFIG_RESOLVED_EVENT, resolved);
    const timer =
      value?.status === "pending"
        ? uiClock.setInterval(() => {
            getAiConfigChange(sessionId, proposalId)
              .then((row) => {
                if (alive)
                  setValue((previous) =>
                    previous &&
                    previous.status !== "pending" &&
                    row.status === "pending"
                      ? previous
                      : row,
                  );
              })
              .catch(() => undefined);
          }, 2000)
        : undefined;
    return () => {
      alive = false;
      window.removeEventListener(AI_CONFIG_RESOLVED_EVENT, resolved);
      if (timer !== undefined) uiClock.clearInterval(timer);
    };
  }, [sessionId, proposalId, value?.status]);
  const act = async (action: "apply" | "reject") => {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const row = await getAiConfigChange(sessionId, proposalId, action);
      setValue(row);
      if (row.status === "applied" && row.target !== "campus_web")
        window.dispatchEvent(new Event(SETTINGS_CHANGED_EVENT));
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "操作未确认，请重新读取提议。",
      );
    } finally {
      setBusy(false);
    }
  };
  return (
    <section
      className="ai-config-change"
      aria-label={
        proposalId.startsWith("web-") ? "网页操作提议" : "系统配置提议"
      }
    >
      <header>
        <Settings2 aria-hidden="true" />
        <span>{value?.title ?? "系统配置"}</span>
        <span className="ai-config-change-status">
          {value
            ? value.target === "campus_web"
              ? webLabels[value.status]
              : labels[value.status]
            : "读取中"}
        </span>
      </header>
      {value && (
        <>
          <dl>
            {Object.entries(value.changes).map(([key, after]) => (
              <div key={key}>
                <dt>{fields[key] ?? key}</dt>
                <dd>
                  {(value.target !== "campus_web" || key in value.before) && (
                    <>
                      <span className="ai-config-before">
                        {displayValue(key, value.before[key])}
                      </span>
                      <span aria-hidden="true"> → </span>
                    </>
                  )}
                  <span>{displayValue(key, after)}</span>
                </dd>
              </div>
            ))}
          </dl>
          {value.has_credential && (
            <p className="ai-config-secret">
              <KeyRound aria-hidden="true" />
              密钥已在本地加密暂存，确认后保存
            </p>
          )}
          {value.error && <p role="alert">{value.error}</p>}
          {value.status === "pending" && (
            <footer>
              <button
                type="button"
                disabled={busy}
                onClick={() => void act("reject")}
              >
                <X aria-hidden="true" />
                放弃
              </button>
              <button
                type="button"
                className="is-primary"
                disabled={busy}
                onClick={() => void act("apply")}
              >
                {busy ? (
                  <LoaderCircle className="ai-spin" />
                ) : (
                  <Check aria-hidden="true" />
                )}
                {value.target === "campus_web" ? "确认执行" : "确认保存"}
              </button>
            </footer>
          )}
        </>
      )}
      {error && (
        <p role="alert">
          {error}
          <button type="button" onClick={() => setRevision((n) => n + 1)}>
            重新读取
          </button>
        </p>
      )}
    </section>
  );
}
