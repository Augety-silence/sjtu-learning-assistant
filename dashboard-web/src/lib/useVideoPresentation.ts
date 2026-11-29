import {
  type RefObject,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";

/** One portal destination for the entire player lifetime: switching fullscreen
 * moves its host, never destroys the media element or resets the stream. */
export function useVideoPresentation({
  fullscreen,
  source,
  mediaRef,
  menuOpen,
  onExit,
}: {
  fullscreen: boolean;
  source: string | null;
  mediaRef: RefObject<HTMLVideoElement | null>;
  menuOpen: boolean;
  onExit: () => void;
}) {
  const [host] = useState(() => document.createElement("div"));
  const slot = useRef<HTMLDivElement>(null);
  const timer = useRef<number | null>(null);
  const [controlsVisible, setVisible] = useState(true);
  const focused = useRef(false);
  const keyboardMode = useRef(false);
  const hoverControls = useRef(false);
  const clear = useCallback(() => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = null;
  }, []);
  const wake = useCallback(() => {
    clear();
    setVisible(true);
    if (
      !mediaRef.current?.paused &&
      !menuOpen &&
      !focused.current &&
      !hoverControls.current
    ) {
      timer.current = window.setTimeout(() => {
        timer.current = null;
        setVisible(false);
      }, 2400);
    }
  }, [clear, mediaRef, menuOpen]);
  useLayoutEffect(() => {
    const media = mediaRef.current;
    const playing = Boolean(media && !media.paused);
    const parent = fullscreen ? document.body : slot.current;
    if (parent && host.parentElement !== parent) {
      parent.append(host);
      // WebKit may pause a reparented element; retain playback without seeking or load().
      if (playing && media?.paused) void media.play().catch(() => undefined);
    }
    wake();
  }, [fullscreen, host, mediaRef, wake]);
  useEffect(
    () => () => {
      clear();
      host.remove();
    },
    [clear, host],
  );
  useEffect(() => {
    const media = mediaRef.current;
    focused.current = false;
    hoverControls.current = false;
    wake();
    if (!media || !source) return;
    media.addEventListener("play", wake);
    media.addEventListener("pause", wake);
    media.addEventListener("ended", wake);
    return () => {
      clear();
      media.removeEventListener("play", wake);
      media.removeEventListener("pause", wake);
      media.removeEventListener("ended", wake);
    };
  }, [source, mediaRef, wake, clear]);
  useEffect(() => {
    if (!fullscreen) return;
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !event.defaultPrevented && !menuOpen) {
        event.preventDefault();
        onExit();
      }
    };
    document.addEventListener("keydown", escape);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = overflow;
      document.removeEventListener("keydown", escape);
    };
  }, [fullscreen, menuOpen, onExit]);
  const activity = {
    onPointerMove: (event: React.PointerEvent) => {
      hoverControls.current =
        event.target instanceof Element &&
        Boolean(
          event.target.closest(
            ".v2-playback-controls,.video-player-tools,.video-caption-toggle",
          ),
        );
      wake();
    },
    onPointerLeave: () => {
      hoverControls.current = false;
      wake();
    },
    onPointerDown: () => {
      keyboardMode.current = false;
      focused.current = false;
      wake();
    },
    onKeyDownCapture: () => {
      keyboardMode.current = true;
      focused.current = true;
      wake();
    },
    onFocusCapture: () => {
      focused.current = keyboardMode.current;
      wake();
    },
    onBlurCapture: (event: React.FocusEvent) => {
      if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
        focused.current = false;
        wake();
      }
    },
  };
  return { host, slot, controlsVisible, activity };
}
