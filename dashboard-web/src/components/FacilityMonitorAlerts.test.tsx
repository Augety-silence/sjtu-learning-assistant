// @vitest-environment jsdom
import { act, cleanup, render, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { invoke } from "@/lib/api";
import { requestFacilities } from "@/lib/facilityMonitorNavigation";
import { FacilityMonitorAlerts } from "./FacilityMonitorAlerts";

const { showToast } = vi.hoisted(() => ({ showToast: vi.fn() }));
vi.mock("@/components/Toast", () => ({ useToast: () => ({ showToast }) }));
vi.mock("@/lib/api", () => ({ invoke: vi.fn() }));
vi.mock("@/lib/facilityMonitorNavigation", () => ({
  requestFacilities: vi.fn(),
}));
const event = {
  id: "a".repeat(32),
  kind: "available",
  message: "主馆明天09:00有可用座位",
};
beforeEach(() => {
  vi.mocked(invoke).mockReset();
  showToast.mockReset();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

it("应用任意页面消费空位提醒，点击回到跟踪任务，并确认事件已读", async () => {
  vi.mocked(invoke).mockImplementation(async (operation) =>
    operation === "campus_monitor_list" ? { events: [event] } : {},
  );
  render(<FacilityMonitorAlerts />);
  await waitFor(() => expect(showToast).toHaveBeenCalledTimes(1));
  expect(showToast).toHaveBeenCalledWith(
    expect.objectContaining({
      id: `campus-monitor-${event.id}`,
      kind: "success",
      message: event.message,
    }),
  );
  showToast.mock.calls[0][0].action.onClick();
  expect(requestFacilities).toHaveBeenCalled();
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("campus_monitor_ack", {
      event_ids: [event.id],
    }),
  );
});

it("已读回执失败时重试ack，轮询不会重复展示同一提醒", async () => {
  vi.useFakeTimers();
  vi.mocked(invoke).mockImplementation(async (operation) => {
    if (operation === "campus_monitor_list") return { events: [event] };
    throw new Error("暂时断开");
  });
  render(<FacilityMonitorAlerts />);
  await act(async () => {
    await Promise.resolve();
  });
  await act(async () => {
    await vi.advanceTimersByTimeAsync(10000);
  });
  expect(showToast).toHaveBeenCalledTimes(1);
  expect(
    vi.mocked(invoke).mock.calls.filter(([op]) => op === "campus_monitor_ack")
      .length,
  ).toBeGreaterThan(1);
});

it("卸载期间迟到事件不展示或标为已读", async () => {
  let resolve!: (value: unknown) => void;
  vi.mocked(invoke).mockReturnValue(
    new Promise((done) => {
      resolve = done;
    }),
  );
  const view = render(<FacilityMonitorAlerts />);
  view.unmount();
  await act(async () => {
    resolve({ events: [event] });
  });
  expect(showToast).not.toHaveBeenCalled();
  expect(vi.mocked(invoke).mock.calls.map(([op]) => op)).toEqual([
    "campus_monitor_list",
  ]);
});
