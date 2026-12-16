import { type ReactNode, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Button } from "@/components/ui/Button";
import { type CanvasWebConnection, invoke } from "@/lib/api";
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

export type CampusSessionStatus = {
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
  const [embedded, setEmbedded] = useState(true);
  const [opening, setOpening] = useState(!preserveSession);
  const [openAttempt, setOpenAttempt] = useState(0);
  const [connecting, setConnecting] = useState(false);
  const [notice, setNotice] = useState(
    preserveSession ? "" : "正在打开官方网页…",
  );
  const [retry, setRetry] = useState(0);
  const complete = useRef(onComplete);
  complete.current = onComplete;
  const authorized = useRef(onAuthorized);
  authorized.current = onAuthorized;
  const sessionStatus = useRef(onSessionStatus);
  sessionStatus.current = onSessionStatus;
  const externalCallback = useRef(onExternalCallback);
  externalCallback.current = onExternalCallback;
  useModalFocus(screen, onClose, { initialFocusRef: close, active: !inline });
  useEffect(() => {
    if (preserveSession) {
      setMountedSite(site);
      setStarted(true);
      setOpening(false);
      setEmbedded(true);
      setNotice("");
      return;
    }
    let active = true;
    setOpening(true);
    setStarted(false);
    setEmbedded(true);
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
    void invoke<{
      site?: string;
      presentation?: string;
      automatic_callback?: boolean;
    }>(operation, args)
      .then((result) => {
        if (!active) return;
        setMountedSite(
          typeof result?.site === "string" && result.site ? result.site : site,
        );
        setStarted(true);
        if (
          oauth &&
          (result as { presentation?: string })?.presentation === "external"
        ) {
          setEmbedded(false);
          setNotice("请在系统浏览器完成官方授权，应用会自动检查结果。");
          if (
            (result as { automatic_callback?: boolean }).automatic_callback ===
            false
          ) {
            externalCallback.current?.();
          }
          return;
        }
        setNotice(
          oauth
            ? "请在官方页面授权。完成后自动同步课表、考试与成绩。"
            : login
              ? connectServices
                ? "请在官方页面登录。完成后自动连接邮箱与云盘。"
                : "请在官方页面完成 jAccount 登录，返回后验证校园身份。"
              : "",
        );
      })
      .catch((error) => {
        if (active)
          setNotice(error instanceof Error ? error.message : "网页未打开。");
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
  ]);
  useEffect(() => {
    if (!started || !embedded || !viewport.current) return;
    const element = viewport.current;
    let active = true;
    let mounting = false;
    const mount = async (visible = true) => {
      if (mounting && visible) return;
      mounting = true;
      const box = element.getBoundingClientRect();
      revision.current = Math.max(Date.now(), revision.current + 1);
      try {
        await invoke("campus_web_mount", {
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
          visible: visible && active && !document.hidden,
        });
      } catch {
        if (active && visible)
          setNotice("浏览器暂未连接，请重新打开登录页面。");
      } finally {
        mounting = false;
      }
    };
    const update = () => void mount();
    const observer = new ResizeObserver(update);
    observer.observe(element);
    window.addEventListener("resize", update);
    document.addEventListener("visibilitychange", update);
    const timer = window.setInterval(update, 1500);
    update();
    return () => {
      active = false;
      observer.disconnect();
      window.clearInterval(timer);
      window.removeEventListener("resize", update);
      document.removeEventListener("visibilitychange", update);
      void mount(false);
    };
  }, [started, embedded, mountedSite, profile, login, fitContent]);
  useEffect(() => {
    if (!started || !preserveSession) return;
    let active = true;
    let polling = false;
    const poll = async () => {
      if (polling) return;
      polling = true;
      try {
        const status = await invoke<CampusSessionStatus>(
          "campus_web_status",
          {},
        );
        if (active) {
          setNotice("");
          sessionStatus.current?.(status);
        }
      } catch {
        if (active) setNotice("连接状态暂未更新，请稍后检查。");
      } finally {
        polling = false;
      }
    };
    const timer = window.setInterval(() => void poll(), 1500);
    void poll();
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [started, preserveSession]);
  useEffect(() => {
    if (!started || !login || preserveSession) return;
    let active = true;
    let polling = false;
    let attempted: number | undefined | null = null;
    const poll = async () => {
      if (polling) return;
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
          if (!active) return;
          if (!result.status?.authorized)
            throw new Error("同步尚未完成，请稍后检查。");
          authorized.current?.();
          return;
        }
        const next = await invoke<CampusStatus>("campus_sso_status");
        if (!active || !next.connected || attempted === next.login_revision)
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
        if (!active) return;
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
    const timer = window.setInterval(() => void poll(), 1500);
    void poll();
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [started, login, oauth, retry, preserveSession, connectServices]);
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
        {login && (
          <Button
            variant="outline"
            disabled={connecting || opening}
            onClick={() =>
              started
                ? setRetry((value) => value + 1)
                : setOpenAttempt((value) => value + 1)
            }
          >
            {opening
              ? "正在打开…"
              : started
                ? "检查登录状态"
                : "重新打开登录页"}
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
            {headerContent}
          </aside>
        )}
        <div
          ref={viewport}
          className="campus-login-viewport"
          aria-label="官方校园网页"
        />
      </div>
      {footer != null && (
        <footer className="campus-browser-footer">{footer}</footer>
      )}
    </section>
  );
  return inline ? content : createPortal(content, document.body);
}
