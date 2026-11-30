import type { CalendarEventItem } from "@/components/CalendarView";
import { isAllDay, onDay } from "./ScheduleGrid";
export function agendaEnd(event: CalendarEventItem): number {
  if (event.endAt) return Date.parse(event.endAt);
  const start = new Date(event.startAt);
  if (isAllDay(event))
    return new Date(
      start.getFullYear(),
      start.getMonth(),
      start.getDate() + 1,
    ).getTime();
  return Date.parse(event.deadlineAt || event.startAt);
}
export function remainingToday(events: CalendarEventItem[], now: Date) {
  return events.filter(
    (event) => onDay(event, now) && agendaEnd(event) > now.getTime(),
  );
}
