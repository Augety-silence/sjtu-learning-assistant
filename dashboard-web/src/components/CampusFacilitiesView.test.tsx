// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { Profiler } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { requestAIWebsite } from "@/lib/aiWebsiteNavigation";
import { invoke } from "@/lib/api";
import { CampusFacilitiesView } from "./CampusFacilitiesView";

vi.mock("@/lib/api", () => ({ invoke: vi.fn() }));
vi.mock("@/lib/aiWebsiteNavigation", () => ({ requestAIWebsite: vi.fn() }));
const ok = {
  status: "ok",
  items: [],
  source: "官方服务",
  queried_at: "2026-12-19T10:00:00+08:00",
};
beforeEach(() => {
  vi.mocked(invoke).mockReset();
  vi.mocked(requestAIWebsite).mockReset();
  vi.mocked(invoke).mockResolvedValue(ok);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});
it("展示空位树并在应用内选座，携带当前账户", async () => {
  vi.mocked(invoke).mockResolvedValue({
    ...ok,
    remain: 5,
    total: 10,
    libraries: [
      {
        id: 3,
        name: "主馆",
        remain: 5,
        total: 10,
        floors: [
          {
            id: 31,
            name: "三楼",
            areas: [
              { id: 311, name: "西区", remain: 0, total: 5, deptOnly: true },
            ],
          },
        ],
      },
    ],
  });
  render(<CampusFacilitiesView profile="secondary" />);
  await screen.findByText("西区 · 限院系");
  expect(screen.getByText("0 / 5")).toBeTruthy();
  expect(invoke).toHaveBeenCalledWith("campus_facilities_query", {
    action: "seats",
    profile: "secondary",
  });
  fireEvent.click(screen.getByRole("button", { name: "在应用内选座" }));
  expect(requestAIWebsite).toHaveBeenCalledWith("library_seat", "secondary");
});
it("零人在馆仍是人数，不推断闭馆", async () => {
  render(<CampusFacilitiesView />);
  await screen.findByText(/本次查询没有返回记录/);
  vi.mocked(invoke).mockResolvedValue({
    ...ok,
    items: [{ name: "包玉刚馆", count: 0, max: 500 }],
  });
  fireEvent.click(screen.getByRole("tab", { name: "在馆人数" }));
  await screen.findByText("0 人 / 500");
  expect(screen.queryByText("当前在馆人数")).toBeNull();
  const toolbar = screen.getByRole("tablist", {
    name: "校园服务",
  }).parentElement;
  expect(screen.getByRole("button", { name: "刷新" }).parentElement).toBe(
    toolbar,
  );
  expect(document.querySelector(".campus-facilities-controls")).toBeNull();
  expect(screen.queryByText(/闭馆/)).toBeNull();
});
it("馆藏检索输入后查询，全部馆藏读取原始record_id", async () => {
  render(<CampusFacilitiesView />);
  await screen.findByText(/本次查询没有返回记录/);
  fireEvent.click(screen.getByRole("tab", { name: "馆藏检索" }));
  expect(invoke).toHaveBeenCalledTimes(1);
  vi.mocked(invoke).mockResolvedValue({
    ...ok,
    items: [{ record_id: "991234", title: "线性代数", authors: ["测试作者"] }],
    total: 1,
  });
  fireEvent.change(screen.getByRole("textbox", { name: "检索词" }), {
    target: { value: "线性代数" },
  });
  fireEvent.click(screen.getByRole("button", { name: "查询" }));
  await screen.findByText("线性代数");
  expect(invoke).toHaveBeenLastCalledWith("campus_facilities_query", {
    action: "search",
    profile: "default",
    query: "线性代数",
    limit: 20,
    offset: 0,
  });
  vi.mocked(invoke).mockResolvedValue({
    ...ok,
    items: [
      {
        library: "主馆",
        sub_location: "三楼",
        call_number: "O151.2",
        status_label: "可借",
      },
    ],
  });
  fireEvent.click(screen.getByRole("button", { name: "查看全部馆藏" }));
  await screen.findByText("三楼 · O151.2 · 可借");
  expect(invoke).toHaveBeenLastCalledWith("campus_facilities_query", {
    action: "holdings",
    profile: "default",
    record_id: "991234",
  });
});
it("需要登录时只打开同账户官方页面，不能称查询成功", async () => {
  render(<CampusFacilitiesView profile="secondary" />);
  await screen.findByText(/本次查询没有返回记录/);
  vi.mocked(invoke).mockResolvedValue({
    status: "needs_login",
    site: "meeting",
    message: "请登录会议室服务",
    items: [],
  });
  fireEvent.click(screen.getByRole("tab", { name: "会议室" }));
  await screen.findByText("请登录会议室服务");
  fireEvent.click(screen.getByRole("button", { name: "在应用内登录" }));
  expect(requestAIWebsite).toHaveBeenCalledWith("meeting", "secondary");
  expect(screen.queryByText(/该时段可预约/)).toBeNull();
});
it("服务错误可重试，保留真实错误文案", async () => {
  vi.mocked(invoke).mockRejectedValueOnce(new Error("服务响应超时"));
  render(<CampusFacilitiesView />);
  await screen.findByRole("alert");
  expect(screen.getByRole("alert").textContent).toBe("服务响应超时");
  fireEvent.click(screen.getByRole("button", { name: "刷新" }));
  await screen.findByText(/本次查询没有返回记录/);
  expect(screen.queryByRole("alert")).toBeNull();
});
it("会议室检查发送date及严格时间参数，不提交预约", async () => {
  render(<CampusFacilitiesView />);
  await screen.findByText(/本次查询没有返回记录/);
  vi.mocked(invoke).mockResolvedValue({
    ...ok,
    items: [{ id: "room1", number: "A101", name: "讨论室", capacity: 8 }],
    total: 1,
  });
  fireEvent.click(screen.getByRole("tab", { name: "会议室" }));
  await screen.findByText("讨论室");
  fireEvent.click(screen.getByRole("button", { name: "选择时段" }));
  fireEvent.change(screen.getByLabelText("查询日期"), {
    target: { value: "2026-12-20" },
  });
  fireEvent.change(screen.getByLabelText("开始时间"), {
    target: { value: "14:00" },
  });
  fireEvent.change(screen.getByLabelText("结束时间"), {
    target: { value: "15:00" },
  });
  vi.mocked(invoke).mockResolvedValue({
    ...ok,
    available: true,
    message: "时段校验通过",
  });
  fireEvent.click(screen.getByRole("button", { name: "检查时段" }));
  await screen.findByText("该时段可预约：时段校验通过");
  expect(invoke).toHaveBeenLastCalledWith("campus_facilities_query", {
    action: "check",
    profile: "default",
    room: "room1",
    date: "2026-12-20",
    start_time: "14:00",
    end_time: "15:00",
  });
  expect(
    vi
      .mocked(invoke)
      .mock.calls.every((call) => call[0] === "campus_facilities_query"),
  ).toBe(true);
});
it("结束早于开始时阻止服务请求", async () => {
  render(<CampusFacilitiesView />);
  await screen.findByText(/本次查询没有返回记录/);
  fireEvent.click(screen.getByRole("tab", { name: "会议室" }));
  await waitFor(() => expect(invoke).toHaveBeenCalledTimes(2));
  fireEvent.change(screen.getByRole("textbox", { name: "会议室" }), {
    target: { value: "A101" },
  });
  fireEvent.change(screen.getByLabelText("开始时间"), {
    target: { value: "15:00" },
  });
  fireEvent.change(screen.getByLabelText("结束时间"), {
    target: { value: "14:00" },
  });
  fireEvent.click(screen.getByRole("button", { name: "检查时段" }));
  await screen.findByText("结束时间须晚于开始时间。");
  expect(invoke).toHaveBeenCalledTimes(2);
});
it("跨标签的迟到空位响应不能覆盖人数查询", async () => {
  let finish: (value: unknown) => void = () => {};
  vi.mocked(invoke).mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  render(<CampusFacilitiesView />);
  vi.mocked(invoke).mockResolvedValue({
    ...ok,
    items: [{ name: "当前人数馆", count: 2 }],
  });
  fireEvent.click(screen.getByRole("tab", { name: "在馆人数" }));
  await screen.findByText("当前人数馆");
  await act(async () => finish({ ...ok, libraries: [{ name: "过时空位馆" }] }));
  expect(screen.getByText("当前人数馆")).toBeTruthy();
  expect(screen.queryByText("过时空位馆")).toBeNull();
});
it("切换账户丢弃旧账户迟到结果", async () => {
  let finish: (value: unknown) => void = () => {};
  vi.mocked(invoke).mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  const view = render(<CampusFacilitiesView profile="default" />);
  vi.mocked(invoke).mockResolvedValue({ ...ok, total: 10, remain: 2 });
  view.rerender(<CampusFacilitiesView profile="secondary" />);
  await screen.findByText("当前空位 2 / 总座位 10");
  await act(async () => finish({ ...ok, total: 99, remain: 99 }));
  expect(screen.queryByText("当前空位 99 / 总座位 99")).toBeNull();
  expect(invoke).toHaveBeenLastCalledWith("campus_facilities_query", {
    action: "seats",
    profile: "secondary",
  });
});
it("空位仅在当前标签每120秒刷新，卸载后停止", async () => {
  vi.useFakeTimers();
  const view = render(<CampusFacilitiesView />);
  await act(async () => {});
  expect(invoke).toHaveBeenCalledTimes(1);
  await act(async () => vi.advanceTimersByTime(120000));
  expect(invoke).toHaveBeenCalledTimes(2);
  fireEvent.click(screen.getByRole("tab", { name: "在馆人数" }));
  await act(async () => {});
  expect(invoke).toHaveBeenCalledTimes(3);
  await act(async () => vi.advanceTimersByTime(240000));
  expect(invoke).toHaveBeenCalledTimes(3);
  view.unmount();
  await act(async () => vi.advanceTimersByTime(240000));
  expect(invoke).toHaveBeenCalledTimes(3);
});
it("图书馆空间先显示馆舍菜单，不默认选首馆", async () => {
  render(<CampusFacilitiesView />);
  await screen.findByText(/本次查询没有返回记录/);
  vi.mocked(invoke).mockResolvedValue({
    ...ok,
    campuses: [
      { id: "3", name: "主馆" },
      { id: "1", name: "包玉刚馆" },
    ],
  });
  fireEvent.click(screen.getByRole("tab", { name: "图书馆空间" }));
  await screen.findByText("请选择馆舍后查询对应空间。");
  expect(
    screen.getByRole("combobox", { name: "馆舍" }).getAttribute("value"),
  ).toBeNull();
  expect(vi.mocked(invoke).mock.lastCall?.[1]).not.toHaveProperty("campus");
  fireEvent.change(screen.getByRole("combobox", { name: "馆舍" }), {
    target: { value: "1" },
  });
  fireEvent.click(screen.getByRole("button", { name: "查询" }));
  await waitFor(() => expect(invoke).toHaveBeenCalledTimes(3));
  expect(vi.mocked(invoke).mock.lastCall?.[1]).toHaveProperty("campus", "1");
});

