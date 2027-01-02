import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  ExternalLink,
  Globe,
  Loader2,
  Plus,
  RefreshCw,
  X,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Button } from "@/components/ui/Button";
import { invoke, openExternal } from "@/lib/api";
import { type CampusBrowserCapability } from "@/lib/campusBrowserPresentation";
import {
  type BuiltInBrowserHandler,
  type BuiltInBrowserRequest,
  registerBuiltInBrowserHandler,
  runWithSystemBrowser,
} from "@/lib/inAppBrowser";
import { isHttpsUrl } from "@/lib/messageHtml";
import { uiClock } from "@/lib/uiClock";
import { useModalFocus } from "@/lib/useModalFocus";
import "./in-app-browser.css";

const MAX_TABS = 12;

type NativeTabState = {
  profile: string;
  site: string;
  context?: string;
  phase: string;
  host: string;
  url?: string;
  display_url?: string;
  title?: string;
  placement?: string;
  surface_mode?: "window" | "embedded" | "hidden";
  visibility?: "visible" | "hidden";
  navigation?: {
    can_go_back?: boolean;
    can_go_forward?: boolean;
  };
};

type PendingTabRequest = {
  id: string;
  url: string;
  source_site: string;
  profile: string;
};

type BrowserStatusSnapshot = CampusBrowserCapability & {
  supported: boolean;
  browser_tabs?: NativeTabState[];
  pending_tabs?: PendingTabRequest[];
};

type BrowserTab = {
  id: string;
  requestedUrl: string;
  currentUrl: string;
  title: string;
  phase: string;
  host: string;
  canGoBack: boolean;
  canGoForward: boolean;
  detached: boolean;
  windowClosed: boolean;
  error: string;
  started: boolean;
};

const QUICK_LINKS = [
  { label: "Canvas", url: "https://oc.sjtu.edu.cn/" },
  { label: "交大邮箱", url: "https://mail.sjtu.edu.cn/" },
  { label: "交大云盘", url: "https://pan.sjtu.edu.cn/" },
  { label: "水源社区", url: "https://shuiyuan.sjtu.edu.cn/" },
  { label: "交我办", url: "https://my.sjtu.edu.cn/" },
  { label: "教学信息服务网", url: "https://i.sjtu.edu.cn/" },
  { label: "图书馆", url: "https://www.lib.sjtu.edu.cn/" },
] as const;

let tabSequence = 0;
function createTabId(): string {
  tabSequence += 1;
  const suffix = Math.random().toString(36).slice(2, 8) || "0";
  return `tab_${tabSequence.toString(36)}${suffix}`.slice(0, 20);
}

function hostFromUrl(url: string): string {
  try {
    return new URL(url).hostname;
  } catch {
    return "";
  }
}

function normalizeUserUrl(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed || trimmed.length > 2048 || /[\s\\]/.test(trimmed)) return null;
  for (let index = 0; index < trimmed.length; index += 1) {
    if (trimmed.charCodeAt(index) < 32) return null;
  }
  const withScheme = /^[a-z][a-z0-9+.-]*:/i.test(trimmed)
    ? trimmed
    : `https://${trimmed}`;
  try {
    const parsed = new URL(withScheme);
    if (
      (parsed.protocol !== "https:" && parsed.protocol !== "http:") ||
      !parsed.hostname ||
      parsed.username ||
      parsed.password
    ) {
      return null;
    }
    return parsed.href;
  } catch {
    return null;
  }
}

function hasHigherModalLayer(layer: HTMLElement | null): boolean {
  if (!layer) return false;
  const candidates = document.querySelectorAll<HTMLElement>(
    '[data-modal-layer], [aria-modal="true"]',
  );
  for (const candidate of candidates) {
    if (candidate === layer || layer.contains(candidate)) continue;
    if (
      candidate.getAttribute("aria-hidden") === "true" ||
      candidate.hasAttribute("inert") ||
      candidate.closest('[aria-hidden="true"], [inert]')
    ) {
      continue;
    }
    const layerRoot: HTMLElement =
      candidate.closest<HTMLElement>("[data-modal-layer]") ?? candidate;
    if (layerRoot === layer) continue;
    if (
      Boolean(
        layer.compareDocumentPosition(layerRoot) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      )
    ) {
      return true;
    }
  }
  return false;
}

