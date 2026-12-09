import type {
  AIManagedAttachment,
  CompiledKnowledgeDocument,
  CompiledKnowledgeSearch,
  CompiledKnowledgeSource,
} from "@/lib/types";
import type { ProductData } from "./fixtures";
import {
  type GalleryLocalResource,
  galleryLocalResourceError,
  galleryLocalResourcePreview,
  getGalleryLocalResources,
  getGalleryResource,
} from "./galleryLocalResources";

import { createKnowledgePreview } from "./knowledgePreview";

declare global {
  interface Window {
    __SJTU_GALLERY_PICK_LOCAL_RESOURCE__?: () => Promise<string | null>;
  }
}

const attachmentId = (index: number) => 810001 + index;
function managedAttachment(
  resource: GalleryLocalResource,
  index: number,
): AIManagedAttachment {
  return {
    id: attachmentId(index),
    name: resource.name,
    size: resource.bytes,
    sha256: resource.sha256,
    status: "local",
    cloud_ready: false,
    summary:
      "本机实际文件 · " +
      resource.course +
      (resource.text
        ? "\n原文节选：" + resource.text.slice(0, 1400)
        : "\n已嵌入原文件，可预览与下载；此文件没有正文摘录。"),
    tags: ["本机实际资源", resource.course],
    text_status: resource.text ? "ready" : "unsupported",
    created_at: resource.modifiedAt,
    updated_at: resource.modifiedAt,
  };
}

export function galleryManagedAttachments(): AIManagedAttachment[] {
  return (getGalleryLocalResources()?.resources || []).map(managedAttachment);
}

