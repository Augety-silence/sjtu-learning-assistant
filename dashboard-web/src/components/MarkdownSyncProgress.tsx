import { Activity, LoaderCircle, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import { InfoTooltip } from "@/components/ui/InfoTooltip";
import { getMarkdownSyncProgress } from "@/lib/api";
import type {
  MarkdownProgressGroup,
  MarkdownSyncProgressState,
} from "@/lib/types";
import { uiClock } from "@/lib/uiClock";

const originalLabels = {
  local: "本地已保留",
  cached: "临时缓存",
  cloud: "云端已登记",
  available: "来源可用",
  unverified: "尚未核实",
};
const markdownLabels = {
  ready: "可阅读",
  pending: "待转换",
  blocked: "等待依赖",
  failed: "转换失败",
  unsupported: "格式不支持",
  unverified: "尚未核实",
};
const failureLabels: Record<string, string> = {
  unsupported_format: "格式不支持",
  content_unreadable: "内容不可读取",
  too_large: "超过大小限制",
  auth_required: "云盘授权不可用",
  cloud_not_found: "云端原件未找到",
  cloud_integrity: "云端原件校验不一致",
  network_error: "网络异常",
  storage_paused: "存储空间不足",
  verification_failed: "校验未通过",
  transfer_failed: "原件传输失败",
  conversion_failed: "转换失败",
};
const dependencyLabels: Record<string, string> = {
  source_version: "原件版本更新",
  converter_revision: "转换器更新",
  cloud_credentials: "云盘授权更新",
  remote_identity: "云端原件记录更新",
  retry_deadline: "到达重试时间",
  space_available: "释放存储空间",
  manual_review: "人工检查",
};

function materialLabel(
  labels: Record<string, string>,
  key: string,
  fallback: string,
) {
  return Object.prototype.hasOwnProperty.call(labels, key)
    ? labels[key]
    : fallback;
}

function MaterialStates({
  job,
}: {
  job: NonNullable<MarkdownSyncProgressState["current_term_md"]>;
}) {
  if (!Array.isArray(job.material_states)) return null;
  const items = job.material_states.slice(0, 50);
  return (
    <details>
      <summary>
        逐项查看原件与 MD 状态（{items.length} /{" "}
        {job.material_states_total ?? "未知"}）
      </summary>
      {items.length === 0 ? (
        <p>本次没有资料明细。</p>
      ) : (
        <ul aria-label="资料双状态明细">
          {items.map((item) => (
            <li key={item.id}>
              <strong>{item.name}</strong>
              <p>
                原件：
                {materialLabel(
                  originalLabels,
                  item.original_status,
                  "尚未核实",
                )}
                ；MD：
                {materialLabel(markdownLabels, item.md_status, "尚未核实")}。
              </p>
              {item.failure_code && (
                <p>
                  原因：
                  {materialLabel(failureLabels, item.failure_code, "类型未知")}
                  。
                </p>
              )}
              {item.wake_on?.length > 0 && (
                <p>
                  等待条件：
                  {item.wake_on
                    .map((code) =>
                      materialLabel(dependencyLabels, code, "未识别的依赖"),
                    )
                    .join(" / ")}
                  。
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </details>
  );
}

function ProgressRow({
  kind,
  group,
  aiReady,
}: {
  kind: "courses" | "transcripts";
  group: MarkdownProgressGroup;
  aiReady: boolean;
}) {
  const isCourses = kind === "courses";
  const label = isCourses ? "课件文本" : "课堂字幕";
  const unit = isCourses ? "份" : "节";
  const source =
    isCourses && group.tracked && group.tracked.total > 0
      ? group.tracked
      : group;
  const unavailable = isCourses ? 0 : (group.unavailable ?? 0);
  const effectiveTotal = isCourses
    ? source.total
    : Math.max(0, source.total - unavailable);
  const completed = Math.min(source.completed, effectiveTotal);
  const pending = Math.max(0, source.pending);
  const failed = Math.max(0, source.failed);
  const aiCompleted = Math.min(source.ai_completed, effectiveTotal);
  const aiRetrying = Math.max(0, source.ai_retrying ?? 0);
  const allReady =
    effectiveTotal > 0 &&
    completed >= effectiveTotal &&
    pending === 0 &&
    failed === 0;
  const statusLabel =
    effectiveTotal === 0
      ? isCourses
        ? "暂无已下载课件"
        : unavailable > 0
          ? "暂无可用字幕"
          : "暂无已保存字幕"
      : allReady
        ? "已全部就绪"
        : pending > 0
          ? "后台整理中"
          : "自动维护中";

  return (
    <section className="markdown-progress-row" aria-label={label}>
      <div className="markdown-progress-heading">
        <div className="sync-progress-title">
          <h3>{label}</h3>
          <span className={`sync-progress-pill ${allReady ? "is-ready" : ""}`}>
            {statusLabel}
          </span>
        </div>
        {effectiveTotal > 0 && (
          <span className="sync-progress-ratio">
            {completed} / {effectiveTotal}
          </span>
        )}
      </div>
      {effectiveTotal > 0 && (
        <progress
          aria-label={`${label}整理进度`}
          value={completed}
          max={effectiveTotal}
        />
      )}
      {effectiveTotal > 0 && (
        <div className="sync-progress-meta">
          {pending > 0 && (
            <span>
              待整理 {pending} {unit}
            </span>
          )}
          {aiCompleted > 0 || aiReady ? (
            <span>
              AI 总结 {aiCompleted} / {effectiveTotal}
              {!aiReady && aiCompleted < effectiveTotal
                ? "（未开启）"
                : aiReady && aiRetrying > 0
                  ? " · 自动续编中"
                  : ""}
            </span>
          ) : (
            <span>AI 总结未开启</span>
          )}
          {failed > 0 && (
            <span>
              {failed} {unit}将在下次同步自动补齐
            </span>
          )}
        </div>
      )}
      {unavailable > 0 && (
        <div className="heading-with-info sync-progress-note">
          <span>暂无字幕 {unavailable}</span>
          <InfoTooltip label="暂无字幕说明">
            学校暂未提供这些录像的字幕。系统会低频自动复查，不调用模型，也不计入失败。
          </InfoTooltip>
        </div>
      )}
      {group.truncated && <p role="status">已达扫描范围上限，统计不完整</p>}
    </section>
  );
}

export function MarkdownSyncProgress({
  onNavigate,
  onClose,
  embedded = false,
}: {
  onNavigate: (view: "knowledge" | "settings") => void;
  onClose?: () => void;
  embedded?: boolean;
}) {
  const [open, setOpen] = useState(embedded);
  const [data, setData] = useState<MarkdownSyncProgressState | null>(null);
  const [error, setError] = useState("");
  const [fresh, setFresh] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [placement, setPlacement] = useState({ right: 0, maxHeight: 600 });
  const host = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const close = () => {
    if (embedded) {
      onClose?.();
      return;
    }
    setOpen(false);
    trigger.current?.focus();
  };
  useEffect(() => {
    if (!open) return;
    setFresh(false);
    const position = () => {
      const bounds = trigger.current?.getBoundingClientRect();
      if (bounds)
        setPlacement({
          right: -Math.max(
            0,
            Math.min(360, window.innerWidth - 32) + 16 - bounds.right,
          ),
          maxHeight: Math.max(120, window.innerHeight - bounds.bottom - 24),
        });
    };
    position();
    window.addEventListener("resize", position);
    let active = true;
    let pending = false;
    const refresh = async () => {
      if (pending || document.visibilityState === "hidden") return;
      pending = true;
      try {
        const next = await getMarkdownSyncProgress();
        if (active) {
          setData(next);
          setError("");
          setFresh(true);
        }
      } catch {
        if (active) {
          setError("进度读取失败，请重试");
          setFresh(false);
        }
      } finally {
        pending = false;
      }
    };
    void refresh();
    const timer = uiClock.setInterval(() => void refresh(), 5000);
    document.addEventListener("visibilitychange", refresh);
    const outside = (event: PointerEvent) => {
      if (
        !embedded &&
        event.target instanceof Node &&
        !host.current?.contains(event.target)
      )
        setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => {
      active = false;
      uiClock.clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
      document.removeEventListener("pointerdown", outside);
      window.removeEventListener("resize", position);
    };
  }, [open, attempt, embedded]);

  const currentTerm = data?.current_term_md;
  const showCurrentTerm = Boolean(
    currentTerm &&
      (currentTerm.enabled ||
        currentTerm.total > 0 ||
        (currentTerm.material_states?.length ?? 0) > 0),
  );
  const scope = currentTerm?.scope;
  const range =
    !scope || scope === "current_term"
      ? "本学期"
      : scope === "all_unfinished"
        ? "全部学期"
        : "所选学期";

  const activeRecoveries = (data?.recoveries ?? []).filter((item) =>
    ["submitting", "queued", "running"].includes(
      item.last_recovery?.status ?? "",
    ),
  );
  const liveFile =
    activeRecoveries[0]?.name ??
    (data?.current.status === "running" ? data.current.current_file : null);
  const liveRecovery = activeRecoveries[0]?.last_recovery;

  return (
    <div
      ref={host}
      className={`markdown-progress-host ${embedded ? "is-embedded" : ""}`}
      onKeyDown={(e) => {
        if (open && e.key === "Escape") {
          e.stopPropagation();
          close();
        }
      }}
    >
      {!embedded && (
        <Button
          ref={trigger}
          variant="ghost"
          aria-expanded={open}
          aria-controls="markdown-sync-progress"
          onClick={() => {
            setFresh(false);
            setOpen((value) => !value);
          }}
        >
          <Activity aria-hidden="true" size={16} strokeWidth={1.5} />
          同步进度
        </Button>
      )}
      {open && (
        <section
          id="markdown-sync-progress"
          className="markdown-progress-window"
          aria-label="资料整理进度"
          style={
            embedded
              ? undefined
              : { right: placement.right, maxHeight: placement.maxHeight }
          }
        >
          <header>
            <div className="heading-with-info">
              <h2>资料与字幕整理</h2>
              <InfoTooltip label="资料整理说明" align="end">
                自动把已下载的课件和课堂字幕整理为可搜索文本，方便阅读与 AI
                问答。后台任务在窗口关闭后继续自动执行，偶发波动会自动重试，无需手动干预。
              </InfoTooltip>
            </div>
            {!embedded && (
              <Button
                variant="ghost"
                size="icon"
                aria-label="关闭同步进度"
                onClick={close}
              >
                <X aria-hidden="true" size={16} />
              </Button>
            )}
          </header>
          {!data && !error && <p role="status">读取进度…</p>}
          {error && (
            <div role="alert" className="sync-progress-error">
              <span>{error}</span>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setAttempt((n) => n + 1)}
              >
                重试
              </Button>
            </div>
          )}
          {data && (
            <>
              {fresh && liveFile && (
                <div
                  className="sync-live-banner"
                  role="status"
                  title={liveFile}
                >
                  <LoaderCircle
                    size={13}
                    className="ai-spin"
                    aria-hidden="true"
                  />
                  <span>
                    正在
                    {data.current.phase === "local_text" ? "提取" : "整理"}：
                    {liveFile}
                    {liveRecovery?.total_pages
                      ? `（${liveRecovery.completed_pages ?? 0}/${liveRecovery.total_pages} 页）`
                      : ""}
                  </span>
                </div>
              )}
              <ProgressRow
                kind="courses"
                group={data.courses}
                aiReady={data.ai_ready}
              />
              <ProgressRow
                kind="transcripts"
                group={data.transcripts}
                aiReady={data.ai_ready}
              />
              {showCurrentTerm && currentTerm && (
                <section
                  className="markdown-progress-row"
                  aria-label={`${range}后台补齐`}
                >
                  <div className="markdown-progress-heading">
                    <h3>{range}后台补齐</h3>
                    <span>
                      {currentTerm.enabled ? "后台扫描已开启" : "已暂停"}
                    </span>
                  </div>
                  <p>
                    {range}资料 {currentTerm.total} · 原有下载{" "}
                    {currentTerm.existing}
                  </p>
                  <dl>
                    <div>
                      <dt>补齐 MD</dt>
                      <dd>{currentTerm.completed}</dd>
                    </div>
                    <div>
                      <dt>待处理</dt>
                      <dd>{currentTerm.pending}</dd>
                    </div>
                    {currentTerm.failed > 0 && (
                      <div>
                        <dt>待补齐</dt>
                        <dd>{currentTerm.failed}</dd>
                      </div>
                    )}
                  </dl>
                  <p>
                    {currentTerm.original_policy === "cloud"
                      ? "文本与云盘原件校验通过后清理临时副本。"
                      : currentTerm.original_policy === "local"
                        ? `保留本地原件并自动生成可搜索文本。仅归档原件：${currentTerm.original_only ?? 0}。`
                        : "按需提取可搜索文本并校验后清理临时副本，原有下载保留。"}
                  </p>
                  <MaterialStates job={currentTerm} />
                  {currentTerm.current_file && (
                    <p>正在处理：{currentTerm.current_file}</p>
                  )}
                  {currentTerm.issues?.length ? (
                    <ul aria-label="资料同步提示">
                      {currentTerm.issues.map((issue, index) => (
                        <li key={`${index}-${issue}`}>{issue}</li>
                      ))}
                    </ul>
                  ) : currentTerm.status === "blocked" ? (
                    <p role="status">后台补齐暂不可用，等待下次扫描</p>
                  ) : null}
                </section>
              )}
              {!fresh && (
                <p role="status" className="markdown-progress-current">
                  {error ? "上次读取" : "读取最新进度…"}
                  {error &&
                    `：${new Date(data.updated_at).toLocaleString("zh-CN")}`}
                </p>
              )}
              {fresh && data.current.status === "blocked" && (
                <p role="status" className="sync-progress-hint">
                  课件整理暂不可用，请检查同步设置中的资料目录
                </p>
              )}
              {fresh && data.current.status === "paused" && (
                <p role="status" className="sync-progress-hint">
                  资料整理已暂停
                </p>
              )}
              {!data.automatic && data.current.status !== "blocked" && (
                <p role="status" className="sync-progress-hint">
                  资料自动整理未开启，可在设置中随时打开
                </p>
              )}
              <footer>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    close();
                    onNavigate("settings");
                  }}
                >
                  同步设置
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    close();
                    onNavigate("knowledge");
                  }}
                >
                  查看知识库
                </Button>
              </footer>
            </>
          )}
        </section>
      )}
    </div>
  );
}
