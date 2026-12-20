// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { requestAIWebsite } from "@/lib/aiWebsiteNavigation";
import { invoke } from "@/lib/api";
import { CampusFacilityMonitor } from "./CampusFacilityMonitor";

const { showToast } = vi.hoisted(() => ({ showToast: vi.fn() }));
vi.mock("@/components/Toast", () => ({ useToast: () => ({ showToast }) }));
vi.mock("@/lib/api", () => ({ invoke: vi.fn() }));
vi.mock("@/lib/aiWebsiteNavigation", () => ({ requestAIWebsite: vi.fn() }));
const task = {
  id: "a".repeat(32),
  target: "meeting",
  mode: "notify",
  profile: "default",
  date: "2026-12-20",
  start_time: "09:00",
  end_time: "18:00",
  duration_minutes: 60,
  refresh_seconds: 60,
  preferences: { room: "A101" },
  state: "monitoring",
  message: "等待符合条件的空位",
};
function locationReply(action: string, payload?: Record<string, unknown>) {
  if (action !== "campus_facilities_query") return null;
  if (payload?.action === "seats")
    return {
      status: "ok",
      libraries: [
        {
          id: "3",
          name: "主馆",
          floors: [
            {
              name: "三楼",
              areas: [
                { id: "311", name: "西区" },
                { id: "312", name: "东区" },
              ],
            },
          ],
        },
        {
          id: "1",
          name: "包玉刚馆",
          floors: [{ name: "二楼", areas: [{ id: "111", name: "阅览区" }] }],
        },
      ],
    };
  if (payload?.action === "spaces")
    return {
      status: "ok",
      campuses: [{ id: "3", name: "主馆" }],
      items: payload.campus ? [{ id: "301", name: "研讨间" }] : [],
    };
  return {
    status: "ok",
    items: [{ id: "meeting-1", name: "A101", number: "A101" }],
    total: 1,
    has_more: false,
  };
}
function reply(action: string, payload?: Record<string, unknown>) {
  return locationReply(action, payload) || { tasks: [], events: [] };
}
beforeEach(() => {
  // 固定上海日期，保留 waitFor 和轮询使用的真实计时器。
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-20T08:00:00+08:00"));
  vi.mocked(invoke).mockReset();
  vi.mocked(invoke).mockImplementation(async (action, payload) =>
    reply(action, payload),
  );
  showToast.mockReset();
  vi.mocked(requestAIWebsite).mockReset();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});
