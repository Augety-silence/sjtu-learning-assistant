import { describe, expect, it } from "vitest";
import type { CalendarEventItem } from "@/components/CalendarView";
import { remainingToday } from "@/v2/overviewAgenda";

const now = new Date("2026-11-30T13:00:00+08:00");
const event = (
  id: string,
  startAt: string,
  endAt?: string,
  allDay = false,
): CalendarEventItem => ({
  id,
  title: id,
  courseName: "",
  startAt,
  endAt,
  allDay,
});
describe("主页只显示今日尚未结束的日程", () => {
  it("移除已结束和恰好结束的事件，保留进行中、未来和跨日事件", () => {
    const events = [
      event("past", "2026-11-30T09:00:00+08:00", "2026-11-30T10:00:00+08:00"),
      event("boundary", "2026-11-30T12:00:00+08:00", now.toISOString()),
      event("active", "2026-11-30T12:30:00+08:00", "2026-11-30T13:30:00+08:00"),
      event("future", "2026-11-30T14:00:00+08:00"),
      event("span", "2026-11-29T23:00:00+08:00", "2026-12-01T00:00:00+08:00"),
      event("tomorrow", "2026-12-01T09:00:00+08:00"),
    ];
    expect(remainingToday(events, now).map((e) => e.id)).toEqual([
      "active",
      "future",
      "span",
    ]);
    expect(
      remainingToday(events, new Date("2026-11-30T15:00:00+08:00")).map(
        (e) => e.id,
      ),
    ).toEqual(["span"]);
  });
  it("无结束时间的全天事件保留到该日结束，普通无结束时间事件按开始时间到期", () => {
    const local = new Date(2026, 10, 30, 13);
    const day = new Date(2026, 10, 30).toISOString();
    expect(
      remainingToday(
        [event("all-day", day, undefined, true), event("point", day)],
        local,
      ).map((e) => e.id),
    ).toEqual(["all-day"]);
  });
});
