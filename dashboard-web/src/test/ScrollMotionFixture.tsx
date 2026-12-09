import "@/productionStyles";
import { useState } from "react";
import { createRoot } from "react-dom/client";
import { AITaskState } from "@/components/AITaskState";
import { SettingsView } from "@/components/SettingsView";
import { ToastProvider } from "@/components/Toast";
import { VideosView } from "@/components/VideosView";
import { applyThemeMode } from "@/lib/theme";
import type { ThemeMode } from "@/lib/types";
import { isGalleryFixture } from "@/ui/product/galleryFixtureEnvironment";
import { dateKey } from "@/v2/calendarData";
import { ScheduleGrid } from "@/v2/ScheduleGrid";
import { V2Sync } from "@/v2/Shell";

document.documentElement.dataset.uiRelease = "2";
applyThemeMode("light");
const settings = {
  theme_mode: "light" as ThemeMode,
  ai_chat_font_size: "standard",
  ai_chat_send_shortcut: "enter",
  ai_reply_language: "auto",
  ai_attachment_context_budget: "balanced",
  ai_code_line_numbers: false,
  ai_enabled: false,
  ai_model: "deepseek-chat",
  ai_base_url: "https://example.invalid",
  archive_root_ready: false,
  canvas_token_saved: false,
  mail_password_saved: false,
  cloud_token_saved: false,
  ai_key_saved: false,
  mail_account: "",
  course_markdown_enabled: false,
  credential_storage_name: "验收占位",
};
const group = {
  total: 102,
  completed: 101,
  pending: 1,
  failed: 0,
  ai_completed: 78,
  ai_failed: 0,
  truncated: false,
  issues: [],
  inventory: {
    local_originals: 102,
    supported: 102,
    unsupported_local: 0,
    registered: 101,
    unregistered: 1,
    untracked_supported: 1,
  },
};
const galleryInvoke = isGalleryFixture
  ? window.pywebview?.api?.invoke
  : undefined;
export const fixtureBridge = {
  api: {
    invoke: async <T,>(action: string, payload?: Record<string, unknown>) => {
      if (
        galleryInvoke &&
        ![
          "settings_status",
          "settings_update",
          "markdown_sync_progress",
          "sync_automation_status",
          "recording_asr_status",
          "recording_asr_jobs",
        ].includes(action)
      )
        return galleryInvoke<T>(action, payload);
      let data: unknown = {};
      if (action === "settings_status") data = settings;
      if (action === "settings_update") {
        Object.assign(settings, payload);
        data = settings;
      }
      if (action === "markdown_sync_progress")
        data = {
          courses: group,
          transcripts: group,
          automatic: true,
          ai_ready: true,
          updated_at: "2026-11-29",
          current: { status: "idle" },
        };
      if (action === "sync_automation_status")
        data = { enabled: true, interval_seconds: 1800 };
      if (action === "provider_usage_summary")
        data = { periods: { today: { calls: 0, metrics: {} } } };
      if (action === "recording_asr_status")
        data = { enabled: false, paused: true };
      if (action === "recording_asr_jobs") data = { items: [] };
      return { ok: true, data: JSON.parse(JSON.stringify(data)) as T };
    },
  },
};

window.pywebview = fixtureBridge;
window.addEventListener(
  "pywebviewready",
  () => (window.pywebview!.api = fixtureBridge.api),
);

function Fixture() {
  const now = new Date();
  const days = Array.from(
    { length: 7 },
    (_, offset) =>
      new Date(now.getFullYear(), now.getMonth(), now.getDate() - 6 + offset),
  );
  const [view, setView] = useState("settings");
  return (
    <ToastProvider>
      <main
        style={{
          padding: 24,
          color: "var(--v2-ink)",
          background: "var(--v2-bg)",
          minHeight: "100vh",
        }}
      >
        <header
          style={{
            display: "flex",
            justifyContent: "space-between",
            marginBottom: 20,
          }}
        >
          <div>
            <button type="button" onClick={() => setView("settings")}>
              界面风格
            </button>{" "}
            ·{" "}
            <button type="button" onClick={() => setView("video")}>
              加载与状态
            </button>
          </div>
          <V2Sync
            status={null}
            syncing={false}
            onSync={() => {}}
            onNavigate={() => {}}
          />
          <button
            type="button"
            onClick={() => {
              applyThemeMode("dark");
              setView("calendar");
            }}
          >
            日历与图标
          </button>
        </header>
        {view === "settings" ? (
          <SettingsView onThemeModeChange={applyThemeMode} />
        ) : view === "calendar" ? (
          <div
            className="v2-schedule-layout"
            style={{ gridTemplateColumns: "1fr" }}
          >
            <ScheduleGrid
              mode="week"
              days={days}
              monthDays={[]}
              events={[]}
              selected={dateKey(now)}
              onChoose={() => {}}
              onCreate={() => {}}
              onOpen={() => {}}
              onOpenDay={() => {}}
            />
          </div>
        ) : (
          <>
            <div
              className="fixture-task-states"
              style={{ display: "flex", gap: 24, marginBottom: 24 }}
            >
              {(["running", "completed", "incomplete", "failed"] as const).map(
                (state) => (
                  <div className="ai-history-item" key={state}>
                    <button type="button">
                      <AITaskState state={state} />
                      <span>测试会话</span>
                    </button>
                  </div>
                ),
              )}
            </div>
            <VideosView videos={[]} loading courseId={1} />
          </>
        )}
      </main>
    </ToastProvider>
  );
}
const root = document.getElementById("root");
if (root) createRoot(root).render(<Fixture />);
