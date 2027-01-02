import {
  ArrowUpRight,
  BookOpen,
  HardDrive,
  ListChecks,
  Mail,
  MessagesSquare,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { useEffect, useState } from "react";
import { CampusBrowserScreen } from "@/components/CampusBrowserScreen";
import { CampusFacilitiesView } from "@/components/CampusFacilitiesView";
import { LoadingSpinner } from "@/components/ui/LoadingSpinner";
import {
  type AIWebsiteId,
  aiWebsites,
  requestAIWebsite,
} from "@/lib/aiWebsiteNavigation";
import { invoke, openExternal } from "@/lib/api";
import {
  browserProfilePresentation,
  type CampusBrowserCapability,
  campusBrowserContextState,
} from "@/lib/campusBrowserPresentation";
import { presentCampusBrowser } from "@/lib/campusBrowserWindow";
import { runWithSystemBrowser } from "@/lib/inAppBrowser";
import { uiClock } from "@/lib/uiClock";
import { V2Button, V2Dialog } from "@/v2/primitives";
import "./campus-web.css";

type Site = { id: string; label: string; url: string };
type Snapshot = Omit<CampusBrowserCapability, "states"> & {
  supported: boolean;
  profiles: { id: string; label: string }[];
  sites: Site[];
  states: {
    profile: string;
    site: string;
    phase: string;
    host: string;
    placement?: string;
    visibility?: "visible" | "hidden";
    surface_mode?: "window" | "embedded" | "hidden";
  }[];
  platform_scope: string;
  cloud_connection?: { status: string };
};
const icons = {
  canvas: BookOpen,
  mail: Mail,
  drive: HardDrive,
  questionnaire: ListChecks,
  community: MessagesSquare,
};
const phases: Record<string, string> = {
  opening: "正在打开网页",
  loaded: "页面已加载",
  authenticating: "jAccount 认证页面",
  needs_login: "需要在官方页面登录",
  failed: "网页加载失败，可重新打开",
  blocked: "已阻止不支持的导航",
  clearing: "正在清除网页登录数据",
  cleared: "网页登录数据已清除",
  closed: "网页窗口已关闭",
};
export function CampusWebView() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [profile, setProfile] = useState<"default" | "secondary">(() =>
    localStorage.getItem("sjtu.campus-web.profile") === "secondary"
      ? "secondary"
      : "default",
  );
  const [browserSite, setBrowserSite] = useState<Site | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<
    | { kind: "clear"; profile: string; label: string }
    | { kind: "external"; site: Site }
    | null
  >(null);
  useEffect(() => {
    let active = true;
    const read = () => {
      if (document.hidden) return;
      void invoke<Snapshot>("campus_web_status")
        .then((data) => {
          if (active) {
            setSnapshot(data);
            setError("");
          }
        })
        .catch(() => {
          if (active) setError("暂时无法读取网页服务，请重新进入这个页面。");
        });
    };
    read();
    const timer = uiClock.setInterval(read, 2500);
    document.addEventListener("visibilitychange", read);
    return () => {
      active = false;
      uiClock.clearInterval(timer);
      document.removeEventListener("visibilitychange", read);
    };
  }, []);
  const presentation = snapshot
    ? browserProfilePresentation(snapshot, profile)
    : null;
  const browserAvailable =
    presentation != null && presentation !== "unavailable";
  const state = snapshot?.states.find((item) => item.profile === profile);
  const profileClearing =
    state?.phase === "clearing" ||
    Boolean(
      snapshot?.contexts?.some(
        (item) => item.profile === profile && item.phase === "clearing",
      ),
    );
  const visibleSites = (snapshot?.sites ?? []).filter(
    (site) => site.id !== "web",
  );
  const label =
    snapshot?.profiles.find((item) => item.id === profile)?.label ?? "默认账户";
  const act = async (action: () => Promise<unknown>) => {
    setError("");
    setBusy(true);
    try {
      await action();
      setSnapshot(await invoke<Snapshot>("campus_web_status"));
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "操作失败，请稍后重试。",
      );
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="campus-web">
      <div className="campus-web-toolbar">
        <label>
          网页登录账户
          <select
            aria-label="网页登录账户"
            value={profile}
            disabled={busy}
            onChange={(event) => {
              if (
                event.target.value !== "default" &&
                event.target.value !== "secondary"
              )
                return;
              setProfile(event.target.value);
              localStorage.setItem(
                "sjtu.campus-web.profile",
                event.target.value,
              );
              setError("");
            }}
          >
            {(
              snapshot?.profiles ?? [
                { id: "default", label: "默认账户" },
                { id: "secondary", label: "备用账户" },
              ]
            ).map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
              </option>
            ))}
          </select>
        </label>
        <V2Button
          disabled={busy || !snapshot?.supported || profileClearing}
          onClick={() => setConfirm({ kind: "clear", profile, label })}
        >
          <Trash2 size={15} />
          清除网页登录态
        </V2Button>
      </div>
      {snapshot && !browserAvailable && (
        <p className="campus-web-note">{snapshot.platform_scope}</p>
      )}
      <div className="campus-web-state" role="status">
        {error ||
          (state
            ? `${phases[state.phase] ?? "状态待确认"}${state.host ? ` · ${state.host}` : ""}`
            : snapshot
              ? "首次使用请在应用内完成 jAccount 登录"
              : "正在读取网页服务")}
        {!error && state?.phase === "opening" && <LoadingSpinner size={14} />}
      </div>
      <div className="campus-web-grid">
        {visibleSites.map((site) => {
          const Icon = icons[site.id as keyof typeof icons] ?? BookOpen;
          const siteState =
            campusBrowserContextState(snapshot, profile, site.id) ??
            (state?.site === site.id ? state : undefined);
          const sitePresentation = browserProfilePresentation(
            snapshot,
            profile,
            null,
            true,
            site.id,
          );
          const siteDetached = sitePresentation === "detached";
          const siteWindowClosed =
            siteDetached &&
            (siteState?.phase === "closed" ||
              siteState?.visibility === "hidden" ||
              siteState?.placement === "hidden");
          return (
            <section className="campus-web-card" key={site.id}>
              <div className="campus-web-card-title">
                <Icon size={21} />
                <h2>{site.label}</h2>
              </div>
              <span className="campus-web-domain">
                {new URL(site.url).hostname}
              </span>
              <div className="campus-web-actions">
                {site.id === "community" &&
                  browserAvailable &&
                  presentation === "embedded" && (
                    <V2Button
                      disabled={busy}
                      onClick={() => requestAIWebsite("community", profile)}
                    >
                      读取社区内容
                    </V2Button>
                  )}
                {browserAvailable && (
                  <V2Button
                    disabled={busy || profileClearing}
                    onClick={() =>
                      void act(() =>
                        presentCampusBrowser(
                          site.id,
                          profile,
                          "window",
                          siteState?.site !== site.id,
                        ),
                      )
                    }
                  >
                    <ArrowUpRight size={15} />
                    {siteWindowClosed ? "重新打开窗口" : "独立窗口打开"}
                  </V2Button>
                )}
                {browserAvailable &&
                  siteState?.site === site.id &&
                  siteDetached && (
                    <V2Button
                      disabled={busy}
                      onClick={() =>
                        void act(async () => {
                          await presentCampusBrowser(
                            site.id,
                            profile,
                            "embedded",
                          );
                          if (
                            aiWebsites.some((website) => website.id === site.id)
                          )
                            requestAIWebsite(site.id as AIWebsiteId, profile);
                          else setBrowserSite(site);
                        })
                      }
                    >
                      回到侧栏
                    </V2Button>
                  )}
                <div className="campus-web-open-actions">
                  {browserAvailable && (
                    <V2Button
                      disabled={busy || profileClearing}
                      onClick={() => {
                        if (
                          presentation !== "embedded" ||
                          (site.id === "drive" && profile === "default")
                        )
                          setBrowserSite(site);
                        else if (
                          aiWebsites.some((website) => website.id === site.id)
                        )
                          requestAIWebsite(site.id as AIWebsiteId, profile);
                        else setBrowserSite(site);
                      }}
                    >
                      <RefreshCw size={15} />
                      {site.id === "drive" && profile === "default"
                        ? "登录并连接云盘"
                        : presentation === "embedded"
                          ? "在应用内打开"
                          : "打开官方网页"}
                    </V2Button>
                  )}
                  <V2Button
                    disabled={busy}
                    aria-label={`在系统浏览器打开${site.label}`}
                    title="使用系统浏览器自己的登录态"
                    onClick={() => setConfirm({ kind: "external", site })}
                  >
                    <ArrowUpRight size={16} />
                  </V2Button>
                </div>
              </div>
            </section>
          );
        })}
      </div>
      {profile === "default" && snapshot?.cloud_connection?.status && (
        <p className="campus-web-note" role="status">
          {
            (
              {
                waiting_login: "先登录交大云盘，登录后自动验证并保存连接。",
                checking: "正在验证云盘连接…",
                connected: "交大云盘已自动连接，无需复制 UserToken。",
                failed: "云盘连接未完成，请在统一交大登录中检查连接。",
              } as Record<string, string>
            )[snapshot.cloud_connection.status]
          }
        </p>
      )}
      <CampusFacilitiesView profile={profile} />
      {browserSite && (
        <CampusBrowserScreen
          site={browserSite.id}
          url={browserSite.id === "community" ? browserSite.url : undefined}
          profile={profile}
          title={browserSite.label}
          onClose={() => setBrowserSite(null)}
        />
      )}
      {confirm && (
        <V2Dialog
          title={confirm.kind === "clear" ? "清除网页登录态" : "打开系统浏览器"}
          onClose={() => !busy && setConfirm(null)}
        >
          <p>
            {confirm.kind === "clear"
              ? `清除“${confirm.label}”的 Cookie、网页存储与缓存，并关闭这个账户的网页窗口。`
              : `通过系统浏览器打开 ${confirm.site.url}，登录态由系统浏览器管理。`}
          </p>
          {confirm.kind === "clear" && (
            <p>本地学习资料、接口密钥和其他网页登录账户保留。</p>
          )}
          <div className="campus-web-confirm">
            <V2Button disabled={busy} onClick={() => setConfirm(null)}>
              取消
            </V2Button>
            <V2Button
              disabled={busy}
              onClick={() => {
                const request = confirm;
                setConfirm(null);
                void act(async () => {
                  if (request.kind === "clear") {
                    await invoke("campus_web_clear", {
                      profile: request.profile,
                      confirmed: true,
                    });
                    if (request.profile === "default") {
                      window.dispatchEvent(new Event("sjtu-campus-configured"));
                    }
                    return;
                  }
                  await runWithSystemBrowser(() =>
                    openExternal(request.site.url),
                  );
                });
              }}
            >
              确认
            </V2Button>
          </div>
        </V2Dialog>
      )}
    </div>
  );
}
