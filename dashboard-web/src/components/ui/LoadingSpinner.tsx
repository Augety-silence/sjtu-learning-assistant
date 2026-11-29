import { LoaderCircle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import "./loading-spinner.css";

/** 固定正方形外框负责旋转，图标自身保持完整 viewBox，避免小尺寸圆弧偏心。 */
export function LoadingSpinner({ size = 16 }: { size?: number }) {
  const root = useRef<HTMLSpanElement>(null);
  const [active, setActive] = useState(true);
  useEffect(() => {
    let visible = true;
    const refresh = () =>
      setActive(visible && document.visibilityState !== "hidden");
    const observer =
      typeof IntersectionObserver === "undefined"
        ? null
        : new IntersectionObserver(([entry]) => {
            visible = entry?.isIntersecting ?? true;
            refresh();
          });
    if (root.current) observer?.observe(root.current);
    document.addEventListener("visibilitychange", refresh);
    refresh();
    return () => {
      observer?.disconnect();
      document.removeEventListener("visibilitychange", refresh);
    };
  }, []);
  return (
    <span
      ref={root}
      className="loading-spinner"
      data-active={active}
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      <LoaderCircle className="loading-spinner-glyph" />
    </span>
  );
}
