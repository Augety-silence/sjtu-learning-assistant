import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Button } from "@/components/ui/Button";
import { invoke } from "@/lib/api";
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

export function CampusBrowserScreen({
  site = "mail",
  url,
  profile = "default",
  login = false,
  oauth = false,
  title = "校内网页",
  onClose,
  onComplete,
  onAuthorized,
  onExternalCallback,
}: {
  site?: string;
  url?: string;
  profile?: string;
  login?: boolean;
  oauth?: boolean;
  title?: string;
  onClose: () => void;
  onComplete?: (status: CampusStatus) => void;
  onAuthorized?: () => void;
  onExternalCallback?: () => void;
}) {
  const screen = useRef<HTMLElement>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const close = useRef<HTMLButtonElement>(null);
  const revision = useRef(0);
  const [started, setStarted] = useState(false);
  const [embedded, setEmbedded] = useState(true);
  const [opening, setOpening] = useState(true);
  const [openAttempt, setOpenAttempt] = useState(0);
  const [connecting, setConnecting] = useState(false);
  const [notice, setNotice] = useState("正在打开官方网页…");
  const [retry, setRetry] = useState(0);
  const complete = useRef(onComplete);
  complete.current = onComplete;
  const authorized = useRef(onAuthorized);
  authorized.current = onAuthorized;
  const externalCallback = useRef(onExternalCallback);
  externalCallback.current = onExternalCallback;
  useModalFocus(screen, onClose, { initialFocusRef: close });
  useEffect(() => {
    let active = true;
    setOpening(true);
    void invoke(
      oauth
        ? "jaccount_authorize"
        : login
          ? "campus_sso_login"
          : "campus_web_open",
      login ? {} : { site, profile, ...(url ? { url } : {}) },
    )
      .then((result) => {
        if (!active) return;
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
              ? "请在官方页面登录。完成后自动连接邮箱与云盘。"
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
  }, [site, profile, url, login, oauth, openAttempt]);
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
          site,
          profile,
          detached: false,
          lease_ms: 4000,
          revision: revision.current,
          fit_content: login,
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
  }, [started, embedded, site, profile, login]);
  useEffect(() => {
    if (!started || !login) return;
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
  }, [started, login, oauth, retry]);
  return createPortal(
    <section
      ref={screen}
      className="campus-browser-screen"
      role="dialog"
      aria-modal="true"
      aria-label={title}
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
        <Button ref={close} variant="outline" onClick={onClose}>
          返回
        </Button>
      </header>
      <div
        ref={viewport}
        className="campus-login-viewport"
        aria-label="官方校园网页"
      />
    </section>,
    document.body,
  );
}
