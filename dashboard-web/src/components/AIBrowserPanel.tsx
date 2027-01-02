import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Globe,
  MoreHorizontal,
  RefreshCw,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { AIFloatingMenu } from "@/components/AIFloatingMenu";
import { ShuiyuanPanel } from "@/components/ShuiyuanPanel";
import {
  type AIWebsiteRequest,
  aiWebsites,
  DEFAULT_BROWSER_SITE,
  isTransientFacilitySite,
} from "@/lib/aiWebsiteNavigation";
import { invoke } from "@/lib/api";
import {
  browserProfilePresentation,
  browserWindowRequested,
  type CampusBrowserCapability,
  campusBrowserContextState,
  setBrowserWindowRequested,
} from "@/lib/campusBrowserPresentation";
import {
  readBrowserPreference,
  writeBrowserPreference,
} from "@/lib/campusBrowserStorage";
import { useCampusBrowserBridge } from "@/lib/useCampusBrowserBridge";
import "./ai-browser.css";

type PageState = {
  profile: string;
  site: string;
  phase: string;
  host: string;
  url?: string;
  display_url?: string;
  auth?: string;
  placement?: string;
  surface_mode?: "window" | "embedded" | "hidden";
  visibility?: "visible" | "hidden";
  background_only?: boolean;
  quality?: {
    controls: number;
    has_text: boolean;
    missing_create_control: boolean;
  };
};
type Snapshot = Omit<CampusBrowserCapability, "states" | "contexts"> & {
  supported: boolean;
  sites: { id: string; label: string; url: string }[];
  states: PageState[];
  contexts?: PageState[];
  access_mode?: string;
};
const initialSites = aiWebsites;
function savedSite() {
  const stored = readBrowserPreference(
    "sjtu.ai.browser-site",
    DEFAULT_BROWSER_SITE,
  );
  if (isTransientFacilitySite(stored)) return DEFAULT_BROWSER_SITE;
  return initialSites.some((item) => item.id === stored)
    ? stored
    : DEFAULT_BROWSER_SITE;
}
const authLabels: Record<string, string> = {
  signed_in: "已登录",
  needs_login: "需要登录",
  unknown: "身份待确认",
};
const phaseLabels: Record<string, string> = {
  opening: "正在加载",
  failed: "页面加载失败",
  blocked: "访问被拦截",
  closed: "会话已关闭",
  authenticating: "正在官方页面认证",
};

