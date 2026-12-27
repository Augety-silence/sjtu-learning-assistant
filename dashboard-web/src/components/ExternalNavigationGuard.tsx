import { Button } from "@/components/ui/Button";
import { openExternal } from "@/lib/api";
import {
  isBuiltInBrowserRegistered,
  runWithSystemBrowser,
} from "@/lib/inAppBrowser";
import { isHttpsUrl } from "@/lib/messageHtml";
import { useModalFocus } from "@/lib/useModalFocus";
import "@/v2/navigation-guard.css";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

const EVENT = "sjtu-request-external-navigation";
export function requestExternalNavigation(url: string) {
  if (!isHttpsUrl(url)) return;
  if (isBuiltInBrowserRegistered()) {
    void openExternal(url).catch(() => {
      window.dispatchEvent(new CustomEvent(EVENT, { detail: url }));
    });
    return;
  }
  window.dispatchEvent(new CustomEvent(EVENT, { detail: url }));
}
function NavigationConfirmation({
  url,
  onClose,
}: {
  url: string;
  onClose: () => void;
}) {
  const root = useRef<HTMLElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const builtInAvailable = isBuiltInBrowserRegistered();
  useModalFocus(root, onClose, { initialFocusRef: cancel });
  return createPortal(
    <div className="external-navigation-layer" data-modal-layer>
      <div
        className="external-navigation-backdrop"
        onClick={busy ? undefined : onClose}
      />
      <section
        ref={root}
        className="external-navigation-dialog"
        role="dialog"
        aria-modal="true"
        aria-label="访问外部内容"
        tabIndex={-1}
      >
        <h2>访问外部内容</h2>
        <p>
          {builtInAvailable ? "即将在内置浏览器中打开" : "即将在浏览器中打开"}
        </p>
        <strong>{new URL(url).hostname}</strong>
        <code className="external-navigation-url">{url}</code>
        {error && <p role="alert">{error}</p>}
        <div className="external-navigation-actions">
          <Button
            ref={cancel}
            variant="ghost"
            disabled={busy}
            onClick={onClose}
          >
            取消
          </Button>
          {builtInAvailable && (
            <Button
              variant="outline"
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  await runWithSystemBrowser(() => openExternal(url));
                  onClose();
                } catch (reason) {
                  setError(
                    reason instanceof Error ? reason.message : "链接打开失败",
                  );
                } finally {
                  setBusy(false);
                }
              }}
            >
              系统浏览器
            </Button>
          )}
          <Button
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await openExternal(url);
                onClose();
              } catch (reason) {
                setError(
                  reason instanceof Error ? reason.message : "链接打开失败",
                );
              } finally {
                setBusy(false);
              }
            }}
          >
            {busy ? "正在打开…" : "确认访问"}
          </Button>
        </div>
      </section>
    </div>,
    document.body,
  );
}

/** Covers rendered Markdown and sanitized HTML, including links created later. */
export function ExternalNavigationGuard() {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    const request = (event: Event) => {
      const value = (event as CustomEvent<string>).detail;
      if (isHttpsUrl(value)) setUrl(value);
    };
    const click = (event: MouseEvent) => {
      const anchor =
        event.target instanceof Element
          ? event.target.closest("a[href]")
          : null;
      const href = anchor?.getAttribute("href");
      if (!href || !/^https?:/i.test(href)) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      if (isHttpsUrl(href)) requestExternalNavigation(href);
    };
    const annotate = () => {
      document
        .querySelectorAll<HTMLAnchorElement>("a[href]")
        .forEach((anchor) => {
          const href = anchor.getAttribute("href") ?? "";
          if (/^https?:/i.test(href) && anchor.title !== href)
            anchor.title = href;
        });
    };
    annotate();
    const observer = new MutationObserver(annotate);
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["href"],
    });
    window.addEventListener(EVENT, request);
    document.addEventListener("click", click, true);
    document.addEventListener("auxclick", click, true);
    return () => {
      observer.disconnect();
      window.removeEventListener(EVENT, request);
      document.removeEventListener("click", click, true);
      document.removeEventListener("auxclick", click, true);
    };
  }, []);
  return url ? (
    <NavigationConfirmation key={url} url={url} onClose={() => setUrl(null)} />
  ) : null;
}
