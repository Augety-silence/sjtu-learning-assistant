const NAVIGATION_KEYS = new Set([
  "Tab",
  "ArrowUp",
  "ArrowDown",
  "ArrowLeft",
  "ArrowRight",
  "Home",
  "End",
  "PageUp",
  "PageDown",
]);

function isTextEditingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  if (target.tagName === "TEXTAREA") return true;
  if (target.tagName === "INPUT") {
    const type = (target as HTMLInputElement).type.toLowerCase();
    return ![
      "checkbox",
      "radio",
      "button",
      "submit",
      "reset",
      "range",
    ].includes(type);
  }
  return false;
}

/**
 * 区分指针点击/程序聚焦与真实键盘导航，避免 macOS WKWebView 在点击控件或
 * 关闭弹窗恢复焦点时弹出多余的黑框或系统蓝框，同时保留键盘 Tab 导航焦点可见性。
 */
export function installFocusModalityTracker(
  doc: Document = document,
  win: Window = window,
): () => void {
  const root = doc.documentElement;
  const setModality = (mode: "pointer" | "keyboard") => {
    if (root.dataset.inputModality !== mode) {
      root.dataset.inputModality = mode;
    }
  };

  setModality("pointer");

  const onPointer = () => setModality("pointer");
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    if (!NAVIGATION_KEYS.has(event.key)) return;
    if (event.key !== "Tab" && isTextEditingTarget(event.target)) return;
    setModality("keyboard");
  };

  win.addEventListener("pointerdown", onPointer, true);
  win.addEventListener("mousedown", onPointer, true);
  win.addEventListener("touchstart", onPointer, true);
  win.addEventListener("keydown", onKeyDown, true);

  return () => {
    win.removeEventListener("pointerdown", onPointer, true);
    win.removeEventListener("mousedown", onPointer, true);
    win.removeEventListener("touchstart", onPointer, true);
    win.removeEventListener("keydown", onKeyDown, true);
  };
}
