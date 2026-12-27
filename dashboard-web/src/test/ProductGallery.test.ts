// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { applyThemeMode } from "@/lib/theme";
import { createPreviewBridge } from "@/ui/product/PreviewBridge";
import {
  installPreviewEnvironment,
  previewRouteUrl,
} from "@/ui/product/PreviewEnvironment";
import { ProductPreview } from "@/ui/product/ProductPreview";
import {
  playGalleryStep,
  waitForGalleryReady,
} from "@/ui/product/productGalleryPlayback";
import { galleryScenes } from "@/ui/product/productGalleryScenes";
import { ScheduleGrid } from "@/v2/ScheduleGrid";

beforeEach(() => {
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({
      matches: false,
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
    right: 240,
    bottom: 36,
    left: 0,
    toJSON() {},
  } as DOMRect);
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(() => {
  cleanup();
  document.body.innerHTML = "";
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
describe("逐页实际交互 Gallery", () => {
  it("38个入口都给出明确操作，禁止任意第一个按钮代替功能演示", () => {
    expect(galleryScenes.length).toBeGreaterThanOrEqual(38);
    expect(new Set(galleryScenes.map((s) => s.id)).size).toBe(
      galleryScenes.length,
    );
    for (const scene of galleryScenes) {
      expect(
        scene.steps.some((s) => s.kind === "click" || s.kind === "input"),
      ).toBe(true);
      expect(
        scene.steps.some(
          (s) => s.kind === "explore" || s.kind === "explore-input",
        ),
      ).toBe(false);
      for (const step of scene.steps.filter(
        (s) => s.kind === "click" || s.kind === "input",
      ))
        expect(Boolean(step.selector || step.text)).toBe(true);
    }
  });
  it("观察真实文本不被aria名称盖住，点击仍匹配可访问名称", async () => {
    document.body.innerHTML =
      '<output aria-label="播放状态">播放中 · 1.0 秒</output><button aria-label="开始播放">图标</button>';
    const signal = new AbortController().signal;
    const result = await playGalleryStep(
      document,
      {
        kind: "observe",
        selector: "output",
        text: "播放中",
        label: "实际输出",
      },
      signal,
      () => {},
      0.01,
      20,
    );
    expect(result.status).toBe("passed");
    const clicked = vi.fn();
    document.querySelector("button")!.addEventListener("click", clicked);
    await playGalleryStep(
      document,
      { kind: "click", text: "开始播放", exact: true, label: "操作" },
      signal,
      () => {},
      0.01,
      20,
    );
    expect(clicked).toHaveBeenCalledOnce();
    const missing = await playGalleryStep(
      document,
      {
        kind: "observe",
        selector: "output",
        text: "未发生输出",
        label: "无关正文",
      },
      signal,
      () => {},
      0.01,
      20,
    );
    expect(missing.status).toBe("failed");
  });
  it("空video不能充当播放证据，真实加载和时间推进分别核验", async () => {
    document.body.innerHTML = "<video></video>";
    const video = document.querySelector("video")!;
    const observe = (readiness: "video-loaded" | "video-playing") =>
      playGalleryStep(
        document,
        { kind: "observe", selector: "video", readiness, label: "媒体" },
        new AbortController().signal,
        () => {},
        0.01,
        20,
      );
    expect((await observe("video-loaded")).status).toBe("failed");
    Object.defineProperties(video, {
      readyState: { configurable: true, value: 4 },
      duration: { configurable: true, value: 8 },
      paused: { configurable: true, value: false },
      currentTime: { configurable: true, value: 0 },
    });
    expect((await observe("video-loaded")).status).toBe("passed");
    expect((await observe("video-playing")).status).toBe("failed");
    Object.defineProperty(video, "currentTime", { value: 1 });
    expect((await observe("video-playing")).status).toBe("passed");
  });
  it("PDF分配canvas没有画面时失败，实际像素绘制才可通过", async () => {
    document.body.innerHTML =
      '<div class="pdf-rendered-page"><canvas width="1" height="1"></canvas></div>';
    const context = {
      getImageData: vi.fn(() => ({
        data: new Uint8ClampedArray([0, 0, 0, 0]),
      })),
    };
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(
      context as unknown as CanvasRenderingContext2D,
    );
    const observe = () =>
      playGalleryStep(
        document,
        {
          kind: "observe",
          selector: "canvas",
          readiness: "pdf-painted",
          label: "画面",
        },
        new AbortController().signal,
        () => {},
        0.01,
        20,
      );
    expect((await observe()).status).toBe("failed");
    context.getImageData.mockReturnValue({
      data: new Uint8ClampedArray([10, 10, 10, 255]),
    });
    expect((await observe()).status).toBe("passed");
    document.body.append(
      Object.assign(document.createElement("p"), {
        textContent: "第 1 页渲染失败",
      }),
    );
    expect((await observe()).status).toBe("failed");
  });
  it("知识目录和编译结果使用各自真实标题，不会全局替换为另一夹具按钮", async () => {
    document.body.innerHTML =
      "<button>第1讲：数据库资料.md 秋/数据库/第1讲.md Markdown</button><button>第 1 讲.pptx.md 关系模型</button>";
    const reader = vi.fn(),
      results = vi.fn();
    document.querySelectorAll("button")[0].addEventListener("click", reader);
    document.querySelectorAll("button")[1].addEventListener("click", results);
    const readerStep = galleryScenes
      .find((scene) => scene.id === "fixture-knowledge-reader-audit")!
      .steps.find((step) => step.label === "打开第1讲知识条目")!;
    const resultsStep = galleryScenes
      .find((scene) => scene.id === "fixture-knowledge-results-smoke")!
      .steps.find((step) => step.label === "打开第1讲资料")!;
    await playGalleryStep(
      document,
      readerStep,
      new AbortController().signal,
      () => {},
      0.01,
      20,
    );
    expect(reader).toHaveBeenCalledOnce();
    expect(results).not.toHaveBeenCalled();
    await playGalleryStep(
      document,
      resultsStep,
      new AbortController().signal,
      () => {},
      0.01,
      20,
    );
    expect(results).toHaveBeenCalledOnce();
    expect(reader).toHaveBeenCalledOnce();
  });
  it("缺失的明确控件返回失败，不会误点页面的返回按钮", async () => {
    document.body.innerHTML = "<button>返回学习助手</button>";
    const clicked = vi.fn();
    document.querySelector("button")!.addEventListener("click", clicked);
    const result = await playGalleryStep(
      document,
      { kind: "click", text: "实验报告", label: "打开实验报告" },
      new AbortController().signal,
      () => {},
      0.01,
      20,
    );
    expect(result.status).toBe("failed");
    expect(clicked).not.toHaveBeenCalled();
  });
  it("输入后用实际字段值核验，不把无关文字当成成功输出", async () => {
    document.body.innerHTML =
      '<input aria-label="搜索消息"><p>本周课程消息</p>';
    await playGalleryStep(
      document,
      { kind: "input", selector: "input", value: "课程", label: "输入" },
      new AbortController().signal,
      () => {},
      0.01,
      20,
    );
    const good = await playGalleryStep(
      document,
      { kind: "observe", selector: "input", value: "课程", label: "回读" },
      new AbortController().signal,
      () => {},
      0.01,
      20,
    );
    const bad = await playGalleryStep(
      document,
      { kind: "observe", selector: "input", value: "其他", label: "回读" },
      new AbortController().signal,
      () => {},
      0.01,
      20,
    );
    expect(good.status).toBe("passed");
    expect(bad.status).toBe("failed");
  });
  it("暂停已进入高亮阶段的步骤，不再触发点击", async () => {
    document.body.innerHTML = "<button>打开文档</button>";
    const clicked = vi.fn();
    document.querySelector("button")!.addEventListener("click", clicked);
    const stop = new AbortController();
    const pending = playGalleryStep(
      document,
      { kind: "click", text: "打开文档", label: "打开" },
      stop.signal,
      () => stop.abort(),
      1,
    );
    await expect(pending).rejects.toMatchObject({ name: "AbortError" });
    expect(clicked).not.toHaveBeenCalled();
  });
  it("合成知识库配置满足实际只读MCP对话框契约", async () => {
    const bridge = createPreviewBridge();
    const result = await bridge.invoke<{
      read_only: boolean;
      transport: string;
      args: string[];
      tools: string[];
    }>("knowledge_mcp_config");
    expect(result.data).toMatchObject({
      read_only: true,
      transport: "stdio",
      args: ["--knowledge-mcp-stdio"],
      tools: ["search_compiled_knowledge"],
    });
  });
  it("社区合成列表与主题分页保留来源且没有遗漏或重复", async () => {
    const bridge = createPreviewBridge();
    const first = await bridge.invoke<{
      topics: { topic_id: number }[];
      next_offset: number;
    }>("shuiyuan_list", { limit: 20 });
    const second = await bridge.invoke<{ topics: { topic_id: number }[] }>(
      "shuiyuan_list",
      { offset: first.data!.next_offset, limit: 20 },
    );
    expect(
      [...first.data!.topics, ...second.data!.topics].map((t) => t.topic_id),
    ).toEqual([101, 102, 103]);
    const read = await bridge.invoke<{
      posts: {
        post_id: number;
        url: string;
        author: string;
        created_at: string;
      }[];
      next_offset: number;
    }>("shuiyuan_read", { topic_id: 101 });
    const rest = await bridge.invoke<{
      posts: { post_id: number; url: string }[];
    }>("shuiyuan_read", { topic_id: 101, offset: read.data!.next_offset });
    expect(
      new Set([...read.data!.posts, ...rest.data!.posts].map((p) => p.post_id))
        .size,
    ).toBe(4);
    expect(read.data!.posts[0]).toMatchObject({
      author: "演示同学甲",
      created_at: expect.any(String),
      url: "https://shuiyuan.sjtu.edu.cn/t/101/1",
    });
  });
  it("高数原句走合成社区回复，保留引用、作者、日期与未读范围", async () => {
    const bridge = createPreviewBridge();
    const task = await bridge.invoke<{ task: { id: string } }>(
      "ai_chat_stream_start",
      {
        session_id: bridge.data.aiSessionSummary.id,
        content: "水源关于高数复习的建议",
      },
    );
    vi.spyOn(Date, "now").mockReturnValue(Date.now() + 2000);
    const state = await bridge.invoke<{
      task: {
        result: { chat_result: { assistant_message: { content: string } } };
      };
    }>("ai_task_status", { task_id: task.data!.task.id });
    const reply = state.data!.task.result.chat_result.assistant_message.content;
    expect(reply).toContain("按知识点整理错题");
    expect(reply).toContain("https://shuiyuan.sjtu.edu.cn/t/101");
    expect(reply).toContain("演示同学甲");
    expect(reply).toContain("2026-12-08");
    expect(reply).toContain("其余 2 条");
  });
  it("精确日历页签不会误点上一周导航", async () => {
    document.body.innerHTML = "<button>上一周</button><button>周</button>";
    const clicked = vi.fn();
    document.querySelectorAll("button")[1].addEventListener("click", clicked);
    await playGalleryStep(
      document,
      { kind: "click", text: "周", exact: true, label: "切周" },
      new AbortController().signal,
      () => {},
      0.01,
      20,
    );
    expect(clicked).toHaveBeenCalledOnce();
  });
  it("加载等待从开始可取消，停止后清理定时器", async () => {
    vi.useFakeTimers();
    try {
      const state = new AbortController(),
        ready = vi.fn(() => false);
      const waiting = waitForGalleryReady(ready, state.signal);
      state.abort();
      await expect(waiting).rejects.toMatchObject({ name: "AbortError" });
      const count = ready.mock.calls.length;
      await vi.advanceTimersByTimeAsync(10000);
      expect(ready).toHaveBeenCalledTimes(count);
      expect(vi.getTimerCount()).toBe(0);
    } finally {
      vi.useRealTimers();
    }
  });
  it("about:srcdoc直接设置绝对URL的hash，http查询参数保持原样", () => {
    expect(previewRouteUrl("about:srcdoc", "overview")).toBe(
      "about:srcdoc#/overview",
    );
    expect(previewRouteUrl("about:srcdoc#/messages", "knowledge")).toBe(
      "about:srcdoc#/knowledge",
    );
    expect(
      previewRouteUrl(
        "http://localhost/tests/fixtures/product-page.html?view=messages&gallery=1#/backup",
        "overview",
      ),
    ).toBe(
      "http://localhost/tests/fixtures/product-page.html?view=messages&gallery=1#/overview",
    );
  });
  it("离线资源base不改变Preview历史路由的真实来源，卸载恢复URL", () => {
    const original = window.location.href;
    const base = document.createElement("base");
    base.href = "https://sjtu-gallery.invalid/";
    document.head.append(base);
    let runtime: ReturnType<typeof installPreviewEnvironment> | undefined;
    try {
      runtime = installPreviewEnvironment("overview", "light", "ready");
      expect(window.location.origin).toBe(new URL(original).origin);
      expect(window.location.hash).toBe("#/overview");
      runtime.restore();
      expect(window.location.href).toBe(original);
    } finally {
      runtime?.restore();
      base.remove();
    }
  });
  it("专项Gallery复用内存Storage，移除源夹具键不碰宿主值", async () => {
    const original = window.localStorage;
    original.setItem("sjtu.ai.connection-source", "保留");
    const previous = Object.getOwnPropertyDescriptor(window, "parent");
    const originalBridge = Object.getOwnPropertyDescriptor(window, "pywebview");
    Object.defineProperty(window, "parent", {
      configurable: true,
      value: { __SJTU_GALLERY__: {} },
    });
    try {
      await import("@/ui/product/galleryFixtureEnvironment");
      expect(window.localStorage).not.toBe(original);
      Object.assign(window, { pywebview: { api: { invoke: vi.fn() } } });
      expect(
        Object.getOwnPropertyDescriptor(window, "pywebview")?.writable,
      ).toBe(true);
      window.localStorage.removeItem("sjtu.ai.connection-source");
      expect(original.getItem("sjtu.ai.connection-source")).toBe("保留");
      window.dispatchEvent(new Event("unload"));
      expect(window.localStorage).toBe(original);
      expect(Object.getOwnPropertyDescriptor(window, "pywebview")).toEqual(
        originalBridge,
      );
    } finally {
      window.dispatchEvent(new Event("unload"));
      if (previous) Object.defineProperty(window, "parent", previous);
      original.removeItem("sjtu.ai.connection-source");
    }
  });
  it("立即ready不创建计时器，真正超时返回明确错误", async () => {
    vi.useFakeTimers();
    try {
      await waitForGalleryReady(() => true, new AbortController().signal, 100);
      expect(vi.getTimerCount()).toBe(0);
      const waiting = waitForGalleryReady(
        () => false,
        new AbortController().signal,
        100,
      );
      const assertion = expect(waiting).rejects.toThrow("页面加载超时");
      await vi.advanceTimersByTimeAsync(200);
      await assertion;
      expect(vi.getTimerCount()).toBe(0);
    } finally {
      vi.useRealTimers();
    }
  });

  it("实际React云盘输入更新受控状态，创建后窗口关闭并新增文件夹", async () => {
    render(createElement(ProductPreview, { view: "backup" }));
    await screen.findByRole("grid", { name: "文件列表" });
    await playGalleryStep(
      document,
      { kind: "click", text: "新建文件夹", label: "打开" },
      new AbortController().signal,
      () => {},
      0.05,
      500,
    );
    await playGalleryStep(
      document,
      {
        kind: "input",
        selector: "[role=dialog] input",
        value: "动画验收文件夹",
        label: "输入",
      },
      new AbortController().signal,
      () => {},
      0.05,
      500,
    );
    await playGalleryStep(
      document,
      {
        kind: "click",
        text: "创建",
        scope: "[role=dialog]",
        exact: true,
        label: "创建",
      },
      new AbortController().signal,
      () => {},
      0.05,
      500,
    );
    expect(await screen.findByText("动画验收文件夹")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  it("实际React AI输入提交新增用户消息并返回社区建议", async () => {
    render(createElement(ProductPreview, { view: "ai-chat" }));
    await screen.findByRole("textbox", { name: "输入问题" });
    await playGalleryStep(
      document,
      {
        kind: "input",
        selector: 'textarea[aria-label="输入问题"]',
        value: "水源关于高数复习的建议",
        label: "输入",
      },
      new AbortController().signal,
      () => {},
      0.05,
      500,
    );
    await playGalleryStep(
      document,
      {
        kind: "click",
        selector: 'button[aria-label="发送消息"]',
        label: "发送",
      },
      new AbortController().signal,
      () => {},
      0.05,
      500,
    );
    expect(await screen.findByText("水源关于高数复习的建议")).toBeTruthy();
    expect(
      await screen.findByText(
        /以下为本项目自编合成帖子中的建议/,
        {},
        { timeout: 4000 },
      ),
    ).toBeTruthy();
    expect(
      await screen.findByRole(
        "button",
        { name: "发送消息" },
        { timeout: 4000 },
      ),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "停止本次任务" })).toBeNull();
  });
  it("滚动仿真用实际ScheduleGrid周视图及GMT+8核验，不猜role=grid", async () => {
    const day = new Date(2026, 11, 9);
    render(
      createElement(ScheduleGrid, {
        mode: "week",
        days: [day],
        monthDays: [],
        events: [],
        selected: "2026-12-09",
        onChoose() {},
        onCreate() {},
        onOpen() {},
        onOpenDay() {},
      }),
    );
    const scene = galleryScenes.find(
      (scene) => scene.id === "fixture-scroll-motion-check",
    )!;
    const step = scene.steps[scene.steps.length - 1];
    const result = await playGalleryStep(
      document,
      step,
      new AbortController().signal,
      () => {},
      0.01,
      20,
    );
    expect(result.status).toBe("passed");
    expect(document.querySelector("section[aria-label='周视图']")).toBeTruthy();
  });
  it("深色模式与浅色模式按 themeMode 核验实际切换，旧 aime 兼容归并至浅色", async () => {
    const root = document.documentElement;
    const previousTheme = root.dataset.theme,
      previousMode = root.dataset.themeMode,
      previousScheme = root.style.colorScheme;
    try {
      applyThemeMode("light");
      expect(root.dataset.theme).toBe("light");
      applyThemeMode("dark");
      expect(root.dataset.theme).toBe("dark");
      expect(root.dataset.themeMode).toBe("dark");
      expect(root.style.colorScheme).toBe("dark");
      const scene = galleryScenes.find(
        (scene) => scene.id === "fixture-aime-execution",
      )!;
      const step = scene.steps[scene.steps.length - 1];
      expect(step.selector).toBe(
        "html[data-theme='dark'][data-theme-mode='dark']",
      );
      const result = await playGalleryStep(
        document,
        step,
        new AbortController().signal,
        () => {},
        0.05,
        100,
      );
      expect(result.status).toBe("passed");
    } finally {
      if (previousTheme === undefined) delete root.dataset.theme;
      else root.dataset.theme = previousTheme;
      if (previousMode === undefined) delete root.dataset.themeMode;
      else root.dataset.themeMode = previousMode;
      root.style.colorScheme = previousScheme;
    }
  });
});
