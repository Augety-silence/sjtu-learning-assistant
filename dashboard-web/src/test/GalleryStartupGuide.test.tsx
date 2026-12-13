// @vitest-environment jsdom

import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  takeCanvasSetupRequest,
  takeSchoolModelSetupRequest,
} from "@/lib/schoolModelSetup";
import { ProductPreview } from "@/ui/product/ProductPreview";

beforeEach(() => {
  takeCanvasSetupRequest();
  takeSchoolModelSetupRequest();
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
  URL.createObjectURL = vi.fn(() => "blob:gallery-startup-test");
  URL.revokeObjectURL = vi.fn();
});
afterEach(async () => {
  cleanup();
  await Promise.resolve();
  takeCanvasSetupRequest();
  takeSchoolModelSetupRequest();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

async function renderSettings() {
  render(<ProductPreview view="settings" />);
  await screen.findByRole("searchbox", { name: "搜索设置" });
  expect(window.location.hash).toBe("#/settings");
}
async function openGuide() {
  fireEvent.click(
    await screen.findByRole("button", { name: /^(继续)?使用引导$/ }),
  );
  return screen.findByRole("dialog", { name: "首次使用引导" });
}
function advance(count: number) {
  for (let index = 0; index < count; index += 1) {
    fireEvent.click(screen.getByRole("button", { name: "下一步" }));
  }
}
async function expectSchoolCard() {
  const ai = await screen.findByRole("region", { name: "AI 模型 配置" });
  expect(
    within(ai)
      .getByRole("tab", { name: "致远一号" })
      .getAttribute("aria-selected"),
  ).toBe("true");
  expect(within(ai).getByRole("button", { name: "打开申请" })).toBeTruthy();
  expect(within(ai).getByLabelText("致远一号连接")).toBeTruthy();
  return ai;
}

describe("Gallery 设置页内启动引导", () => {
  it("Canvas2、学校AI4、语音5复用真实配置，返回不离开七步引导", async () => {
    await renderSettings();
    await openGuide();
    advance(1);
    const canvas = await screen.findByRole("region", { name: "Canvas 配置" });
    expect(within(canvas).getByLabelText("Canvas 令牌")).toBeTruthy();
    fireEvent.click(within(canvas).getByRole("button", { name: "返回引导" }));
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Canvas 配置" })).toBeNull(),
    );
    advance(2);
    const ai = await expectSchoolCard();
    expect(screen.getByText("4 / 7")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "选择资料目录" })).toBeNull();
    fireEvent.click(within(ai).getByRole("button", { name: "返回引导" }));
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "AI 模型 配置" })).toBeNull(),
    );
    advance(1);
    const speech = await screen.findByRole("region", { name: "语音配置" });
    expect(within(speech).getByRole("tab", { name: "交大转录" })).toBeTruthy();
    expect(screen.getByText("5 / 7")).toBeTruthy();
    fireEvent.click(within(speech).getByRole("button", { name: "返回引导" }));
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "语音配置" })).toBeNull(),
    );
    expect(screen.getByRole("dialog", { name: "首次使用引导" })).toBeTruthy();
    expect(window.location.hash).toBe("#/settings");
    expect(window.__SJTU_GALLERY_AUDIT__?.calls).not.toContain(
      "settings_update",
    );
    expect(window.__SJTU_GALLERY_AUDIT__?.calls).not.toContain(
      "settings_asr_transcribe",
    );
  });
  it("Canvas本机连接显示课程首页，手动账户设置仍进入令牌申请页", async () => {
    await renderSettings();
    await openGuide();
    advance(1);
    const canvas = await screen.findByRole("region", { name: "Canvas 配置" });
    fireEvent.change(within(canvas).getByLabelText("Canvas 令牌"), {
      target: { value: "gallery-draft-fixture" },
    });
    fireEvent.click(
      within(canvas).getByRole("button", { name: "使用本机登录" }),
    );
    const courses = await screen.findByRole("region", {
      name: "2/7 · Canvas 课程",
    });
    await within(courses).findByText("https://oc.sjtu.edu.cn/");
    await within(courses).findByText("请在 Canvas 官方页面登录。");
    expect(screen.queryByText("Canvas 网页已连接。")).toBeNull();
    expect(window.__SJTU_GALLERY_AUDIT__?.calls).not.toContain(
      "campus_web_open",
    );
    expect(window.__SJTU_GALLERY_AUDIT__?.calls).not.toContain(
      "campus_web_navigate",
    );
    fireEvent.click(within(courses).getByRole("button", { name: "返回配置" }));
    const restored = await screen.findByRole("region", { name: "Canvas 配置" });
    expect(within(restored).getByLabelText("Canvas 令牌")).toHaveProperty(
      "value",
      "gallery-draft-fixture",
    );
    fireEvent.click(
      within(restored).getByRole("button", { name: "打开账户设置" }),
    );
    const settings = await screen.findByRole("region", {
      name: "2/7 · Canvas 官方账户设置",
    });
    await within(settings).findByText(
      "https://oc.sjtu.edu.cn/profile/settings",
    );
    expect(window.__SJTU_GALLERY_AUDIT__?.calls).toContain(
      "campus_web_navigate",
    );
    expect(screen.getByText("2 / 7")).toBeTruthy();
    expect(window.location.hash).toBe("#/settings");
  });

  it("学校AI申请在第四步内打开，返回仍保持学校模型页签", async () => {
    await renderSettings();
    await openGuide();
    advance(3);
    const ai = await expectSchoolCard();
    fireEvent.click(within(ai).getByRole("button", { name: "打开申请" }));
    await screen.findByRole("region", { name: "4/7 · 致远一号官方申请" });
    fireEvent.click(screen.getByRole("button", { name: "返回配置" }));
    await expectSchoolCard();
    expect(screen.getByText("4 / 7")).toBeTruthy();
    expect(window.location.hash).toBe("#/settings");
  });
  it("语音官方登录在第五步内打开，Escape回配置，保存前不切换provider或转写", async () => {
    await renderSettings();
    await openGuide();
    advance(4);
    const speech = await screen.findByRole("region", { name: "语音配置" });
    const shortcut = within(speech).queryByRole("button", {
      name: "使用交大转录",
    });
    if (shortcut) fireEvent.click(shortcut);
    fireEvent.click(
      within(speech).getByRole("button", { name: "登录交大转录" }),
    );
    await screen.findByRole("region", { name: "5/7 · 交大转录" });
    fireEvent.keyDown(document, { key: "Escape" });
    await screen.findByRole("button", { name: "保存语音配置" });
    expect(screen.getByText("5 / 7")).toBeTruthy();
    expect(screen.getByRole("dialog", { name: "首次使用引导" })).toBeTruthy();
    expect(window.location.hash).toBe("#/settings");
    expect(window.__SJTU_GALLERY_AUDIT__?.calls).not.toContain(
      "settings_update",
    );
    expect(window.__SJTU_GALLERY_AUDIT__?.calls).not.toContain(
      "settings_asr_transcribe",
    );
  });
});
