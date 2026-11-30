import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { motionDuration, motionEase } from "@/lib/motion";

const css = readFileSync(
  new URL("../v2/shared-motion.css", import.meta.url),
  "utf8",
);
const mainSource = readFileSync(
  new URL("../main.tsx", import.meta.url),
  "utf8",
);

describe("motion contract", () => {
  it("当前页面淡入仅改变透明度，减少动效时停用", () => {
    expect(css).toContain("content-reveal-in");
    expect(css).toContain("@media (prefers-reduced-motion: reduce)");
  });

  it("keeps JavaScript motion values aligned with CSS tokens", () => {
    expect(motionDuration).toEqual({
      instant: 0.08,
      fast: 0.12,
      control: 0.16,
      enter: 0.22,
      panel: 0.24,
      contentReveal: 0.2,
      loadedReveal: 0.24,
      overlayEnter: 0.22,
      popoverEnter: 0.2,
      detailReveal: 0.22,
    });
    expect(motionEase.out).toEqual([0.22, 0.8, 0.22, 1]);
    expect(css).toContain("--motion-instant:80ms");
    expect(css).toContain("--motion-fast:120ms");
    expect(css).toContain("--motion-control:160ms");
    expect(css).toContain("--motion-enter:220ms");
    expect(css).toContain("--motion-panel:240ms");
    expect(css).toContain("--ease-motion-out:cubic-bezier(.22,.8,.22,1)");
  });

  it("honors the user reduced-motion preference for JavaScript motion", () => {
    expect(mainSource).toContain('<MotionConfig reducedMotion="user">');
  });
});
