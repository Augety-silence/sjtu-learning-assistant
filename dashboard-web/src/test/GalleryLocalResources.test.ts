// @vitest-environment jsdom
import { afterEach, expect, it } from "vitest";
import {
  type GalleryLocalResource,
  galleryLocalResourceError,
  galleryLocalResourcePreview,
  getGalleryLocalResources,
  getGalleryResource,
} from "@/ui/product/galleryLocalResources";

const base: GalleryLocalResource = {
  id: "local-document",
  name: "课程原文件.pdf",
  course: "建模与优化",
  relativePath: "lecture notes/课程原文件.pdf",
  kind: "pdf",
  mime: "application/pdf",
  bytes: 16,
  sha256: "a".repeat(64),
  modifiedAt: "2026-12-01T10:00:00.000Z",
  dataUrl: "data:application/pdf;base64,JVBERi0xLjcK",
  text: "原问题与对偶问题",
  searchPages: [{ page: 2, text: "原问题与对偶问题" }],
};
afterEach(() => {
  delete window.__SJTU_LOCAL_RESOURCES__;
});

it("实际文件字节与正文搜索页交给生产预览，读取失败保留可见原因", () => {
  window.__SJTU_LOCAL_RESOURCES__ = {
    capturedAt: "2026-12-09T10:00:00.000Z",
    source: "本机课程归档",
    resources: [base],
    errors: [{ id: "missing", name: "课程.pdf", message: "本机文件已移走" }],
  };
  expect(getGalleryLocalResources()?.resources).toHaveLength(1);
  expect(getGalleryResource(base.id)).toBe(base);
  expect(galleryLocalResourcePreview(base.id)).toMatchObject({
    kind: "pdf",
    data_url: base.dataUrl,
    search_pages: base.searchPages,
  });
  expect(galleryLocalResourcePreview("missing")).toBeNull();
  expect(galleryLocalResourceError("missing")).toBe("本机文件已移走");
  expect(galleryLocalResourcePreview("unknown")).toBeNull();
});

it("Office、图片、表格和正文均复用对应预览器，下载字节保持独立可用", () => {
  const entries: GalleryLocalResource[] = [
    {
      ...base,
      id: "slides",
      name: "宏观经济学.pptx",
      kind: "office",
      mime: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    },
    { ...base, id: "image", kind: "image", mime: "image/png" },
    {
      ...base,
      id: "sheet",
      kind: "spreadsheet",
      sheets: [
        {
          name: "学习统计",
          rows: [["建模", "3"]],
          row_count: 1,
          column_count: 2,
          truncated: false,
        },
      ],
    },
    { ...base, id: "markdown", name: "课程笔记.md", kind: "text" },
  ];
  window.__SJTU_LOCAL_RESOURCES__ = {
    capturedAt: "2026-12-09T10:00:00.000Z",
    source: "本机课程归档",
    resources: entries,
    errors: [],
  };
  expect(galleryLocalResourcePreview("slides")).toMatchObject({
    kind: "office",
    format: "pptx",
    data_url: base.dataUrl,
  });
  expect(galleryLocalResourcePreview("image")).toMatchObject({ kind: "image" });
  expect(galleryLocalResourcePreview("sheet")).toMatchObject({
    kind: "spreadsheet",
    sheets: entries[2].sheets,
  });
  expect(galleryLocalResourcePreview("markdown")).toMatchObject({
    kind: "text",
    text: base.text,
  });
  expect(getGalleryResource("sheet")?.dataUrl).toBe(base.dataUrl);
});

it("未注入本机资源时返回空状态，不拿合成内容冒充已读取文件", () => {
  expect(getGalleryLocalResources()).toBeNull();
  expect(getGalleryResource("local-document")).toBeNull();
});
