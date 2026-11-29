// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { LoadingSpinner } from "@/components/ui/LoadingSpinner";
import { act, cleanup, render } from "@/test/render";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("离屏停止循环，回到可见区域后恢复，卸载移除观察器", () => {
  let observeVisibility: (
    entries: Partial<IntersectionObserverEntry>[],
  ) => void = () => {};
  const disconnect = vi.fn();
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(callback: typeof observeVisibility) {
        observeVisibility = callback;
      }
      observe() {}
      disconnect = disconnect;
    },
  );
  const result = render(<LoadingSpinner size={11} />);
  const spinner = result.container.querySelector(".loading-spinner");
  act(() => observeVisibility([{ isIntersecting: false }]));
  expect(spinner?.getAttribute("data-active")).toBe("false");
  act(() => observeVisibility([{ isIntersecting: true }]));
  expect(spinner?.getAttribute("data-active")).toBe("true");
  result.unmount();
  expect(disconnect).toHaveBeenCalledTimes(1);
});
