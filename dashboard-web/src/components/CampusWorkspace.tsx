import { BookOpen, Globe, X } from "lucide-react";
import {
  type CSSProperties,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { AIBrowserPanel } from "@/components/AIBrowserPanel";
import { CampusFacilitiesView } from "@/components/CampusFacilitiesView";
import {
  type AIWebsiteRequest,
  aiWebsiteEvent,
  campusBrowserEvent,
  isAIWebsiteRequest,
  takeAIWebsite,
} from "@/lib/aiWebsiteNavigation";
import {
  CampusSidePanelContext,
  type CampusSideTab,
  campusPanelBounds,
  clampCampusPanelWidth,
  readCampusStorage,
  writeCampusStorage,
} from "@/lib/campusSidePanel";
import {
  facilityMonitorEvent,
  takeFacilitiesRequest,
} from "@/lib/facilityMonitorNavigation";
import "./campus-workspace.css";

function savedTab(): CampusSideTab {
  const tab = readCampusStorage("sjtu.campus.panel-tab");
  return tab === "community" || tab === "facilities" ? tab : "browser";
}
/** 根工作区持有唯一网页宿主，路由切换与收起仅改变可见性。 */
export function CampusWorkspace({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(
    () => readCampusStorage("sjtu.campus.panel-open") === "true",
  );
  const [tab, setTab] = useState<CampusSideTab>(savedTab);
  const [websiteRequest, setWebsiteRequest] = useState<AIWebsiteRequest | null>(
    null,
  );
  const [selectedProfile, setSelectedProfile] = useState<
    "default" | "secondary"
  >(() =>
    readCampusStorage("sjtu.ai.browser-profile") === "secondary"
      ? "secondary"
      : "default",
  );
  const [browserVisited, setBrowserVisited] = useState(false);
  const [facilitiesVisited, setFacilitiesVisited] = useState(false);
  const [communityAvailable, setCommunityAvailable] = useState(
    () => readCampusStorage("sjtu.ai.browser-site") === "community",
  );
  const [viewport, setViewport] = useState(window.innerWidth);
  const [preferredWidth, setPreferredWidth] = useState(() => {
    const stored = Number(
      readCampusStorage("sjtu.campus.panel-width") ??
        readCampusStorage("sjtu.ai.browser-width"),
    );
    return Number.isFinite(stored) && stored > 0 ? stored : 500;
  });
  const width = clampCampusPanelWidth(preferredWidth, viewport);
  const updateWebsite = useCallback(
    (selection: AIWebsiteRequest) => setSelectedProfile(selection.profile),
    [],
  );
  const bounds = campusPanelBounds(viewport);
  const pane = useRef<HTMLElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);
  const cleanupDrag = useRef<(() => void) | null>(null);
  const state = useRef({ open, tab });
  state.current = { open, tab };
  const rememberFocus = useCallback(() => {
    const focused = document.activeElement;
    if (focused instanceof HTMLElement && !pane.current?.contains(focused))
      returnFocus.current = focused;
  }, []);
  const close = useCallback(() => {
    cleanupDrag.current?.();
    setOpen(false);
    returnFocus.current?.focus({ preventScroll: true });
  }, []);
  const openBrowser = useCallback(() => {
    rememberFocus();
    setBrowserVisited(true);
    setTab("browser");
    setOpen(true);
  }, [rememberFocus]);
  const toggleBrowser = useCallback(() => {
    if (state.current.open && state.current.tab !== "facilities") close();
    else openBrowser();
  }, [close, openBrowser]);
  const openFacilities = useCallback(() => {
    rememberFocus();
    setFacilitiesVisited(true);
    setTab("facilities");
    setOpen(true);
  }, [rememberFocus]);
  const openWebsite = useCallback(
    (request: AIWebsiteRequest) => {
      rememberFocus();
      setWebsiteRequest(request);
      setSelectedProfile(request.profile);
      setCommunityAvailable(request.site === "community");
      setBrowserVisited(true);
      setTab(request.site === "community" ? "community" : "browser");
      setOpen(true);
    },
    [rememberFocus],
  );
  useEffect(() => {
    const pendingWebsite = takeAIWebsite();
    const pendingFacilities = takeFacilitiesRequest();
    if (pendingWebsite) openWebsite(pendingWebsite);
    if (pendingFacilities) openFacilities();
    const website = (event: Event) => {
      const request: unknown = (event as CustomEvent).detail;
      if (!isAIWebsiteRequest(request)) return;
      takeAIWebsite();
      openWebsite(request);
    };
    const facilities = () => {
      takeFacilitiesRequest();
      openFacilities();
    };
    window.addEventListener(aiWebsiteEvent, website);
    window.addEventListener(campusBrowserEvent, openBrowser);
    window.addEventListener(facilityMonitorEvent, facilities);
    return () => {
      window.removeEventListener(aiWebsiteEvent, website);
      window.removeEventListener(campusBrowserEvent, openBrowser);
      window.removeEventListener(facilityMonitorEvent, facilities);
    };
  }, [openWebsite, openFacilities, openBrowser]);
  useEffect(() => {
    if (open && tab !== "facilities") setBrowserVisited(true);
    if (open && tab === "facilities") setFacilitiesVisited(true);
    writeCampusStorage("sjtu.campus.panel-open", String(open));
    writeCampusStorage("sjtu.campus.panel-tab", tab);
  }, [open, tab]);
  useEffect(() => {
    const resize = () => {
      cleanupDrag.current?.();
      setViewport(window.innerWidth);
    };
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);
  useEffect(() => () => cleanupDrag.current?.(), []);
  useEffect(() => {
    const escape = (event: globalThis.KeyboardEvent) => {
      if (
        state.current.open &&
        event.key === "Escape" &&
        !event.defaultPrevented &&
        !event.isComposing &&
        event.keyCode !== 229
      )
        close();
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [close]);
  useEffect(() => {
    if (!communityAvailable && tab === "community") setTab("browser");
  }, [communityAvailable, tab]);
  const resizeWidth = (next: number) => {
    const value = clampCampusPanelWidth(next, window.innerWidth);
    setPreferredWidth(value);
    writeCampusStorage("sjtu.campus.panel-width", String(value));
  };
  const beginResize = (event: PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    event.preventDefault();
    cleanupDrag.current?.();
    const startX = event.clientX;
    const startWidth = width;
    const previousCursor = document.body.style.cursor;
    const previousSelection = document.body.style.userSelect;
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
    const move = (moveEvent: globalThis.PointerEvent) =>
      resizeWidth(startWidth + startX - moveEvent.clientX);
    const stop = () => {
      document.body.style.cursor = previousCursor;
      document.body.style.userSelect = previousSelection;
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
      window.removeEventListener("pointercancel", stop);
      window.removeEventListener("blur", stop);
      cleanupDrag.current = null;
    };
    cleanupDrag.current = stop;
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
    window.addEventListener("pointercancel", stop);
    window.addEventListener("blur", stop);
  };
  const resizeKey = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    resizeWidth(
      event.key === "Home"
        ? bounds.min
        : event.key === "End"
          ? bounds.max
          : width +
            (event.key === "ArrowLeft" ? 1 : -1) * (event.shiftKey ? 24 : 8),
    );
  };
  const selectTab = (next: CampusSideTab) => {
    setTab(next);
    if (next === "facilities") setFacilitiesVisited(true);
    else setBrowserVisited(true);
  };
  const tabs = [
    { id: "browser" as const, label: "浏览器", icon: Globe },
    { id: "facilities" as const, label: "图书馆与会议室", icon: BookOpen },
    ...(communityAvailable
      ? [{ id: "community" as const, label: "社区阅读", icon: BookOpen }]
      : []),
  ];
  const context = useMemo(
    () => ({
      open,
      browserOpen: open && tab !== "facilities",
      close,
      openBrowser,
      toggleBrowser,
    }),
    [open, tab, close, openBrowser, toggleBrowser],
  );
  return (
    <CampusSidePanelContext.Provider value={context}>
      <div
        className="campus-workspace"
        data-campus-panel-open={open}
        style={{ "--campus-panel-width": `${width}px` } as CSSProperties}
      >
        <div className="campus-workspace-content">{children}</div>
        <div
          className="campus-panel-resizer"
          hidden={!open}
          role="separator"
          aria-label="调整校园侧栏宽度"
          aria-orientation="vertical"
          aria-valuemin={bounds.min}
          aria-valuemax={bounds.max}
          aria-valuenow={width}
          tabIndex={open ? 0 : -1}
          onPointerDown={beginResize}
          onKeyDown={resizeKey}
        />
        <aside
          ref={pane}
          id="campus-side-panel"
          className="campus-side-panel"
          aria-label="校园侧栏"
          hidden={!open}
          inert={!open ? true : undefined}
        >
          <header className="campus-side-heading">
            <div
              role="tablist"
              aria-label="校园侧栏内容"
              className="campus-side-tabs"
            >
              {tabs.map(({ id, label, icon: Icon }, index) => (
                <button
                  key={id}
                  id={`campus-side-tab-${id}`}
                  type="button"
                  role="tab"
                  aria-selected={tab === id}
                  aria-controls={
                    id === "facilities"
                      ? "campus-side-facilities"
                      : "campus-side-browser"
                  }
                  tabIndex={tab === id ? 0 : -1}
                  onClick={() => selectTab(id)}
                  onKeyDown={(event) => {
                    if (
                      !["ArrowLeft", "ArrowRight", "Home", "End"].includes(
                        event.key,
                      )
                    )
                      return;
                    event.preventDefault();
                    const next =
                      event.key === "Home"
                        ? 0
                        : event.key === "End"
                          ? tabs.length - 1
                          : (index +
                              (event.key === "ArrowRight" ? 1 : -1) +
                              tabs.length) %
                            tabs.length;
                    selectTab(tabs[next].id);
                    document
                      .getElementById(`campus-side-tab-${tabs[next].id}`)
                      ?.focus();
                  }}
                >
                  <Icon size={14} aria-hidden="true" />
                  <span>{label}</span>
                </button>
              ))}
            </div>
            <button
              type="button"
              className="campus-side-close"
              aria-label="关闭校园侧栏"
              onClick={close}
            >
              <X size={16} aria-hidden="true" />
            </button>
          </header>
          <div
            id="campus-side-browser"
            role="tabpanel"
            aria-labelledby={`campus-side-tab-${tab === "community" ? "community" : "browser"}`}
            className="campus-side-content"
            hidden={tab === "facilities"}
            inert={tab === "facilities" ? true : undefined}
          >
            {browserVisited && (
              <AIBrowserPanel
                websiteRequest={websiteRequest}
                embedded
                busy={false}
                active={open && tab !== "facilities"}
                panelOpen={open}
                onClose={close}
                readingView={tab === "community"}
                onReadingChange={(reading) =>
                  selectTab(reading ? "community" : "browser")
                }
                onCommunityChange={setCommunityAvailable}
                onWebsiteChange={updateWebsite}
              />
            )}
          </div>
          <div
            id="campus-side-facilities"
            role="tabpanel"
            aria-labelledby="campus-side-tab-facilities"
            className="campus-side-content"
            hidden={tab !== "facilities"}
            inert={tab !== "facilities" ? true : undefined}
          >
            {facilitiesVisited && (
              <CampusFacilitiesView
                profile={selectedProfile}
                active={open && tab === "facilities"}
              />
            )}
          </div>
        </aside>
      </div>
    </CampusSidePanelContext.Provider>
  );
}
