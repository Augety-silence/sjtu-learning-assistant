import { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import {
  getRecordingASRJobs,
  getRecordingASRStatus,
  pauseRecordingASR,
  resumeRecordingASR,
  retryRecordingASR,
  scanRecordingASR,
  startRecordingASR,
} from "@/lib/api";
import type {
  RecordingASRJobs,
  RecordingASRStatus,
  SettingsStatus,
} from "@/lib/types";
import { uiClock } from "@/lib/uiClock";

const labels: Record<string, string> = {
  completed: "MD完成/人工未校对",
  skipped_source_text: "已有字幕或原文，已保留",
  checking_source: "检查已有字幕和原文",
  publishing: "保存完整原文 MD",
  asr_completed: "识别已保存，等待生成MD",
  outcome_unknown: "响应未知，待核查；禁止自动重发",
  blocked_account: "账户余额不足，需手动重试",
  user_edit_protected: "人工修改已保护",
  checkpoint_error: "检查点不可读取，未重置",
  total: "录播总数",
  requests: "实际请求数",
  queued: "等待处理",
  pending: "等待处理",
  downloading: "下载音频",
  extracting: "提取音频",
  transcribing: "语音识别中",
  paused: "已暂停",
  failed: "失败，等待手动重试",
  response_unknown: "响应未知，待核查；禁止自动重发",
  skipped_caption: "已有字幕，已保留",
  skipped_completed: "已有完成稿，已保留",
  school_waiting: "交大转录处理中，等待结果",
  configuration_changed: "语音来源已变化，待核查",
  recovering: "正在恢复未完成任务",
};
export function RecordingASRPanel({
  settings,
  active = true,
  disabled = false,
}: {
  settings: SettingsStatus;
  active?: boolean;
  disabled?: boolean;
}) {
  const [state, setState] = useState<RecordingASRStatus | null>(null);
  const [jobs, setJobs] = useState<RecordingASRJobs>({ items: [] });
  const [consent, setConsent] = useState(false);
  const [scope, setScope] = useState(
    settings.recording_asr_scope ?? "current_term",
  );
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (!active) return;
    let cancelled = false;
    let timer: ReturnType<typeof uiClock.setTimeout>;
    const poll = async () => {
      try {
        const next = await getRecordingASRStatus();
        const list = await getRecordingASRJobs();
        if (!next || !list || !Array.isArray(list.items))
          throw new Error("录播转写进度格式不正确，请刷新后重试");
        if (!cancelled) {
          setState(next);
          setJobs(list);
        }
      } catch (reason) {
        if (!cancelled)
          setError(reason instanceof Error ? reason.message : "进度读取失败");
      } finally {
        if (!cancelled) timer = uiClock.setTimeout(() => void poll(), 3000);
      }
    };
    void poll();
    return () => {
      cancelled = true;
      uiClock.clearTimeout(timer);
    };
  }, [active, revision]);
  const run = async (
    action: string,
    task: () => Promise<RecordingASRStatus>,
  ) => {
    setBusy(action);
    setError("");
    try {
      await task();
      setRevision((n) => n + 1);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "录播转写操作失败");
    } finally {
      setBusy("");
    }
  };
  const scopeName =
    scope === "current_term"
      ? "本学期"
      : scope === "all_unfinished"
        ? "全部学期"
        : (settings.material_terms?.find((t) => t.id === scope)?.name ??
          "所选学期");
  const scopeChanged =
    scope !== (state?.scope ?? settings.recording_asr_scope ?? "current_term");
  const enabled =
    !scopeChanged &&
    (state?.enabled ?? settings.recording_asr_enabled ?? false);
  const paused = state?.paused ?? settings.recording_asr_paused ?? true;
  const coverage = state?.coverage;
  const schoolProvider = settings.asr_provider === "sjtu";
  const unavailable =
    disabled || Boolean(busy) || (!schoolProvider && !settings.asr_key_saved);
  const needsCheck = jobs.items.some(
    (job) =>
      job.needs_check ||
      job.status.includes("unknown") ||
      job.status === "configuration_changed",
  );
  const schoolWaiting =
    schoolProvider &&
    (state?.state === "school_waiting" ||
      jobs.items.some((job) => job.status === "school_waiting"));
  const recovering =
    state?.state === "recovering" || state?.status === "recovering";
  return (
    <section className="asr-purpose" aria-labelledby="recording-asr-title">
      <h4 id="recording-asr-title">课堂无字幕降级转写</h4>
      <p>
        使用已保存的{schoolProvider ? "交大转录" : "语音接口"}。
        重启自动接续未完成任务，手动暂停会保留。
      </p>
      <label className="asr-scope">
        转写范围
        <select
          value={scope}
          disabled={Boolean(busy) || Boolean(state?.busy)}
          onChange={(e) => {
            setScope(e.target.value as typeof scope);
            setConsent(false);
          }}
        >
          <option value="current_term">本学期无字幕录播</option>
          {settings.material_terms?.map((term) => (
            <option key={term.id} value={term.id}>
              {term.name}无字幕录播
            </option>
          ))}
          <option value="all_unfinished">全部学期无字幕录播</option>
        </select>
      </label>
      {!enabled && (
        <label className="asr-consent">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
            disabled={Boolean(busy)}
          />
          我同意将{scopeName}
          无字幕且未完成转写的录播音频发送至已保存的
          {schoolProvider ? "交大转录" : "语音接口"}。
        </label>
      )}
      <div className="settings-actions">
        <Button
          type="button"
          variant="outline"
          disabled={Boolean(busy)}
          onClick={() => void run("scan", () => scanRecordingASR(scope))}
        >
          扫描录播
        </Button>
        {!enabled ? (
          <Button
            type="button"
            disabled={unavailable || !consent}
            onClick={() => {
              if (
                window.confirm(
                  schoolProvider
                    ? `将${scopeName}无字幕录播发送至交大转录。软件重启后自动接续，手动暂停会保留。确认开始？`
                    : `将${scopeName}无字幕录播音频发送到 ${settings.asr_endpoint}，模型 ${settings.asr_model}，可能产生费用。授权后持续处理并在下次启动继续，直到暂停。确认开始？`,
                )
              )
                void run("start", () => startRecordingASR(true, scope));
            }}
          >
            授权并开始
          </Button>
        ) : paused ? (
          <Button
            type="button"
            disabled={unavailable}
            onClick={() => {
              if (
                window.confirm(
                  schoolProvider
                    ? "继续交大转录，查询已保存任务并接续剩余录播。继续？"
                    : `继续已授权范围，使用当前接口 ${settings.asr_endpoint} 和模型 ${settings.asr_model}；保留检查点，未知响应不自动重发。继续？`,
                )
              )
                void run("resume", resumeRecordingASR);
            }}
          >
            继续转写
          </Button>
        ) : (
          <Button
            type="button"
            variant="outline"
            disabled={Boolean(busy)}
            onClick={() => void run("pause", pauseRecordingASR)}
          >
            暂停转写
          </Button>
        )}
      </div>
      {!schoolProvider && !settings.asr_key_saved && (
        <p>请先保存自己的语音 API Key。</p>
      )}
      <div role="status" aria-live="polite">
        <p>
          {state?.scanning ? "扫描中… " : ""}
          {state?.draining
            ? "正在保存已发送的语音响应，排空后再继续"
            : state?.drain_error
              ? "排空存储失败，已暂停；不会自动重发"
              : enabled
                ? paused
                  ? needsCheck
                    ? "已暂停，部分任务待核查"
                    : "已暂停"
                  : state?.account_blocked
                    ? "账户余额不足，处理已阻止；充值后仅手动重试失败项"
                    : needsCheck
                      ? "部分任务待核查，已保留现有结果"
                      : recovering
                        ? "正在恢复未完成任务"
                        : schoolWaiting
                          ? "交大转录处理中，等待结果"
                          : "已授权，处理中"
                : "尚未授权批量外发"}
          {state?.busy &&
            paused &&
            "；正在保存已发送请求的响应，暂停不丢弃付费结果。"}
        </p>
        {state?.counts && (
          <p>
            {Object.entries(state.counts)
              .map(([kind, count]) => `${labels[kind] ?? kind} ${count}`)
              .join(" · ")}
          </p>
        )}
        {coverage && (
          <p>
            课程扫描：{coverage.scanned_courses}/
            {coverage.total_courses ?? "未知"}；不可访问{" "}
            {coverage.inaccessible_courses.length}；无有效来源{" "}
            {coverage.missing_sources}。
            {coverage.status !== "complete" &&
              "覆盖范围尚未确认完整，不代表全部课程已完成。"}
          </p>
        )}
      </div>
      {coverage?.scope_error && <p role="status">{coverage.scope_error}</p>}
      {coverage && coverage.inaccessible_courses.length > 0 && (
        <details>
          <summary>未覆盖的课程</summary>
          <ul>
            {coverage.inaccessible_courses.map((course) => (
              <li key={course.course_id}>
                {course.course_name}：{course.reason}
              </li>
            ))}
          </ul>
        </details>
      )}
      {(error || state?.error) && <p role="alert">{error || state?.error}</p>}
      <details>
        <summary>任务进度与有界手动重试</summary>
        {jobs.truncated && (
          <p>仅展示前100项任务；总体进度以上方持久化计数为准。</p>
        )}
        <ul>
          {jobs.items.map((job) => (
            <li
              key={job.source_id}
              style={{ marginBottom: 10, overflowWrap: "anywhere" }}
            >
              <strong>
                {job.course_name} · {job.title || "未命名录播"}
              </strong>{" "}
              — {job.status_label ?? labels[job.status] ?? job.status}
              {job.status === "school_waiting" && job.remote_task_id && (
                <span>；正在接续查询已保存的交大任务</span>
              )}
              {job.chunks_total != null &&
                `；分片 ${job.chunks_completed ?? 0}/${job.chunks_total}`}
              {job.error && <p>{job.error}</p>}
              {(job.retryable ||
                job.status === "failed" ||
                job.status.includes("unknown")) && (
                <Button
                  type="button"
                  variant="ghost"
                  disabled={unavailable || !enabled}
                  onClick={() => {
                    const unknown = job.status.includes("unknown");
                    if (
                      window.confirm(
                        unknown
                          ? schoolProvider
                            ? "交大提交结果待核查，重试可能产生重复任务。确认只重试未确认部分？"
                            : "上次响应未知，可能已经扣费。重发未确认分片可能重复扣费；确认一次有界重试？"
                          : "保留响应和检查点，仅重试未完成部分；受服务预算限制。继续？",
                      )
                    )
                      void run("retry", () =>
                        retryRecordingASR(job.source_id, unknown),
                      );
                  }}
                >
                  重试未完成部分
                </Button>
              )}
            </li>
          ))}
        </ul>
      </details>
    </section>
  );
}
