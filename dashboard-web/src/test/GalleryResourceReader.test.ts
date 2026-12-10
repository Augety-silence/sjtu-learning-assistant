// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import type { GalleryLocalResource } from "@/ui/product/galleryLocalResources";
import {
  createGalleryResourceReader,
  galleryManagedAttachments,
} from "@/ui/product/galleryResourceReader";

const resource: GalleryLocalResource = {
  id: "local-note",
  name: "对偶理论.md",
  course: "建模与优化",
  relativePath: "lecture notes/对偶理论.md",
  kind: "text",
  mime: "text/markdown",
  bytes: 38,
  sha256: "a".repeat(64),
  modifiedAt: "2026-12-01T10:00:00.000Z",
  dataUrl: "data:text/markdown;base64,IyDlr7nlgbbnkIborrEK",
  text: "# 对偶理论\n\n原问题与对偶问题的关系。",
};
function setup() {
  window.__SJTU_LOCAL_RESOURCES__ = {
    capturedAt: "2026-12-09T10:00:00.000Z",
    source: "本机实际文件",
    resources: [
      resource,
      {
        ...resource,
        id: "local-image",
        name: "schema.png",
        relativePath: "database/schema.png",
        kind: "image",
        text: undefined,
      },
    ],
    errors: [{ id: "missing", name: "已移走.pdf", message: "本机文件已移走" }],
  };
  return createGalleryResourceReader();
}
afterEach(() => {
  delete window.__SJTU_LOCAL_RESOURCES__;
  delete window.__SJTU_GALLERY_PICK_LOCAL_RESOURCE__;
  vi.restoreAllMocks();
});

it("选择、拖入与列表都指向同一实际附件，正文来自已读取资源并保留原SHA", async () => {
  const reader = setup();
  window.__SJTU_GALLERY_PICK_LOCAL_RESOURCE__ = vi
    .fn()
    .mockResolvedValue(resource.id);
  const selected = await reader("ai_attachment_pick");
  expect(selected).toMatchObject({
    cancelled: false,
    attachment: {
      id: 810001,
      name: resource.name,
      size: resource.bytes,
      sha256: resource.sha256,
      summary: expect.stringContaining(resource.text!),
      text_status: "ready",
    },
  });
  const ingested = await reader("ai_attachment_ingest", {
    path: resource.relativePath,
  });
  expect(ingested).toEqual(galleryManagedAttachments()[0]);
  expect(await reader("ai_attachment_list", { limit: 1 })).toEqual({
    items: [ingested],
  });
  expect(galleryManagedAttachments()[1].text_status).toBe("unsupported");
});

it("取消选择不产生附件，失败给出可见原因且未读取路径不伪造成功", async () => {
  const reader = setup();
  window.__SJTU_GALLERY_PICK_LOCAL_RESOURCE__ = vi.fn().mockResolvedValue(null);
  expect(await reader("ai_attachment_pick")).toEqual({ cancelled: true });
  expect(reader("ai_attachment_pick", { cancelled: true })).toEqual({
    cancelled: true,
  });
  expect(() =>
    reader("ai_attachment_ingest", { path: "/unread/private.pdf" }),
  ).toThrow("尚未嵌入");
  expect(() =>
    reader("ai_attachment_pick", { resource_id: "missing" }),
  ).toThrow("本机文件已移走");
  expect(reader("unrelated_action")).toBeUndefined();
});

it("打开已选附件明确通知宿主使用生产预览，重复打开保留资源id", () => {
  const reader = setup();
  const listener = vi.fn();
  window.addEventListener("sjtu-gallery-resource-preview", listener);
  try {
    const result = reader("ai_attachment_reveal", { attachment_id: 810001 });
    expect(result).toMatchObject({ id: 810001, status: "revealed" });
    expect(listener).toHaveBeenCalledTimes(1);
    expect(listener.mock.calls[0][0].detail).toEqual({ id: resource.id });
    reader("ai_attachment_reveal", { attachment_id: 810001 });
    expect(listener.mock.calls[1][0].detail).toEqual({ id: resource.id });
    expect(() =>
      reader("ai_attachment_reveal", { attachment_id: 999999 }),
    ).toThrow("不可用");
  } finally {
    window.removeEventListener("sjtu-gallery-resource-preview", listener);
  }
});

