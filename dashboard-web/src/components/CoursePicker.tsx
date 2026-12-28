import { Check, ChevronDown } from "lucide-react";
import {
  type KeyboardEvent as ReactKeyboardEvent,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import type { VideoMenuPosition } from "./VideosView";

type CoursePopupPosition = VideoMenuPosition & {
  width: number;
  maxHeight: number;
};
function findScrollContainer(element: HTMLElement): HTMLElement | Window {
  let parent = element.parentElement;
  while (parent) {
    const { overflow, overflowY } = window.getComputedStyle(parent);
    if (/(auto|scroll|overlay)/.test(`${overflow} ${overflowY}`)) return parent;
    parent = parent.parentElement;
  }
  return element.closest<HTMLElement>(".workspace") ?? window;
}
export function CoursePicker({
  value,
  options,
  fallback,
  onChange,
}: {
  value?: number | null;
  options: Array<{
    id: number;
    name: string;
  }>;
  fallback: string;
  onChange?: (courseId: number) => void;
}) {
  const id = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const popupRef = useRef<HTMLDivElement>(null);
  const optionRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const selectedIndex = Math.max(
    0,
    options.findIndex((option) => option.id === value),
  );
  const [open, setOpen] = useState(false);
  const [popupPosition, setPopupPosition] =
    useState<CoursePopupPosition | null>(null);
  const [activeIndex, setActiveIndex] = useState(selectedIndex);
  const current = options.find((option) => option.id === value);
  useEffect(() => setActiveIndex(selectedIndex), [selectedIndex]);
  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as Node;
      if (
        !rootRef.current?.contains(target) &&
        !popupRef.current?.contains(target)
      )
        setOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, [open]);
  useEffect(() => {
    if (!open || !rootRef.current) return;
    const closeOnPositionChange = () => setOpen(false);
    const scrollContainer = findScrollContainer(rootRef.current);
    const visualViewport = window.visualViewport;
    scrollContainer.addEventListener("scroll", closeOnPositionChange, {
      passive: true,
    });
    window.addEventListener("resize", closeOnPositionChange);
    visualViewport?.addEventListener("resize", closeOnPositionChange);
    visualViewport?.addEventListener("scroll", closeOnPositionChange);
    return () => {
      scrollContainer.removeEventListener("scroll", closeOnPositionChange);
      window.removeEventListener("resize", closeOnPositionChange);
      visualViewport?.removeEventListener("resize", closeOnPositionChange);
      visualViewport?.removeEventListener("scroll", closeOnPositionChange);
    };
  }, [open]);
  useEffect(() => {
    if (open) optionRefs.current[activeIndex]?.focus();
  }, [activeIndex, open]);
  const close = (restoreFocus = false) => {
    setOpen(false);
    setPopupPosition(null);
    if (restoreFocus)
      window.requestAnimationFrame(() => triggerRef.current?.focus());
  };
  const select = (index: number) => {
    const option = options[index];
    if (option) onChange?.(option.id);
    close(true);
  };
  const move = (index: number) => {
    if (options.length)
      setActiveIndex((index + options.length) % options.length);
  };
  const positionPopup = () => {
    const trigger = triggerRef.current;
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    const viewport = window.visualViewport;
    const viewportTop = viewport?.offsetTop ?? 0;
    const viewportLeft = viewport?.offsetLeft ?? 0;
    const viewportWidth = viewport?.width ?? window.innerWidth;
    const viewportHeight = viewport?.height ?? window.innerHeight;
    const edge = 8;
    const gap = 6;
    const width = Math.min(Math.max(280, rect.width), viewportWidth - edge * 2);
    const desiredHeight = Math.min(320, options.length * 44 + 10);
    const below = viewportTop + viewportHeight - rect.bottom - edge - gap;
    const above = rect.top - viewportTop - edge - gap;
    const direction =
      below < Math.min(desiredHeight, 220) && above > below ? "up" : "down";
    const maxHeight = Math.max(
      96,
      Math.min(desiredHeight, direction === "down" ? below : above),
    );
    const left = Math.min(
      Math.max(rect.left, viewportLeft + edge),
      viewportLeft + viewportWidth - width - edge,
    );
    setPopupPosition({
      direction,
      width,
      maxHeight,
      left,
      top:
        direction === "down"
          ? rect.bottom + gap
          : Math.max(viewportTop + edge, rect.top - gap - maxHeight),
    });
  };
  const openPopup = () => {
    positionPopup();
    setOpen(true);
  };
  const onTriggerKeyDown = (event: ReactKeyboardEvent<HTMLButtonElement>) => {
    if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      setActiveIndex(
        event.key === "ArrowUp" || event.key === "End"
          ? options.length - 1
          : event.key === "Home"
            ? 0
            : selectedIndex,
      );
      openPopup();
    }
    if (event.key === "Escape" && open) {
      event.preventDefault();
      close(true);
    }
  };
  const onOptionKeyDown = (event: ReactKeyboardEvent<HTMLButtonElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      close(true);
    } else if (event.key === "ArrowDown") {
      event.preventDefault();
      move(activeIndex + 1);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      move(activeIndex - 1);
    } else if (event.key === "Home") {
      event.preventDefault();
      move(0);
    } else if (event.key === "End") {
      event.preventDefault();
      move(options.length - 1);
    } else if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      select(activeIndex);
    } else if (event.key === "Tab") {
      event.preventDefault();
      close(true);
    }
  };
  if (options.length <= 1)
    return (
      <strong className="video-course-readonly">
        {current?.name ?? fallback}
      </strong>
    );
  return (
    <div className="video-course-picker" ref={rootRef}>
      <button
        ref={triggerRef}
        type="button"
        className="video-course-trigger"
        role="combobox"
        aria-label="选择课程"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={`${id}-options`}
        onClick={() => (open ? close() : openPopup())}
        onKeyDown={onTriggerKeyDown}
      >
        <span title={current?.name ?? fallback}>
          {current?.name ?? fallback}
        </span>
        <ChevronDown aria-hidden="true" />
      </button>
      {open &&
        popupPosition &&
        createPortal(
          <div
            ref={popupRef}
            id={`${id}-options`}
            className={`video-course-popup is-open-${popupPosition.direction}`}
            style={{
              top: popupPosition.top,
              left: popupPosition.left,
              width: popupPosition.width,
              maxHeight: popupPosition.maxHeight,
            }}
            role="listbox"
            aria-label="课程列表"
          >
            {options.map((option, index) => (
              <button
                key={option.id}
                ref={(node) => {
                  optionRefs.current[index] = node;
                }}
                id={`${id}-option-${option.id}`}
                type="button"
                role="option"
                aria-label={option.name}
                aria-selected={option.id === value}
                tabIndex={index === activeIndex ? 0 : -1}
                className={option.id === value ? "is-selected" : ""}
                title={option.name}
                onFocus={() => setActiveIndex(index)}
                onMouseEnter={() => setActiveIndex(index)}
                onKeyDown={onOptionKeyDown}
                onClick={() => select(index)}
              >
                <span>{option.name}</span>
                {option.id === value && <Check aria-hidden="true" />}
              </button>
            ))}
          </div>,
          document.body,
        )}
    </div>
  );
}
