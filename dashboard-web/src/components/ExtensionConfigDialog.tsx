import { X } from "lucide-react";
import { type ReactNode, useId, useRef } from "react";
import { createPortal } from "react-dom";
import { useModalFocus } from "@/lib/useModalFocus";

/** 扩展配置复用固定外框，异步正文及折叠区域变化时保持标题位置。 */
export function ExtensionConfigDialog({
  title,
  onClose,
  actions,
  children,
  className = "",
  stableFrame = true,
}: {
  title: string;
  onClose: () => void;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  stableFrame?: boolean;
}) {
  const titleId = useId();
  const dialog = useRef<HTMLElement>(null);
  const close = useRef<HTMLButtonElement>(null);
  useModalFocus(dialog, onClose, { initialFocusRef: close });
  return createPortal(
    <div
      className="extension-modal-layer"
      data-modal-layer
      data-stable-frame={stableFrame || undefined}
    >
      <button
        className="extension-modal-backdrop"
        type="button"
        tabIndex={-1}
        aria-label={`关闭${title}`}
        onClick={onClose}
      />
      <section
        ref={dialog}
        className={`extension-modal ${className}`.trim()}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
      >
        <header className="extension-modal-header">
          <h2 id={titleId}>{title}</h2>
          <div>
            {actions}
            <button
              ref={close}
              type="button"
              className="extension-modal-close"
              aria-label="关闭配置窗口"
              onClick={onClose}
            >
              <X size={18} />
            </button>
          </div>
        </header>
        <div className="extension-modal-body">{children}</div>
      </section>
    </div>,
    document.body,
  );
}