it("编辑时段后丢弃旧时段的迟到校验结果", async () => {
  render(<CampusFacilitiesView />);
  await screen.findByText(/本次查询没有返回记录/);
  vi.mocked(invoke).mockResolvedValue({
    ...ok,
    items: [{ id: "room1", name: "讨论室" }],
  });
  fireEvent.click(screen.getByRole("tab", { name: "会议室" }));
  await screen.findByText("讨论室");
  fireEvent.click(screen.getByRole("button", { name: "选择时段" }));
  let finish: (value: unknown) => void = () => {};
  vi.mocked(invoke).mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  fireEvent.click(screen.getByRole("button", { name: "检查时段" }));
  fireEvent.change(screen.getByLabelText("结束时间"), {
    target: { value: "11:00" },
  });
  await act(async () =>
    finish({ ...ok, available: true, message: "旧时间校验成功" }),
  );
  expect(screen.queryByText(/旧时间校验成功/)).toBeNull();
  expect(
    screen.getByRole("button", { name: "检查时段" }).hasAttribute("disabled"),
  ).toBe(false);
});

it("查询时间仅显示一处并使用上海时区，保留原始API值", async () => {
  const response = { ...ok, queried_at: "2026-12-19T06:12:47+00:00" };
  vi.mocked(invoke).mockResolvedValue(response);
  render(<CampusFacilitiesView />);
  await screen.findByText("查询于 2026-12-19 14:12:47");
  expect(screen.getAllByText(/查询于/)).toHaveLength(1);
  expect(screen.queryByText(/T06:12:47/)).toBeNull();
  expect(response.queried_at).toBe("2026-12-19T06:12:47+00:00");
  vi.mocked(invoke).mockResolvedValue({ ...ok, queried_at: "invalid-time" });
  fireEvent.click(screen.getByRole("button", { name: "刷新" }));
  await screen.findByText("查询于 时间待确认");
});

