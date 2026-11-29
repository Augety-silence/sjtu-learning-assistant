import { useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { AIChatComposer } from "@/components/AIChatComposer";
import { AISelectedSkills } from "@/components/AISelectedSkills";
import { AIWorkspaceNavigation } from "@/components/AIWorkspaceNavigation";
import { ExternalNavigationGuard } from "@/components/ExternalNavigationGuard";
import { KnowledgeCompilerView } from "@/components/KnowledgeCompilerView";
import { MessagesView } from "@/components/MessagesView";
import { SettingsView } from "@/components/SettingsView";
import { ToastProvider } from "@/components/Toast";
import { InfoTooltip } from "@/components/ui/InfoTooltip";
import { VideosView } from "@/components/VideosView";
import { applyMailResourcePolicy } from "@/lib/mailResourcePolicy";
import { applyThemeMode } from "@/lib/theme";
import type { ViewName } from "@/lib/types";
import { useMainSidebar } from "@/lib/useMainSidebar";
import { V2Shell } from "@/v2/Shell";
import videoUrl from "./assets/player-fixture.mp4";
import "@/ui-2.css";
import "@/v2/design.css";
import "@/v2/features.css";
import "@/v2/video.css";
import "@/v2/extensions.css";
import "@/v2/settings-controls.css";
import "@/v2/workspace-refinement.css";
import "@/v2/shared-motion.css";
import "@/v2/monochrome.css";
import "@/v2/control-focus.css";

const settings = {
  theme_mode: "light",
  mail_block_external_resources: true,
  ai_chat_font_size: "standard",
  ai_chat_send_shortcut: "enter",
  ai_reply_language: "auto",
  ai_attachment_context_budget: "balanced",
  ai_code_line_numbers: false,
  archive_root: "/synthetic/archive",
  archive_root_ready: true,
  auto_download_current_term: false,
  organize_by_category: false,
  mail_account: "fixture@local.invalid",
  canvas_token_saved: false,
  mail_password_saved: false,
  cloud_token_saved: false,
  ai_enabled: false,
  ai_key_saved: false,
  ai_base_url: "https://example.com/v1",
  ai_model: "deepseek-chat",
  credential_storage_name: "合成状态",
  credential_status_error: null,
};
const item = {
  kind: "email",
  source_id: "fixture-mail",
  title: "课程通知",
  source_label: "合成发件人",
  occurred_at: null,
  is_unread: false,
  url: null,
  preview: "重要课程通知",
};
const body =
  '<p><a href="https://example.com/syllabus?course=1">课程主页</a></p><img data-resource-id="fixture-image" alt="合成外部图片">' +
  Array.from(
    { length: 60 },
    (_, i) =>
      `<p>第${i + 1}段：这是用于验证正文阅读与搜索定位的合成课程通知。${i === 40 || i === 58 ? "重要事项：请检查对应学习安排。" : ""}</p>`,
  ).join("");
let openings = 0;
window.pywebview ??= {};
const api = {
  invoke: async <T,>(action: string, payload: Record<string, unknown> = {}) => {
    let data: unknown;
    if (action === "message_archive")
      data = {
        items: [item],
        kind: "all",
        query: payload.query ?? "",
        offset: 0,
        total: 1,
        count: 1,
        unread_count: 0,
        next_offset: null,
      };
    else if (action === "message_detail")
      data = {
        ...item,
        body: "重要事项",
        body_html: body,
        format: "html",
        pending_body_sync: false,
        attachments: [],
        resources: [{ id: "fixture-image", type: "image" }],
      };
    else if (action === "message_resource")
      data = {
        data_url:
          "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j+FcAAAAASUVORK5CYII=",
      };
    else if (action === "settings_status") data = { ...settings };
    else if (action === "settings_update") {
      Object.assign(settings, payload);
      data = { ...settings };
    } else if (action === "open_external") {
      openings++;
      document.body.dataset.externalOpenCount = String(openings);
      data = { status: "opened" };
    } else if (action === "ai_mcp_list")
      data = {
        items: [
          {
            id: "fixture-tavily",
            name: "Tavily",
            transport: "stdio",
            enabled: true,
            tools: [
              {
                name: "tavily_search",
                description: "合成网页搜索",
                allowed: true,
              },
            ],
            config: { command: "npx", args: ["tavily-mcp"] },
          },
        ],
      };
    else if (action === "compiled_knowledge_sources")
      data = { items: [], count: 0, issues: [], truncated: false };
    else if (action === "compiled_knowledge_search")
      data = {
        items: [],
        folders: [],
        count: 0,
        issues: [],
        next_offset: null,
        truncated: false,
      };
    else if (action === "knowledge_mcp_config")
      data = {
        command: "synthetic-app",
        args: ["--knowledge-mcp-stdio"],
        transport: "stdio",
        read_only: true,
        tools: [
          "list_compiled_knowledge",
          "get_knowledge_status",
          "search_compiled_knowledge",
          "read_compiled_knowledge",
          "browse_knowledge_wiki",
        ],
      };
    else if (action === "provider_usage")
      data = { periods: { today: { calls: 0, metrics: {} } } };
    else if (action === "recording_asr_status")
      data = { enabled: false, paused: true };
    else if (action === "course_markdown_status")
      data = {
        enabled: false,
        status: "disabled",
        total: 0,
        completed: 0,
        pending: 0,
        failed: 0,
        issues: [],
      };
    else if (action === "recording_asr_jobs") data = { items: [] };
    else
      return {
        ok: false,
        error: {
          code: "synthetic_only",
          message: "合成验收不访问生产服务：" + action,
        },
      };
    return { ok: true, data: data as T };
  },
};
if (window.pywebview.api) window.pywebview.api.invoke = api.invoke;
else window.pywebview.api = api;
document.documentElement.dataset.uiRelease = "2";
applyThemeMode("light");
applyMailResourcePolicy(settings);
const lesson = {
  id: "fixture-video",
  title: "连续播放验收",
  courseName: "合成课程",
  source: "video_space" as const,
  playbackUrl: videoUrl,
  supportsSubtitle: true,
};
function Fixture() {
  const [draft, setDraft] = useState("聚焦验收");
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const [view, setView] = useState<ViewName>("messages"),
    [drawer, setDrawer] = useState(false);
  const sidebar = useMainSidebar();
  return (
    <ToastProvider>
      {view === "ai-chat" ? (
        <main className="ai-workspace">
          <div
            className="ai-workspace-body activity-closed"
            style={sidebar.style}
          >
            <AIWorkspaceNavigation
              open
              onClose={() => {}}
              onBack={() => setView("messages")}
              onOpenSettings={() => setView("settings")}
              onNew={() => {}}
              presets={[
                {
                  id: "general",
                  name: "综合助手",
                  description: "",
                  allowed_tools: [],
                  is_default: true,
                },
              ]}
              selectedPresetId="general"
              onSelectPreset={() => {}}
              sessions={[]}
              onOpenSession={() => {}}
              onDeleteSession={() => {}}
              page={null}
              onPage={() => {}}
            />
            <section className="ai-conversation">
              <header className="ai-conversation-header">AI 助手</header>
              <AISelectedSkills skills={[]} selected={[]} onChange={() => {}} />
              <AIChatComposer
                draft={draft}
                onDraftChange={setDraft}
                textareaRef={textareaRef}
                error={null}
                attachmentBusy={false}
                attachments={[]}
                active
                presets={[]}
                selectedPresetId="general"
                model="deepseek-chat"
                depth="standard"
                models={[]}
                depths={[]}
                hasMessages={false}
                sendShortcut="enter"
                onSelectPreset={() => {}}
                onModelChange={() => {}}
                onDepthChange={() => {}}
                onPickAttachment={() => {}}
                onRemoveAttachment={() => {}}
                onSubmit={() => {}}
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
          onSync={() => {}}
          onOpenAI={() => setView("ai-chat")}
          headerActions={
            <>
              <button type="button" onClick={() => applyThemeMode("dark")}>
                深色验收
              </button>
              <InfoTooltip label="功能说明">合成提示内容</InfoTooltip>
            </>
          }
        >
          {view === "messages" ? (
            <MessagesView />
          ) : view === "settings" ? (
            <SettingsView />
          ) : view === "knowledge" ? (
            <KnowledgeCompilerView />
          ) : view === "videos" ? (
            <VideosView
              videos={[lesson]}
              onLoadSubtitles={async () => ({
                subtitleVtt:
                  "WEBVTT\n\n00:00:00.000 --> 00:00:10.000\n连续播放字幕\n",
              })}
            />
          ) : (
            <p>合成页面</p>
          )}
        </V2Shell>
      )}
      <ExternalNavigationGuard />
    </ToastProvider>
  );
}
createRoot(document.getElementById("root")!).render(<Fixture />);
