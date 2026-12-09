// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { invoke } from "@/lib/api";
import { createProductData } from "@/ui/product/fixtures";
import { createGalleryCalendarPreview } from "@/ui/product/galleryCalendarPreview";
import type { NativeEvent } from "@/v2/nativeCalendar";
import { V2Schedule } from "@/v2/Schedule";

vi.mock("@/lib/api", () => ({ invoke: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.clearAllMocks();
  localStorage.clear();
  sessionStorage.clear();
});

function setupReader() {
  const reader = createGalleryCalendarPreview(createProductData());
  const read = <T,>(action: string, payload: Record<string, unknown> = {}) =>
    reader(action, payload) as T;
  const now = new Date(),
    start = new Date(
      now.getFullYear(),
      now.getMonth(),
      now.getDate(),
      14,
    ).toISOString(),
    end = new Date(
      now.getFullYear(),
      now.getMonth(),
      now.getDate(),
      15,
    ).toISOString();
  const payload = {
    request_id: "gallery-request-create",
    calendar_id: "preview-calendar",
    title: "阅读本机课件并整理问题",
    start_at: start,
    end_at: end,
    timezone: "Asia/Shanghai",
    location: "图书馆二楼",
    notes: "先阅读讲义，再整理三条问题",
    all_day: false,
    alarms: [],
    span: "this",
  };
  return { reader, read, payload };
}

describe("隔离日程仿真模型", () => {
  it("同一创建请求重试返回同一日程，同请求不同内容不再写入", () => {
    const { read, payload } = setupReader();
    const first = read<NativeEvent>("native_calendar_save", payload);
    const repeated = read<NativeEvent>("native_calendar_save", payload);
    expect(repeated.id).toBe(first.id);
    expect(
      read<{ items: NativeEvent[] }>("native_calendar_events").items.filter(
        (e) => e.title === payload.title,
      ),
    ).toHaveLength(1);
    expect(() =>
      read("native_calendar_save", { ...payload, title: "重复请求篡改标题" }),
    ).toThrow(/请求/);
    expect(
      read<{ items: NativeEvent[] }>("native_calendar_events").items.find(
        (e) => e.id === first.id,
      )?.title,
    ).toBe(payload.title);
  });
  it("编辑和删除核对最新revision，已删除日程不能被晚到编辑重建", () => {
    const { read, payload } = setupReader();
    const first = read<NativeEvent>("native_calendar_save", payload);
    const edited = read<NativeEvent>("native_calendar_save", {
      ...payload,
      request_id: "gallery-edit-1",
      id: first.id,
      revision: first.revision,
      title: "阅读课件并整理五条问题",
    });
    expect(edited.revision).not.toBe(first.revision);
    expect(() =>
      read("native_calendar_save", {
        ...payload,
        request_id: "gallery-edit-stale",
        id: first.id,
        revision: first.revision,
      }),
    ).toThrow(/修改/);
    expect(() =>
      read("native_calendar_delete", {
        request_id: "gallery-delete-stale",
        id: first.id,
        revision: first.revision,
      }),
    ).toThrow(/修改/);
    const remove = {
      request_id: "gallery-delete-current",
      id: first.id,
      revision: edited.revision,
      span: "this",
    };
    expect(
      read<{ deleted: boolean }>("native_calendar_delete", remove).deleted,
    ).toBe(true);
    expect(
      read<{ deleted: boolean }>("native_calendar_delete", remove).deleted,
    ).toBe(true);
    expect(() =>
      read("native_calendar_save", {
        ...payload,
        request_id: "late-after-delete",
        id: first.id,
        revision: edited.revision,
      }),
    ).toThrow(/删除|不存在/);
    expect(
      read<{ items: NativeEvent[] }>("native_calendar_events").items.some(
        (e) => e.id === first.id,
      ),
    ).toBe(false);
  });
  it("空标题、倒序时间、无时区时间和断开后写入都有清楚错误，种子不变", () => {
    const { read, payload } = setupReader();
    for (const change of [
      { title: " " },
      { end_at: payload.start_at },
      { start_at: "2026-12-09T14:00:00" },
    ])
      expect(() =>
        read("native_calendar_save", { ...payload, ...change }),
      ).toThrow();
    expect(
      read<{ items: NativeEvent[] }>("native_calendar_events").items,
    ).toHaveLength(1);
    read("native_calendar_disconnect");
    expect(() => read("native_calendar_save", payload)).toThrow(/启用|连接/);
    read("native_calendar_connect");
    expect(read<NativeEvent>("native_calendar_save", payload).title).toBe(
      payload.title,
    );
  });
  it("按实际时间筛选而非字符串比较，读回对象不能改写隔离存储", () => {
    const { read, payload } = setupReader();
    const event = read<NativeEvent>("native_calendar_save", {
      ...payload,
      start_at: "2026-12-09T22:00:00+08:00",
      end_at: "2026-12-09T23:00:00+08:00",
    });
    const result = read<{ items: NativeEvent[] }>("native_calendar_events", {
      start_at: "2026-12-09T14:30:00Z",
      end_at: "2026-12-09T14:45:00Z",
    });
    expect(result.items.some((e) => e.id === event.id)).toBe(true);
    event.title = "外部改写";
    event.alarms.push(0);
    const next = read<{ items: NativeEvent[] }>(
      "native_calendar_events",
    ).items.find((e) => e.id === event.id)!;
    expect(next.title).toBe(payload.title);
    expect(next.alarms).toEqual([]);
  });
});

function view() {
  const { reader } = setupReader();
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  vi.mocked(invoke).mockImplementation(
    async (action, payload = {}) => reader(action, payload) as never,
  );
  return render(
    <V2Schedule
      events={[]}
      month={new Date()}
      onMonthChange={vi.fn()}
      onImport={vi.fn()}
      importing={false}
      status="隔离日程仿真"
      onRetry={vi.fn()}
    />,
  );
}
describe("生产日程组件完整创建与编辑", () => {
  it("真实表单保存后显示详情、地点和备注，关闭后日历出现，编辑后回读新结果", async () => {
    view();
    await screen.findAllByText("整理文本分类实验报告");
    fireEvent.click(screen.getByRole("button", { name: "添加日程" }));
    expect(screen.getByRole("dialog", { name: "创建日程" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("标题"), {
      target: { value: "本机课件阅读计划" },
    });
    fireEvent.change(screen.getByLabelText("地点"), {
      target: { value: "图书馆二楼" },
    });
    fireEvent.change(screen.getByLabelText("备注"), {
      target: { value: "先读讲义，再写问题清单" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    const detail = await screen.findByRole("dialog", { name: "日程详情" });
    expect(within(detail).getByText("本机课件阅读计划")).toBeTruthy();
    expect(within(detail).getByText("图书馆二楼")).toBeTruthy();
    expect(within(detail).getByText("先读讲义，再写问题清单")).toBeTruthy();
    expect(localStorage.getItem("sjtu-v2-personal-events")).toBeNull();
    fireEvent.click(within(detail).getByRole("button", { name: "关闭" }));
    const entries = await screen.findAllByText("本机课件阅读计划");
    fireEvent.click(entries[0]);
    fireEvent.click(screen.getByRole("button", { name: "编辑" }));
    fireEvent.change(screen.getByLabelText("标题"), {
      target: { value: "本机课件阅读计划 · 已调整" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() =>
      expect(
        screen.getByRole("dialog", { name: "日程详情" }).textContent,
      ).toContain("本机课件阅读计划 · 已调整"),
    );
    expect(
      vi
        .mocked(invoke)
        .mock.calls.filter((c) => c[0] === "native_calendar_save"),
    ).toHaveLength(2);
  });
  it("关闭创建窗口不保存，重开保留草稿，非法时间给可恢复反馈", async () => {
    view();
    await screen.findAllByText("整理文本分类实验报告");
    fireEvent.click(screen.getByRole("button", { name: "添加日程" }));
    fireEvent.change(screen.getByLabelText("标题"), {
      target: { value: "暂存阅读计划" },
    });
    fireEvent.click(screen.getByRole("button", { name: "关闭" }));
    expect(
      vi.mocked(invoke).mock.calls.some((c) => c[0] === "native_calendar_save"),
    ).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "添加日程" }));
    expect((screen.getByLabelText("标题") as HTMLInputElement).value).toBe(
      "暂存阅读计划",
    );
    fireEvent.change(screen.getByLabelText("结束"), {
      target: { value: "08:00" },
    });
    fireEvent.submit(
      screen.getByRole("button", { name: "保存" }).closest("form")!,
    );
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect((screen.getByLabelText("标题") as HTMLInputElement).value).toBe(
      "暂存阅读计划",
    );
    expect(
      vi.mocked(invoke).mock.calls.some((c) => c[0] === "native_calendar_save"),
    ).toBe(false);
  });

  it("删除确认可取消并返回详情，确认后日历条目移除且不使用系统确认弹窗", async () => {
    view();
    const confirm = vi.spyOn(window, "confirm").mockImplementation(() => {
      throw new Error("不应打开系统确认弹窗");
    });
    const entries = await screen.findAllByText("整理文本分类实验报告");
    fireEvent.click(entries[0]);
    fireEvent.click(screen.getByRole("button", { name: "删除" }));
    const deleteDialog = screen.getByRole("dialog", { name: "确认删除日程" });
    expect(screen.queryByRole("dialog", { name: "日程详情" })).toBeNull();
    fireEvent.click(
      within(deleteDialog).getByRole("button", { name: "取消删除" }),
    );
    expect(
      await screen.findByRole("dialog", { name: "日程详情" }),
    ).toBeTruthy();
    expect(
      vi
        .mocked(invoke)
        .mock.calls.filter((call) => call[0] === "native_calendar_delete"),
    ).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "删除" }));
    fireEvent.click(
      within(screen.getByRole("dialog", { name: "确认删除日程" })).getByRole(
        "button",
        { name: "确认删除日程" },
      ),
    );
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "确认删除日程" })).toBeNull(),
    );
    expect(screen.queryByText("整理文本分类实验报告")).toBeNull();
    expect(
      vi
        .mocked(invoke)
        .mock.calls.filter((call) => call[0] === "native_calendar_delete"),
    ).toHaveLength(1);
    expect(confirm).not.toHaveBeenCalled();
  });
  it("删除失败在确认窗口显示反馈，重试成功后窗口和日程一起移除", async () => {
    view();
    const entries = await screen.findAllByText("整理文本分类实验报告");
    fireEvent.click(entries[0]);
    fireEvent.click(screen.getByRole("button", { name: "删除" }));
    vi.mocked(invoke).mockRejectedValueOnce(
      new Error("演示读取失败，请重试删除"),
    );
    const dialog = screen.getByRole("dialog", { name: "确认删除日程" });
    fireEvent.click(
      within(dialog).getByRole("button", { name: "确认删除日程" }),
    );
    await waitFor(() =>
      expect(within(dialog).getByRole("alert").textContent).toContain(
        "演示读取失败",
      ),
    );
    fireEvent.click(
      within(dialog).getByRole("button", { name: "确认删除日程" }),
    );
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "确认删除日程" })).toBeNull(),
    );
    expect(screen.queryByText("整理文本分类实验报告")).toBeNull();
  });
});