it("馆藏与会议室分别保留检索词，切换不继承另一个业务的条件", async () => {
  render(<CampusFacilitiesView />);
  await screen.findByText(/本次查询没有返回记录/);
  fireEvent.click(screen.getByRole("tab", { name: "馆藏检索" }));
  fireEvent.change(screen.getByRole("textbox", { name: "检索词" }), {
    target: { value: "数据库" },
  });
  fireEvent.click(screen.getByRole("button", { name: "查询" }));
  await waitFor(() => expect(invoke).toHaveBeenCalledTimes(2));
  fireEvent.click(screen.getByRole("tab", { name: "会议室" }));
  expect(
    screen.getByRole<HTMLInputElement>("textbox", { name: "会议室名称" }).value,
  ).toBe("");
  await waitFor(() => expect(invoke).toHaveBeenCalledTimes(3));
  fireEvent.change(screen.getByRole("textbox", { name: "会议室名称" }), {
    target: { value: "C-301" },
  });
  fireEvent.click(screen.getByRole("button", { name: "查询" }));
  await waitFor(() => expect(invoke).toHaveBeenCalledTimes(4));
  fireEvent.click(screen.getByRole("tab", { name: "馆藏检索" }));
  expect(
    screen.getByRole<HTMLInputElement>("textbox", { name: "检索词" }).value,
  ).toBe("数据库");
  expect(invoke).toHaveBeenCalledTimes(4);
  fireEvent.click(screen.getByRole("tab", { name: "会议室" }));
  expect(
    screen.getByRole<HTMLInputElement>("textbox", { name: "会议室名称" }).value,
  ).toBe("C-301");
  await waitFor(() => expect(invoke).toHaveBeenCalledTimes(5));
  expect(vi.mocked(invoke).mock.lastCall?.[1]).not.toHaveProperty(
    "name",
    "数据库",
  );
});

