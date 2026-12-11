// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { invoke } from "@/lib/api";
import type { DriveItem, DriveShare, DriveSharePage } from "@/lib/types";
import { createDrivePreview } from "@/ui/product/drivePreview";
import type { GalleryLocalResource } from "@/ui/product/galleryLocalResources";
import { ProductPreview } from "@/ui/product/ProductPreview";
import {
  playGalleryStep,
  waitForGalleryReady,
} from "@/ui/product/productGalleryPlayback";
import { createWorkflowGalleryScenes } from "@/ui/product/workflowGalleryScenes";

const resource: GalleryLocalResource = {
  id: "cloud-real-note",
  name: "本机课程分享讲义.md",
  course: "课程A",
  relativePath: "课程A/本机课程分享讲义.md",
  kind: "text",
  mime: "text/markdown",
  bytes: 420,
  sha256: "a".repeat(64),
  modifiedAt: "2026-12-09T00:00:00Z",
  dataUrl: "data:text/plain,original",
  text: "本机原始学习材料。",
};
const sharePayload = {
  items: [{ path: [resource.name], is_directory: false }],
  expiry_days: 30,
  extraction_code: "SJTU2026",
  can_preview: true,
  can_download: true,
  can_save: false,
};
const writeText = vi.fn(async () => {});

beforeEach(() => {
  vi.stubGlobal("__SJTU_LOCAL_RESOURCES__", {
    capturedAt: "2026-12-09",
    source: "行为测试资源输入",
    errors: [],
    resources: [resource],
  });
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
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText },
  });
  writeText.mockClear();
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
  document.body.innerHTML = "";
});

it("本机文件元数据进入内存列表，分享保留所选名称、提取码和30天有效期", () => {
  const drive = createDrivePreview();
  const list = drive("drive_list", {}) as { items: DriveItem[] };
  expect(list.items).toContainEqual(
    expect.objectContaining({
      name: resource.name,
      size: resource.bytes,
      content_type: resource.mime,
      modified_at: resource.modifiedAt,
    }),
  );
  const share = drive("drive_share_create", sharePayload) as DriveShare;
  expect(share.name).toContain(resource.name);
  expect(share.name).toContain("仿真");
  expect(share.url.startsWith("https://example.invalid/share/")).toBe(true);
  expect(share).toMatchObject({
    permanent: false,
    extraction_code: "SJTU2026",
    verified: true,
  });
  expect(Date.parse(share.expires_at) - Date.parse(share.created_at)).toBe(
    30 * 86400000,
  );
  const page = drive("drive_shares", {}) as DriveSharePage;
  expect(page.items).toEqual([share]);
  page.items[0].name = "外部修改";
  expect((drive("drive_shares", {}) as DriveSharePage).items[0].name).toBe(
    share.name,
  );
});

it("分享验证不存在的文件、期限和权限，永久分享与分页能回读", () => {
  const drive = createDrivePreview();
  expect(() =>
    drive("drive_share_create", {
      ...sharePayload,
      items: [{ path: ["不存在.pdf"] }],
    }),
  ).toThrow(/所选项目/);
  expect(() =>
    drive("drive_share_create", { ...sharePayload, expiry_days: 3 }),
  ).toThrow(/有效期/);
  expect(() =>
    drive("drive_share_create", {
      ...sharePayload,
      can_preview: false,
      can_download: false,
    }),
  ).toThrow(/权限/);
  expect(() =>
    drive("drive_share_create", { ...sharePayload, extraction_code: "ab" }),
  ).toThrow(/提取码/);
  for (let index = 0; index < 21; index++)
    drive("drive_share_create", { ...sharePayload, expiry_days: 0 });
  const page = drive("drive_shares", { page: 2 }) as DriveSharePage;
  expect(page).toMatchObject({ total: 21, page: 2, pages: 2 });
  expect(page.items).toHaveLength(1);
  expect(page.items[0]).toMatchObject({ permanent: true, expires_at: "" });
});

it("云盘分享演示逐步操作生产App，复制真实生成的仿真链接并在我的分享中回读", async () => {
  const scene = createWorkflowGalleryScenes([resource]).find(
    (scene) => scene.id === "workflow-cloud-share",
  );
  expect(scene).toBeDefined();
  render(<ProductPreview view={scene!.view} />);
  await waitForGalleryReady(
    () => Boolean(document.querySelector("[aria-label='交大云盘视图']")),
    new AbortController().signal,
  );
  for (const step of scene!.steps) {
    const result = await playGalleryStep(
      document,
      step,
      new AbortController().signal,
      () => {},
      0.01,
      5000,
    );
    expect(result.status, step.label + ": " + result.detail).toBe("passed");
  }
  const shares = await invoke<DriveSharePage>("drive_shares", { page: 1 });
  expect(shares.items).toHaveLength(1);
  const share = shares.items[0];
  expect(share.name).toContain(resource.name);
  expect(share.permanent).toBe(false);
  expect(Date.parse(share.expires_at) - Date.parse(share.created_at)).toBe(
    30 * 86400000,
  );
  expect(writeText).toHaveBeenCalledWith(share.url + "\n提取码：SJTU2026");
  expect(document.querySelector("[role='dialog']")).toBeNull();
  expect(window.__SJTU_GALLERY_AUDIT__?.unsupported.size).toBe(0);
}, 20000);
