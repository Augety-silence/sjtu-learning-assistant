// @vitest-environment jsdom
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useLocalPreviewSource } from "@/lib/useLocalPreviewSource";

const create = vi.fn(() => "blob:preview-test");
const revoke = vi.fn();
const originalURL = URL;

beforeEach(() => {
  create.mockClear();
  revoke.mockClear();
  class TestURL extends originalURL {
    static createObjectURL = create;
    static revokeObjectURL = revoke;
  }
  vi.stubGlobal("URL", TestURL);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("本地预览资源生命周期", () => {
  it("快速 A→B→A 不会重用已经撤销的 A 地址", async () => {
    let finishNewA!: (value: { blob: () => Promise<Blob> }) => void;
    create
      .mockReturnValueOnce("blob:first-A")
      .mockReturnValueOnce("blob:new-A");
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce({ blob: async () => new Blob(["A"]) })
      .mockReturnValueOnce(new Promise(() => {}))
      .mockReturnValueOnce(
        new Promise((resolve) => {
          finishNewA = resolve;
        }),
      );
    vi.stubGlobal("fetch", fetcher);
    const sourceA = "data:application/pdf;base64,QQ==";
    const { result, rerender } = renderHook(
      ({ source }) => useLocalPreviewSource(source, "application/pdf"),
      { initialProps: { source: sourceA } },
    );
    await waitFor(() => expect(result.current).toBe("blob:first-A"));
    rerender({ source: "data:application/pdf;base64,Qg==" });
    expect(revoke).toHaveBeenCalledWith("blob:first-A");
    rerender({ source: sourceA });
    expect(result.current).toBeNull();
    await act(async () => {
      finishNewA({ blob: async () => new Blob(["new A"]) });
    });
    await waitFor(() => expect(result.current).toBe("blob:new-A"));
  });

  it("关闭预览取消请求并释放已创建的 Blob URL", async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValue({ blob: async () => new Blob(["pdf"]) });
    vi.stubGlobal("fetch", fetcher);
    const { result, unmount } = renderHook(() =>
      useLocalPreviewSource(
        "data:application/pdf;base64,cGRm",
        "application/pdf",
      ),
    );
    await waitFor(() => expect(result.current).toBe("blob:preview-test"));
    const signal = fetcher.mock.calls[0][1].signal as AbortSignal;
    unmount();
    expect(signal.aborted).toBe(true);
    expect(revoke).toHaveBeenCalledExactlyOnceWith("blob:preview-test");
  });

  it("切换文件后旧请求晚到不会分配资源或覆盖新内容", async () => {
    let finishOld!: (value: { blob: () => Promise<Blob> }) => void;
    const old = new Promise<{ blob: () => Promise<Blob> }>((resolve) => {
      finishOld = resolve;
    });
    const fetcher = vi
      .fn()
      .mockReturnValueOnce(old)
      .mockResolvedValueOnce({ blob: async () => new Blob(["new"]) });
    vi.stubGlobal("fetch", fetcher);
    const { result, rerender } = renderHook(
      ({ source }) => useLocalPreviewSource(source, "application/pdf"),
      { initialProps: { source: "data:application/pdf;base64,b2xk" } },
    );
    rerender({ source: "data:application/pdf;base64,bmV3" });
    await waitFor(() => expect(result.current).toBe("blob:preview-test"));
    await act(async () => {
      finishOld({ blob: async () => new Blob(["old"]) });
    });
    expect(create).toHaveBeenCalledTimes(1);
    expect(result.current).toBe("blob:preview-test");
  });

  it("取消后解码失败不会回填已关闭的预览", async () => {
    let fail!: (reason: Error) => void;
    vi.stubGlobal(
      "fetch",
      vi.fn(
        () =>
          new Promise((_resolve, reject) => {
            fail = reject;
          }),
      ),
    );
    const { result, rerender } = renderHook(
      ({ source }: { source: string | null }) =>
        useLocalPreviewSource(source, "application/pdf"),
      {
        initialProps: {
          source: "data:application/pdf;base64,old" as string | null,
        },
      },
    );
    rerender({ source: null });
    await act(async () => {
      fail(new Error("cancelled"));
    });
    expect(result.current).toBeNull();
    expect(create).not.toHaveBeenCalled();
  });

  it("解码失败回退原地址，错误 MIME 不进入 PDF 解码通道", async () => {
    const fetcher = vi.fn().mockRejectedValue(new Error("decode failed"));
    vi.stubGlobal("fetch", fetcher);
    const original = "data:application/pdf;base64,cGRm";
    const { result, rerender } = renderHook(
      ({ source }) => useLocalPreviewSource(source, "application/pdf"),
      { initialProps: { source: original } },
    );
    await waitFor(() => expect(result.current).toBe(original));
    rerender({ source: "data:application/pdf-other;base64,cGRm" });
    await waitFor(() =>
      expect(result.current).toBe("data:application/pdf-other;base64,cGRm"),
    );
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
});
