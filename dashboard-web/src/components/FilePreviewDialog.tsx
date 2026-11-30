import { motion, useIsPresent, useReducedMotion } from "motion/react";
import { useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ContentReveal } from "@/components/ContentReveal";
import { NativePreviewBody } from "@/components/NativePreviewBody";
import { SearchToolbarHost } from "@/components/SearchToolbarHost";
import { Button } from "@/components/ui/Button";
import { motionDuration, motionEase } from "@/lib/motion";
import {
  nativePreviewIdentity,
  resolveNativePreview,
} from "@/lib/nativePreview";
import type { MaterialPreview } from "@/lib/types";
import { useLocalPreviewSource } from "@/lib/useLocalPreviewSource";
import { useModalFocus } from "@/lib/useModalFocus";

/** 复用同一预览器与 PDF Blob 生命周期，供 2.0 悬浮文件窗口使用。 */
export function FilePreviewContent({ preview }: { preview: MaterialPreview }) {
  const resolved = resolveNativePreview(preview);
  const pdfSource = useLocalPreviewSource(
    preview.kind === "pdf" ? preview.data_url : null,
    "application/pdf",
  );
  return (
    <div
      className="v2-file-preview-content"
      data-format={preview.kind}
      data-preview-renderer={resolved.renderer}
    >
      {preview.kind === "pdf" && !pdfSource ? (
        <p role="status">正在准备 PDF 预览…</p>
      ) : (
        <NativePreviewBody preview={resolved} pdfSource={pdfSource} />
      )}
    </div>
  );
}

export function FilePreviewDialog({
  preview,
  onClose,
}: {
  preview: MaterialPreview;
  onClose: () => void;
}) {
  const [searchHost, setSearchHost] = useState<HTMLDivElement | null>(null);
  const dialogRef = useRef<HTMLElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const isPresent = useIsPresent();
  const reduceMotion = useReducedMotion();
  const resolved = resolveNativePreview(preview);
  const pdfSource = useLocalPreviewSource(
    preview.kind === "pdf" ? preview.data_url : null,
    "application/pdf",
  );
  const mediaKey = nativePreviewIdentity(resolved);
  const [readyMediaKey, setReadyMediaKey] = useState<string | null>(null);
  const latestMediaKey = useRef(mediaKey);
  latestMediaKey.current = mediaKey;
  const mediaReady = preview.kind === "text" || readyMediaKey === mediaKey;
  useModalFocus(dialogRef, onClose, {
    initialFocusRef: closeButtonRef,
    active: isPresent,
  });

  return createPortal(
    <div
      className="message-dialog-layer material-preview-layer"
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
        aria-label="点击遮罩关闭文件预览"
        disabled={!isPresent}
        onClick={onClose}
      />
      <SearchToolbarHost.Provider value={searchHost}>
        <motion.section
          ref={dialogRef}
          className="material-preview-dialog"
          role="dialog"
          aria-modal="true"
          aria-labelledby="material-preview-title"
          aria-hidden={isPresent ? undefined : true}
          data-motion-surface="modal"
          data-preview-renderer={resolved.renderer}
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
          <header className="material-preview-header">
            {/* min-w-0 lets the nowrap title ellipsize instead of pushing the close button out of the clipped dialog. */}
            <div className="material-preview-heading min-w-0">
              <h3 id="material-preview-title" title={preview.name}>
                {preview.name}
              </h3>
              <span>{resolved.label}</span>
            </div>
            <div ref={setSearchHost} className="search-toolbar-slot" />
            <Button
              ref={closeButtonRef}
              type="button"
              variant="ghost"
              size="sm"
              aria-label="关闭文件预览"
              onClick={onClose}
            >
              关闭
            </Button>
          </header>
          <ContentReveal
            className="material-preview-content"
            style={{ position: "relative" }}
            variant="detail"
            ready={mediaReady}
            aria-busy={!mediaReady}
            onLoadCapture={async (event) => {
              const target = event.target;
              const requestedMediaKey = mediaKey;
              if (target instanceof HTMLImageElement && target.decode) {
                try {
                  await target.decode();
                } catch {
                  // The load event still allows a useful preview if decode is unavailable.
                }
              } else if (
                !(target instanceof HTMLIFrameElement) &&
                !(target instanceof HTMLImageElement)
              ) {
                return;
              }
              // iframe load is a reveal trigger, not proof that PDF pixels have painted.
              if (latestMediaKey.current === requestedMediaKey)
                setReadyMediaKey(requestedMediaKey);
            }}
            onErrorCapture={() => setReadyMediaKey(mediaKey)}
          >
            {!mediaReady && (
              <span
                role="status"
                style={{ position: "absolute", top: 12, left: 12 }}
              >
                正在准备预览内容…
              </span>
            )}
            <NativePreviewBody
              preview={resolved}
              pdfSource={pdfSource}
              onReady={() => {
                if (latestMediaKey.current === mediaKey)
                  setReadyMediaKey(mediaKey);
              }}
            />
          </ContentReveal>
        </motion.section>
      </SearchToolbarHost.Provider>
    </div>,
    document.body,
  );
}
