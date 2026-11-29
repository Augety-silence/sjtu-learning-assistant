/** 相对于播放器的浮层几何；边缘调整独立宽高，不锁定课件比例。 */
export type PaneRect = {
  left: number;
  top: number;
  width: number;
  height: number;
};
export type PaneBounds = { width: number; height: number };
export type PaneEdge = "n" | "s" | "e" | "w" | "ne" | "nw" | "se" | "sw";
export const paneEdges: PaneEdge[] = [
  "n",
  "s",
  "e",
  "w",
  "ne",
  "nw",
  "se",
  "sw",
];
const inset = 8;
const minWidth = 180;
const minHeight = 132;
const clamp = (value: number, low: number, high: number) =>
  Math.max(low, Math.min(value, high));
export function fitPane(rect: PaneRect, bounds: PaneBounds): PaneRect {
  const availableWidth = Math.max(1, bounds.width - inset * 2);
  const availableHeight = Math.max(1, bounds.height - inset * 2);
  const width = clamp(
    rect.width,
    Math.min(minWidth, availableWidth),
    availableWidth,
  );
  const height = clamp(
    rect.height,
    Math.min(minHeight, availableHeight),
    availableHeight,
  );
  return {
    width,
    height,
    left: clamp(
      rect.left,
      inset,
      Math.max(inset, bounds.width - width - inset),
    ),
    top: clamp(
      rect.top,
      inset,
      Math.max(inset, bounds.height - height - inset),
    ),
  };
}
export function initialPane(bounds: PaneBounds): PaneRect {
  const width = Math.min(640, bounds.width * 0.52);
  const height = Math.min(460, bounds.height * 0.7);
  return fitPane(
    {
      width,
      height,
      left: bounds.width - width - 12,
      top: bounds.height - height - 12,
    },
    bounds,
  );
}
export function resizePane(
  rect: PaneRect,
  edge: PaneEdge,
  dx: number,
  dy: number,
  bounds: PaneBounds,
): PaneRect {
  const right = rect.left + rect.width;
  const bottom = rect.top + rect.height;
  const lowWidth = Math.min(minWidth, Math.max(1, bounds.width - inset * 2));
  const lowHeight = Math.min(minHeight, Math.max(1, bounds.height - inset * 2));
  let { left, top } = rect;
  let nextRight = right;
  let nextBottom = bottom;
  if (edge.includes("w")) left = clamp(rect.left + dx, inset, right - lowWidth);
  if (edge.includes("n")) top = clamp(rect.top + dy, inset, bottom - lowHeight);
  if (edge.includes("e"))
    nextRight = clamp(right + dx, left + lowWidth, bounds.width - inset);
  if (edge.includes("s"))
    nextBottom = clamp(bottom + dy, top + lowHeight, bounds.height - inset);
  return fitPane(
    { left, top, width: nextRight - left, height: nextBottom - top },
    bounds,
  );
}
