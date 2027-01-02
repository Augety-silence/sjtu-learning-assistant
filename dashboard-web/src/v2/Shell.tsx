import {
  CalendarDays,
  ChevronDown,
  ClipboardCheck,
  FolderOpen,
  Globe,
  GripVertical,
  HardDrive,
  Home,
  LibraryBig,
  Mail,
  Menu,
  MessageSquare,
  Plus,
  RefreshCw,
  Video,
  X,
} from "lucide-react";
import {
  type ReactNode,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import logo from "@/assets/app-logo.png";
import { AIFloatingMenu } from "@/components/AIFloatingMenu";
import { MarkdownSyncProgress } from "@/components/MarkdownSyncProgress";
import type { SidebarAIRequest } from "@/components/SidebarAssistant";
import { LoadingSpinner } from "@/components/ui/LoadingSpinner";
import { invoke } from "@/lib/api";
import { useCampusSidePanel } from "@/lib/campusSidePanel";
import { formatDateTime } from "@/lib/format";
import type { SyncStatus, ViewName } from "@/lib/types";
import { useMainSidebar } from "@/lib/useMainSidebar";
import { V2Button } from "./primitives";
import { SidebarSettings } from "./SidebarSettings";
import "./sync-loading.css";

const navigation = [
  { id: "overview", label: "概览", icon: Home },
  { id: "calendar", label: "日程", icon: CalendarDays },
  { id: "messages", label: "消息", icon: Mail },
  { id: "assignments", label: "作业中心", icon: ClipboardCheck },
  { id: "materials", label: "课程资料", icon: FolderOpen },
  { id: "videos", label: "课程视频", icon: Video },
  { id: "backup", label: "交大云盘", icon: HardDrive },
  { id: "knowledge", label: "课程知识库", icon: LibraryBig },
  { id: "ai-chat", label: "AI 助手", icon: MessageSquare },
  { id: "campus-web", label: "校内网页", icon: Globe },
] as const;
export const pageTitles: Record<string, string> = Object.fromEntries(
  [...navigation, { id: "settings", label: "设置" }].map((n) => [
    n.id,
    n.label,
  ]),
);
export function V2Brand({ onClick }: { onClick: () => void }) {
  return (
    <button
      type="button"
      className="v2-brand"
      aria-label="返回学习助手"
      onClick={onClick}
    >
      <img src={logo} alt="SJTU 学习助手标志" />
      <span>
        <strong>SJTU</strong>
        <small>学习助手</small>
      </span>
    </button>
  );
}
export function V2Sync({
  status,
  syncing,
  onSync,
  onNavigate,
}: {
  status: SyncStatus | null;
  syncing: boolean;
  onSync: () => void;
  onNavigate: (view: "knowledge" | "settings") => void;
}) {
  const [open, setOpen] = useState(false);
  const [automation, setAutomation] = useState<{
    enabled: boolean;
    interval_seconds: number | null;
  } | null>(null);
  useEffect(() => {
    if (!open) return;
    let active = true;
    void invoke<{ enabled: boolean; interval_seconds: number | null }>(
      "sync_automation_status",
    )
      .then((data) => {
        if (active) setAutomation(data);
      })
      .catch(() => {
        if (active) setAutomation(null);
      });
    return () => {
      active = false;
    };
  }, [open]);
  const trigger = useRef<HTMLButtonElement>(null);
  return (
    <>
      <button
        type="button"
        ref={trigger}
        className="v2-button v2-sync-trigger"
        aria-expanded={open}
        aria-label="同步模块"
        onClick={() => setOpen(!open)}
      >
        {syncing ? <LoadingSpinner size={18} /> : <RefreshCw size={18} />}
        {syncing ? "同步中" : "同步"}
        <ChevronDown size={14} />
      </button>
      {open && (
        <AIFloatingMenu
          anchorRef={trigger}
          onClose={() => setOpen(false)}
          width={360}
          maxHeight={680}
          className="sync-floating-menu"
        >
          <div className="v2-sync">
            <h2>学习数据同步</h2>
            <p>Canvas 课程、作业、资料与校内邮件</p>
            <div className="v2-sync-automatic">
              <span className="v2-badge">
                {automation?.enabled ? "自动同步已启用" : "手动同步"}
              </span>
              <span>
                {automation
                  ? automation.enabled && automation.interval_seconds
                    ? `每 ${automation.interval_seconds / 60} 分钟自动同步`
                    : "暂未开启自动同步"
                  : "自动同步状态读取中"}
              </span>
            </div>
            <div className="v2-sync-status">
              <span>{syncing ? "正在同步学习数据" : "上次成功同步"}</span>
              <strong>
                {syncing && status?.last_success_at
                  ? `上次成功：${formatDateTime(status.last_success_at)}`
                  : formatDateTime(status?.last_success_at ?? null)}
              </strong>
            </div>
            <V2Button disabled={syncing} className="primary" onClick={onSync}>
              {syncing && <LoadingSpinner size={14} />}
              {syncing ? "正在同步…" : "立即同步学习数据"}
            </V2Button>
            <MarkdownSyncProgress
              embedded
              onClose={() => setOpen(false)}
              onNavigate={(target) => {
                setOpen(false);
                onNavigate(target);
              }}
            />
          </div>
        </AIFloatingMenu>
      )}
    </>
  );
}
export function V2Shell({
  view,
  setView,
  drawerOpen,
  setDrawerOpen,
  syncStatus,
  syncing,
  onSync,
  onOpenAI,
  headerActions,
  children,
}: {
  view: ViewName;
  availableViews?: readonly ViewName[];
  setView: (view: ViewName) => void;
  drawerOpen: boolean;
  setDrawerOpen: (open: boolean) => void;
  syncStatus: SyncStatus | null;
  syncing: boolean;
  onSync: () => void;
  onOpenAI: (request?: SidebarAIRequest) => void;
  headerActions?: ReactNode;
  children: ReactNode;
}) {
  const sidebar = useMainSidebar();
  const campusPanel = useCampusSidePanel();
  const heading = useRef<HTMLHeadingElement>(null);
  const previousView = useRef(view);
  useEffect(() => {
    if (previousView.current !== view)
      heading.current?.focus({ preventScroll: true });
    previousView.current = view;
  }, [view]);
  const content = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const element = content.current;
    if (!element) return;
    const measure = () => {
      // Windows 的常规滚动条占据正文宽度，标题右侧使用相同余量。
      const style = getComputedStyle(element);
      const border =
        parseFloat(style.borderLeftWidth) + parseFloat(style.borderRightWidth);
      const width = Math.max(
        0,
        element.offsetWidth - element.clientWidth - (border || 0),
      );
      element.parentElement?.style.setProperty(
        "--page-scrollbar-width",
        `${width}px`,
      );
    };
    measure();
    const observer =
      typeof ResizeObserver === "undefined"
        ? null
        : new ResizeObserver(measure);
    observer?.observe(element);
    return () => observer?.disconnect();
  }, [view]);
  const select = (id: ViewName) => {
    if (id === "ai-chat") onOpenAI();
    else setView(id);
    setDrawerOpen(false);
  };
  return (
    <div
      className="v2-shell"
      data-view={view}
      data-sidebar-side={sidebar.side}
      style={sidebar.style}
    >
      <aside
        className={`v2-sidebar ${drawerOpen ? "open" : ""}`}
        aria-label="学习空间"
      >
        <div className="v2-brand-row">
          <V2Brand onClick={() => select("overview")} />
          <button
            type="button"
            className="v2-sidebar-grip"
            title="拖动以左右停靠；点击切换位置"
            aria-label="移动主侧边栏"
            onPointerDown={(event) => sidebar.begin("move", event)}
            onClick={(event) => {
              if (event.detail === 0)
                sidebar.dock(sidebar.side === "left" ? "right" : "left");
            }}
          >
            <GripVertical size={16} />
          </button>
        </div>
        <nav aria-label="主导航">
          {navigation.map((n) => (
            <button
              className="sidebar-nav-item"
              key={n.id}
              type="button"
              aria-label={n.label}
              aria-current={view === n.id ? "page" : undefined}
              onClick={() => select(n.id)}
            >
              <n.icon size={19} />
              <span>{n.label}</span>
            </button>
          ))}
        </nav>
        <SidebarSettings
          active={view === "settings"}
          onClick={() => select("settings")}
        />
      </aside>
      <div
        className="v2-sidebar-resizer"
        role="separator"
        aria-label="调整主侧边栏宽度"
        aria-orientation="vertical"
        aria-valuenow={sidebar.width}
        aria-valuemin={192}
        aria-valuemax={340}
        tabIndex={0}
        onPointerDown={(event) => sidebar.begin("resize", event)}
        onKeyDown={(event) => {
          if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key))
            return;
          event.preventDefault();
          sidebar.resize(
            event.key === "Home"
              ? 192
              : event.key === "End"
                ? 340
                : sidebar.width +
                  (event.key === "ArrowRight" ? 8 : -8) *
                    (sidebar.side === "left" ? 1 : -1),
          );
        }}
      />
      {drawerOpen && (
        <button
          type="button"
          className="v2-nav-scrim"
          aria-label="关闭导航"
          onClick={() => setDrawerOpen(false)}
        >
          <X />
        </button>
      )}
      <div className="v2-main">
        <header className="v2-app-header">
          <div>
            <h1 ref={heading} tabIndex={-1}>
              {pageTitles[view]}
            </h1>
          </div>
          <div>
            <V2Button
              className="v2-mobile-menu"
              aria-label="打开导航"
              onClick={() => setDrawerOpen(true)}
            >
              <Menu size={18} />
            </V2Button>
            {view === "overview" && (
              <V2Button
                onClick={() => {
                  select("calendar");
                  window.setTimeout(
                    () =>
                      window.dispatchEvent(new Event("sjtu-v2-create-event")),
                    50,
                  );
                }}
              >
                <Plus />
                添加日程
              </V2Button>
            )}
            {headerActions}
            <V2Button
              aria-label="浏览器"
              aria-expanded={campusPanel.browserOpen}
              aria-controls="campus-side-panel"
              onClick={campusPanel.toggleBrowser}
            >
              <Globe size={16} />
              浏览器
            </V2Button>
            <V2Sync
              status={syncStatus}
              syncing={syncing}
              onSync={onSync}
              onNavigate={setView}
            />
          </div>
        </header>
        <main
          ref={content}
          className={`v2-content v2-page-${view}`}
          id="main-content"
          tabIndex={-1}
        >
          {children}
        </main>
      </div>
    </div>
  );
}
