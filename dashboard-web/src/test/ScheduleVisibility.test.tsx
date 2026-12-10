// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { CalendarEventItem } from "@/components/CalendarView";
import { dateKey } from "@/v2/calendarData";
import { ScheduleGrid } from "@/v2/ScheduleGrid";

const day = new Date(2026, 11, 9, 12);
const timed = (
  id: string,
  hour: number,
  source = "native",
): CalendarEventItem => ({
  id,
  title: id,
  courseName: "学习安排",
  source,
  startAt: new Date(2026, 11, 9, hour).toISOString(),
  endAt: new Date(2026, 11, 9, hour + 1).toISOString(),
});
function Grid({ events = [] }: { events?: CalendarEventItem[] }) {
  return (
    <ScheduleGrid
      mode="day"
      days={[day]}
      monthDays={[]}
      events={events}
      selected={dateKey(day)}
      onChoose={vi.fn()}
      onCreate={vi.fn()}
      onOpen={vi.fn()}
      onOpenDay={vi.fn()}
    />
  );
}
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});
it("深夜首屏与异步连接结果定位白天安排，轮询不夺走手动滚动", () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2026, 11, 9, 23, 30));
  const view = render(<Grid />);
  const scroll = screen.getByLabelText("00:00至24:00时间网格，可上下滚动");
  expect(scroll.scrollTop).toBe(512);
  view.rerender(<Grid events={[timed("同步课程", 9)]} />);
  expect(scroll.scrollTop).toBe(544);
  scroll.scrollTop = 900;
  fireEvent.wheel(scroll);
  fireEvent.scroll(scroll);
  view.rerender(
    <Grid events={[timed("同步课程", 9), timed("再次同步", 10)]} />,
  );
  vi.advanceTimersByTime(60000);
  expect(scroll.scrollTop).toBe(900);
});
it("时间范围是可见内容，同步与手动在日月全天格子有明确来源", () => {
  render(
    <Grid events={[timed("同步课程", 9), timed("手动复习", 11, "personal")]} />,
  );
  expect(screen.getByText(/时间轴 00:00–24:00/)).toBeTruthy();
  expect(
    screen
      .getByRole("button", { name: /同步课程/ })
      .getAttribute("data-schedule-source"),
  ).toBe("local-sync");
  expect(
    screen
      .getByRole("button", { name: /手动复习/ })
      .getAttribute("data-schedule-source"),
  ).toBe("manual");
});

it("日周月和全天来源一致，用户主动定位后显示正确时段", () => {
  const entries = [
    timed("同步课程", 9),
    { ...timed("原生手动", 11), calendarOrigin: "manual" as const },
    { ...timed("全天手动", 0, "personal"), allDay: true },
  ];
  const common = {
    days: [day],
    monthDays: [day],
    events: entries,
    selected: dateKey(day),
    onChoose: vi.fn(),
    onCreate: vi.fn(),
    onOpen: vi.fn(),
    onOpenDay: vi.fn(),
  };
  const view = render(<ScheduleGrid {...common} mode="week" />);
  const scroll = screen.getByLabelText("00:00至24:00时间网格，可上下滚动");
  Object.defineProperty(scroll, "clientHeight", {
    configurable: true,
    value: 256,
  });
  scroll.scrollTop = 900;
  fireEvent.scroll(scroll);
  expect(screen.getByLabelText("当前可见时段").textContent).toBe("14:00–18:30");
  fireEvent.click(screen.getByRole("button", { name: "查看日程时段" }));
  expect(scroll.scrollTop).toBe(544);
  expect(screen.getByLabelText("当前可见时段").textContent).toBe("08:30–12:30");
  view.rerender(<ScheduleGrid {...common} mode="month" />);
  expect(
    screen
      .getByRole("button", { name: /同步课程/ })
      .getAttribute("data-schedule-source"),
  ).toBe("local-sync");
  expect(
    screen
      .getByRole("button", { name: /原生手动/ })
      .getAttribute("data-schedule-source"),
  ).toBe("manual");
  expect(
    screen
      .getByRole("button", { name: /全天手动/ })
      .getAttribute("data-schedule-source"),
  ).toBe("manual");
  view.rerender(<ScheduleGrid {...common} mode="day" />);
  expect(
    screen.getByLabelText("00:00至24:00时间网格，可上下滚动").scrollTop,
  ).toBe(544);
});
it("刚保存与调整时间的日程都定位到自己的格子", () => {
  const early = timed("人工安排", 9, "personal"),
    later = timed("人工安排", 16, "personal");
  const common = {
    days: [day],
    monthDays: [],
    selected: dateKey(day),
    onChoose: vi.fn(),
    onCreate: vi.fn(),
    onOpen: vi.fn(),
    onOpenDay: vi.fn(),
  };
  const view = render(
    <ScheduleGrid {...common} mode="day" events={[early]} focusEvent={early} />,
  );
  expect(
    screen.getByLabelText("00:00至24:00时间网格，可上下滚动").scrollTop,
  ).toBe(544);
  view.rerender(
    <ScheduleGrid {...common} mode="day" events={[later]} focusEvent={later} />,
  );
  expect(
    screen.getByLabelText("00:00至24:00时间网格，可上下滚动").scrollTop,
  ).toBe(992);
});

it("30分钟格子保留真实高度并使用可容纳标题与时间的紧凑排版", () => {
  const event = {
    ...timed("半小时复习", 10, "personal"),
    endAt: new Date(2026, 11, 9, 10, 30).toISOString(),
  };
  render(<Grid events={[event]} />);
  const card = screen.getByRole("button", { name: /半小时复习/ });
  expect(card.style.height).toBe("32px");
  expect(card.classList.contains("is-short")).toBe(true);
  expect(card.querySelector("time")?.textContent).toContain("10:00 – 10:30");
});
