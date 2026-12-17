import {
  AlertCircle,
  CheckCircle2,
  Info,
  type LucideIcon,
  X,
} from "lucide-react";
import { AnimatePresence, motion, useIsPresent } from "motion/react";
import {
  type CSSProperties,
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { motionDuration, motionEase } from "@/lib/motion";

export type ToastKind = "success" | "error" | "info";

export interface ToastAction {
  label: string;
  onClick: () => void;
}

export interface ToastInput {
  id?: string;
  kind: ToastKind;
  message: string;
  duration?: number;
  // 只为等待用户决策的操作入口保留；普通通知仍有明确时长上限。
  persistent?: boolean;
  action?: ToastAction;
}

interface ToastItem extends ToastInput {
  id: string;
  revision: number;
  durationMs: number;
}

interface ToastTimer {
  timerId: number | null;
  remaining: number;
  startedAt: number;
  paused: boolean;
}

interface ToastApi {
  showToast: (toast: ToastInput) => string;
  dismissToast: (id: string) => void;
}

const ToastContext = createContext<ToastApi | null>(null);
const MAX_VISIBLE_TOASTS = 4;
const MAX_TOAST_DURATION_MS = 15_000;
const HOVER_READING_ALLOWANCE_MS = 5000;

const toastIcons: Record<ToastKind, LucideIcon> = {
  success: CheckCircle2,
  error: AlertCircle,
  info: Info,
};

function ToastCard({
  toast,
  dismiss,
  pause,
  resume,
  onFocusChange,
}: {
  toast: ToastItem;
  dismiss: () => void;
  pause: () => void;
  resume: () => void;
  onFocusChange: (focused: boolean) => void;
}) {
  const isPresent = useIsPresent();
  const invokedActionRevision = useRef<number | null>(null);
  const [hovered, setHovered] = useState(false);
  const [hoverExpired, setHoverExpired] = useState(false);
  const hoverRemaining = useRef(HOVER_READING_ALLOWANCE_MS);
  const [focusWithin, setFocusWithin] = useState(false);
  const paused = focusWithin || (hovered && !hoverExpired);
  const Icon = toastIcons[toast.kind];

  useEffect(() => {
    if (!hovered) return;
    if (hoverRemaining.current <= 0) {
      setHoverExpired(true);
      return;
    }
    const startedAt = Date.now();
    const timer = window.setTimeout(() => {
      hoverRemaining.current = 0;
      setHoverExpired(true);
    }, hoverRemaining.current);
    return () => {
      window.clearTimeout(timer);
      hoverRemaining.current = Math.max(
        0,
        hoverRemaining.current - (Date.now() - startedAt),
      );
    };
  }, [hovered]);

  useEffect(() => {
    if (paused) pause();
    else resume();
  }, [pause, paused, resume, toast.durationMs]);
  return (
    <motion.div
      className={`toast toast-${toast.kind}`}
      role={
        isPresent ? (toast.kind === "error" ? "alert" : "status") : undefined
      }
      aria-hidden={!isPresent}
      initial={{ opacity: 0.01, x: 10 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: 10 }}
      transition={{
        duration: isPresent ? motionDuration.enter : motionDuration.control,
        ease: motionEase.out,
      }}
      layout="position"
      data-paused={paused || undefined}
      style={{ "--toast-duration": `${toast.durationMs}ms` } as CSSProperties}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onFocusCapture={() => {
        setFocusWithin(true);
        onFocusChange(true);
      }}
      onBlurCapture={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) {
          setFocusWithin(false);
          onFocusChange(false);
        }
      }}
    >
      <Icon className="toast-icon" aria-hidden="true" />
      <p tabIndex={isPresent ? 0 : -1}>{toast.message}</p>
      <div className="toast-controls">
        {toast.action && (
          <button
            type="button"
            className="toast-action"
            disabled={!isPresent}
            onClick={() => {
              if (
                !isPresent ||
                invokedActionRevision.current === toast.revision
              )
                return;
              invokedActionRevision.current = toast.revision;
              toast.action?.onClick();
              dismiss();
            }}
          >
            {toast.action.label}
          </button>
        )}
        <button
          type="button"
          className="toast-close"
          aria-label="关闭通知"
          disabled={!isPresent}
          onClick={dismiss}
        >
          <X aria-hidden="true" />
        </button>
      </div>
      {toast.durationMs > 0 && (
        <span
          key={toast.revision}
          className="toast-progress"
          aria-hidden="true"
        />
      )}
    </motion.div>
  );
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const sequence = useRef(0);
  const focusedToast = useRef<string | null>(null);
  const timers = useRef(new Map<string, ToastTimer>());

  const dismissToast = useCallback((id: string) => {
    const runtime = timers.current.get(id);
    if (runtime?.timerId !== null && runtime?.timerId !== undefined) {
      window.clearTimeout(runtime.timerId);
    }
    timers.current.delete(id);
    if (focusedToast.current === id) focusedToast.current = null;
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);

  const startTimer = useCallback(
    (id: string, remaining: number) => {
      const timerId = window.setTimeout(() => dismissToast(id), remaining);
      timers.current.set(id, {
        timerId,
        remaining,
        startedAt: Date.now(),
        paused: false,
      });
    },
    [dismissToast],
  );

  const pauseToast = useCallback((id: string) => {
    const runtime = timers.current.get(id);
    if (!runtime || runtime.paused) return;
    if (runtime.timerId !== null) window.clearTimeout(runtime.timerId);
    timers.current.set(id, {
      timerId: null,
      remaining: Math.max(
        0,
        runtime.remaining - (Date.now() - runtime.startedAt),
      ),
      startedAt: runtime.startedAt,
      paused: true,
    });
  }, []);

  const resumeToast = useCallback(
    (id: string) => {
      const runtime = timers.current.get(id);
      if (!runtime || !runtime.paused) return;
      if (runtime.remaining <= 0) {
        dismissToast(id);
        return;
      }
      startTimer(id, runtime.remaining);
    },
    [dismissToast, startTimer],
  );

  const showToast = useCallback(
    (input: ToastInput) => {
      const revision = ++sequence.current;
      const id = input.id ?? `toast-${revision}`;
      const previousRuntime = timers.current.get(id);
      if (
        previousRuntime?.timerId !== null &&
        previousRuntime?.timerId !== undefined
      ) {
        window.clearTimeout(previousRuntime.timerId);
      }
      timers.current.delete(id);
      const durationMs =
        input.persistent === true && input.action
          ? 0
          : input.duration !== undefined &&
              Number.isFinite(input.duration) &&
              input.duration > 0
            ? Math.min(input.duration, MAX_TOAST_DURATION_MS)
            : input.kind === "error"
              ? 6500
              : 4500;
      setToasts((current) => {
        const next = { ...input, id, revision, durationMs };
        if (current.some((toast) => toast.id === id)) {
          return current.map((toast) => (toast.id === id ? next : toast));
        }
        const combined = [...current, next];
        const overflow = combined.length - MAX_VISIBLE_TOASTS;
        if (overflow <= 0) return combined;
        let removed = 0;
        return combined.filter((toast) => {
          if (toast.id !== focusedToast.current && removed < overflow) {
            removed += 1;
            return false;
          }
          return true;
        });
      });
      if (durationMs > 0) startTimer(id, durationMs);
      return id;
    },
    [startTimer],
  );

  // Layout cleanup runs before child effects can create new notifications.
  useLayoutEffect(() => {
    const visible = new Set(toasts.map((toast) => toast.id));
    for (const [id, runtime] of timers.current) {
      if (!visible.has(id)) {
        if (runtime.timerId !== null) window.clearTimeout(runtime.timerId);
        timers.current.delete(id);
      }
    }
  }, [toasts]);

  useEffect(
    () => () => {
      for (const runtime of timers.current.values()) {
        if (runtime.timerId !== null) window.clearTimeout(runtime.timerId);
      }
      timers.current.clear();
    },
    [],
  );

  const value = useMemo(
    () => ({ showToast, dismissToast }),
    [dismissToast, showToast],
  );

  return (
    <ToastContext.Provider value={value}>
      {children}
      {/* Portaled to body and exempt from useModalFocus so toasts raised while
          a modal is open remain announced, hoverable and dismissible. */}
      {createPortal(
        <div
          className="toast-viewport"
          data-modal-exempt=""
          aria-label="操作通知"
          aria-live="polite"
          aria-atomic="false"
        >
          <AnimatePresence initial={false}>
            {toasts.map((toast) => (
              <ToastCard
                key={toast.id}
                toast={toast}
                dismiss={() => dismissToast(toast.id)}
                pause={() => pauseToast(toast.id)}
                resume={() => resumeToast(toast.id)}
                onFocusChange={(focused) => {
                  if (focused) focusedToast.current = toast.id;
                  else if (focusedToast.current === toast.id)
                    focusedToast.current = null;
                }}
              />
            ))}
          </AnimatePresence>
        </div>,
        document.body,
      )}
    </ToastContext.Provider>
  );
}

export function useToast() {
  const context = useContext(ToastContext);
  if (!context) throw new Error("useToast 必须在 ToastProvider 内使用");
  return context;
}
