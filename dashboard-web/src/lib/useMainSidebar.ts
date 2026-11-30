import {
  type CSSProperties,
  type PointerEvent,
  useEffect,
  useRef,
  useState,
} from "react";

const MIN = 192,
  MAX = 340;
function stored(key: string) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
function save(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* Session still works. */
  }
}
export function useMainSidebar() {
  const [width, setWidth] = useState(() =>
    Math.max(
      MIN,
      Math.min(MAX, Number(stored("sjtu-main-sidebar-width")) || 248),
    ),
  );
  const [side, setSide] = useState<"left" | "right">(() =>
    stored("sjtu-main-sidebar-side") === "right" ? "right" : "left",
  );
  const dragCleanup = useRef<(() => void) | null>(null);
  useEffect(() => () => dragCleanup.current?.(), []);
  const dock = (next: "left" | "right") => {
    setSide(next);
    save("sjtu-main-sidebar-side", next);
  };
  const resize = (next: number) => {
    const value = Math.max(MIN, Math.min(MAX, next));
    setWidth(value);
    save("sjtu-main-sidebar-width", String(value));
  };
  const begin = (
    mode: "move" | "resize",
    event: PointerEvent<HTMLElement>,
    resizeSide = side,
  ) => {
    if (event.button !== 0 || window.innerWidth < 700) return;
    event.preventDefault();
    dragCleanup.current?.();
    const startX = event.clientX,
      startWidth = width;
    let latest = width,
      moved = false,
      frame: number | null = null;
    const previous = {
      cursor: document.body.style.cursor,
      select: document.body.style.userSelect,
    };
    document.body.style.cursor = mode === "move" ? "grabbing" : "col-resize";
    document.body.style.userSelect = "none";
    const apply = () => {
      frame = null;
      setWidth(latest);
    };
    const move = (e: globalThis.PointerEvent) => {
      moved ||= Math.abs(e.clientX - startX) > 8;
      if (mode !== "resize") return;
      latest = Math.max(
        MIN,
        Math.min(
          MAX,
          startWidth + (e.clientX - startX) * (resizeSide === "left" ? 1 : -1),
        ),
      );
      if (frame === null) frame = requestAnimationFrame(apply);
    };
    const cleanup = () => {
      if (frame !== null) cancelAnimationFrame(frame);
      document.body.style.cursor = previous.cursor;
      document.body.style.userSelect = previous.select;
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
      window.removeEventListener("pointercancel", abort);
      window.removeEventListener("blur", abort);
      dragCleanup.current = null;
    };
    const abort = () => {
      cleanup();
      setWidth(startWidth);
    };
    const stop = (e: globalThis.PointerEvent) => {
      cleanup();
      if (mode === "resize") resize(latest);
      else
        dock(
          moved
            ? e.clientX < innerWidth / 2
              ? "left"
              : "right"
            : side === "left"
              ? "right"
              : "left",
        );
    };
    dragCleanup.current = cleanup;
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
    window.addEventListener("pointercancel", abort);
    window.addEventListener("blur", abort);
  };
  return {
    width,
    side,
    dock,
    resize,
    begin,
    style: { "--v2-sidebar-width": `${width}px` } as CSSProperties,
  };
}
