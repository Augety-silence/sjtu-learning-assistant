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

function validCount(value: number | undefined): value is number {
  return typeof value === "number" && Number.isInteger(value) && value >= 0;
}

function CourseWikiProgress({ wiki }: { wiki?: CourseMarkdownStatus["wiki"] }) {
  const hasCoverage =
    validCount(wiki?.total_sources) &&
    validCount(wiki?.covered_sources) &&
    wiki.covered_sources <= wiki.total_sources;
  const courseCoverage =
    validCount(wiki?.total_courses) &&
    validCount(wiki?.published_courses) &&
    wiki.published_courses <= wiki.total_courses;
  const complete =
    wiki?.status === "complete" &&
    wiki.catalog_complete === true &&
    hasCoverage &&
    wiki.covered_sources === wiki.total_sources &&
    wiki.failed === 0 &&
    (wiki.pending_sources === undefined || wiki.pending_sources === 0) &&
    (!courseCoverage || wiki.published_courses === wiki.total_courses);
  const wikiLabels: Record<string, string> = {
    running: "正在发布",
    partial: "部分来源待发布",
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
        {validCount(wiki?.pending_sources) && wiki.pending_sources > 0 && (
          <span> · 待发布 {wiki.pending_sources}</span>
        )}
        {wiki && (
          <span>
            {" "}
            · 本轮新建 {wiki.built} · 复用 {wiki.cached} · 失败 {wiki.failed}
          </span>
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
          已生成的 Markdown 仍可阅读。
        </p>
      )}
    </div>
  );
}

export function CourseMarkdownSyncPanel() {
  const [state, setState] = useState<CourseMarkdownStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [actions, setActions] = useState<
    Record<string, Recovery & { previousRequestId?: string }>
  >({});
  const [search, setSearch] = usePageDraft(
    "CourseMarkdownSyncPanel.tsx:search",
    "",
  );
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
    const load = () =>
      getCourseMarkdownStatus()
        .then((value) => {
          if (active) {
            setState(value);
            setError("");
          }
        })
        .catch((reason: unknown) => {
          if (active)
            setError(
              reason instanceof Error ? reason.message : "自动同步状态读取失败",
            );
        });
    void load();
    const timer = window.setInterval(() => void load(), 2000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);
  const save = async (enabled: boolean) => {
    setBusy(true);
    try {
      await updateSettings(
        enabled
          ? {
              course_markdown_enabled: true,
              course_markdown_daily_calls: 0,
            }
          : { course_markdown_enabled: false },
      );
      setState(await getCourseMarkdownStatus());
      setError("");
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "自动同步设置保存失败",
      );
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="knowledge-config" aria-labelledby="course-md-title">
      <div className="section-header">
        <div className="heading-with-info">
          <h2 id="course-md-title">同步进度</h2>
          <InfoTooltip label="课件同步说明">
            自动补扫已下载课件并增量生成
            Markdown，按课程目录保存，保留人工修改。Wiki 根据可用 Markdown
            整理课程概览、概念资料与来源链接；课件完成与 Wiki 发布覆盖分别统计。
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
          <CourseWikiProgress wiki={state.wiki} />
        </>
      )}
      <div className="knowledge-scan-row">
        <Button disabled={!state || busy} onClick={() => void save(true)}>
          {state?.enabled ? "继续自动同步" : "开启课件自动同步"}
        </Button>
        <Button
          variant="outline"
          disabled={!state?.enabled || busy}
          onClick={() => void save(false)}
        >
          暂停自动同步
        </Button>
      </div>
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
                    setState(await getCourseMarkdownStatus());
                    setActions((rows) => {
                      const next = { ...rows };
                      delete next[item.source_id];
                      return next;
                    });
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
