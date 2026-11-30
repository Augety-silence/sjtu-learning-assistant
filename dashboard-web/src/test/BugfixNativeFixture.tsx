/** 本轮仅内存数据的原生回归页面；不会连接生产数据库或真实接口。 */
import { useState } from "react";
import { createRoot } from "react-dom/client";
import { AIChatView } from "@/components/AIChatView";
import { SettingsView } from "@/components/SettingsView";
import { ToastProvider } from "@/components/Toast";
import { WorkspaceTransition } from "@/components/WorkspaceTransition";
import { type AIComposerDraft, AIComposerDraftContext } from "@/lib/aiDrafts";
import { V2Overview } from "@/v2/Overview";
import { V2Shell } from "@/v2/Shell";
import "@/productionStyles";

const state = {
  errors: [] as string[],
  creates: 0,
  applied: false,
  started: false,
  history: false,
  speechStarts: 0,
  speechFinishes: 0,
  speechCancels: 0,
  settings: {
    ai_enabled: true,
    ai_key_saved: true,
    ai_chat_font_size: "standard",
    canvas_token_saved: true,
    mail_password_saved: true,
    cloud_token_saved: true,
    asr_key_saved: true,
    ai_model: "deepseek-chat",
    ai_base_url: "https://example.invalid/v1",
    theme_mode: "light",
    ai_chat_send_shortcut: "enter",
    ai_reply_language: "auto",
    ai_attachment_context_budget: "balanced",
    ai_auto_open_activity: false,
    ai_code_line_numbers: false,
    archive_root_ready: true,
    mail_account: "",
    credential_storage_name: "合成测试",
  },
};
window.addEventListener("error", (e) => state.errors.push(e.message));
window.addEventListener("unhandledrejection", (e) =>
  state.errors.push(String(e.reason)),
);
const preset = {
  id: "general",
  name: "综合助手",
  description: "合成验收",
  allowed_tools: ["get_system_config", "propose_system_config"],
  is_default: true,
};
const row = {
  proposal_id: "a".repeat(32),
  title: "外观与对话",
  target: "appearance",
  changes: { theme_mode: "dark" },
  before: { theme_mode: "light" },
  status: "pending",
  has_credential: false,
  error: "",
};
const run = {
  tool_name: "propose_system_config",
  phase: "model",
  status: "ok",
  arguments_summary: { target: "appearance" },
  result_summary: {
    proposal_id: row.proposal_id,
    status: "pending",
    approval: "pending_user",
  },
};
let chat = {
  id: "native-session",
  title: "配置主题",
  model: "auto",
  thinking_depth: "standard",
  preset_id: "general",
  messages: [] as unknown[],
  traces: [] as unknown[],
};
const task = {
  id: "native-task",
  status: "running",
  cancel_requested: false,
  created_at: new Date().toISOString(),
};
const drafts = new Map<string, AIComposerDraft>();
const fixtureBridge = {
  __bugfixNative: state,
  pywebview: {
    api: {
      invoke: async (action: string, payload: Record<string, unknown> = {}) => {
        let data: unknown = {};
        switch (action) {
          case "speech_input":
            if (payload.action === "start") {
              state.speechStarts++;
              data = { recording_id: "synthetic-voice" };
            } else if (payload.action === "finish") {
              state.speechFinishes++;
              await new Promise((resolve) => setTimeout(resolve, 200));
              data = { text: "语音合成验收草稿" };
            } else {
              state.speechCancels++;
              data = { cancelled: true };
            }
            break;
          case "settings_status":
            data = state.settings;
            break;
          case "settings_update":
            Object.assign(state.settings, payload);
            data = state.settings;
            break;
          case "provider_usage_summary":
            data = { periods: {} };
            break;
          case "ai_presets":
            data = {
              items: [preset],
              skills: [],
              default_preset_id: "general",
            };
            break;
          case "ai_workspace_status":
            data = {
              configured: false,
              available: false,
              name: "",
              path: "",
              reason: "未选择工作区",
            };
            break;
          case "ai_chat_sessions":
            data = {
              items: state.history
                ? Array.from({ length: 8 }, (_, index) => ({
                    ...chat,
                    id: index === 0 ? chat.id : `history-${index}`,
                    title: index === 0 ? chat.title : `合成会话 ${index}`,
                    task_state: "completed",
                  }))
                : state.started
                  ? [
                      {
                        ...chat,
                        task_state: state.applied ? "completed" : "running",
                      },
                    ]
                  : [],
            };
            break;
          case "ai_chat_session":
            data = chat;
            break;
          case "ai_chat_new":
            state.creates++;
            data = chat;
            break;
          case "ai_attachment_pick":
            data = {
              cancelled: false,
              attachment: {
                id: 7,
                name: "保留附件.txt",
                size: 12,
                status: "local",
                text_status: "ready",
                summary: "合成附件",
                tags: [],
                sha256: "b".repeat(64),
              },
            };
            break;
          case "ai_attachments":
            data = { items: [] };
            break;
          case "ai_chat_stream_start": {
            state.started = true;
            chat = {
              ...chat,
              messages: [
                { id: "user", role: "user", content: payload.content },
              ],
            };
            data = {
              task,
              events: [
                { kind: "tool", payload: run },
                {
                  kind: "configuration_wait",
                  payload: { proposal_id: row.proposal_id },
                },
                { kind: "status", payload: { state: "waiting_confirmation" } },
              ],
              next_sequence: 3,
            };
            break;
          }
          case "ai_task_status": {
            const resolvedRun = {
              ...run,
              result_summary: {
                ...run.result_summary,
                status: "applied",
                approval: "applied",
              },
            };
            const result = {
              session: chat,
              trace: {
                id: "final",
                preset_id: "general",
                status: "completed",
                steps: 2,
                tool_runs: [resolvedRun],
              },
              user_message: chat.messages[0],
              assistant_message: {
                id: "answer",
                role: "assistant",
                content: "配置已经完成。",
                model: "deepseek-chat",
                tool_runs: [resolvedRun],
              },
            };
            data = state.applied
              ? {
                  task: {
                    ...task,
                    status: "completed",
                    result: { chat_result: result },
                  },
                  events: [
                    {
                      kind: "configuration_resolved",
                      payload: { ...row, status: "applied" },
                    },
                  ],
                  next_sequence: 4,
                }
              : {
                  task,
                  events: payload.after_sequence
                    ? []
                    : [
                        { kind: "tool", payload: run },
                        {
                          kind: "status",
                          payload: { state: "waiting_confirmation" },
                        },
                      ],
                  next_sequence: 3,
                };
            break;
          }
          case "ai_config_change_get":
          case "ai_config_change_apply":
            if (action === "ai_config_change_apply") {
              state.applied = true;
              row.status = "applied";
            }
            data = row;
            break;
          case "overview":
            data = {
              courses: 0,
              upcoming_deadlines: 0,
              unread_emails: 0,
              messages: [],
              deadlines: [],
            };
            break;
          case "calendar":
            data = { month_events: [] };
            break;
          case "timetable_schedule": {
            const now = Date.now();
            data = {
              events: [
                {
                  id: "expired",
                  title: "已经结束的日程",
                  courseName: "",
                  startAt: new Date(now - 3600000).toISOString(),
                  endAt: new Date(now - 1800000).toISOString(),
                },
                {
                  id: "ongoing",
                  title: "即将结束的日程",
                  courseName: "",
                  startAt: new Date(now - 3600000).toISOString(),
                  endAt: new Date(now + 5000).toISOString(),
                },
              ],
            };
            break;
          }
          case "native_calendar_status":
            data = { supported: false, enabled: false };
            break;
          default:
            data = { items: [] };
        }
        return { ok: true, data };
      },
    },
  },
};
Object.assign(window, { __bugfixNative: state });
const installBridge = () => {
  if (!window.pywebview) Object.assign(window, { pywebview: {} });
  Object.assign(window.pywebview!, { api: fixtureBridge.pywebview.api });
};
installBridge();
window.addEventListener("pywebviewready", installBridge);
function Fixture() {
  const [page, setPage] = useState("ai");
  return (
    <ToastProvider>
      <WorkspaceTransition mode={page === "ai" ? "assistant" : "workbench"}>
        {page === "ai" ? (
          <AIComposerDraftContext.Provider value={drafts}>
            <AIChatView
              onBack={() => setPage("home")}
              onOpenSettings={() => setPage("settings")}
            />
          </AIComposerDraftContext.Provider>
        ) : (
          <V2Shell
            view={page === "settings" ? "settings" : "overview"}
            setView={(view) =>
              setPage(view === "settings" ? "settings" : "home")
            }
            drawerOpen={false}
            setDrawerOpen={() => undefined}
            syncStatus={null}
            syncing={false}
            onSync={() => undefined}
            onOpenAI={() => setPage("ai")}
          >
            <button id="reopen-ai" onClick={() => setPage("ai")}>
              返回AI
            </button>
            {page === "settings" ? (
              <SettingsView />
            ) : (
              <div className="view-transition">
                <V2Overview navigate={() => undefined} />
              </div>
            )}
          </V2Shell>
        )}
      </WorkspaceTransition>
    </ToastProvider>
  );
}
createRoot(document.getElementById("root")!).render(<Fixture />);
