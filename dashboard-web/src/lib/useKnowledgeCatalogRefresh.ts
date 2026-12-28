import { useEffect, useRef, useState } from "react";
import { getCourseMarkdownStatus } from "@/lib/api";
import type { CourseMarkdownStatus } from "@/lib/types";
import { uiClock } from "@/lib/uiClock";

/** 轮询轻量状态，只在目录变化时回读；串行等待，空闲不扫描知识文件。 */
export function useKnowledgeCatalogRefresh(
  syncing: boolean,
  onRefresh: () => Promise<void>,
) {
  const refresh = useRef(onRefresh);
  refresh.current = onRefresh;
  const fingerprint = useRef<string | null>(null);
  const wasSyncing = useRef(syncing);
  const [progress, setProgress] = useState<CourseMarkdownStatus | null>(null);
  useEffect(() => {
    let disposed = false;
    let pending = false;
    let processing = false;
    let timer: ReturnType<typeof uiClock.setTimeout>;
    const finishedSync = wasSyncing.current && !syncing;
    let firstCheck = true;
    wasSyncing.current = syncing;
    const check = async (foreground = false) => {
      if (disposed || pending || document.hidden) return;
      pending = true;
      try {
        const status = await getCourseMarkdownStatus();
        if (disposed) return;
        processing = status.active ?? status.status === "running";
        setProgress(status);
        const next = JSON.stringify([
          status.status,
          status.total,
          status.text_ready,
          status.completed,
          status.pending,
          status.failed,
          status.wiki?.built,
          status.wiki?.published_courses,
          status.wiki?.covered_sources,
        ]);
        const changed =
          fingerprint.current !== null && fingerprint.current !== next;
        fingerprint.current = next;
        if (changed || foreground || (firstCheck && (syncing || finishedSync)))
          await refresh.current();
      } catch {
        // 状态暂时不可读时保留目录；避免每次失败都重扫全部资料。
        if (
          !disposed &&
          (foreground || (firstCheck && (syncing || finishedSync)))
        )
          await refresh.current();
      } finally {
        firstCheck = false;
        pending = false;
        if (!disposed && (syncing || processing))
          timer = uiClock.setTimeout(() => void check(), 5000);
      }
    };
    const foreground = () => {
      if (!document.hidden) {
        uiClock.clearTimeout(timer);
        void check(true);
      }
    };
    timer = uiClock.setTimeout(() => void check(), 0);
    window.addEventListener("focus", foreground);
    document.addEventListener("visibilitychange", foreground);
    return () => {
      disposed = true;
      uiClock.clearTimeout(timer);
      window.removeEventListener("focus", foreground);
      document.removeEventListener("visibilitychange", foreground);
    };
  }, [syncing]);
  return progress;
}
