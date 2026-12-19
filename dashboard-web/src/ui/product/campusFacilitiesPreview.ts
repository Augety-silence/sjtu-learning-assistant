// Deterministic data for the product gallery only; no campus request or booking.
export function createCampusFacilitiesPreview() {
  return (action: string, input: Record<string, unknown>) => {
    if (action === "campus_monitor_list")
      return { tasks: [], events: [], running: false };
    if (action === "campus_monitor_ack") return { acknowledged: true };
    if (
      [
        "campus_monitor_save",
        "campus_monitor_control",
        "campus_monitor_check",
      ].includes(action)
    )
      throw new Error(
        "组件库仅演示只读查询。请在本机应用中管理真实跟踪和预约任务。",
      );
    if (action !== "campus_facilities_query") return undefined;
    const common = {
      status: "ok",
      read_only: true,
      source: "组件库演示数据",
      queried_at: "2026-12-19T10:00:00+08:00",
      items: [] as Record<string, unknown>[],
    };
    if (input.action === "seats")
      return {
        ...common,
        total: 100,
        remain: 25,
        libraries: [
          {
            id: "demo-main",
            name: "主馆（演示）",
            total: 100,
            remain: 25,
            floors: [
              {
                id: "demo-floor",
                name: "三楼",
                total: 100,
                remain: 25,
                areas: [
                  { id: "demo-area", name: "西区", total: 100, remain: 25 },
                ],
              },
            ],
          },
        ],
      };
    if (input.action === "occupancy")
      return {
        ...common,
        items: [{ name: "主馆（演示）", count: 75, max: 100 }],
      };
    if (input.action === "search")
      return {
        ...common,
        total: 1,
        items: [
          {
            record_id: "demo-record",
            title: "线性代数（演示书目）",
            authors: ["演示作者"],
            publisher: "组件库演示",
            date: "2026",
          },
        ],
      };
    if (input.action === "holdings")
      return {
        ...common,
        items: [
          {
            library: "主馆（演示）",
            sub_location: "三楼",
            call_number: "DEMO-001",
            status_label: "演示可借状态",
          },
        ],
      };
    if (input.action === "spaces")
      return {
        ...common,
        campuses: [{ id: "demo-campus", name: "主馆（演示）" }],
        ...(input.campus
          ? {
              items: [
                { id: "demo-space", name: "研讨空间（演示）", capacity: 6 },
              ],
            }
          : {}),
      };
    if (input.action === "rooms")
      return {
        ...common,
        date: input.date,
        total: 1,
        items: [
          {
            id: "demo-meeting",
            name: "讨论室（演示）",
            number: "DEMO-101",
            capacity: 8,
            participant_count: 2,
            open_time: "09:00",
            close_time: "18:00",
            reservations: [],
          },
        ],
      };
    if (input.action === "check")
      return {
        ...common,
        available: true,
        message: "这是时段校验演示，不代表真实可预约。",
      };
    return common;
  };
}
