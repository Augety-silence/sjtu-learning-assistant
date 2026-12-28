import { useEffect, useRef, useState } from "react";
import { CourseRecoveryProgress } from "@/components/CourseRecoveryProgress";
import { Button } from "@/components/ui/Button";
import { InfoTooltip } from "@/components/ui/InfoTooltip";
import {
  getCourseMarkdownStatus,
  recoverCourseMarkdown,
  updateSettings,
} from "@/lib/api";
import type {
  CourseMarkdownStatus,
  CourseRecoveryProgress as Recovery,
} from "@/lib/types";
import { uiClock } from "@/lib/uiClock";
import { usePageDraft } from "@/lib/usePageDraft";

const labels: Record<string, string> = {
  disabled: "未开启",
  needs_ai: "等待 AI 配置",
  running: "自动转换中",
  completed: "课件 Markdown 已完成",
  completed_with_warnings: "部分课件需要处理",
  paused: "已暂停",
  blocked: "需要检查配置或输出目录",
};

function validCount(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value >= 0;
}

function CourseWikiProgress({
  wiki,
  enabled,
}: {
  wiki?: CourseMarkdownStatus["wiki"];
  enabled: boolean;
}) {
  const hasCoverage =
    validCount(wiki?.total_sources) &&
    validCount(wiki?.covered_sources) &&
    wiki.covered_sources <= wiki.total_sources;
  const courseCoverage =
    validCount(wiki?.total_courses) &&
    validCount(wiki?.published_courses) &&
    wiki.published_courses <= wiki.total_courses;
  const detailedCoursesProvided =
    wiki?.completed_courses !== undefined ||
    wiki?.partial_courses !== undefined;
  const detailedCourseCoverage =
    courseCoverage &&
    validCount(wiki?.completed_courses) &&
    validCount(wiki?.partial_courses) &&
    wiki.completed_courses + wiki.partial_courses === wiki.published_courses;
  const hasBatches =
    validCount(wiki?.total_batches) &&
    validCount(wiki?.completed_batches) &&
    wiki.completed_batches <= wiki.total_batches;
  const hasReviewed =
    validCount(wiki?.reviewed_sources) &&
    (!validCount(wiki?.total_sources) ||
      wiki.reviewed_sources <= wiki.total_sources);
  const batchesComplete =
    (wiki?.total_batches === undefined &&
      wiki?.completed_batches === undefined) ||
    (hasBatches && wiki?.completed_batches === wiki?.total_batches);
  const retryAt =
    enabled &&
    wiki?.status !== "paused" &&
    wiki?.next_retry_at &&
    Number.isFinite(Date.parse(wiki.next_retry_at))
      ? wiki.next_retry_at
      : null;
  const complete =
    wiki?.status === "complete" &&
    batchesComplete &&
    wiki.catalog_complete === true &&
    hasCoverage &&
    wiki.covered_sources === wiki.total_sources &&
    wiki.failed === 0 &&
    (wiki.pending_sources === undefined || wiki.pending_sources === 0) &&
    (!courseCoverage || wiki.published_courses === wiki.total_courses) &&
    (!detailedCoursesProvided ||
      (detailedCourseCoverage &&
        wiki.completed_courses === wiki.total_courses &&
        wiki.partial_courses === 0));
  const wikiLabels: Record<string, string> = {
    running: "正在构建",
    building: "正在构建",
    publishing: "正在发布",
    partial:
      (wiki?.covered_sources ?? 0) > 0
        ? "部分已发布 · 可阅读"
        : "部分来源待发布",
    failed: "发布失败",
    paused: "已暂停发布",
    unavailable: "暂不可发布",
  };
  const label = complete
    ? wiki?.total_sources === 0
      ? "当前范围无可发布来源"
      : "已完整发布"
    : wiki?.status === "complete"
      ? "部分来源待发布"
      : wiki?.status
        ? (wikiLabels[wiki.status] ?? "发布状态待确认")
        : "发布状态未提供";
  const warnings = Array.from(
    new Set([wiki?.error, ...(wiki?.issues ?? [])].filter(Boolean)),
  );
  return (
    <div className="course-sync-progress" aria-label="Wiki 发布进度">
      <div role="status">
        <strong>课程 Wiki · {label}</strong>
        {hasCoverage && wiki && (
          <>
            <span>
              {" "}
              · 来源覆盖 {wiki.covered_sources}/{wiki.total_sources}
            </span>
            <progress
              value={wiki.covered_sources}
              max={Math.max(wiki.total_sources ?? 0, 1)}
              aria-label="Wiki 来源覆盖进度"
            />
          </>
        )}
        {courseCoverage && wiki && (
          <span>
            {" "}
            · 已发布课程 {wiki.published_courses}/{wiki.total_courses}
          </span>
        )}
        {detailedCourseCoverage && wiki && (
          <span>
            {" "}
            · 完整课程 {wiki.completed_courses}/{wiki.total_courses} ·
            部分发布课程 {wiki.partial_courses}
          </span>
        )}
        {validCount(wiki?.pending_sources) && wiki.pending_sources > 0 && (
          <span> · 待发布 {wiki.pending_sources}</span>
        )}
        {wiki && (
          <span>
            {" "}
            · 本轮新建 {wiki.built} · 复用 {wiki.cached} · 失败 {wiki.failed}
          </span>
        )}
        {hasBatches && wiki && (
          <p>
            已审校批次 {wiki.completed_batches}/{wiki.total_batches}
            <progress
              value={wiki.completed_batches}
              max={Math.max(wiki.total_batches ?? 0, 1)}
              aria-label="Wiki 批次审校进度"
            />
          </p>
        )}
        {hasReviewed && wiki && (
          <p>
            已审校来源 {wiki.reviewed_sources}
            {validCount(wiki.total_sources) && `/${wiki.total_sources}`}
            {validCount(wiki.covered_sources) &&
              (wiki.reviewed_sources ?? 0) > wiki.covered_sources &&
              " · 已审校来源尚未全部发布，发布覆盖以实际 Wiki 页面为准。"}
          </p>
        )}
        {wiki?.current_course && (
          <p>
            当前课程：{wiki.current_course}
            {validCount(wiki.current_batch) &&
              wiki.current_batch > 0 &&
              ` · 第 ${wiki.current_batch} 批`}
          </p>
        )}
        {retryAt && (
          <p>
            下次自动重试：
            <time dateTime={retryAt}>
              {new Date(retryAt).toLocaleString("zh-CN", { hour12: false })}
            </time>
            ，已审校批次保留。
          </p>
        )}
        {hasBatches && (!enabled || wiki?.status === "paused") && (
          <p>自动同步已暂停；恢复后继续未完成批次，已审校批次保留。</p>
        )}
        {wiki?.catalog_complete === false && (
          <p>来源目录尚未完整扫描，覆盖统计仅限已发现来源。</p>
        )}
        {wiki?.status && wiki.catalog_complete === undefined && (
          <p>来源目录完整性尚未确认。</p>
        )}
        {!hasCoverage && <p>来源覆盖范围未提供。</p>}
        {!wiki?.status && <p>课件 Markdown 完成不代表 Wiki 已发布。</p>}
      </div>
      {(warnings.length > 0 ||
        (wiki?.failed ?? 0) > 0 ||
        wiki?.status === "failed") && (
        <p role="alert">
          {warnings.length ? warnings.join("；") : "部分课程 Wiki 发布失败。"}{" "}
          已发布 Wiki 和已生成的 Markdown 仍可阅读。
        </p>
      )}
    </div>
  );
}