async function open(profile: "default" | "secondary" = "default") {
  const view = render(<CampusFacilityMonitor profile={profile} />);
  fireEvent.click(screen.getByRole("button", { name: "管理跟踪任务" }));
  await screen.findAllByText(/还没有跟踪任务|等待符合条件的空位|结果尚未确认/);
  await waitFor(() =>
    expect(screen.queryByText("正在读取官方位置…")).toBeNull(),
  );
  return view;
}
it("折叠时不读取任务，展开才读取持久状态", async () => {
  render(<CampusFacilityMonitor />);
  expect(invoke).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "管理跟踪任务" }));
  await screen.findByText(/还没有跟踪任务/);
  expect(invoke).toHaveBeenCalledWith("campus_monitor_list", {});
});
it("创建提醒任务采用明确时间窗口，不申请自动写入授权", async () => {
  await open("secondary");
  fireEvent.change(screen.getByLabelText("使用日期"), {
    target: { value: "2026-12-20" },
  });
  await waitFor(() =>
    expect(screen.getByLabelText("馆舍").hasAttribute("disabled")).toBe(false),
  );
  fireEvent.change(screen.getByLabelText("馆舍"), {
    target: { value: "3" },
  });
  fireEvent.change(screen.getByLabelText("区域"), {
    target: { value: "311" },
  });
  await waitFor(() =>
    expect(
      screen
        .getByRole("button", { name: "创建跟踪任务" })
        .hasAttribute("disabled"),
    ).toBe(false),
  );
  fireEvent.click(screen.getByRole("button", { name: "创建跟踪任务" }));
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("campus_monitor_save", {
      target: "library_seat",
      mode: "notify",
      profile: "secondary",
      date: "2026-12-20",
      start_time: "09:00",
      end_time: "18:00",
      duration_minutes: 60,
      refresh_seconds: 60,
      preferences: { campus: "3", area: "311" },
    }),
  );
  expect(showToast).toHaveBeenCalledWith(
    expect.objectContaining({
      kind: "success",
      message: expect.stringContaining("已开启持续跟踪"),
    }),
  );
});
it("自动预约必须先勾选具体范围授权，改日期后撤销旧勾选", async () => {
  await open();
  fireEvent.change(screen.getByLabelText("发现空位后"), {
    target: { value: "auto_book" },
  });
  const create = screen.getByRole("button", { name: "创建跟踪任务" });
  expect(create.hasAttribute("disabled")).toBe(true);
  fireEvent.click(
    screen.getByRole("checkbox", { name: "授权按以上范围预约一次" }),
  );
  expect(create.hasAttribute("disabled")).toBe(false);
  fireEvent.change(screen.getByLabelText("使用日期"), {
    target: { value: "2026-12-21" },
  });
  expect(create.hasAttribute("disabled")).toBe(true);
  await waitFor(() =>
    expect(
      screen
        .getByRole("checkbox", { name: "授权按以上范围预约一次" })
        .hasAttribute("disabled"),
    ).toBe(false),
  );
  fireEvent.click(
    screen.getByRole("checkbox", { name: "授权按以上范围预约一次" }),
  );
  fireEvent.click(create);
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith(
      "campus_monitor_save",
      expect.objectContaining({
        mode: "auto_book",
        grant: true,
        date: "2026-12-21",
      }),
    ),
  );
});
it("时间窗口短于使用时长时阻止保存", async () => {
  await open();
  fireEvent.change(screen.getByLabelText("时间窗口结束"), {
    target: { value: "09:30" },
  });
  fireEvent.click(screen.getByRole("button", { name: "创建跟踪任务" }));
  await screen.findByText("使用时长不能超过所选时间窗口。");
  expect(
    vi
      .mocked(invoke)
      .mock.calls.some(([action]) => action === "campus_monitor_save"),
  ).toBe(false);
});
it("保存失败保留表单及授权，不报告已开启", async () => {
  await open();
  vi.mocked(invoke).mockImplementation(async (action, payload) => {
    if (action === "campus_monitor_save") throw new Error("服务尚未连接");
    return reply(action, payload);
  });
  fireEvent.change(screen.getByLabelText("区域"), {
    target: { value: "312" },
  });
  fireEvent.click(screen.getByRole("button", { name: "创建跟踪任务" }));
  await screen.findByText("服务尚未连接");
  expect((screen.getByLabelText("区域") as HTMLInputElement).value).toBe("312");
  expect(showToast).not.toHaveBeenCalled();
});
it("连点保存只提交一次，等待同一个操作返回", async () => {
  await open();
  let finish: (value: unknown) => void = () => {};
  vi.mocked(invoke).mockImplementation((action, payload) =>
    action === "campus_monitor_save"
      ? new Promise((resolve) => {
          finish = resolve;
        })
      : Promise.resolve(reply(action, payload)),
  );
  const form = screen.getByRole("form", { name: "跟踪任务设置" });
  fireEvent.submit(form);
  fireEvent.submit(form);
  expect(
    vi
      .mocked(invoke)
      .mock.calls.filter(([action]) => action === "campus_monitor_save"),
  ).toHaveLength(1);
  await act(async () => finish({ task }));
});
it("未知预约结果保留核验入口，不能重放检查或授权", async () => {
  vi.mocked(invoke).mockResolvedValue({
    tasks: [
      { ...task, mode: "auto_book", state: "unknown", message: "结果尚未确认" },
    ],
    events: [],
  });
  await open();
  await screen.findByText("结果未知，请核验");
  expect(screen.queryByRole("button", { name: "立即检查" })).toBeNull();
  expect(screen.queryByRole("button", { name: "恢复跟踪" })).toBeNull();
  expect(screen.queryByRole("button", { name: "修改任务" })).toBeNull();
  const article = screen.getByRole("article", {
    name: "学生中心会议室跟踪任务",
  });
  fireEvent.click(
    within(article).getByRole("button", { name: "打开官方服务" }),
  );
  expect(requestAIWebsite).toHaveBeenCalledWith("meeting", "default");
});
it("暂停和删除只作用于选中任务，删除需具体确认", async () => {
  vi.mocked(invoke).mockResolvedValue({ tasks: [task], events: [] });
  await open();
  fireEvent.click(screen.getByRole("button", { name: "暂停跟踪" }));
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("campus_monitor_control", {
      id: task.id,
      action: "pause",
    }),
  );
  await waitFor(() =>
    expect(
      screen.getByRole("button", { name: "删除任务" }).hasAttribute("disabled"),
    ).toBe(false),
  );
  fireEvent.click(screen.getByRole("button", { name: "删除任务" }));
  expect(
    vi
      .mocked(invoke)
      .mock.calls.some(([, payload]) => payload?.action === "delete"),
  ).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "确认删除任务" }));
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("campus_monitor_control", {
      id: task.id,
      action: "delete",
    }),
  );
});
it("不同网页账户的任务不混入当前账户表单", async () => {
  vi.mocked(invoke).mockResolvedValue({
    tasks: [
      task,
      {
        ...task,
        id: "b".repeat(32),
        profile: "secondary",
        preferences: { room: "B201" },
      },
    ],
    events: [],
  });
  await open("secondary");
  expect(screen.getByText(/B201/)).toBeTruthy();
  expect(screen.queryByText(/A101/)).toBeNull();
});
it("10秒读取一次状态，收起后停止轮询", async () => {
  vi.useRealTimers();
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-20T08:00:00+08:00"));
  render(<CampusFacilityMonitor />);
  fireEvent.click(screen.getByRole("button", { name: "管理跟踪任务" }));
  await act(async () => {});
  expect(
    vi
      .mocked(invoke)
      .mock.calls.filter(([action]) => action === "campus_monitor_list"),
  ).toHaveLength(1);
  await act(async () => vi.advanceTimersByTime(10000));
  expect(
    vi
      .mocked(invoke)
      .mock.calls.filter(([action]) => action === "campus_monitor_list"),
  ).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: "收起跟踪任务" }));
  await act(async () => vi.advanceTimersByTime(30000));
  expect(
    vi
      .mocked(invoke)
      .mock.calls.filter(([action]) => action === "campus_monitor_list"),
  ).toHaveLength(2);
});
it("会议室补充字段按账号姓名组织，不能把人名当账号", async () => {
  await open();
  fireEvent.change(screen.getByLabelText("跟踪服务"), {
    target: { value: "meeting" },
  });
  fireEvent.change(screen.getByLabelText("发现空位后"), {
    target: { value: "auto_book" },
  });
  await waitFor(() =>
    expect(
      screen
        .getByRole("checkbox", { name: "授权按以上范围预约一次" })
        .hasAttribute("disabled"),
    ).toBe(false),
  );
  fireEvent.click(screen.getByText("更多设置"));
  fireEvent.change(screen.getByLabelText("联系电话"), {
    target: { value: "13800000000" },
  });
  fireEvent.change(screen.getByLabelText("预约事由"), {
    target: { value: "课程讨论" },
  });
  fireEvent.change(screen.getByLabelText("参会人"), {
    target: { value: "demo1:测试同学" },
  });
  fireEvent.click(
    screen.getByRole("checkbox", { name: "授权按以上范围预约一次" }),
  );
  fireEvent.click(screen.getByRole("button", { name: "创建跟踪任务" }));
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith(
      "campus_monitor_save",
      expect.objectContaining({
        target: "meeting",
        grant: true,
        booking_details: {
          phone: "13800000000",
          topic: "课程讨论",
          participants: [{ jaccount: "demo1", name: "测试同学" }],
        },
      }),
    ),
  );
});
it("读取任务错误不伪造空任务或成功状态", async () => {
  vi.mocked(invoke).mockRejectedValue(new Error("监测服务连接中断"));
  render(<CampusFacilityMonitor />);
  fireEvent.click(screen.getByRole("button", { name: "管理跟踪任务" }));
  await screen.findAllByText("监测服务连接中断");
  expect(showToast).not.toHaveBeenCalled();
  expect(
    screen.getByRole("button", { name: "刷新任务" }).hasAttribute("disabled"),
  ).toBe(false);
});

