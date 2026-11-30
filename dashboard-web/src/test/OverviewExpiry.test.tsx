// @vitest-environment jsdom
import { useEffect, useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { act, cleanup, render, screen } from "@/test/render";
import { V2Overview } from "@/v2/Overview";

vi.mock("@/lib/api", () => ({
  invoke: vi.fn(async () => ({
    courses: 0,
    upcoming_deadlines: 0,
    unread_emails: 0,
    messages: [],
    deadlines: [],
  })),
  getCalendar: vi.fn(async () => ({ month_events: [] })),
  getTimetableSchedule: vi.fn(async () => ({
    events: [
      {
        id: "ending",
        title: "定时结束的课程",
        courseName: "",
        startAt: new Date(Date.now() - 3600000).toISOString(),
        endAt: new Date(Date.now() + 5000).toISOString(),
      },
    ],
  })),
}));
vi.mock("@/v2/nativeCalendar", () => ({
  useNativeCalendar: () => ({ loading: false, events: [], ready: false }),
}));
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});
it("其他日历状态刷新不会把日程到期时间不断推迟", async () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-11-30T09:00:00Z"));
  function RefreshingParent() {
    const [revision, setRevision] = useState(0);
    useEffect(() => {
      const timer = setInterval(() => setRevision((v) => v + 1), 4000);
      return () => clearInterval(timer);
    }, []);
    return (
      <div data-revision={revision}>
        <V2Overview navigate={() => undefined} />
      </div>
    );
  }
  await act(async () => {
    render(<RefreshingParent />);
  });
  expect(screen.getByText("定时结束的课程")).toBeTruthy();
  await act(async () => {
    await vi.advanceTimersByTimeAsync(6000);
  });
  expect(screen.queryByText("定时结束的课程")).toBeNull();
});
