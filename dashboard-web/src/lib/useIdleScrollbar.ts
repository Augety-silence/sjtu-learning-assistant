import { useEffect, useRef } from "react";

/** Keep scrollbar geometry stable; reveal the thumb only while interacting. */
export function useIdleScrollbar() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let pressed = false;
    const hideLater = () => {
      clearTimeout(timer);
      if (!pressed)
        timer = setTimeout(() => {
          element.removeAttribute("data-scroll-active");
        }, 1000);
    };
    const reveal = () => {
      element.dataset.scrollActive = "true";
      hideLater();
    };
    const press = () => {
      pressed = true;
      reveal();
    };
    const release = () => {
      pressed = false;
      hideLater();
    };
    for (const event of ["scroll", "wheel", "pointermove", "pointerenter"]) {
      element.addEventListener(event, reveal, { passive: true });
    }
    element.addEventListener("pointerdown", press);
    window.addEventListener("pointerup", release);
    window.addEventListener("pointercancel", release);
    window.addEventListener("blur", release);
    return () => {
      clearTimeout(timer);
      element.removeAttribute("data-scroll-active");
      for (const event of ["scroll", "wheel", "pointermove", "pointerenter"]) {
        element.removeEventListener(event, reveal);
      }
      element.removeEventListener("pointerdown", press);
      window.removeEventListener("pointerup", release);
      window.removeEventListener("pointercancel", release);
      window.removeEventListener("blur", release);
    };
  }, []);
  return ref;
}
