import { CloudUpload, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import backupFinishedIllustration from "@/assets/empty-states/backup-finished.webp";
import { ContentReveal } from "@/components/ContentReveal";
import { ErrorState, LoadingState } from "@/components/States";
import { Button } from "@/components/ui/Button";
import { getBackupStatus, startCloudBackup } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { BackupFailure, BackupResult, BackupStatus } from "@/lib/types";
import { uiClock } from "@/lib/uiClock";
import { V2Dialog } from "@/v2/primitives";

const POLL_INTERVAL_MS = 1000;

function safeText(value: string | null | undefined, fallback = "—") {
  if (!value) return fallback;
  return value
    .replace(/\b[A-Za-z]:[\\/]Users[\\/][^\\/\r\n]+(?=[\\/]|$)/gi, "~")
    .replace(/\/Users\/[^/\r\n]+(?=\/|$)/g, "~")
    .replace(/\/home\/[^/\r\n]+(?=\/|$)/g, "~")
    .replace(/\bBearer\s+\S+/gi, "[凭据已隐藏]")
    .replace(
      /\b(?:user[_-]?token|access[_-]?token|refresh[_-]?token|token|authorization|password|passwd|cookie|secret)\b\s*[:=]\s*\S+/gi,
      "[凭据已隐藏]",
    );
}

function statusLabel(status: BackupStatus["status"]) {
  if (status === "running") return "归档运行中";
  if (status === "finished") return "归档已完成";
  return "等待归档";
}

function ResultSummary({ result }: { result: BackupResult }) {
  const items = [
    ["已上传", result.uploaded ?? 0],
    ["云端已存在", result.skipped_existing ?? 0],
    ["已安全移除本地文件", result.local_removed ?? 0],
    ["本地缺失跳过", result.skipped_missing_local ?? 0],
    ["内容变化跳过", result.skipped_changed ?? 0],
    ["失败", result.failed ?? 0],
  ] as const;

  return (
    <section className="backup-result" aria-labelledby="backup-result-title">
      <div className="section-header">
        <div>
          <h2 id="backup-result-title">最近完成结果</h2>
          {result.finished_at && (
            <p>完成于 {formatDateTime(result.finished_at)}</p>
          )}
        </div>
      </div>
      <dl className="backup-result-grid">
        {items.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {(result.failures?.length ?? 0) > 0 && (
        <div className="backup-failures">
          <h3>失败项</h3>
          <ul>
            {result.failures?.map((failure, index) => (
              <FailureItem
                key={`${failure.source}-${failure.remote_path}-${index}`}
                failure={failure}
              />
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function FailureItem({ failure }: { failure: BackupFailure }) {
  return (
    <li>
      <strong>{safeText(failure.name, "未命名文件")}</strong>
      <dl>
        <div>
          <dt>来源</dt>
          <dd>{safeText(failure.source)}</dd>
        </div>
        <div>
          <dt>云端路径</dt>
          <dd>{safeText(failure.remote_path)}</dd>
        </div>
        <div>
          <dt>原因</dt>
          <dd>{safeText(failure.error, "未知错误")}</dd>
        </div>
      </dl>
    </li>
  );
}

export function BackupView() {
  const [backup, setBackup] = useState<BackupStatus | null>(null);
  const [loadError, setLoadError] = useState("");
  const [operationMessage, setOperationMessage] = useState("");
  const [operationFailed, setOperationFailed] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [starting, setStarting] = useState(false);
  const [watching, setWatching] = useState(false);
  const [removeLocal, setRemoveLocal] = useState(false);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const requestSeq = useRef(0);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  // 轮询走静默刷新，避免刷新按钮每秒在禁用/旋转/文案之间闪烁；手动刷新与重试仍显示进行中状态。
  // 1s 轮询与手动刷新可能并发（status() 在空闲时会做完整 preview），只采纳最新一次请求的结果，
  // 防止旧的 "running" 响应覆盖新的 "finished" 状态，并避免卸载后写状态。
  const load = useCallback(async (options?: { silent?: boolean }) => {
    const silent = options?.silent === true;
    const seq = ++requestSeq.current;
    if (!silent) setRefreshing(true);
    try {
      const next = await getBackupStatus();
      if (!mounted.current || seq !== requestSeq.current) return;
      setLoadError("");
      setBackup(next);
      setWatching(next.status === "running");
    } catch (reason) {
      if (!mounted.current || seq !== requestSeq.current) return;
      setLoadError(
        reason instanceof Error ? reason.message : "备份状态读取失败",
      );
    } finally {
      if (!silent && mounted.current) setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!watching && backup?.status !== "running") return;
    const timer = uiClock.setInterval(
      () => void load({ silent: true }),
      POLL_INTERVAL_MS,
    );
    return () => uiClock.clearInterval(timer);
  }, [backup?.status, load, watching]);

  const start = async () => {
    if (!backup?.available || backup.status === "running" || starting) return;
    setStarting(true);
    setOperationFailed(false);
    setOperationMessage("正在提交云端归档请求…");
    try {
      const result = await startCloudBackup(removeLocal);
      if (!mounted.current) return;
      setWatching(true);
      setOperationMessage(
        result.status === "already_running"
          ? "已有云端归档任务正在运行，已继续跟踪进度。"
          : removeLocal
            ? "归档请求已接受；上传校验成功后将释放本地空间。"
            : "归档请求已接受；本地副本将继续保留。",
      );
      await load();
    } catch (reason) {
      if (!mounted.current) return;
      setWatching(false);
      setOperationFailed(true);
      setOperationMessage(
        reason instanceof Error ? reason.message : "云端归档启动失败",
      );
    } finally {
      if (mounted.current) {
        setStarting(false);
        setConfirmRemove(false);
      }
    }
  };

  if (!backup && loadError)
    return <ErrorState message={loadError} retry={load} />;
  if (!backup) return <LoadingState label="正在读取云端归档状态…" />;

  const running = backup.status === "running" || watching;
  const needsCredentials =
    !backup.available &&
    /(?:尚未|未|缺少|没有)[^\r\n]*(?:云盘凭据|配置[^\r\n]*云盘)|(?:云盘凭据)[^\r\n]*(?:未配置|缺失|不存在)/.test(
      backup.availability_message ?? "",
    );
  const progress = backup.progress;
  const progressTotal = Math.max(progress?.total ?? 0, 1);
  const progressDone = Math.min(
    progress?.files?.completed ?? progress?.done ?? 0,
    progressTotal,
  );
  const showFinishedIllustration =
    backup.status === "finished" && Boolean(backup.last_result);

  return (
    <ContentReveal className="section-stack backup-page" afterLoad>
      {confirmRemove && (
        <V2Dialog
          title="确认归档并释放空间"
          onClose={() => {
            if (!starting) setConfirmRemove(false);
          }}
        >
          <p>
            归档后，仅删除已完成上传并通过校验的本地受控副本；需要时可从 SJTU
            Pan 恢复。
          </p>
          <div className="settings-actions">
            <Button
              variant="outline"
              disabled={starting}
              onClick={() => setConfirmRemove(false)}
            >
              取消归档
            </Button>
            <Button
              disabled={starting}
              loading={starting}
              onClick={() => void start()}
            >
              确认归档
            </Button>
          </div>
        </V2Dialog>
      )}
      <div className="view-intro backup-intro">
        <div>
          <h2>云端归档</h2>
        </div>
        <div className="backup-actions">
          <label className="backup-remove-option">
            <input
              type="checkbox"
              checked={removeLocal}
              disabled={!backup.available || running || starting}
              onChange={(event) => setRemoveLocal(event.target.checked)}
            />
            <span>
              <strong>归档后释放本地空间</strong>
              <small>仅删除已完成上传并通过校验的本地受控副本。</small>
            </span>
          </label>
          <Button
            type="button"
            disabled={!backup.available || running || starting}
            loading={starting}
            loadingLabel="正在启动…"
            onClick={() => {
              if (removeLocal) setConfirmRemove(true);
              else void start();
            }}
          >
            <CloudUpload aria-hidden="true" />
            {running ? "归档进行中" : "归档至云端"}
          </Button>
        </div>
      </div>

      <section
        className="backup-status-card"
        aria-labelledby="backup-status-title"
      >
        <div className="backup-status-heading">
          <div role="status" aria-live="polite">
            <span
              className={`status-dot ${running ? "status-running" : ""}`}
              aria-hidden="true"
            />
            <div>
              <h2 id="backup-status-title">
                {needsCredentials
                  ? "尚未配置云盘凭据"
                  : statusLabel(running ? "running" : backup.status)}
              </h2>
              <p>
                {backup.available
                  ? "SJTU Pan 已就绪。"
                  : safeText(
                      backup.availability_message,
                      "SJTU Pan 当前不可用。",
                    )}
              </p>
              {needsCredentials && (
                <Button
                  type="button"
                  size="sm"
                  onClick={() => {
                    window.location.hash = "/settings";
                  }}
                >
                  配置云盘凭据
                </Button>
              )}
            </div>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={refreshing}
            aria-label="刷新归档状态"
            onClick={() => void load()}
          >
            <RefreshCw
              aria-hidden="true"
              className={refreshing ? "animate-spin" : ""}
            />
            {refreshing ? "刷新中" : "刷新状态"}
          </Button>
        </div>

        {showFinishedIllustration && (
          <div className="backup-finished-illustration" aria-hidden="true">
            <img src={backupFinishedIllustration} alt="" />
          </div>
        )}

        {loadError && (
          <p className="backup-inline-error" role="alert">
            {safeText(loadError)}
          </p>
        )}
        {operationMessage && (
          <p
            className="backup-operation"
            role={operationFailed ? "alert" : "status"}
          >
            {safeText(operationMessage)}
          </p>
        )}

        <dl className="backup-counts" aria-label="归档候选统计">
          <div>
            <dt>全部候选</dt>
            <dd>{backup.counts.total}</dd>
          </div>
          <div>
            <dt>Canvas 文件</dt>
            <dd>{backup.counts.canvas}</dd>
          </div>
          <div>
            <dt>邮件附件</dt>
            <dd>{backup.counts.mail}</dd>
          </div>
          <div>
            <dt>可备份</dt>
            <dd>{backup.counts.ready}</dd>
          </div>
          <div>
            <dt>仅云端</dt>
            <dd>{backup.counts.cloud_only}</dd>
          </div>
          <div>
            <dt>本地缺失</dt>
            <dd>{backup.counts.missing_local}</dd>
          </div>
        </dl>

        {running && progress && (
          <div className="backup-progress-block">
            <div className="backup-progress-copy">
              <strong>
                {progressDone} / {progress.total}
              </strong>
              <span>
                {safeText(progress.current_name, "正在准备下一个文件…")}
              </span>
            </div>
            {progress.files && (
              <p>
                已持久化完成 {progress.files.completed} · 待同步{" "}
                {progress.files.pending} · 失败 {progress.files.failed}
              </p>
            )}
            <div
              className="backup-progress"
              role="progressbar"
              aria-label="云端归档进度"
              aria-valuemin={0}
              aria-valuemax={progressTotal}
              aria-valuenow={progressDone}
              aria-valuetext={`已完成 ${progressDone}，共 ${progress.total}`}
            >
              <span
                style={{ width: `${(progressDone / progressTotal) * 100}%` }}
              />
            </div>
          </div>
        )}
      </section>

      {backup.last_result && <ResultSummary result={backup.last_result} />}
    </ContentReveal>
  );
}
