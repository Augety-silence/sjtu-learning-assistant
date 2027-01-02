import {
  type ReactNode,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { Button } from "@/components/ui/Button";
import { type CanvasWebConnection, invoke } from "@/lib/api";
import {
  campusBrowserFailure,
  campusBrowserPhase,
} from "@/lib/campusBrowserFailure";
import {
  browserProfilePresentation,
  browserWindowRequested,
  type CampusBrowserCapability,
  type CampusBrowserPresentation,
  campusBrowserContextState,
  campusPresentationEvent,
} from "@/lib/campusBrowserPresentation";
import {
  type CampusBrowserMode,
  presentCampusBrowser,
} from "@/lib/campusBrowserWindow";
import { uiClock } from "@/lib/uiClock";
import { useModalFocus } from "@/lib/useModalFocus";
import "./CampusBrowserScreen.css";

export type CampusStatus = {
  state: string;
  connected: boolean;
  mail_connected: boolean;
  cloud_connected: boolean;
  mail_account: string;
  login_revision?: number;
};

export type CampusSessionStatus = CampusBrowserCapability & {
  canvas_connection?: CanvasWebConnection;
};

export function CampusBrowserScreen({
  site = "mail",
  url,
  profile = "default",
  login = false,
  connectServices = true,
  oauth = false,
  preserveSession = false,
  onSessionStatus,
  onUnavailable,
  title = "校内网页",
  inline = false,
  fitContent = false,
  backLabel = "返回",
  headerContent,
  footer,
  onClose,
  onComplete,
  onAuthorized,
  onExternalCallback,
}: {
  site?: string;
  url?: string;
  profile?: string;
  login?: boolean;
  connectServices?: boolean;
  oauth?: boolean;
  preserveSession?: boolean;
  onSessionStatus?: (status: CampusSessionStatus) => void;
  onUnavailable?: (message: string) => void;
  title?: string;
  inline?: boolean;
  fitContent?: boolean;
  backLabel?: string;
  headerContent?: ReactNode;
  footer?: ReactNode;
  onClose: () => void;
  onComplete?: (status: CampusStatus) => void;
  onAuthorized?: () => void;
  onExternalCallback?: () => void;
}) {
  const screen = useRef<HTMLElement>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const close = useRef<HTMLButtonElement>(null);
  const revision = useRef(0);
  const [started, setStarted] = useState(preserveSession);
  const [mountedSite, setMountedSite] = useState(site);
  const [presentation, setPresentation] =
    useState<CampusBrowserPresentation | null>(null);
  const presentationRef = useRef(presentation);
  presentationRef.current = presentation;
  const [presenting, setPresenting] = useState(false);
  const [windowClosed, setWindowClosed] = useState(false);
  const [opening, setOpening] = useState(!preserveSession);
  const [openAttempt, setOpenAttempt] = useState(0);
  const [connecting, setConnecting] = useState(false);
  const [notice, setNotice] = useState(
    preserveSession ? "" : "正在打开官方网页…",
  );
  const [retry, setRetry] = useState(0);
  const hasGuide = headerContent != null;
  const guideChoice = useRef<boolean | null>(null);
  const [guideOpen, setGuideOpen] = useState(
    () => !(window.innerWidth <= 800 && window.innerHeight <= 650),
  );
  useEffect(() => {
    if (!hasGuide) return;
    const updateGuide = () => {
      if (guideChoice.current == null)
        setGuideOpen(!(window.innerWidth <= 800 && window.innerHeight <= 650));
    };
    updateGuide();
    window.addEventListener("resize", updateGuide);
    return () => window.removeEventListener("resize", updateGuide);
  }, [hasGuide]);
  const toggleGuide = () => {
    const next = !guideOpen;
    guideChoice.current = next;
    setGuideOpen(next);
  };
  const complete = useRef(onComplete);
  complete.current = onComplete;
  const authorized = useRef(onAuthorized);
  authorized.current = onAuthorized;
  const sessionStatus = useRef(onSessionStatus);
  sessionStatus.current = onSessionStatus;
  const unavailable = useRef(onUnavailable);
  unavailable.current = onUnavailable;
  const externalCallback = useRef(onExternalCallback);
  externalCallback.current = onExternalCallback;
  const nativeFailed = useRef(false);
  const failNative = useCallback((message: string) => {
    if (nativeFailed.current) return;
    nativeFailed.current = true;
    setConnecting(false);
    setStarted(false);
    setPresentation("unavailable");
    setNotice(message);
    unavailable.current?.(message);
  }, []);
  const rejectNativeFailure = useCallback(
    (status: unknown) => {
      if (
        browserProfilePresentation(
          status as CampusBrowserCapability,
          profile,
          null,
          true,
          mountedSite,
        ) === "detached" &&
        campusBrowserPhase(status, profile, mountedSite) === "closed"
      )
        return false;
      const message = campusBrowserFailure(status, profile, mountedSite);
      if (!message) return false;
      failNative(message);
      return true;
    },
    [profile, mountedSite, failNative],
  );
  useModalFocus(screen, onClose, { initialFocusRef: close, active: !inline });
  useEffect(() => {
    nativeFailed.current = false;
    setConnecting(false);
    if (preserveSession && openAttempt === 0) {
      setMountedSite(site);
      setStarted(true);
      setOpening(false);
      setPresentation(null);
      setNotice("正在确认网页连接…");
      return;
    }
    let active = true;
    setOpening(true);
    setStarted(false);
    setPresentation(null);
    const operation = oauth
      ? "jaccount_authorize"
      : login
        ? "campus_sso_login"
        : url
          ? "campus_web_navigate"
          : "campus_web_open";
    const args = login
      ? {}
      : !oauth && url
        ? { site, profile, action: "url", url }
        : { site, profile };
    void invoke<
      CampusBrowserCapability & {
        site?: string;
        status?: string;
        automatic_callback?: boolean;
      }
    >(operation, args)
      .then((result) => {
        if (!active) return;
        setMountedSite(
          typeof result?.site === "string" && result.site ? result.site : site,
        );
        const next = browserProfilePresentation(result, profile, "embedded");
        setPresentation(next);
        if (next === "unavailable") {
          const message = "当前系统无法打开应用内校园网页，请返回配置后重试。";
          failNative(message);
          return;
        }
        setStarted(true);
        if (next === "external") {
          setNotice(
            oauth
              ? "请在系统浏览器完成官方授权，应用会自动检查结果。"
              : "请在系统浏览器完成官方操作，返回后检查连接状态。",
          );
          if (oauth && result.automatic_callback === false) {
            externalCallback.current?.();
          }
          return;
        }
        setNotice(
          next === "detached"
            ? "请在独立窗口完成官方操作，应用会检查连接状态。"
            : oauth
              ? "请在官方页面授权。完成后自动同步课表、考试与成绩。"
              : login
                ? connectServices
                  ? "请在官方页面登录。完成后自动连接邮箱与云盘。"
                  : "请在官方页面完成 jAccount 登录，返回后验证校园身份。"
                : "",
        );
      })
      .catch((error) => {
        if (active) {
          const message =
            error instanceof Error ? error.message : "网页未打开。";
          failNative(message);
        }
      })
      .finally(() => {
        if (active) setOpening(false);
      });
    return () => {
      active = false;
    };
  }, [
    site,
    profile,
    url,
    login,
    oauth,
    openAttempt,
    preserveSession,
    connectServices,
    failNative,
  ]);
  useEffect(() => {
    if (!started || presentation !== "embedded" || !viewport.current) return;
    const element = viewport.current;
    let active = true;
    let mounting = false;
    const mount = async (visible = true) => {
      if (
        browserWindowRequested(profile, mountedSite) ||
        presentationRef.current === "detached"
      )
        return;
      if (mounting && visible) return;
      mounting = true;
      const box = element.getBoundingClientRect();
      revision.current = Math.max(Date.now(), revision.current + 1);
      try {
        const result = await invoke<CampusBrowserCapability>(
          "campus_web_mount",
          {
            site: mountedSite,
            profile,
            detached: false,
            lease_ms: 4000,
            revision: revision.current,
            fit_content: login || fitContent,
            viewport: { width: window.innerWidth, height: window.innerHeight },
            rect: {
              x: Math.max(0, box.x),
              y: Math.max(0, box.y),
              width: box.width,
              height: box.height,
            },
            visible:
              visible &&
              active &&
              !document.hidden &&
              !document.querySelector("[data-builtin-browser-modal]"),
          },
        );
        if (
          active &&
          visible &&
          !browserWindowRequested(profile, mountedSite)
        ) {
          const next = browserProfilePresentation(
            result,
            profile,
            null,
            true,
            mountedSite,
          );
          if (next === "unavailable")
            throw new Error("浏览器暂未连接，请重新打开官方页面。");
          if (next != null && next !== "embedded") setPresentation(next);
        }
      } catch (reason) {
        if (active && visible) {
          const message =
            reason instanceof Error
              ? reason.message
              : "浏览器暂未连接，请重新打开官方页面。";
          failNative(message);
        }
      } finally {
        mounting = false;
      }
    };
    const update = () => void mount();
    const observer = new ResizeObserver(update);
    observer.observe(element);
    let hadBuiltInModal = Boolean(
      document.querySelector("[data-builtin-browser-modal]"),
    );
    const mutations = new MutationObserver(() => {
      const currentModal = Boolean(
        document.querySelector("[data-builtin-browser-modal]"),
      );
      if (currentModal !== hadBuiltInModal) {
        hadBuiltInModal = currentModal;
        void mount(!currentModal);
      }
    });
    mutations.observe(document.body, { childList: true, subtree: true });
    window.addEventListener("resize", update);
    document.addEventListener("visibilitychange", update);
    const timer = uiClock.setInterval(update, 1500);
    update();
    return () => {
      active = false;
      observer.disconnect();
      mutations.disconnect();
      uiClock.clearInterval(timer);
      window.removeEventListener("resize", update);
      document.removeEventListener("visibilitychange", update);
      void mount(false);
    };
  }, [
    started,
    presentation,
    mountedSite,
    profile,
    login,
    fitContent,
    failNative,
  ]);
  useEffect(() => {
    if (!started) return;
    let active = true;
    let polling = false;
    const poll = async () => {
      if (polling || document.hidden) return;
      polling = true;
      try {
        const status = await invoke<CampusSessionStatus>(
          "campus_web_status",
          {},
        );
        if (active) {
          if (rejectNativeFailure(status)) return;
          const next = browserProfilePresentation(
            status,
            profile,
            null,
            true,
            mountedSite,
          );
          if (next != null) setPresentation(next);
          const currentContext = campusBrowserContextState(
            status,
            profile,
            mountedSite,
          );
          const currentPhase = campusBrowserPhase(status, profile, mountedSite);
          setWindowClosed(
            next === "detached" &&
              (currentPhase === "closed" ||
                currentContext?.visibility === "hidden" ||
                currentContext?.placement === "hidden"),
          );
          if (next === "unavailable") {
            const message =
              "当前系统无法打开应用内校园网页，请返回配置后重试。";
            failNative(message);
            return;
          }
          if (next === "embedded" && !login) setNotice("");
          else if (next === "detached")
            setNotice("请在独立窗口完成官方操作，返回后检查连接状态。");
          else if (next === "external")
            setNotice("请在系统浏览器完成官方操作，返回后检查连接状态。");
          if (next != null) sessionStatus.current?.(status);
        }
      } catch (reason) {
        if (active) {
          const message =
            reason instanceof Error
              ? reason.message
              : "连接状态暂未更新，请稍后检查。";
          failNative(message);
        }
      } finally {
        polling = false;
      }
    };
    const timer = uiClock.setInterval(() => void poll(), 1500);
    const onVisibility = () => {
      if (!document.hidden) void poll();
    };
    document.addEventListener("visibilitychange", onVisibility);
    void poll();
    return () => {
      active = false;
      uiClock.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [
    started,
    preserveSession,
    retry,
    openAttempt,
    login,
    rejectNativeFailure,
    failNative,
  ]);
  useEffect(() => {
    if (!started || !login || preserveSession) return;
    let active = true;
    let polling = false;
    let attempted: number | undefined | null = null;
    const poll = async () => {
      if (polling || document.hidden) return;
      polling = true;
      try {
        if (oauth) {
          const next = await invoke<{
            authorized: boolean;
            state: string;
            authorization_error?: string;
          }>("jaccount_status");
          if (next.authorization_error)
            throw new Error(next.authorization_error);
          if (
            !active ||
            !next.authorized ||
            next.state === "authorizing" ||
            attempted !== null
          )
            return;
          attempted = 0;
          setConnecting(true);
          setNotice("授权完成，正在同步官方内容…");
          const result = await invoke<{ status?: { authorized: boolean } }>(
            "jaccount_sync",
          );
          if (!active || nativeFailed.current) return;
          if (!result.status?.authorized)
            throw new Error("同步尚未完成，请稍后检查。");
          authorized.current?.();
          return;
        }
        const browser = await invoke<CampusSessionStatus>(
          "campus_web_status",
          {},
        );
        if (!active || rejectNativeFailure(browser) || nativeFailed.current)
          return;
        const phase = campusBrowserPhase(browser, profile, mountedSite);
        if (phase === "opening" || phase === "clearing") return;
        const next = await invoke<CampusStatus>("campus_sso_status");
        if (
          !active ||
          nativeFailed.current ||
          !next.connected ||
          attempted === next.login_revision
        )
          return;
        attempted = next.login_revision;
        if (!connectServices) {
          setNotice("已检测到校园会话，正在确认有效身份…");
          complete.current?.(next);
          return;
        }
        setConnecting(true);
        setNotice("正在连接邮箱与云盘…");
        const result = await invoke<{ status: CampusStatus }>(
          "campus_sso_connect",
        );
        if (!active || nativeFailed.current) return;
        if (!result.status.mail_connected || !result.status.cloud_connected)
          throw new Error("校园连接尚未完成。");
        complete.current?.(result.status);
      } catch (error) {
        if (active)
          setNotice(
            error instanceof Error ? error.message : "校园连接尚未完成。",
          );
      } finally {
        polling = false;
        if (active) setConnecting(false);
      }
    };
    const timer = uiClock.setInterval(() => void poll(), 1500);
    const onVisibility = () => {
      if (!document.hidden) void poll();
    };
    document.addEventListener("visibilitychange", onVisibility);
    void poll();
    return () => {
      active = false;
      uiClock.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [
    started,
    login,
    oauth,
    retry,
    preserveSession,
    connectServices,
    profile,
    mountedSite,
    rejectNativeFailure,
  ]);
  const guideHasConnectionCheck =
    hasGuide && !login && started && presentation === "embedded";
  useEffect(() => {
    const changed = (event: Event) => {
      const detail = (
        event as CustomEvent<{
          profile: string;
          site?: string;
          detached: boolean;
        }>
      ).detail;
      if (
        detail?.profile !== profile ||
        (detail.site && detail.site !== mountedSite)
      )
        return;
      presentationRef.current = detail.detached ? "detached" : "embedded";
      setPresentation(presentationRef.current);
    };
    window.addEventListener(campusPresentationEvent, changed);
    return () => window.removeEventListener(campusPresentationEvent, changed);
  }, [profile, mountedSite]);
  const present = async (mode: CampusBrowserMode) => {
    if (presenting || opening) return;
    setPresenting(true);
    try {
      const next = await presentCampusBrowser(mountedSite, profile, mode);
      presentationRef.current = next.presentation;
      setPresentation(next.presentation);
      setWindowClosed(false);
      setNotice(
        next.presentation === "detached" ? "请在独立窗口完成操作。" : "",
      );
    } catch (reason) {
      setNotice(
        reason instanceof Error ? reason.message : "网页窗口切换失败，请重试。",
      );
    } finally {
      setPresenting(false);
    }
  };
  const content = (
    <section
      ref={screen}
      className={
        inline ? "campus-browser-screen is-inline" : "campus-browser-screen"
      }
      role={inline ? "region" : "dialog"}
      aria-modal={inline ? undefined : true}
      data-modal-layer={inline ? undefined : true}
      tabIndex={inline ? undefined : -1}
      aria-label={title}
      onKeyDown={
        inline
          ? (event) => {
              if (
                event.key !== "Escape" ||
                event.defaultPrevented ||
                event.nativeEvent.isComposing ||
                event.nativeEvent.keyCode === 229
              )
                return;
              event.preventDefault();
              event.stopPropagation();
              onClose();
            }
          : undefined
      }
    >
      <header>
        <strong>{title}</strong>
        <span role="status">{notice}</span>
        {started && presentation === "embedded" && (
          <Button
            variant="outline"
            disabled={presenting || opening || connecting}
            onClick={() => void present("window")}
          >
            独立窗口打开
          </Button>
        )}
        {started && presentation === "detached" && (
          <>
            <Button
              variant="outline"
              disabled={presenting || opening || connecting}
              onClick={() => void present("window")}
            >
              {windowClosed ? "重新打开窗口" : "显示独立窗口"}
            </Button>
            <Button
              variant="outline"
              disabled={presenting || opening || connecting}
              onClick={() => void present("embedded")}
            >
              回到侧栏
            </Button>
          </>
        )}
        {login && started && presentation !== "unavailable" && (
          <Button
            variant="outline"
            disabled={connecting || opening}
            onClick={() => setRetry((value) => value + 1)}
          >
            检查登录状态
          </Button>
        )}
        {presentation !== "detached" &&
          (!started || presentation !== "embedded" || !login) && (
            <Button
              variant="outline"
              disabled={connecting || opening}
              onClick={() => setOpenAttempt((value) => value + 1)}
            >
              {opening
                ? "正在打开…"
                : login
                  ? "重新打开登录页"
                  : "重新打开官方网页"}
            </Button>
          )}
        {!login &&
          started &&
          presentation !== "unavailable" &&
          !guideHasConnectionCheck && (
            <Button
              variant="outline"
              disabled={opening}
              onClick={() => setRetry((value) => value + 1)}
            >
              检查连接状态
            </Button>
          )}
        <Button
          ref={close}
          data-campus-browser-back
          variant="outline"
          onClick={onClose}
        >
          {backLabel}
        </Button>
      </header>
      <div
        className={
          headerContent != null
            ? "campus-browser-workspace has-guide"
            : "campus-browser-workspace"
        }
      >
        {headerContent != null && (
          <aside
            className="campus-browser-header-content"
            aria-label="当前操作指引"
          >
            <details
              className="campus-browser-guide-disclosure"
              open={guideOpen}
            >
              <summary
                onClick={(event) => {
                  event.preventDefault();
                  toggleGuide();
                }}
                onKeyDown={(event) => {
                  if (event.key !== "Enter" && event.key !== " ") return;
                  event.preventDefault();
                  toggleGuide();
                }}
              >
                操作指引
              </summary>
              <div className="campus-browser-guide-content">
                {headerContent}
                {guideHasConnectionCheck && (
                  <Button
                    variant="outline"
                    disabled={opening}
                    onClick={() => setRetry((value) => value + 1)}
                  >
                    检查连接状态
                  </Button>
                )}
              </div>
            </details>
          </aside>
        )}
        {started && presentation === "embedded" ? (
          <div
            ref={viewport}
            className="campus-login-viewport"
            data-campus-site={mountedSite}
            data-campus-profile={profile}
            aria-label="官方校园网页"
          />
        ) : (
          <div
            className="campus-browser-presentation"
            aria-label="校园网页状态"
          >
            <strong>
              {presentation === "external"
                ? "官方页面已在系统浏览器打开"
                : presentation === "detached"
                  ? windowClosed
                    ? "独立窗口已关闭"
                    : "官方页面已在独立窗口打开"
                  : presentation === "unavailable"
                    ? "官方网页暂未打开"
                    : "正在确认官方网页"}
            </strong>
            <p>
              {presentation === "external" || presentation === "detached"
                ? "完成官方页面操作后，可检查连接状态或返回配置；窗口关闭后可重新打开。"
                : "可重新打开官方网页，或返回配置继续填写。"}
            </p>
          </div>
        )}
      </div>
      {footer != null && (
        <footer className="campus-browser-footer">{footer}</footer>
      )}
    </section>
  );
  return inline ? content : createPortal(content, document.body);
}
