import { useEffect, useRef } from "react";
import { useToast } from "@/components/Toast";
import { invoke } from "@/lib/api";
import { requestFacilities } from "@/lib/facilityMonitorNavigation";
import { uiClock } from "@/lib/uiClock";

type MonitorEvent = { id: string; kind: string; message: string };
type MonitorTask = { state?: string };
const ACTIVE_MONITOR_STATES = new Set([
  "monitoring",
  "available",
  "booking",
  "unknown",
]);
export function FacilityMonitorAlerts() {
  const { showToast } = useToast();
  const shown = useRef(new Set<string>());
  useEffect(() => {
    let active = true;
    let busy = false;
    let timer: number | null = null;
    let nextDelay = 30000;
    const clearTimer = () => {
      if (timer !== null) {
        uiClock.clearTimeout(timer);
        timer = null;
      }
    };
    const schedule = () => {
      clearTimer();
      if (!active || document.hidden) return;
      timer = uiClock.setTimeout(() => {
        timer = null;
        void read();
      }, nextDelay);
    };
    const read = async () => {
      if (!active || busy || document.hidden) return;
      busy = true;
      try {
        const result = await invoke<{
          events?: MonitorEvent[];
          tasks?: MonitorTask[];
        }>("campus_monitor_list");
        if (!active) return;
        const hasActiveTasks = (result.tasks ?? []).some((task) =>
          ACTIVE_MONITOR_STATES.has(String(task.state ?? "")),
        );
        const ids: string[] = [];
        for (const event of result.events ?? []) {
          if (!/^[0-9a-f]{32}$/.test(event.id)) continue;
          ids.push(event.id);
          if (shown.current.has(event.id)) continue;
          showToast({
            id: `campus-monitor-${event.id}`,
            kind: ["booked", "available"].includes(event.kind)
              ? "success"
              : "info",
            message: event.message,
            duration: 12000,
            action: { label: "查看跟踪任务", onClick: requestFacilities },
          });
          shown.current.add(event.id);
          if (shown.current.size > 256) {
            const oldest = shown.current.values().next().value;
            if (oldest) shown.current.delete(oldest);
          }
        }
        nextDelay = hasActiveTasks || ids.length > 0 ? 5000 : 30000;
        if (ids.length) await invoke("campus_monitor_ack", { event_ids: ids });
      } catch {
        // 系统通知独立运行；暂时断开时保留后台事件，连接恢复后续读。
        nextDelay = 5000;
      } finally {
        busy = false;
        schedule();
      }
    };
    const onVisibilityChange = () => {
      if (document.hidden) {
        clearTimer();
      } else {
        void read();
      }
    };
    void read();
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      active = false;
      clearTimer();
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [showToast]);
  return null;
}