/** 附件操作只映射本次HTML中的已读取文件，复用生产聊天与预览契约。 */
export function createGalleryResourceReader(_data?: ProductData) {
  function requireResource(value: unknown): GalleryLocalResource {
    const reference = String(value || "").replace(/^gallery-local:\/\//, "");
    const resource = getGalleryResource(reference);
    if (resource) return resource;
    const error = galleryLocalResourceError(reference);
    if (error) throw new Error(error);
    const candidates = (getGalleryLocalResources()?.resources || []).filter(
      (item) => item.relativePath === reference || item.name === reference,
    );
    if (candidates.length === 1) return candidates[0];
    throw new Error("该文件尚未嵌入本次演示。请从本机资源列表选择已读取文件。");
  }
  function attachment(resource: GalleryLocalResource) {
    const index = (getGalleryLocalResources()?.resources || []).findIndex(
      (item) => item.id === resource.id,
    );
    return managedAttachment(resource, index);
  }
  const syntheticKnowledge = createKnowledgePreview();
  const localSourceId = "local-saved-resources";
  const localSourceName = "本机已读取资料";
  const bounded = (value: unknown, fallback: number, maximum: number) => {
    const number = Number(value ?? fallback);
    return Number.isFinite(number)
      ? Math.max(0, Math.min(maximum, Math.floor(number)))
      : fallback;
  };
  function knowledgeDocument(
    resource: GalleryLocalResource,
    query = "",
  ): CompiledKnowledgeDocument {
    const text = resource.text || "";
    const match = query ? text.toLowerCase().indexOf(query.toLowerCase()) : 0;
    return {
      id: resource.id,
      source_id: localSourceId,
      source_name: localSourceName,
      title: resource.name,
      relative_path: resource.course + "/" + resource.name,
      folder: resource.course,
      status: "completed",
      match_offset: Math.max(0, match),
      snippet: text.slice(Math.max(0, match - 60), Math.max(0, match) + 180),
      source_type: "local-file",
      review_status: "本机原文或基础转换，未进行AI总结或审校",
      provenance: { original_sha256: resource.sha256 },
      course_name: resource.course,
    };
  }
  function openResource(resource: GalleryLocalResource) {
    if (typeof window !== "undefined")
      window.dispatchEvent(
        new CustomEvent("sjtu-gallery-resource-preview", {
          detail: { id: resource.id },
        }),
      );
    return {
      status: "opened",
      name: resource.name,
      preview: true,
      message: "已打开本机原文件预览；此HTML内显示资源，不代表Finder定位。",
    };
  }
  function localKnowledge(
    action: string,
    payload: Record<string, unknown>,
  ): unknown {
    const bundle = getGalleryLocalResources();
    if (!bundle) return undefined;
    const resources = bundle.resources.filter((item) => item.text);
    if (action === "compiled_knowledge_sources") {
      const synthetic = syntheticKnowledge(action, payload) as {
        items: CompiledKnowledgeSource[];
        count: number;
        issues: string[];
      };
      return {
        ...synthetic,
        items: [
          {
            id: localSourceId,
            name: localSourceName,
            kind: "automatic",
            root: "本机课程归档与 AI 工作区",
            count: resources.length,
          },
          ...synthetic.items,
        ],
        count: synthetic.count + resources.length,
        issues: [
          ...synthetic.issues,
          ...bundle.errors.map((item) => item.name + "：" + item.message),
        ],
      };
    }
    if (action === "compiled_knowledge_search") {
      if (payload.source_id && payload.source_id !== localSourceId)
        return undefined;
      const query = String(payload.query || "")
        .trim()
        .toLowerCase();
      const matching = resources.filter(
        (item) =>
          (!query ||
            (item.name + " " + item.course + " " + item.text)
              .toLowerCase()
              .includes(query)) &&
          (payload.direct_children
            ? item.course === String(payload.folder || "")
            : !payload.folder || item.course === payload.folder),
      );
      const localItems = matching.map((item) => knowledgeDocument(item, query));
      const synthetic = payload.source_id
        ? null
        : (syntheticKnowledge(action, {
            ...payload,
            offset: 0,
            limit: 1000,
          }) as CompiledKnowledgeSearch);
      const items = [...localItems, ...(synthetic?.items || [])];
      const offset = bounded(payload.offset, 0, items.length);
      const limit = Math.max(1, bounded(payload.limit, 20, 100));
      const folders = query
        ? []
        : [...new Set(resources.map((item) => item.course))].map((course) => ({
            source_id: localSourceId,
            path: course,
            name: course,
            count: resources.filter((item) => item.course === course).length,
          }));
      return {
        items: items.slice(offset, offset + limit),
        count: items.length,
        next_offset: offset + limit < items.length ? offset + limit : null,
        folders: [...folders, ...(synthetic?.folders || [])],
        issues: bundle.errors.map((item) => item.name + "：" + item.message),
        truncated: false,
      };
    }
    if (
      action === "compiled_knowledge_read" ||
      action === "compiled_knowledge_open"
    ) {
      const reference = String(payload.document_id || "");
      if (
        !reference.startsWith("local-") &&
        payload.source_id !== localSourceId
      )
        return undefined;
      const resource = requireResource(reference || resources[0]?.id);
      if (action === "compiled_knowledge_open") return openResource(resource);
      const text = resource.text || "";
      const offset = bounded(payload.offset, 0, text.length);
      const limit = Math.max(1, bounded(payload.max_chars, 8000, 12000));
      return {
        ...knowledgeDocument(resource),
        text: text.slice(offset, offset + limit),
        offset,
        next_offset: offset + limit < text.length ? offset + limit : null,
        total_chars: text.length,
        citation: resource.relativePath,
        section: "本机原文节选",
        truncated: false,
      };
    }
    return undefined;
  }
  return function readGalleryResources(
    action: string,
    payload: Record<string, unknown> = {},
  ) {
    if (
      [
        "material_preview",
        "media_preview",
        "material_open",
        "material_reveal",
        "open_local",
        "material_download",
      ].includes(action)
    ) {
      const reference = String(
        payload.source_id || payload.resource_id || payload.path || "",
      );
      const known =
        getGalleryResource(reference) ||
        getGalleryLocalResources()?.resources.find(
          (item) => item.relativePath === reference || item.name === reference,
        );
      if (
        !known &&
        !reference.startsWith("local-") &&
        !reference.startsWith("gallery-local://")
      )
        return undefined;
      const resource = requireResource(reference);
      if (action === "material_preview" || action === "media_preview")
        return galleryLocalResourcePreview(resource.id);
      if (action === "material_download") {
        if (typeof window !== "undefined")
          window.dispatchEvent(
            new CustomEvent("sjtu-gallery-artwork-export", {
              detail: {
                data_url: resource.dataUrl,
                name: resource.name,
                mime: resource.mime,
              },
            }),
          );
        return {
          status: "exported",
          name: resource.name,
          preview: true,
          message: "已发起浏览器下载，请在浏览器中查看保存结果。",
        };
      }
      return openResource(resource);
    }
    const knowledge = localKnowledge(action, payload);
    if (knowledge !== undefined) return knowledge;
    if (action === "ai_attachment_list") {
      const limit = Number(payload.limit ?? 100);
      return {
        items: galleryManagedAttachments().slice(
          0,
          Number.isFinite(limit) ? Math.max(0, Math.min(100, limit)) : 100,
        ),
      };
    }
    if (action === "ai_attachment_pick") {
      if (payload.cancelled === true) return { cancelled: true };
      const select = (id: string | null) =>
        id
          ? { cancelled: false, attachment: attachment(requireResource(id)) }
          : { cancelled: true };
      if (typeof payload.resource_id === "string")
        return select(payload.resource_id);
      if (
        typeof window !== "undefined" &&
        window.__SJTU_GALLERY_PICK_LOCAL_RESOURCE__
      )
        return window.__SJTU_GALLERY_PICK_LOCAL_RESOURCE__().then(select);
      const resources = getGalleryLocalResources()?.resources || [];
      const resource = resources.find((item) => item.text) || resources[0];
      if (!resource)
        throw new Error("当前演示未嵌入本机文件，请先导出资源后重试。");
      return select(resource.id);
    }
    if (action === "ai_attachment_ingest")
      return attachment(requireResource(payload.resource_id || payload.path));
    if (
      action === "ai_attachment_reveal" ||
      action === "ai_attachment_restore"
    ) {
      const index = Number(payload.attachment_id) - attachmentId(0);
      const resource = getGalleryLocalResources()?.resources[index];
      if (!Number.isInteger(index) || !resource)
        throw new Error("此本机附件已不可用，请重新选择文件。");
      const item = attachment(resource);
      if (action === "ai_attachment_restore") return item;
      if (typeof window !== "undefined")
        window.dispatchEvent(
          new CustomEvent("sjtu-gallery-resource-preview", {
            detail: { id: resource.id },
          }),
        );
      return { id: item.id, status: "revealed", attachment: item };
    }
    return undefined;
  };
}
