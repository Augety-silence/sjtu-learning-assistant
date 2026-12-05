import { X } from "lucide-react";
import { type ReactNode, type RefObject, useId, useRef } from "react";
import { createPortal } from "react-dom";
import { useModalFocus } from "../hooks/useModalFocus";
import { Button } from "./Button";

export interface DialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
  footer?: ReactNode;
  initialFocusRef?: RefObject<HTMLElement | null>;
  dismissible?: boolean;
}

export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  initialFocusRef,
  dismissible = true,
}: DialogProps) {
  const id = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  useModalFocus(dialogRef, () => onOpenChange(false), {
    active: open,
    initialFocusRef,
    dismissible,
  });
  if (!open) return null;
  return createPortal(
    <div className="sjtu-ui-dialog-layer" data-modal-layer="true">
      <div
        ref={dialogRef}
        className="sjtu-ui-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${id}-title`}
        aria-describedby={description ? `${id}-description` : undefined}
        tabIndex={-1}
      >
        <header className="sjtu-ui-dialog-header">
          <div>
            <h2 id={`${id}-title`}>{title}</h2>
            {description && (
              <p id={`${id}-description`} className="sjtu-ui-hint">
                {description}
              </p>
            )}
          </div>
          {dismissible && (
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label="关闭弹窗"
              onClick={() => onOpenChange(false)}
            >
              <X aria-hidden="true" />
            </Button>
          )}
        </header>
        <div className="sjtu-ui-dialog-content">{children}</div>
        {footer && <footer className="sjtu-ui-dialog-footer">{footer}</footer>}
      </div>
    </div>,
    document.body,
  );
}
