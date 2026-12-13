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
  const ai = await screen.findByRole("dialog", { name: "AI 模型 配置" });
  expect(
    within(ai)
      .getByRole("tab", { name: "致远一号" })
      .getAttribute("aria-selected"),
  ).toBe("true");
  expect(within(ai).getByRole("button", { name: "一键打开申请" })).toBeTruthy();
  expect(within(ai).getByLabelText("致远一号连接")).toBeTruthy();
  return ai;
}

describe("Gallery 设置页内启动引导", () => {
  it("同设置路由依次打开Canvas、定位目录、打开学校AI，关闭后从原步骤继续", async () => {
    await renderSettings();
    await openGuide();
    advance(1);
    fireEvent.click(screen.getByRole("button", { name: "连接 Canvas" }));
    const canvas = await screen.findByRole("dialog", { name: "Canvas 配置" });
    expect(within(canvas).getByLabelText("Canvas Access Token")).toBeTruthy();
    expect(window.location.hash).toBe("#/settings");
    fireEvent.click(
      within(canvas).getByRole("button", { name: "关闭配置窗口" }),
    );
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "Canvas 配置" })).toBeNull(),
    );

    await openGuide();
    expect(screen.getByText("2 / 7")).toBeTruthy();
    advance(2);
    fireEvent.click(screen.getByRole("button", { name: "选择资料目录" }));
    await waitFor(() =>
      expect(
        screen
          .getByRole("button", { name: "本地存储" })
          .getAttribute("aria-current"),
      ).toBe("page"),
    );
    expect(screen.getByRole("button", { name: "选择目录" })).toBeTruthy();
    expect(window.location.hash).toBe("#/settings");

    await openGuide();
    expect(screen.getByText("4 / 7")).toBeTruthy();
    advance(1);
    fireEvent.click(screen.getByRole("button", { name: "申请并连接学校模型" }));
    await expectSchoolCard();
    expect(window.location.hash).toBe("#/settings");
    expect(window.__SJTU_GALLERY_AUDIT__?.unsupported.size).toBe(0);
    expect(window.__SJTU_GALLERY_AUDIT__?.calls).not.toContain(
      "credential_save",
    );
    expect(window.__SJTU_GALLERY_AUDIT__?.calls).not.toContain(
      "settings_update",
    );
  });

  it("已在账户分类时选择资料目录仍定位真实本地存储分类", async () => {
    await renderSettings();
    expect(
      screen
        .getByRole("button", { name: "账户与连接" })
        .getAttribute("aria-current"),
    ).toBe("page");
    await openGuide();
    advance(3);
    fireEvent.click(screen.getByRole("button", { name: "选择资料目录" }));
    await waitFor(() =>
      expect(
        screen
          .getByRole("button", { name: "本地存储" })
          .getAttribute("aria-current"),
      ).toBe("page"),
    );
    expect(screen.getByRole("heading", { name: "归档偏好" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "选择目录" })).toBeTruthy();
    expect(window.location.hash).toBe("#/settings");
  });

  it("已在设置时学校AI目标打开真实配置弹窗且选择学校页签", async () => {
    await renderSettings();
    await openGuide();
    advance(4);
    fireEvent.click(screen.getByRole("button", { name: "申请并连接学校模型" }));
    const ai = await expectSchoolCard();
    fireEvent.click(within(ai).getByRole("button", { name: "关闭配置窗口" }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "AI 模型 配置" })).toBeNull(),
    );
    await openGuide();
    expect(screen.getByText("5 / 7")).toBeTruthy();
    expect(window.location.hash).toBe("#/settings");
  });
});
