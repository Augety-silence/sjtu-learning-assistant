// @vitest-environment jsdom

import { afterEach, describe, expect, it, vi } from "vitest";
import { VideoSlidePane } from "@/components/VideoSlidePane";
import { VideosView } from "@/components/VideosView";
import {
  fitPane,
  initialPane,
  paneEdges,
  resizePane,
} from "@/lib/floatingPane";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/render";

const bounds = { width: 1000, height: 700 };
const rect = { left: 300, top: 200, width: 400, height: 300 };
const lesson = {
  id: "slide-video",
  title: "课件同步",
  courseName: "测试课程",
  source: "video_space" as const,
  supportsSlidesPdf: true,
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("PPT 浮层自由布局", () => {
  it("八个边缘固定对边，宽高独立且边界不会溢出", () => {
    expect(resizePane(rect, "e", 200, 50, bounds)).toEqual({
      ...rect,
      width: 600,
    });
    expect(resizePane(rect, "s", 50, 100, bounds)).toEqual({
      ...rect,
      height: 400,
    });
    const nw = resizePane(rect, "nw", -50, -40, bounds);
    expect(nw.left + nw.width).toBe(rect.left + rect.width);
    expect(nw.top + nw.height).toBe(rect.top + rect.height);
    for (const edge of paneEdges) {
      for (const delta of [-10000, 10000]) {
        const result = resizePane(rect, edge, delta, delta, bounds);
        expect(result.left).toBeGreaterThanOrEqual(8);
        expect(result.top).toBeGreaterThanOrEqual(8);
        expect(result.left + result.width).toBeLessThanOrEqual(992);
        expect(result.top + result.height).toBeLessThanOrEqual(692);
      }
    }
    const small = fitPane(rect, { width: 170, height: 110 });
    expect(small.width).toBe(154);
    expect(small.height).toBe(94);
    expect(initialPane({ width: 1500, height: 950 }).width).toBeGreaterThan(
      420,
    );
  });
  it("整个标题和正文可拖拽，捕获指针，父级更新时间不会打断，放大后仍能还原", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    vi.spyOn(container, "getBoundingClientRect").mockReturnValue({
      width: 1000,
      height: 700,
    } as DOMRect);
    const ref = { current: container };
    const props = {
      open: true,
      containerRef: ref,
      title: "课件",
      maximized: false,
      onToggleMaximized: vi.fn(),
    };
    const view = render(
      <VideoSlidePane {...props} onClose={() => {}} footer="时间">
        正文
      </VideoSlidePane>,
    );
    const pane = screen.getByRole("dialog", { name: "PPT 同步分屏" });
    const header = pane.querySelector("header")!;
    const capture = vi.fn();
    header.setPointerCapture = capture;
    fireEvent.pointerDown(header, {
      pointerId: 1,
      isPrimary: true,
      button: 0,
      clientX: 600,
      clientY: 300,
    });
    expect(capture).toHaveBeenCalledWith(1);
    view.rerender(
      <VideoSlidePane {...props} onClose={() => {}} footer="新时间">
        正文
      </VideoSlidePane>,
    );
    const before = Number.parseFloat(pane.style.left);
    fireEvent.pointerMove(header, { pointerId: 1, clientX: 550, clientY: 260 });
    fireEvent.pointerUp(header, { pointerId: 1 });
    expect(Number.parseFloat(pane.style.left)).toBe(before - 50);
    expect(screen.getAllByRole("separator")).toHaveLength(8);
    const drag = screen.getByRole("button", { name: "拖动 PPT 分屏" });
    fireEvent.keyDown(drag, { key: "ArrowLeft", altKey: true });
    expect(Number.parseFloat(pane.style.left)).toBe(before - 60);
    view.rerender(
      <VideoSlidePane {...props} maximized onClose={() => {}} footer="时间">
        正文
      </VideoSlidePane>,
    );
    fireEvent.click(screen.getByRole("button", { name: "还原 PPT 分屏" }));
    expect(props.onToggleMaximized).toHaveBeenCalledOnce();
    view.unmount();
    container.remove();
  });
  it("正常播放、越过页边界和倒退都选择时间对应页，未排序时间也可用", async () => {
    render(
      <VideosView
        videos={[lesson]}
        onPlay={async () => ({ url: "https://example.test/lesson.mp4" })}
        onLoadSlides={async () => ({
          status: "ready",
          message: "",
          pages: [
            { index: 2, timeMs: 30000 },
            { index: 0, timeMs: 1000 },
            { index: 1, timeMs: 10000 },
          ],
        })}
        onLoadSlideImage={async (_video, index) =>
          `data:image/png;base64,slide${index}`
        }
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "播放 课件同步" }));
    await waitFor(() =>
      expect(document.querySelector("video source")).toBeTruthy(),
    );
    fireEvent.click(screen.getByRole("button", { name: "打开 PPT 分屏" }));
    const video = document.querySelector("video")!;
    for (const [time, page, event] of [
      [5, 1, "timeUpdate"],
      [11, 2, "timeUpdate"],
      [40, 3, "seeked"],
      [2, 1, "seeked"],
    ] as const) {
      video.currentTime = time;
      fireEvent[event](video);
      await waitFor(() =>
        expect(screen.getByAltText(`课件同步，课件第 ${page} 页`)).toBeTruthy(),
      );
    }
  });
});
