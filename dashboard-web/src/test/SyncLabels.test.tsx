// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { invoke } from "@/lib/api";
import { cleanup, fireEvent, render, screen } from "@/test/render";
import { V2Sync } from "@/v2/Shell";

vi.mock("@/lib/api", () => ({ invoke: vi.fn() }));
vi.mock("@/components/MarkdownSyncProgress", () => ({
  MarkdownSyncProgress: ({
    onNavigate,
  }: {
    onNavigate: (view: "knowledge" | "settings") => void;
  }) => (
    <button type="button" onClick={() => onNavigate("settings")}>
      同步设置
    </button>
  ),
}));
afterEach(cleanup);

it("自动任务启用状态与最近成功时间使用明确文案，点击导航关闭外层同步浮层", async () => {
  const onNavigate = vi.fn();
  vi.mocked(invoke).mockResolvedValue({ enabled: true, interval_seconds: 300 });
  render(
    <V2Sync
      status={{
        status: "idle",
        last_success_at: "2026-12-19T10:00:00+08:00",
        last_run_status: "failed",
        last_run_at: "2026-12-19T11:00:00+08:00",
      }}
      syncing={false}
      onSync={vi.fn()}
      onNavigate={onNavigate}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "同步模块" }));
  await screen.findByText("自动同步已启用");
  expect(screen.getByText("上次成功同步")).toBeTruthy();
  expect(screen.getByText("12/19 10:00")).toBeTruthy();
  expect(screen.queryByText("自动同步运行中")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "同步设置" }));
  expect(onNavigate).toHaveBeenCalledWith("settings");
  expect(screen.queryByText("学习数据同步")).toBeNull();
});
