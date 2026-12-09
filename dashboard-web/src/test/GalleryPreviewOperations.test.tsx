// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { GalleryLocalResources } from "@/ui/product/galleryLocalResources";
import { ProductPreview } from "@/ui/product/ProductPreview";

const bundle: GalleryLocalResources = {
  capturedAt: "2026-12-09",
  source: "行为测试合成夹具",
  errors: [],
  resources: [
    {
      id: "local-note",
      name: "合成测试笔记.md",
      course: "合成课程",
      relativePath: "课程/笔记.md",
      kind: "text",
      mime: "text/markdown",
      bytes: 3,
      sha256: "a".repeat(64),
      modifiedAt: "2026-12-09",
      dataUrl: "data:text/markdown;base64,YWJj",
      text: "abc",
    },
  ],
};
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
  Element.prototype.scrollIntoView = vi.fn();
  window.__SJTU_LOCAL_RESOURCES__ = bundle;
});
afterEach(async () => {
  cleanup();
  await Promise.resolve();
  delete window.__SJTU_LOCAL_RESOURCES__;
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
it("资源选择可取消，重新选择返回实际id；卸载结束未完成选择", async () => {
  const mounted = render(<ProductPreview view="assignments" />);
  await screen.findByText("实验报告：文本分类基线");
  await waitFor(() =>
    expect(window.__SJTU_GALLERY_PICK_LOCAL_RESOURCE__).toBeTypeOf("function"),
  );
  let outcome: string | null | undefined;
  const first = window.__SJTU_GALLERY_PICK_LOCAL_RESOURCE__!().then((id) => {
    outcome = id;
  });
  fireEvent.click(await screen.findByRole("button", { name: "取消选择文件" }));
  await first;
  expect(outcome).toBeNull();
  const second = window.__SJTU_GALLERY_PICK_LOCAL_RESOURCE__!();
  fireEvent.click(await screen.findByRole("button", { name: /合成测试笔记/ }));
  expect(await second).toBe("local-note");
  const last = window.__SJTU_GALLERY_PICK_LOCAL_RESOURCE__!();
  await screen.findByRole("dialog", { name: "选择已读取的本机学习文件" });
  mounted.unmount();
  expect(await last).toBeNull();
});
it("资源打开事件进入生产预览，关闭后没有旧窗口", async () => {
  render(<ProductPreview />);
  await screen.findByText("本周课程讨论安排");
  window.dispatchEvent(
    new CustomEvent("sjtu-gallery-resource-preview", {
      detail: { id: "local-note" },
    }),
  );
  const dialog = await screen.findByRole("dialog", { name: "合成测试笔记.md" });
  expect(dialog.textContent).toContain("abc");
  fireEvent.click(within(dialog).getByRole("button", { name: "关闭文件预览" }));
  await waitFor(() =>
    expect(
      screen.queryByRole("dialog", { name: "合成测试笔记.md" }),
    ).toBeNull(),
  );
});
it("导出使用实际字节与文件名发起下载，卸载释放Blob", async () => {
  const create = vi.fn(() => "blob:test-export"),
    revoke = vi.fn();
  vi.stubGlobal(
    "URL",
    class extends URL {
      static createObjectURL = create;
      static revokeObjectURL = revoke;
    },
  );
  const click = vi
    .spyOn(HTMLAnchorElement.prototype, "click")
    .mockImplementation(function (this: HTMLAnchorElement) {
      expect(this.download).toBe("测试作品.md");
      expect(this.href).toBe("blob:test-export");
    });
  const mounted = render(<ProductPreview />);
  await screen.findByText("本周课程讨论安排");
  window.dispatchEvent(
    new CustomEvent("sjtu-gallery-artwork-export", {
      detail: {
        name: "测试作品.md",
        mime: "text/markdown",
        data_url: "data:text/markdown;base64,YWJj",
      },
    }),
  );
  expect(await screen.findByText(/已发起下载：测试作品.md/)).toBeTruthy();
  expect(click).toHaveBeenCalledOnce();
  expect((create.mock.calls[0] as unknown as [Blob])[0].size).toBe(3);
  mounted.unmount();
  expect(revoke).toHaveBeenCalledWith("blob:test-export");
});
