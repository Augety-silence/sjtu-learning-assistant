import {
  type RefObject,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { invoke } from "@/lib/api";
import { createBoundedReadPool } from "@/lib/boundedReadPool";
import {
  browserProfilePresentation,
  browserWindowRequested,
  type CampusBrowserCapability,
  type CampusBrowserPresentation,
  campusPresentationEvent,
} from "@/lib/campusBrowserPresentation";
import {
  type CampusBrowserMode,
  presentCampusBrowser,
} from "@/lib/campusBrowserWindow";
import { uiClock } from "@/lib/uiClock";

type Mount = Record<string, unknown> & { visible: boolean };
let viewportRevision = 0;

// Keep uncancelable bridge work counted after the UI timeout. A hide can bypass
// one stuck visible update; all later updates coalesce into the latest revision.
function mountWriter(
  onError: (error: unknown, owner: object) => void,
  onSuccess?: (owner: object) => void,
) {
  let running = false;
  let hiding = false;
  let latest: { payload: Mount; owner: object } | undefined;
  const flush = () => {
    if (!latest || (latest.payload.visible ? running || hiding : hiding))
      return;
    const { payload, owner } = latest;
    latest = undefined;
    const hidden = !payload.visible;
    if (hidden) hiding = true;
    else running = true;
    const timer = setTimeout(
      () => onError(new Error("网页面板未响应，请重新打开应用后重试。"), owner),
      10_000,
    );
    const release = () => {
      clearTimeout(timer);
      if (hidden) hiding = false;
      else running = false;
      flush();
    };
    void invoke("campus_web_mount", payload).then(
      () => {
        if (!hidden) onSuccess?.(owner);
        release();
      },
      (error) => {
        onError(error, owner);
        release();
      },
    );
  };
  const write = (payload: Mount, owner: object) => {
    latest = { payload, owner };
    flush();
  };
  return {
    write,
    discard: (profile: string, site?: string) => {
      if (
        latest?.payload.profile === profile &&
        (!site || latest.payload.site === site)
      )
        latest = undefined;
    },
  };
}

export function useCampusBrowserBridge<
  T extends { supported: boolean } & CampusBrowserCapability,
>({
  viewport,
  active,
  nativeVisible = true,
  site,
  profile,
  onStatus,
  onError,
  onMountSuccess,
}: {
  viewport: RefObject<HTMLDivElement | null>;
  active: boolean;
  nativeVisible?: boolean;
  site: string;
  profile: string;
  onStatus: (value: T, requestedSite: string) => void;
  onError: (message: string) => void;
  onMountSuccess?: () => void;
}) {
  const callbacks = useRef({ onStatus, onError, onMountSuccess });
  callbacks.current = { onStatus, onError, onMountSuccess };
  const live = useRef(true);
  const mountContext = useRef({ active, nativeVisible, site, profile });
  if (
    mountContext.current.active !== active ||
    mountContext.current.nativeVisible !== nativeVisible ||
    mountContext.current.site !== site ||
    mountContext.current.profile !== profile
  )
    mountContext.current = { active, nativeVisible, site, profile };
  const owner = mountContext.current;
  const selectedSite = useRef(site);
  selectedSite.current = site;
  const reads = useRef(createBoundedReadPool(10_000));
  const writer = useRef<ReturnType<typeof mountWriter> | null>(null);
  if (!writer.current)
    writer.current = mountWriter(
      (error, requestedOwner) => {
        if (
          live.current &&
          mountContext.current.active &&
          mountContext.current.nativeVisible &&
          !browserWindowRequested(
            mountContext.current.profile,
            mountContext.current.site,
          ) &&
          mountContext.current === requestedOwner
        )
          callbacks.current.onError(
            error instanceof Error ? error.message : "网页面板打开失败。",
          );
      },
      (requestedOwner) => {
        if (
          live.current &&
          mountContext.current.active &&
          mountContext.current.nativeVisible &&
          mountContext.current === requestedOwner
        )
          callbacks.current.onMountSuccess?.();
      },
    );
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);
  const capability = useRef<CampusBrowserPresentation | null>(null);
  const [presentation, setPresentation] =
    useState<CampusBrowserPresentation | null>(null);
  const [presenting, setPresenting] = useState(false);
  const detachedPresentation = presentation === "detached";
  const mounted = useRef(false);
  const lastRect = useRef({ x: 0, y: 0, width: 320, height: 120 });
  const mount = useCallback(
    (visible = true) => {
      if (
        browserWindowRequested(profile, site) ||
        capability.current === "detached"
      ) {
        mounted.current = false;
        writer.current?.discard(profile, site);
        return;
      }
      const loginViewport = document.querySelector<HTMLElement>(
        ".campus-login-viewport",
      );
      if (loginViewport) {
        const sameTarget =
          loginViewport.dataset.campusProfile === profile &&
          loginViewport.dataset.campusSite === site;
        if (!sameTarget && mounted.current) {
          mounted.current = false;
          viewportRevision = Math.max(Date.now(), viewportRevision + 1);
          writer.current?.write(
            {
              site,
              profile,
              lease_ms: 4000,
              rect: lastRect.current,
              viewport: {
                width: Math.max(1, window.innerWidth || 1),
                height: Math.max(1, window.innerHeight || 1),
              },
              fit_content: true,
              visible: false,
              detached: false,
              revision: viewportRevision,
            },
            owner,
          );
        } else {
          mounted.current = false;
        }
        return;
      }
      if (visible && capability.current !== "embedded") return;
      if (!visible && !mounted.current) return;
      if (!viewport.current && visible) return;
      const bounds =
        viewport.current?.getBoundingClientRect() || lastRect.current;
      const clientWidth = Math.max(1, window.innerWidth || 1);
      const clientHeight = Math.max(1, window.innerHeight || 1);
      const values = [bounds.x, bounds.y, bounds.width, bounds.height];
      const left = Math.max(0, Math.min(clientWidth, bounds.x));
      const top = Math.max(0, Math.min(clientHeight, bounds.y));
      const right = Math.max(0, Math.min(clientWidth, bounds.x + bounds.width));
      const bottom = Math.max(
        0,
        Math.min(clientHeight, bounds.y + bounds.height),
      );
      const geometryVisible =
        values.every(Number.isFinite) && right - left > 10 && bottom - top > 10;
      if (geometryVisible) {
        lastRect.current = {
          x: left,
          y: top,
          width: right - left,
          height: bottom - top,
        };
      }
      const modal = Boolean(
        document.querySelector('[role="dialog"],[aria-modal="true"]'),
      );
      viewportRevision = Math.max(Date.now(), viewportRevision + 1);
      mounted.current = true;
      writer.current?.write(
        {
          site,
          profile,
          lease_ms: 4000,
          rect: lastRect.current,
          viewport: { width: clientWidth, height: clientHeight },
          fit_content: true,
          visible:
            visible &&
            active &&
            nativeVisible &&
            !document.hidden &&
            !modal &&
            Boolean(viewport.current?.isConnected) &&
            geometryVisible,
          detached: false,
          revision: viewportRevision,
        },
        owner,
      );
    },
    [viewport, site, profile, active, nativeVisible, owner],
  );
  const currentMount = useRef(mount);
  currentMount.current = mount;
  useEffect(() => {
    const changed = (event: Event) => {
      const detail = (
        event as CustomEvent<{
          profile: string;
          site?: string;
          detached: boolean;
        }>
      ).detail;
      if (detail?.profile !== profile || (detail.site && detail.site !== site))
        return;
      capability.current = detail.detached ? "detached" : "embedded";
      setPresentation(capability.current);
      if (detail.detached) {
        mounted.current = false;
        writer.current?.discard(profile, site);
      } else if (active) currentMount.current();
    };
    window.addEventListener(campusPresentationEvent, changed);
    return () => window.removeEventListener(campusPresentationEvent, changed);
  }, [profile, site, active]);
  const present = async (mode: CampusBrowserMode) => {
    if (presenting || !active) return;
    const owner = mountContext.current;
    setPresenting(true);
    try {
      const next = await presentCampusBrowser(site, profile, mode);
      if (live.current && mountContext.current === owner) {
        capability.current = next.presentation;
        setPresentation(next.presentation);
        if (next.presentation === "embedded") currentMount.current();
      }
    } catch (reason) {
      if (live.current && mountContext.current === owner)
        callbacks.current.onError(
          reason instanceof Error ? reason.message : "网页窗口切换失败。",
        );
    } finally {
      if (live.current) setPresenting(false);
    }
  };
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
        ) {
          const previous = capability.current;
          capability.current = browserProfilePresentation(
            value,
            profile,
            null,
            true,
            requestedSite,
          );
          setPresentation(capability.current);
          callbacks.current.onStatus(value, requestedSite);
          if (capability.current === "embedded") currentMount.current();
          else if (previous === "embedded") currentMount.current(false);
        }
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
    const timer = uiClock.setInterval(() => void read(), 1500);
    const visibility = () => {
      if (!document.hidden) void read();
    };
    document.addEventListener("visibilitychange", visibility);
    return () => {
      controller.abort();
      uiClock.clearInterval(timer);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [active, profile]);
  useEffect(() => {
    if (!active) {
      mount(false);
      return;
    }
    if (detachedPresentation || browserWindowRequested(profile, site)) return;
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
    const hasBlocker = () =>
      Boolean(
        document.querySelector(
          '[role="dialog"],[aria-modal="true"],.campus-login-viewport',
        ),
      );
    let hadModal = hasBlocker();
    const mutations = new MutationObserver(() => {
      const current = hasBlocker();
      if (current !== hadModal) {
        hadModal = current;
        schedule();
      }
    });
    mutations.observe(document.body, { childList: true, subtree: true });
    window.addEventListener("resize", schedule);
    window.addEventListener("scroll", schedule, true);
    const visualViewport = window.visualViewport;
    visualViewport?.addEventListener("resize", schedule);
    visualViewport?.addEventListener("scroll", schedule);
    document.addEventListener("visibilitychange", schedule);
    const heartbeat = uiClock.setInterval(schedule, 1000);
    schedule();
    return () => {
      alive = false;
      observer.disconnect();
      mutations.disconnect();
      window.removeEventListener("resize", schedule);
      window.removeEventListener("scroll", schedule, true);
      visualViewport?.removeEventListener("resize", schedule);
      visualViewport?.removeEventListener("scroll", schedule);
      document.removeEventListener("visibilitychange", schedule);
      uiClock.clearInterval(heartbeat);
      window.cancelAnimationFrame(frame);
      mount(false);
    };
  }, [mount, viewport, detachedPresentation, profile]);
  return { presentation, presenting, present };
}
