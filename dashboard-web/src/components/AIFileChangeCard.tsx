import {
  Check,
  ChevronRight,
  Download,
  Eye,
  FilePen,
  FolderOpen,
  LoaderCircle,
  Presentation,
  Table2,
  X,
} from "lucide-react";
import { lazy, Suspense, useEffect, useId, useState } from "react";
import {
  applyAiFileChange,
  exportAiFileChange,
  getAiFileChange,
  openAiFileChange,
  previewAiFileChange,
  rejectAiFileChange,
} from "@/lib/api";
import type { AIFileChange, AIToolRun, MaterialPreview } from "@/lib/types";

const FilePreviewDialog = lazy(() =>
  import("@/components/FilePreviewDialog").then((module) => ({
    default: module.FilePreviewDialog,
  })),
);

const statusLabels: Record<AIFileChange["status"], string> = {
  pending: "待确认",
  applied: "已写入",
  rejected: "已放弃",
  conflict: "未写入",
  failed: "写入失败",
};

/** 从本轮工具调用中取出 AI 生成的文件修改提议（同一提议多次 append 只算一次）。 */
export function fileChangeIds(runs: AIToolRun[] | undefined): string[] {
  const ids: string[] = [];
  for (const run of runs ?? []) {
    if (
      !["propose_file_change", "propose_office_document"].includes(
        run.tool_name,
      ) ||
      run.status !== "ok"
    )
      continue;
    const summary = run.result_summary;
    const id =
      summary && typeof summary === "object"
        ? (summary as Record<string, unknown>).change_id
        : null;
    if (
      typeof id === "string" &&
      /^[a-z0-9]{32}$/.test(id) &&
      !ids.includes(id)
    )
      ids.push(id);
  }
  return ids;
}

function DiffView({ diff }: { diff: string }) {
  const lines = diff.split("\n");
  return (
    <pre className="ai-file-diff" aria-label="修改差异">
      {lines.map((line, index) => {
        const kind =
          line.startsWith("+++") || line.startsWith("---")
            ? "meta"
            : line.startsWith("@@")
              ? "hunk"
              : line.startsWith("+")
                ? "add"
                : line.startsWith("-")
                  ? "del"
                  : "ctx";
        return (
          <span className={`ai-diff-line is-${kind}`} key={`${index}-${line}`}>
            {line || " "}
          </span>
        );
      })}
    </pre>
  );
}

