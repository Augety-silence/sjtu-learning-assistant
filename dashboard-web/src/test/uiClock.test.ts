// @vitest-environment jsdom
import { expect, it, vi } from "vitest";
import { installWindowVisibility, uiClock } from "@/lib/uiClock";

it("suspends UI work, coalesces missed ticks and honors hidden cancellations", () => {
  vi.useFakeTimers();
  const uninstall = installWindowVisibility();
  function hidden(value: boolean) {
    window.__sjtuOccluded = value;
    window.dispatchEvent(new Event("sjtu-window-occlusion"));
  }
  try {
    const tick = vi.fn();
    const once = vi.fn();
    const interval = uiClock.setInterval(tick, 1000);
    vi.advanceTimersByTime(1000);
    hidden(true);
    const cancel = uiClock.setTimeout(tick, 100);
    uiClock.clearTimeout(cancel);
    uiClock.setTimeout(once, 500);
    expect(vi.getTimerCount()).toBe(0);
    vi.advanceTimersByTime(60000);
    expect(tick).toHaveBeenCalledTimes(1);
    hidden(false);
    hidden(false);
    vi.advanceTimersByTime(0);
    expect(tick).toHaveBeenCalledTimes(2);
    expect(once).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(1000);
    expect(tick).toHaveBeenCalledTimes(3);
    hidden(true);
    uiClock.clearInterval(interval);
    hidden(false);
    expect(vi.getTimerCount()).toBe(0);
  } finally {
    uninstall();
    delete window.__sjtuOccluded;
    vi.useRealTimers();
  }
});
