// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MotionConfig } from "motion/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "@/App";
import { ToastProvider } from "@/components/Toast";
import type { ViewName } from "@/lib/types";
import { BusinessAIExample } from "@/ui/product/BusinessAIExample";
import { createPreviewBridge } from "@/ui/product/PreviewBridge";
import { installPreviewEnvironment } from "@/ui/product/PreviewEnvironment";
import { ProductPreview } from "@/ui/product/ProductPreview";

beforeEach(() => {
  document.documentElement.dataset.uiRelease = "2";
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({
      matches: false,
      addListener() {},
      removeListener() {},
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
});
afterEach(async () => {
  cleanup();
  await Promise.resolve();
  vi.unstubAllGlobals();
});

describe("真实产品组件库", () => {
  it("复用真实应用壳，导航到消息后显示双栏正文，并能标记已读", async () => {
    render(<ProductPreview />);
    const sidebar = await screen.findByRole("complementary", {
      name: "学习空间",
    });
    for (const name of [
      "概览",
      "日程",
      "消息",
      "作业中心",
      "课程资料",
      "课程视频",
      "交大云盘",
      "课程知识库",
      "AI 助手",
      "校内网页",
    ])
      expect(within(sidebar).getByRole("button", { name })).toBeTruthy();
    fireEvent.click(within(sidebar).getByRole("button", { name: "消息" }));
    await screen.findByRole("list", { name: "消息列表" });
    expect(await screen.findByRole("document")).toBeTruthy();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("消息");
    fireEvent.click(screen.getAllByRole("button", { name: /标.*已读/ })[0]);
    await screen.findByText(/当前筛选已全部标为已读/);
    fireEvent.change(screen.getByRole("searchbox", { name: "搜索消息" }), {
      target: { value: "不存在的课程消息" },
    });
    await waitFor(() =>
      expect(screen.queryByText("本周课程讨论安排")).toBeNull(),
    );
  });

  it("云盘的真实创建弹窗修改内存列表", async () => {
    render(<ProductPreview view="backup" />);
    await screen.findByRole("grid", { name: "文件列表" });
    fireEvent.click(screen.getByRole("button", { name: "新建文件夹" }));
    const dialog = await screen.findByRole("dialog", { name: "新建文件夹" });
    fireEvent.change(within(dialog).getByRole("textbox"), {
      target: { value: "组件库验收" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "创建" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(await screen.findByText("组件库验收")).toBeTruthy();
  });

  it("真实 AI 输入与发送流程通过任务快照显示演示回复", async () => {
    render(<ProductPreview view="ai-chat" />);
    await screen.findByText("如何比较文本分类基线的误差来源？");
    const input = await screen.findByRole("textbox", { name: "输入问题" });
    fireEvent.change(input, { target: { value: "查询本周实验要求" } });
    fireEvent.click(screen.getByRole("button", { name: "发送消息" }));
    expect(
      await screen.findByText(/这是组件库中的演示回复/, {}, { timeout: 5000 }),
    ).toBeTruthy();
    expect(
      await screen.findByRole(
        "button",
        { name: "发送消息" },
        { timeout: 4000 },
      ),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "停止本次任务" })).toBeNull();
  });

  it.each([
    ["overview", "本周课程讨论安排"],
    ["calendar", "整理文本分类实验报告"],
    ["messages", "本周课程讨论安排"],
    ["assignments", "实验报告：文本分类基线"],
    ["materials", "全部资料"],
    ["videos", "第3周"],
    ["backup", "文本分类学习计划.md"],
    ["knowledge", "文本分析与大模型"],
    ["ai-chat", "如何比较文本分类基线的误差来源？"],
    ["settings", "AI 偏好"],
    ["campus-web", "交大邮箱"],
  ])("实际页面 %s 有业务内容，首屏接口均有覆盖", async (view, content) => {
    const runtime = installPreviewEnvironment(
      view as ViewName,
      "light",
      "ready",
    );
    try {
      const mounted = render(
        <MotionConfig reducedMotion="always">
          <ToastProvider>
            <App />
          </ToastProvider>
        </MotionConfig>,
      );
      await waitFor(() =>
        expect(
          screen.getAllByText(content, { exact: false }).length,
        ).toBeGreaterThan(0),
      );
      expect(Array.from(runtime.bridge.unsupported)).toEqual([]);
      mounted.unmount();
    } finally {
      runtime.restore();
    }
  });

  it("业务组件展示文件修改差异，确认后状态仅留在预览内存", async () => {
    const runtime = installPreviewEnvironment("ai-chat", "light", "ready");
    try {
      render(
        <ToastProvider>
          <BusinessAIExample fileChange />
        </ToastProvider>,
      );
      const confirm = await screen.findByRole("button", { name: "确认写入" });
      fireEvent.click(confirm);
      expect(await screen.findByText("已写入")).toBeTruthy();
      const change = await runtime.bridge.invoke<{ status: string }>(
        "ai_file_change_get",
        { change_id: "a".repeat(32) },
      );
      expect(change.data!.status).toBe("applied");
    } finally {
      cleanup();
      runtime.restore();
    }
  });

  it("资料搜索、分页和正文返回相同课程与文档身份", async () => {
    const bridge = createPreviewBridge();
    const result = await bridge.invoke<{
      items: { id: string; title: string }[];
      count: number;
    }>("compiled_knowledge_search", { query: "文本表示" });
    expect(result.ok).toBe(true);
    expect(result.data!.count).toBe(28);
    const doc = result.data!.items[2];
    const read = await bridge.invoke<{
      id: string;
      title: string;
      text: string;
    }>("compiled_knowledge_read", { document_id: doc.id });
    expect(read.data!.id).toBe(doc.id);
    expect(read.data!.title).toBe(doc.title);
    expect(read.data!.text).toContain("TF-IDF");
    const empty = await bridge.invoke<{ items: unknown[] }>(
      "compiled_knowledge_search",
      { query: "不存在的关键词" },
    );
    expect(empty.data!.items).toEqual([]);
  });

  it("每次预览隔离 Storage 与 Bridge，未知操作返回明确错误并恢复宿主", async () => {
    const original = window.localStorage;
    original.setItem("preview-host-sentinel", "保留");
    const first = installPreviewEnvironment("overview", "light", "ready");
    expect(window.localStorage.getItem("preview-host-sentinel")).toBeNull();
    window.localStorage.setItem("preview-user-value", "内存");
    const blocked = await first.bridge.invoke("open_external", {
      url: "https://example.invalid",
    });
    expect(blocked.ok).toBe(false);
    expect(window.open("https://example.invalid")).toBeNull();
    first.restore();
    expect(window.localStorage).toBe(original);
    expect(original.getItem("preview-host-sentinel")).toBe("保留");
    expect(original.getItem("preview-user-value")).toBeNull();
    const second = installPreviewEnvironment("messages", "dark", "ready");
    expect(window.localStorage.getItem("preview-user-value")).toBeNull();
    expect(
      JSON.parse(
        window.localStorage.getItem("sjtu.startup-guide.v2") || "null",
      ),
    ).toEqual({ status: "later", step: 1 });
    second.restore();
    original.removeItem("preview-host-sentinel");
  });
});
