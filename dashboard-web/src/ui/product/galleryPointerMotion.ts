import type { GalleryBox } from "./galleryClickEffects";

const stopped = () => new DOMException("播放已停止", "AbortError");

/** 在合成层连续移动演示指针；只在开始/结束写样式，不逐帧触发 React。 */
export async function moveGalleryPointer(
  pointer: HTMLElement,
  box: GalleryBox,
  signal: AbortSignal,
  speed = 1,
  reduced = false,
): Promise<void> {
  if (signal.aborted) throw stopped();
  const from = pointer.style.transform || "translate3d(28px,30px,0)";
  const to = `translate3d(${box.x + box.w / 2}px,${box.y + box.h / 2}px,0)`;
  pointer.style.opacity = "1";
  if (reduced || !pointer.animate) {
    pointer.style.transform = to;
    return;
  }
  const animation = pointer.animate([{ transform: from }, { transform: to }], {
    duration: Math.max(40, 440 * speed),
    easing: "cubic-bezier(0.25, 1, 0.5, 1)",
    fill: "both",
  });
  await new Promise<void>((resolve, reject) => {
    const clean = () => signal.removeEventListener("abort", abort);
    const abort = () => {
      // 取消保留当前视觉位置，下一次定位从当前位置继续；重置由宿主隐藏指针。
      const transform =
        pointer.ownerDocument.defaultView?.getComputedStyle(pointer).transform;
      if (transform && transform !== "none")
        pointer.style.transform = transform;
      animation.cancel();
      clean();
      reject(stopped());
    };
    signal.addEventListener("abort", abort, { once: true });
    animation.finished.then(
      () => {
        if (signal.aborted) {
          abort();
          return;
        }
        pointer.style.transform = to;
        animation.cancel();
        clean();
        resolve();
      },
      (error: unknown) => {
        clean();
        reject(signal.aborted ? stopped() : error);
      },
    );
    if (signal.aborted) abort();
  });
}

/** 后台窗口暂停自动操作，避免隐藏文档的动画/计时器被节流后误报失败。 */
export function watchGalleryVisibility(
  doc: Document,
  pause: () => void,
): () => void {
  const changed = () => {
    if (doc.visibilityState === "hidden") pause();
  };
  doc.addEventListener("visibilitychange", changed);
  return () => doc.removeEventListener("visibilitychange", changed);
}
