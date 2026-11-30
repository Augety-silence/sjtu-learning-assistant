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
  completed: "已完成当前同步",
  completed_with_warnings: "部分课件需要处理",
  paused: "已暂停",
  blocked: "需要检查配置或输出目录",
};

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
            Markdown，按课程目录保存，保留人工修改。退出后暂停，重新打开后续编；没有每日调用上限，仍遵守接口限速。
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