it("每次提交渲染都不能把旧馆藏结果显示成会议室卡片", async () => {
  let wrongCards = 0;
  render(
    <Profiler
      id="facilities"
      onRender={() => {
        if (
          document
            .querySelector(".campus-facilities-grid")
            ?.textContent?.includes("数据库原理") &&
          screen.queryByRole("button", { name: "选择时段" })
        )
          wrongCards++;
      }}
    >
      <CampusFacilitiesView />
    </Profiler>,
  );
  await screen.findByText(/本次查询没有返回记录/);
  fireEvent.click(screen.getByRole("tab", { name: "馆藏检索" }));
  vi.mocked(invoke).mockResolvedValue({
    ...ok,
    items: [{ title: "数据库原理", record_id: "book-1" }],
  });
  fireEvent.change(screen.getByRole("textbox", { name: "检索词" }), {
    target: { value: "数据库" },
  });
  fireEvent.click(screen.getByRole("button", { name: "查询" }));
  await screen.findByText("数据库原理");
  vi.mocked(invoke).mockResolvedValue({
    ...ok,
    items: [{ id: "room-1", name: "C-301" }],
  });
  fireEvent.click(screen.getByRole("tab", { name: "会议室" }));
  await screen.findByText("C-301");
  expect(wrongCards).toBe(0);
});

it("图书馆空间查询期间保留馆舍菜单和当前选择", async () => {
  render(<CampusFacilitiesView />);
  await screen.findByText(/本次查询没有返回记录/);
  vi.mocked(invoke).mockResolvedValue({
    ...ok,
    campuses: [{ id: "1", name: "包玉刚馆" }],
  });
  fireEvent.click(screen.getByRole("tab", { name: "图书馆空间" }));
  await screen.findByRole("option", { name: "包玉刚馆" });
  fireEvent.change(screen.getByRole("combobox", { name: "馆舍" }), {
    target: { value: "1" },
  });
  let finish: (value: unknown) => void = () => {};
  vi.mocked(invoke).mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  fireEvent.click(screen.getByRole("button", { name: "查询" }));
  expect(
    screen.getByRole<HTMLSelectElement>("combobox", { name: "馆舍" }).value,
  ).toBe("1");
  expect(screen.getByRole("option", { name: "包玉刚馆" })).toBeTruthy();
  await act(async () =>
    finish({ ...ok, items: [{ id: "space-1", name: "研讨空间" }] }),
  );
  expect(
    screen.getByRole<HTMLSelectElement>("combobox", { name: "馆舍" }).value,
  ).toBe("1");
});

it("选择会议室时段显示房间名称并滚到检查表单，请求仍使用原始ID", async () => {
  const scroll = vi.fn();
  const original = HTMLElement.prototype.scrollIntoView;
  HTMLElement.prototype.scrollIntoView = scroll;
  try {
    render(<CampusFacilitiesView />);
    await screen.findByText(/本次查询没有返回记录/);
    vi.mocked(invoke).mockResolvedValue({
      ...ok,
      items: [{ id: "3494", name: "学生中心 C-301", number: "C-301" }],
    });
    fireEvent.click(screen.getByRole("tab", { name: "会议室" }));
    await screen.findByText("学生中心 C-301");
    fireEvent.click(screen.getByRole("button", { name: "选择时段" }));
    expect(
      screen.getByRole<HTMLInputElement>("textbox", { name: "会议室" }).value,
    ).toBe("学生中心 C-301");
    expect(scroll).toHaveBeenCalled();
    vi.mocked(invoke).mockResolvedValue({ ...ok, available: true });
    fireEvent.click(screen.getByRole("button", { name: "检查时段" }));
    await waitFor(() =>
      expect(vi.mocked(invoke).mock.lastCall?.[1]).toHaveProperty(
        "room",
        "3494",
      ),
    );
  } finally {
    HTMLElement.prototype.scrollIntoView = original;
  }
});
