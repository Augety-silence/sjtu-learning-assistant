// @vitest-environment jsdom

import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

vi.hoisted(() => {
  const base = {
    course: "回归课程",
    bytes: 42,
    sha256: "a".repeat(64),
    modifiedAt: "2026-12-09",
    dataUrl: "data:text/plain,original",
    relativePath: "回归/文档",
  };
  window.__SJTU_LOCAL_RESOURCES__ = {
    capturedAt: "2026-12-09",
    source: "合成回归原文",
    errors: [],
    resources: [
      {
        ...base,
        id: "local-pdf",
        name: "课程.pdf",
        kind: "pdf",
        mime: "application/pdf",
        text: "Properties Properties",
        searchPages: [
          { page: 1, text: "Properties" },
          { page: 2, text: "Properties" },
        ],
      },
      {
        ...base,
        id: "local-word",
        name: "课程.docx",
        kind: "office",
        mime: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        text: "课程介绍 课程安排",
      },
      {
        ...base,
        id: "local-slides",
        name: "课程.pptx",
        kind: "office",
        mime: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        text: "宏观经济学 宏观经济学",
      },
      {
        ...base,
        id: "local-text",
        name: "课程.md",
        kind: "text",
        mime: "text/markdown",
        text: "事务 **事务**",
      },
      {
        ...base,
        id: "local-sheet",
        name: "课程.xlsx",
        kind: "spreadsheet",
        mime: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        sheets: [
          {
            name: "学习统计",
            rows: [
              ["科目", "时长"],
              ["建模", "3"],
              ["合计", "=SUM(B2:B3)"],
            ],
            row_count: 3,
            column_count: 2,
            truncated: false,
          },
        ],
      },
    ],
  };
});

import { galleryScenes } from "@/ui/product/productGalleryScenes";

it.each([
  "local-pdf",
  "local-word",
  "local-slides",
  "local-text",
  "local-sheet",
])("本机%s从打开到搜索、下一处、空结果与关闭都有实际操作", (id) => {
  const scene = galleryScenes.find((item) => item.id === "resource-" + id)!;
  expect(
    scene.steps.some((step) => step.kind === "input" && Boolean(step.value)),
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
  expect(scene.steps.at(-1)?.absent).toBe(true);
});
it("完整产品不再包含安装界面没有的云盘档案入口", () => {
  expect(
    galleryScenes.some((scene) => scene.id === "workflow-archive-restore"),
  ).toBe(false);
});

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
it.each(["local-text", "local-sheet"])(
  "%s完整生产预览实际搜索、前后导航、空结果、再次搜索并关闭",
  async (id) => {
    const scene = galleryScenes.find((item) => item.id === "resource-" + id)!;
    render(<ProductPreview view="materials" />);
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
    }
    expect(
      document.querySelector(
        ".material-preview-dialog,.v2-file-preview-dialog",
      ),
    ).toBeNull();
  },
  25000,
);

import {
  createResourceGalleryScenes,
  resourceSearchKeyword,
} from "@/ui/product/galleryResourceScenes";

it("只有一处匹配不伪造第二处，空正文与图片不假造搜索能力", () => {
  const base = window.__SJTU_LOCAL_RESOURCES__!.resources[3];
  const single = { ...base, text: "事务", id: "one-hit" };
  const singleScene = createResourceGalleryScenes([single])[0];
  expect(singleScene.steps.some((step) => step.text === "2 /")).toBe(false);
  expect(
    singleScene.steps.some((step) => step.label === "单一匹配回到原位置"),
  ).toBe(true);
  expect(resourceSearchKeyword({ ...base, text: undefined })).toBe("");
  expect(resourceSearchKeyword({ ...base, kind: "image" })).toBe("");
  for (const file of [
    { ...base, text: undefined },
    { ...base, kind: "image" as const },
  ]) {
    expect(
      createResourceGalleryScenes([file])[0].steps.some(
        (step) => step.kind === "input",
      ),
    ).toBe(false);
  }
});