it("资料与媒体预览共用本机原字节，未知本机id失败，旧合成id保留原reader", () => {
  const reader = setup();
  expect(reader("material_preview", { source_id: resource.id })).toMatchObject({
    kind: "text",
    text: resource.text,
  });
  expect(reader("media_preview", { source_id: resource.id })).toMatchObject({
    kind: "text",
    text: resource.text,
  });
  expect(() =>
    reader("material_preview", { source_id: "local-no-longer-exists" }),
  ).toThrow("尚未嵌入");
  expect(
    reader("material_preview", { source_id: "synthetic-course" }),
  ).toBeUndefined();
  const opened = vi.fn(),
    downloaded = vi.fn();
  window.addEventListener("sjtu-gallery-resource-preview", opened);
  window.addEventListener("sjtu-gallery-artwork-export", downloaded);
  try {
    reader("material_open", { source_id: resource.id });
    expect(reader("material_reveal", { source_id: resource.id })).toMatchObject(
      { preview: true, message: expect.stringContaining("HTML内") },
    );
    reader("material_download", { source_id: resource.id });
    expect(opened.mock.calls[0][0].detail).toEqual({ id: resource.id });
    expect(downloaded.mock.calls[0][0].detail).toMatchObject({
      name: resource.name,
      data_url: resource.dataUrl,
    });
  } finally {
    window.removeEventListener("sjtu-gallery-resource-preview", opened);
    window.removeEventListener("sjtu-gallery-artwork-export", downloaded);
  }
});

it("知识来源、正文检索、空结果与分页读取由真实资源正文决定，旧来源仍可操作", () => {
  const reader = setup();
  const sources = reader("compiled_knowledge_sources") as {
    items: { id: string }[];
  };
  expect(sources.items.map((item) => item.id)).toContain(
    "local-saved-resources",
  );
  expect(sources.items.map((item) => item.id)).toContain("automatic-courses");
  const result = reader("compiled_knowledge_search", {
    source_id: "local-saved-resources",
    query: "对偶问题",
    limit: 1,
  }) as { items: { id: string; snippet: string }[]; count: number };
  expect(result.count).toBe(1);
  expect(result.items[0]).toMatchObject({
    id: resource.id,
    snippet: expect.stringContaining("原问题与对偶问题"),
  });
  expect(
    reader("compiled_knowledge_search", {
      source_id: "local-saved-resources",
      query: "不存在的关键词",
    }),
  ).toMatchObject({ count: 0, items: [], next_offset: null });
  const first = reader("compiled_knowledge_read", {
    document_id: resource.id,
    max_chars: 8,
  }) as { text: string; next_offset: number; citation: string };
  const second = reader("compiled_knowledge_read", {
    document_id: resource.id,
    offset: first.next_offset,
    max_chars: 12000,
  }) as { text: string; next_offset: null };
  expect(first.text + second.text).toBe(resource.text);
  expect(first.citation).toBe(resource.relativePath);
  expect(second.next_offset).toBeNull();
  expect(
    reader("compiled_knowledge_read", { document_id: "synthetic-doc" }),
  ).toBeUndefined();
  expect(
    reader("compiled_knowledge_search", { source_id: "automatic-courses" }),
  ).toBeUndefined();
});

it("本机知识源根层只显示课程文件夹，进入课程后才显示直接文档", () => {
  const reader = setup();
  expect(
    reader("compiled_knowledge_search", {
      source_id: "local-saved-resources",
      direct_children: true,
    }),
  ).toMatchObject({
    count: 0,
    items: [],
    folders: [{ path: resource.course, count: 1 }],
  });
  expect(
    reader("compiled_knowledge_search", {
      source_id: "local-saved-resources",
      direct_children: true,
      folder: resource.course,
    }),
  ).toMatchObject({ count: 1, items: [{ id: resource.id }] });
});

it("同一生产数据重复初始化不复制本机资源目录，已有资料保持", async () => {
  setup();
  const { createProductData } = await import("@/ui/product/fixtures");
  const { createProductReader } = await import("@/ui/product/readProductData");
  const data = createProductData();
  const original = data.materialTree.root.children?.length ?? 0;
  createProductReader(data);
  createProductReader(data);
  expect(
    data.materialTree.root.children?.filter(
      (node) => node.id === "gallery-original-resources",
    ),
  ).toHaveLength(1);
  expect(data.materialTree.root.children).toHaveLength(original + 1);
});