it("图书馆空间只提供空闲提醒，切换目标清除自动预约授权", async () => {
  await open();
  fireEvent.change(screen.getByLabelText("发现空位后"), {
    target: { value: "auto_book" },
  });
  fireEvent.click(
    screen.getByRole("checkbox", { name: "授权按以上范围预约一次" }),
  );
  fireEvent.change(screen.getByLabelText("跟踪服务"), {
    target: { value: "library_space" },
  });
  expect((screen.getByLabelText("发现空位后") as HTMLSelectElement).value).toBe(
    "notify",
  );
  expect(
    screen.queryByRole("option", { name: "按提前授权预约一次" }),
  ).toBeNull();
  expect(
    screen.queryByRole("checkbox", { name: "授权按以上范围预约一次" }),
  ).toBeNull();
  expect(screen.getByText("图书馆空间支持空闲提醒。")).toBeTruthy();
  await waitFor(() =>
    expect(screen.getByLabelText("馆舍").hasAttribute("disabled")).toBe(false),
  );
  fireEvent.change(screen.getByLabelText("馆舍"), { target: { value: "3" } });
  await waitFor(() =>
    expect(
      screen
        .getByRole("button", { name: "创建跟踪任务" })
        .hasAttribute("disabled"),
    ).toBe(false),
  );
  fireEvent.click(screen.getByRole("button", { name: "创建跟踪任务" }));
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith(
      "campus_monitor_save",
      expect.objectContaining({ target: "library_space", mode: "notify" }),
    ),
  );
  const save = vi
    .mocked(invoke)
    .mock.calls.find(([action]) => action === "campus_monitor_save");
  expect(save?.[1]).not.toHaveProperty("grant");
  await waitFor(() =>
    expect(screen.getByLabelText("跟踪服务").hasAttribute("disabled")).toBe(
      false,
    ),
  );
  fireEvent.change(screen.getByLabelText("跟踪服务"), {
    target: { value: "meeting" },
  });
  expect(
    screen.getByRole("option", { name: "按提前授权预约一次" }),
  ).toBeTruthy();
  fireEvent.change(screen.getByLabelText("发现空位后"), {
    target: { value: "auto_book" },
  });
  expect(
    (
      screen.getByRole("checkbox", {
        name: "授权按以上范围预约一次",
      }) as HTMLInputElement
    ).checked,
  ).toBe(false);
});

