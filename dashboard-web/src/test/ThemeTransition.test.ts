// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

let applyThemeMode: typeof import("@/ui/lib/theme").applyThemeMode;
let dark: {
  matches: boolean;
  addEventListener: ReturnType<typeof vi.fn>;
  removeEventListener: ReturnType<typeof vi.fn>;
};
let reduced: { matches: boolean };
let listeners: Set<() => void>;
let cleanups: (() => void)[];

beforeEach(async () => {
  vi.resetModules();
  vi.useFakeTimers();
  cleanups = [];
  listeners = new Set();
  dark = {
    matches: false,
    addEventListener: vi.fn((_type: string, listener: () => void) =>
      listeners.add(listener),
    ),
    removeEventListener: vi.fn((_type: string, listener: () => void) =>
      listeners.delete(listener),
    ),
  };
  reduced = { matches: false };
  vi.stubGlobal(
    "matchMedia",
    (query: string) =>
      (query.includes("reduced-motion")
        ? reduced
        : dark) as unknown as MediaQueryList,
  );
  const root = document.documentElement;
  delete root.dataset.theme;
  delete root.dataset.themeMode;
  delete root.dataset.themeTransition;
  ({ applyThemeMode } = await import("@/ui/lib/theme"));
});
afterEach(async () => {
  for (const cleanup of cleanups) cleanup();
  await Promise.resolve();
  vi.clearAllTimers();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  const root = document.documentElement;
  delete root.dataset.theme;
  delete root.dataset.themeMode;
  delete root.dataset.themeTransition;
  root.style.colorScheme = "";
});
const useTheme = (mode: Parameters<typeof applyThemeMode>[0]) => {
  const cleanup = applyThemeMode(mode);
  cleanups.push(cleanup);
  return cleanup;
};

describe("主题切换的自然颜色过渡", () => {
  it("首次加载直接应用保存的深色，初始化不产生过渡或延迟", () => {
    useTheme("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(document.documentElement.style.colorScheme).toBe("dark");
    expect(document.documentElement.dataset.themeTransition).toBeUndefined();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("用户切换立即更新目标主题，300ms后自然移除过渡标记", () => {
    const initial = useTheme("light");
    initial();
    useTheme("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(document.documentElement.dataset.themeTransition).toBe("true");
    vi.advanceTimersByTime(299);
    expect(document.documentElement.dataset.themeTransition).toBe("true");
    vi.advanceTimersByTime(1);
    expect(document.documentElement.dataset.themeTransition).toBeUndefined();
  });

  it("快速反向切换不中断过渡，旧effect清理不移除当前主题标记", async () => {
    useTheme("light")();
    const previous = useTheme("dark");
    vi.advanceTimersByTime(100);
    previous();
    useTheme("light");
    await Promise.resolve();
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(document.documentElement.dataset.themeTransition).toBe("true");
    vi.advanceTimersByTime(200);
    expect(document.documentElement.dataset.themeTransition).toBe("true");
    vi.advanceTimersByTime(100);
    expect(document.documentElement.dataset.themeTransition).toBeUndefined();
    expect(document.documentElement.dataset.theme).toBe("light");
  });

  it("减少动态效果时仍即时完成主题切换，不创建颜色过渡", () => {
    useTheme("light")();
    reduced.matches = true;
    useTheme("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(document.documentElement.dataset.themeTransition).toBeUndefined();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("跟随系统的后续变化可以过渡，卸载后旧媒体回调不能改写主题", async () => {
    const cleanup = useTheme("system");
    const stale = [...listeners][0];
    dark.matches = true;
    stale();
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(document.documentElement.dataset.themeTransition).toBe("true");
    cleanup();
    await Promise.resolve();
    expect(listeners.size).toBe(0);
    expect(document.documentElement.dataset.themeTransition).toBeUndefined();
    dark.matches = false;
    stale();
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(vi.getTimerCount()).toBe(0);
  });

  it("真正卸载清理计时器和标记；重复选择当前主题没有新过渡", async () => {
    useTheme("light")();
    const darkCleanup = useTheme("dark");
    expect(vi.getTimerCount()).toBe(1);
    darkCleanup();
    await Promise.resolve();
    expect(vi.getTimerCount()).toBe(0);
    expect(document.documentElement.dataset.themeTransition).toBeUndefined();
    useTheme("dark");
    expect(document.documentElement.dataset.themeTransition).toBeUndefined();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("Aime保持浅色语义，切回纯浅色仍显示颜色变化", () => {
    useTheme("aime")();
    useTheme("light");
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(document.documentElement.dataset.themeMode).toBe("light");
    expect(document.documentElement.dataset.themeTransition).toBe("true");
  });
});
