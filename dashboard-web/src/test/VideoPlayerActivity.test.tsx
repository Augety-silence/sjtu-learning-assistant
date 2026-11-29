// @vitest-environment jsdom
import { useRef } from "react";
import { createPortal } from "react-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { VideosView } from "@/components/VideosView";
import { useVideoPresentation } from "@/lib/useVideoPresentation";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@/test/render";

function Player({ fullscreen = false, menuOpen = false }) {
  const mediaRef = useRef<HTMLVideoElement>(null);
  const p = useVideoPresentation({
    fullscreen,
    menuOpen,
    source: "fixture",
    mediaRef,
    onExit: () => {},
  });
  return (
    <>
      <div ref={p.slot} />
      {createPortal(
        <div
          data-testid="player"
          data-visible={p.controlsVisible}
          {...p.activity}
        >
          <video ref={mediaRef} />
          <div className="v2-playback-controls">
            <button type="button">控制</button>
            <input aria-label="滑条" type="range" />
          </div>
        </div>,
        p.host,
      )}
      <button type="button">外部</button>
    </>
  );
}
function playback(paused: boolean) {
  const media = document.querySelector("video")!;
  Object.defineProperty(media, "paused", { value: paused, configurable: true });
  fireEvent(media, new Event(paused ? "pause" : "play"));
  return media;
}
function visible() {
  return screen.getByTestId("player").dataset.visible;
}
async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("播放器闲置控制", () => {
  it("开始播放默认隐藏，暂停后保持可见", async () => {
    vi.useFakeTimers();
    render(<Player />);
    expect(visible()).toBe("true");
    playback(false);
    expect(visible()).toBe("false");
    playback(true);
    await advance(5000);
    expect(visible()).toBe("true");
  });
  it("鼠标停止在按钮上也在3秒后隐藏，再次移动可唤醒", async () => {
    vi.useFakeTimers();
    render(<Player />);
    playback(false);
    fireEvent.pointerMove(screen.getByRole("button", { name: "控制" }));
    await advance(2999);
    expect(visible()).toBe("true");
    await advance(1);
    expect(visible()).toBe("false");
    fireEvent.pointerMove(screen.getByTestId("player"));
    expect(visible()).toBe("true");
    await advance(2000);
    fireEvent.pointerMove(screen.getByTestId("player"));
    await advance(2000);
    expect(visible()).toBe("true");
    await advance(1000);
    expect(visible()).toBe("false");
  });
  it("拖动滑条及菜单操作不在途中隐藏，结束后重新计时", async () => {
    vi.useFakeTimers();
    const view = render(<Player />);
    playback(false);
    fireEvent.pointerDown(screen.getByLabelText("滑条"));
    await advance(4000);
    expect(visible()).toBe("true");
    fireEvent.pointerUp(screen.getByLabelText("滑条"));
    await advance(3000);
    expect(visible()).toBe("false");
    view.rerender(<Player menuOpen />);
    await advance(4000);
    expect(visible()).toBe("true");
    view.rerender(<Player />);
    await advance(3000);
    expect(visible()).toBe("false");
  });
  it("键盘操作滑条保留控制，焦点离开后恢复闲置隐藏", async () => {
    vi.useFakeTimers();
    render(<Player />);
    playback(false);
    fireEvent.pointerMove(screen.getByTestId("player"));
    act(() => screen.getByLabelText("滑条").focus());
    fireEvent.keyDown(screen.getByLabelText("滑条"), { key: "ArrowUp" });
    await advance(4000);
    expect(visible()).toBe("true");
    act(() => screen.getByRole("button", { name: "外部" }).focus());
    await advance(3000);
    expect(visible()).toBe("false");
  });
  it("全屏往返保持媒体实例，播放中继续默认隐藏", () => {
    const fullscreenView = render(<Player />);
    const current = playback(false);
    fullscreenView.rerender(<Player fullscreen />);
    expect(document.querySelector("video")).toBe(current);
    expect(visible()).toBe("false");
    fullscreenView.rerender(<Player />);
    expect(document.querySelector("video")).toBe(current);
    expect(visible()).toBe("false");
  });
});

it("上下键按5%调节真实音量与静音边界，输入框不会被拦截", async () => {
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue();
  render(
    <VideosView
      videos={[
        {
          id: "fixture-volume",
          title: "音量测试",
          courseName: "课程",
          source: "video_space",
          playable: true,
        },
      ]}
      onPlay={async () => ({ url: "https://example.test/player.mp4" })}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "播放 音量测试" }));
  await waitFor(() => expect(document.querySelector("video")).toBeTruthy());
  const media = document.querySelector("video")!;
  fireEvent.loadedMetadata(media);
  media.volume = 0.5;
  fireEvent.keyDown(document.body, { key: "ArrowUp" });
  expect(media.volume).toBe(0.55);
  fireEvent.keyDown(document.body, { key: "ArrowDown" });
  expect(media.volume).toBe(0.5);
  media.volume = 0.98;
  fireEvent.keyDown(document.body, { key: "ArrowUp" });
  expect(media.volume).toBe(1);
  media.volume = 0.01;
  fireEvent.keyDown(document.body, { key: "ArrowDown" });
  expect(media.volume).toBe(0);
  expect(media.muted).toBe(true);
  fireEvent.keyDown(screen.getByRole("button", { name: /静音/ }), {
    key: "ArrowUp",
  });
  expect(media.volume).toBe(0.05);
  expect(media.muted).toBe(false);
  const input = document.createElement("textarea");
  document.body.append(input);
  fireEvent.keyDown(input, { key: "ArrowUp" });
  expect(media.volume).toBe(0.05);
  input.remove();
});
