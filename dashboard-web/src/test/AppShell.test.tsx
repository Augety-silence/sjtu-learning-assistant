// @vitest-environment jsdom
import { useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AppShell } from "@/components/AppShell";
import type { ViewName } from "@/lib/types";
import { readUIRelease, setUIRelease } from "@/lib/uiRelease";
import { cleanup, fireEvent, render, screen } from "@/test/render";

function Shell() {
  const [view, setView] = useState<ViewName>("assignments");
  const [drawer, setDrawer] = useState(false);
  return (
    <AppShell
      view={view}
      setView={setView}
      drawerOpen={drawer}
      setDrawerOpen={setDrawer}
      syncStatus={null}
      syncing={false}
      onSync={vi.fn()}
      onOpenAI={vi.fn()}
    >
      <input aria-label="保留草稿" defaultValue="草稿" />
    </AppShell>
  );
}
beforeEach(() => localStorage.clear());
afterEach(cleanup);
it("每页只有一个顶部标题，删除项目、调试树和版本切换入口", () => {
  render(<Shell />);
  expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
  expect(screen.getByRole("heading", { name: "作业中心" })).toBeTruthy();
  for (const name of ["资料项目", "功能操作树", "切换界面版本"])
    expect(screen.queryByRole("button", { name })).toBeNull();
});
it("主导航改变页面并聚焦标题，保留草稿", () => {
  render(<Shell />);
  fireEvent.change(screen.getByRole("textbox"), {
    target: { value: "继续写" },
  });
  fireEvent.click(screen.getByRole("button", { name: "课程知识库" }));
  expect(document.activeElement).toBe(
    screen.getByRole("heading", { name: "课程知识库" }),
  );
  expect((screen.getByRole("textbox") as HTMLInputElement).value).toBe(
    "继续写",
  );
});
it("键盘可左右停靠和调整宽度，位置持久保存", () => {
  const view = render(<Shell />);
  fireEvent.click(screen.getByRole("button", { name: "移动主侧边栏" }), {
    detail: 0,
  });
  expect(localStorage.getItem("sjtu-main-sidebar-side")).toBe("right");
  const separator = screen.getByRole("separator", { name: "调整主侧边栏宽度" });
  fireEvent.keyDown(separator, { key: "ArrowLeft" });
  expect(separator.getAttribute("aria-valuenow")).toBe("256");
  fireEvent.keyDown(separator, { key: "End" });
  expect(localStorage.getItem("sjtu-main-sidebar-width")).toBe("340");
  view.unmount();
  const next = render(<Shell />);
  expect(
    next.container
      .querySelector(".v2-shell")
      ?.getAttribute("data-sidebar-side"),
  ).toBe("right");
  expect(screen.getByRole("separator").getAttribute("aria-valuenow")).toBe(
    "340",
  );
});
it("旧存储选择不能重新开启旧界面", () => {
  localStorage.setItem("sjtu-ui-release", "classic");
  expect(readUIRelease()).toBe("2");
  setUIRelease("classic");
  expect(document.documentElement.dataset.uiRelease).toBe("2");
});
