// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import {
  moveGalleryPointer,
  watchGalleryVisibility,
} from "@/ui/product/galleryPointerMotion";

afterEach(() => vi.restoreAllMocks());
function fixture() {
  const pointer = document.createElement("span");
  let finish!: () => void;
  const cancel = vi.fn();
  const animate = vi.fn(
    (_frames: Keyframe[], _options: KeyframeAnimationOptions) => ({
      finished: new Promise<void>((r) => {
        finish = r;
      }),
      cancel,
    }),
  );
  Object.defineProperty(pointer, "animate", { value: animate });
  return { pointer, finish: () => finish(), cancel, animate };
}
it("移动结束前不完成定位，下一目标从上次终点连续移动", async () => {
  const f = fixture();
  const signal = new AbortController().signal;
  let settled = false;
  const first = moveGalleryPointer(
    f.pointer,
    { x: 100, y: 200, w: 40, h: 20 },
    signal,
  ).then(() => {
    settled = true;
  });
  await Promise.resolve();
  expect(settled).toBe(false);
  expect(f.animate.mock.calls[0]).toEqual([
    [
      { transform: "translate3d(28px,30px,0)" },
      { transform: "translate3d(120px,210px,0)" },
    ],
    expect.objectContaining({ duration: 440 }),
  ]);
  f.finish();
  await first;
  const second = moveGalleryPointer(
    f.pointer,
    { x: 300, y: 400, w: 40, h: 20 },
    signal,
  );
  expect(f.animate.mock.calls[1][0][0]).toEqual({
    transform: "translate3d(120px,210px,0)",
  });
  f.finish();
  await second;
  expect(f.pointer.style.transform).toBe("translate3d(320px,410px,0)");
});
it("移动期间取消立即拒绝并释放动画和监听，晚到完成不覆盖", async () => {
  const f = fixture(),
    controller = new AbortController();
  const remove = vi.spyOn(controller.signal, "removeEventListener");
  const pending = moveGalleryPointer(
    f.pointer,
    { x: 100, y: 200, w: 40, h: 20 },
    controller.signal,
  );
  const result = expect(pending).rejects.toMatchObject({ name: "AbortError" });
  controller.abort();
  await result;
  const position = f.pointer.style.transform;
  f.finish();
  await Promise.resolve();
  expect(f.pointer.style.transform).toBe(position);
  expect(f.cancel).toHaveBeenCalled();
  expect(remove).toHaveBeenCalledWith("abort", expect.any(Function));
});
it("减少动效即时定位仍可完成，预先取消不显示指针", async () => {
  const f = fixture();
  await moveGalleryPointer(
    f.pointer,
    { x: 100, y: 200, w: 40, h: 20 },
    new AbortController().signal,
    1,
    true,
  );
  expect(f.animate).not.toHaveBeenCalled();
  expect(f.pointer.style.transform).toBe("translate3d(120px,210px,0)");
  const stopped = new AbortController();
  stopped.abort();
  f.pointer.style.opacity = "0";
  await expect(
    moveGalleryPointer(
      f.pointer,
      { x: 400, y: 200, w: 40, h: 20 },
      stopped.signal,
    ),
  ).rejects.toMatchObject({ name: "AbortError" });
  expect(f.pointer.style.opacity).toBe("0");
});

it("窗口进入后台立即取消正在移动的操作，返回前台与卸载不重复暂停", async () => {
  const f = fixture(),
    controller = new AbortController();
  let visibility: DocumentVisibilityState = "visible";
  vi.spyOn(document, "visibilityState", "get").mockImplementation(
    () => visibility,
  );
  const pause = vi.fn(() => controller.abort());
  const stop = watchGalleryVisibility(document, pause);
  const moving = moveGalleryPointer(
    f.pointer,
    { x: 100, y: 200, w: 40, h: 20 },
    controller.signal,
  );
  const aborted = expect(moving).rejects.toMatchObject({ name: "AbortError" });
  visibility = "hidden";
  document.dispatchEvent(new Event("visibilitychange"));
  await aborted;
  expect(pause).toHaveBeenCalledTimes(1);
  expect(f.cancel).toHaveBeenCalled();
  visibility = "visible";
  document.dispatchEvent(new Event("visibilitychange"));
  expect(pause).toHaveBeenCalledTimes(1);
  stop();
  visibility = "hidden";
  document.dispatchEvent(new Event("visibilitychange"));
  expect(pause).toHaveBeenCalledTimes(1);
});
