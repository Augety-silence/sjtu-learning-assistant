// @vitest-environment jsdom

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FilePreviewDialog } from "@/components/FilePreviewDialog";
import type { MaterialPreview } from "@/lib/types";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@/test/render";

const pdfEngine = vi.hoisted(() => ({
  getDocument: vi.fn(),
  renderText: vi.fn(),
}));
vi.mock("pdfjs-dist/legacy/build/pdf.mjs", () => ({
  getDocument: pdfEngine.getDocument,
  TextLayer: class {
    render() {
      return pdfEngine.renderText();
    }
    cancel = vi.fn();
  },
}));
vi.mock("pdfjs-dist/legacy/build/pdf.worker.mjs", () => ({}));

beforeEach(() => {
  pdfEngine.getDocument.mockReset();
  pdfEngine.renderText.mockReset();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: Error) => void;
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, resolve, reject };
}

function pdfFixture() {
  const paint = deferred<void>();
  const text = deferred<void>();
  const page = {
    getViewport: ({ scale }: { scale: number }) => ({
      width: 612 * scale,
      height: 792 * scale,
      scale,
    }),
    getTextContent: vi.fn().mockResolvedValue({ items: [] }),
    render: vi.fn(() => ({ promise: paint.promise, cancel: vi.fn() })),
  };
  const document = { numPages: 1, getPage: vi.fn().mockResolvedValue(page) };
  const loaded = deferred<typeof document>();
  pdfEngine.getDocument.mockReturnValue({
    promise: loaded.promise,
    destroy: vi.fn().mockResolvedValue(undefined),
  });
  pdfEngine.renderText.mockReturnValue(text.promise);
  const OriginalURL = URL;
  vi.stubGlobal(
    "URL",
    class extends OriginalURL {
      static createObjectURL = vi.fn(() => "blob:pdf-fixture");
      static revokeObjectURL = vi.fn();
    },
  );
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      blob: async () => new Blob(["synthetic pdf"]),
      arrayBuffer: async () => new Uint8Array([37, 80, 68, 70]).buffer,
    }),
  );
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  return { document, loaded, page, paint, text };
}

