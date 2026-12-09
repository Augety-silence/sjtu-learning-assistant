// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createPreviewBridge } from "@/ui/product/PreviewBridge";
import { ProductPreview } from "@/ui/product/ProductPreview";
import {
  playGalleryStep,
  waitForGalleryReady,
} from "@/ui/product/productGalleryPlayback";
import {
  galleryScenes,
  withLocalGallerySteps,
} from "@/ui/product/productGalleryScenes";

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
  vi.useRealTimers();
});
const play = (step: Parameters<typeof playGalleryStep>[1]) =>
  playGalleryStep(
    document,
    step,
    new AbortController().signal,
    () => {},
    0.01,
    20,
  );

describe("交互闭环与取消回归", () => {
  it("清空搜索字段必须保持空值并实际派发输入", async () => {
    document.body.innerHTML = '<input value="高数">';
    const input = document.querySelector("input")!;
    const changed = vi.fn();
    input.addEventListener("input", changed);
    await play({
      kind: "input",
      selector: "input",
      value: "",
      label: "清空搜索",
    });
    expect(input.value).toBe("");
    expect(changed).toHaveBeenCalledOnce();
  });
  it("回读空值不能把非空搜索误判为成功", async () => {
    document.body.innerHTML = '<input value="高数">';
    expect(
      (
        await play({
          kind: "observe",
          selector: "input",
          value: "",
          label: "检查已清空",
        })
      ).status,
    ).toBe("failed");
  });
  it("禁用的停止按钮仍然是存在的内容，不能判成窗口已关闭", async () => {
    document.body.innerHTML =
      '<button disabled aria-label="正在停止本次任务">停止中</button>';
    expect(
      (
        await play({
          kind: "observe",
          selector: "button",
          absent: true,
          label: "检查停止按钮消失",
        })
      ).status,
    ).toBe("failed");
    expect(
      (
        await play({
          kind: "observe",
          selector: "button",
          text: "停止中",
          label: "检查停止反馈",
        })
      ).status,
    ).toBe("passed");
  });
  it("取消发生在高亮之后时清掉特效且不点击", async () => {
    document.body.innerHTML = "<button>打开主题</button>";
    const clicked = vi.fn();
    document.querySelector("button")!.addEventListener("click", clicked);
    const controller = new AbortController();
    const highlight = vi.fn((element: Element | null) => {
      if (element) controller.abort();
    });
    await expect(
      playGalleryStep(
        document,
        { kind: "click", text: "打开主题", label: "打开" },
        controller.signal,
        highlight,
      ),
    ).rejects.toMatchObject({ name: "AbortError" });
    expect(clicked).not.toHaveBeenCalled();
    expect(highlight).toHaveBeenLastCalledWith(null);
  });
  it("不存在的明确文字控件允许给出消失结果，无须在全页重新找到该文字", async () => {
    document.body.innerHTML = "<p>已回到列表</p>";
    expect(
      (
        await play({
          kind: "observe",
          selector: "button",
          text: "停止中",
          absent: true,
          label: "停止已完成",
        })
      ).status,
    ).toBe("passed");
  });
  it("等待中的读取异常会立即结束并移除取消监听", async () => {
    vi.useFakeTimers();
    const controller = new AbortController();
    const remove = vi.spyOn(controller.signal, "removeEventListener");
    const problem = new Error("来源不可读取");
    await expect(
      waitForGalleryReady(() => {
        throw problem;
      }, controller.signal),
    ).rejects.toBe(problem);
    expect(remove).toHaveBeenCalledWith("abort", expect.any(Function));
    expect(vi.getTimerCount()).toBe(0);
  });
});

