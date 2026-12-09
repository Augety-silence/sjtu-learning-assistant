// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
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
const ids = [
  "product-calendar",
  "product-assignments",
  "system-assignment-url",
  "system-assignment-file",
  "system-mail-send",
  "workflow-cloud-backup",
  "workflow-archive-restore",
  "workflow-knowledge-sync",
  "product-timetable-import",
];
for (const scene of galleryScenes.filter((s) => ids.includes(s.id)))
  it(scene.name + "完成生产页面操作闭环", async () => {
    render(<ProductPreview view={scene.view} />);
    const signal = new AbortController().signal;
    for (const step of scene.steps) {
      const result = await playGalleryStep(
        document,
        step,
        signal,
        () => {},
        0.05,
        3000,
        { reducedMotion: true },
      );
      expect(result.status, step.label + "：" + result.detail).toBe("passed");
    }
    expect([...(window.__SJTU_GALLERY_AUDIT__?.unsupported || [])]).toEqual([]);
  }, 25000);
it("关键生产操作闭环均有独立入口", () => {
  for (const id of ids)
    expect(
      galleryScenes.some((s) => s.id === id),
      id,
    ).toBe(true);
});