export function CourseMarkdownSyncPanel() {
  const [state, setState] = useState<CourseMarkdownStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const statusVersion = useRef(0);
  const [saving, setSaving] = useState<boolean | null>(null);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  const [actions, setActions] = useState<
    Record<string, Recovery & { previousRequestId?: string }>
  >({});
  const [search, setSearch] = usePageDraft(
    "CourseMarkdownSyncPanel.tsx:search",
    "",
  );
  const candidates = (state?.issue_items ?? []).filter(
    (item) =>
      item.retryable &&
      item.status === "failed" &&
      !item.last_recovery &&
      !actions[item.source_id] &&
      (item.course + " " + item.name)
        .toLowerCase()
        .includes(search.trim().toLowerCase()),
  );
  const retryVisible = async () => {
    if (busyRef.current || !state?.enabled || !candidates.length) return;
    if (
      !window.confirm(
        `按当前筛选重试 ${candidates.length} 份课件？每份最多 10 次新增模型调用，沿用现有模型与限流。超时请求可能已计费，重复请求会产生费用。保留已完成的检查点，跳过已用尽预算或需要检查原件的课件。`,
      )
    )
      return;
    busyRef.current = true;
    setBusy(true);
    ++statusVersion.current;
    setFeedback("");
    setError("");
    let accepted = 0;
    for (const item of candidates) {
      try {
        const next = await recoverCourseMarkdown(item.source_id, "retry");
        if (next.cancelled || next.status === "failed") continue;
        setActions((rows) => ({
          ...rows,
          [item.source_id]: {
            status: next.status ?? "queued",
            action: "retry",
            phase: next.status ?? "queued",
          },
        }));
        accepted++;
      } catch {
        // Individual failures remain available for inspection.
      }
    }
    setFeedback(
      `已受理 ${accepted} / ${candidates.length} 份课件，完成情况以各文件进度为准。`,
    );
    if (accepted !== candidates.length)
      setError("部分请求未确认，请核对文件状态，避免重复提交。");
    busyRef.current = false;
    setBusy(false);
  };
  const rowsRef = useRef<Record<string, HTMLLIElement | null>>({});
  const lastActionRef = useRef("");
  const lastScrollStatus = useRef("");
  useEffect(() => {
    const node = rowsRef.current[lastActionRef.current]?.querySelector(
      ".course-recovery-progress",
    );
    const status = `${lastActionRef.current}:${node?.getAttribute("data-status")}`;
    if (node && status !== lastScrollStatus.current) {
      node.scrollIntoView?.({ block: "nearest", behavior: "auto" });
      lastScrollStatus.current = status;
    }
  }, [actions, state]);
  useEffect(() => {
    let active = true;
    let loading = false;
    const load = () => {
      if (loading || busyRef.current) return;
      loading = true;
      const version = ++statusVersion.current;
      return getCourseMarkdownStatus()
        .then((value) => {
          if (active && version === statusVersion.current) {
            setState(value);
            setError("");
          }
        })
        .catch((reason: unknown) => {
          if (active && version === statusVersion.current)
            setError(
              reason instanceof Error ? reason.message : "自动同步状态读取失败",
            );
        })
        .finally(() => {
          loading = false;
        });
    };
    void load();
    const timer = uiClock.setInterval(() => void load(), 2000);
    return () => {
      active = false;
      ++statusVersion.current;
      uiClock.clearInterval(timer);
    };
  }, []);
  const save = async (enabled: boolean) => {
    if (busyRef.current) return;
    busyRef.current = true;
    ++statusVersion.current;
    setBusy(true);
    setSaving(enabled);
    setFeedback("");
    setError("");
    try {
      await updateSettings(
        enabled
          ? {
              course_markdown_enabled: true,
              course_markdown_daily_calls: 0,
            }
          : { course_markdown_enabled: false },
      );
      setFeedback(
        enabled
          ? "自动同步已开启；继续处理未完成课件与 Wiki 批次。"
          : "已请求暂停自动同步；已有正文和已审校批次保留。",
      );
      setState(await getCourseMarkdownStatus());
      setError("");
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "自动同步设置保存失败",
      );
    } finally {
      busyRef.current = false;
      setBusy(false);
      setSaving(null);
    }
  };
  return (
    <section
      className="knowledge-config"
      aria-labelledby="course-md-title"
      aria-busy={busy}
    >
      <div className="section-header">
        <div className="heading-with-info">
          <h2 id="course-md-title">同步进度</h2>
          <InfoTooltip label="课件同步说明">
            自动补扫已下载课件并增量生成
            Markdown，按课程目录保存，保留人工修改。Wiki 根据可用 Markdown
            整理课程概览、概念资料与来源链接；课件完成与 Wiki 发布覆盖分别统计。
            Wiki
            按批审校并保存进度，已通过批次可先发布；完整覆盖全部来源后标记完整课程。暂停和重开保留已审校批次。
            退出后暂停，重新打开后续编；没有每日调用上限，仍遵守接口限速。
            {state?.output_root && <>输出目录：{state.output_root}</>}
          </InfoTooltip>
        </div>
      </div>
      {!state?.enabled && <p>开启后，课件图文将发送至所配置的 AI 接口。</p>}
      {state && (
        <>
          <div className="course-sync-progress" role="status">
            {labels[state.status] ?? state.status} · {state.completed}/
            {state.total}
            {state.pending > 0 && ` · 待续编 ${state.pending}`}
            {state.failed > 0 && ` · 异常 ${state.failed}`}
            <progress
              value={state.completed}
              max={Math.max(state.total, 1)}
              aria-label="课件完成进度"
            />
          </div>
          <CourseWikiProgress wiki={state.wiki} enabled={state.enabled} />
        </>
      )}
      <div className="knowledge-scan-row">
        <Button disabled={!state || busy} onClick={() => void save(true)}>
          {saving === true
            ? "正在开启自动同步…"
            : state?.enabled ||
                state?.status === "paused" ||
                state?.wiki?.status === "paused"
              ? "继续自动同步"
              : "开启课件自动同步"}
        </Button>
        <Button
          variant="outline"
          disabled={!state?.enabled || busy}
          onClick={() => void save(false)}
        >
          {saving === false ? "正在请求暂停…" : "暂停自动同步"}
        </Button>
      </div>
      {feedback && <p role="status">{feedback}</p>}
      {error && <p role="alert">{error}</p>}
      {(state?.issue_items?.length ?? 0) > 0 && (
        <>
          <label className="asr-scope">
            查找待处理课件
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="课程或文件名"
            />
          </label>
          {state?.enabled && candidates.length > 0 && (
            <Button
              variant="outline"
              disabled={busy}
              onClick={() => void retryVisible()}
            >
              重试可恢复项（{candidates.length}）
            </Button>
          )}
          <ul className="course-sync-issues" aria-label="待处理课件">
            {state?.issue_items
              ?.filter((item) =>
                `${item.course} ${item.name}`
                  .toLowerCase()
                  .includes(search.toLowerCase()),
              )
              .map((item) => {
                const local = actions[item.source_id];
                const progress =
                  local &&
                  (!item.last_recovery?.request_id ||
                    item.last_recovery.request_id === local.previousRequestId)
                    ? local
                    : item.last_recovery;
                const recovering = ["queued", "running", "submitting"].includes(
                  progress?.status ?? "",
                );
                const run = async (
                  action: "retry" | "local_text" | "import_md",
                ) => {
                  if (busyRef.current) return;
                  busyRef.current = true;
                  ++statusVersion.current;
                  setBusy(true);
                  lastActionRef.current = item.source_id;
                  setError("");
                  const previousRequestId = item.last_recovery?.request_id;
                  setActions((rows) => ({
                    ...rows,
                    [item.source_id]: {
                      status: "submitting",
                      phase: "submitting",
                      action,
                      previousRequestId,
                    },
                  }));
                  try {
                    const next = await recoverCourseMarkdown(
                      item.source_id,
                      action,
                    );
                    setActions((rows) => ({
                      ...rows,
                      [item.source_id]: {
                        status: next.cancelled
                          ? "cancelled"
                          : (next.status ?? "queued"),
                        phase: next.cancelled
                          ? "cancelled"
                          : (next.status ?? "queued"),
                        action,
                        previousRequestId,
                      },
                    }));
                    try {
                      setState(await getCourseMarkdownStatus());
                    } catch (reason) {
                      setError(
                        "恢复操作已受理，状态读取暂未完成：" +
                          (reason instanceof Error
                            ? reason.message
                            : "请稍后查看进度"),
                      );
                    }
                  } catch (reason) {
                    setActions((rows) => ({
                      ...rows,
                      [item.source_id]: {
                        status: "failed",
                        phase: "failed",
                        action,
                        previousRequestId,
                        error:
                          reason instanceof Error
                            ? reason.message
                            : "课件恢复失败",
                      },
                    }));
                  } finally {
                    busyRef.current = false;
                    setBusy(false);
                  }
                };
                return (
                  <li
                    key={item.source_id}
                    ref={(node) => {
                      rowsRef.current[item.source_id] = node;
                    }}
                  >
                    <h3>{item.name}</h3>
                    <p>{item.course}</p>
                    <p>
                      {recovering ? `上次未完成：${item.reason}` : item.reason}
                    </p>
                    <p>{item.advice}</p>
                    <div className="course-sync-actions">
                      <Button
                        variant="outline"
                        disabled={
                          busy ||
                          recovering ||
                          !state.enabled ||
                          item.status === "completed"
                        }
                        onClick={() => {
                          if (
                            window.confirm(
                              "仅重试这份课件，保留付费响应和检查点；改用正文优先和内容结构修复；最多10次新增模型调用，可能产生费用。仍失败时自动保留可阅读正文，原有恢复预算不重置。继续？",
                            )
                          )
                            void run("retry");
                        }}
                      >
                        重试该课件
                      </Button>
                      <Button
                        variant="outline"
                        disabled={
                          busy || recovering || item.status === "completed"
                        }
                        onClick={() => void run("local_text")}
                      >
                        保留本地正文
                      </Button>
                      <Button
                        variant="ghost"
                        disabled={
                          busy || recovering || item.status === "completed"
                        }
                        onClick={() => void run("import_md")}
                      >
                        导入人工 Markdown
                      </Button>
                    </div>
                    {progress && <CourseRecoveryProgress value={progress} />}
                  </li>
                );
              })}
          </ul>
        </>
      )}
      {state && !state.issue_items?.length && state.issues.length > 0 && (
        <p role="status">{Array.from(new Set(state.issues)).join("；")}</p>
      )}
    </section>
  );
}
