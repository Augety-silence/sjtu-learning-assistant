// @vitest-environment jsdom
import { expect, it, vi } from "vitest";

it("真实旧滚动夹具在Gallery委托未覆盖读取，课程目录满足find契约且未知动作失败", async () => {
  vi.stubGlobal("matchMedia", () => ({
    matches: false,
    addListener() {},
    removeListener() {},
    addEventListener() {},
    removeEventListener() {},
  }));
  const parent = Object.getOwnPropertyDescriptor(window, "parent");
  const storage = window.localStorage;
  Object.defineProperty(window, "parent", {
    configurable: true,
    value: { __SJTU_GALLERY__: {} },
  });
  try {
    const { fixtureBridge } = await import("./ScrollMotionFixture");
    const catalog = await fixtureBridge.api.invoke<{ terms: { id: string }[] }>(
      "course_catalog",
    );
    expect(catalog.ok).toBe(true);
    expect(
      catalog.data?.terms.find((term) => term.id === "term-1"),
    ).toMatchObject({ id: "term-1" });
    const usage = await fixtureBridge.api.invoke<{
      periods: Record<string, unknown>;
    }>("provider_usage_summary");
    expect(Object.keys(usage.data!.periods)).toEqual(["today", "week", "all"]);
    const unsupported = await fixtureBridge.api.invoke("not_a_preview_action");
    expect(unsupported.ok).toBe(false);
    expect(window.localStorage).not.toBe(storage);
  } finally {
    window.dispatchEvent(new Event("unload"));
    if (parent) Object.defineProperty(window, "parent", parent);
    vi.unstubAllGlobals();
  }
  expect(window.localStorage).toBe(storage);
});
