// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { lazyView } from "@/components/lazyView";
import { cleanup, fireEvent, render, screen } from "@/test/render";

afterEach(cleanup);

it("shows a retryable error state when a lazy view fails to load", async () => {
  let attempts = 0;
  const load = vi.fn(async () => {
    attempts += 1;
    if (attempts === 1) throw new Error("chunk failed");
    return function Loaded({ label }: { label: string }) {
      return <section>{label}</section>;
    };
  });
  const Route = lazyView(load, <div role="status">正在加载测试页</div>);
  render(<Route label="页面已恢复" />);
  expect(screen.getByRole("status").textContent).toContain("正在加载测试页");
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("加载失败");
  fireEvent.click(screen.getByRole("button", { name: "重试" }));
  expect(await screen.findByText("页面已恢复")).toBeTruthy();
  expect(load).toHaveBeenCalledTimes(2);
});

it("renders the loaded view immediately on remount without a fallback flash", async () => {
  const load = vi.fn(async () => {
    return function Loaded() {
      return <section>已缓存视图</section>;
    };
  });
  const Route = lazyView(load, <div role="status">首次加载中</div>);
  const first = render(<Route />);
  expect(await screen.findByText("已缓存视图")).toBeTruthy();
  first.unmount();
  render(<Route />);
  expect(screen.queryByRole("status")).toBeNull();
  expect(screen.getByText("已缓存视图")).toBeTruthy();
  expect(load).toHaveBeenCalledTimes(1);
});
