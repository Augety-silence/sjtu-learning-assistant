import { useEffect, useRef, useState } from "react";
import { getCourseMarkdownStatus } from "@/lib/api";
import type { CourseMarkdownStatus } from "@/lib/types";

/** 仅在同步或课件处理期间轮询目录；串行等待回读，空闲不扫描知识文件。 */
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
    let timer: ReturnType<typeof setTimeout>;
    const finishedSync = wasSyncing.current && !syncing;
    wasSyncing.current = syncing;
    const check = async (foreground = false) => {
      if (disposed || pending || document.hidden) return;
      pending = true;
      try {
        const status = await getCourseMarkdownStatus();
        if (disposed) return;
        processing = status.status === "running";
        setProgress(status);
        const next = JSON.stringify([
          status.status,
          status.total,
          status.text_ready,
          status.completed,
          status.pending,
          status.failed,
        ]);
        const changed =
          fingerprint.current !== null && fingerprint.current !== next;
        fingerprint.current = next;
        if (syncing || finishedSync || changed || foreground)
          await refresh.current();
      } catch {
        // 状态暂时不可读时保留已展示的资料；同步中仍按正常间隔回读目录。
        if (!disposed && (syncing || finishedSync || foreground))
          await refresh.current();
      } finally {
        pending = false;
        if (!disposed && (syncing || processing))
          timer = setTimeout(() => void check(), 5000);
      }
    };
    const foreground = () => {
      if (!document.hidden) {
        clearTimeout(timer);
        void check(true);
      }
    };
    timer = setTimeout(() => void check(), 0);
    window.addEventListener("focus", foreground);
    document.addEventListener("visibilitychange", foreground);
    return () => {
      disposed = true;
      clearTimeout(timer);
      window.removeEventListener("focus", foreground);
      document.removeEventListener("visibilitychange", foreground);
    };
  }, [syncing]);
  return progress;
}
