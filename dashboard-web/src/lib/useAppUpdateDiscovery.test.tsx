// @vitest-environment jsdom

import { act, cleanup, renderHook } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { discoverUpdates } from "@/lib/api";
import type { UpdateCheckResult } from "@/lib/types";
import {
  UPDATE_DISCOVERY_INTERVAL_MS,
  UPDATE_DISCOVERY_RETRY_MS,
  useAppUpdateDiscovery,
} from "./useAppUpdateDiscovery";

vi.mock("@/lib/api", () => ({ discoverUpdates: vi.fn() }));
const available: UpdateCheckResult = {
  current_version: "2.1.6",
  latest_version: "2.1.7",
  update_available: true,
  automatic_install: true,
  release: { notes: "课程同步与引导体验改善。" },
};

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-18T00:00:00Z"));
  vi.mocked(discoverUpdates).mockReset().mockResolvedValue(available);
  Object.defineProperty(document, "hidden", {
    configurable: true,
    value: false,
  });
});
afterEach(() => {
  cleanup();
  Reflect.deleteProperty(document, "hidden");
  vi.useRealTimers();
});
const start = async () => {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
};

describe("定期发现应用更新", () => {
  it("启动只读检查一次，严格模式不会重复请求", async () => {
    const { result } = renderHook(useAppUpdateDiscovery, {
      wrapper: StrictMode,
    });
    await start();
    expect(discoverUpdates).toHaveBeenCalledTimes(1);
    expect(result.current.result).toEqual(available);
    expect(result.current.checking).toBe(false);
  });

  it("四小时周期检查，提前恢复前台不重复请求", async () => {
    renderHook(useAppUpdateDiscovery);
    await start();
    act(() => {
      window.dispatchEvent(new Event("focus"));
    });
    expect(discoverUpdates).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(UPDATE_DISCOVERY_INTERVAL_MS);
    });
    expect(discoverUpdates).toHaveBeenCalledTimes(2);
  });

  it("异常远未来检查时间不会造成计时器溢出或推迟本地周期", async () => {
    vi.mocked(discoverUpdates).mockResolvedValue({
      ...available,
      discovery: {
        checked_at: null,
        last_success_at: null,
        next_check_at: "2099-12-18T00:00:00Z",
        cached: true,
        stale: false,
        error: null,
      },
    });
    renderHook(useAppUpdateDiscovery);
    await start();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(discoverUpdates).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(UPDATE_DISCOVERY_INTERVAL_MS - 1000);
    });
    expect(discoverUpdates).toHaveBeenCalledTimes(2);
  });

  it("后台到期暂停检查，恢复前台后只查一次", async () => {
    renderHook(useAppUpdateDiscovery);
    await start();
    Object.defineProperty(document, "hidden", {
      configurable: true,
      value: true,
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(UPDATE_DISCOVERY_INTERVAL_MS);
    });
    expect(discoverUpdates).toHaveBeenCalledTimes(1);
    Object.defineProperty(document, "hidden", {
      configurable: true,
      value: false,
    });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
      window.dispatchEvent(new Event("focus"));
    });
    expect(discoverUpdates).toHaveBeenCalledTimes(2);
  });

  it("在途请求去重，临时失败保留可用版本且不自动连续重试", async () => {
    const { result } = renderHook(useAppUpdateDiscovery);
    await start();
    let finish!: (value: UpdateCheckResult) => void;
    vi.mocked(discoverUpdates).mockReturnValue(
      new Promise<UpdateCheckResult>((resolve) => {
        finish = resolve;
      }),
    );
    let check!: Promise<void>;
    act(() => {
      check = result.current.refresh();
      void result.current.refresh();
    });
    expect(discoverUpdates).toHaveBeenCalledTimes(2);
    await act(async () => {
      finish(available);
      await check;
    });
    vi.mocked(discoverUpdates).mockRejectedValue(new Error("网络暂时不可用"));
    await act(async () => {
      await result.current.refresh();
    });
    expect(result.current.result).toEqual(available);
    expect(result.current.error).toBe("网络暂时不可用");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
      window.dispatchEvent(new Event("focus"));
    });
    expect(discoverUpdates).toHaveBeenCalledTimes(3);
    vi.mocked(discoverUpdates).mockResolvedValue({
      ...available,
      update_available: false,
    });
    await act(async () => {
      await result.current.refresh();
    });
    expect(result.current.result?.update_available).toBe(false);
    expect(result.current.error).toBe("");
  });

  it("服务端缓存失败保留候选并显示固定说明", async () => {
    vi.mocked(discoverUpdates).mockResolvedValue({
      ...available,
      discovery: {
        checked_at: null,
        last_success_at: null,
        next_check_at: null,
        cached: true,
        stale: true,
        error: {
          code: "network",
          message: "暂时无法确认最新版本",
          retryable: true,
        },
      },
    });
    const { result } = renderHook(useAppUpdateDiscovery);
    await start();
    expect(result.current.result?.latest_version).toBe("2.1.7");
    expect(result.current.error).toBe("暂时无法确认最新版本");
  });

  it("临时断网按五分钟冷却自动恢复检查，无须切换窗口", async () => {
    vi.mocked(discoverUpdates).mockRejectedValueOnce(
      new Error("网络暂时不可用"),
    );
    const { result } = renderHook(useAppUpdateDiscovery);
    await start();
    expect(result.current.error).toBe("网络暂时不可用");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(UPDATE_DISCOVERY_RETRY_MS - 1);
    });
    expect(discoverUpdates).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(discoverUpdates).toHaveBeenCalledTimes(2);
    expect(result.current.error).toBe("");
    expect(result.current.result?.latest_version).toBe("2.1.7");
  });

  it("手动检查失败后重新安排自动恢复，保留已发现版本", async () => {
    const { result } = renderHook(useAppUpdateDiscovery);
    await start();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    vi.mocked(discoverUpdates).mockRejectedValueOnce(
      new Error("网络暂时不可用"),
    );
    await act(async () => {
      await result.current.refresh();
    });
    expect(result.current.result).toEqual(available);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(UPDATE_DISCOVERY_RETRY_MS);
    });
    expect(discoverUpdates).toHaveBeenCalledTimes(3);
    expect(result.current.error).toBe("");
  });

  it("缓存失败遵守服务端剩余冷却时间，恢复后回到四小时周期", async () => {
    vi.mocked(discoverUpdates).mockResolvedValueOnce({
      ...available,
      discovery: {
        checked_at: null,
        last_success_at: null,
        next_check_at: "2026-12-18T00:02:00Z",
        cached: true,
        stale: true,
        error: { code: "network", message: "网络暂时不可用", retryable: true },
      },
    });
    renderHook(useAppUpdateDiscovery);
    await start();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(120_000);
    });
    expect(discoverUpdates).toHaveBeenCalledTimes(2);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(UPDATE_DISCOVERY_RETRY_MS);
    });
    expect(discoverUpdates).toHaveBeenCalledTimes(2);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(
        UPDATE_DISCOVERY_INTERVAL_MS - UPDATE_DISCOVERY_RETRY_MS,
      );
    });
    expect(discoverUpdates).toHaveBeenCalledTimes(3);
  });

  it("卸载取消本地等待并释放周期与超时计时器", async () => {
    let signal!: AbortSignal;
    vi.mocked(discoverUpdates).mockImplementation((requestSignal) => {
      signal = requestSignal!;
      return new Promise((_, reject) => {
        signal.addEventListener(
          "abort",
          () => reject(new DOMException("cancelled", "AbortError")),
          { once: true },
        );
      });
    });
    const { unmount } = renderHook(useAppUpdateDiscovery);
    await start();
    await act(async () => {
      unmount();
    });
    expect(signal.aborted).toBe(true);
    expect(vi.getTimerCount()).toBe(0);
    window.dispatchEvent(new Event("focus"));
    expect(discoverUpdates).toHaveBeenCalledTimes(1);
  });

  it("无响应检查有界退出，旧版本提示保留且可手动重试", async () => {
    const { result } = renderHook(useAppUpdateDiscovery);
    await start();
    vi.mocked(discoverUpdates).mockImplementation(
      (signal) =>
        new Promise((_, reject) => {
          signal!.addEventListener(
            "abort",
            () => reject(new DOMException("timeout", "AbortError")),
            { once: true },
          );
        }),
    );
    act(() => {
      void result.current.refresh();
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(45_000);
    });
    expect(result.current.checking).toBe(false);
    expect(result.current.error).toContain("版本检查超时");
    expect(result.current.result?.latest_version).toBe("2.1.7");
    vi.mocked(discoverUpdates).mockResolvedValue(available);
    await act(async () => {
      await result.current.refresh();
    });
    expect(result.current.error).toBe("");
  });
});
