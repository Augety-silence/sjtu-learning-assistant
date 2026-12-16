// @vitest-environment jsdom
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { invoke } from "@/lib/api";
import { SETTINGS_CHANGED_EVENT } from "@/lib/chatDisplay";
import {
  emptyOnboardingStatus,
  useOnboarding,
  validatedOnboardingStatus,
} from "./onboarding";

vi.mock("@/lib/api", () => ({ invoke: vi.fn() }));
beforeEach(() => vi.mocked(invoke).mockReset());
afterEach(cleanup);
describe("实际连接检查", () => {
  it("不采信服务器总体完成标记或不完整结果", () => {
    const state = emptyOnboardingStatus();
    state.all_required_verified = true;
    expect(validatedOnboardingStatus(state).all_required_verified).toBe(false);
    expect(() => validatedOnboardingStatus({ checks: {} })).toThrow();
  });
  it("初次读取只查状态，不发真实验证", async () => {
    vi.mocked(invoke).mockResolvedValue(emptyOnboardingStatus());
    const { result } = renderHook(useOnboarding);
    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(invoke).toHaveBeenCalledTimes(1);
    expect(invoke).toHaveBeenCalledWith("onboarding_status");
  });
  it("配置变更立即作废旧完成，不采信迟到的验证成功", async () => {
    const done = emptyOnboardingStatus();
    for (const check of Object.values(done.checks)) check.verified = true;
    let complete!: (value: unknown) => void;
    vi.mocked(invoke).mockImplementation(async (action) =>
      action === "onboarding_verify"
        ? ((await new Promise<unknown>((resolve) => {
            complete = resolve;
          })) as never)
        : (done as never),
    );
    const { result } = renderHook(useOnboarding);
    await waitFor(() =>
      expect(result.current.verification.all_required_verified).toBe(true),
    );
    act(() => {
      void result.current.verify("ai");
    });
    expect(result.current.checking).toBe("ai");
    vi.mocked(invoke).mockImplementation(
      async () => emptyOnboardingStatus() as never,
    );
    act(() => window.dispatchEvent(new Event(SETTINGS_CHANGED_EVENT)));
    await waitFor(() => expect(result.current.loading).toBe(false));
    await act(async () => {
      complete(done);
    });
    expect(result.current.verification.all_required_verified).toBe(false);
    expect(result.current.verification.checks.ai.verified).toBe(false);
    expect(result.current.checking).toBeNull();
  });
  it("在途检查禁止重复发送，成功不自动推进", async () => {
    let complete!: (value: unknown) => void;
    vi.mocked(invoke).mockImplementation(async (action) =>
      action === "onboarding_verify"
        ? ((await new Promise<unknown>((resolve) => {
            complete = resolve;
          })) as never)
        : (emptyOnboardingStatus() as never),
    );
    const { result } = renderHook(useOnboarding);
    await waitFor(() => expect(result.current.loading).toBe(false));
    act(() => {
      void result.current.verify("ai");
      void result.current.verify("ai");
    });
    expect(
      vi
        .mocked(invoke)
        .mock.calls.filter(([action]) => action === "onboarding_verify"),
    ).toHaveLength(1);
    await act(async () => {
      complete(emptyOnboardingStatus());
    });
    expect(result.current.verification.checks.ai.verified).toBe(false);
  });
  it("读取失败明确未验证，支持主动重新读取", async () => {
    vi.mocked(invoke).mockRejectedValue(new Error("不可用"));
    const { result } = renderHook(useOnboarding);
    await waitFor(() => expect(result.current.error).toBeTruthy());
    expect(result.current.verification.all_required_verified).toBe(false);
    vi.mocked(invoke).mockResolvedValue(emptyOnboardingStatus());
    await act(async () => {
      await result.current.refresh();
    });
    expect(result.current.error).toBeNull();
  });
});
