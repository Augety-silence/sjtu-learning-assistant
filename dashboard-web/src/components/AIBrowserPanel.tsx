import {
  ArrowLeft,
  ArrowRight,
  Globe,
  MoreHorizontal,
  RefreshCw,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { AIFloatingMenu } from "@/components/AIFloatingMenu";
import { ShuiyuanPanel } from "@/components/ShuiyuanPanel";
import type { AIWebsiteRequest } from "@/lib/aiWebsiteNavigation";
import { invoke } from "@/lib/api";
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
  quality?: {
    controls: number;
    has_text: boolean;
    missing_create_control: boolean;
  };
};
type Snapshot = {
  supported: boolean;
  sites: { id: string; label: string; url: string }[];
  states: PageState[];
  access_mode?: string;
};
const initialSites = [
  { id: "drive", label: "交大云盘" },
  { id: "questionnaire", label: "交大问卷" },
  { id: "canvas", label: "Canvas" },
  { id: "mail", label: "交大邮箱" },
  { id: "community", label: "水源社区" },
];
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
  embedded = false,
  readingView,
  onReadingChange,
  onCommunityChange,
}: {
  websiteRequest?: AIWebsiteRequest | null;
  onClose: () => void;
  busy: boolean;
  active?: boolean;
  embedded?: boolean;
  readingView?: boolean;
  onReadingChange?: (reading: boolean) => void;
  onCommunityChange?: (available: boolean) => void;
}) {
  const viewport = useRef<HTMLDivElement>(null);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [site, setSite] = useState(
    () =>
      websiteRequest?.site ||
      localStorage.getItem("sjtu.ai.browser-site") ||
      "drive",
  );
  const [localReading, setLocalReading] = useState(false);
  const communityReading = readingView ?? localReading;
  const setCommunityReading = (next: boolean) => {
    setLocalReading(next);
    onReadingChange?.(next);
  };
  const [profile, setProfile] = useState<string>(
    websiteRequest?.profile || "default",
  );
  const requestedSite = useRef<string | null>(websiteRequest?.site || null);
  const [mode, setMode] = useState("full");
  const [error, setError] = useState("");
  const [optionsOpen, setOptionsOpen] = useState(false);
  useEffect(() => {
    if (!active || communityReading) setOptionsOpen(false);
  }, [active, communityReading]);
  const optionsTrigger = useRef<HTMLButtonElement>(null);
  const state = snapshot?.states.find((s) => s.profile === profile);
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
    setError("");
    try {
      await invoke(operation, args);
      if (!isCurrent()) return false;
      apply?.();
      return true;
    } catch (reason) {
      if (isCurrent())
        setError(reason instanceof Error ? reason.message : failureMessage);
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
    if (!websiteRequest) return;
    const { site: next, profile: account } = websiteRequest;
    requestedSite.current = next;
    actionContext.current = { active, site: next, profile: account };
    setSite(next);
    setProfile(account);
    setError("");
    setOptionsOpen(false);
    addressEditing.current = false;
    localStorage.setItem("sjtu.ai.browser-site", next);
    if (next !== "community") {
      setCommunityReading(false);
      void action("campus_web_open", { site: next, profile: account });
    }
  }, [websiteRequest]);
  useCampusBrowserBridge<Snapshot>({
    viewport,
    active,
    nativeVisible: !communityReading,
    site,
    profile,
    onError: setError,
    onStatus: (value) => {
      setSnapshot(value);
      if (value.access_mode) setMode(value.access_mode);
      const current = value.states.find((s) => s.profile === profile);
      if (requestedSite.current && current?.site !== requestedSite.current)
        return;
      requestedSite.current = null;
      if (current?.site && current.site !== site) {
        setCommunityReading(false);
        setSite(current.site);
        localStorage.setItem("sjtu.ai.browser-site", current.site);
      }
    },
  });
  useEffect(() => {
    onCommunityChange?.(site === "community");
  }, [site, onCommunityChange]);
  const chooseMode = (next: string) =>
    void action("campus_web_access", { mode: next }, () => setMode(next));
  return (
    <>
      <section
        className={
          embedded ? "ai-browser-panel is-embedded" : "ai-browser-panel"
        }
        aria-label="Agent 浏览器"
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
                    localStorage.setItem("sjtu.ai.browser-site", next);
                    void action("campus_web_open", { site: next, profile });
                  }}
                >
                  {(snapshot?.sites || initialSites).map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                浏览器账户
                <select
                  aria-label="浏览器账户"
                  value={profile}
                  onChange={(event) => setProfile(event.target.value)}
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
          {snapshot?.supported === false ? (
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
