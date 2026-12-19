// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AIWorkspaceSidePanel } from "@/components/AIWorkspaceSidePanel";

const props = {
  open: true,
  active: true,
  preset: null,
  traces: [],
  busy: false,
  runningTaskId: null,
  width: 500,
  onResize: vi.fn(),
  onResizeKey: vi.fn(),
};
afterEach(cleanup);
it("AI 辅助侧栏只保留执行轨迹，校园网页由全局宿主展示", () => {
  const close = vi.fn();
  render(<AIWorkspaceSidePanel {...props} onClose={close} />);
  expect(screen.getByRole("tab", { name: "执行轨迹" })).toBeTruthy();
  expect(screen.queryByRole("tab", { name: "浏览器" })).toBeNull();
  expect(screen.queryByRole("tab", { name: "图书馆与会议室" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "关闭辅助侧栏" }));
  expect(close).toHaveBeenCalledTimes(1);
});
it("离开 AI 页面后执行轨迹不可交互，重新进入保持同一结构", () => {
  const result = render(<AIWorkspaceSidePanel {...props} onClose={() => {}} />);
  result.rerender(
    <AIWorkspaceSidePanel {...props} active={false} onClose={() => {}} />,
  );
  expect(document.querySelector("#ai-side-panel")?.hasAttribute("inert")).toBe(
    true,
  );
  result.rerender(
    <AIWorkspaceSidePanel {...props} open={false} onClose={() => {}} />,
  );
  expect(
    screen.queryByRole("complementary", { name: "AI 辅助侧栏" }),
  ).toBeNull();
});
