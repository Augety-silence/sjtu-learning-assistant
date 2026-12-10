export type GalleryBox = { x: number; y: number; w: number; h: number };
/** 统一转换嵌套iframe内的真实控件坐标，保持高亮与点击处重合。 */
export function galleryTargetBox(
  target: Element,
  root: HTMLIFrameElement,
): GalleryBox {
  const box = target.getBoundingClientRect();
  let x = box.x,
    y = box.y,
    doc = target.ownerDocument;
  for (let depth = 0; depth < 4 && doc !== root.contentDocument; depth++) {
    const parentFrame = doc.defaultView?.frameElement;
    if (!parentFrame) break;
    const offset = parentFrame.getBoundingClientRect();
    x += offset.x;
    y += offset.y;
    doc = parentFrame.ownerDocument;
  }
  return { x, y, w: box.width, h: box.height };
}
export function watchGalleryClicks(
  root: HTMLIFrameElement,
  onClick: (box: GalleryBox, label: string) => void,
  onDialog?: () => void,
): () => void {
  const cleanups: (() => void)[] = [];
  const watch = (doc: Document, depth = 0) => {
    if (depth > 3) return;
    const listener = (event: MouseEvent) => {
      const target = event.target as Element | null;
      const control = target?.closest(
        "button,a,input,textarea,select,[role='button']",
      );
      if (!control) return;
      const box = galleryTargetBox(control, root);
      const label =
        control.getAttribute("aria-label") ||
        control.textContent?.trim() ||
        "输入";
      onClick(box, label.slice(0, 34));
    };
    doc.addEventListener("click", listener, true);
    cleanups.push(() => doc.removeEventListener("click", listener, true));
    if (onDialog && doc.body && doc.defaultView) {
      const known = new WeakSet<Element>(
        doc.querySelectorAll("[role='dialog'],[role='alertdialog']"),
      );
      const observer = new doc.defaultView.MutationObserver(() => {
        for (const dialog of doc.querySelectorAll(
          "[role='dialog'],[role='alertdialog']",
        )) {
          if (known.has(dialog)) continue;
          known.add(dialog);
          const box = dialog.getBoundingClientRect();
          const style = doc.defaultView!.getComputedStyle(dialog);
          if (
            box.width &&
            box.height &&
            style.display !== "none" &&
            style.visibility !== "hidden"
          )
            onDialog();
        }
      });
      observer.observe(doc.body, { childList: true, subtree: true });
      cleanups.push(() => observer.disconnect());
    }
    for (const child of doc.querySelectorAll("iframe"))
      try {
        if (child.contentDocument) watch(child.contentDocument, depth + 1);
      } catch {}
  };
  try {
    if (root.contentDocument) watch(root.contentDocument);
  } catch {}
  return () => cleanups.forEach((cleanup) => cleanup());
}
