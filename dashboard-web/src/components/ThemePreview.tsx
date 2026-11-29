import { useId } from "react";
import type { ThemeMode } from "@/lib/types";
import "@/v2/theme-previews.css";

const palettes = {
  light: {
    page: "#ffffff",
    sidebar: "#f5f5f5",
    soft: "#eeeeee",
    line: "#dedede",
    ink: "#222222",
    accent: "#222222",
  },
  dark: {
    page: "#191919",
    sidebar: "#151515",
    soft: "#363636",
    line: "#3d3d3d",
    ink: "#f1f1f1",
    accent: "#f1f1f1",
  },
  aime: {
    page: "#ffffff",
    sidebar: "#f6f8f7",
    soft: "#dcece5",
    line: "#dce5df",
    ink: "#222222",
    accent: "#15816c",
  },
};

function Miniature({ mode }: { mode: keyof typeof palettes }) {
  const p = palettes[mode];
  return (
    <g>
      <rect width="240" height="144" fill={p.page} />
      <rect width="52" height="144" fill={p.sidebar} />
      <path d="M52 0v144M52 25h188" stroke={p.line} strokeWidth="1" />
      <rect x="10" y="12" width="12" height="12" rx="3" fill={p.accent} />
      <path
        d="M27 16h15M27 21h10"
        stroke={p.ink}
        strokeWidth="2"
        strokeLinecap="round"
      />
      <rect x="6" y="38" width="40" height="14" rx="3" fill={p.soft} />
      <path
        d="M13 45h25M13 64h22M13 82h25M13 100h19"
        stroke={p.ink}
        strokeWidth="2"
        strokeLinecap="round"
        opacity=".7"
      />
      <path
        d="M66 14h38"
        stroke={p.ink}
        strokeWidth="3"
        strokeLinecap="round"
      />
      <rect x="66" y="38" width="49" height="21" rx="4" fill={p.soft} />
      <rect x="122" y="38" width="49" height="21" rx="4" fill={p.soft} />
      <rect x="178" y="38" width="49" height="21" rx="4" fill={p.soft} />
      <path
        d="M70 73h53M70 85h119M70 96h103"
        stroke={p.ink}
        strokeWidth="2"
        strokeLinecap="round"
        opacity=".55"
      />
      <rect
        x="66"
        y="110"
        width="161"
        height="23"
        rx="5"
        fill={p.page}
        stroke={p.line}
      />
      <path
        d="M75 122h73"
        stroke={p.ink}
        strokeWidth="2"
        strokeLinecap="round"
        opacity=".35"
      />
      <rect x="209" y="117" width="10" height="10" rx="3" fill={p.accent} />
    </g>
  );
}

/** 小图呈现当前应用的实际导航、内容和输入区域；系统模式同时展示明暗。 */
export function ThemePreview({ mode }: { mode: ThemeMode }) {
  const id = useId().replaceAll(":", "");
  return (
    <svg
      className="theme-preview-image"
      data-preview-mode={mode}
      viewBox="0 0 240 144"
      aria-hidden="true"
    >
      {mode === "system" ? (
        <>
          <defs>
            <clipPath id={`${id}-left`}>
              <rect width="120" height="144" />
            </clipPath>
            <clipPath id={`${id}-right`}>
              <rect x="120" width="120" height="144" />
            </clipPath>
          </defs>
          <g clipPath={`url(#${id}-left)`}>
            <Miniature mode="light" />
          </g>
          <g clipPath={`url(#${id}-right)`}>
            <Miniature mode="dark" />
          </g>
        </>
      ) : (
        <Miniature mode={mode} />
      )}
    </svg>
  );
}
