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
  const pointerActive = useRef(false);
  const openMenu = useRef(menuOpen);
  const previousMenu = useRef(false);
  openMenu.current = menuOpen;
  const clear = useCallback(() => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = null;
  }, []);
  const wake = useCallback(() => {
    clear();
    setVisible(true);
    if (
      !mediaRef.current?.paused &&
      !mediaRef.current?.ended &&
      !openMenu.current &&
      !focused.current &&
      !pointerActive.current
    ) {
      timer.current = window.setTimeout(() => {
        timer.current = null;
        setVisible(false);
      }, 3000);
    }
  }, [clear, mediaRef]);
  useLayoutEffect(() => {
    const media = mediaRef.current;
    const playing = Boolean(media && !media.paused);
    const parent = fullscreen ? document.body : slot.current;
    if (parent && host.parentElement !== parent) {
      parent.append(host);
      // WebKit may pause a reparented element; retain playback without seeking or load().
      if (playing && media?.paused) void media.play().catch(() => undefined);
    }
    clear();
    setVisible(!media || media.paused || openMenu.current || focused.current);
  }, [fullscreen, host, mediaRef, clear]);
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
    pointerActive.current = false;
    const play = () => {
      clear();
      setVisible(openMenu.current || focused.current || pointerActive.current);
    };
    if (media && !media.paused) play();
    else wake();
    if (!media || !source) return;
    media.addEventListener("play", play);
    media.addEventListener("pause", wake);
    media.addEventListener("ended", wake);
    return () => {
      clear();
      media.removeEventListener("play", play);
      media.removeEventListener("pause", wake);
      media.removeEventListener("ended", wake);
    };
  }, [source, mediaRef, wake, clear]);
  useEffect(() => {
    if (menuOpen || previousMenu.current) wake();
    previousMenu.current = menuOpen;
  }, [menuOpen, mediaRef, wake]);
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
    onPointerMove: () => wake(),
    onPointerLeave: () => {
      pointerActive.current = false;
      wake();
    },
    onPointerDown: (event: React.PointerEvent) => {
      keyboardMode.current = false;
      focused.current = false;
      pointerActive.current =
        event.target instanceof Element &&
        Boolean(event.target.closest('input[type="range"]'));
      wake();
    },
    onPointerUp: () => {
      pointerActive.current = false;
      wake();
    },
    onPointerCancel: () => {
      pointerActive.current = false;
      wake();
    },
    onKeyDownCapture: () => {
      keyboardMode.current = true;
      focused.current = Boolean(
        document.activeElement?.closest(
          ".v2-playback-controls,.video-player-tools,.video-caption-toggle",
        ),
      );
      wake();
    },
    onFocusCapture: (event: React.FocusEvent) => {
      focused.current =
        keyboardMode.current &&
        event.target instanceof Element &&
        Boolean(
          event.target.closest(
            ".v2-playback-controls,.video-player-tools,.video-caption-toggle",
          ),
        );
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
