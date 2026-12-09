// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FilePreviewContent } from "@/components/FilePreviewDialog";
import { FloatingDocumentPreview } from "@/components/FloatingDocumentPreview";
import { playGalleryStep } from "@/ui/product/productGalleryPlayback";
import { galleryScenes } from "@/ui/product/productGalleryScenes";

beforeEach(() => {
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
    right: 240,
    bottom: 36,
    left: 0,
    toJSON() {},
  } as DOMRect);
  Element.prototype.scrollIntoView = vi.fn();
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
});
afterEach(() => {
  cleanup();
  document.body.innerHTML = "";
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("现有正文搜索演示读取真实匹配数并选择下一处，而非只回读输入框", async () => {
  const paragraph = "建模与优化包含对偶理论、单纯形与列生成。";
  render(
    createElement(FloatingDocumentPreview, {
      title: "搜索验收.md",
      onClose() {},
      children: createElement(FilePreviewContent, {
        preview: {
          kind: "text",
          name: "搜索验收.md",
          text:
            "# 课程文档\n\n建模与**优化**\n\n" +
            Array.from({ length: 35 }, () => paragraph).join("\n\n"),
        },
      }),
    }),
  );
  const scene = galleryScenes.find(
    (entry) => entry.id === "fixture-content-search",
  )!;
  const start = scene.steps.findIndex(
    (step) => step.label === "输入文档搜索关键词",
  );
  let first: Element | null = null;
  for (const step of scene.steps.slice(start)) {
    if (step.label === "跳到下一个文档匹配")
      first = document.querySelector("mark[data-search-current='true']");
    const result = await playGalleryStep(
      document,
      step,
      new AbortController().signal,
      () => {},
      0.01,
      1500,
    );
    expect(result.status, step.label + ": " + result.detail).toBe("passed");
  }
  expect(document.querySelector(".content-search-count")?.textContent).toBe(
    "2 / 36",
  );
  expect(first).toBeTruthy();
  expect(document.querySelector("mark[data-search-current='true']")).not.toBe(
    first,
  );
  expect(
    document.querySelector("mark[data-search-current='true']")?.textContent,
  ).toBe("优化");
});
