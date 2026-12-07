// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ProductShowcase } from "@/ui/product/ProductShowcase";

beforeEach(() => {
  document.documentElement.dataset.uiRelease = "2";
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({
      matches: false,
      addEventListener() {},
      removeEventListener() {},
    })),
  );
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  Element.prototype.scrollIntoView = vi.fn();
  window.scrollTo = vi.fn();
});
afterEach(async () => {
  cleanup();
  await Promise.resolve();
  vi.unstubAllGlobals();
});
describe("产品展示的真实交互", () => {
  it("组件目录复用输入、错误恢复、Tabs和受控弹窗", async () => {
    render(<ProductShowcase />);
    await screen.findByRole("complementary", { name: "学习空间" });
    fireEvent.click(screen.getByRole("button", { name: "组件库" }));
    fireEvent.click(screen.getByRole("button", { name: "点击体验 · 0" }));
    expect(screen.getByRole("button", { name: "点击体验 · 1" })).toBeTruthy();
    fireEvent.change(screen.getByRole("textbox", { name: "学习计划名称" }), {
      target: { value: "本周计划" },
    });
    expect(screen.getByText("4 个字符")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "错误状态" }));
    expect(screen.getByRole("alert").textContent).toContain("演示读取失败");
    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    await screen.findByText("资料已整理");
    fireEvent.mouseDown(screen.getByRole("tab", { name: "学习笔记" }), {
      button: 0,
      ctrlKey: false,
    });
    expect(
      within(screen.getByRole("region", { name: "组合" })).getByText(
        /当前选择：学习笔记/,
      ),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "打开演示弹窗" }));
    const dialog = await screen.findByRole("dialog", { name: "安排学习时间" });
    fireEvent.click(within(dialog).getByRole("button", { name: "完成" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
  it("按真实组件名称搜索，代码标签读取同一实现源码", async () => {
    render(<ProductShowcase />);
    await screen.findByRole("complementary", { name: "学习空间" });
    fireEvent.click(screen.getByRole("button", { name: "组件库" }));
    fireEvent.change(screen.getByRole("searchbox", { name: "搜索组件" }), {
      target: { value: "Dialog" },
    });
    expect(screen.queryByRole("region", { name: "基础控件" })).toBeNull();
    const overlay = screen.getByRole("region", { name: "浮层" });
    fireEvent.mouseDown(within(overlay).getByRole("tab", { name: "代码" }), {
      button: 0,
      ctrlKey: false,
    });
    expect(overlay.querySelector("pre code")!.textContent).toContain(
      "createPortal",
    );
    expect(overlay.querySelector("pre code")!.textContent).toContain(
      "export function Dialog",
    );
  });
  it("组件锚点不改写产品路由，场景入口仍可导航", async () => {
    render(<ProductShowcase />);
    await screen.findByRole("complementary", { name: "学习空间" });
    fireEvent.click(screen.getByRole("button", { name: "组件库" }));
    const previousHash = window.location.hash;
    const anchor = within(
      screen.getByRole("navigation", { name: "组件分类" }),
    ).getByRole("link", { name: "基础控件" });
    fireEvent.click(anchor);
    expect(window.location.hash).toBe(previousHash);
    expect(Element.prototype.scrollIntoView).toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "体验 AI 工作区" }));
    await screen.findByRole("textbox", { name: "输入问题" });
    expect(
      screen.getByRole("complementary", { name: "当前场景说明" }).textContent,
    ).toContain("AI 工作区");
  });
  it("生产发送与停止按钮确实停止内存任务并保留可继续输入", async () => {
    render(<ProductShowcase />);
    await screen.findByRole("complementary", { name: "学习空间" });
    fireEvent.click(
      within(screen.getByLabelText("展示场景")).getByRole("button", {
        name: "AI 工作区",
      }),
    );
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "先停止此轮演示" } });
    fireEvent.click(screen.getByRole("button", { name: "发送消息" }));
    const stop = await screen.findByRole("button", { name: "停止本次任务" });
    fireEvent.click(stop);
    await waitFor(() =>
      expect(
        screen.queryByRole("button", { name: "正在停止本次任务" }),
      ).toBeNull(),
    );
    await screen.findByRole("button", { name: "发送消息" });
    expect(screen.queryByText(/这是组件库中的演示回复/)).toBeNull();
    await waitFor(() =>
      expect(
        document.querySelector(
          ".ai-inline-execution .ai-turn-trace.is-running",
        ),
      ).toBeNull(),
    );
    expect(screen.queryByText("请求已发送，正在等待 Agent 返回")).toBeNull();
  });
});
