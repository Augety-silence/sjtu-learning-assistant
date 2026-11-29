import { ContentReveal } from "@/components/ContentReveal";
import { requestExternalNavigation } from "@/components/ExternalNavigationGuard";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/Button";
import {
  getMessageResource,
  openMailAttachment,
  revealMailAttachment,
} from "@/lib/api";
import { formatSize } from "@/lib/format";
import { useMailResourcePolicy } from "@/lib/mailResourcePolicy";
import { isHttpsUrl, sanitizeMessageHtml } from "@/lib/messageHtml";
import { motionDuration, motionEase } from "@/lib/motion";
import { markPreviewText, selectPreviewHit } from "@/lib/previewDomSearch";
import type {
  MailMessageAttachment,
  MessageDetail,
  MessageKind,
} from "@/lib/types";
import { useModalFocus } from "@/lib/useModalFocus";
import "@/v2/content-search.css";
import { ChevronDown, ChevronUp } from "lucide-react";
import {
  AnimatePresence,
  motion,
  useIsPresent,
  useReducedMotion,
} from "motion/react";
import {
  type KeyboardEvent,
  type MouseEvent,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";

export { sanitizeMessageHtml } from "@/lib/messageHtml";

function isMailAttachment(
  attachment: MessageDetail["attachments"][number],
): attachment is MailMessageAttachment {
  return "id" in attachment;
}

function fileManagerName() {
  const modernNavigator = navigator as Navigator & {
    userAgentData?: { platform?: string };
  };
  const platform =
    modernNavigator.userAgentData?.platform ||
    modernNavigator.platform ||
    modernNavigator.userAgent;
  return /Win/i.test(platform) ? "资源管理器" : "Finder";
}

function messageError(reason: unknown, fallback: string) {
  return reason instanceof Error ? reason.message : fallback;
}

interface MessageDetailContentProps {
  detail: MessageDetail;
  kind: MessageKind;
  sourceId: string;
  searchQuery?: string;
}

type PreviewImage = {
  alt: string;
  messageKey: string;
  src: string;
};

function MessageImagePreview({
  alt,
  onClose,
  src,
}: {
  alt: string;
  onClose: () => void;
  src: string;
}) {
  const dialogRef = useRef<HTMLElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const isPresent = useIsPresent();
  const reduceMotion = useReducedMotion();
  const [readySrc, setReadySrc] = useState<string | null>(null);
  const currentSrc = useRef(src);
  currentSrc.current = src;
  useModalFocus(dialogRef, onClose, {
    initialFocusRef: closeButtonRef,
    active: isPresent,
  });

  return createPortal(
    <div
      className="message-dialog-layer message-image-preview-layer"
      data-modal-layer
      data-motion-layer="modal"
      aria-hidden={isPresent ? undefined : true}
    >
      <motion.button
        type="button"
        className="message-dialog-backdrop"
        initial={reduceMotion ? false : { opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{
          type: "tween",
          duration: reduceMotion
            ? 0
            : isPresent
              ? motionDuration.control
              : motionDuration.fast,
        }}
        aria-label="关闭图片预览"
        disabled={!isPresent}
        onClick={onClose}
      />
      <motion.section
        ref={dialogRef}
        className="message-image-preview-dialog"
        role="dialog"
        aria-modal="true"
        aria-label="正文图片预览"
        aria-hidden={isPresent ? undefined : true}
        data-motion-surface="modal"
        tabIndex={-1}
        initial={reduceMotion ? false : { opacity: 0.55 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{
          type: "tween",
          duration: reduceMotion
            ? 0
            : isPresent
              ? motionDuration.overlayEnter
              : motionDuration.fast,
          ease: motionEase.out,
        }}
      >
        <header className="message-image-preview-header">
          <span>{alt || "正文图片"}</span>
          <Button
            ref={closeButtonRef}
            type="button"
            variant="ghost"
            size="sm"
            onClick={onClose}
          >
            关闭
          </Button>
        </header>
        <ContentReveal
          className="message-image-preview-stage"
          variant="detail"
          ready={readySrc === src}
          aria-busy={readySrc !== src}
        >
          {readySrc !== src && <span role="status">正在准备图片…</span>}
          <img
            src={src}
            alt={alt || "正文图片"}
            onLoad={async (event) => {
              const image = event.currentTarget;
              if (image.decode) {
                try {
                  await image.decode();
                } catch {
                  /* The loaded image remains usable. */
                }
              }
              if (currentSrc.current === src) setReadySrc(src);
            }}
            onError={() => setReadySrc(src)}
          />
        </ContentReveal>
      </motion.section>
    </div>,
    document.body,
  );
}

export function MessageDetailContent({
  detail,
  kind,
  sourceId,
  searchQuery = "",
}: MessageDetailContentProps) {
  const bodyRef = useRef<HTMLDivElement>(null);
  const [busyAttachment, setBusyAttachment] = useState<string | null>(null);
  // Busy attachment buttons are disabled; Chromium/WebView2 then drops focus to
  // <body> inside the modal. Return it to the clicked button once re-enabled.
  const attachmentFocusRef = useRef<HTMLElement | null>(null);
  const [previewImage, setPreviewImage] = useState<PreviewImage | null>(null);
  const { showToast } = useToast();
  const messageKey = `${kind}:${sourceId}`;
  const imagesPaused = useMailResourcePolicy();
  const [searchIndex, setSearchIndex] = useState(0);
  const safeHtml = useMemo(
    () =>
      detail.body_html?.trim()
        ? sanitizeMessageHtml(detail.body_html, kind === "email")
        : "",
    [detail.body_html, kind],
  );

  const searchedBody = useMemo(() => {
    const root = document.createElement("div");
    if (safeHtml) root.innerHTML = safeHtml;
    else root.textContent = detail.body || "（无正文）";
    const count = markPreviewText(root, searchQuery);
    return { html: root.innerHTML, count };
  }, [safeHtml, detail.body, searchQuery]);
  useEffect(() => setSearchIndex(0), [messageKey, searchQuery]);
  const currentIndex = Math.min(
    searchIndex,
    Math.max(0, searchedBody.count - 1),
  );
  useLayoutEffect(() => {
    const container = bodyRef.current;
    if (!container || !searchedBody.count || detail.pending_body_sync) return;
    selectPreviewHit(container, String(currentIndex), false);
    const frame = requestAnimationFrame(() => {
      const hit = container.querySelector<HTMLElement>(
        'mark[data-search-current="true"]',
      );
      const scroll = container.closest<HTMLElement>(
        ".message-reader-scroll, .message-dialog-body",
      );
      if (hit && scroll) {
        const bounds = scroll.getBoundingClientRect();
        const rect = hit.getBoundingClientRect();
        scroll.scrollTop +=
          rect.top - bounds.top - Math.max(40, bounds.height / 3);
      } else hit?.scrollIntoView?.({ block: "center", inline: "nearest" });
    });
    return () => cancelAnimationFrame(frame);
  }, [searchedBody, currentIndex, detail.pending_body_sync]);

  useEffect(() => {
    const container = bodyRef.current;
    if (!container || detail.pending_body_sync || !safeHtml) return;

    let cancelled = false;
    const inlineData = new Map(
      detail.attachments
        .filter(isMailAttachment)
        .filter((attachment) => Boolean(attachment.inline_data_url))
        .map((attachment) => [
          attachment.id,
          attachment.inline_data_url as string,
        ]),
    );
    const resourceIds = new Set([
      ...detail.resources.map((resource) => resource.id),
      ...detail.attachments
        .filter(isMailAttachment)
        .map((attachment) => attachment.id),
    ]);
    const requests = new Map<string, Promise<string>>();
    const cleanups: Array<() => void> = [];

    for (const image of Array.from(
      container.querySelectorAll<HTMLImageElement>("img[data-resource-id]"),
    )) {
      const resourceId = image.dataset.resourceId;
      if (!resourceId) continue;
      const originalAlt = image.dataset.originalAlt ?? image.alt;
      image.dataset.originalAlt = originalAlt;
      image.alt = originalAlt;
      image.removeAttribute("src");
      image.classList.remove(
        "message-resource-previewable",
        "message-resource-failed",
      );
      image.removeAttribute("tabindex");
      image.removeAttribute("role");
      image.removeAttribute("aria-label");
      let retryButton: HTMLButtonElement | null = null;
      let failureNote: HTMLSpanElement | null = null;

      const clearFailure = () => {
        image.classList.remove("message-resource-failed");
        image.alt = originalAlt;
        if (retryButton && document.activeElement === retryButton) {
          container.focus();
        }
        retryButton?.remove();
        retryButton = null;
        failureNote?.remove();
        failureNote = null;
      };
      const markPreviewable = () => {
        image.classList.add("message-resource-previewable");
        image.tabIndex = 0;
        image.setAttribute("role", "button");
        image.setAttribute(
          "aria-label",
          originalAlt ? `放大查看：${originalAlt}` : "放大查看正文图片",
        );
      };
      const markFailed = (reason: "missing" | "load" | "decode" = "load") => {
        image.removeAttribute("src");
        image.classList.remove("message-resource-previewable");
        image.removeAttribute("tabindex");
        image.removeAttribute("role");
        image.removeAttribute("aria-label");
        image.classList.add("message-resource-failed");
        image.alt = originalAlt || "图片加载失败";
        if (!failureNote) {
          failureNote = document.createElement("span");
          failureNote.className = "message-resource-failure-note";
          failureNote.setAttribute("role", "status");
          image.insertAdjacentElement("afterend", failureNote);
        }
        failureNote.textContent =
          reason === "missing"
            ? "图片资源缺失，请同步邮箱后重试。"
            : reason === "decode"
              ? "图片数据无法显示，请导出诊断包反馈。"
              : "图片读取失败，请重试；仍失败请导出诊断包反馈。";
        if (retryButton) return;
        retryButton = document.createElement("button");
        retryButton.type = "button";
        retryButton.className = "message-resource-retry";
        retryButton.textContent = "重试";
        retryButton.title = originalAlt
          ? `重新加载图片：${originalAlt}`
          : "重新加载图片";
        retryButton.setAttribute("aria-label", retryButton.title);
        image.insertAdjacentElement("afterend", retryButton);
      };
      const loadRemoteImage = (force = false) => {
        clearFailure();
        let request = force ? undefined : requests.get(resourceId);
        if (!request) {
          request = getMessageResource(kind, sourceId, resourceId).then(
            (result) => result.data_url,
          );
          requests.set(resourceId, request);
        }
        void request
          .then((dataUrl) => {
            if (!cancelled) {
              clearFailure();
              image.src = dataUrl;
              markPreviewable();
            }
          })
          .catch(() => {
            requests.delete(resourceId);
            if (!cancelled) markFailed();
          });
      };
      const handleImageError = () => markFailed("decode");
      const handleRetry = (event: Event) => {
        if (event.target !== retryButton) return;
        event.preventDefault();
        event.stopPropagation();
        loadRemoteImage(true);
      };
      image.addEventListener("error", handleImageError);
      container.addEventListener("click", handleRetry);
      cleanups.push(() => {
        image.removeEventListener("error", handleImageError);
        container.removeEventListener("click", handleRetry);
        retryButton?.remove();
        failureNote?.remove();
      });

      const inlineUrl = inlineData.get(resourceId);
      if (inlineUrl) {
        image.src = inlineUrl;
        markPreviewable();
        continue;
      }
      if (!resourceIds.has(resourceId)) {
        markFailed("missing");
        continue;
      }
      if (imagesPaused) {
        image.alt = originalAlt || "外部图片未加载";
        continue;
      }
      loadRemoteImage();
    }

    return () => {
      cancelled = true;
      for (const cleanup of cleanups) cleanup();
    };
  }, [
    detail.attachments,
    detail.pending_body_sync,
    detail.resources,
    kind,
    safeHtml,
    sourceId,
    imagesPaused,
    searchedBody,
  ]);

  const handleBodyClick = (event: MouseEvent<HTMLDivElement>) => {
    const target = event.target;
    if (!(target instanceof Element)) return;
    const image = target.closest<HTMLImageElement>(
      "img.message-resource-previewable",
    );
    if (image && event.currentTarget.contains(image) && image.src) {
      event.preventDefault();
      event.stopPropagation();
      setPreviewImage({ alt: image.alt, messageKey, src: image.src });
      return;
    }
    const anchor = target.closest("a");
    if (!anchor || !event.currentTarget.contains(anchor)) return;
    event.preventDefault();
    event.stopPropagation();
    const href = anchor.getAttribute("href");
    if (href && isHttpsUrl(href)) {
      requestExternalNavigation(href);
    } else if (anchor.hasAttribute("data-link-blocked")) {
      showToast({
        kind: "info",
        message: "出于安全考虑，仅支持在浏览器打开 HTTPS 链接，此链接已拦截。",
      });
    }
  };

  const handleBodyKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    const target = event.target;
    if (!(target instanceof HTMLImageElement)) return;
    if (
      !target.classList.contains("message-resource-previewable") ||
      !target.src
    ) {
      return;
    }
    event.preventDefault();
    event.stopPropagation();
    setPreviewImage({ alt: target.alt, messageKey, src: target.src });
  };

  useEffect(() => {
    if (busyAttachment !== null) return;
    const trigger = attachmentFocusRef.current;
    attachmentFocusRef.current = null;
    const active = document.activeElement;
    if (trigger?.isConnected && (!active || active === document.body)) {
      trigger.focus();
    }
  }, [busyAttachment]);

  const runMailAction = async (
    attachment: MailMessageAttachment,
    action: "open" | "reveal",
    trigger?: HTMLElement,
  ) => {
    const key = `${attachment.id}:${action}`;
    attachmentFocusRef.current = trigger ?? null;
    setBusyAttachment(key);
    try {
      if (action === "open") {
        await openMailAttachment(sourceId, attachment.id);
      } else {
        await revealMailAttachment(sourceId, attachment.id);
      }
      showToast({
        kind: "success",
        message:
          action === "open"
            ? `已打开附件“${attachment.name}”。`
            : `已在 ${fileManagerName()} 中显示附件“${attachment.name}”。`,
      });
    } catch (reason) {
      showToast({
        kind: "error",
        message: messageError(reason, "附件操作失败"),
      });
    } finally {
      setBusyAttachment(null);
    }
  };

  return (
    <div className="message-content-stack">
      {kind === "email" && safeHtml.includes('data-blocked-image="true"') && (
        <p role="status">
          旧邮件图片地址可能已被旧版本清洗，请同步邮箱后重新打开；不安全来源不会加载。
        </p>
      )}
      {searchQuery.trim() && !detail.pending_body_sync && (
        <div
          className="mail-body-search"
          role="search"
          aria-label="正文搜索结果"
        >
          <span role="status">
            {searchedBody.count
              ? `正文 ${currentIndex + 1} / ${searchedBody.count}`
              : "正文无匹配"}
          </span>
          <button
            type="button"
            aria-label="上一个正文匹配"
            disabled={!searchedBody.count}
            onClick={() =>
              setSearchIndex(
                (currentIndex + searchedBody.count - 1) % searchedBody.count,
              )
            }
          >
            <ChevronUp size={16} />
          </button>
          <button
            type="button"
            aria-label="下一个正文匹配"
            disabled={!searchedBody.count}
            onClick={() =>
              setSearchIndex((currentIndex + 1) % searchedBody.count)
            }
          >
            <ChevronDown size={16} />
          </button>
        </div>
      )}
      {detail.pending_body_sync ? (
        <div className="message-detail-pending" role="status">
          正文尚未同步，请点击同步后再试
        </div>
      ) : safeHtml ? (
        <div
          ref={bodyRef}
          className="message-detail-body message-detail-html"
          role="document"
          tabIndex={0}
          onClick={handleBodyClick}
          onKeyDown={handleBodyKeyDown}
          dangerouslySetInnerHTML={{ __html: searchedBody.html }}
        />
      ) : (
        <div
          ref={bodyRef}
          className="message-detail-body"
          role="document"
          tabIndex={0}
          dangerouslySetInnerHTML={{ __html: searchedBody.html }}
        />
      )}

      {detail.attachments.length > 0 && (
        <section className="message-attachments" aria-label="附件">
          <h4>附件</h4>
          <ul>
            {detail.attachments.map((attachment, index) => {
              const mail = isMailAttachment(attachment);
              const key = mail ? attachment.id : `${attachment.url}:${index}`;
              return (
                <li key={key} className="message-attachment">
                  <div>
                    <strong>{attachment.name}</strong>
                    <span>
                      {attachment.type || "类型未知"} ·{" "}
                      {formatSize(attachment.size)}
                    </span>
                  </div>
                  <div className="message-attachment-actions">
                    {mail ? (
                      attachment.available ? (
                        <>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={busyAttachment !== null}
                            onClick={(event) =>
                              void runMailAction(
                                attachment,
                                "open",
                                event.currentTarget,
                              )
                            }
                          >
                            {busyAttachment === `${attachment.id}:open`
                              ? "处理中…"
                              : "打开"}
                          </Button>
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            disabled={busyAttachment !== null}
                            onClick={(event) =>
                              void runMailAction(
                                attachment,
                                "reveal",
                                event.currentTarget,
                              )
                            }
                          >
                            {busyAttachment === `${attachment.id}:reveal`
                              ? "处理中…"
                              : `在 ${fileManagerName()} 显示`}
                          </Button>
                        </>
                      ) : (
                        <span>附件过大或未缓存</span>
                      )
                    ) : isHttpsUrl(attachment.url) ? (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() =>
                          requestExternalNavigation(attachment.url)
                        }
                      >
                        在浏览器打开
                      </Button>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      )}
      <AnimatePresence initial={false}>
        {previewImage?.messageKey === messageKey && (
          <MessageImagePreview
            alt={previewImage.alt}
            src={previewImage.src}
            onClose={() => setPreviewImage(null)}
          />
        )}
      </AnimatePresence>
    </div>
  );
}
