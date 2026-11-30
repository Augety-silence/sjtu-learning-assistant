import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { AIChatComposer } from "@/components/AIChatComposer";
import { AIWorkspaceNavigation } from "@/components/AIWorkspaceNavigation";
import { CourseMarkdownSyncPanel } from "@/components/CourseMarkdownSyncPanel";
import {
  DeleteDialog,
  NameDialog,
  TransferDialog,
} from "@/components/cloud-drive/DriveDialogs";
import { ExtensionConfigDialog } from "@/components/ExtensionConfigDialog";
import { SettingsView } from "@/components/SettingsView";
import { ToastProvider } from "@/components/Toast";
import { applyThemeMode } from "@/lib/theme";
import type { DriveItem, SettingsStatus, ViewName } from "@/lib/types";
import { V2Schedule } from "@/v2/Schedule";
import { V2Shell } from "@/v2/Shell";
import "@/ui-2.css";
import "@/v2/design.css";
import "@/v2/features.css";
import "@/v2/Schedule.css";
import "@/v2/settings-controls.css";
import "@/v2/workspace-refinement.css";
import "@/v2/extensions.css";
import "@/v2/monochrome.css";
import "@/v2/shared-motion.css";
import "@/v2/control-focus.css";
import "@/v2/forms.css";

