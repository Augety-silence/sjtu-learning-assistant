// @vitest-environment jsdom
import { act, cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { getCourseMarkdownStatus } from "@/lib/api";
import type { CourseMarkdownStatus } from "@/lib/types";
import { useKnowledgeCatalogRefresh } from "./useKnowledgeCatalogRefresh";

vi.mock("@/lib/api", () => ({ getCourseMarkdownStatus: vi.fn() }));
const idle: CourseMarkdownStatus = {
  status: "completed",
  enabled: true,
  completed: 1,
  total: 1,
  pending: 0,
  text_ready: 1,
  failed: 0,
  issues: [],
  output_root: "/archive",
  daily_limit: 0,
  calls_today: 0,
};
function Harness({
  syncing = false,
  refresh,
}: {
  syncing?: boolean;
  refresh: () => Promise<void>;
}) {
  useKnowledgeCatalogRefresh(syncing, refresh);
  return null;
}
beforeEach(() => {
  vi.useFakeTimers();
  vi.clearAllMocks();
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue(idle);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});
it("空闲不持续扫描，课件处理状态改变后更新并在完成时停止", async () => {
  const refresh = vi.fn(async () => {});
  vi.mocked(getCourseMarkdownStatus)
    .mockResolvedValueOnce({ ...idle, status: "running", completed: 0 })
    .mockResolvedValue(idle);
  render(<Harness refresh={refresh} />);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
  expect(refresh).not.toHaveBeenCalled();
  await act(async () => {
    await vi.advanceTimersByTimeAsync(5000);
  });
  expect(refresh).toHaveBeenCalledOnce();
  await act(async () => {
    await vi.advanceTimersByTimeAsync(30000);
  });
  expect(getCourseMarkdownStatus).toHaveBeenCalledTimes(2);
});
it("回读未完成时不启动下一轮，卸载后不接收迟到状态", async () => {
  let finish!: () => void;
  const refresh = vi.fn(
    () =>
      new Promise<void>((resolve) => {
        finish = resolve;
      }),
  );
  const view = render(<Harness syncing refresh={refresh} />);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
  expect(refresh).toHaveBeenCalledOnce();
  await act(async () => {
    await vi.advanceTimersByTimeAsync(20000);
  });
  expect(getCourseMarkdownStatus).toHaveBeenCalledOnce();
  expect(refresh).toHaveBeenCalledOnce();
  view.unmount();
  await act(async () => {
    finish();
    await vi.advanceTimersByTimeAsync(20000);
  });
  expect(refresh).toHaveBeenCalledOnce();
});
it("同步状态未变化时只轮询轻量状态，不重复扫描全部目录", async () => {
  const refresh = vi.fn(async () => {});
  render(<Harness syncing refresh={refresh} />);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(20000);
  });
  expect(refresh).toHaveBeenCalledOnce();
  expect(getCourseMarkdownStatus).toHaveBeenCalledTimes(5);
});
it("未启动的待处理数量不构成运行中状态", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    ...idle,
    status: "running",
    active: false,
    pending: 102,
    total: 102,
  });
  const refresh = vi.fn(async () => {});
  render(<Harness refresh={refresh} />);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(20000);
  });
  expect(getCourseMarkdownStatus).toHaveBeenCalledOnce();
  expect(refresh).not.toHaveBeenCalled();
});
