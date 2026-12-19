// @vitest-environment jsdom
import { cleanup, fireEvent, render, waitFor } from "@testing-library/react";
import React, { useRef } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useCampusBrowserBridge } from "@/lib/useCampusBrowserBridge";

const invoke = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({ invoke }));
function Viewport() {
  const viewport = useRef<HTMLDivElement>(null);
  useCampusBrowserBridge({
    viewport,
    active: true,
    site: "web",
    profile: "default",
    onStatus: () => {},
    onError: () => {},
  });
  return <div ref={viewport} />;
}
beforeEach(() => {
  invoke.mockResolvedValue({ supported: true, presentation: "embedded" });
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  invoke.mockReset();
});
it.each([1, 1.5, 2])("上报CSS视口和矩形，DPR=%s时不再乘缩放", async (ratio) => {
  vi.stubGlobal("devicePixelRatio", ratio);
  vi.stubGlobal("innerWidth", 800);
  vi.stubGlobal("innerHeight", 600);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({
    x: 500,
    y: 120,
    width: 250,
    height: 300,
    top: 120,
    left: 500,
    right: 750,
    bottom: 420,
    toJSON: () => ({}),
  });
  render(<Viewport />);
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith(
      "campus_web_mount",
      expect.objectContaining({
        viewport: { width: 800, height: 600 },
        rect: { x: 500, y: 120, width: 250, height: 300 },
        visible: true,
      }),
    ),
  );
});
it("visualViewport缩放或移动立即重报，卸载后移除监听", async () => {
  const visual = document.createElement("div");
  vi.stubGlobal("visualViewport", visual);
  vi.stubGlobal("innerWidth", 800);
  vi.stubGlobal("innerHeight", 600);
  let x = 500;
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(
    () => ({
      x,
      y: 120,
      width: 250,
      height: 300,
      top: 120,
      left: x,
      right: x + 250,
      bottom: 420,
      toJSON: () => ({}),
    }),
  );
  const removed = vi.spyOn(visual, "removeEventListener");
  const view = render(<Viewport />);
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith(
      "campus_web_mount",
      expect.objectContaining({ visible: true }),
    ),
  );
  x = 530;
  fireEvent(visual, new Event("resize"));
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith(
      "campus_web_mount",
      expect.objectContaining({
        rect: { x: 530, y: 120, width: 250, height: 300 },
      }),
    ),
  );
  x = 560;
  fireEvent(visual, new Event("scroll"));
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith(
      "campus_web_mount",
      expect.objectContaining({
        rect: { x: 560, y: 120, width: 240, height: 300 },
      }),
    ),
  );
  view.unmount();
  expect(removed).toHaveBeenCalledWith("resize", expect.any(Function));
  expect(removed).toHaveBeenCalledWith("scroll", expect.any(Function));
});
