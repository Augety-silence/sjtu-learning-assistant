import { Maximize2, Minimize2, Move, X } from "lucide-react";
import {
  type ReactNode,
  type PointerEvent as ReactPointerEvent,
  type RefObject,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import {
  fitPane,
  initialPane,
  type PaneBounds,
  type PaneEdge,
  type PaneRect,
  paneEdges,
  resizePane,
} from "@/lib/floatingPane";
import "@/components/video-slide-pane.css";

const edgeLabels: Record<PaneEdge, string> = {
  n: "上",
  s: "下",
  e: "右",
  w: "左",
  ne: "右上",
  nw: "左上",
  se: "右下",
  sw: "左下",
};
type Gesture = {
  pointerId: number;
  x: number;
  y: number;
  rect: PaneRect;
  edge?: PaneEdge;
  target: HTMLElement;
};

/** 只更新浮层自身几何；拖动不使整个播放器或字幕树逐帧重渲染。 */
export function VideoSlidePane({
  open,
  containerRef,
  title,
  footer,
  children,
  onClose,
  maximized,
  onToggleMaximized,
  minimal = false,
}: {
  open: boolean;
  containerRef: RefObject<HTMLDivElement | null>;
  title: string;
  footer: ReactNode;
  children: ReactNode;
  onClose: () => void;
  maximized: boolean;
  onToggleMaximized: () => void;
  minimal?: boolean;
}) {
  const pane = useRef<HTMLElement>(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  const rect = useRef<PaneRect | null>(null);
  const gesture = useRef<Gesture | null>(null);
  const frame = useRef<number | null>(null);
  const [bounds, setBounds] = useState<PaneBounds>({ width: 640, height: 400 });
  const [active, setActive] = useState(false);
  const paint = () => {
    if (!pane.current || !rect.current || maximized) return;
    Object.assign(pane.current.style, {
      left: `${rect.current.left}px`,
      top: `${rect.current.top}px`,
      width: `${rect.current.width}px`,
      height: `${rect.current.height}px`,
    });
  };
  const schedulePaint = () => {
    if (frame.current !== null) return;
    frame.current = requestAnimationFrame(() => {
      frame.current = null;
      paint();
    });
  };
  useLayoutEffect(() => {
    if (!open) return;
    const container = containerRef.current;
    const measure = () => {
      const box = container?.getBoundingClientRect();
      const next = {
        width: box?.width || window.innerWidth,
        height: box?.height || window.innerHeight,
      };
      setBounds(next);
      rect.current = fitPane(rect.current ?? initialPane(next), next);
      gesture.current = null;
      setActive(false);
    };
    measure();
    const observer =
      typeof ResizeObserver === "undefined"
        ? null
        : new ResizeObserver(measure);
    if (container) observer?.observe(container);
    window.addEventListener("resize", measure);
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !document.fullscreenElement)
        closeRef.current();
    };
    document.addEventListener("keydown", escape);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", measure);
      document.removeEventListener("keydown", escape);
      gesture.current = null;
      if (frame.current !== null) cancelAnimationFrame(frame.current);
      frame.current = null;
    };
  }, [open, containerRef]);
  useLayoutEffect(() => {
    paint();
  });
  const stop = (event: ReactPointerEvent<HTMLElement>) => {
    const current = gesture.current;
    if (!current || current.pointerId !== event.pointerId) return;
    gesture.current = null;
    if (frame.current !== null) cancelAnimationFrame(frame.current);
    frame.current = null;
    paint();
    if (current.target.hasPointerCapture?.(current.pointerId))
      current.target.releasePointerCapture(current.pointerId);
    setActive(false);
  };
  const start = (event: ReactPointerEvent<HTMLElement>, edge?: PaneEdge) => {
    if (
      maximized ||
      gesture.current ||
      event.button !== 0 ||
      event.isPrimary === false
    )
      return;
    if (
      !edge &&
      !event.currentTarget.classList.contains("video-slide-pane-drag") &&
      (event.target as HTMLElement).closest(
        "button, input, textarea, select, a, [role=separator]",
      )
    )
      return;
    event.preventDefault();
    event.stopPropagation();
    const current = rect.current ?? initialPane(bounds);
    gesture.current = {
      pointerId: event.pointerId,
      x: event.clientX,
      y: event.clientY,
      rect: current,
      edge,
      target: event.currentTarget,
    };
    event.currentTarget.setPointerCapture?.(event.pointerId);
    setActive(true);
  };
  const move = (event: ReactPointerEvent<HTMLElement>) => {
    const current = gesture.current;
    if (!current || current.pointerId !== event.pointerId) return;
    const dx = event.clientX - current.x,
      dy = event.clientY - current.y;
    rect.current = current.edge
      ? resizePane(current.rect, current.edge, dx, dy, bounds)
      : fitPane(
          {
            ...current.rect,
            left: current.rect.left + dx,
            top: current.rect.top + dy,
          },
          bounds,
        );
    schedulePaint();
  };
  const keyboardMove = (
    event: React.KeyboardEvent<HTMLElement>,
    edge?: PaneEdge,
  ) => {
    if (maximized || !event.key.startsWith("Arrow") || (!edge && !event.altKey))
      return;
    event.preventDefault();
    const delta = event.shiftKey ? 40 : 10;
    const dx =
      event.key === "ArrowLeft"
        ? -delta
        : event.key === "ArrowRight"
          ? delta
          : 0;
    const dy =
      event.key === "ArrowUp" ? -delta : event.key === "ArrowDown" ? delta : 0;
    const current = rect.current ?? initialPane(bounds);
    rect.current = edge
      ? resizePane(current, edge, dx, dy, bounds)
      : fitPane(
          { ...current, left: current.left + dx, top: current.top + dy },
          bounds,
        );
    paint();
  };
  if (!open) return null;
  const current = fitPane(rect.current ?? initialPane(bounds), bounds);
  return createPortal(
    <aside
      ref={pane}
      className={`video-slide-pane video-slide-pane-free${minimal ? " video-slide-pane-minimal" : ""}${maximized ? " is-maximized" : ""}${active ? " is-manipulating" : ""}`}
      role="dialog"
      aria-label="PPT 同步分屏"
      style={
        maximized ? { left: 0, top: 0, width: "100%", height: "100%" } : current
      }
      onPointerMove={move}
      onPointerUp={stop}
      onPointerCancel={stop}
      onLostPointerCapture={stop}
    >
      <header
        className="video-slide-pane-header"
        onPointerDown={(event) => start(event)}
        onDoubleClick={(event) => {
          event.stopPropagation();
          if (!(event.target as HTMLElement).closest("button"))
            onToggleMaximized();
        }}
      >
        <button
          type="button"
          className="video-slide-pane-drag"
          aria-label="拖动 PPT 分屏"
          title={`拖动课件；Alt + 方向键移动${minimal ? ` · ${title}` : ""}`}
          onPointerDown={(event) => start(event)}
          onKeyDown={(event) => keyboardMove(event)}
        >
          <Move aria-hidden="true" />
        </button>
        <div className="video-slide-pane-title">
          {!minimal && (
            <>
              <strong>PPT 同步分屏</strong>
              <span title={title}>{title}</span>
            </>
          )}
        </div>
        <button
          type="button"
          className="video-slide-pane-close"
          aria-label={maximized ? "还原 PPT 分屏" : "放大 PPT 分屏"}
          title={maximized ? "还原课件大小" : "放大课件"}
          onClick={onToggleMaximized}
        >
          {maximized ? (
            <Minimize2 aria-hidden="true" />
          ) : (
            <Maximize2 aria-hidden="true" />
          )}
        </button>
        <button
          type="button"
          className="video-slide-pane-close"
          aria-label="关闭 PPT 分屏"
          title="关闭课件（Esc）"
          onClick={onClose}
        >
          <X aria-hidden="true" />
        </button>
      </header>
      <div
        className="video-slide-pane-content"
        aria-live="polite"
        onPointerDown={(event) => start(event)}
      >
        {children}
      </div>
      {!minimal && (
        <footer className="video-slide-pane-footer">{footer}</footer>
      )}
      {!maximized &&
        paneEdges.map((edge) => (
          <div
            key={edge}
            className={`video-slide-pane-edge edge-${edge}`}
            role="separator"
            aria-label={`调整 PPT 分屏${edgeLabels[edge]}边缘`}
            aria-orientation={
              edge === "e" || edge === "w" ? "vertical" : "horizontal"
            }
            tabIndex={0}
            onPointerDown={(event) => start(event, edge)}
            onKeyDown={(event) => keyboardMove(event, edge)}
          />
        ))}
    </aside>,
    containerRef.current ?? document.body,
  );
}
