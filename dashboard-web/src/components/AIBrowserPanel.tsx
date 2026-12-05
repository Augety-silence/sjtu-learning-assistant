import {
  ArrowLeft,
  ArrowRight,
  Globe,
  MoreHorizontal,
  RefreshCw,
  X,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { AIFloatingMenu } from "@/components/AIFloatingMenu";
import { invoke } from "@/lib/api";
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
let viewportRevision = 0;

export function AIBrowserPanel({
  onClose,
  busy,
  active = true,
}: {
  onClose: () => void;
  busy: boolean;
  active?: boolean;
}) {
  const viewport = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLElement>(null);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [site, setSite] = useState(
    () => localStorage.getItem("sjtu.ai.browser-site") || "drive",
  );
  const [profile, setProfile] = useState("default");
  const [mode, setMode] = useState("full");
  const [error, setError] = useState("");
  const [optionsOpen, setOptionsOpen] = useState(false);
  const optionsTrigger = useRef<HTMLButtonElement>(null);
  const [width, setWidth] = useState(
    () => Number(localStorage.getItem("sjtu.ai.browser-width")) || 500,
  );
  const state = snapshot?.states.find((s) => s.profile === profile);
  const currentUrl =
    state?.display_url ||
    state?.url ||
    (state?.host ? `https://${state.host}` : "");
  const [address, setAddress] = useState("");
  const addressEditing = useRef(false);
  const addressInput = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (!addressEditing.current) setAddress(currentUrl);
  }, [currentUrl]);
  const navigateAddress = async () => {
    setError("");
    try {
      const value = address.trim();
      await invoke("campus_web_navigate", {
        site,
        profile,
        action: "url",
        url: value,
      });
      setAddress(/^https?:\/\//i.test(value) ? value : `https://${value}`);
      addressEditing.current = false;
      addressInput.current?.blur();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "网址跳转失败。");
    }
  };
  const lastRect = useRef({ x: 0, y: 0, width: 320, height: 120 });
  const mountedSite = useRef(site);
  mountedSite.current = site;
  const mount = useCallback(
    async (visible = true) => {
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
      await invoke("campus_web_mount", {
        site,
        profile,
        lease_ms: 4000,
        rect: {
          x: Math.max(0, bounds.x),
          y: Math.max(0, bounds.y),
          width: bounds.width,
          height: bounds.height,
        },
        visible:
          visible &&
          active &&
          !document.hidden &&
          !modal &&
          Boolean(viewport.current?.isConnected) &&
          bounds.width > 10 &&
          bounds.height > 10,
        detached: false,
        revision: viewportRevision,
      });
    },
    [site, profile, active],
  );
  useEffect(() => {
    let active = true;
    const read = () =>
      void invoke<Snapshot>("campus_web_status")
        .then((value) => {
          if (!active) return;
          setSnapshot(value);
          if (value.access_mode) setMode(value.access_mode);
          const current = value.states.find((s) => s.profile === profile);
          if (current?.site && current.site !== mountedSite.current) {
            setSite(current.site);
            localStorage.setItem("sjtu.ai.browser-site", current.site);
          }
        })
        .catch(() => {
          if (active) setError("网页服务暂不可用，请稍后重试。");
        });
    read();
    const timer = window.setInterval(read, 1500);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [profile]);
  useEffect(() => {
    const parent = panel.current?.parentElement;
    const clamped = Math.max(
      320,
      Math.min(width, Math.max(320, window.innerWidth - 570)),
    );
    parent?.style.setProperty("--ai-browser-width", `${clamped}px`);
    localStorage.setItem("sjtu.ai.browser-width", String(width));
  }, [width]);
  useEffect(() => {
    let alive = true;
    let frame = 0;
    const schedule = () => {
      if (!alive) return;
      window.cancelAnimationFrame(frame);
      frame = window.requestAnimationFrame(() => {
        if (!alive) return;
        void mount().catch((reason) => {
          if (alive)
            setError(
              reason instanceof Error ? reason.message : "网页面板打开失败。",
            );
        });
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
    // ResizeObserver 不报告仅位置变化；续租也让原生网页在前端失联时自行隐藏。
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
      void mount(false).catch(() => {});
    };
  }, [mount]);
  const action = async (operation: string, args: Record<string, unknown>) => {
    setError("");
    try {
      await invoke(operation, args);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "操作失败，请重试。");
    }
  };
  const chooseMode = (next: string) =>
    void action("campus_web_access", { mode: next }).then(
      () =>
        void invoke<Snapshot>("campus_web_status").then((s) => {
          setSnapshot(s);
          setMode(s.access_mode || mode);
        }),
    );
  return (
    <>
      <div
        className="ai-browser-resizer"
        role="separator"
        aria-label="调整浏览器栏宽度"
        aria-orientation="vertical"
        aria-valuemin={320}
        aria-valuemax={1400}
        aria-valuenow={width}
        tabIndex={0}
        onKeyDown={(event) => {
          if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
            event.preventDefault();
            setWidth(
              event.key === "Home"
                ? 320
                : event.key === "End"
                  ? Math.max(320, window.innerWidth - 570)
                  : Math.max(
                      320,
                      Math.min(
                        window.innerWidth - 570,
                        width + (event.key === "ArrowLeft" ? 24 : -24),
                      ),
                    ),
            );
          }
        }}
        onPointerDown={(event) => {
          if (event.button !== 0) return;
          event.preventDefault();
          event.currentTarget.setPointerCapture(event.pointerId);
        }}
        onPointerMove={(event) => {
          if (event.currentTarget.hasPointerCapture(event.pointerId)) {
            setWidth(
              Math.max(
                320,
                Math.min(
                  window.innerWidth - 570,
                  window.innerWidth - event.clientX,
                ),
              ),
            );
          }
        }}
        onPointerUp={(event) => {
          if (event.currentTarget.hasPointerCapture(event.pointerId))
            event.currentTarget.releasePointerCapture(event.pointerId);
        }}
      />
      <aside className="ai-browser-panel" ref={panel} aria-label="Agent 浏览器">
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
          <div>
            <button type="button" aria-label="隐藏浏览器栏" onClick={onClose}>
              <X size={16} />
            </button>
          </div>
        </header>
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
        {optionsOpen && (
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
                    setSite(event.target.value);
                    localStorage.setItem(
                      "sjtu.ai.browser-site",
                      event.target.value,
                    );
                    void action("campus_web_open", {
                      site: event.target.value,
                      profile,
                    });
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
        <div
          className="ai-browser-viewport"
          ref={viewport}
          aria-label="内嵌校内网页"
        >
          {snapshot?.supported === false ? (
            <div className="ai-browser-empty">
              此实验目前支持 macOS 14 及以上。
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
      </aside>
    </>
  );
}
