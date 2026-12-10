// @vitest-environment jsdom
import { cleanup, fireEvent, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { invoke } from "@/lib/api";
import type { SettingsStatus } from "@/lib/types";
import { ProductPreview } from "@/ui/product/ProductPreview";
import {
  playGalleryStep,
  waitForGalleryReady,
} from "@/ui/product/productGalleryPlayback";
import { systemGalleryScenes } from "@/ui/product/systemGalleryScenes";

beforeEach(() => {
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
  vi.stubGlobal("__SJTU_LOCAL_RESOURCES__", {
    capturedAt: "2026-12-09",
    source: "测试资源输入",
    errors: [],
    resources: [],
  });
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
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  URL.createObjectURL = vi.fn(() => "blob:gallery-test");
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

it("每个系统演示入口都有输入、实际触发与非空结果步骤", () => {
  expect(new Set(systemGalleryScenes.map((scene) => scene.id)).size).toBe(
    systemGalleryScenes.length,
  );
  for (const scene of systemGalleryScenes) {
    expect(scene.view).toBeDefined();
    expect(
      scene.steps.some((step) => step.kind === "input" && step.value?.trim()),
    ).toBe(true);
    expect(
      scene.steps.some((step) => step.kind === "click" && step.selector),
    ).toBe(true);
    expect(
      scene.steps.some((step) => step.kind === "observe" && step.text?.trim()),
    ).toBe(true);
  }
});

for (const scene of systemGalleryScenes)
  it(scene.name + "逐步操作生产App得到实际结果", async () => {
    render(<ProductPreview view={scene.view} />);
    await waitForGalleryReady(
      () =>
        Boolean(
          document.querySelector(
            "textarea[aria-label='输入问题'],input[aria-label='搜索设置']",
          ),
        ),
      new AbortController().signal,
    );
    const observer = new MutationObserver(() => {
      for (const frame of document.querySelectorAll<HTMLIFrameElement>(
        "iframe.office-render-frame",
      )) {
        const doc = frame.contentDocument;
        if (!doc || frame.dataset.testReady) continue;
        frame.dataset.testReady = "true";
        // jsdom不加载srcdoc；仅补容器，正文仍由实际docx-preview解析。
        doc.body.innerHTML =
          '<div id="renderer-styles"></div><div id="stage"></div><div id="sizing"></div>';
        Object.defineProperty(doc.body, "innerText", {
          configurable: true,
          get() {
            return this.textContent || "";
          },
        });
        vi.spyOn(
          doc.defaultView!.Element.prototype,
          "getBoundingClientRect",
        ).mockReturnValue({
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
        Object.defineProperty(
          doc.defaultView!.Element.prototype,
          "scrollIntoView",
          { configurable: true, value: vi.fn() },
        );
        fireEvent.load(frame);
      }
    });
    observer.observe(document.body, { childList: true, subtree: true });
    try {
      for (const step of scene.steps) {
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
      expect(window.__SJTU_GALLERY_AUDIT__?.unsupported.size).toBe(0);
      if (scene.id === "system-settings-ai") {
        const saved = await invoke<SettingsStatus>("settings_status");
        expect(saved).toMatchObject({
          ai_model: "qwen",
          ai_base_url: "https://models.example.invalid/v1",
          ai_key_saved: true,
          asr_provider: "siliconflow",
          asr_model: "Qwen/Qwen3-ASR-1.7B",
          asr_endpoint:
            "https://speech.example.invalid/v1/audio/transcriptions",
          asr_key_saved: true,
          theme_mode: "light",
        });
        expect(document.documentElement.dataset.theme).toBe("light");
        expect(
          document.querySelector("#config-dialog-title")?.textContent,
        ).toContain("AI 模型");
        expect(
          (
            document.querySelector(
              "#ai-config-source-panel select",
            ) as HTMLSelectElement
          ).value,
        ).toBe("qwen");
        expect(
          (
            document.querySelector(
              "input[aria-label='API Key']",
            ) as HTMLInputElement
          ).value,
        ).toBe("");
        expect(JSON.stringify(saved)).not.toMatch(
          /gallery-(?:ai|speech)-demo-key/,
        );
      }
    } finally {
      observer.disconnect();
    }
  }, 20000);