it("表单使用中文日期选择器和24小时文本，附加设置默认收起", async () => {
  await open();
  expect(screen.getByLabelText("使用日期").getAttribute("type")).toBe("text");
  expect(screen.getByRole("button", { name: "选择使用日期" })).toBeTruthy();
  for (const label of ["时间窗口开始", "时间窗口结束"]) {
    const input = screen.getByLabelText(label);
    expect(input.getAttribute("type")).toBe("text");
    expect(input.getAttribute("pattern")).toBe(
      "(?:[01][0-9]|2[0-3]):[0-5][0-9]",
    );
  }
  const more = screen.getByText("更多设置").closest("details");
  expect(more?.hasAttribute("open")).toBe(false);
  expect(screen.getByText("应用运行时每 60 秒检查。")).toBeTruthy();
});
it("任务位置用已加载馆舍区域名，未知数字ID不当地点展示", async () => {
  const known = {
    ...task,
    id: "c".repeat(32),
    target: "library_seat",
    preferences: { campus: "3", area: "311" },
  };
  const unknown = { ...task, preferences: { room: "987654321" } };
  vi.mocked(invoke).mockImplementation(
    async (action, payload) =>
      locationReply(action, payload) || { tasks: [known, unknown], events: [] },
  );
  await open();
  await screen.findByText(/主馆 · 西区 · 默认账户/);
  expect(screen.getByText(/已指定位置（编辑查看）/)).toBeTruthy();
  expect(screen.queryByText(/987654321/)).toBeNull();
  expect(
    vi
      .mocked(invoke)
      .mock.calls.some(([, payload]) => payload?.action === "rooms"),
  ).toBe(false);
});
it("全局侧栏隐藏时停止任务轮询，重开保留筛选表单", async () => {
  const intervals = new Map<number, () => void>();
  let nextId = 0;
  vi.spyOn(window, "setInterval").mockImplementation(((handler: () => void) => {
    const id = ++nextId;
    intervals.set(id, handler);
    return id;
  }) as typeof window.setInterval);
  vi.spyOn(window, "clearInterval").mockImplementation((id) => {
    if (id) intervals.delete(Number(id));
  });
  const view = render(<CampusFacilityMonitor />);
  fireEvent.click(screen.getByRole("button", { name: "管理跟踪任务" }));
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("campus_monitor_list", {}),
  );
  fireEvent.change(screen.getByLabelText("时间窗口开始"), {
    target: { value: "11:30" },
  });
  expect(intervals.size).toBe(1);
  view.rerender(<CampusFacilityMonitor active={false} />);
  expect(intervals.size).toBe(0);
  const calls = vi
    .mocked(invoke)
    .mock.calls.filter(([name]) => name === "campus_monitor_list").length;
  await act(async () => {});
  expect(
    vi
      .mocked(invoke)
      .mock.calls.filter(([name]) => name === "campus_monitor_list").length,
  ).toBe(calls);
  view.rerender(<CampusFacilityMonitor active />);
  expect(
    (screen.getByLabelText("时间窗口开始") as HTMLInputElement).value,
  ).toBe("11:30");
  expect(intervals.size).toBe(1);
});