describe("来源跳转与再次提问", () => {
  it("原始来源在演示内呈现可见 URL 和仿真标记，关闭后不残留", async () => {
    document.body.innerHTML = '<div class="campus-login-viewport"></div>';
    const bridge = createPreviewBridge();
    const opened = await bridge.invoke("campus_web_open", {
      site: "community",
      profile: "default",
      url: "https://shuiyuan.sjtu.edu.cn/t/101/1",
    });
    expect(opened.ok).toBe(true);
    const mounted = await bridge.invoke("campus_web_mount", {
      site: "community",
      profile: "default",
      visible: true,
    });
    expect(mounted.ok).toBe(true);
    expect(
      document.querySelector(".preview-campus-document")?.textContent,
    ).toContain("https://shuiyuan.sjtu.edu.cn/t/101/1");
    expect(
      document.querySelector(".preview-campus-document")?.textContent,
    ).toContain("仿真");
    await bridge.invoke("campus_web_mount", {
      site: "community",
      profile: "default",
      visible: false,
    });
    expect(document.querySelector(".preview-campus-document")).toBeNull();
  });
  it("演示来源校验拒绝非校园地址而保留上次有效来源", async () => {
    const bridge = createPreviewBridge();
    await bridge.invoke("campus_web_open", {
      site: "community",
      profile: "default",
      url: "https://shuiyuan.sjtu.edu.cn/t/101",
    });
    const result = await bridge.invoke("campus_web_navigate", {
      site: "community",
      profile: "default",
      action: "url",
      url: "https://shuiyuan.sjtu.edu.cn.evil.invalid/",
    });
    expect(result.ok).toBe(false);
    const status = await bridge.invoke<{ states: { url: string }[] }>(
      "campus_web_status",
    );
    expect(status.data!.states[0].url).toBe(
      "https://shuiyuan.sjtu.edu.cn/t/101",
    );
  });
  it("仿真后退与前进回读实际来源，不改变真实浏览器", async () => {
    const bridge = createPreviewBridge();
    await bridge.invoke("campus_web_open", {
      site: "community",
      profile: "default",
      url: "https://shuiyuan.sjtu.edu.cn/t/101",
    });
    await bridge.invoke("campus_web_navigate", {
      site: "community",
      profile: "default",
      action: "url",
      url: "https://shuiyuan.sjtu.edu.cn/t/102",
    });
    await bridge.invoke("campus_web_navigate", {
      site: "community",
      profile: "default",
      action: "back",
    });
    const back = await bridge.invoke<{ states: { url: string }[] }>(
      "campus_web_status",
    );
    expect(back.data!.states[0].url).toBe("https://shuiyuan.sjtu.edu.cn/t/101");
    await bridge.invoke("campus_web_navigate", {
      site: "community",
      profile: "default",
      action: "forward",
    });
    const forward = await bridge.invoke<{ states: { url: string }[] }>(
      "campus_web_status",
    );
    expect(forward.data!.states[0].url).toBe(
      "https://shuiyuan.sjtu.edu.cn/t/102",
    );
  });
  it("实际 AI 页面生成、停止、再次提问全流程可见且全部步骤通过", async () => {
    render(createElement(ProductPreview, { view: "ai-chat" }));
    await screen.findByRole("textbox", { name: "输入问题" });
    const scene = galleryScenes.find(
      (entry) => entry.id === "product-ai-chat",
    )!;
    for (const step of scene.steps) {
      const result = await playGalleryStep(
        document,
        step,
        new AbortController().signal,
        () => {},
        0.05,
        3000,
      );
      expect(result.status, step.label + ": " + result.detail).toBe("passed");
    }
    expect(document.body.textContent).toContain(
      "以下为本项目自编合成帖子中的建议",
    );
  });
  it("实际社区阅读返回、空结果和清空恢复均不保留旧列表", async () => {
    const scene = galleryScenes.find(
      (entry) => entry.id === "product-campus-web",
    )!;
    render(createElement(ProductPreview, { view: scene.view }));
    await screen.findByText("本周课程讨论安排");
    for (const step of scene.steps) {
      const result = await playGalleryStep(
        document,
        step,
        new AbortController().signal,
        () => {},
        0.05,
        1000,
      );
      expect(result.status, step.label + ": " + result.detail).toBe("passed");
    }
  });
});

