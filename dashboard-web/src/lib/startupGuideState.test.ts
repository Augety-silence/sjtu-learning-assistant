// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

beforeEach(() => {
  localStorage.clear();
  vi.resetModules();
});
afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("四步引导界面进度迁移", () => {
  it.each(["active", "completed"])(
    "旧%s记录重新进入登录验证，不继承完成",
    async (status) => {
      const state = await import("./startupGuideState");
      localStorage.setItem(
        state.LEGACY_STARTUP_GUIDE_KEY,
        JSON.stringify({ status, step: 7 }),
      );
      expect(state.readStartupGuideState()).toEqual({
        status: "active",
        step: 1,
      });
      expect(
        JSON.parse(localStorage.getItem(state.STARTUP_GUIDE_KEY)!),
      ).toEqual({ status: "active", step: 1 });
    },
  );
  it("旧稍后选择保留，回到新流程第一步", async () => {
    const state = await import("./startupGuideState");
    localStorage.setItem(
      state.LEGACY_STARTUP_GUIDE_KEY,
      JSON.stringify({ status: "later", step: 5 }),
    );
    expect(state.readStartupGuideState()).toEqual({ status: "later", step: 1 });
  });
  it("新暂存进度优先，不被旧完成标记覆盖", async () => {
    const state = await import("./startupGuideState");
    localStorage.setItem(
      state.LEGACY_STARTUP_GUIDE_KEY,
      JSON.stringify({ status: "completed", step: 7 }),
    );
    state.saveStartupGuideState({ status: "later", step: 3 });
    expect(state.readStartupGuideState()).toEqual({ status: "later", step: 3 });
  });
  it("新完成记录仅保存界面状态，不写验证或凭据", async () => {
    const state = await import("./startupGuideState");
    state.saveStartupGuideState({ status: "completed", step: 4 });
    expect(JSON.parse(localStorage.getItem(state.STARTUP_GUIDE_KEY)!)).toEqual({
      status: "completed",
      step: 4,
    });
    expect(state.readStartupGuideState()).toEqual({
      status: "completed",
      step: 4,
    });
  });
  it.each([
    { status: "active", step: 7 },
    { status: "completed", step: 3 },
    { status: "active", step: 0 },
    { status: "unknown", step: 1 },
    { status: "active", step: 1.5 },
    { status: "active", step: "2" },
  ])("拒绝不属于新四步的存储状态 %j", async (value) => {
    const state = await import("./startupGuideState");
    localStorage.setItem(state.STARTUP_GUIDE_KEY, JSON.stringify(value));
    expect(state.readStartupGuideState()).toBeNull();
  });
  it("非法JSON没有完成事实，返回空状态", async () => {
    const state = await import("./startupGuideState");
    localStorage.setItem(state.STARTUP_GUIDE_KEY, "broken");
    expect(state.readStartupGuideState()).toBeNull();
  });
  it("存储读取受限时在当前窗口保留已存进度", async () => {
    const state = await import("./startupGuideState");
    state.saveStartupGuideState({ status: "active", step: 2 });
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(state.readStartupGuideState()).toEqual({
      status: "active",
      step: 2,
    });
  });
});
