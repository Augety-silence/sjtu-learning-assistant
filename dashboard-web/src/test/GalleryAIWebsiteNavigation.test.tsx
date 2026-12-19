// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

vi.hoisted(() => {
  window.__SJTU_LOCAL_RESOURCES__ = {
    capturedAt: "2026-12-09",
    source: "回归测试合成资源",
    errors: [],
    resources: [
      {
        id: "local-note",
        name: "合成数据库笔记.md",
        course: "合成数据库课程",
        relativePath: "课程/笔记.md",
        kind: "text",
        mime: "text/markdown",
        bytes: 3,
        sha256: "a".repeat(64),
        modifiedAt: "2026-12-09",
        dataUrl: "data:text/markdown;base64,YWJj",
        text: "# 数据库恢复技术\n\n日志恢复通过检查点和重做恢复一致状态。",
      },
    ],
  };
});

import { ProductPreview } from "@/ui/product/ProductPreview";
import { playGalleryStep } from "@/ui/product/productGalleryPlayback";
import { galleryScenes } from "@/ui/product/productGalleryScenes";

beforeEach(() => {
  localStorage.removeItem("sjtu.ai.browser-open");
  localStorage.removeItem("sjtu.ai.side-tab");
  localStorage.removeItem("sjtu.ai.browser-site");
  localStorage.removeItem("sjtu.campus.panel-open");
  localStorage.removeItem("sjtu.campus.panel-tab");
  sessionStorage.removeItem("sjtu.ai.pending-website");
  document.documentElement.dataset.uiRelease = "2";
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({
      matches: true,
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
  Object.defineProperty(document.body, "innerText", {
    configurable: true,
    get() {
      return this.textContent || "";
    },
  });
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({
    x: 0,
    y: 0,
    width: 240,
    height: 36,
    top: 0,
    left: 0,
    right: 240,
    bottom: 36,
    toJSON() {},
  } as DOMRect);
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(async () => {
  cleanup();
  await Promise.resolve();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

import {
  aiWebsiteEvent,
  isAIWebsiteRequest,
  queueAIWebsite,
  requestAIWebsite,
  takeAIWebsite,
} from "@/lib/aiWebsiteNavigation";

it("懒加载前保留最新网站请求，消费一次并拒绝未知站点", () => {
  queueAIWebsite("drive");
  queueAIWebsite("community", "secondary");
  expect(takeAIWebsite()).toEqual({ site: "community", profile: "secondary" });
  expect(takeAIWebsite()).toBeNull();
  expect(isAIWebsiteRequest({ site: "invented", profile: "default" })).toBe(
    false,
  );
});
for (const id of ["system-ai-community-sidebar", "product-campus-web"]) {
  it(id + "从当前页面打开全局校园侧栏并完成水源闭环", async () => {
    const scene = galleryScenes.find((entry) => entry.id === id)!;
    render(<ProductPreview view={scene.view} />);
    for (const step of scene.steps) {
      const result = await playGalleryStep(
        document,
        step,
        new AbortController().signal,
        () => {},
        0.05,
        3000,
        { reducedMotion: true },
      );
      expect(result.status, step.label + "：" + result.detail).toBe("passed");
      if (step.label === "水源贴入校园侧栏")
        expect(
          screen.getAllByRole("complementary", { name: "校园侧栏" }),
        ).toHaveLength(1);
      if (id === "product-campus-web") {
        expect(window.location.hash).toBe("#/overview");
        expect(screen.queryByRole("textbox", { name: "输入问题" })).toBeNull();
      }
    }
    expect(document.querySelector(".ai-sidebar-backdrop")).toBeNull();
  }, 25000);
}
it("展开左导航后进入浏览器即时关闭遮罩，快速选站点保留最新请求", async () => {
  render(<ProductPreview view="ai-chat" />);
  await screen.findByRole("button", { name: "打开对话导航" });
  fireEvent.click(screen.getByRole("button", { name: "打开对话导航" }));
  const nav = screen.getByRole("complementary", { name: "AI 助手导航" });
  expect(nav.querySelector(".sidebar-websites")).toBeNull();
  fireEvent.click(within(nav).getByRole("button", { name: /^浏览器$/ }));
  expect(
    document
      .querySelector(".ai-workspace")
      ?.getAttribute("data-navigation-open"),
  ).toBe("false");
  await waitFor(() =>
    expect(document.querySelector(".ai-sidebar-backdrop")).toBeNull(),
  );
  act(() => {
    requestAIWebsite("drive");
    requestAIWebsite("community");
  });
  const step = {
    kind: "observe" as const,
    selector: "#campus-side-tab-community[aria-selected='true']",
    label: "最新社区请求",
  };
  const result = await playGalleryStep(
    document,
    step,
    new AbortController().signal,
    () => {},
    0.05,
    3000,
  );
  expect(result.status).toBe("passed");
  expect(
    screen.getAllByRole("complementary", { name: "校园侧栏" }),
  ).toHaveLength(1);
  window.dispatchEvent(
    new CustomEvent(aiWebsiteEvent, {
      detail: { site: "invalid", profile: "default" },
    }),
  );
  expect(
    screen.getByRole("tab", { name: "社区阅读" }).getAttribute("aria-selected"),
  ).toBe("true");
}, 10000);

it("移除底部网页入口后，现有浏览器仍能选择水源社区", async () => {
  render(<ProductPreview view="ai-chat" />);
  await screen.findByRole("button", { name: "打开对话导航" });
  fireEvent.click(screen.getByRole("button", { name: "打开对话导航" }));
  const nav = screen.getByRole("complementary", { name: "AI 助手导航" });
  expect(nav.querySelector(".sidebar-websites")).toBeNull();
  expect(
    within(nav).queryByRole("button", { name: "在AI侧栏打开水源社区" }),
  ).toBeNull();
  fireEvent.click(within(nav).getByRole("button", { name: /^浏览器$/ }));
  fireEvent.click(await screen.findByRole("button", { name: "选择校内平台" }));
  fireEvent.change(await screen.findByLabelText("校内平台"), {
    target: { value: "community" },
  });
  fireEvent.click(await screen.findByRole("tab", { name: "社区阅读" }));
  await waitFor(() =>
    expect(
      screen.getAllByRole("complementary", { name: "校园侧栏" }),
    ).toHaveLength(1),
  );
  expect(
    screen.getByRole("tab", { name: "社区阅读" }).getAttribute("aria-selected"),
  ).toBe("true");
});
