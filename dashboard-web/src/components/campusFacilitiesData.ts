export type Action =
  | "seats"
  | "occupancy"
  | "search"
  | "holdings"
  | "spaces"
  | "library_bookings"
  | "rooms"
  | "check"
  | "meeting_bookings";
export type Row = Record<string, unknown>;
export type Result = {
  status: "ok" | "needs_login" | "error";
  items: Row[];
  libraries?: Row[];
  campuses?: Row[];
  total?: number;
  remain?: number;
  source?: string;
  url?: string;
  queried_at?: string;
  message?: string;
  available?: boolean;
  has_more?: boolean;
  site?: "library_seat" | "library_space" | "meeting";
};
export function text(value: unknown): string {
  if (typeof value === "string" || typeof value === "number")
    return String(value);
  if (Array.isArray(value)) return value.map(text).filter(Boolean).join("、");
  return "";
}
export function rows(value: unknown): Row[] {
  return Array.isArray(value)
    ? value.filter(
        (item): item is Row =>
          !!item && typeof item === "object" && !Array.isArray(item),
      )
    : [];
}
export function today(): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date());
  const part = (kind: string) =>
    parts.find((item) => item.type === kind)?.value ?? "";
  return `${part("year")}-${part("month")}-${part("day")}`;
}
export function rowName(row: Row): string {
  return (
    text(row.name ?? row.title ?? row.room_name ?? row.library ?? row.zymc) ||
    "名称未提供"
  );
}
export function seatCount(row: Row): string {
  return `${text(row.remain ?? row.remainCount) || "0"} / ${text(row.total ?? row.totalCount) || "0"}`;
}

export function formatCampusQueryTime(value: unknown): string {
  if (typeof value !== "string" || !/(?:Z|[+-]\d{2}:\d{2})$/i.test(value))
    return "时间待确认";
  const instant = new Date(value);
  if (!Number.isFinite(instant.getTime())) return "时间待确认";
  const parts = new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  }).formatToParts(instant);
  const part = (kind: string) =>
    parts.find((item) => item.type === kind)?.value ?? "";
  return `${part("year")}-${part("month")}-${part("day")} ${part("hour")}:${part("minute")}:${part("second")}`;
}
