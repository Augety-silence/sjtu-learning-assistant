import { Check, ChevronDown } from "lucide-react";
import { useEffect, useRef } from "react";
import type { AIModel, AIThinkingDepth } from "@/lib/types";
import type { Choice } from "./AIComposerChoice";
import { AIFloatingMenu } from "./AIFloatingMenu";
export function AIModelOptions({
  model,
  depth,
  models,
  depths,
  open,
  onToggle,
  onModelChange,
  onDepthChange,
}: {
  model: AIModel;
  depth: AIThinkingDepth;
  models: Choice<AIModel>[];
  depths: Choice<AIThinkingDepth>[];
  open: boolean;
  onToggle: () => void;
  onModelChange: (v: AIModel) => void;
  onDepthChange: (v: AIThinkingDepth) => void;
}) {
  const anchor = useRef<HTMLButtonElement>(null),
    content = useRef<HTMLDivElement>(null);
  const selected = models.find((m) => m.value === model)?.label || model;
  const close = () => {
    if (open) onToggle();
    queueMicrotask(() => anchor.current?.focus());
  };
  useEffect(() => {
    if (open)
      queueMicrotask(() =>
        content.current
          ?.querySelector<HTMLButtonElement>('[aria-selected="true"]')
          ?.focus(),
      );
  }, [open]);
  return (
    <div className="ai-compact-choice">
      <button
        ref={anchor}
        type="button"
        className="ai-compact-trigger"
        aria-label={`模型：${selected}`}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={onToggle}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            if (!open) onToggle();
          }
        }}
      >
        <strong>{selected}</strong>
        <ChevronDown aria-hidden="true" />
      </button>
      {open && (
        <AIFloatingMenu anchorRef={anchor} onClose={close} width={300}>
          <div
            ref={content}
            className="ai-model-options"
            role="dialog"
            aria-label="模型与推理"
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault();
                e.stopPropagation();
                close();
                return;
              }
              const box = (e.target as HTMLElement).closest('[role="listbox"]');
              const opts = Array.from(
                box?.querySelectorAll<HTMLButtonElement>('[role="option"]') ||
                  [],
              );
              const index = opts.indexOf(
                document.activeElement as HTMLButtonElement,
              );
              let next = -1;
              if (e.key === "ArrowDown") next = (index + 1) % opts.length;
              if (e.key === "ArrowUp")
                next = (index + opts.length - 1) % opts.length;
              if (e.key === "Home") next = 0;
              if (e.key === "End") next = opts.length - 1;
              if (next >= 0) {
                e.preventDefault();
                opts[next]?.focus();
              }
            }}
          >
            <div
              className="ai-choice-menu ai-model-option-list"
              role="listbox"
              aria-label="模型"
            >
              <header>模型</header>
              {models.map((m) => (
                <button
                  type="button"
                  key={m.value}
                  role="option"
                  aria-selected={m.value === model}
                  onClick={() => {
                    onModelChange(m.value);
                    close();
                  }}
                >
                  <span>
                    <strong>{m.label}</strong>
                    {m.detail && <small>{m.detail}</small>}
                  </span>
                  {m.value === model && <Check aria-hidden="true" />}
                </button>
              ))}
            </div>
            <div
              className="ai-choice-menu ai-model-option-list"
              role="listbox"
              aria-label="推理强度"
            >
              <header>推理强度</header>
              {depths.map((d) => (
                <button
                  type="button"
                  key={d.value}
                  role="option"
                  aria-selected={d.value === depth}
                  onClick={() => {
                    onDepthChange(d.value);
                    close();
                  }}
                >
                  <span>
                    <strong>{d.label}</strong>
                    {d.detail && <small>{d.detail}</small>}
                  </span>
                  {d.value === depth && <Check aria-hidden="true" />}
                </button>
              ))}
            </div>
          </div>
        </AIFloatingMenu>
      )}
    </div>
  );
}
