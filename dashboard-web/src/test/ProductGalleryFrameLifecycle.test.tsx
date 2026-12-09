// @vitest-environment jsdom
import { cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useGalleryFrameSource } from "@/ui/product/ProductGallery";
import { galleryScenes } from "@/ui/product/productGalleryScenes";

const originalDocuments = window.__SJTU_GALLERY_DOCUMENTS__;
const create = vi.fn();
const revoke = vi.fn();
beforeEach(() => {
  let sequence = 0;
  create.mockImplementation(() => "blob:http://localhost/" + ++sequence);
  vi.stubGlobal(
    "URL",
    class extends URL {
      static createObjectURL = create;
      static revokeObjectURL = revoke;
    },
  );
});
afterEach(() => {
  cleanup();
  if (originalDocuments) window.__SJTU_GALLERY_DOCUMENTS__ = originalDocuments;
  else delete window.__SJTU_GALLERY_DOCUMENTS__;
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});
it("离线切页、同页重播、卸载各释放旧Blob并注入当前页面上下文", async () => {
  const overview = galleryScenes[0],
    calendar = galleryScenes[1];
  window.__SJTU_GALLERY_DOCUMENTS__ = {
    [overview.path]: "<html><head></head><body>合成页面</body></html>",
  };
  const { result, rerender, unmount } = renderHook(
    ({ scene, replay }) => useGalleryFrameSource(scene, replay),
    { initialProps: { scene: overview, replay: 0 } },
  );
  expect(result.current).toBe("blob:http://localhost/1");
  const html = await new Promise<string>((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.readAsText(create.mock.calls[0][0]);
  });
  expect(html).toContain('"view":"overview"');
  rerender({ scene: calendar, replay: 1 });
  expect(revoke).toHaveBeenCalledWith("blob:http://localhost/1");
  expect(result.current).toBe("blob:http://localhost/2");
  rerender({ scene: calendar, replay: 2 });
  expect(revoke).toHaveBeenCalledWith("blob:http://localhost/2");
  expect(result.current).toBe("blob:http://localhost/3");
  window.dispatchEvent(new Event("unload"));
  expect(revoke).toHaveBeenCalledWith("blob:http://localhost/3");
  unmount();
  expect(revoke).toHaveBeenCalledTimes(3);
});
it("离线缺失文档或等待创建时没有HTTP回退", () => {
  window.__SJTU_GALLERY_DOCUMENTS__ = {};
  const { result } = renderHook(() =>
    useGalleryFrameSource(galleryScenes[0], 0),
  );
  expect(result.current).toBeNull();
  expect(create).not.toHaveBeenCalled();
});
it("live原HTTP路径同步保留，不分配Blob", () => {
  delete window.__SJTU_GALLERY_DOCUMENTS__;
  const { result } = renderHook(() =>
    useGalleryFrameSource(galleryScenes[0], 0),
  );
  expect(result.current).toBe(
    "../../tests/fixtures/product-page.html?view=overview&scenario=ready",
  );
  expect(create).not.toHaveBeenCalled();
});