export function InAppBrowserModal({
  onReady,
}: {
  onReady?: (handler: BuiltInBrowserHandler) => void;
}) {
  const [open, setOpen] = useState(false);
  const [tabs, setTabs] = useState<BrowserTab[]>([]);
  const [activeTabId, setActiveTabId] = useState<string | null>(null);
  const [address, setAddress] = useState("");
  const [notice, setNotice] = useState("");
  const [presenting, setPresenting] = useState(false);

  const profile = "default";
  const layerRef = useRef<HTMLDivElement>(null);
  const dialogRef = useRef<HTMLElement>(null);
  const viewportRef = useRef<HTMLDivElement>(null);
  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const addressInputRef = useRef<HTMLInputElement>(null);
  const addressEditingRef = useRef(false);
  const tabsRef = useRef<BrowserTab[]>(tabs);
  tabsRef.current = tabs;
  const openRef = useRef(open);
  openRef.current = open;
  const activeTabIdRef = useRef<string | null>(activeTabId);
  activeTabIdRef.current = activeTabId;
  const supportedRef = useRef<boolean | null>(null);
  const mountRevisionRef = useRef(0);
  const mountedTabRef = useRef<string | null>(null);
  const handledPendingIdsRef = useRef<Set<string>>(new Set());
  const aliveRef = useRef(true);

  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
    };
  }, []);

  const activeTab =
    tabs.find((item) => item.id === activeTabId) ?? tabs[0] ?? null;

  useEffect(() => {
    if (!addressEditingRef.current) {
      setAddress(activeTab?.currentUrl || activeTab?.requestedUrl || "");
    }
  }, [activeTab?.id, activeTab?.currentUrl, activeTab?.requestedUrl]);

  const hideNativeTab = useCallback((tabId: string | null) => {
    if (!tabId) return;
    mountRevisionRef.current = Math.max(
      Date.now(),
      mountRevisionRef.current + 1,
    );
    void invoke("campus_web_mount", {
      site: tabId,
      profile,
      rect: { x: 0, y: 0, width: 0, height: 0 },
      viewport: {
        width: Math.max(1, window.innerWidth || 1),
        height: Math.max(1, window.innerHeight || 1),
      },
      visible: false,
      detached: false,
      fit_content: false,
      lease_ms: 4000,
      revision: mountRevisionRef.current,
    }).catch(() => {});
    if (mountedTabRef.current === tabId) {
      mountedTabRef.current = null;
    }
  }, []);

  const commitTabs = useCallback(
    (updater: (previous: BrowserTab[]) => BrowserTab[]) => {
      const next = updater(tabsRef.current);
      tabsRef.current = next;
      setTabs(next);
      return next;
    },
    [],
  );

  const reclaimOrphanedTabs = useCallback(
    (snapshot: BrowserStatusSnapshot | null | undefined): Promise<void> => {
      const rows = Array.isArray(snapshot?.browser_tabs)
        ? snapshot.browser_tabs
        : [];
      if (rows.length === 0) return Promise.resolve();
      const owned = new Set(tabsRef.current.map((item) => item.id));
      const staleIds: string[] = [];
      for (const row of rows) {
        if (row.profile !== profile) continue;
        const key = row.context || row.site;
        if (!key || owned.has(key)) continue;
        const inactive =
          row.visibility === "hidden" ||
          row.phase === "closed" ||
          row.phase === "failed" ||
          row.phase === "cleared";
        if (inactive) staleIds.push(key);
      }
      if (staleIds.length === 0) return Promise.resolve();
      return Promise.all(
        staleIds.map((site) =>
          invoke("campus_web_close_context", { site, profile }).catch(() => {}),
        ),
      ).then(() => {});
    },
    [],
  );

  const navigateTabUrl = useCallback(
    async (tabId: string, rawUrl: string): Promise<boolean> => {
      const targetUrl = normalizeUserUrl(rawUrl);
      if (!targetUrl) {
        setNotice("请输入有效的 HTTP 或 HTTPS 网页地址。");
        return false;
      }
      const host = hostFromUrl(targetUrl);
      setNotice("");
      commitTabs((previous) =>
        previous.map((tab) =>
          tab.id === tabId
            ? {
                ...tab,
                requestedUrl: targetUrl,
                currentUrl: targetUrl,
                host,
                title: host || targetUrl,
                phase: "opening",
                error: "",
              }
            : tab,
        ),
      );
      try {
        await invoke("campus_web_navigate", {
          site: tabId,
          profile,
          action: "url",
          url: targetUrl,
        });
        if (aliveRef.current) {
          commitTabs((previous) =>
            previous.map((tab) =>
              tab.id === tabId ? { ...tab, started: true } : tab,
            ),
          );
        }
        return true;
      } catch (reason) {
        const message =
          reason instanceof Error ? reason.message : "网页加载失败，请重试。";
        if (aliveRef.current) {
          commitTabs((previous) =>
            previous.map((tab) =>
              tab.id === tabId
                ? { ...tab, phase: "failed", error: message }
                : tab,
            ),
          );
        }
        return false;
      }
    },
    [commitTabs],
  );

  const openNewUrlTab = useCallback(
    async (
      request: BuiltInBrowserRequest,
    ): Promise<{ status: string } | null> => {
      const targetUrl = normalizeUserUrl(request.url);
      if (!targetUrl) return null;

      const wasOpen = openRef.current && tabsRef.current.length > 0;
      if (supportedRef.current !== true || !wasOpen) {
        try {
          const snapshot =
            await invoke<BrowserStatusSnapshot>("campus_web_status");
          supportedRef.current = snapshot?.supported === true;
          if (supportedRef.current) {
            await reclaimOrphanedTabs(snapshot);
          }
        } catch {
          supportedRef.current = false;
        }
      }
      if (!supportedRef.current) return null;

      const existing = tabsRef.current.find(
        (tab) =>
          tab.started &&
          (tab.currentUrl === targetUrl ||
            (!tab.currentUrl && tab.requestedUrl === targetUrl)),
      );
      if (existing && request.newTab === false) {
        activeTabIdRef.current = existing.id;
        openRef.current = true;
        setActiveTabId(existing.id);
        setOpen(true);
        setNotice("");
        return { status: "opened_builtin" };
      }

      if (tabsRef.current.length >= MAX_TABS) {
        openRef.current = true;
        setOpen(true);
        setNotice(`最多同时打开 ${MAX_TABS} 个页面，请先关闭部分标签页。`);
        return { status: "opened_builtin" };
      }

      const tabId = createTabId();
      const host = hostFromUrl(targetUrl);
      const nextTab: BrowserTab = {
        id: tabId,
        requestedUrl: targetUrl,
        currentUrl: targetUrl,
        title: request.title?.trim() || host || targetUrl,
        phase: "opening",
        host,
        canGoBack: false,
        canGoForward: false,
        detached: false,
        windowClosed: false,
        error: "",
        started: false,
      };

      addressEditingRef.current = false;
      setNotice("");
      commitTabs((previous) => [...previous, nextTab]);
      activeTabIdRef.current = tabId;
      openRef.current = true;
      setActiveTabId(tabId);
      setOpen(true);

      try {
        await invoke("campus_web_navigate", {
          site: tabId,
          profile,
          action: "url",
          url: targetUrl,
        });
        if (aliveRef.current) {
          commitTabs((previous) =>
            previous.map((item) =>
              item.id === tabId ? { ...item, started: true } : item,
            ),
          );
        }
        return { status: "opened_builtin" };
      } catch (reason) {
        const hadOtherTabs = tabsRef.current.some((item) => item.id !== tabId);
        if (!wasOpen && !hadOtherTabs) {
          supportedRef.current = null;
          void invoke("campus_web_close_context", {
            site: tabId,
            profile,
          }).catch(() => {});
          if (aliveRef.current) {
            const remaining = commitTabs((previous) =>
              previous.filter((item) => item.id !== tabId),
            );
            if (remaining.length === 0) {
              activeTabIdRef.current = null;
              openRef.current = false;
              setActiveTabId(null);
              setOpen(false);
            }
          }
          return null;
        }
        const message =
          reason instanceof Error ? reason.message : "网页加载失败，请重试。";
        if (aliveRef.current) {
          commitTabs((previous) =>
            previous.map((item) =>
              item.id === tabId
                ? { ...item, phase: "failed", error: message }
                : item,
            ),
          );
        }
        return { status: "opened_builtin" };
      }
    },
    [commitTabs, reclaimOrphanedTabs],
  );

  useEffect(() => {
    const unregister = registerBuiltInBrowserHandler(openNewUrlTab);
    onReady?.(openNewUrlTab);
    return unregister;
  }, [openNewUrlTab, onReady]);

  const createBlankTab = useCallback(() => {
    if (tabsRef.current.length >= MAX_TABS) {
      setNotice(`最多同时打开 ${MAX_TABS} 个页面，请先关闭部分标签页。`);
      return;
    }
    const previousId = activeTabIdRef.current;
    if (previousId) hideNativeTab(previousId);
    const tabId = createTabId();
    const blankTab: BrowserTab = {
      id: tabId,
      requestedUrl: "",
      currentUrl: "",
      title: "新标签页",
      phase: "blank",
      host: "",
      canGoBack: false,
      canGoForward: false,
      detached: false,
      windowClosed: false,
      error: "",
      started: false,
    };
    setNotice("");
    addressEditingRef.current = false;
    commitTabs((previous) => [...previous, blankTab]);
    activeTabIdRef.current = tabId;
    openRef.current = true;
    setActiveTabId(tabId);
    setAddress("");
    setOpen(true);
    window.requestAnimationFrame(() => {
      addressInputRef.current?.focus();
    });
  }, [commitTabs, hideNativeTab]);

  const closeTab = useCallback(
    (tabId: string) => {
      const target = tabsRef.current.find((item) => item.id === tabId);
      if (mountedTabRef.current === tabId) hideNativeTab(tabId);
      if (target?.started && (!target.detached || target.windowClosed)) {
        void invoke("campus_web_close_context", {
          site: tabId,
          profile,
        }).catch(() => {});
      }
      setNotice("");
      const index = tabsRef.current.findIndex((item) => item.id === tabId);
      const remaining = commitTabs((previous) =>
        previous.filter((item) => item.id !== tabId),
      );
      if (remaining.length === 0) {
        activeTabIdRef.current = null;
        openRef.current = false;
        setActiveTabId(null);
        setOpen(false);
      } else if (activeTabIdRef.current === tabId) {
        const fallback = remaining[Math.max(0, index - 1)] ?? remaining[0];
        activeTabIdRef.current = fallback.id;
        setActiveTabId(fallback.id);
      }
    },
    [commitTabs, hideNativeTab],
  );

  const closeAll = useCallback(() => {
    if (mountedTabRef.current) hideNativeTab(mountedTabRef.current);
    const closing = tabsRef.current;
    for (const tab of closing) {
      if (tab.started && (!tab.detached || tab.windowClosed)) {
        void invoke("campus_web_close_context", {
          site: tab.id,
          profile,
        }).catch(() => {});
      }
    }
    commitTabs(() => []);
    activeTabIdRef.current = null;
    openRef.current = false;
    setActiveTabId(null);
    setOpen(false);
    setNotice("");
    addressEditingRef.current = false;
  }, [commitTabs, hideNativeTab]);

  useEffect(() => {
    return () => {
      if (mountedTabRef.current) hideNativeTab(mountedTabRef.current);
      for (const tab of tabsRef.current) {
        if (tab.started && (!tab.detached || tab.windowClosed)) {
          void invoke("campus_web_close_context", {
            site: tab.id,
            profile,
          }).catch(() => {});
        }
      }
    };
  }, [hideNativeTab]);

  useModalFocus(dialogRef, closeAll, {
    initialFocusRef: closeBtnRef,
    active: open,
  });

  // Switch active tab: hide previous native view and activate new one
  const selectTab = useCallback(
    (tabId: string) => {
      if (tabId === activeTabIdRef.current) return;
      if (mountedTabRef.current && mountedTabRef.current !== tabId) {
        hideNativeTab(mountedTabRef.current);
      }
      addressEditingRef.current = false;
      setNotice("");
      setActiveTabId(tabId);
      const next = tabsRef.current.find((item) => item.id === tabId);
      if (next?.started && !next.detached) {
        void invoke("campus_web_activate", { site: tabId, profile }).catch(
          () => {},
        );
      }
    },
    [hideNativeTab],
  );

  // Poll status for active tabs & handle target="_blank" pending_tabs
  useEffect(() => {
    if (!open || tabs.length === 0) return;
    let active = true;
    let polling = false;
    const poll = async () => {
      if (polling || document.hidden) return;
      polling = true;
      try {
        const snapshot =
          await invoke<BrowserStatusSnapshot>("campus_web_status");
        if (!active || !snapshot) return;
        supportedRef.current = snapshot.supported === true;
        const rows = Array.isArray(snapshot.browser_tabs)
          ? snapshot.browser_tabs
          : [];
        const byId = new Map<string, NativeTabState>();
        for (const row of rows) {
          if (row.profile !== profile) continue;
          const key = row.context || row.site;
          if (key) byId.set(key, row);
        }
        if (byId.size > 0) {
          commitTabs((previous) =>
            previous.map((tab) => {
              const live = byId.get(tab.id);
              if (!live) return tab;
              const liveUrl =
                live.display_url ||
                live.url ||
                (live.host ? `https://${live.host}` : tab.currentUrl);
              const detached =
                live.surface_mode === "window" || live.placement === "detached";
              const nextTitle =
                live.title?.trim() ||
                live.host ||
                hostFromUrl(liveUrl) ||
                tab.title;
              return {
                ...tab,
                currentUrl: liveUrl || tab.currentUrl,
                host: live.host || hostFromUrl(liveUrl) || tab.host,
                title: nextTitle,
                phase: live.phase || tab.phase,
                canGoBack: Boolean(live.navigation?.can_go_back),
                canGoForward: Boolean(live.navigation?.can_go_forward),
                detached,
                windowClosed:
                  detached &&
                  (live.phase === "closed" ||
                    live.visibility === "hidden" ||
                    live.placement === "hidden"),
                error:
                  live.phase === "failed"
                    ? tab.error || "页面加载失败，可重试或在系统浏览器打开。"
                    : live.phase === "cleared"
                      ? "网页登录态已清除，请重新加载页面。"
                      : live.phase === "blocked"
                        ? "已拦截不支持的页面导航。"
                        : "",
              };
            }),
          );
        }
        void reclaimOrphanedTabs(snapshot);
        const pending = Array.isArray(snapshot.pending_tabs)
          ? snapshot.pending_tabs
          : [];
        const ownedIds = new Set(tabsRef.current.map((item) => item.id));
        const fresh = pending.filter(
          (item) =>
            item &&
            item.profile === profile &&
            ownedIds.has(item.source_site) &&
            typeof item.id === "string" &&
            !handledPendingIdsRef.current.has(item.id) &&
            typeof item.url === "string",
        );
        if (fresh.length > 0) {
          const ackIds: string[] = [];
          for (const item of fresh) {
            handledPendingIdsRef.current.add(item.id);
            ackIds.push(item.id);
          }
          void invoke("campus_web_ack_tabs", { ids: ackIds }).catch(() => {});
          for (const item of fresh) {
            void openNewUrlTab({ url: item.url, newTab: true });
          }
        }
      } catch {
        // Keep current tab UI state on transient status read errors.
      } finally {
        polling = false;
      }
    };
    const timer = uiClock.setInterval(() => void poll(), 1200);
    void poll();
    return () => {
      active = false;
      uiClock.clearInterval(timer);
    };
  }, [open, tabs.length > 0, commitTabs, openNewUrlTab, reclaimOrphanedTabs]);

  // Mount active tab's native WebView over the viewport container
  const activeCanMount = Boolean(
    open &&
      activeTab &&
      activeTab.started &&
      !activeTab.detached &&
      activeTab.phase !== "blank" &&
      activeTab.phase !== "failed" &&
      activeTab.phase !== "blocked" &&
      activeTab.phase !== "closed" &&
      activeTab.phase !== "cleared",
  );

  useEffect(() => {
    const tabId = activeTab?.id ?? null;
    if (!activeCanMount || !tabId || !viewportRef.current) {
      if (mountedTabRef.current) hideNativeTab(mountedTabRef.current);
      return;
    }
    if (mountedTabRef.current && mountedTabRef.current !== tabId) {
      hideNativeTab(mountedTabRef.current);
    }
    const element = viewportRef.current;
    let alive = true;
    let frame = 0;
    const syncMount = (visible = true) => {
      if (!alive && visible) return;
      const box = element.getBoundingClientRect();
      const vw = Math.max(1, window.innerWidth || 1);
      const vh = Math.max(1, window.innerHeight || 1);
      const left = Math.max(0, Math.min(vw, box.x));
      const top = Math.max(0, Math.min(vh, box.y));
      const right = Math.max(0, Math.min(vw, box.x + box.width));
      const bottom = Math.max(0, Math.min(vh, box.y + box.height));
      const width = Math.max(0, right - left);
      const height = Math.max(0, bottom - top);
      const geometryReady = width > 10 && height > 10;
      const shouldShow =
        visible &&
        alive &&
        !document.hidden &&
        geometryReady &&
        !hasHigherModalLayer(layerRef.current);
      mountRevisionRef.current = Math.max(
        Date.now(),
        mountRevisionRef.current + 1,
      );
      mountedTabRef.current = shouldShow ? tabId : null;
      void invoke("campus_web_mount", {
        site: tabId,
        profile,
        detached: false,
        fit_content: false,
        lease_ms: 4000,
        revision: mountRevisionRef.current,
        viewport: { width: vw, height: vh },
        rect: { x: left, y: top, width, height },
        visible: shouldShow,
      }).catch(() => {});
    };
    const schedule = () => {
      if (!alive) return;
      window.cancelAnimationFrame(frame);
      frame = window.requestAnimationFrame(() => syncMount(true));
    };
    const observer = new ResizeObserver(schedule);
    observer.observe(element);
    let obscured = hasHigherModalLayer(layerRef.current);
    const mutations = new MutationObserver(() => {
      const nextObscured = hasHigherModalLayer(layerRef.current);
      if (nextObscured !== obscured) {
        obscured = nextObscured;
        schedule();
      }
    });
    mutations.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: [
        "aria-hidden",
        "inert",
        "aria-modal",
        "data-modal-layer",
      ],
    });
    window.addEventListener("resize", schedule);
    document.addEventListener("visibilitychange", schedule);
    const heartbeat = uiClock.setInterval(() => syncMount(true), 1000);
    schedule();
    return () => {
      alive = false;
      window.cancelAnimationFrame(frame);
      observer.disconnect();
      mutations.disconnect();
      window.removeEventListener("resize", schedule);
      document.removeEventListener("visibilitychange", schedule);
      uiClock.clearInterval(heartbeat);
      syncMount(false);
    };
  }, [activeCanMount, activeTab?.id, hideNativeTab]);

  // Keyboard shortcuts inside modal: Cmd/Ctrl+T (new tab), Cmd/Ctrl+W (close tab), Cmd/Ctrl+L (focus URL)
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.altKey) return;
      const key = event.key.toLowerCase();
      if (key === "t") {
        event.preventDefault();
        createBlankTab();
      } else if (key === "w" && activeTabIdRef.current) {
        event.preventDefault();
        closeTab(activeTabIdRef.current);
      } else if (key === "l") {
        event.preventDefault();
        addressInputRef.current?.focus();
        addressInputRef.current?.select();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, createBlankTab, closeTab]);

  const navigateHistory = async (action: "back" | "forward" | "reload") => {
    if (!activeTab || !activeTab.started) return;
    setNotice("");
    try {
      await invoke("campus_web_navigate", {
        site: activeTab.id,
        profile,
        action,
      });
    } catch (reason) {
      setNotice(reason instanceof Error ? reason.message : "页面导航失败。");
    }
  };

  const switchPresentation = async (mode: "window" | "embedded") => {
    if (!activeTab || !activeTab.started || presenting) return;
    setPresenting(true);
    setNotice("");
    try {
      const result = await invoke<
        CampusBrowserCapability & {
          surface_mode?: "window" | "embedded" | "hidden";
          placement?: string;
        }
      >("campus_web_present", {
        site: activeTab.id,
        profile,
        mode,
      });
      if (result?.supported === false || result?.status === "unsupported") {
        throw new Error("当前设备无法切换网页窗口，请重试。");
      }
      const detached =
        result?.surface_mode === "window" ||
        result?.placement === "detached" ||
        result?.presentation === "detached" ||
        (mode === "window" && result?.presentation !== "embedded");
      commitTabs((previous) =>
        previous.map((item) =>
          item.id === activeTab.id
            ? { ...item, detached, windowClosed: false }
            : item,
        ),
      );
    } catch (reason) {
      setNotice(
        reason instanceof Error ? reason.message : "窗口切换失败，请重试。",
      );
    } finally {
      setPresenting(false);
    }
  };

  const openCurrentInSystemBrowser = async () => {
    const target = activeTab?.currentUrl || activeTab?.requestedUrl || "";
    if (!isHttpsUrl(target)) {
      setNotice("仅支持在系统浏览器打开安全的 HTTPS 链接。");
      return;
    }
    try {
      await runWithSystemBrowser(() => openExternal(target));
    } catch (reason) {
      setNotice(
        reason instanceof Error ? reason.message : "无法在系统浏览器打开链接。",
      );
    }
  };

  if (!open || !activeTab) return null;

  const activeUrl = activeTab.currentUrl || activeTab.requestedUrl || "";
  const canOpenSystem = isHttpsUrl(activeUrl);

  return createPortal(
    <div
      ref={layerRef}
      className="in-app-browser-layer"
      data-modal-layer
      data-builtin-browser-modal
    >
      <div className="in-app-browser-backdrop" onClick={closeAll} />
      <section
        ref={dialogRef}
        className="in-app-browser-dialog"
        role="dialog"
        aria-modal="true"
        aria-label="内置浏览器"
        data-builtin-browser-dialog
        tabIndex={-1}
      >
        <div className="in-app-browser-tabstrip">
          <div
            className="in-app-browser-tabs"
            role="tablist"
            aria-label="内置浏览器页面"
          >
            {tabs.map((tab) => {
              const isActive = tab.id === activeTab.id;
              return (
                <div
                  key={tab.id}
                  className="in-app-browser-tab"
                  data-active={isActive ? "true" : "false"}
                >
                  <button
                    type="button"
                    role="tab"
                    aria-selected={isActive}
                    className="in-app-browser-tab-trigger"
                    title={tab.currentUrl || tab.title}
                    onClick={() => selectTab(tab.id)}
                  >
                    {tab.phase === "opening" ? (
                      <Loader2
                        size={13}
                        className="in-app-browser-spin"
                        aria-hidden="true"
                      />
                    ) : (
                      <Globe size={13} aria-hidden="true" />
                    )}
                    <span className="in-app-browser-tab-title">
                      {tab.title || "新标签页"}
                    </span>
                  </button>
                  <button
                    type="button"
                    className="in-app-browser-tab-close"
                    aria-label={`关闭页面 ${tab.title || "新标签页"}`}
                    title="关闭页面"
                    onClick={() => closeTab(tab.id)}
                  >
                    <X size={13} aria-hidden="true" />
                  </button>
                </div>
              );
            })}
            <button
              type="button"
              className="in-app-browser-icon-btn"
              aria-label="新建页面"
              title="新建页面 (⌘T)"
              onClick={createBlankTab}
            >
              <Plus size={15} aria-hidden="true" />
            </button>
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            className="in-app-browser-icon-btn"
            aria-label="关闭内置浏览器"
            title="关闭内置浏览器"
            onClick={closeAll}
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>

        <div className="in-app-browser-toolbar">
          <button
            type="button"
            className="in-app-browser-icon-btn"
            aria-label="后退"
            title="后退"
            disabled={!activeTab.started || !activeTab.canGoBack}
            onClick={() => void navigateHistory("back")}
          >
            <ArrowLeft size={15} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="in-app-browser-icon-btn"
            aria-label="前进"
            title="前进"
            disabled={!activeTab.started || !activeTab.canGoForward}
            onClick={() => void navigateHistory("forward")}
          >
            <ArrowRight size={15} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="in-app-browser-icon-btn"
            aria-label="刷新"
            title="刷新"
            disabled={!activeTab.started}
            onClick={() => void navigateHistory("reload")}
          >
            <RefreshCw size={14} aria-hidden="true" />
          </button>

          <form
            className="in-app-browser-address"
            aria-label="内置浏览器地址栏"
            onSubmit={(event) => {
              event.preventDefault();
              addressEditingRef.current = false;
              addressInputRef.current?.blur();
              void navigateTabUrl(activeTab.id, address);
            }}
          >
            <Globe size={13} aria-hidden="true" />
            <input
              ref={addressInputRef}
              aria-label="网页地址"
              value={address}
              inputMode="url"
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck={false}
              placeholder="输入网址，按 Enter 打开"
              onChange={(event) => setAddress(event.target.value)}
              onFocus={(event) => {
                addressEditingRef.current = true;
                event.target.select();
              }}
              onBlur={() => {
                if (addressEditingRef.current) {
                  setAddress(activeUrl);
                  addressEditingRef.current = false;
                }
              }}
              onKeyDown={(event) => {
                if (event.key === "Escape") {
                  event.preventDefault();
                  event.stopPropagation();
                  setAddress(activeUrl);
                  addressEditingRef.current = false;
                  event.currentTarget.blur();
                }
              }}
            />
          </form>

          {activeTab.started && !activeTab.detached && (
            <button
              type="button"
              className="in-app-browser-icon-btn"
              aria-label="独立窗口打开"
              title="在独立窗口中打开"
              disabled={presenting}
              onClick={() => void switchPresentation("window")}
            >
              <ArrowUpRight size={16} aria-hidden="true" />
            </button>
          )}
          <button
            type="button"
            className="in-app-browser-system-btn"
            aria-label="在系统浏览器打开"
            title="在系统默认浏览器打开"
            disabled={!canOpenSystem}
            onClick={() => void openCurrentInSystemBrowser()}
          >
            <ExternalLink size={13} aria-hidden="true" />
            <span>系统浏览器</span>
          </button>
        </div>

        {notice && (
          <div className="in-app-browser-notice" role="status">
            <span>{notice}</span>
            <div className="in-app-browser-notice-actions">
              {canOpenSystem && (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => void openCurrentInSystemBrowser()}
                >
                  系统浏览器打开
                </Button>
              )}
              <button
                type="button"
                className="in-app-browser-icon-btn"
                aria-label="关闭提示"
                onClick={() => setNotice("")}
              >
                <X size={13} aria-hidden="true" />
              </button>
            </div>
          </div>
        )}

        <div className="in-app-browser-body">
          <div
            ref={viewportRef}
            className="in-app-browser-viewport"
            aria-label="内置浏览器页面内容"
          >
            {activeTab.phase === "blank" && (
              <div className="in-app-browser-placeholder">
                <h3>新标签页</h3>
                <p>在上方地址栏输入网址并按 Enter，或直接打开常用校内页面。</p>
                <div className="in-app-browser-quick-grid">
                  {QUICK_LINKS.map((item) => (
                    <button
                      key={item.url}
                      type="button"
                      className="in-app-browser-quick-link"
                      onClick={() =>
                        void navigateTabUrl(activeTab.id, item.url)
                      }
                    >
                      <Globe size={13} aria-hidden="true" />
                      <span>{item.label}</span>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {!activeTab.detached &&
              !activeTab.started &&
              activeTab.phase === "opening" && (
                <div className="in-app-browser-placeholder" role="status">
                  <Loader2
                    size={18}
                    className="in-app-browser-spin"
                    aria-hidden="true"
                  />
                  <h3>正在打开页面…</h3>
                  <p>{activeUrl}</p>
                </div>
              )}

            {activeTab.detached && (
              <div className="in-app-browser-placeholder" role="status">
                <h3>
                  {activeTab.windowClosed
                    ? "独立窗口已关闭"
                    : "页面已在独立窗口中打开"}
                </h3>
                <p>{activeUrl}</p>
                <div className="in-app-browser-placeholder-actions">
                  <Button
                    type="button"
                    variant="outline"
                    disabled={presenting}
                    onClick={() => void switchPresentation("window")}
                  >
                    {activeTab.windowClosed ? "重新打开窗口" : "显示独立窗口"}
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    disabled={presenting}
                    onClick={() => void switchPresentation("embedded")}
                  >
                    回到弹窗
                  </Button>
                </div>
              </div>
            )}

            {!activeTab.detached &&
              (activeTab.phase === "failed" ||
                activeTab.phase === "blocked" ||
                activeTab.phase === "closed" ||
                activeTab.phase === "cleared") && (
                <div className="in-app-browser-placeholder" role="alert">
                  <h3>
                    {activeTab.phase === "blocked"
                      ? "已拦截不支持的导航"
                      : activeTab.phase === "cleared"
                        ? "网页登录态已清除"
                        : "页面加载未完成"}
                  </h3>
                  <p>{activeTab.error || activeUrl}</p>
                  <div className="in-app-browser-placeholder-actions">
                    {activeTab.requestedUrl && (
                      <Button
                        type="button"
                        variant="outline"
                        onClick={() =>
                          void navigateTabUrl(
                            activeTab.id,
                            activeTab.currentUrl || activeTab.requestedUrl,
                          )
                        }
                      >
                        重新加载
                      </Button>
                    )}
                    {canOpenSystem && (
                      <Button
                        type="button"
                        variant="ghost"
                        onClick={() => void openCurrentInSystemBrowser()}
                      >
                        在系统浏览器打开
                      </Button>
                    )}
                  </div>
                </div>
              )}
          </div>
        </div>
      </section>
    </div>,
    document.body,
  );
}
