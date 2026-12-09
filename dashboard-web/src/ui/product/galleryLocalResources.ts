import type { MaterialPreview, SpreadsheetSheetPreview } from "@/lib/types";

export type GalleryLocalResource = {
  id: string;
  name: string;
  course: string;
  relativePath: string;
  kind: "pdf" | "office" | "spreadsheet" | "image" | "text";
  mime: string;
  bytes: number;
  sha256: string;
  modifiedAt: string;
  dataUrl: string;
  text?: string;
  pageCount?: number;
  searchPages?: { page: number; text: string }[];
  sheets?: SpreadsheetSheetPreview[];
};

export type GalleryLocalResources = {
  capturedAt: string;
  source: string;
  resources: GalleryLocalResource[];
  errors: { id: string; name: string; message: string }[];
};

declare global {
  interface Window {
    __SJTU_LOCAL_RESOURCES__?: GalleryLocalResources | null;
  }
}

/** 只有显式导出的本机文件才进入演示，不读取生产工作区或远程资源。 */
export function getGalleryLocalResources(): GalleryLocalResources | null {
  try {
    return (
      window.__SJTU_LOCAL_RESOURCES__ ||
      window.top?.__SJTU_LOCAL_RESOURCES__ ||
      null
    );
  } catch {
    return null;
  }
}

export function getGalleryResource(id: string): GalleryLocalResource | null {
  return (
    getGalleryLocalResources()?.resources.find(
      (resource) => resource.id === id,
    ) || null
  );
}

export function galleryLocalResourceError(id: string): string | null {
  return (
    getGalleryLocalResources()?.errors.find((resource) => resource.id === id)
      ?.message || null
  );
}

/** 复用生产文档预览器；PDF、Office、图片使用实际文件字节。 */
export function galleryLocalResourcePreview(
  id: string,
): MaterialPreview | null {
  const resource = getGalleryResource(id);
  if (!resource) return null;
  switch (resource.kind) {
    case "pdf":
      return {
        kind: "pdf",
        name: resource.name,
        data_url: resource.dataUrl,
        search_pages: resource.searchPages,
        search_note: "本机课程原文件 · 正文搜索摘录来自该文件",
      };
    case "office":
      return {
        kind: "office",
        name: resource.name,
        format: resource.mime.includes("presentationml") ? "pptx" : "docx",
        data_url: resource.dataUrl,
        note: "本机课程原文件 · 保留实际文档与版式",
      };
    case "spreadsheet":
      return {
        kind: "spreadsheet",
        name: resource.name,
        format: "xlsx",
        sheets: resource.sheets || [],
        note: "本机已保存工作簿 · 无缓存值的公式保留原式",
      };
    case "image":
      return {
        kind: "image",
        name: resource.name,
        data_url: resource.dataUrl,
      };
    case "text":
      return {
        kind: "text",
        name: resource.name,
        text: resource.text || "本机文件为空。",
      };
  }
}