export function AIBrowserPanel({
  websiteRequest,
  onClose,
  busy,
  active = true,
  panelOpen,
  embedded = false,
  readingView,
  onReadingChange,
  onCommunityChange,
  onWebsiteChange,
}: {
  websiteRequest?: AIWebsiteRequest | null;
  onClose: () => void;
  busy: boolean;
  active?: boolean;
  panelOpen?: boolean;
  embedded?: boolean;
  readingView?: boolean;
  onReadingChange?: (reading: boolean) => void;
  onCommunityChange?: (available: boolean) => void;
  onWebsiteChange?: (request: AIWebsiteRequest) => void;
}) {
  const effectivePanelOpen = panelOpen ?? active;
  const wasPanelOpen = useRef(effectivePanelOpen);
  const wasActive = useRef(active);
  const viewport = useRef<HTMLDivElement>(null);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [site, setSite] = useState(() => websiteRequest?.site || savedSite());
  const [localReading, setLocalReading] = useState(false);
  const communityReading = readingView ?? localReading;
  const setCommunityReading = (next: boolean) => {
    setLocalReading(next);
    onReadingChange?.(next);
  };
  const [profile, setProfile] = useState<string>(
    websiteRequest?.profile ||
      (readBrowserPreference("sjtu.ai.browser-profile") === "secondary"
        ? "secondary"
        : "default"),
  );
  const requestedSite = useRef<string | null>(websiteRequest?.site || null);
  const handledRequest = useRef<AIWebsiteRequest | null>(null);
  const websiteChanged = useRef(onWebsiteChange);
  websiteChanged.current = onWebsiteChange;
  const openedSelection = useRef<string | null>(null);
  const pendingSelection = useRef<string | null>(null);
  const clearedReopened = useRef(false);
  const [reopenEpoch, setReopenEpoch] = useState(0);
  const [mode, setMode] = useState("full");
  const [error, setError] = useState("");
  const errorSource = useRef<"mount" | "action" | null>(null);
  const setPanelError = (
    message: string,
    source: "mount" | "action" | null,
  ) => {
    errorSource.current = message ? source : null;
    setError(message);
  };
  const [optionsOpen, setOptionsOpen] = useState(false);
  useEffect(() => {
    if (!active || communityReading) setOptionsOpen(false);
  }, [active, communityReading]);
  const optionsTrigger = useRef<HTMLButtonElement>(null);
  const state = campusBrowserContextState(snapshot, profile, site) as
    | PageState
    | undefined;
  const openedPages = (snapshot?.contexts || []).filter(
    (page) =>
      page.profile === profile &&
      typeof page.site === "string" &&
      !["closed", "failed", "cleared", "clearing"].includes(page.phase) &&
      (!page.background_only || page.site === site),
  );
  const currentUrl =
    state?.display_url ||
    state?.url ||
    (state?.host ? `https://${state.host}` : "");
  const actionContext = useRef({ active, site, profile });
  if (
    actionContext.current.active !== active ||
    actionContext.current.site !== site ||
    actionContext.current.profile !== profile
  )
    actionContext.current = { active, site, profile };
  const mounted = useRef(true);
  const actionRevisions = useRef(new Map<string, number>());
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const action = async (
    operation: string,
    args: Record<string, unknown>,
    apply?: () => void,
    failureMessage = "操作失败，请重试。",
  ) => {
    const owner = actionContext.current;
    const revision = (actionRevisions.current.get(operation) ?? 0) + 1;
    actionRevisions.current.set(operation, revision);
    const isCurrent = () =>
      mounted.current &&
      owner.active &&
      actionContext.current === owner &&
      actionRevisions.current.get(operation) === revision;
    if (!isCurrent()) return false;
    setPanelError("", null);
    try {
      await invoke(operation, args);
      if (!isCurrent()) return false;
      apply?.();
      return true;
    } catch (reason) {
      if (isCurrent())
        setPanelError(
          reason instanceof Error ? reason.message : failureMessage,
          "action",
        );
      return false;
    }
  };
  const [address, setAddress] = useState("");
  const addressEditing = useRef(false);
  const addressInput = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (!addressEditing.current) setAddress(currentUrl);
  }, [currentUrl]);
  const navigateAddress = () => {
    const value = address.trim();
    return action(
      "campus_web_navigate",
      { site, profile, action: "url", url: value },
      () => {
        setAddress(/^https?:\/\//i.test(value) ? value : `https://${value}`);
        addressEditing.current = false;
        addressInput.current?.blur();
      },
      "网址跳转失败。",
    );
  };
  useEffect(() => {
    const fresh = websiteRequest && handledRequest.current !== websiteRequest;
    const panelReopened = !wasPanelOpen.current && effectivePanelOpen;
    const becameActive = !wasActive.current && active;
    wasPanelOpen.current = effectivePanelOpen;
    wasActive.current = active;
    if (!active) clearedReopened.current = false;
    let next = fresh ? websiteRequest.site : site;
    const account = fresh ? websiteRequest.profile : profile;
    if (fresh) {
      handledRequest.current = websiteRequest;
      requestedSite.current = next;
      actionContext.current = { active, site: next, profile: account };
      setSite(next);
      setProfile(account);
      setPanelError("", null);
      setOptionsOpen(false);
      addressEditing.current = false;
      if (next !== "community") setCommunityReading(false);
    } else if (panelReopened && active && isTransientFacilitySite(next)) {
      next = savedSite();
      requestedSite.current = next;
      actionContext.current = { active, site: next, profile: account };
      setSite(next);
      setPanelError("", null);
      setOptionsOpen(false);
      addressEditing.current = false;
      setCommunityReading(false);
    }
    if (!active || next === "community") return;
    if (
      browserWindowRequested(account, next) ||
      browserProfilePresentation(snapshot, account, null, true, next) ===
        "detached"
    )
      return;
    const selection = `${account}:${next}`;
    const targetState = campusBrowserContextState(snapshot, account, next) as
      | PageState
      | undefined;
    if (
      targetState?.site === next &&
      targetState.profile === account &&
      ["closed", "failed", "blocked", "cleared"].includes(targetState.phase)
    )
      openedSelection.current = null;
    if (openedSelection.current === selection) {
      if (becameActive) {
        requestedSite.current = next;
        void action("campus_web_activate", { site: next, profile: account });
      }
      return;
    }
    if (pendingSelection.current === selection) return;
    pendingSelection.current = selection;
    requestedSite.current = next;
    void action("campus_web_open", { site: next, profile: account }).then(
      (ok) => {
        if (ok) openedSelection.current = selection;
        else if (requestedSite.current === next) requestedSite.current = null;
        if (pendingSelection.current === selection)
          pendingSelection.current = null;
      },
    );
  }, [websiteRequest, active, effectivePanelOpen, site, profile, reopenEpoch]);
  useEffect(() => {
    const chosen = initialSites.find((item) => item.id === site);
    if (!chosen || (profile !== "default" && profile !== "secondary")) return;
    if (!isTransientFacilitySite(site)) {
      writeBrowserPreference("sjtu.ai.browser-site", site);
    }
    writeBrowserPreference("sjtu.ai.browser-profile", profile);
    websiteChanged.current?.({ site: chosen.id, profile });
  }, [site, profile]);
  const browser = useCampusBrowserBridge<Snapshot>({
    viewport,
    active,
    nativeVisible: !communityReading,
    site,
    profile,
    onError: (message) => setPanelError(message, "mount"),
    onMountSuccess: () => {
      if (errorSource.current === "mount") setPanelError("", null);
    },
    onStatus: (value) => {
      if (
        typeof value?.supported !== "boolean" ||
        !Array.isArray(value.sites) ||
        !Array.isArray(value.states) ||
        value.sites.some(
          (item) =>
            !item ||
            typeof item.id !== "string" ||
            typeof item.label !== "string",
        ) ||
        value.states.some(
          (item) =>
            !item ||
            typeof item.profile !== "string" ||
            typeof item.site !== "string",
        )
      ) {
        setPanelError("网页状态暂不可用，请重试。", "mount");
        return;
      }
      setSnapshot(value);
      if (value.access_mode) setMode(value.access_mode);
      const foregroundSite = value.foreground?.[profile];
      const current = campusBrowserContextState(
        value,
        profile,
        requestedSite.current ||
          foregroundSite ||
          (value.contexts ? site : undefined),
      ) as PageState | undefined;
      if (requestedSite.current && current?.site !== requestedSite.current)
        return;
      requestedSite.current = null;
      if (
        current &&
        ["opening", "loaded", "authenticating"].includes(current.phase)
      ) {
        openedSelection.current = `${profile}:${current.site}`;
        clearedReopened.current = false;
        if (
          errorSource.current === "mount" &&
          current.site === site &&
          ["loaded", "authenticating"].includes(current.phase)
        ) {
          setPanelError("", null);
        }
      } else if (
        current &&
        ["closed", "failed", "blocked", "cleared"].includes(current.phase)
      ) {
        const selection = `${profile}:${current.site}`;
        if (openedSelection.current === selection) {
          openedSelection.current = null;
        }
        if (
          current.phase === "cleared" &&
          current.site === site &&
          active &&
          !clearedReopened.current &&
          pendingSelection.current !== selection
        ) {
          clearedReopened.current = true;
          setReopenEpoch((value) => value + 1);
        }
      }
      if (
        current?.site &&
        current.site !== site &&
        !(
          isTransientFacilitySite(current.site) &&
          !isTransientFacilitySite(site)
        )
      ) {
        setCommunityReading(false);
        setSite(current.site);
        if (!isTransientFacilitySite(current.site)) {
          writeBrowserPreference("sjtu.ai.browser-site", current.site);
        }
      }
    },
  });
  useEffect(() => {
    onCommunityChange?.(site === "community");
  }, [site, onCommunityChange]);
  const chooseMode = (next: string) => {
    if (next === mode) return;
    void action("campus_web_access", { mode: next }, () => setMode(next));
  };
  const selectPage = async (next: string) => {
    if (!(await action("campus_web_activate", { site: next, profile }))) return;
    // 切页保留原生展示模式；旧快照不能抢回 AI 刚打开的独立窗口。
    requestedSite.current = next;
    openedSelection.current = `${profile}:${next}`;
    actionContext.current = { active, site: next, profile };
    setCommunityReading(false);
    setSite(next);
    setOptionsOpen(false);
    if (!isTransientFacilitySite(next)) {
      writeBrowserPreference("sjtu.ai.browser-site", next);
    }
  };
  const closePage = async (next: string) => {
    if (!(await action("campus_web_close_context", { site: next, profile })))
      return;
    setBrowserWindowRequested(profile, false, next);
    setSnapshot(
      (previous) =>
        previous && {
          ...previous,
          contexts: previous.contexts?.filter(
            (page) => page.profile !== profile || page.site !== next,
          ),
        },
    );
    if (next === site) {
      const remaining = openedPages.find((page) => page.site !== next);
      if (remaining) await selectPage(remaining.site);
      else onClose();
    }
  };
  const detached = browser.presentation === "detached";
  const windowClosed =
    detached &&
    (state?.phase === "closed" ||
      state?.visibility === "hidden" ||
      state?.placement === "hidden");
  return (
    <>
      <section
        className={
          embedded ? "ai-browser-panel is-embedded" : "ai-browser-panel"
        }
        aria-label="校园浏览器"
      >
        {(!embedded || !communityReading) && (
          <header className="ai-browser-heading">
            <button
              type="button"
              className="ai-browser-tab"
              onClick={() => setOptionsOpen((v) => !v)}
              aria-label="选择校内平台"
            >
              <Globe size={14} aria-hidden="true" />
              <span>
                {(snapshot?.sites || initialSites).find((s) => s.id === site)
                  ?.label || "校内网页"}
              </span>
              <span
                className="ai-browser-status"
                role="status"
                data-auth={state?.auth || "unknown"}
                aria-label={
                  phaseLabels[state?.phase || ""] ||
                  authLabels[state?.auth || "unknown"]
                }
                title={
                  phaseLabels[state?.phase || ""] ||
                  authLabels[state?.auth || "unknown"]
                }
              >
                <span className="ai-browser-status-dot" />
                {(state?.auth === "needs_login" ||
                  state?.phase === "authenticating") && (
                  <span className="ai-browser-status-pill">需登录</span>
                )}
              </span>
            </button>
            {!embedded && (
              <div>
                <button
                  type="button"
                  aria-label="隐藏浏览器栏"
                  onClick={onClose}
                >
                  <X size={16} />
                </button>
              </div>
            )}
          </header>
        )}
        {!communityReading && (
          <div className="ai-browser-toolbar">
            <button
              type="button"
              aria-label="网页后退"
              onClick={() =>
                void action("campus_web_navigate", {
                  site,
                  profile,
                  action: "back",
                })
              }
            >
              <ArrowLeft size={15} />
            </button>
            <button
              type="button"
              aria-label="网页前进"
              onClick={() =>
                void action("campus_web_navigate", {
                  site,
                  profile,
                  action: "forward",
                })
              }
            >
              <ArrowRight size={15} />
            </button>
            <form
              className="ai-browser-address"
              aria-label="网页地址跳转"
              onSubmit={(event) => {
                event.preventDefault();
                void navigateAddress();
              }}
            >
              <Globe size={13} aria-hidden="true" />
              <input
                aria-label="当前网页地址"
                ref={addressInput}
                value={address}
                inputMode="url"
                autoCapitalize="none"
                autoCorrect="off"
                spellCheck={false}
                placeholder="输入网址，Enter 跳转"
                title={state?.url}
                onChange={(event) => setAddress(event.target.value)}
                onFocus={(event) => {
                  addressEditing.current = true;
                  event.target.select();
                }}
                onBlur={() => {
                  if (addressEditing.current) setAddress(currentUrl);
                  addressEditing.current = false;
                }}
                onKeyDown={(event) => {
                  if (event.key === "Escape") {
                    event.preventDefault();
                    setAddress(currentUrl);
                    addressEditing.current = false;
                    event.currentTarget.blur();
                  }
                }}
              />
            </form>
            <button
              type="button"
              aria-label="刷新网页"
              onClick={() =>
                void action("campus_web_navigate", {
                  site,
                  profile,
                  action: "reload",
                })
              }
            >
              <RefreshCw size={15} />
            </button>
            {!detached && (
              <button
                type="button"
                aria-label="独立窗口打开"
                title="独立窗口打开"
                disabled={browser.presenting || busy}
                onClick={() => void browser.present("window")}
              >
                <ArrowUpRight size={16} />
              </button>
            )}
            <button
              ref={optionsTrigger}
              type="button"
              aria-label="浏览器选项"
              aria-expanded={optionsOpen}
              onClick={() => setOptionsOpen(!optionsOpen)}
            >
              <MoreHorizontal size={17} />
            </button>
          </div>
        )}
        {optionsOpen && active && !communityReading && (
          <AIFloatingMenu
            anchorRef={optionsTrigger}
            onClose={() => setOptionsOpen(false)}
            width={280}
          >
            <section
              className="ai-browser-options"
              role="dialog"
              aria-label="浏览器选项"
            >
              <p className="ai-browser-identity">
                {phaseLabels[state?.phase || ""] ||
                  authLabels[state?.auth || "unknown"]}
              </p>
              {openedPages.length > 0 && (
                <section
                  className="ai-browser-open-pages"
                  aria-label="已打开页面"
                >
                  <span>已打开页面</span>
                  {openedPages.map((page) => {
                    const label =
                      (snapshot?.sites || initialSites).find(
                        (item) => item.id === page.site,
                      )?.label || page.site;
                    return (
                      <div key={page.site}>
                        <button
                          type="button"
                          aria-label={`切换到${label}`}
                          aria-pressed={page.site === site}
                          onClick={() => void selectPage(page.site)}
                        >
                          {label}
                        </button>
                        <button
                          type="button"
                          aria-label={`关闭${label}页面`}
                          title={`关闭${label}页面`}
                          onClick={() => void closePage(page.site)}
                        >
                          <X size={15} />
                        </button>
                      </div>
                    );
                  })}
                </section>
              )}
              <label>
                校内平台
                <select
                  aria-label="校内平台"
                  value={site}
                  onChange={(event) => {
                    const next = event.target.value;
                    requestedSite.current = next;
                    actionContext.current = { active, site: next, profile };
                    setCommunityReading(false);
                    setSite(next);
                    setOptionsOpen(false);
                    if (!isTransientFacilitySite(next)) {
                      writeBrowserPreference("sjtu.ai.browser-site", next);
                    }
                  }}
                >
                  {(() => {
                    const allSites = snapshot?.sites || initialSites;
                    const primarySites = allSites.filter(
                      (s) => !isTransientFacilitySite(s.id) && s.id !== "web",
                    );
                    const secondarySites = allSites.filter(
                      (s) => isTransientFacilitySite(s.id) || s.id === "web",
                    );
                    if (primarySites.length > 0 && secondarySites.length > 0) {
                      return (
                        <>
                          <optgroup label="常用校内平台">
                            {primarySites.map((s) => (
                              <option key={s.id} value={s.id}>
                                {s.label}
                              </option>
                            ))}
                          </optgroup>
                          <optgroup label="设施预约与其他">
                            {secondarySites.map((s) => (
                              <option key={s.id} value={s.id}>
                                {s.label}
                              </option>
                            ))}
                          </optgroup>
                        </>
                      );
                    }
                    return allSites.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.label}
                      </option>
                    ));
                  })()}
                </select>
              </label>
              <label>
                浏览器账户
                <select
                  aria-label="浏览器账户"
                  value={profile}
                  onChange={(event) => {
                    const nextProfile = event.target.value;
                    requestedSite.current = site;
                    actionContext.current = {
                      active,
                      site,
                      profile: nextProfile,
                    };
                    setPanelError("", null);
                    setProfile(nextProfile);
                    setOptionsOpen(false);
                  }}
                >
                  <option value="default">默认账户</option>
                  <option value="secondary">备用账户</option>
                </select>
              </label>
              <fieldset className="ai-browser-permissions">
                <legend>网页操作权限</legend>
                <label>
                  <input
                    type="checkbox"
                    checked={mode === "full"}
                    onChange={() => chooseMode("full")}
                  />
                  完全访问
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={mode === "confirm"}
                    onChange={() => chooseMode("confirm")}
                  />
                  先确认后执行
                </label>
                <span>
                  {mode === "full"
                    ? "已授权 Agent 直接操作网页"
                    : "网页变更等待确认卡片"}
                </span>
              </fieldset>
            </section>
          </AIFloatingMenu>
        )}
        {!embedded && site === "community" && (
          <div className="ai-browser-community-tabs">
            <button
              type="button"
              aria-pressed={communityReading}
              onClick={() => setCommunityReading(true)}
            >
              社区阅读
            </button>
            <button
              type="button"
              aria-pressed={!communityReading}
              onClick={() => setCommunityReading(false)}
            >
              水源官网
            </button>
          </div>
        )}
        {site === "community" && (
          <div
            className="ai-browser-reader"
            hidden={!communityReading}
            inert={!communityReading ? true : undefined}
          >
            <ShuiyuanPanel
              profile={profile}
              active={active && communityReading}
              onOpenOfficial={(url) => {
                setCommunityReading(false);
                void action(url ? "campus_web_navigate" : "campus_web_open", {
                  site: "community",
                  profile,
                  ...(url ? { action: "url", url } : {}),
                });
              }}
            />
          </div>
        )}
        <div
          className="ai-browser-viewport"
          ref={viewport}
          hidden={communityReading && site === "community"}
          aria-label="内嵌校内网页"
        >
          {detached || state?.surface_mode === "hidden" ? (
            <div className="ai-browser-empty" role="status">
              <span>
                {state?.surface_mode === "hidden"
                  ? "网页已隐藏"
                  : windowClosed
                    ? "独立窗口已关闭"
                    : "网页已在独立窗口打开"}
              </span>
              <button
                type="button"
                disabled={browser.presenting || busy}
                onClick={() => void browser.present("window")}
              >
                {windowClosed ? "重新打开窗口" : "显示独立窗口"}
              </button>
              <button
                type="button"
                disabled={browser.presenting || busy}
                onClick={() => void browser.present("embedded")}
              >
                回到侧栏
              </button>
            </div>
          ) : snapshot?.supported === false ? (
            <div className="ai-browser-empty">
              当前设备暂不支持内嵌校园网页。
            </div>
          ) : null}
        </div>
        {(error || busy) && (
          <footer className="ai-browser-footer">
            <span role={error ? "alert" : undefined}>
              {error || "Agent 正在执行任务"}
            </span>
          </footer>
        )}
      </section>
    </>
  );
}
