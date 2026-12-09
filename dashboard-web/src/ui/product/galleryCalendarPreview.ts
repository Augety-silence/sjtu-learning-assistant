import type { NativeEvent } from "@/v2/nativeCalendar";
import { createCalendarPreview } from "./calendarPreview";
import type { ProductData } from "./fixtures";
import { getLocalExcerpts } from "./localExcerptPreview";

export const galleryCalendarMessage =
  "演示个人日程仅保存在当前 HTML 内存中，不写入系统日历";

type Snapshot = NativeEvent & { preview: true };
type Request = { signature: string; response: unknown };

function clone(event: NativeEvent): Snapshot {
  return { ...event, alarms: [...event.alarms], preview: true };
}
function timestamp(value: unknown, field: string): number {
  if (
    typeof value !== "string" ||
    !/^\d{4}-\d{2}-\d{2}T.+(?:Z|[+-]\d{2}:\d{2})$/i.test(value) ||
    !Number.isFinite(Date.parse(value))
  )
    throw new Error(`${field}须为含时区的有效时间`);
  return Date.parse(value);
}

/** 生产日程组件的隔离数据桥；一个reader实例对应一次HTML演示。 */
export function createGalleryCalendarPreview(
  data: ProductData,
  startConnected = true,
  linkedCourses: readonly string[] = getLocalExcerpts()?.courses.map(
    (course) => course.name,
  ) ||
    ("items" in data.courseCapabilities.courses
      ? data.courseCapabilities.courses.items.map(
          (course) => course.course_name,
        )
      : [data.courseCapabilities.courses.course_name]
    ).filter(
      (name): name is string => typeof name === "string" && name.length > 0,
    ),
) {
  const original = createCalendarPreview(data);
  const calendarId = "preview-calendar";
  const calendarTitle = "演示个人日程";
  let enabled = startConnected;
  let linkedCount = 0;
  let revision = 1;
  let events = (
    (startConnected
      ? original("native_calendar_events", {})
      : { items: [] }) as { items: NativeEvent[] }
  ).items.map((event) => ({
    ...clone(event),
    calendar_id: calendarId,
    calendar_title: calendarTitle,
    revision: `gallery-revision-${revision++}`,
  }));
  const requests = new Map<string, Request>();

  const runMutation = (
    action: string,
    payload: Record<string, unknown>,
    mutate: () => unknown,
  ) => {
    if (!enabled) throw new Error("演示日历未启用，请先连接演示日历");
    if (typeof payload.request_id !== "string" || !payload.request_id.trim())
      throw new Error("演示日程操作缺少请求标识，请重试");
    const key = `${action}:${payload.request_id}`;
    const signature = JSON.stringify(
      Object.entries(payload).sort(([a], [b]) => a.localeCompare(b)),
    );
    const cached = requests.get(key);
    if (cached) {
      if (cached.signature !== signature)
        throw new Error("同一请求的内容发生变化，请使用新的操作请求");
      return structuredClone(cached.response);
    }
    const response = mutate();
    if (requests.size >= 256) requests.delete(requests.keys().next().value!);
    requests.set(key, { signature, response: structuredClone(response) });
    return response;
  };
  const currentEvent = (payload: Record<string, unknown>) => {
    const current = events.find((event) => event.id === payload.id);
    if (!current) throw new Error("演示日程不存在或已删除，请重新读取日历");
    if (payload.revision !== current.revision)
      throw new Error("日程已在其他位置修改，请重新读取后重试");
    if (payload.span !== undefined && payload.span !== "this")
      throw new Error("演示仅支持修改或删除本次日程");
    return current;
  };

  return (action: string, payload: Record<string, unknown> = {}): unknown => {
    switch (action) {
      case "native_calendar_status":
        return {
          supported: true,
          enabled,
          authorization: "full_access",
          reminders_supported: true,
          preview: true,
          preview_message:
            linkedCount > 0
              ? `新增 ${linkedCount} 门课程安排。课程名称来自本机节选，日期时段为演示编排；不写入系统日历。`
              : galleryCalendarMessage,
          preview_course_count: linkedCount,
        };
      case "native_calendar_calendars":
        return {
          items: [
            {
              id: calendarId,
              title: calendarTitle,
              writable: true,
              source: "HTML 内存仿真",
            },
          ],
          preview: true,
        };
      case "native_calendar_events": {
        const start =
          payload.start_at === undefined
            ? -Infinity
            : timestamp(payload.start_at, "查询开始");
        const end =
          payload.end_at === undefined
            ? Infinity
            : timestamp(payload.end_at, "查询结束");
        if (end < start) throw new Error("查询结束时间不能早于开始时间");
        return {
          items: enabled
            ? events
                .filter(
                  (event) =>
                    Date.parse(event.end_at) >= start &&
                    Date.parse(event.start_at) <= end,
                )
                .sort((a, b) => Date.parse(a.start_at) - Date.parse(b.start_at))
                .map(clone)
            : [],
          truncated: false,
          preview: true,
        };
      }
      case "native_calendar_save":
        return runMutation(action, payload, () => {
          const previous = payload.id ? currentEvent(payload) : undefined;
          if (payload.calendar_id !== calendarId)
            throw new Error("请选择可写的演示个人日历");
          const title =
            typeof payload.title === "string" ? payload.title.trim() : "";
          if (!title || title.length > 200)
            throw new Error("请填写1至200字的日程标题");
          const start = timestamp(payload.start_at, "开始时间");
          const end = timestamp(payload.end_at, "结束时间");
          if (end <= start) throw new Error("结束时间须晚于开始时间");
          if (!previous && events.length >= 256)
            throw new Error("演示日程已达256项，请删除或重置演示");
          const suppliedAlarms = payload.alarms ?? previous?.alarms ?? [];
          if (
            !Array.isArray(suppliedAlarms) ||
            suppliedAlarms.some(
              (alarm) => typeof alarm !== "number" || !Number.isFinite(alarm),
            )
          )
            throw new Error("演示提醒格式无效");
          const event: Snapshot = {
            id: previous?.id ?? `gallery-event-${crypto.randomUUID()}`,
            origin: previous?.origin ?? "manual",
            calendar_id: calendarId,
            calendar_title: calendarTitle,
            title,
            start_at: String(payload.start_at),
            end_at: String(payload.end_at),
            all_day: payload.all_day === true,
            timezone:
              typeof payload.timezone === "string"
                ? payload.timezone
                : "Asia/Shanghai",
            location:
              typeof payload.location === "string" ? payload.location : "",
            notes: typeof payload.notes === "string" ? payload.notes : "",
            revision: `gallery-revision-${revision++}`,
            writable: true,
            recurring: false,
            alarms: [...suppliedAlarms] as number[],
            preview: true,
          };
          events = [...events.filter((item) => item.id !== event.id), event];
          return clone(event);
        });
      case "native_calendar_delete":
        return runMutation(action, payload, () => {
          const event = currentEvent(payload);
          events = events.filter((item) => item.id !== event.id);
          return { deleted: true, id: event.id, preview: true };
        });
      case "native_calendar_connect":
        if (!startConnected && !linkedCount) {
          const names = [...new Set(linkedCourses.filter(Boolean))].slice(
            0,
            64,
          );
          const today = new Date(data.daysFromNow(0));
          const weekOffset = -((today.getDay() + 6) % 7);
          const linked = names.map(
            (title, index): Snapshot => ({
              id: `gallery-linked-course-${index}`,
              origin: "local-sync",
              calendar_id: calendarId,
              calendar_title: "本机课程 · 演示时段",
              title,
              start_at: data.daysFromNow(
                weekOffset + (index % 4),
                8 + (Math.floor(index / 4) % 4) * 3,
              ),
              end_at: data.daysFromNow(
                weekOffset + (index % 4),
                10 + (Math.floor(index / 4) % 4) * 3,
              ),
              all_day: false,
              timezone: "Asia/Shanghai",
              location: "演示课程安排",
              notes: "课程名称来自本机节选；日期、地点与时段为演示编排。",
              revision: `gallery-revision-${revision++}`,
              writable: false,
              recurring: false,
              alarms: [],
              preview: true,
            }),
          );
          events = [...events, ...linked];
          linkedCount = linked.length;
        }
        enabled = true;
        return { enabled, preview: true, message: galleryCalendarMessage };
      case "native_calendar_disconnect":
        enabled = false;
        return { enabled, preview: true, message: galleryCalendarMessage };
      default:
        return original(action, payload);
    }
  };
}