const noop = () => {};
const settings = {
  archive_root: "/synthetic/archive",
  archive_root_ready: true,
  auto_download_current_term: false,
  organize_by_category: false,
  mail_account: "demo@local.invalid",
  canvas_token_saved: true,
  mail_password_saved: false,
  cloud_token_saved: true,
  ai_enabled: false,
  ai_key_saved: true,
  ai_base_url: "https://example.invalid/v1",
  ai_model: "deepseek-chat",
  asr_endpoint: "https://example.invalid/audio/transcriptions",
  asr_model: "Synthetic/ASR",
  asr_key_saved: true,
  recording_asr_scope: "current_term",
  recording_asr_enabled: false,
  recording_asr_paused: true,
  course_markdown_enabled: true,
  course_markdown_daily_calls: 0,
  theme_mode: "light",
  credential_storage_name: "本地演示存储",
  credential_status_error: null,
  ai_chat_font_size: "standard",
  ai_chat_send_shortcut: "enter",
  ai_reply_language: "auto",
  ai_attachment_context_budget: "balanced",
  ai_code_line_numbers: false,
} as SettingsStatus;
const selected = {
  name: "很长的课件名称_建模与优化_Dantzig-Wolfe分解_复习资料文件夹",
  path: ["课堂资料"],
  is_directory: true,
  size: null,
} as DriveItem;
const issues = ["讲义A.pdf", "PPT_文件名很长_图表和公式转写失败课件.pptx"].map(
  (name, i) => ({
    source_id: String(i).repeat(16),
    name,
    course: "2026–2027 Fall / 建模与优化",
    status: "failed",
    reason: i ? "渲染失败，已有页稿保留。" : "既有恢复预算已用尽。",
    advice: i
      ? "可先保留本地文字，或将原件导出 PDF 后重新同步。"
      : "重试仅处理本课件；预算耗尽时可保留本地正文或导入人工稿。",
    text_ready: true,
    last_recovery: undefined as
      | import("@/lib/types").CourseRecoveryProgress
      | undefined,
  }),
);
const api = {
  invoke: async <T,>(action: string, payload: Record<string, unknown> = {}) => {
    let data: unknown = {};
    if (action === "settings_status") data = settings;
    else if (action === "settings_update") {
      Object.assign(settings, payload);
      data = settings;
    } else if (action === "course_markdown_status")
      data = {
        enabled: true,
        status: "completed_with_warnings",
        total: 100,
        completed: 78,
        pending: 16,
        failed: 6,
        calls_today: 29,
        issues: [],
        issue_items: issues,
      };
    else if (action === "course_markdown_recover") {
      document.body.dataset.recovered = String(payload.source_id);
      const issue = issues.find((row) => row.source_id === payload.source_id);
      if (issue)
        issue.last_recovery = {
          request_id: `synthetic-retry-${Date.now()}`,
          action: "retry",
          status: "running",
          phase: "waiting_model",
          calls: 2,
          max_calls: 10,
          completed_pages: 3,
          total_pages: 5,
          started_at: new Date().toISOString(),
          steps: [
            { phase: "checking_checkpoints", at: new Date().toISOString() },
            { phase: "waiting_model", at: new Date().toISOString(), calls: 2 },
          ],
        };
      data = { status: "queued" };
    } else if (action === "drive_list")
      data = {
        items: [
          { ...selected, name: "课堂笔记", path: ["课堂笔记"] },
          { ...selected, name: "其他课程", path: ["其他课程"] },
        ],
        page: 1,
        pages: 1,
        total: 2,
        truncated: false,
      };
    else if (action === "recording_asr_status")
      data = {
        enabled: false,
        paused: true,
        scope: "current_term",
        counts: { total: 2, skipped_source_text: 1, failed: 1 },
        coverage: {
          status: "complete",
          total_courses: 1,
          scanned_courses: 1,
          inaccessible_courses: [],
          missing_sources: 0,
        },
      };
    else if (action === "recording_asr_jobs") data = { items: [] };
    else if (action === "native_calendar_status")
      data = { supported: false, status: "unavailable", message: "演示环境" };
    else if (action === "provider_usage_summary")
      data = {
        periods: {
          today: { calls: 0, metrics: {} },
          week: { calls: 0, metrics: {} },
          all: { calls: 0, metrics: {} },
        },
      };
    else if (action === "ai_mcp_list") data = { items: [] };
    else if (action === "knowledge_mcp_config")
      data = {
        command: "synthetic-app",
        args: ["--knowledge-mcp-stdio"],
        transport: "stdio",
        read_only: true,
        tools: [],
      };
    else if (action.startsWith("ai_config_change_"))
      data = {
        proposal_id: "a".repeat(32),
        target: "ai",
        title: "AI 模型",
        changes: {
          ai_base_url:
            "https://api.example.invalid/very-long-api-path-for-preview/v1",
        },
        before: { ai_base_url: "https://old.example.invalid/v1" },
        has_credential: true,
        status: action.endsWith("apply")
          ? "applied"
          : action.endsWith("reject")
            ? "rejected"
            : "pending",
        error: "",
      };
    else if (action === "ai_config_input_mask")
      data = { text: "请确认配置 [masked_config_" + "a".repeat(32) + "]" };
    else if (action === "app_update_status") data = { status: "idle" };
    else if (action === "speech_input") {
      if (payload.action === "start" || payload.action === "finish")
        await new Promise((resolve) => window.setTimeout(resolve, 500));
      if (document.body.dataset.voiceFail === payload.action)
        return {
          ok: false,
          error: {
            code: "transcription_empty",
            message: "语音接口未返回可用文字。",
          },
        };
      data =
        payload.action === "start"
          ? { recording_id: "synthetic-dictation" }
          : payload.action === "finish"
            ? { text: "合成语音输入文字" }
            : { cancelled: true };
    }
    return { ok: true, data: data as T };
  },
};
window.pywebview ??= {};
if (window.pywebview.api) window.pywebview.api.invoke = api.invoke;
else window.pywebview.api = api;
applyThemeMode("light");
const preset = {
  id: "general",
  name: "综合助手",
  description: "",
  allowed_tools: [],
  is_default: true,
};
function Fixture() {
  const [panel, setPanel] = useState("mkdir"),
    [view, setView] = useState<ViewName>("backup"),
    [drawer, setDrawer] = useState(false),
    [draft, setDraft] = useState("原有草稿");
  const textarea = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const handle = (event: Event) => {
      const next = (event as CustomEvent<string>).detail;
      if (next === "ai") setDraft("原有草稿");
      if (next === "sync")
        issues.forEach((issue) => {
          issue.last_recovery = undefined;
        });
      setPanel(next);
      setView(
        next.startsWith("ai")
          ? "ai-chat"
          : next === "settings"
            ? "settings"
            : next === "schedule"
              ? "calendar"
              : next === "sync"
                ? "knowledge"
                : "backup",
      );
    };
    window.addEventListener("form-audit", handle);
    return () => window.removeEventListener("form-audit", handle);
  }, []);
  return (
    <ToastProvider>
      {view === "ai-chat" ? (
        <main className="ai-workspace">
          <div className="ai-workspace-body activity-closed">
            <AIWorkspaceNavigation
              open
              onClose={noop}
              onBack={() => setView("backup")}
              onNew={noop}
              presets={[preset]}
              selectedPresetId="general"
              onSelectPreset={noop}
              sessions={[]}
              onOpenSession={noop}
              onDeleteSession={noop}
              page={null}
              onPage={noop}
            />
            <section className="ai-conversation">
              <header className="ai-conversation-header">综合助手</header>
              <div className="ai-chat-messages">
                演示数据 · 录音不访问真实设备或外部接口
                <AIConfigChangeCard
                  sessionId="synthetic-session"
                  proposalId={"a".repeat(32)}
                />
              </div>
              <AIChatComposer
                sessionId="synthetic-session"
                draft={draft}
                onDraftChange={setDraft}
                textareaRef={textarea}
                error={
                  panel === "ai-error"
                    ? "合成错误：连接失败，请检查接口。"
                    : null
                }
                onRetry={noop}
                attachmentBusy={false}
                attachments={[]}
                active
                presets={[preset]}
                selectedPresetId="general"
                model="deepseek-chat"
                depth="standard"
                models={[{ value: "deepseek-chat", label: "DeepSeek Chat" }]}
                depths={[{ value: "standard", label: "标准" }]}
                hasMessages
                sendShortcut="enter"
                workspace={{
                  available: true,
                  configured: true,
                  name: "演示工作区",
                  path: null,
                  reason: null,
                }}
                onSelectPreset={noop}
                onModelChange={noop}
                onDepthChange={noop}
                onPickAttachment={noop}
                onRemoveAttachment={noop}
                onSubmit={noop}
              />
            </section>
          </div>
        </main>
      ) : (
        <V2Shell
          view={view}
          setView={setView}
          drawerOpen={drawer}
          setDrawerOpen={setDrawer}
          syncStatus={null}
          syncing={false}
          onSync={noop}
          onOpenAI={() => setView("ai-chat")}
        >
          {view === "settings" ? (
            <SettingsView />
          ) : view === "calendar" ? (
            <V2Schedule
              events={[]}
              month={new Date(2026, 10, 30)}
              onMonthChange={noop}
              onImport={noop}
              importing={false}
              status="演示数据"
              onRetry={noop}
            />
          ) : (
            <div>
              <p>演示数据 · 本地布局验收</p>
              <div style={{ display: "flex", gap: 12, marginTop: 20 }}>
                {["mkdir", "rename", "move", "delete", "sync"].map((mode) => (
                  <button
                    type="button"
                    key={mode}
                    onClick={() => setPanel(mode)}
                  >
                    {mode}
                  </button>
                ))}
              </div>
            </div>
          )}
          {panel === "mkdir" && view === "backup" && (
            <NameDialog
              mode="mkdir"
              onSubmit={async () => setPanel("")}
              onClose={() => setPanel("")}
            />
          )}
          {panel === "rename" && view === "backup" && (
            <NameDialog
              mode="rename"
              initialName={selected.name}
              onSubmit={async () => setPanel("")}
              onClose={() => setPanel("")}
            />
          )}
          {panel === "move" && view === "backup" && (
            <TransferDialog
              mode="move"
              items={[selected]}
              startPath={[]}
              onConfirm={async () => setPanel("")}
              onClose={() => setPanel("")}
            />
          )}
          {panel === "delete" && view === "backup" && (
            <DeleteDialog
              items={[selected]}
              onConfirm={async () => setPanel("")}
              onClose={() => setPanel("")}
            />
          )}
          {panel === "sync" && (
            <ExtensionConfigDialog
              title="课件自动同步"
              onClose={() => setPanel("")}
            >
              <CourseMarkdownSyncPanel />
            </ExtensionConfigDialog>
          )}
        </V2Shell>
      )}
    </ToastProvider>
  );
}
createRoot(document.getElementById("root")!, {
  onUncaughtError: (error) => {
    const state = window as Window & { __previewErrors?: string[] };
    state.__previewErrors ??= [];
    state.__previewErrors.push(String(error));
  },
}).render(<Fixture />);

import { AIConfigChangeCard } from "@/components/AIConfigChangeCard";
