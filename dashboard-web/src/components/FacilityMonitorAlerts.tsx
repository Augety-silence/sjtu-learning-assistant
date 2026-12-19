import { useEffect, useRef } from "react";
import { useToast } from "@/components/Toast";
import { invoke } from "@/lib/api";
import { requestFacilities } from "@/lib/facilityMonitorNavigation";

type MonitorEvent = { id: string; kind: string; message: string };
export function FacilityMonitorAlerts() {
  const { showToast } = useToast();
  const shown = useRef(new Set<string>());
  useEffect(() => {
    let active = true;
    let busy = false;
    const read = async () => {
      if (busy) return;
      busy = true;
      try {
        const result = await invoke<{ events?: MonitorEvent[] }>(
          "campus_monitor_list",
        );
        if (!active) return;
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
        if (ids.length) await invoke("campus_monitor_ack", { event_ids: ids });
      } catch {
        // 系统通知独立运行；暂时断开时保留后台事件，连接恢复后续读。
      } finally {
        busy = false;
      }
    };
    void read();
    const timer = window.setInterval(() => void read(), 5000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [showToast]);
  return null;
}
