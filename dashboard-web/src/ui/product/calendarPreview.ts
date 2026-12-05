import type { ProductData } from "./fixtures";
export function createCalendarPreview(data: ProductData) {
  let enabled = true;
  let events = [
    {
      id: "preview-personal-1",
      calendar_id: "preview-calendar",
      calendar_title: "个人日程",
      title: "整理文本分类实验报告",
      start_at: data.daysFromNow(0, 18),
      end_at: data.daysFromNow(0, 19),
      all_day: false,
      timezone: "Asia/Shanghai",
      location: "图书馆",
      notes: "完成误差分析与图表",
      revision: "1",
      writable: true,
      recurring: false,
      alarms: [-900],
    },
  ];
  return (action: string, payload: Record<string, unknown>): unknown => {
    if (action === "native_calendar_status")
      return {
        supported: true,
        enabled,
        authorization: "full_access",
        reminders_supported: true,
      };
    if (action === "native_calendar_calendars")
      return {
        items: [
          {
            id: "preview-calendar",
            title: "个人日程",
            writable: true,
            source: "内存预览",
          },
        ],
      };
    if (action === "native_calendar_events")
      return {
        items: events.filter(
          (e) =>
            (!payload.start_at || e.end_at >= String(payload.start_at)) &&
            (!payload.end_at || e.start_at <= String(payload.end_at)),
        ),
        truncated: false,
      };
    if (action === "native_calendar_save") {
      const event = {
        ...events[0],
        ...payload,
        id: String(payload.id || crypto.randomUUID()),
        revision: crypto.randomUUID(),
        calendar_title: "个人日程",
        writable: true,
        recurring: false,
      } as (typeof events)[number];
      events = [...events.filter((e) => e.id !== event.id), event];
      return event;
    }
    if (action === "native_calendar_delete") {
      events = events.filter((e) => e.id !== payload.id);
      return { deleted: true };
    }
    if (action === "native_calendar_connect") {
      enabled = true;
      return { enabled };
    }
    if (action === "native_calendar_disconnect") {
      enabled = false;
      return { enabled };
    }
    if (action === "timetable_schedule")
      return {
        events: [
          {
            id: "preview-course-1",
            title: "文本分析与大模型",
            courseName: "文本分析与大模型",
            canonicalCourseId: "1001",
            startAt: data.daysFromNow(0, 10),
            endAt: data.daysFromNow(0, 12),
            location: "东上院 201",
            source: "timetable",
            eventType: "course",
          },
          ...data.timetableSchedule.events,
        ],
      };
    return undefined;
  };
}
