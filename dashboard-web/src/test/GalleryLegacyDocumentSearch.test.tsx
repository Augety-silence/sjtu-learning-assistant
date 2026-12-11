// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";

vi.hoisted(() => {
  window.__SJTU_LOCAL_RESOURCES__ = {
    capturedAt: "2026-12-09",
    source: "合成测试",
    errors: [],
    resources: [
      {
        id: "local-test-note",
        name: "测试笔记.md",
        course: "测试课程",
        relativePath: "测试/笔记.md",
        kind: "text",
        mime: "text/markdown",
        bytes: 42,
        sha256: "a".repeat(64),
        modifiedAt: "2026-12-09",
        dataUrl: "data:text/plain,original",
        text: "事务原文 事务结果",
      },
    ],
  };
});

import { galleryScenes } from "@/ui/product/productGalleryScenes";

const ids = [
  "product-materials",
  "product-knowledge",
  "fixture-knowledge-reader-audit",
  "fixture-knowledge-results-smoke",
  "fixture-slide-search-check",
  "fixture-financial-excel",
  "system-ai-artworks",
  "workflow-knowledge-sync",
];
it.each(ids)("旧入口%s配置包含正文搜索、下一处、清除与结果步骤", (id) => {
  const scene = galleryScenes.find((entry) => entry.id === id)!;
  expect(scene).toBeDefined();
  expect(
    scene.steps.some(
      (step) => step.kind === "input" && step.selector?.includes("搜索文档"),
    ),
  ).toBe(true);
  expect(
    scene.steps.some(
      (step) => step.kind === "click" && step.selector?.includes("下一个匹配"),
    ),
  ).toBe(true);
  expect(
    scene.steps.some(
      (step) => step.kind === "observe" && step.text?.includes("2 /"),
    ),
  ).toBe(true);
  expect(
    scene.steps.some(
      (step) => step.kind === "click" && step.selector?.includes("清除搜索"),
    ),
  ).toBe(true);
});

it("媒体入口保留PDF阅读并返回动画首章播放，避免重复正文搜索", () => {
  const scene = galleryScenes.find(
    (entry) => entry.id === "workflow-media-results",
  )!;
  expect(scene).toBeDefined();
  expect(
    scene.steps.some(
      (step) => step.kind === "input" && step.selector?.includes("搜索文档"),
    ),
  ).toBe(false);
  const open = scene.steps.findIndex(
    (step) => step.kind === "click" && step.text === "打开课件 PDF",
  );
  const painted = scene.steps.findIndex(
    (step) => step.readiness === "pdf-painted",
  );
  const close = scene.steps.findIndex(
    (step) => step.kind === "click" && step.selector?.includes("关闭文件预览"),
  );
  const firstChapter = scene.steps.findIndex(
    (step) =>
      step.kind === "click" &&
      step.selector === ".video-transcript-segment:first-child",
  );
  const playing = scene.steps.findIndex(
    (step) => step.readiness === "video-playing",
  );
  expect(open).toBeGreaterThanOrEqual(0);
  expect(painted).toBeGreaterThan(open);
  expect(close).toBeGreaterThan(painted);
  expect(firstChapter).toBeGreaterThan(close);
  expect(playing).toBeGreaterThan(firstChapter);
  expect(scene.steps.at(-1)?.readiness).toBe("video-playing");
});

import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { ProductPreview } from "@/ui/product/ProductPreview";
import { playGalleryStep } from "@/ui/product/productGalleryPlayback";

beforeEach(() => {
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
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
it("生产知识阅读器执行旧入口搜索流程，清除与关闭重开不残留搜索", async () => {
  const scene = galleryScenes.find(
    (entry) => entry.id === "product-knowledge",
  )!;
  render(<ProductPreview view={scene.view} />);
  let firstHit: string | null = null;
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
    if (step.label === "查看首处正文高亮")
      firstHit =
        document
          .querySelector("mark[data-search-current='true']")
          ?.getAttribute("data-search-hit") || null;
    if (step.label === "核验第二处正文定位结果") {
      expect(firstHit).toBeTruthy();
      expect(
        document
          .querySelector("mark[data-search-current='true']")
          ?.getAttribute("data-search-hit"),
      ).not.toBe(firstHit);
    }
  }
  const dialog = screen.getByRole("dialog");
  expect(within(dialog).getByRole("status").textContent).toContain("2 / 2");
  expect(
    dialog
      .querySelector("mark[data-search-current='true']")
      ?.getAttribute("data-search-hit"),
  ).toMatch(/:1$/);
  fireEvent.click(within(dialog).getByRole("button", { name: "清除搜索" }));
  await waitFor(() =>
    expect(dialog.querySelector("mark[data-search-current='true']")).toBeNull(),
  );
  expect(dialog.textContent).toContain("词袋");
  fireEvent.keyDown(document, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  fireEvent.click(
    screen.getByRole("button", { name: /第3讲.*文本表示与分类/ }),
  );
  const reopened = await screen.findByRole("dialog");
  expect(
    (
      within(reopened).getByRole("searchbox", {
        name: "搜索文档",
      }) as HTMLInputElement
    ).value,
  ).toBe("");
}, 25000);
