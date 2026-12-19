import {
  ExternalLink,
  Pause,
  Pencil,
  Play,
  RefreshCw,
  Trash2,
  X,
} from "lucide-react";
import { requestAIWebsite } from "@/lib/aiWebsiteNavigation";
import { V2Button } from "@/v2/primitives";
import { formatCampusQueryTime } from "./campusFacilitiesData";
export type MonitorTask = {
  id: string;
  target: "library_seat" | "library_space" | "meeting";
  mode: "notify" | "auto_book";
  profile?: "default" | "secondary";
  date: string;
  start_time: string;
  end_time: string;
  duration_minutes: number;
  refresh_seconds?: number;
  preferences?: { campus?: string; area?: string; room?: string };
  booking_details?: {
    phone?: string;
    topic?: string;
    participants?: { jaccount: string; name?: string }[];
  };
  state: string;
  message?: string;
  checked_at?: string;
  next_check_at?: string;
  error_category?: string;
  retryable?: boolean;
  retry_after_seconds?: number;
  scanned_areas?: number;
  total_areas?: number;
  has_more?: boolean;
  receipt?: {
    status?: string;
    message?: string;
    booking_id?: string;
    room?: string;
    date?: string;
    start_time?: string;
    end_time?: string;
  };
};
const labels: Record<string, string> = {
  needs_login: "等待登录",
  monitoring: "持续跟踪中",
  available: "发现符合条件的空位",
  booking: "正在提交预约",
  awaiting_review: "已提交，待审核",
  booked: "已预约",
  unknown: "结果未知，请核验",
  paused: "已暂停",
  expired: "已到期",
  needs_input: "等待补充预约信息",
  failed: "检查未完成",
};
const targets = {
  library_seat: "图书馆座位",
  library_space: "图书馆研讨空间",
  meeting: "学生中心会议室",
};
export function CampusMonitorTasks({
  tasks,
  busy,
  confirmDelete,
  setConfirmDelete,
  onEdit,
  positionLabel,
  onControl,
}: {
  tasks: MonitorTask[];
  busy: string;
  confirmDelete: string;
  setConfirmDelete: (id: string) => void;
  onEdit: (task: MonitorTask) => void;
  positionLabel?: (task: MonitorTask) => string;
  onControl: (
    task: MonitorTask,
    action: "pause" | "resume" | "delete" | "check",
  ) => Promise<void>;
}) {
  return (
    <div className="campus-monitor-tasks">
      {tasks.map((task) => {
        const waitingRetry =
          task.state === "failed" &&
          task.error_category === "rate_limited" &&
          task.retryable === true;
        const nextCheck = task.next_check_at
          ? Date.parse(task.next_check_at)
          : Number.NaN;
        const coolingDown =
          waitingRetry &&
          (!Number.isFinite(nextCheck) || nextCheck > Date.now());
        const scannedAreas = task.scanned_areas;
        const totalAreas = task.total_areas;
        const partialScan =
          task.has_more === true &&
          typeof scannedAreas === "number" &&
          typeof totalAreas === "number" &&
          Number.isInteger(scannedAreas) &&
          Number.isInteger(totalAreas) &&
          totalAreas > 0 &&
          scannedAreas >= 0 &&
          scannedAreas < totalAreas;
        return (
          <article key={task.id} aria-label={`${targets[task.target]}跟踪任务`}>
            <header>
              <h4>
                {targets[task.target]} ·{" "}
                {task.mode === "notify" ? "空位提醒" : "授权预约一次"}
              </h4>
              <span className="campus-monitor-state">
                {waitingRetry ? "等待重试" : labels[task.state] || "状态待确认"}
              </span>
            </header>
            <p>
              {task.date} · {task.start_time}—{task.end_time} · 使用{" "}
              {task.duration_minutes} 分钟
            </p>
            <p>
              {positionLabel
                ? positionLabel(task)
                : [
                    task.preferences?.campus,
                    task.preferences?.area,
                    task.preferences?.room,
                  ]
                    .filter(
                      (value): value is string =>
                        typeof value === "string" && value.length > 0,
                    )
                    .map((value) =>
                      /^\d+$|^[0-9a-f-]{16,}$/i.test(value)
                        ? "已指定位置（编辑查看）"
                        : value,
                    )
                    .filter(
                      (value, index, values) => values.indexOf(value) === index,
                    )
                    .join(" · ") || "在所选服务范围内寻找符合条件的位置"}{" "}
              · {task.profile === "secondary" ? "备用账户" : "默认账户"}
            </p>
            {task.message && (
              <p className="campus-monitor-note">{task.message}</p>
            )}
            {task.receipt && (
              <p className="campus-monitor-receipt">
                {task.receipt.message ||
                  task.receipt.status ||
                  "预约回执已保存"}
                {task.receipt.booking_id
                  ? ` · 预约编号 ${task.receipt.booking_id}`
                  : ""}
              </p>
            )}
            {task.checked_at && (
              <p className="campus-monitor-read">
                最近检查：{formatCampusQueryTime(task.checked_at)}
              </p>
            )}
            {waitingRetry && task.next_check_at && (
              <p className="campus-monitor-read">
                下次检查：{formatCampusQueryTime(task.next_check_at)}
              </p>
            )}
            {partialScan && (
              <p className="campus-monitor-read">
                本次已查 {task.scanned_areas}/{task.total_areas} 个区域
              </p>
            )}
            <div className="campus-monitor-actions">
              {task.state === "paused" ? (
                <V2Button
                  className="primary"
                  disabled={!!busy}
                  onClick={() => void onControl(task, "resume")}
                >
                  <Play size={14} aria-hidden="true" />
                  恢复跟踪
                </V2Button>
              ) : (
                ![
                  "expired",
                  "booked",
                  "awaiting_review",
                  "unknown",
                  "booking",
                ].includes(task.state) && (
                  <V2Button
                    className="v2-button-outline"
                    disabled={!!busy}
                    onClick={() => void onControl(task, "pause")}
                  >
                    <Pause size={14} aria-hidden="true" />
                    暂停跟踪
                  </V2Button>
                )
              )}
              {![
                "expired",
                "booked",
                "awaiting_review",
                "unknown",
                "booking",
              ].includes(task.state) && (
                <V2Button
                  className={
                    task.state === "paused" || task.state === "needs_login"
                      ? "v2-button-outline"
                      : "primary"
                  }
                  disabled={!!busy || coolingDown}
                  title={coolingDown ? "冷却中，将按计划自动重试" : undefined}
                  onClick={() => void onControl(task, "check")}
                >
                  <RefreshCw size={14} aria-hidden="true" />
                  立即检查
                </V2Button>
              )}
              {!["booking", "booked", "awaiting_review", "unknown"].includes(
                task.state,
              ) && (
                <V2Button
                  className="v2-button-outline"
                  disabled={!!busy}
                  onClick={() => onEdit(task)}
                >
                  <Pencil size={14} aria-hidden="true" />
                  修改任务
                </V2Button>
              )}
              <V2Button
                className={
                  task.state === "needs_login" ? "primary" : "v2-button-outline"
                }
                disabled={!!busy}
                onClick={() =>
                  requestAIWebsite(task.target, task.profile || "default")
                }
              >
                <ExternalLink size={14} aria-hidden="true" />
                {task.state === "needs_login" ? "在应用内登录" : "打开官方服务"}
              </V2Button>
              {task.state !== "booking" && (
                <V2Button
                  className="v2-button-outline campus-monitor-danger"
                  disabled={!!busy}
                  onClick={() => setConfirmDelete(task.id)}
                >
                  <Trash2 size={14} aria-hidden="true" />
                  删除任务
                </V2Button>
              )}
            </div>
            {confirmDelete === task.id && (
              <div
                className="campus-monitor-delete"
                role="group"
                aria-label="删除任务确认"
              >
                <p>删除后停止跟踪；已提交的官方预约请到官方服务中处理。</p>
                <div className="campus-monitor-delete-actions">
                  <V2Button
                    className="campus-monitor-danger is-confirm"
                    disabled={!!busy}
                    onClick={() => void onControl(task, "delete")}
                  >
                    <Trash2 size={14} aria-hidden="true" />
                    确认删除任务
                  </V2Button>
                  <V2Button
                    className="v2-button-outline"
                    disabled={!!busy}
                    onClick={() => setConfirmDelete("")}
                  >
                    <X size={14} aria-hidden="true" />
                    保留任务
                  </V2Button>
                </div>
              </div>
            )}
          </article>
        );
      })}
    </div>
  );
}
