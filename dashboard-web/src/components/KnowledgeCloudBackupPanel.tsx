import {
  AlertTriangle,
  CheckCircle2,
  CloudDownload,
  CloudUpload,
  FolderArchive,
  HardDrive,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { ErrorState, LoadingState } from "@/components/States";
import { Button } from "@/components/ui/Button";
import {
  getKnowledgeCloudBackupStatus,
  startKnowledgeCloudBackup,
  startKnowledgeCloudRestore,
} from "@/lib/api";
import { formatDateTime, formatSize } from "@/lib/format";
import type {
  KnowledgeCloudBackupJobResult,
  KnowledgeCloudBackupStatus,
  KnowledgeCloudJobState,
  KnowledgeCloudJobStatus,
  KnowledgeCloudRestoreJobResult,
} from "@/lib/types";
import { uiClock } from "@/lib/uiClock";

const POLL_INTERVAL_MS = 800;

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

const BACKUP_PHASE_LABELS: Record<string, string> = {
  idle: "等待备份",
  scanning: "正在扫描本地知识库",
  packaging: "正在打包知识库",
  uploading: "正在上传至交大云盘",
  finished: "备份完成",
};

const RESTORE_PHASE_LABELS: Record<string, string> = {
  idle: "等待恢复",
  discovering: "正在检索云端备份",
  downloading: "正在下载云端备份",
  verifying: "正在校验备份完整性",
  restoring: "正在安全合并恢复",
  finished: "恢复完成",
};

function isByteProgressPhase(phase: string) {
  return phase === "uploading" || phase === "downloading";
}

function JobProgressBlock({
  job,
  kind,
}: {
  job: KnowledgeCloudJobState<unknown>;
  kind: "backup" | "restore";
}) {
  if (job.status !== "running") return null;
  const phaseLabels =
    kind === "backup" ? BACKUP_PHASE_LABELS : RESTORE_PHASE_LABELS;
  const phaseLabel =
    phaseLabels[job.phase] ?? (kind === "backup" ? "正在备份…" : "正在恢复…");
  const total = Math.max(job.total, 0);
  const done = Math.max(job.done, 0);
  const bytePhase = isByteProgressPhase(job.phase);
  const progressText = bytePhase
    ? `${formatSize(done)} / ${total > 0 ? formatSize(total) : "计算中"}`
    : total > 0
      ? `${Math.min(done, total)} / ${total}`
      : `${done} 项`;
  const maxVal = Math.max(total, 1);
  const nowVal = total > 0 ? Math.min(done, maxVal) : 0;
  const percent = total > 0 ? Math.min(100, (nowVal / maxVal) * 100) : 0;

  return (
    <div className="backup-progress-block mt-3">
      <div className="backup-progress-copy">
        <strong>
          {phaseLabel}
          {job.message ? ` · ${safeText(job.message)}` : ""}
        </strong>
        <span>{progressText}</span>
      </div>
      {job.current_file && (
        <p className="mt-1 text-xs text-[color:var(--v2-muted)]">
          当前文件：{safeText(job.current_file)}
        </p>
      )}
      <div
        className="backup-progress"
        role="progressbar"
        aria-label={kind === "backup" ? "知识库备份进度" : "知识库恢复进度"}
        aria-valuemin={0}
        aria-valuemax={maxVal}
        aria-valuenow={nowVal}
        aria-valuetext={`${phaseLabel} ${progressText}`}
      >
        <span style={{ width: `${percent}%` }} />
      </div>
    </div>
  );
}

function BackupResultSummary({
  result,
}: {
  result: KnowledgeCloudBackupJobResult;
}) {
  return (
    <div className="mt-3 rounded-lg border border-[color:var(--v2-line)] bg-[color:var(--v2-soft)] p-3 text-xs">
      <div className="flex items-center gap-2 font-medium text-[color:var(--status-success)]">
        <CheckCircle2 size={15} aria-hidden="true" />
        <span>知识库已备份至交大云盘</span>
      </div>
      <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-2 sm:grid-cols-4">
        <div>
          <dt className="text-[color:var(--v2-muted)]">备份文件名</dt>
          <dd className="mt-0.5 break-all font-medium">
            {safeText(result.file_name)}
          </dd>
        </div>
        <div>
          <dt className="text-[color:var(--v2-muted)]">包含文件数</dt>
          <dd className="mt-0.5 font-medium">
            {result.file_count.toLocaleString()}
          </dd>
        </div>
        <div>
          <dt className="text-[color:var(--v2-muted)]">压缩后 / 原始大小</dt>
          <dd className="mt-0.5 font-medium">
            {formatSize(result.size)} / {formatSize(result.raw_bytes)}
          </dd>
        </div>
        <div>
          <dt className="text-[color:var(--v2-muted)]">完成时间</dt>
          <dd className="mt-0.5 font-medium">
            {formatDateTime(result.finished_at)}
          </dd>
        </div>
      </dl>
    </div>
  );
}

function RestoreResultSummary({
  result,
}: {
  result: KnowledgeCloudRestoreJobResult;
}) {
  return (
    <div className="mt-3 rounded-lg border border-[color:var(--v2-line)] bg-[color:var(--v2-soft)] p-3 text-xs">
      <div className="flex items-center gap-2 font-medium text-[color:var(--status-success)]">
        <CheckCircle2 size={15} aria-hidden="true" />
        <span>知识库已安全恢复到本地</span>
      </div>
      <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-2 sm:grid-cols-4">
        <div>
          <dt className="text-[color:var(--v2-muted)]">已恢复 / 更新</dt>
          <dd className="mt-0.5 font-medium">
            {result.restored_files.toLocaleString()}
          </dd>
        </div>
        <div>
          <dt className="text-[color:var(--v2-muted)]">内容一致跳过</dt>
          <dd className="mt-0.5 font-medium">
            {result.unchanged_files.toLocaleString()}
          </dd>
        </div>
        <div>
          <dt className="text-[color:var(--v2-muted)]">冲突已备份</dt>
          <dd className="mt-0.5 font-medium">
            {result.conflicted_files.toLocaleString()}
          </dd>
        </div>
        <div>
          <dt className="text-[color:var(--v2-muted)]">保留本地文件</dt>
          <dd className="mt-0.5 font-medium">
            {result.preserved_local_files.toLocaleString()}
          </dd>
        </div>
      </dl>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[color:var(--v2-muted)]">
        <span>使用备份：{safeText(result.backup_name)}</span>
        <span>完成于：{formatDateTime(result.finished_at)}</span>
      </div>
      {result.conflict_backup_relpath && (
        <p className="mt-2 rounded border border-[color:var(--v2-line)] bg-[color:var(--v2-bg)] px-2.5 py-1.5 text-[color:var(--v2-ink)]">
          冲突文件已在覆盖前备份至：
          <code className="ml-1 font-mono">
            {safeText(result.conflict_backup_relpath)}
          </code>
        </p>
      )}
    </div>
  );
}

export function KnowledgeCloudBackupPanel() {
  const [status, setStatus] = useState<KnowledgeCloudBackupStatus | null>(null);
  const [loadError, setLoadError] = useState("");
  const [actionError, setActionError] = useState("");
  const [actionMessage, setActionMessage] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [startingAction, setStartingAction] = useState<
    "backup" | "restore" | null
  >(null);
  const [selectedBackup, setSelectedBackup] = useState("");

  const requestSeq = useRef(0);
  const mounted = useRef(true);
  const inFlightPoll = useRef(false);
  const prevBackupStatus = useRef<KnowledgeCloudJobStatus>("idle");
  const prevRestoreStatus = useRef<KnowledgeCloudJobStatus>("idle");

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const load = useCallback(
    async (refresh: boolean, options?: { silent?: boolean }) => {
      const silent = options?.silent === true;
      if (silent && inFlightPoll.current) return;
      const seq = ++requestSeq.current;
      if (silent) inFlightPoll.current = true;
      else setRefreshing(true);
      try {
        const next = await getKnowledgeCloudBackupStatus(refresh);
        if (!mounted.current || seq !== requestSeq.current) return;
        const backupFinished =
          prevBackupStatus.current === "running" &&
          (next.backup_job.status === "completed" ||
            next.backup_job.status === "failed");
        const restoreFinished =
          prevRestoreStatus.current === "running" &&
          (next.restore_job.status === "completed" ||
            next.restore_job.status === "failed");
        prevBackupStatus.current = next.backup_job.status;
        prevRestoreStatus.current = next.restore_job.status;
        setLoadError("");
        setStatus(next);
        if ((backupFinished || restoreFinished) && !refresh) {
          if (silent) inFlightPoll.current = false;
          void load(true, { silent: true });
        }
      } catch (reason) {
        if (!mounted.current || seq !== requestSeq.current) return;
        setLoadError(
          safeText(
            reason instanceof Error
              ? reason.message
              : "知识库云盘备份状态读取失败",
            "知识库云盘备份状态读取失败",
          ),
        );
      } finally {
        if (silent) inFlightPoll.current = false;
        else if (mounted.current) setRefreshing(false);
      }
    },
    [],
  );

  useEffect(() => {
    void load(true);
  }, [load]);

  const backupRunning = status?.backup_job.status === "running";
  const restoreRunning = status?.restore_job.status === "running";
  const anyRunning = Boolean(backupRunning || restoreRunning);

  useEffect(() => {
    if (!anyRunning) return;
    const timer = uiClock.setInterval(() => {
      void load(false, { silent: true });
    }, POLL_INTERVAL_MS);
    return () => uiClock.clearInterval(timer);
  }, [anyRunning, load]);

  if (!status && loadError) {
    return <ErrorState message={loadError} retry={() => void load(true)} />;
  }
  if (!status) {
    return <LoadingState label="正在检查知识库与交大云盘状态…" />;
  }

  const remoteBackups = status.remote_backups;
  const effectiveSelectedBackup = remoteBackups.some(
    (item) => item.name === selectedBackup,
  )
    ? selectedBackup
    : (remoteBackups[0]?.name ?? "");

  const needsAuthAction =
    !status.available &&
    /(?:登录|UserToken|凭据|设置)/.test(status.availability_message ?? "");

  const handleBackup = async () => {
    if (!status.available || anyRunning || startingAction !== null) return;
    setStartingAction("backup");
    setActionError("");
    setActionMessage("");
    try {
      const res = await startKnowledgeCloudBackup();
      if (!mounted.current) return;
      prevBackupStatus.current = "running";
      setActionMessage(
        res.status === "already_running"
          ? "已有知识库备份任务正在运行，已继续跟踪进度。"
          : "已启动知识库云盘备份任务。",
      );
      await load(false, { silent: true });
    } catch (reason) {
      if (!mounted.current) return;
      setActionError(
        safeText(
          reason instanceof Error ? reason.message : "启动知识库备份失败",
          "启动知识库备份失败",
        ),
      );
    } finally {
      if (mounted.current) setStartingAction(null);
    }
  };

  const handleRestore = async () => {
    if (
      !status.available ||
      remoteBackups.length === 0 ||
      anyRunning ||
      startingAction !== null
    ) {
      return;
    }
    setStartingAction("restore");
    setActionError("");
    setActionMessage("");
    try {
      const target = effectiveSelectedBackup || undefined;
      const res = await startKnowledgeCloudRestore(target);
      if (!mounted.current) return;
      prevRestoreStatus.current = "running";
      setActionMessage(
        res.status === "already_running"
          ? "已有知识库恢复任务正在运行，已继续跟踪进度。"
          : "已启动知识库云盘下载与安全恢复任务。",
      );
      await load(false, { silent: true });
    } catch (reason) {
      if (!mounted.current) return;
      setActionError(
        safeText(
          reason instanceof Error ? reason.message : "启动知识库恢复失败",
          "启动知识库恢复失败",
        ),
      );
    } finally {
      if (mounted.current) setStartingAction(null);
    }
  };

  return (
    <section
      className="knowledge-config space-y-4"
      aria-label="知识库云盘备份与恢复"
      aria-busy={refreshing || startingAction !== null}
    >
      <div className="backup-status-card">
        <div className="backup-status-heading">
          <div role="status" aria-live="polite">
            <span
              className={`status-dot ${anyRunning ? "status-running" : ""}`}
              aria-hidden="true"
            />
            <div>
              <h3>
                {status.available ? "交大云盘已连接" : "尚未连接交大云盘"}
              </h3>
              <p className="text-xs text-[color:var(--v2-muted)]">
                {status.available
                  ? `云端目录：${status.remote_folder} · 本地目录：${status.local_root_name}`
                  : safeText(
                      status.availability_message,
                      "尚未连接交大云盘；请先登录校园账号或在“系统设置 → 交大云盘”配置 UserToken。",
                    )}
              </p>
              {needsAuthAction && (
                <div className="mt-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      window.location.hash = "/settings";
                    }}
                  >
                    前往系统设置
                  </Button>
                </div>
              )}
            </div>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={refreshing}
            onClick={() => void load(true)}
          >
            <RefreshCw
              size={15}
              aria-hidden="true"
              className={refreshing ? "animate-spin" : ""}
            />
            {refreshing ? "刷新中…" : "刷新"}
          </Button>
        </div>

        {loadError && (
          <p className="backup-inline-error" role="alert">
            {loadError}
          </p>
        )}
        {actionError && (
          <p className="backup-inline-error" role="alert">
            {actionError}
          </p>
        )}
        {actionMessage && (
          <p className="backup-operation" role="status">
            {actionMessage}
          </p>
        )}

        <div className="mt-4 rounded-lg border border-[color:var(--v2-line)] bg-[color:var(--v2-soft)] p-3">
          <div className="flex items-center gap-2 text-xs font-medium">
            <HardDrive size={15} aria-hidden="true" />
            <span>本地知识库概览（{status.local_root_name}）</span>
          </div>
          {!status.local_exists ? (
            <p className="mt-2 text-xs text-[color:var(--v2-muted)]">
              当前设备尚未生成本地 {status.local_root_name}{" "}
              目录；可直接通过下方“一键下载恢复”从云盘重建知识库。
            </p>
          ) : (
            <dl
              className="mt-2 grid grid-cols-2 gap-3 text-xs sm:grid-cols-5"
              aria-label="本地知识库统计"
            >
              <div>
                <dt className="text-[color:var(--v2-muted)]">总文件数</dt>
                <dd className="mt-0.5 text-sm font-medium">
                  {status.local_summary.total_files.toLocaleString()}
                </dd>
              </div>
              <div>
                <dt className="text-[color:var(--v2-muted)]">Markdown</dt>
                <dd className="mt-0.5 text-sm font-medium">
                  {status.local_summary.markdown_files.toLocaleString()}
                </dd>
              </div>
              <div>
                <dt className="text-[color:var(--v2-muted)]">Wiki 文件</dt>
                <dd className="mt-0.5 text-sm font-medium">
                  {status.local_summary.wiki_files.toLocaleString()}
                </dd>
              </div>
              <div>
                <dt className="text-[color:var(--v2-muted)]">系统状态文件</dt>
                <dd className="mt-0.5 text-sm font-medium">
                  {status.local_summary.system_files.toLocaleString()}
                </dd>
              </div>
              <div>
                <dt className="text-[color:var(--v2-muted)]">预计体积</dt>
                <dd className="mt-0.5 text-sm font-medium">
                  {formatSize(status.local_summary.estimated_bytes)}
                </dd>
              </div>
            </dl>
          )}
          <p className="mt-2 text-xs text-[color:var(--v2-muted)]">
            包含 Courses、Wiki、Recordings ASR、99_System 同步与 Wiki 状态，以及
            90_Inbox / Current Term
            中的编译文本产物（自动跳过缓存图片与原件大文件）。
          </p>
        </div>
      </div>

      <div className="backup-status-card">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="flex items-center gap-2 text-sm font-semibold">
              <FolderArchive size={16} aria-hidden="true" />
              <span>上传备份至交大云盘</span>
            </h3>
            <p className="mt-1 text-xs text-[color:var(--v2-muted)]">
              将本地已编译知识库与同步/Wiki 元数据打包上传至“
              {status.remote_folder}”文件夹。
            </p>
          </div>
          <Button
            type="button"
            disabled={
              !status.available || anyRunning || startingAction !== null
            }
            loading={startingAction === "backup"}
            loadingLabel="正在启动…"
            onClick={() => void handleBackup()}
          >
            <CloudUpload size={16} aria-hidden="true" />
            {backupRunning ? "正在备份…" : "一键备份知识库"}
          </Button>
        </div>

        <JobProgressBlock job={status.backup_job} kind="backup" />

        {status.backup_job.status === "failed" && (
          <p
            className="backup-inline-error flex items-center gap-1.5"
            role="alert"
          >
            <AlertTriangle size={15} aria-hidden="true" />
            <span>
              {safeText(
                status.backup_job.error ?? status.backup_job.message,
                "知识库备份失败，请稍后重试。",
              )}
            </span>
          </p>
        )}

        {status.backup_job.status === "completed" &&
          status.backup_job.result && (
            <BackupResultSummary result={status.backup_job.result} />
          )}
      </div>

      <div className="backup-status-card">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="flex items-center gap-2 text-sm font-semibold">
              <CloudDownload size={16} aria-hidden="true" />
              <span>从交大云盘下载恢复</span>
            </h3>
            <p className="mt-1 text-xs text-[color:var(--v2-muted)]">
              从“{status.remote_folder}”拉取备份并恢复到本地{" "}
              {status.local_root_name}，支持跨设备迁移与灾备重建。
            </p>
          </div>
          <Button
            type="button"
            variant="outline"
            disabled={
              !status.available ||
              remoteBackups.length === 0 ||
              anyRunning ||
              startingAction !== null
            }
            loading={startingAction === "restore"}
            loadingLabel="正在启动…"
            onClick={() => void handleRestore()}
          >
            <CloudDownload size={16} aria-hidden="true" />
            {restoreRunning ? "正在恢复…" : "一键下载恢复"}
          </Button>
        </div>

        <div className="mt-3 space-y-2.5 text-xs">
          {remoteBackups.length > 0 ? (
            <label className="block">
              <span className="mb-1 block text-[color:var(--v2-muted)]">
                选择云端备份（默认最新，共 {remoteBackups.length} 份）
              </span>
              <select
                aria-label="选择云端备份"
                className="w-full"
                disabled={anyRunning || startingAction !== null}
                value={effectiveSelectedBackup}
                onChange={(event) => setSelectedBackup(event.target.value)}
              >
                {remoteBackups.map((item) => (
                  <option key={item.name} value={item.name}>
                    {item.name} · {formatSize(item.size)} ·{" "}
                    {formatDateTime(item.created_at ?? item.modified_at)}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <p className="rounded-lg border border-[color:var(--v2-line)] bg-[color:var(--v2-soft)] px-3 py-2 text-[color:var(--v2-muted)]">
              云盘“{status.remote_folder}”文件夹中暂无知识库备份。
            </p>
          )}

          <p className="flex items-start gap-2 rounded-lg border border-[color:var(--v2-line)] bg-[color:var(--v2-soft)] px-3 py-2 text-[color:var(--v2-muted)]">
            <ShieldCheck
              size={15}
              aria-hidden="true"
              className="mt-0.5 flex-none text-[color:var(--status-success)]"
            />
            <span>
              安全合并恢复：仅本地存在的资料保持不变；若本地文件与云端备份内容冲突，覆盖前会自动备份至{" "}
              <code className="font-mono">.restore-conflicts/</code>{" "}
              目录，不会静默丢失本地修改。
            </span>
          </p>
        </div>

        <JobProgressBlock job={status.restore_job} kind="restore" />

        {status.restore_job.status === "failed" && (
          <p
            className="backup-inline-error flex items-center gap-1.5"
            role="alert"
          >
            <AlertTriangle size={15} aria-hidden="true" />
            <span>
              {safeText(
                status.restore_job.error ?? status.restore_job.message,
                "知识库恢复失败，请稍后重试。",
              )}
            </span>
          </p>
        )}

        {status.restore_job.status === "completed" &&
          status.restore_job.result && (
            <RestoreResultSummary result={status.restore_job.result} />
          )}
      </div>
    </section>
  );
}
