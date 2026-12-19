import { Activity, X } from "lucide-react";
import type { KeyboardEvent, PointerEvent } from "react";
import { AIChatTracePanel } from "@/components/AIChatTracePanel";
import type { AIAgentPreset, AIAgentTrace } from "@/lib/types";
import "./ai-browser.css";

/** AI 内仅保留执行轨迹；校园网页由 App 根宿主持有。 */
export function AIWorkspaceSidePanel({
  open,
  onClose,
  active,
  preset,
  traces,
  busy,
  runningTaskId,
  width,
  onResize,
  onResizeKey,
}: {
  open: boolean;
  onClose: () => void;
  active: boolean;
  preset: AIAgentPreset | null;
  traces: AIAgentTrace[];
  busy: boolean;
  runningTaskId: string | null;
  width: number;
  onResize: (event: PointerEvent<HTMLDivElement>) => void;
  onResizeKey: (event: KeyboardEvent<HTMLDivElement>) => void;
}) {
  const visible = open && active;
  return (
    <>
      <div
        className={open ? "ai-side-resizer" : "ai-side-resizer is-hidden"}
        role="separator"
        aria-label="调整辅助侧栏宽度"
        aria-orientation="vertical"
        aria-valuemin={320}
        aria-valuemax={Math.max(320, window.innerWidth - 570)}
        aria-valuenow={width}
        tabIndex={open ? 0 : -1}
        onPointerDown={onResize}
        onKeyDown={onResizeKey}
      />
      <aside
        id="ai-side-panel"
        className="ai-side-panel"
        data-active={visible}
        aria-label="AI 辅助侧栏"
        hidden={!open}
        inert={!visible ? true : undefined}
      >
        <header className="ai-side-heading">
          <div
            role="tablist"
            aria-label="辅助侧栏内容"
            className="ai-side-tabs"
          >
            <button
              id="ai-side-tab-activity"
              type="button"
              role="tab"
              aria-selected="true"
              aria-controls="ai-side-content-activity"
            >
              <Activity size={14} aria-hidden="true" />
              <span>执行轨迹</span>
            </button>
          </div>
          <button
            type="button"
            className="ai-side-close"
            aria-label="关闭辅助侧栏"
            onClick={onClose}
          >
            <X size={16} aria-hidden="true" />
          </button>
        </header>
        <div
          id="ai-side-content-activity"
          role="tabpanel"
          aria-labelledby="ai-side-tab-activity"
          className="ai-side-content"
        >
          <AIChatTracePanel
            embedded
            open={visible}
            onClose={onClose}
            preset={preset}
            traces={traces}
            busy={busy}
            runningTaskId={runningTaskId}
          />
        </div>
      </aside>
    </>
  );
}