describe("FilePreviewDialog ready reveal", () => {
  it("预览层直接挂载到 body，脱离正文层叠且保留关闭焦点", async () => {
    const close = vi.fn();
    const { container } = render(
      <div className="content" style={{ position: "relative", zIndex: 1 }}>
        <FilePreviewDialog
          preview={{ kind: "text", name: "课程.txt", text: "正文" }}
          onClose={close}
        />
      </div>,
    );
    const dialog = screen.getByRole("dialog", { name: "课程.txt" });
    expect(dialog.closest("[data-modal-layer]")?.parentElement).toBe(
      document.body,
    );
    expect(container.contains(dialog)).toBe(false);
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole("button", { name: "关闭文件预览" }),
      ),
    );
    fireEvent.keyDown(document, { key: "Escape" });
    expect(close).toHaveBeenCalledOnce();
  });

  it("图片解码期间保留关闭按钮，完成后仅显现正文", async () => {
    let finishDecode: (() => void) | undefined;
    const close = vi.fn();
    render(
      <FilePreviewDialog
        preview={{
          kind: "image",
          name: "课程图片.png",
          data_url: "data:image/png;base64,test",
        }}
        onClose={close}
      />,
    );
    const image = screen.getByRole("img", {
      name: "课程图片.png",
    }) as HTMLImageElement;
    image.decode = vi.fn(
      () =>
        new Promise<void>((resolve) => {
          finishDecode = resolve;
        }),
    );
    const body = image.closest("[data-content-reveal]") as HTMLElement;
    expect(body.getAttribute("data-content-reveal")).toBe("loading");
    fireEvent.load(image);
    expect(screen.getByText("正在准备预览内容…")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "关闭文件预览" }));
    expect(close).toHaveBeenCalledOnce();
    await act(async () => finishDecode?.());
    await waitFor(() =>
      expect(body.getAttribute("data-content-reveal")).toBe("ready"),
    );
    expect(body.style.getPropertyValue("--content-reveal-duration")).toBe(
      "220ms",
    );
    expect(screen.queryByText("正在准备预览内容…")).toBeNull();
  });

  it("旧图片的晚到解码不能提前显现新预览", async () => {
    let finishOld: (() => void) | undefined;
    const oldPreview: MaterialPreview = {
      kind: "image",
      name: "旧图片.png",
      data_url: "data:image/png;base64,old",
    };
    const { rerender } = render(
      <FilePreviewDialog preview={oldPreview} onClose={vi.fn()} />,
    );
    const image = screen.getByRole("img") as HTMLImageElement;
    image.decode = vi.fn(
      () =>
        new Promise<void>((resolve) => {
          finishOld = resolve;
        }),
    );
    fireEvent.load(image);
    rerender(
      <FilePreviewDialog
        preview={{
          kind: "image",
          name: "新图片.png",
          data_url: "data:image/png;base64,new",
        }}
        onClose={vi.fn()}
      />,
    );
    await act(async () => finishOld?.());
    expect(
      image
        .closest("[data-content-reveal]")
        ?.getAttribute("data-content-reveal"),
    ).toBe("loading");
    image.decode = vi.fn().mockResolvedValue(undefined);
    fireEvent.load(image);
    await waitFor(() =>
      expect(
        image
          .closest("[data-content-reveal]")
          ?.getAttribute("data-content-reveal"),
      ).toBe("ready"),
    );
  });

  it("同 URL 的新对象保留就绪状态，变更 URL 才重新等待", async () => {
    const original: MaterialPreview = {
      kind: "image",
      name: "课程图片.png",
      data_url: "data:image/png;base64,original",
    };
    const { rerender } = render(
      <FilePreviewDialog preview={original} onClose={vi.fn()} />,
    );
    const image = screen.getByRole("img") as HTMLImageElement;
    const body = image.closest("[data-content-reveal]") as HTMLElement;
    image.decode = vi.fn().mockResolvedValue(undefined);
    fireEvent.load(image);
    await waitFor(() => expect(body.getAttribute("aria-busy")).toBe("false"));

    rerender(<FilePreviewDialog preview={{ ...original }} onClose={vi.fn()} />);
    expect(screen.getByRole("img")).toBe(image);
    expect(image.closest("[data-content-reveal]")).toBe(body);
    expect(body.getAttribute("data-content-reveal")).toBe("ready");
    expect(body.getAttribute("aria-busy")).toBe("false");
    expect(screen.queryByText("正在准备预览内容…")).toBeNull();
    expect(image.decode).toHaveBeenCalledOnce();

    rerender(
      <FilePreviewDialog
        preview={{ ...original, data_url: "data:image/png;base64,changed" }}
        onClose={vi.fn()}
      />,
    );
    expect(body.getAttribute("data-content-reveal")).toBe("loading");
    expect(body.getAttribute("aria-busy")).toBe("true");
    expect(screen.getByText("正在准备预览内容…")).toBeTruthy();
    fireEvent.load(image);
    await waitFor(() => expect(body.getAttribute("aria-busy")).toBe("false"));
    expect(body.getAttribute("data-content-reveal")).toBe("ready");
  });

  it("PDF 正文渲染完成才触发显现，框体始终可关闭", async () => {
    const pdf = pdfFixture();
    const close = vi.fn();
    render(
      <FilePreviewDialog
        preview={{
          kind: "pdf",
          name: "课程.pdf",
          data_url: "data:application/pdf;base64,JVBERg==",
        }}
        onClose={close}
      />,
    );
    expect(screen.getByRole("dialog", { name: "课程.pdf" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "关闭文件预览" })).toBeTruthy();
    const body = screen
      .getByText("正在准备预览内容…")
      .closest("[data-content-reveal]") as HTMLElement;
    await waitFor(() => expect(pdfEngine.getDocument).toHaveBeenCalledOnce());
    expect(body.getAttribute("data-content-reveal")).toBe("loading");
    fireEvent.click(screen.getByRole("button", { name: "关闭文件预览" }));
    expect(close).toHaveBeenCalledOnce();
    await act(async () => pdf.loaded.resolve(pdf.document));
    await waitFor(() => expect(pdf.page.render).toHaveBeenCalledOnce());
    expect(body.getAttribute("data-content-reveal")).toBe("loading");
    await act(async () => pdf.text.resolve());
    expect(body.getAttribute("data-content-reveal")).toBe("loading");
    await act(async () => pdf.paint.resolve());
    await waitFor(() =>
      expect(body.getAttribute("data-content-reveal")).toBe("ready"),
    );
    expect(screen.queryByText("正在准备预览内容…")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("PDF 解析失败显现真实错误正文，并保留关闭按钮", async () => {
    const pdf = pdfFixture();
    const close = vi.fn();
    render(
      <FilePreviewDialog
        preview={{
          kind: "pdf",
          name: "课程.pdf",
          data_url: "data:application/pdf;base64,JVBERg==",
        }}
        onClose={close}
      />,
    );
    await waitFor(() => expect(pdfEngine.getDocument).toHaveBeenCalledOnce());
    expect(screen.getByText("正在准备预览内容…")).toBeTruthy();
    await act(async () =>
      pdf.loaded.reject(new Error("synthetic invalid pdf")),
    );
    const error = await screen.findByRole("alert");
    expect(error.textContent).toBe(
      "PDF 页面加载失败，请重新打开预览或下载原文件。",
    );
    expect(
      error
        .closest("[data-content-reveal]")
        ?.getAttribute("data-content-reveal"),
    ).toBe("ready");
    expect(screen.queryByText("正在准备预览内容…")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "关闭文件预览" }));
    expect(close).toHaveBeenCalledOnce();
  });

  it("已准备好的文本不等待媒体信号", () => {
    render(
      <FilePreviewDialog
        preview={{ kind: "text", name: "课程.txt", text: "已准备好的正文" }}
        onClose={vi.fn()}
      />,
    );
    const content = screen.getByText("已准备好的正文");
    expect(
      content
        .closest("[data-content-reveal]")
        ?.getAttribute("data-content-reveal"),
    ).toBe("ready");
    expect(screen.queryByText("正在准备预览内容…")).toBeNull();
  });
});