export function AIFileChangeCard({ changeId }: { changeId: string }) {
  const [change, setChange] = useState<AIFileChange | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<
    "apply" | "reject" | "preview" | "open" | "reveal" | null
  >(null);
  const [preview, setPreview] = useState<MaterialPreview | null>(null);
  const [open, setOpen] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [exportNote, setExportNote] = useState("");
  const [reload, setReload] = useState(0);
  const diffId = useId();

  useEffect(() => {
    let cancelled = false;
    setChange(null);
    setError(null);
    getAiFileChange(changeId)
      .then((value) => {
        if (!cancelled) setChange(value);
      })
      .catch((reason: unknown) => {
        if (!cancelled)
          setError(
            reason instanceof Error ? reason.message : "无法读取修改提议。",
          );
      });
    return () => {
      cancelled = true;
    };
  }, [changeId, reload]);

  const act = async (kind: "apply" | "reject") => {
    if (busy) return;
    setBusy(kind);
    setError(null);
    try {
      setChange(
        await (kind === "apply" ? applyAiFileChange : rejectAiFileChange)(
          changeId,
        ),
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "操作失败，请重试。");
    } finally {
      setBusy(null);
    }
  };

  const view = async (kind: "preview" | "open" | "reveal") => {
    if (busy) return;
    setBusy(kind);
    setError(null);
    try {
      if (kind === "preview") setPreview(await previewAiFileChange(changeId));
      else await openAiFileChange(changeId, kind === "reveal");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "无法打开文件。");
    } finally {
      setBusy(null);
    }
  };

  if (!change) {
    return (
      <section className="ai-file-change is-loading" aria-label="文件修改提议">
        <FilePen aria-hidden="true" />
        <span role={error ? "alert" : "status"}>
          {error ?? "正在读取修改提议…"}
        </span>
        {error && (
          <button type="button" onClick={() => setReload((value) => value + 1)}>
            重新读取
          </button>
        )}
      </section>
    );
  }

  return (
    <section
      className={`ai-file-change is-${change.status}`}
      aria-label={`文件修改提议：${change.path}`}
    >
      <header>
        <span className="ai-file-change-icon">
          {change.artifact?.format === "pptx" ? (
            <Presentation aria-hidden="true" />
          ) : change.artifact?.format === "xlsx" ? (
            <Table2 aria-hidden="true" />
          ) : (
            <FilePen aria-hidden="true" />
          )}
        </span>
        <span className="ai-file-change-title">
          <strong title={change.path}>{change.path}</strong>
          <small>
            {change.mode === "create" ? "新建文件" : "修改文件"}
            {change.workspace ? ` · ${change.workspace}` : ""} ·{" "}
            {change.artifact ? (
              <span>
                {change.artifact.format.toUpperCase()} ·{" "}
                {Math.ceil(change.artifact.size / 1024)} KB
                {change.artifact.format === "pptx"
                  ? ` · ${change.artifact.unit_count} 页`
                  : change.artifact.format === "xlsx"
                    ? ` · ${change.artifact.unit_count} 张表`
                    : ""}{" "}
                · 已校验
              </span>
            ) : (
              <>
                <span className="ai-diff-count is-add">+{change.added}</span>{" "}
                <span className="ai-diff-count is-del">−{change.removed}</span>{" "}
                行
              </>
            )}
          </small>
        </span>
        <span className={`ai-file-change-status is-${change.status}`}>
          {statusLabels[change.status]}
        </span>
      </header>
      {change.summary && (
        <p className="ai-file-change-summary">{change.summary}</p>
      )}
      {(change.error || error) && (
        <p className="ai-file-change-error" role="alert">
          {change.error || error}
        </p>
      )}
      {exportNote && <p role="status">{exportNote}</p>}
      <footer className="ai-file-change-footer">
        {change.artifact && ["pending", "applied"].includes(change.status) && (
          <button
            type="button"
            disabled={exporting || busy !== null}
            onClick={async () => {
              setExporting(true);
              setExportNote("");
              try {
                const result = await exportAiFileChange(change.change_id);
                if (result.status === "exported")
                  setExportNote(`已另存为 ${result.name}`);
              } catch (error) {
                setExportNote(
                  error instanceof Error ? error.message : "另存为失败",
                );
              } finally {
                setExporting(false);
              }
            }}
          >
            <Download aria-hidden="true" />
            {exporting ? "正在另存为…" : "另存为"}
          </button>
        )}

        {change.artifact && ["pending", "applied"].includes(change.status) && (
          <button
            type="button"
            className="ai-file-change-toggle"
            disabled={busy !== null}
            onClick={() => void view("preview")}
          >
            <Eye aria-hidden="true" />
            {busy === "preview" ? "准备预览…" : "预览文件"}
          </button>
        )}
        <button
          type="button"
          className="ai-file-change-toggle"
          aria-expanded={open}
          aria-controls={diffId}
          onClick={() => setOpen((value) => !value)}
        >
          <ChevronRight aria-hidden="true" />
          {open ? "收起差异" : change.artifact ? "正文变化" : "查看差异"}
        </button>
        {change.status === "pending" && (
          <div className="ai-file-change-actions">
            <button
              type="button"
              disabled={busy !== null}
              onClick={() => void act("reject")}
            >
              <X aria-hidden="true" />
              放弃
            </button>
            <button
              type="button"
              className="is-primary"
              disabled={busy !== null}
              onClick={() => void act("apply")}
            >
              {busy === "apply" ? (
                <LoaderCircle className="animate-spin" aria-hidden="true" />
              ) : (
                <Check aria-hidden="true" />
              )}
              {busy === "apply" ? "正在写入…" : "确认写入"}
            </button>
          </div>
        )}
        {change.artifact && change.status === "applied" && (
          <div className="ai-file-change-actions">
            <button
              type="button"
              disabled={busy !== null}
              onClick={() => void view("reveal")}
            >
              <FolderOpen aria-hidden="true" />
              定位文件
            </button>
            <button
              type="button"
              className="is-primary"
              disabled={busy !== null}
              onClick={() => void view("open")}
            >
              打开文件
            </button>
          </div>
        )}
      </footer>
      {open && (
        <div id={diffId}>
          <DiffView diff={change.diff} />
          {change.diff_truncated && (
            <p className="ai-file-change-note">差异较长，只显示前 600 行。</p>
          )}
        </div>
      )}
      {change.status === "pending" && (
        <p className="ai-file-change-note">
          {change.mode === "create"
            ? "确认后在工作区新建文件。"
            : "确认后写入，原文件会先备份。"}
        </p>
      )}
      {change.status === "applied" && (
        <p className="ai-file-change-note">
          {change.mode === "create"
            ? "文件已创建到工作区。"
            : "已写入工作区，原文件已备份。"}
        </p>
      )}
      {preview && (
        <Suspense fallback={<span role="status">正在加载预览…</span>}>
          <FilePreviewDialog
            preview={preview}
            onClose={() => setPreview(null)}
          />
        </Suspense>
      )}
    </section>
  );
}