it("有本机节选时才启用真实标题流程，空节选保持38入口", () => {
  expect(withLocalGallerySteps(galleryScenes, null)).toBe(galleryScenes);
  const excerpts = {
    capturedAt: "2026-12-09T08:00:00Z",
    source: "本机缓存",
    profile: "2.1",
    scope: "标题节选",
    counts: { courses: 1, assignments: 1, files: 1, emails: 0 },
    courses: [{ source_id: "local-test", name: "缓存课程", term_name: null }],
    assignments: [
      {
        name: "缓存作业",
        due_at: null,
        submission_state: null,
        course: "缓存课程",
      },
    ],
    files: [
      {
        name: "缓存资料.pdf",
        size: 32,
        download_status: "downloaded",
        course: "缓存课程",
      },
    ],
    announcements: [{ title: "缓存公告", posted_at: null, course: "缓存课程" }],
  };
  const configured = withLocalGallerySteps(galleryScenes, excerpts);
  expect(configured).toHaveLength(galleryScenes.length);
  expect(
    configured
      .find((entry) => entry.id === "product-messages")!
      .steps.some((step) => step.value === "缓存公告"),
  ).toBe(true);
  expect(
    configured
      .find((entry) => entry.id === "product-assignments")!
      .steps.some((step) => step.text === "缓存作业"),
  ).toBe(true);
  expect(
    configured
      .find((entry) => entry.id === "product-materials")!
      .steps.some((step) => step.text === "缓存资料.pdf"),
  ).toBe(true);
});

describe("操作前后实际证据", () => {
  it("输入记录旧值和新值，并区分重复输入", async () => {
    document.body.innerHTML = '<input value="高数">';
    const result = await play({
      kind: "input",
      selector: "input",
      value: "课程",
      label: "输入关键词",
    });
    expect(result.before).toContain("高数");
    expect(result.after).toContain("课程");
    expect(result.changed).toBe(true);
    const repeated = await play({
      kind: "input",
      selector: "input",
      value: "课程",
      label: "重复输入",
    });
    expect(repeated.changed).toBe(false);
  });
  it("点击保存实际内容变化，未变化时明确继续观察", async () => {
    document.body.innerHTML =
      "<button>读取主题</button><output>等待操作</output>";
    const button = document.querySelector("button")!;
    button.addEventListener(
      "click",
      () => {
        document.querySelector("output")!.textContent = "主题正文已呈现";
      },
      { once: true },
    );
    const first = await play({
      kind: "click",
      text: "读取主题",
      label: "读取",
    });
    expect(first.before).toContain("等待操作");
    expect(first.after).toContain("主题正文已呈现");
    expect(first.before!.length).toBeLessThanOrEqual(160);
    expect(first.after!.length).toBeLessThanOrEqual(160);
    const repeated = await play({
      kind: "click",
      text: "读取主题",
      label: "重复读取",
    });
    expect(repeated.changed).toBe(false);
    expect(repeated.detail).toContain("继续观察");
    const observed = await play({
      kind: "observe",
      selector: "output",
      text: "主题正文",
      label: "实际结果",
    });
    expect(observed.after).toContain("主题正文已呈现");
  });
});

it("读取本机资料后从生产面包屑返回根，再进入原课件流程", async () => {
  const excerpts = {
    capturedAt: "2026-12-09T08:00:00Z",
    source: "本机缓存",
    profile: "2.1",
    scope: "标题节选",
    counts: { courses: 1, assignments: 0, files: 1, emails: 0 },
    courses: [{ source_id: "local-test", name: "缓存课程", term_name: null }],
    assignments: [],
    files: [
      {
        name: "缓存资料.pdf",
        size: 32,
        download_status: "downloaded",
        course: "缓存课程",
      },
    ],
    announcements: [],
  };
  window.__SJTU_LOCAL_EXCERPTS__ = excerpts;
  try {
    render(createElement(ProductPreview, { view: "materials" }));
    await screen.findByRole("tree", { name: "资料目录" });
    const scene = withLocalGallerySteps(galleryScenes, excerpts).find(
      (entry) => entry.id === "product-materials",
    )!;
    for (const step of scene.steps) {
      if (step.label === "查看PDF文件") break;
      const result = await playGalleryStep(
        document,
        step,
        new AbortController().signal,
        () => {},
        0.01,
        700,
      );
      expect(result.status, step.label + ": " + result.detail).toBe("passed");
    }
    expect(
      document.querySelector(".v2-file-breadcrumb")?.textContent,
    ).toContain("文本分析与大模型");
    expect(
      document.querySelector(".v2-file-breadcrumb")?.textContent,
    ).toContain("课件");
  } finally {
    delete window.__SJTU_LOCAL_EXCERPTS__;
  }
});
