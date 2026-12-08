import { type RefObject, useCallback, useEffect, useRef } from "react";
import { invoke } from "@/lib/api";
import { createBoundedReadPool } from "@/lib/boundedReadPool";

type Mount = Record<string, unknown> & { visible: boolean };
let viewportRevision = 0;

// Keep uncancelable bridge work counted after the UI timeout. A hide can bypass
// one stuck visible update; all later updates coalesce into the latest revision.
function mountWriter(onError: (error: unknown) => void) {
  let running = false;
  let hiding = false;
  let latest: Mount | undefined;
  const flush = () => {
    if (!latest || (latest.visible ? running || hiding : hiding)) return;
    const payload = latest;
    latest = undefined;
    const hidden = !payload.visible;
    if (hidden) hiding = true;
    else running = true;
    const timer = setTimeout(
      () => onError(new Error("网页面板未响应，请重新打开应用后重试。")),
      10_000,
    );
    const release = () => {
      clearTimeout(timer);
      if (hidden) hiding = false;
      else running = false;
      flush();
    };
    void invoke("campus_web_mount", payload).then(release, (error) => {
      onError(error);
      release();
    });
  };
  return (payload: Mount) => {
    latest = payload;
    flush();
  };
}

export function useCampusBrowserBridge<T extends { supported: boolean }>({
  viewport,
  active,
  nativeVisible = true,
  site,
  profile,
  onStatus,
  onError,
}: {
  viewport: RefObject<HTMLDivElement | null>;
  active: boolean;
  nativeVisible?: boolean;
  site: string;
  profile: string;
  onStatus: (value: T, requestedSite: string) => void;
  onError: (message: string) => void;
}) {
  const callbacks = useRef({ onStatus, onError });
  callbacks.current = { onStatus, onError };
  const live = useRef(true);
  const selectedSite = useRef(site);
  selectedSite.current = site;
  const reads = useRef(createBoundedReadPool(10_000));
  const writer = useRef<ReturnType<typeof mountWriter> | null>(null);
  if (!writer.current)
    writer.current = mountWriter((error) => {
      if (live.current)
        callbacks.current.onError(
          error instanceof Error ? error.message : "网页面板打开失败。",
        );
    });
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);
  const lastRect = useRef({ x: 0, y: 0, width: 320, height: 120 });
  const mount = useCallback(
    (visible = true) => {
      if (document.querySelector(".campus-login-viewport")) return;
      if (!viewport.current && visible) return;
      const bounds =
        viewport.current?.getBoundingClientRect() || lastRect.current;
      lastRect.current = {
        x: Math.max(0, bounds.x),
        y: Math.max(0, bounds.y),
        width: bounds.width,
        height: bounds.height,
      };
      const modal = Boolean(
        document.querySelector('[role="dialog"],[aria-modal="true"]'),
      );
      viewportRevision = Math.max(Date.now(), viewportRevision + 1);
      writer.current!({
        site,
        profile,
        lease_ms: 4000,
        rect: lastRect.current,
        visible:
          visible &&
          active &&
          nativeVisible &&
          !document.hidden &&
          !modal &&
          Boolean(viewport.current?.isConnected) &&
          bounds.width > 10 &&
          bounds.height > 10,
        detached: false,
        revision: viewportRevision,
      });
    },
    [viewport, site, profile, active, nativeVisible],
  );
  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    let waiting = false;
    const read = async () => {
      if (waiting || controller.signal.aborted || document.hidden) return;
      waiting = true;
      const requestedSite = selectedSite.current;
      try {
        const value = await reads.current<T>(
          "status",
          () => invoke<T>("campus_web_status"),
          controller.signal,
          "网页服务未响应，请稍后重试。",
        );
        if (
          !controller.signal.aborted &&
          selectedSite.current === requestedSite
        )
          callbacks.current.onStatus(value, requestedSite);
      } catch (error) {
        if (!controller.signal.aborted)
          callbacks.current.onError(
            error instanceof Error
              ? error.message
              : "网页服务暂不可用，请稍后重试。",
          );
      } finally {
        waiting = false;
      }
    };
    void read();
    const timer = window.setInterval(() => void read(), 1500);
    const visibility = () => {
      if (!document.hidden) void read();
    };
    document.addEventListener("visibilitychange", visibility);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [active, profile]);
  useEffect(() => {
    if (!active) {
      mount(false);
      return;
    }
    let alive = true;
    let frame = 0;
    const schedule = () => {
      if (!alive) return;
      window.cancelAnimationFrame(frame);
      frame = window.requestAnimationFrame(() => {
        if (alive) mount();
      });
    };
    const observer = new ResizeObserver(schedule);
    if (viewport.current) observer.observe(viewport.current);
    let hadModal = Boolean(
      document.querySelector('[role="dialog"],[aria-modal="true"]'),
    );
    const mutations = new MutationObserver(() => {
      const current = Boolean(
        document.querySelector('[role="dialog"],[aria-modal="true"]'),
      );
      if (current !== hadModal) {
        hadModal = current;
        schedule();
      }
    });
    mutations.observe(document.body, { childList: true, subtree: true });
    window.addEventListener("resize", schedule);
    window.addEventListener("scroll", schedule, true);
    document.addEventListener("visibilitychange", schedule);
    const heartbeat = window.setInterval(schedule, 1000);
    schedule();
    return () => {
      alive = false;
      observer.disconnect();
      mutations.disconnect();
      window.removeEventListener("resize", schedule);
      window.removeEventListener("scroll", schedule, true);
      document.removeEventListener("visibilitychange", schedule);
      window.clearInterval(heartbeat);
      window.cancelAnimationFrame(frame);
      mount(false);
    };
  }, [mount, viewport]);
}
