import { Activity, BookOpen, Globe, X } from "lucide-react";
import {
  type KeyboardEvent,
  type PointerEvent,
  useEffect,
  useState,
} from "react";
import { AIBrowserPanel } from "@/components/AIBrowserPanel";
import { AIChatTracePanel } from "@/components/AIChatTracePanel";
import type { AIWebsiteRequest } from "@/lib/aiWebsiteNavigation";
import type { AIAgentPreset, AIAgentTrace } from "@/lib/types";
import "./ai-browser.css";

export type AISideTab = "activity" | "browser" | "community";
export function AIWorkspaceSidePanel({
  websiteRequest,
  open,
  tab,
  onTabChange,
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
  websiteRequest?: AIWebsiteRequest | null;
  open: boolean;
  tab: AISideTab;
  onTabChange: (tab: AISideTab) => void;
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
  const [communityAvailable, setCommunityAvailable] = useState(
    () =>
      websiteRequest?.site === "community" ||
      localStorage.getItem("sjtu.ai.browser-site") === "community",
  );
  const visible = open && active;
  const [campusVisited, setCampusVisited] = useState(
    () => visible && tab !== "activity",
  );
  useEffect(() => {
    if (visible && tab !== "activity") setCampusVisited(true);
  }, [visible, tab]);
  useEffect(() => {
    if (websiteRequest)
      setCommunityAvailable(websiteRequest.site === "community");
  }, [websiteRequest]);
  useEffect(() => {
    if (
      websiteRequest?.site !== "community" &&
      !communityAvailable &&
      tab === "community"
    )
      onTabChange("browser");
  }, [communityAvailable, tab, onTabChange, websiteRequest]);
  const tabs = [
    { id: "activity" as const, label: "执行轨迹", icon: Activity },
    { id: "browser" as const, label: "浏览器", icon: Globe },
    ...(communityAvailable
      ? [{ id: "community" as const, label: "社区阅读", icon: BookOpen }]
      : []),
  ];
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
            {tabs.map(({ id, label, icon: Icon }, index) => (
              <button
                key={id}
                id={`ai-side-tab-${id}`}
                type="button"
                role="tab"
                aria-selected={tab === id}
                aria-controls={
                  id === "activity"
                    ? "ai-side-content-activity"
                    : "ai-side-content-campus"
                }
                tabIndex={tab === id ? 0 : -1}
                onClick={() => onTabChange(id)}
                onKeyDown={(event) => {
                  const direction =
                    event.key === "ArrowRight"
                      ? 1
                      : event.key === "ArrowLeft"
                        ? -1
                        : 0;
                  if (!direction && event.key !== "Home" && event.key !== "End")
                    return;
                  event.preventDefault();
                  const next =
                    event.key === "Home"
                      ? 0
                      : event.key === "End"
                        ? tabs.length - 1
                        : (index + direction + tabs.length) % tabs.length;
                  onTabChange(tabs[next].id);
                  document
                    .getElementById(`ai-side-tab-${tabs[next].id}`)
                    ?.focus();
                }}
              >
                <Icon size={14} aria-hidden="true" />
                <span>{label}</span>
              </button>
            ))}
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
          hidden={tab !== "activity"}
          inert={tab !== "activity" ? true : undefined}
        >
          <AIChatTracePanel
            embedded
            open={visible && tab === "activity"}
            onClose={onClose}
            preset={preset}
            traces={traces}
            busy={busy}
            runningTaskId={runningTaskId}
          />
        </div>
        <div
          id="ai-side-content-campus"
          role="tabpanel"
          aria-labelledby={`ai-side-tab-${tab === "community" ? "community" : "browser"}`}
          className="ai-side-content"
          hidden={tab === "activity"}
          inert={tab === "activity" ? true : undefined}
        >
          {campusVisited && (
            <AIBrowserPanel
              websiteRequest={websiteRequest}
              embedded
              active={visible && tab !== "activity"}
              busy={busy}
              onClose={onClose}
              readingView={tab === "community"}
              onReadingChange={(reading) =>
                onTabChange(reading ? "community" : "browser")
              }
              onCommunityChange={setCommunityAvailable}
            />
          )}
        </div>
      </aside>
    </>
  );
}
