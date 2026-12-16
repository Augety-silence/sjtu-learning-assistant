// @vitest-environment jsdom
import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getSettings } from "@/lib/api";
import type { OnboardingStatus } from "@/lib/onboarding";
import {
  LEGACY_STARTUP_GUIDE_KEY,
  STARTUP_GUIDE_KEY,
} from "@/lib/startupGuideState";
import type { SettingsStatus } from "@/lib/types";
import { useStartupGuide } from "./useStartupGuide";

vi.mock("@/lib/api", () => ({ getSettings: vi.fn() }));
const onSettings = vi.fn();
function settings(overrides: Partial<SettingsStatus> = {}): SettingsStatus {
  return {
    canvas_token_saved: true,
    ai_key_saved: true,
    credential_status_error: null,
    theme_mode: "system",
    ...overrides,
  } as SettingsStatus;
}
function verification(ready: boolean): OnboardingStatus {
  const check = { verified: ready, status: "checked", message: "检查结果" };
  return {
    checks: { browser: check, canvas: check, ai: check },
    all_required_verified: ready,
  };
}
beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  vi.mocked(getSettings).mockResolvedValue(settings());
});
afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("首次配置进度与实际验证分离", () => {
  it.each(["canvas", "ai", "both"])(
    "确认已有%s凭据时不打断返回用户，手动进入仍需验证",
    async (kind) => {
      vi.mocked(getSettings).mockResolvedValue(
        settings({
          canvas_token_saved: kind !== "ai",
          ai_key_saved: kind !== "canvas",
        }),
      );
      const { result } = renderHook(() => useStartupGuide(onSettings));
      await waitFor(() => expect(result.current.settingsChecking).toBe(false));
      expect(result.current.visible).toBe(false);
      expect(result.current.progress).toBeNull();
      expect(localStorage.getItem(STARTUP_GUIDE_KEY)).toBeNull();
      act(() => result.current.open());
      expect(result.current.visible).toBe(true);
      expect(result.current.progress).toEqual({ status: "active", step: 1 });
      expect(result.current.complete()).toBe(false);
    },
  );
  it.each(["canvas", "ai", "both"])(
    "显式active即使已保存%s凭据也继续原步骤，不能跳过验证",
    async (kind) => {
      localStorage.setItem(
        STARTUP_GUIDE_KEY,
        JSON.stringify({ status: "active", step: 2 }),
      );
      vi.mocked(getSettings).mockResolvedValue(
        settings({
          canvas_token_saved: kind !== "ai",
          ai_key_saved: kind !== "canvas",
        }),
      );
      const { result } = renderHook(() => useStartupGuide(onSettings));
      await waitFor(() => expect(result.current.visible).toBe(true));
      expect(result.current.progress).toEqual({ status: "active", step: 2 });
      expect(result.current.complete()).toBe(false);
      expect(result.current.progress?.status).toBe("active");
    },
  );
  it("已确认空白配置自动进入第一步", async () => {
    vi.mocked(getSettings).mockResolvedValue(
      settings({ canvas_token_saved: false, ai_key_saved: false }),
    );
    const { result } = renderHook(() => useStartupGuide(onSettings));
    await waitFor(() => expect(result.current.visible).toBe(true));
    expect(result.current.progress).toEqual({ status: "active", step: 1 });
    expect(result.current.complete()).toBe(false);
  });
  it("凭据读取有错误时不采用已保存标记跳过配置", async () => {
    vi.mocked(getSettings).mockResolvedValue(
      settings({ credential_status_error: "凭据读取失败" }),
    );
    const { result } = renderHook(() => useStartupGuide(onSettings));
    await waitFor(() => expect(result.current.visible).toBe(true));
    expect(result.current.credentials).toEqual({ canvas: null, ai: null });
    expect(result.current.settingsError).toBe("凭据读取失败");
  });
  it("首次配置读取失败仍可见，重试成功不跳步", async () => {
    vi.mocked(getSettings).mockRejectedValueOnce(new Error("读取失败"));
    const { result } = renderHook(() => useStartupGuide(onSettings));
    await waitFor(() => expect(result.current.visible).toBe(true));
    expect(result.current.settingsError).toBe("读取失败");
    expect(result.current.credentials).toEqual({ canvas: null, ai: null });
    act(() => result.current.onStepChange(2));
    act(() => result.current.refresh());
    await waitFor(() => expect(result.current.settingsError).toBeNull());
    expect(result.current.progress?.step).toBe(2);
    expect(result.current.visible).toBe(true);
    expect(onSettings).toHaveBeenCalledOnce();
  });
  it("部分或错误凭据状态明确未确认并保持首次可见", async () => {
    vi.mocked(getSettings).mockResolvedValue({
      theme_mode: "system",
    } as SettingsStatus);
    const { result } = renderHook(() => useStartupGuide(onSettings));
    await waitFor(() => expect(result.current.visible).toBe(true));
    expect(result.current.settingsError).toBe("配置状态未确认");
    expect(result.current.credentials).toEqual({ canvas: null, ai: null });
  });
  it("旧七步完成记录重新验证，稍后退出保留新当前步", async () => {
    localStorage.setItem(
      LEGACY_STARTUP_GUIDE_KEY,
      JSON.stringify({ status: "completed", step: 7 }),
    );
    const { result } = renderHook(() => useStartupGuide(onSettings));
    await waitFor(() => expect(result.current.visible).toBe(true));
    expect(result.current.progress).toEqual({ status: "active", step: 1 });
    act(() => result.current.onStepChange(3));
    act(() => result.current.dismiss());
    expect(result.current.visible).toBe(false);
    expect(JSON.parse(localStorage.getItem(STARTUP_GUIDE_KEY)!)).toEqual({
      status: "later",
      step: 3,
    });
    act(() => result.current.open());
    expect(result.current.progress?.step).toBe(3);
  });
  it("completed标记遇到明确空白配置重新进入第一步，不能据旧标记完成", async () => {
    localStorage.setItem(
      STARTUP_GUIDE_KEY,
      JSON.stringify({ status: "completed", step: 4 }),
    );
    vi.mocked(getSettings).mockResolvedValue(
      settings({ canvas_token_saved: false, ai_key_saved: false }),
    );
    const { result } = renderHook(() => useStartupGuide(onSettings));
    await waitFor(() => expect(result.current.visible).toBe(true));
    expect(result.current.credentials).toEqual({ canvas: false, ai: false });
    expect(result.current.settingsError).toBeNull();
    expect(result.current.progress).toEqual({ status: "active", step: 1 });
    expect(JSON.parse(localStorage.getItem(STARTUP_GUIDE_KEY)!)).toEqual({
      status: "active",
      step: 1,
    });
    expect(result.current.complete()).toBe(false);
  });
  it.each(["canvas", "ai", "both"])(
    "completed且确认已有%s凭据不打断返回用户，也不产生新验证事实",
    async (kind) => {
      localStorage.setItem(
        STARTUP_GUIDE_KEY,
        JSON.stringify({ status: "completed", step: 4 }),
      );
      vi.mocked(getSettings).mockResolvedValue(
        settings({
          canvas_token_saved: kind !== "ai",
          ai_key_saved: kind !== "canvas",
        }),
      );
      const { result } = renderHook(() => useStartupGuide(onSettings));
      await waitFor(() => expect(result.current.settingsChecking).toBe(false));
      expect(result.current.visible).toBe(false);
      expect(result.current.progress).toEqual({ status: "completed", step: 4 });
      act(() => result.current.open());
      expect(result.current.progress).toEqual({ status: "active", step: 1 });
      expect(result.current.complete()).toBe(false);
    },
  );
  it.each(["active", "completed"])(
    "%s首次读取失败仍打开并显示未确认，只有active保留原步骤",
    async (status) => {
      localStorage.setItem(
        STARTUP_GUIDE_KEY,
        JSON.stringify({ status, step: status === "completed" ? 4 : 2 }),
      );
      vi.mocked(getSettings).mockRejectedValue(new Error("读取失败"));
      const { result } = renderHook(() => useStartupGuide(onSettings));
      await waitFor(() =>
        expect(result.current.settingsError).toBe("读取失败"),
      );
      expect(result.current.visible).toBe(true);
      expect(result.current.credentials).toEqual({ canvas: null, ai: null });
      expect(result.current.progress).toEqual({
        status: "active",
        step: status === "completed" ? 1 : 2,
      });
      expect(result.current.complete()).toBe(false);
    },
  );
  it("later首次读取失败仍保留主动暂存，手动打开续接原步骤", async () => {
    localStorage.setItem(
      STARTUP_GUIDE_KEY,
      JSON.stringify({ status: "later", step: 2 }),
    );
    vi.mocked(getSettings).mockRejectedValue(new Error("读取失败"));
    const { result } = renderHook(() => useStartupGuide(onSettings));
    await waitFor(() => expect(result.current.settingsError).toBe("读取失败"));
    expect(result.current.visible).toBe(false);
    expect(result.current.progress).toEqual({ status: "later", step: 2 });
    act(() => result.current.open());
    expect(result.current.visible).toBe(true);
    expect(result.current.progress).toEqual({ status: "active", step: 2 });
  });
  it("later即使明确双空白也尊重暂存，不受completed重开策略影响", async () => {
    localStorage.setItem(
      STARTUP_GUIDE_KEY,
      JSON.stringify({ status: "later", step: 3 }),
    );
    vi.mocked(getSettings).mockResolvedValue(
      settings({ canvas_token_saved: false, ai_key_saved: false }),
    );
    const { result } = renderHook(() => useStartupGuide(onSettings));
    await waitFor(() => expect(result.current.settingsChecking).toBe(false));
    expect(result.current.visible).toBe(false);
    expect(result.current.progress).toEqual({ status: "later", step: 3 });
    expect(JSON.parse(localStorage.getItem(STARTUP_GUIDE_KEY)!)).toEqual({
      status: "later",
      step: 3,
    });
  });
  it("completed遇到凭据读取错误也重新检查，不采用有错误的旧保存标记", async () => {
    localStorage.setItem(
      STARTUP_GUIDE_KEY,
      JSON.stringify({ status: "completed", step: 4 }),
    );
    vi.mocked(getSettings).mockResolvedValue(
      settings({ credential_status_error: "凭据读取失败" }),
    );
    const { result } = renderHook(() => useStartupGuide(onSettings));
    await waitFor(() => expect(result.current.visible).toBe(true));
    expect(result.current.settingsError).toBe("凭据读取失败");
    expect(result.current.credentials).toEqual({ canvas: null, ai: null });
    expect(result.current.progress).toEqual({ status: "active", step: 1 });
    expect(result.current.complete()).toBe(false);
  });
  it("三项verified为真才能保存新完成，回执更新不自动完成", async () => {
    localStorage.setItem(
      STARTUP_GUIDE_KEY,
      JSON.stringify({ status: "active", step: 1 }),
    );
    const { result, rerender } = renderHook(
      ({ state }) => useStartupGuide(onSettings, state),
      { initialProps: { state: verification(false) } },
    );
    await waitFor(() => expect(result.current.visible).toBe(true));
    act(() => result.current.onStepChange(4));
    act(() => expect(result.current.complete()).toBe(false));
    expect(result.current.progress).toEqual({ status: "active", step: 4 });
    rerender({ state: verification(true) });
    expect(result.current.visible).toBe(true);
    expect(result.current.progress?.status).toBe("active");
    act(() => expect(result.current.complete()).toBe(true));
    expect(result.current.visible).toBe(false);
    expect(JSON.parse(localStorage.getItem(STARTUP_GUIDE_KEY)!)).toEqual({
      status: "completed",
      step: 4,
    });
  });
  it("完整配置通知胜过迟到初读，不能据凭据通知标验证完成", async () => {
    let resolveSettings!: (value: SettingsStatus) => void;
    vi.mocked(getSettings).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveSettings = resolve;
        }),
    );
    const { result } = renderHook(() => useStartupGuide(onSettings));
    await act(async () => {
      window.dispatchEvent(
        new CustomEvent("sjtu-settings-changed", { detail: settings() }),
      );
      resolveSettings(
        settings({ canvas_token_saved: false, ai_key_saved: false }),
      );
      await Promise.resolve();
    });
    expect(result.current.credentials).toEqual({ canvas: true, ai: true });
    expect(result.current.visible).toBe(false);
    expect(result.current.progress).toBeNull();
    act(() => result.current.open());
    expect(result.current.complete()).toBe(false);
    expect(result.current.progress?.status).toBe("active");
    expect(getSettings).toHaveBeenCalledOnce();
  });
});
