// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  galleryFrameEvidence,
  galleryHostEvidence,
  ProductGallery,
} from "@/ui/product/ProductGallery";
import * as playback from "@/ui/product/productGalleryPlayback";
import { galleryScenes } from "@/ui/product/productGalleryScenes";

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({
    x: 0,
    y: 0,
    width: 600,
    height: 400,
    top: 0,
    right: 600,
    bottom: 400,
    left: 0,
    toJSON() {},
  } as DOMRect);
  delete window.__SJTU_GALLERY_DOCUMENTS__;
  window.__SJTU_GALLERY_ERRORS__ = [];
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
function measure(doc: Document) {
  vi.spyOn(
    doc.defaultView!.Element.prototype,
    "getBoundingClientRect",
  ).mockReturnValue({
    x: 0,
    y: 0,
    width: 600,
    height: 400,
    top: 0,
    right: 600,
    bottom: 400,
    left: 0,
    toJSON() {},
  } as DOMRect);
}
function child(html: string, css = "body { display: block; }") {
  // 独立 iframe realm 才具备真实 computed style。
  const frame = document.createElement("iframe");
  document.body.append(frame);
  const framed = frame.contentDocument!;
  framed.documentElement.dataset.uiRelease = "2";
  framed.head.innerHTML = "<style>" + css + "</style>";
  framed.body.innerHTML = html;
  measure(framed);
  return framed;
}
it("根入口在解析器丢失HTML属性后仍启用实际宿主样式", async () => {
  const previous = document.documentElement.dataset.uiRelease;
  delete document.documentElement.dataset.uiRelease;
  try {
    vi.resetModules();
    await import("@/ui/product/ProductGallery");
    expect(document.documentElement.dataset.uiRelease).toBe("2");
  } finally {
    if (previous === undefined)
      delete document.documentElement.dataset.uiRelease;
    else document.documentElement.dataset.uiRelease = previous;
  }
});
it("宿主证据同时采集布局、尺寸、样式标记与外层错误", () => {
  document.documentElement.dataset.uiRelease = "2";
  const style = document.createElement("style");
  style.textContent = ".gallery-layout{display:grid}.gallery{padding:28px}";
  document.head.append(style);
  try {
    render(<ProductGallery />);
    window.__SJTU_GALLERY_ERRORS__!.push("宿主错误");
    const host = galleryHostEvidence(document);
    expect(host.release).toBe("2");
    expect(host.layoutDisplay).toBe("grid");
    expect(host.padding).toBe("28px");
    expect(host.width).toBe(600);
    expect(host.errors).toContain("宿主错误");
  } finally {
    style.remove();
  }
});
it("只有真实可见子页且样式启用才算启动成功", () => {
  const doc = child("<main>邮件正文</main>", "main{display:none}");
  expect(galleryFrameEvidence(doc).ready).toBe(false);
  doc.querySelector("style")!.textContent = "main{display:block}";
  expect(galleryFrameEvidence(doc).ready).toBe(true);
  delete doc.documentElement.dataset.uiRelease;
  expect(galleryFrameEvidence(doc).ready).toBe(false);
  doc.documentElement.dataset.uiRelease = "2";
  doc.body.innerHTML = '<script>console.log("不是页面内容")</script>';
  expect(galleryFrameEvidence(doc).ready).toBe(false);
});
it("嵌套子页仍空白时不能把父页标题当成全部启动成功", () => {
  const doc = child(
    '<h1>宽窗口夹具</h1><iframe title="实际应用" data-gallery-document="app.html"></iframe>',
  );
  expect(galleryFrameEvidence(doc).ready).toBe(false);
  const nested = doc.querySelector("iframe")!.contentDocument!;
  nested.documentElement.dataset.uiRelease = "2";
  nested.head.innerHTML = "<style>main{display:block}</style>";
  nested.body.innerHTML = "<main>本周课程讨论安排</main>";
  measure(nested);
  expect(galleryFrameEvidence(doc).ready).toBe(true);
  nested.defaultView!.__SJTU_GALLERY_ERRORS__ = ["实际应用模块加载失败"];
  expect(galleryFrameEvidence(doc).error).toContain("实际应用模块加载失败");
});
it("onLoad空白页不能启用自动演示，超时明确显示来源和重播", async () => {
  render(<ProductGallery />);
  fireEvent.load(screen.getByTitle("学习概览 · 实际交互"));
  expect(
    (screen.getByRole("button", { name: /自动演示/ }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  await act(() => vi.advanceTimersByTimeAsync(10100));
  expect(screen.getByRole("alert").textContent).toContain("页面加载超时");
  expect(screen.getByRole("alert").textContent).toContain(
    "tests/fixtures/product-page.html",
  );
  expect(screen.getByRole("button", { name: "重置" })).toBeTruthy();
});
it("缺失离线文档立即可见失败，不保持无期限加载", async () => {
  window.__SJTU_GALLERY_DOCUMENTS__ = {};
  render(<ProductGallery />);
  await act(() => vi.advanceTimersByTimeAsync(1));
  expect(screen.getByRole("alert").textContent).toContain("离线页面缺失");
  expect(document.querySelector(".gallery-frame")).toBeNull();
});
it("切页取消旧启动检测，晚到加载事件不改变新页面状态", async () => {
  render(<ProductGallery />);
  const previousFrame = screen.getByTitle("学习概览 · 实际交互");
  fireEvent.click(screen.getByRole("button", { name: /界面边界与快捷操作/ }));
  fireEvent.load(previousFrame);
  expect(
    (screen.getByRole("button", { name: /自动演示/ }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  await act(() => vi.advanceTimersByTimeAsync(10100));
  expect(screen.getByRole("alert").textContent).toContain("ui-hardening.html");
  expect(screen.getByRole("alert").textContent).not.toContain(
    "product-page.html",
  );
});

function withFileOrigin() {
  const browserWindow = window;
  vi.stubGlobal(
    "window",
    new Proxy(browserWindow, {
      get(target, key) {
        if (key === "location") return { protocol: "file:" };
        return Reflect.get(target, key, target);
      },
    }),
  );
}
it("file离线承载直接使用srcdoc继承宿主来源，模块地址和场景不丢失", () => {
  const create = vi.fn(() => "blob:null/opaque-child");
  vi.stubGlobal(
    "URL",
    class extends URL {
      static createObjectURL = create;
      static revokeObjectURL = vi.fn();
    },
  );
  const scene = galleryScenes[0];
  window.__SJTU_GALLERY_DOCUMENTS__ = {
    [scene.path]:
      '<html><head><script type="module" src="blob:null/module"></script></head><body><main>合成内容</main></body></html>',
  };
  withFileOrigin();
  render(<ProductGallery />);
  const frame = screen.getByTitle("学习概览 · 实际交互") as HTMLIFrameElement;
  expect(frame.hasAttribute("src")).toBe(false);
  expect(frame.srcdoc).toContain("blob:null/module");
  expect(frame.srcdoc).toContain('"view":"overview"');
  expect(create).not.toHaveBeenCalled();
});
it("失败提示和重试直接在预览stage内，不需要越过900px空白查找", async () => {
  render(<ProductGallery />);
  await act(() => vi.advanceTimersByTimeAsync(10100));
  const failure = screen.getByRole("alert");
  expect(failure.closest(".gallery-stage")).not.toBeNull();
  expect(
    within(failure).getByRole("button", { name: "重新打开当前页面" }),
  ).toBeTruthy();
});
it("跨来源读取在轮询后才抛错时仍被捕获，stage反馈不误报成功", async () => {
  render(<ProductGallery />);
  const frame = screen.getByTitle("学习概览 · 实际交互") as HTMLIFrameElement;
  Object.defineProperty(frame, "contentDocument", {
    configurable: true,
    get() {
      throw new DOMException("Blocked opaque origin", "SecurityError");
    },
  });
  await act(() => vi.advanceTimersByTimeAsync(100));
  expect(
    (screen.getByRole("button", { name: /自动演示/ }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  expect(screen.getByRole("alert").closest(".gallery-stage")).not.toBeNull();
  expect(screen.getByRole("alert").textContent).toContain("来源");
  expect(() => window.__SJTU_GALLERY__!.snapshot()).not.toThrow();
});

it("file同页重播会取消旧启动超时，卸载后释放全部轮询", async () => {
  const scene = galleryScenes[0];
  window.__SJTU_GALLERY_DOCUMENTS__ = {
    [scene.path]:
      "<html><head></head><body><main>合成内容</main></body></html>",
  };
  withFileOrigin();
  const view = render(<ProductGallery />);
  await act(() => vi.advanceTimersByTimeAsync(10100));
  const failure = screen.getByRole("alert");
  const original = screen.getByTitle("学习概览 · 实际交互");
  fireEvent.click(
    within(failure).getByRole("button", { name: "重新打开当前页面" }),
  );
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByTitle("学习概览 · 实际交互")).not.toBe(original);
  await act(() => vi.advanceTimersByTimeAsync(80));
  expect(screen.queryByRole("alert")).toBeNull();
  view.unmount();
  expect(vi.getTimerCount()).toBe(0);
});

it("全部新增功能类别和原有入口都在实际目录可点击", () => {
  render(<ProductGallery />);
  const nav = screen.getByRole("complementary", { name: "演示目录" });
  for (const scene of galleryScenes)
    expect(
      within(nav).getByText(scene.name, { exact: true }).closest("button"),
    ).toBeTruthy();
});

it("定位与点击波纹显示时不绘制粘在控件上的矩形框，暂停仍清理反馈", async () => {
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  const { ProductGallery: LiveGallery } = await import(
    "@/ui/product/ProductGallery"
  );
  const playback = await import("@/ui/product/productGalleryPlayback");
  const motion = await import("@/ui/product/galleryPointerMotion");
  const doc = child("<main>本周课程讨论安排<button>打开正文</button></main>");
  Object.defineProperty(doc.body, "innerText", {
    configurable: true,
    get() {
      return this.textContent || "";
    },
  });
  vi.spyOn(
    HTMLIFrameElement.prototype,
    "contentDocument",
    "get",
  ).mockReturnValue(doc);
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({
      matches: false,
      addEventListener() {},
      removeEventListener() {},
    })),
  );
  const move = vi.spyOn(motion, "moveGalleryPointer").mockResolvedValue();
  vi.spyOn(playback, "playGalleryStep").mockImplementation(
    async (document, step, signal, position) => {
      await position(document.querySelector("button"));
      await new Promise<void>((resolve) => {
        if (signal.aborted) resolve();
        else signal.addEventListener("abort", () => resolve(), { once: true });
      });
      return { label: step.label, status: "passed", detail: "定位测试" };
    },
  );
  render(<LiveGallery />);
  await act(() => vi.advanceTimersByTimeAsync(100));
  expect(
    (window.__SJTU_GALLERY__!.snapshot() as { ready: boolean }).ready,
  ).toBe(true);
  let task: Promise<unknown> | undefined;
  await act(async () => {
    task = window.__SJTU_GALLERY__!.run();
    await vi.advanceTimersByTimeAsync(600);
  });
  expect(move).toHaveBeenCalled();
  expect(document.querySelector(".gallery-moving-pointer")).toBeTruthy();
  expect(document.querySelector(".gallery-pointer")).toBeNull();
  act(() => doc.querySelector<HTMLButtonElement>("button")!.click());
  expect(document.querySelector(".gallery-click-pulse")).toBeTruthy();
  expect(document.querySelector(".gallery-pointer")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "暂停" }));
  await task;
  expect(document.querySelector(".gallery-click-pulse")).toBeNull();
  expect(
    (document.querySelector(".gallery-moving-pointer") as HTMLElement).style
      .opacity,
  ).toBe("0");
});

it("同页重开空白load不提前定位，实际内容load后才进入预览区域", async () => {
  const blank = child("");
  const complete = child("<main>本周课程讨论安排</main>");
  let currentDocument = blank;
  vi.spyOn(
    HTMLIFrameElement.prototype,
    "contentDocument",
    "get",
  ).mockImplementation(() => currentDocument);
  const previous = Object.getOwnPropertyDescriptor(
    Element.prototype,
    "scrollIntoView",
  );
  const scroll = vi.fn();
  Object.defineProperty(Element.prototype, "scrollIntoView", {
    configurable: true,
    value: scroll,
  });
  try {
    render(<ProductGallery />);
    const nav = screen.getByRole("complementary", { name: "演示目录" });
    fireEvent.click(
      within(nav).getByText("学习概览", { exact: true }).closest("button")!,
    );
    const frame = screen.getByTitle("学习概览 · 实际交互");
    fireEvent.load(frame);
    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(scroll).not.toHaveBeenCalled();
    currentDocument = complete;
    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(
      (window.__SJTU_GALLERY__!.snapshot() as { ready: boolean }).ready,
    ).toBe(true);
    expect(scroll).not.toHaveBeenCalled();
    fireEvent.load(frame);
    await act(() => vi.advanceTimersByTimeAsync(40));
    expect(scroll).toHaveBeenCalledOnce();
    expect(scroll).toHaveBeenCalledWith({
      block: "start",
      behavior: "instant",
    });
  } finally {
    if (previous)
      Object.defineProperty(Element.prototype, "scrollIntoView", previous);
    else
      delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
  }
});

it("滚动展示选择可关闭自动定位，普通目录重新选择仍定位", async () => {
  const doc = child("<main>本周课程讨论安排</main>");
  vi.spyOn(
    HTMLIFrameElement.prototype,
    "contentDocument",
    "get",
  ).mockReturnValue(doc);
  const previous = Object.getOwnPropertyDescriptor(
    Element.prototype,
    "scrollIntoView",
  );
  const scroll = vi.fn();
  Object.defineProperty(Element.prototype, "scrollIntoView", {
    configurable: true,
    value: scroll,
  });
  try {
    render(<ProductGallery />);
    act(() =>
      window.__SJTU_GALLERY__!.select("product-overview", { reveal: false }),
    );
    let frame = screen.getByTitle("学习概览 · 实际交互");
    fireEvent.load(frame);
    await act(() => vi.advanceTimersByTimeAsync(150));
    expect(
      (window.__SJTU_GALLERY__!.snapshot() as { ready: boolean }).ready,
    ).toBe(true);
    expect(scroll).not.toHaveBeenCalled();
    act(() => window.__SJTU_GALLERY__!.select("product-overview"));
    frame = screen.getByTitle("学习概览 · 实际交互");
    fireEvent.load(frame);
    await act(() => vi.advanceTimersByTimeAsync(150));
    await act(() => vi.advanceTimersByTimeAsync(40));
    expect(scroll).toHaveBeenCalledOnce();
  } finally {
    if (previous)
      Object.defineProperty(Element.prototype, "scrollIntoView", previous);
    else
      delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
  }
});

it("按步骤计划仅执行增量流程，不触发排除的正文搜索", async () => {
  const scene = galleryScenes[0];
  vi.stubGlobal("matchMedia", () => ({ matches: true }));
  const before = scene.steps;
  scene.steps = [
    { kind: "click", label: "打开资料", selector: "#open" },
    { kind: "input", label: "重复搜索", selector: "#search", value: "关键词" },
    { kind: "click", label: "阅读结果", selector: "#read" },
  ];
  const execute = vi
    .spyOn(playback, "playGalleryStep")
    .mockImplementation(async (_doc, step) => ({
      label: step.label,
      status: "passed",
      detail: "实际选择步骤",
    }));
  vi.spyOn(playback, "waitForGalleryReady").mockResolvedValue();
  try {
    render(<ProductGallery />);
    const frame = document.querySelector(
      "iframe.gallery-frame",
    ) as HTMLIFrameElement;
    const doc = child("<main>资料内容</main>");
    Object.defineProperty(frame, "contentDocument", {
      configurable: true,
      get: () => doc,
    });
    fireEvent.load(frame);
    const run = window.__SJTU_GALLERY__!.run as (
      id: string,
      speed: number,
      options: { stepIndices: number[] },
    ) => Promise<playback.StepEvidence[]>;
    let rows: playback.StepEvidence[] = [];
    await act(async () => {
      rows = await run(scene.id, 1, { stepIndices: [0, 2] });
    });
    expect(execute.mock.calls.map((call) => call[1].label)).toEqual([
      "打开资料",
      "阅读结果",
    ]);
    expect(rows.map((row) => row.label)).toEqual(["打开资料", "阅读结果"]);
    expect(scene.steps).toHaveLength(3);
  } finally {
    scene.steps = before;
  }
});
it("无效步骤计划在执行前给出失败，避免重复点击", async () => {
  vi.stubGlobal("matchMedia", () => ({ matches: true }));
  const execute = vi
    .spyOn(playback, "playGalleryStep")
    .mockResolvedValue({ label: "步骤", status: "passed", detail: "结果" });
  vi.spyOn(playback, "waitForGalleryReady").mockResolvedValue();
  render(<ProductGallery />);
  const frame = document.querySelector(
    "iframe.gallery-frame",
  ) as HTMLIFrameElement;
  const doc = child("<main>课程</main>");
  Object.defineProperty(frame, "contentDocument", {
    configurable: true,
    get: () => doc,
  });
  fireEvent.load(frame);
  const run = window.__SJTU_GALLERY__!.run as (
    id: string,
    speed: number,
    options: { stepIndices: number[] },
  ) => Promise<playback.StepEvidence[]>;
  let rows: playback.StepEvidence[] = [];
  await act(async () => {
    rows = await run(galleryScenes[0].id, 1, { stepIndices: [0, 0] });
  });
  expect(execute).not.toHaveBeenCalled();
  expect(rows[0].status).toBe("failed");
  expect(rows[0].detail).toContain("步骤");
});
