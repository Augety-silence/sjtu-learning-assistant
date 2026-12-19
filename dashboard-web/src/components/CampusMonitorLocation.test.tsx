// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { requestAIWebsite } from "@/lib/aiWebsiteNavigation";
import { invoke } from "@/lib/api";
import { CampusMonitorLocation } from "./CampusMonitorLocation";

vi.mock("@/lib/api", () => ({ invoke: vi.fn() }));
vi.mock("@/lib/aiWebsiteNavigation", () => ({ requestAIWebsite: vi.fn() }));
const ready = vi.fn(),
  change = vi.fn(),
  summary = vi.fn();
const seats = {
  status: "ok",
  libraries: [
    {
      id: "3",
      name: "主馆",
      floors: [{ name: "三楼", areas: [{ id: "311", name: "西区" }] }],
    },
    {
      id: "1",
      name: "包玉刚馆",
      floors: [{ name: "二楼", areas: [{ id: "111", name: "阅览区" }] }],
    },
  ],
};
function Harness({
  target = "library_seat",
  date = "2026-12-20",
  initial = { campus: "", area: "", room: "" },
}: {
  target?: "library_seat" | "library_space" | "meeting";
  date?: string;
  initial?: { campus: string; area: string; room: string };
}) {
  const [selection, setSelection] = useState(initial);
  return (
    <CampusMonitorLocation
      target={target}
      date={date}
      profile="secondary"
      disabled={false}
      {...selection}
      onChange={(next) => {
        change(next);
        setSelection(next);
      }}
      onReady={ready}
      onSummary={summary}
    />
  );
}
beforeEach(() => {
  vi.mocked(invoke).mockReset();
  vi.mocked(requestAIWebsite).mockReset();
  ready.mockReset();
  change.mockReset();
  summary.mockReset();
  vi.mocked(invoke).mockResolvedValue(seats);
});
afterEach(cleanup);
it("官方馆舍和区域联动，换馆后清除下级且使用真实ID", async () => {
  render(<Harness />);
  await screen.findByRole("option", { name: "主馆" });
  await waitFor(() => expect(ready).toHaveBeenLastCalledWith(true));
  expect(summary).toHaveBeenLastCalledWith("全部馆舍 · 全部区域");
  fireEvent.change(screen.getByLabelText("馆舍"), { target: { value: "3" } });
  fireEvent.change(screen.getByLabelText("区域"), { target: { value: "311" } });
  expect(change).toHaveBeenLastCalledWith({
    campus: "3",
    area: "311",
    room: "",
  });
  fireEvent.change(screen.getByLabelText("馆舍"), { target: { value: "1" } });
  expect(change).toHaveBeenLastCalledWith({ campus: "1", area: "", room: "" });
  expect(screen.queryByRole("option", { name: /西区/ })).toBeNull();
  expect(screen.getByRole("option", { name: /阅览区/ })).toBeTruthy();
});
it("失败保留历史偏好显示且不退回全部馆舍", async () => {
  vi.mocked(invoke).mockRejectedValue(new Error("官方位置读取失败"));
  render(<Harness initial={{ campus: "旧主馆", area: "旧西区", room: "" }} />);
  await screen.findByText("官方位置读取失败");
  expect(
    screen.getByRole("option", { name: "历史位置：旧主馆（待核验）" }),
  ).toBeTruthy();
  expect((screen.getByLabelText("馆舍") as HTMLSelectElement).value).toBe(
    "旧主馆",
  );
  expect(ready).not.toHaveBeenCalledWith(true);
  expect(change).not.toHaveBeenCalled();
});
it("空间先选官方馆舍再读取房间，切馆清除旧房间", async () => {
  vi.mocked(invoke).mockImplementation(async (_action, args) => ({
    status: "ok",
    campuses: [
      { id: "3", name: "主馆" },
      { id: "1", name: "包玉刚馆" },
    ],
    items:
      args?.campus === "3"
        ? [{ id: "301", name: "三楼研讨间" }]
        : args?.campus === "1"
          ? [{ id: "101", name: "一楼讨论间" }]
          : [],
  }));
  render(<Harness target="library_space" />);
  await screen.findByRole("option", { name: "主馆" });
  expect(ready).not.toHaveBeenCalledWith(true);
  fireEvent.change(screen.getByLabelText("馆舍"), { target: { value: "3" } });
  await screen.findByRole("option", { name: "三楼研讨间" });
  expect(invoke).toHaveBeenLastCalledWith("campus_facilities_query", {
    action: "spaces",
    profile: "secondary",
    date: "2026-12-20",
    campus: "3",
  });
  fireEvent.change(screen.getByLabelText("房间"), { target: { value: "301" } });
  expect(change).toHaveBeenLastCalledWith({
    campus: "3",
    area: "",
    room: "301",
  });
  fireEvent.change(screen.getByLabelText("馆舍"), { target: { value: "1" } });
  await screen.findByRole("option", { name: "一楼讨论间" });
  expect(change).toHaveBeenLastCalledWith({ campus: "1", area: "", room: "" });
  expect(screen.queryByRole("option", { name: "三楼研讨间" })).toBeNull();
});
it("会议室读全分页后才启用全部范围，不虚构校区", async () => {
  vi.mocked(invoke).mockImplementation(async (_action, args) => ({
    status: "ok",
    items:
      args?.page === 1
        ? [{ id: "m1", name: "会议室一" }]
        : [{ id: "m2", name: "会议室二" }],
    total: 2,
    has_more: args?.page === 1,
  }));
  render(<Harness target="meeting" />);
  await screen.findByRole("option", { name: "会议室二" });
  expect(screen.getByRole("option", { name: "会议室一" })).toBeTruthy();
  expect(invoke).toHaveBeenLastCalledWith("campus_facilities_query", {
    action: "rooms",
    profile: "secondary",
    date: "2026-12-20",
    page: 2,
    limit: 50,
  });
  await waitFor(() => expect(ready).toHaveBeenLastCalledWith(true));
  expect(screen.queryByLabelText("馆舍")).toBeNull();
  expect(summary).toHaveBeenLastCalledWith("全部会议室");
});
it("后续分页失败时不把部分会议室当成完整范围", async () => {
  vi.mocked(invoke).mockImplementation(async (_action, args) => {
    if (args?.page === 2) throw new Error("会议室分页中断");
    return {
      status: "ok",
      items: [{ id: "m1", name: "会议室一" }],
      total: 2,
      has_more: true,
    };
  });
  render(<Harness target="meeting" />);
  await screen.findByText("会议室分页中断");
  expect(ready).not.toHaveBeenCalledWith(true);
  expect(screen.getByLabelText("会议室").hasAttribute("disabled")).toBe(true);
});
it("缺登录时维持不可用并打开相同账户的官方页面", async () => {
  vi.mocked(invoke).mockResolvedValue({
    status: "needs_login",
    site: "meeting",
    message: "请登录会议室服务",
  });
  render(<Harness target="meeting" />);
  await screen.findByText("请登录会议室服务");
  expect(ready).not.toHaveBeenCalledWith(true);
  fireEvent.click(screen.getByRole("button", { name: "在应用内登录" }));
  expect(requestAIWebsite).toHaveBeenCalledWith("meeting", "secondary");
});
it("日期变更后丢弃旧请求结果", async () => {
  let finish: (value: unknown) => void = () => {};
  vi.mocked(invoke).mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  const view = render(<Harness target="meeting" date="2026-12-20" />);
  vi.mocked(invoke).mockResolvedValue({
    status: "ok",
    items: [{ id: "new", name: "新日期会议室" }],
    total: 1,
    has_more: false,
  });
  view.rerender(<Harness target="meeting" date="2026-12-21" />);
  await screen.findByRole("option", { name: "新日期会议室" });
  await act(async () =>
    finish({
      status: "ok",
      items: [{ id: "old", name: "旧日期会议室" }],
      total: 1,
    }),
  );
  expect(screen.queryByRole("option", { name: "旧日期会议室" })).toBeNull();
});
it("空清单不成为全部位置授权，历史准确名称可转成官方ID", async () => {
  vi.mocked(invoke).mockResolvedValue({ status: "ok", items: [], total: 0 });
  const view = render(<Harness target="meeting" />);
  await screen.findByText("暂未返回可选位置，请重试。");
  expect(ready).not.toHaveBeenCalledWith(true);
  view.unmount();
  vi.mocked(invoke).mockResolvedValue(seats);
  render(<Harness initial={{ campus: "主馆", area: "", room: "" }} />);
  await waitFor(() =>
    expect(change).toHaveBeenCalledWith({ campus: "3", area: "", room: "" }),
  );
});
it("同名历史房间不任取首项，选择准确ID后才核验范围", async () => {
  vi.mocked(invoke).mockResolvedValue({
    status: "ok",
    items: [
      { id: "m1", name: "讨论室" },
      { id: "m2", name: "讨论室" },
    ],
    total: 2,
    has_more: false,
  });
  render(
    <Harness
      target="meeting"
      initial={{ campus: "", area: "", room: "讨论室" }}
    />,
  );
  await screen.findByRole("option", { name: "历史位置：讨论室（待核验）" });
  expect(ready).not.toHaveBeenCalledWith(true);
  expect(change).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText("会议室"), {
    target: { value: "m2" },
  });
  expect(change).toHaveBeenLastCalledWith({ campus: "", area: "", room: "m2" });
  await waitFor(() => expect(ready).toHaveBeenLastCalledWith(true));
});
it("历史区域名只在所选馆内唯一匹配，摘要保留人类名称", async () => {
  const duplicateAreas = {
    ...seats,
    libraries: [
      ...seats.libraries.slice(0, 1),
      {
        id: "1",
        name: "包玉刚馆",
        floors: [{ name: "二楼", areas: [{ id: "111", name: "西区" }] }],
      },
    ],
  };
  vi.mocked(invoke).mockResolvedValue(duplicateAreas);
  render(<Harness initial={{ campus: "3", area: "西区", room: "" }} />);
  await waitFor(() =>
    expect(change).toHaveBeenCalledWith({ campus: "3", area: "311", room: "" }),
  );
  expect(summary).toHaveBeenLastCalledWith("主馆 · 西区");
});
