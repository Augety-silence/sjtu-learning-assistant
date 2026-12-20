// @vitest-environment jsdom
import { afterEach, expect, it } from "vitest";
import { pageEvidence } from "@/ui/product/productGalleryPlayback";

afterEach(() => {
  document.body.replaceChildren();
  delete window.__SJTU_GALLERY_ERRORS__;
});

it("单列主应用 iframe 错误，同时保留原来的预览正文来源", () => {
  window.__SJTU_GALLERY_ERRORS__ = [
    "资源加载失败：LINK",
    "Unable to preload CSS",
  ];
  const frame = document.createElement("iframe");
  document.body.append(frame);
  const preview = frame.contentDocument;
  if (!preview?.defaultView) throw new Error("作品预览测试需要可访问的子文档");
  Object.defineProperty(preview.body, "innerText", {
    configurable: true,
    value: "实际 Word 预览正文",
  });
  preview.defaultView.__SJTU_GALLERY_ERRORS__ = ["子预览错误"];
  const result = pageEvidence(document);
  expect(result.appFrameErrors).toEqual(window.__SJTU_GALLERY_ERRORS__);
  expect(result.appFrameErrors).not.toContain("子预览错误");
  expect(result.text).toBe("实际 Word 预览正文");
});

it("没有应用错误时返回空数组，诊断快照与原错误数组独立", () => {
  expect(pageEvidence(document).appFrameErrors).toEqual([]);
  window.__SJTU_GALLERY_ERRORS__ = ["已恢复的历史加载错误"];
  const result = pageEvidence(document);
  window.__SJTU_GALLERY_ERRORS__.push("新的错误");
  expect(result.appFrameErrors).toEqual(["已恢复的历史加载错误"]);
});
