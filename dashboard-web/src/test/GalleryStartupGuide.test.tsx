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
  localStorage.clear();
  localStorage.setItem(
    "sjtu.startup-guide.v2",
    JSON.stringify({ status: "later", step: 1 }),
  );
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
  const current = screen.queryByRole("dialog", { name: "首次使用引导" });
  if (current) return current;
  fireEvent.click(
    await screen.findByRole("button", { name: /^(继续)?使用引导$/ }),
  );
  return screen.findByRole("dialog", { name: "首次使用引导" });
}
async function advanceToCanvas() {
  fireEvent.click(
    await screen.findByRole("button", { name: "检查登录与网络" }),
  );
  await waitFor(() =>
    expect(
      (screen.getByRole("button", { name: "下一步" }) as HTMLButtonElement)
        .disabled,
    ).toBe(false),
  );
  fireEvent.click(screen.getByRole("button", { name: "下一步" }));
  return screen.findByRole("region", { name: "Canvas 配置" });
}
async function advanceToAI() {
  await advanceToCanvas();
  fireEvent.click(screen.getByRole("button", { name: "读取并验证课程" }));
  await waitFor(() =>
    expect(
      (screen.getByRole("button", { name: "下一步" }) as HTMLButtonElement)
        .disabled,
    ).toBe(false),
  );
  fireEvent.click(screen.getByRole("button", { name: "下一步" }));
  return expectSchoolCard();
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

describe("Gallery 引导内实际配置组件", () => {
  it("四步引导复用配置组件，步骤返回只保留一处并维持原路由", async () => {
    await renderSettings();
    await openGuide();
    const canvas = await advanceToCanvas();
    expect(within(canvas).getByLabelText("Canvas 令牌")).toBeTruthy();
    expect(
      within(canvas).queryByRole("button", { name: "返回引导" }),
    ).toBeNull();
    expect(screen.getByRole("button", { name: "返回" })).toBeTruthy();
    expect(screen.getByRole("region", { name: "Canvas 配置" })).toBeTruthy();
    expect(screen.getByText("2 / 4")).toBeTruthy();
    expect(window.location.hash).toBe("#/settings");
    expect(window.__SJTU_GALLERY_AUDIT__?.calls).not.toContain(
      "settings_update",
    );
  });
  it("Canvas 官方账户设置在引导内，返回保留令牌草稿", async () => {
    await renderSettings();
    await openGuide();
    const canvas = await advanceToCanvas();
    fireEvent.change(within(canvas).getByLabelText("Canvas 令牌"), {
      target: { value: "gallery-draft-fixture" },
    });
    fireEvent.click(
      within(canvas).getByRole("button", { name: "打开账户设置" }),
    );
    const page = await screen.findByRole("region", {
      name: /Canvas 官方账户设置/,
    });
    await within(page).findByText(
      "https://oc.sjtu.edu.cn/profile/settings#access_tokens_holder",
    );
    expect(
      (screen.getByRole("button", { name: "下一步" }) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
    fireEvent.click(within(page).getByRole("button", { name: "返回配置" }));
    const restored = await screen.findByRole("region", { name: "Canvas 配置" });
    expect(within(restored).getByLabelText("Canvas 令牌")).toHaveProperty(
      "value",
      "gallery-draft-fixture",
    );
    expect(screen.getByText("2 / 4")).toBeTruthy();
    expect(window.location.hash).toBe("#/settings");
  });
  it("学校申请返回保持 AI 配置步骤，不跳出引导", async () => {
    await renderSettings();
    await openGuide();
    const ai = await advanceToAI();
    fireEvent.click(within(ai).getByRole("button", { name: "打开申请" }));
    const page = await screen.findByRole("region", {
      name: /致远一号官方申请/,
    });
    expect(
      (screen.getByRole("button", { name: "下一步" }) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
    fireEvent.click(within(page).getByRole("button", { name: "返回配置" }));
    await expectSchoolCard();
    expect(screen.getByText("3 / 4")).toBeTruthy();
    expect(window.location.hash).toBe("#/settings");
  });
  it("仿真连接检查标明仿真，明确点击后才解锁下一步", async () => {
    await renderSettings();
    await openGuide();
    await waitFor(() =>
      expect(screen.getByText("仿真：等待校园登录检查。")).toBeTruthy(),
    );
    expect(
      (screen.getByRole("button", { name: "下一步" }) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
    await advanceToCanvas();
    expect(screen.getByText("仿真：等待读取课程。")).toBeTruthy();
    expect(
      window.__SJTU_GALLERY_AUDIT__?.calls.filter(
        (action) => action === "onboarding_verify",
      ),
    ).toHaveLength(1);
  });
});
