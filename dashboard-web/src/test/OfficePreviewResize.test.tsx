// @vitest-environment jsdom

import { cleanup, fireEvent, render, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { OfficePreview } from "@/components/OfficePreview";

vi.mock("docx-preview", () => ({
  renderAsync: vi.fn(async (_data, stage) => {
    stage.innerHTML = '<section class="docx">真实尺寸回归</section>';
  }),
}));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
it("缩放在下一帧合并处理，避免ResizeObserver交付期间改布局，卸载取消待执行帧", async () => {
  const callbacks: ResizeObserverCallback[] = [];
  const frames = new Map<number, FrameRequestCallback>();
  let next = 0;
  vi.stubGlobal(
    "requestAnimationFrame",
    vi.fn((callback: FrameRequestCallback) => {
      frames.set(++next, callback);
      return next;
    }),
  );
  vi.stubGlobal(
    "cancelAnimationFrame",
    vi.fn((id: number) => frames.delete(id)),
  );
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(callback: ResizeObserverCallback) {
        callbacks.push(callback);
      }
      observe() {}
      disconnect() {}
    },
  );
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ arrayBuffer: async () => new ArrayBuffer(1) })),
  );
  const view = render(
    <OfficePreview
      dataUrl="data:application/octet-stream;base64,AA=="
      format="docx"
      title="课程大纲"
    />,
  );
  const frame = view.container.querySelector("iframe")!;
  frame.contentDocument!.body.innerHTML =
    '<div id="renderer-styles"></div><div id="stage"></div><div id="sizing"></div>';
  Object.defineProperty(frame, "clientWidth", {
    configurable: true,
    value: 600,
  });
  fireEvent.load(frame);
  await waitFor(() =>
    expect(frame.contentDocument!.querySelector("section.docx")).toBeTruthy(),
  );
  const stage = frame.contentDocument!.getElementById("stage")!;
  const before = stage.style.transform;
  Object.defineProperty(frame, "clientWidth", {
    configurable: true,
    value: 320,
  });
  callbacks.at(-1)!([], {} as ResizeObserver);
  callbacks.at(-1)!([], {} as ResizeObserver);
  expect(stage.style.transform).toBe(before);
  expect(frames.size).toBe(1);
  const queued = [...frames.entries()];
  frames.clear();
  queued.forEach(([, cb]) => cb(16));
  expect(stage.style.transform).not.toBe(before);
  expect(stage.style.transform).toBe("scale(1)");
  expect(stage.style.width).toBe("288px");
  expect(stage.classList.contains("docx-narrow-reading")).toBe(true);
  expect(stage.textContent).toContain("真实尺寸回归");
  callbacks.at(-1)!([], {} as ResizeObserver);
  expect(frames.size).toBe(1);
  view.unmount();
  expect(frames.size).toBe(0);
});
