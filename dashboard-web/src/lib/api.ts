import { aiTaskSummary } from "@/lib/aiTaskSummary";
import { applyChatDisplay, SETTINGS_CHANGED_EVENT } from "@/lib/chatDisplay";
import type {
  BackupStartResult,
  BackupStatus,
  BackupTokenResult,
  MailAttachmentActionResult,
  MaterialMoveResult,
  MessageDetail,
  MessageFilter,
  MessageItem,
  MessageKind,
  MessageMarkReadPayload,
} from "@/lib/types";
import { AI_CONFIG_RESOLVED_EVENT } from "./aiConfigEvents";
import { createBoundedReadPool } from "./boundedReadPool";
import {
  isBuiltInBrowserRegistered,
  isSystemBrowserForced,
  openInBuiltInBrowser,
} from "./inAppBrowser";

export interface BridgeError {
  code: string;
  message: string;
}

export type ProviderUsageMetric = {
  tokens: number | null;
  reported_calls: number;
  missing_calls: number;
};

export type ProviderUsageMetrics = Record<
  "input" | "output" | "cache" | "total",
  ProviderUsageMetric
>;

export type ProviderUsageCategoryBucket = {
  id: string;
  label: string;
  description: string;
  calls: number;
  metrics: ProviderUsageMetrics;
};

export type ProviderUsageModelBucket = {
  model: string;
  calls: number;
  metrics: ProviderUsageMetrics;
};

export type ProviderUsagePeriod = {
  calls: number;
  metrics: ProviderUsageMetrics;
  by_category?: ProviderUsageCategoryBucket[];
  by_model?: ProviderUsageModelBucket[];
};

export type ProviderUsageSummary = {
  periods: Record<"today" | "week" | "all", ProviderUsagePeriod>;
  categories?: Array<{ id: string; label: string; description: string }>;
  first_recorded_at: string | null;
  timezone: string;
  scope: string;
};

export const getProviderUsage = () =>
  invoke<ProviderUsageSummary>("provider_usage_summary");

export const getUserMemory = (profile = "default") =>
  invoke<import("@/lib/types").UserMemoryStatus>("user_memory_status", {
    profile,
  });
export const saveUserMemory = (payload: {
  domain: import("@/lib/types").UserMemoryDomain;
  key: string;
  value: string;
  expected_version?: number;
  profile?: string;
}) =>
  invoke<import("@/lib/types").UserMemoryItem>("user_memory_update", payload);
export const deleteUserMemory = (payload: {
  domain: import("@/lib/types").UserMemoryDomain;
  key: string;
  expected_version: number;
  profile?: string;
}) => invoke<{ deleted: boolean }>("user_memory_delete", payload);
export const clearUserMemory = (profile = "default") =>
  invoke<{ cleared: boolean; deleted_count: number }>("user_memory_clear", {
    profile,
  });
export const previewUserMemory = (query: string, profile: string) =>
  invoke<{ items: import("@/lib/types").UserMemoryItem[]; truncated: boolean }>(
    "user_memory_preview",
    { query, profile },
  );

export const setUserMemoryEnabled = (
  enabled: boolean,
  profile = "default",
  domain?: import("@/lib/types").UserMemoryDomain,
) =>
  invoke<import("@/lib/types").UserMemoryStatus>("user_memory_enabled", {
    enabled,
    profile,
    ...(domain ? { domain } : {}),
  });

export type MailAttachment = {
  id: string;
  name: string;
  size: number;
  mime: string;
  sha256: string;
};
export type MailDraft = {
  to: string;
  cc: string;
  bcc: string;
  subject: string;
  body: string;
  attachments?: MailAttachment[];
};
export type PreparedMail = {
  draft_id: string;
  confirmation_token: string;
  from: string;
  to: string[];
  cc: string[];
  bcc: string[];
  subject: string;
  body: string;
  attachments?: MailAttachment[];
};
export type MailDelivery = {
  preview?: boolean;
  draft_id: string;
  status: "draft" | "sending" | "submitted" | "failed" | "unknown";
  message: string;
  message_id?: string;
};
export const getMailSendConfig = () =>
  invoke<{ account: string; configured: boolean }>("mail_send_status");
export const prepareMail = (draft: MailDraft & { request_id: string }) =>
  invoke<PreparedMail>("mail_prepare", {
    request_id: draft.request_id,
    to: draft.to,
    cc: draft.cc,
    bcc: draft.bcc,
    subject: draft.subject,
    body: draft.body,
    attachment_ids: (draft.attachments ?? []).map((item) => item.id),
  });
export const pickMailAttachments = () =>
  invoke<{ cancelled: boolean; attachments: MailAttachment[] }>(
    "mail_attachment_pick",
  );
export const uploadMailAttachment = async (file: File) => {
  if (file.size > 20 * 1024 * 1024) throw new Error("单个附件不能超过20MB。");
  const bytes = new Uint8Array(await file.arrayBuffer());
  const parts: string[] = [];
  for (let offset = 0; offset < bytes.length; offset += 32768)
    parts.push(String.fromCharCode(...bytes.subarray(offset, offset + 32768)));
  return invoke<MailAttachment>("mail_attachment_upload", {
    name: file.name,
    content_base64: btoa(parts.join("")),
  });
};
export const removeMailAttachment = (attachment: MailAttachment) =>
  invoke<{ removed: boolean }>("mail_attachment_remove", {
    attachment_id: attachment.id,
  });
export const sendMail = (draft: PreparedMail) =>
  invoke<MailDelivery>("mail_send", {
    draft_id: draft.draft_id,
    confirmation_token: draft.confirmation_token,
  });
export const getMailDeliveryStatus = (draft: PreparedMail) =>
  invoke<MailDelivery>("mail_send_status", {
    draft_id: draft.draft_id,
    confirmation_token: draft.confirmation_token,
  });

export const getMarkdownSyncProgress = () =>
  invoke<import("@/lib/types").MarkdownSyncProgressState>(
    "markdown_sync_progress",
  );

const CAPABILITY_UNAVAILABLE_CODES = new Set(["unknown_action", "not_allowed"]);

function redactLocalPaths(text: string) {
  // Windows: drive paths with single or repr-doubled separators (C:\\Users\\x),
  // forward slashes and \\?\ prefixes; `\Users\x` / `\home\x` segments inside
  // UNC/WSL paths (also when followed by `/`). The UNC rule then collapses the
  // `\\server\share` (or `\\?\UNC\server\share`) root, which may itself name the
  // user (\\fs01\alice$). `\\?\C:` and `\\.\` device prefixes are left alone.
  // `m` lets `$` stop at CR/LF. The unanchored `\Users` run is bounded
  // ({1,8}) so a long backslash run cannot trigger quadratic backtracking.
  return text
    .replace(/\b[A-Za-z]:[\\/]+Users[\\/]+[^\\/\r\n]+(?=[\\/]|$)/gim, "~")
    .replace(/\\{1,8}(?:Users|home)\\{1,8}[^\\/\r\n]+(?=[\\/]|$)/gim, "~")
    .replace(
      /(^|[\s'"(\[=,，：（“‘「【])\\{2,}(?:[?.]\\+UNC\\+)?(?![?.]\\)[^\\/\s'"<>|?*:)\]）】”’」，]+\\+[^\\/\s'"<>|?*:)\]）】”’」，]+(?=[\\/\s'"<>|?*:)\]）】”’」，]|$)/gim,
      "$1~",
    )
    .replace(/\/(?:Users|home)\/[^/\r\n]+(?=\/|$)/gm, "~");
}

export class BridgeInvocationError extends Error {
  readonly action: string;
  readonly code: string;

  constructor(action: string, error?: BridgeError) {
    super(redactLocalPaths(error?.message || "操作失败"));
    this.name = "BridgeInvocationError";
    this.action = action;
    this.code = error?.code || "unknown_error";
  }
}

export class CapabilityUnavailableError extends BridgeInvocationError {
  constructor(action: string, error?: BridgeError) {
    super(action, error);
    this.name = "CapabilityUnavailableError";
  }
}

export interface BridgeResponse<T> {
  ok: boolean;
  data?: T;
  error?: BridgeError;
}

declare global {
  interface Window {
    pywebview?: {
      api?: {
        invoke: <T>(
          action: string,
          payload?: Record<string, unknown>,
        ) => Promise<BridgeResponse<T>>;
      };
    };
  }
}

type BridgeApi = NonNullable<NonNullable<Window["pywebview"]>["api"]>;

const BRIDGE_READY_TIMEOUT_MS = 15_000;
let bridgeReady: Promise<BridgeApi> | null = null;

function readyBridge(hostWindow: Window = window): BridgeApi | null {
  const api = hostWindow.pywebview?.api;
  return api && typeof api.invoke === "function" ? api : null;
}

function waitForBridge() {
  const hostWindow = window;
  return new Promise<BridgeApi>((resolve, reject) => {
    const finish = () => {
      const api = readyBridge(hostWindow);
      if (!api) return;
      hostWindow.clearTimeout(timeout);
      hostWindow.clearInterval(poll);
      hostWindow.removeEventListener("pywebviewready", finish);
      resolve(api);
    };
    const timeout = hostWindow.setTimeout(() => {
      hostWindow.clearInterval(poll);
      hostWindow.removeEventListener("pywebviewready", finish);
      bridgeReady = null;
      // 仍是 Error 子类且 message 不变；补 code/category，调用方可区分"未就绪"与其他失败。
      reject(
        Object.assign(
          new BridgeInvocationError("bridge_ready", {
            code: "bridge_unavailable",
            message:
              "桌面 Bridge 尚未就绪，请稍后重试；若持续出现请重新打开应用。",
          }),
          { category: "bridge_unavailable", retryable: true },
        ),
      );
    }, BRIDGE_READY_TIMEOUT_MS);
    const poll = hostWindow.setInterval(finish, 100);
    hostWindow.addEventListener("pywebviewready", finish);
  });
}

async function bridgeApi(): Promise<BridgeApi> {
  const ready = readyBridge();
  if (ready) return ready;
  const pending = bridgeReady ?? waitForBridge();
  bridgeReady = pending;
  return pending;
}

export async function invoke<T>(
  action: string,
  payload: Record<string, unknown> = {},
): Promise<T> {
  const api = await bridgeApi();
  let response: BridgeResponse<T>;
  try {
    response = await api.invoke<T>(action, payload);
  } catch {
    throw new BridgeInvocationError(action, {
      code: "bridge_failed",
      message: "桌面 Bridge 通信失败，请稍后重试。",
    });
  }
  if (!response || typeof response !== "object") {
    throw new BridgeInvocationError(action);
  }
  if (!response.ok) {
    const error = CAPABILITY_UNAVAILABLE_CODES.has(
      response.error?.code || "unknown_error",
    )
      ? new CapabilityUnavailableError(action, response.error)
      : new BridgeInvocationError(action, response.error);
    throw error;
  }
  return response.data as T;
}

function invokeWithSignal<T>(
  action: string,
  payload: Record<string, unknown>,
  signal?: AbortSignal,
) {
  if (!signal) return invoke<T>(action, payload);
  if (signal.aborted)
    return Promise.reject(new DOMException("读取已取消", "AbortError"));
  return new Promise<T>((resolve, reject) => {
    const abort = () => reject(new DOMException("读取已取消", "AbortError"));
    signal.addEventListener("abort", abort, { once: true });
    void invoke<T>(action, payload)
      .then(resolve, reject)
      .finally(() => {
        signal.removeEventListener("abort", abort);
      });
  });
}

export function getMessages(
  kind: MessageFilter,
  options?: { query?: string; offset?: number; limit?: number },
) {
  return invoke<import("@/lib/types").MessagePage>(
    options ? "message_archive" : "messages",
    { kind, ...options },
  );
}

export function getMessageReference(kind: MessageKind, ref: string) {
  return invoke<{ item: MessageItem }>("message_reference", { kind, ref });
}

export function getMessageDetail(kind: MessageKind, sourceId: string) {
  return invoke<MessageDetail>("message_detail", {
    kind,
    source_id: sourceId,
  });
}

export function getMessageResource(
  kind: MessageKind,
  sourceId: string,
  resourceId: string,
) {
  return invoke<{ data_url: string }>("message_resource", {
    kind,
    source_id: sourceId,
    resource_id: resourceId,
  });
}

export function openMailAttachment(sourceId: string, attachmentId: string) {
  return invoke<MailAttachmentActionResult>("mail_attachment_open", {
    kind: "email",
    source_id: sourceId,
    attachment_id: attachmentId,
  });
}

export function revealMailAttachment(sourceId: string, attachmentId: string) {
  return invoke<MailAttachmentActionResult>("mail_attachment_reveal", {
    kind: "email",
    source_id: sourceId,
    attachment_id: attachmentId,
  });
}

export function markMessagesRead(payload: MessageMarkReadPayload) {
  return invoke<{ updated: number }>("message_mark_read", payload);
}

export function previewMaterial(sourceId: string) {
  return invoke<import("@/lib/types").MaterialPreview>("material_preview", {
    source_id: sourceId,
  });
}

export function moveMaterial(sourceId: string, targetNodeId: string) {
  return invoke<MaterialMoveResult>("material_move", {
    source_id: sourceId,
    target_node_id: targetNodeId,
  });
}

export function restoreMaterialAuto(sourceId: string) {
  return invoke<MaterialMoveResult>("material_restore_auto", {
    source_id: sourceId,
  });
}

export function getSettings() {
  return invoke<import("@/lib/types").SettingsStatus>("settings_status");
}

export function updateSettings(
  payload: Partial<
    Pick<
      import("@/lib/types").SettingsStatus,
      | "auto_download_current_term"
      | "current_term_md_enabled"
      | "material_scope"
      | "original_policy"
      | "canvas_skipped_course_ids"
      | "course_markdown_enabled"
      | "course_markdown_daily_calls"
      | "organize_by_category"
      | "mail_account"
      | "ai_enabled"
      | "ai_base_url"
      | "ai_model"
      | "asr_endpoint"
      | "asr_model"
      | "asr_provider"
      | "ai_chat_send_shortcut"
      | "ai_chat_font_size"
      | "ai_reply_language"
      | "ai_attachment_context_budget"
      | "ai_auto_open_activity"
      | "ai_code_line_numbers"
      | "mail_block_external_resources"
      | "theme_mode"
    >
  >,
) {
  return invoke<import("@/lib/types").SettingsStatus>(
    "settings_update",
    payload,
  ).then((settings) => {
    applyChatDisplay(settings);
    if (
      typeof CustomEvent !== "undefined" &&
      typeof window.dispatchEvent === "function"
    )
      window.dispatchEvent(
        new CustomEvent(SETTINGS_CHANGED_EVENT, { detail: settings }),
      );
    return settings;
  });
}

export function testAiConnection() {
  return invoke<{ ok: boolean; model: string; category: string }>(
    "settings_ai_test",
  );
}

export function getSpeechProviderStatus() {
  return invoke<{ provider: "sjtu"; connected: boolean; message: string }>(
    "speech_provider_status",
  );
}

export async function openSpeechLogin() {
  await invoke("campus_web_open", { site: "transcribe", profile: "default" });
  localStorage.setItem("sjtu.ai.browser-site", "transcribe");
  localStorage.setItem("sjtu.ai.browser-open", "true");
  localStorage.setItem("sjtu.campus.panel-open", "true");
  localStorage.setItem("sjtu.campus.panel-tab", "browser");
  window.location.hash = "/ai-chat";
  const { requestAIWebsite } = await import("@/lib/aiWebsiteNavigation");
  requestAIWebsite("transcribe", "default");
  window.dispatchEvent(new Event("sjtu-open-ai-browser"));
}

export function transcribeSelectedAudio() {
  return invoke<{
    cancelled?: boolean;
    ok?: boolean;
    model?: string;
    text?: string;
  }>("settings_asr_transcribe");
}

export function getCourseMarkdownStatus() {
  return invoke<import("@/lib/types").CourseMarkdownStatus>(
    "course_markdown_status",
  );
}

export function browseCourseWiki(
  payload: import("@/lib/types").CourseWikiQuery & { page_id: string },
  signal?: AbortSignal,
): Promise<import("@/lib/types").CourseWikiPage>;
export function browseCourseWiki(
  payload?: import("@/lib/types").CourseWikiQuery,
  signal?: AbortSignal,
): Promise<import("@/lib/types").CourseWikiDirectory>;
export function browseCourseWiki(
  payload: import("@/lib/types").CourseWikiQuery = {},
  signal?: AbortSignal,
) {
  return invokeWithSignal<
    | import("@/lib/types").CourseWikiDirectory
    | import("@/lib/types").CourseWikiPage
  >("compiled_knowledge_wiki", { ...payload }, signal);
}

export function listCompiledKnowledgeSources() {
  return invoke<{
    items: import("@/lib/types").CompiledKnowledgeSource[];
    count: number;
    issues: string[];
    truncated: boolean;
  }>("compiled_knowledge_sources");
}

export function searchCompiledKnowledge(
  query = "",
  sourceId = "",
  offset = 0,
  folder = "",
  scope?: { termId: string; courseId: string },
  directChildren = false,
) {
  return invoke<import("@/lib/types").CompiledKnowledgeSearch>(
    "compiled_knowledge_search",
    {
      query,
      source_id: sourceId,
      offset,
      limit: 20,
      ...(folder ? { folder } : {}),
      ...(scope?.termId ? { term_id: scope.termId } : {}),
      ...(scope?.courseId ? { course_id: scope.courseId } : {}),
      ...(directChildren ? { direct_children: true } : {}),
    },
  );
}

export function readCompiledKnowledge(documentId: string, offset = 0) {
  return invoke<import("@/lib/types").CompiledKnowledgePage>(
    "compiled_knowledge_read",
    { document_id: documentId, offset, max_chars: 8000 },
  );
}

export function openCompiledKnowledge(sourceId: string, documentId = "") {
  return invoke<{ status: string }>("compiled_knowledge_open", {
    source_id: sourceId,
    document_id: documentId,
  });
}

export function authorizeUnifiedKeychain() {
  return invoke<import("@/lib/types").SettingsStatus>(
    "settings_keychain_authorize",
  );
}

export function previewAiFileChange(changeId: string) {
  return invoke<import("@/lib/types").MaterialPreview>(
    "ai_file_change_preview",
    { change_id: changeId },
  );
}

export function exportAiFileChange(changeId: string) {
  return invoke<{ status: string; name?: string }>("ai_file_change_export", {
    change_id: changeId,
  });
}

export function openAiFileChange(changeId: string, reveal = false) {
  return invoke<{ status: string }>(
    reveal ? "ai_file_change_reveal" : "ai_file_change_open",
    { change_id: changeId },
  );
}

export function getKnowledgeMCPConfig() {
  return invoke<{
    command: string;
    args: string[];
    env?: Record<string, string>;
    transport: string;
    read_only: boolean;
    tools: string[];
  }>("knowledge_mcp_config");
}

export function saveCredential(
  kind: "canvas" | "mail" | "cloud" | "ai" | "asr",
  value: string,
  account = "",
) {
  return invoke<import("@/lib/types").SettingsStatus>(
    "settings_credential_save",
    { kind, value, account },
  );
}

export function deleteCredential(
  kind: "canvas" | "mail" | "cloud" | "ai" | "asr",
  account = "",
) {
  return invoke<import("@/lib/types").SettingsStatus>(
    "settings_credential_delete",
    { kind, account },
  );
}

export function getAiPresets() {
  return invoke<import("@/lib/types").AIAgentPresetsResult>("ai_presets");
}

export function getAiChatSessions() {
  return invoke<{ items: import("@/lib/types").AIChatSessionSummary[] }>(
    "ai_chat_sessions",
  );
}

export function getAiChatSession(sessionId: string) {
  return invoke<import("@/lib/types").AIChatSession>("ai_chat_session", {
    session_id: sessionId,
  });
}

export function createAiChatSession(
  model: import("@/lib/types").AIModel,
  thinkingDepth: import("@/lib/types").AIThinkingDepth,
  presetId: string,
) {
  return invoke<import("@/lib/types").AIChatSession>("ai_chat_new", {
    model,
    thinking_depth: thinkingDepth,
    preset_id: presetId,
  });
}

export async function steerAiChatTask(
  sessionId: string,
  taskId: string,
  content: string,
  requestId: string,
  attachmentIds?: number[],
) {
  for (let attempt = 0; ; attempt += 1) {
    try {
      return await invoke<import("@/lib/types").AIChatSteerResult>(
        "ai_chat_steer",
        {
          session_id: sessionId,
          task_id: taskId,
          content,
          request_id: requestId,
          ...(attachmentIds?.length ? { attachment_ids: attachmentIds } : {}),
        },
      );
    } catch (error) {
      if (!isTransientTaskPollError(error)) throw error;
      if (attempt >= MAX_TRANSIENT_TASK_POLL_FAILURES) {
        throw Object.assign(error, { category: "steering_unconfirmed" });
      }
      await waitForTaskPoll(250 * (attempt + 1));
    }
  }
}

export const AI_CHAT_STREAM_EVENT = "sjtu-ai-chat-stream";

function activeAIPageContext() {
  if (typeof window === "undefined") return undefined;
  const storage = window.localStorage;
  if (!storage) return undefined;
  const raw = storage.getItem("ai-chat-active-context");
  if (!raw) return undefined;
  try {
    const parsed: unknown = JSON.parse(raw);
    return parsed && typeof parsed === "object"
      ? (parsed as import("@/lib/types").AIPageContext)
      : undefined;
  } catch {
    return undefined;
  }
}

function emitAIStream(detail: Record<string, unknown>) {
  if (
    typeof window === "undefined" ||
    typeof window.dispatchEvent !== "function" ||
    typeof CustomEvent === "undefined"
  )
    return;
  window.dispatchEvent(new CustomEvent(AI_CHAT_STREAM_EVENT, { detail }));
}

function waitForTaskPoll(delay = 120) {
  return new Promise<void>((resolve) => window.setTimeout(resolve, delay));
}

// 只对明确的瞬时故障（Bridge 通信抖动、SQLite 暂时锁定）做有界重试；
// 任务不存在、能力不可用等永久错误仍立即停止。
const TRANSIENT_TASK_POLL_CODES = new Set([
  "bridge_failed",
  "database_unavailable",
]);
const MAX_TRANSIENT_TASK_POLL_FAILURES = 2;

function isTransientTaskPollError(
  error: unknown,
): error is BridgeInvocationError {
  return (
    error instanceof BridgeInvocationError &&
    TRANSIENT_TASK_POLL_CODES.has(error.code)
  );
}

// 用户主动停止/任务被取消：仍是 Error 子类且 message 不变，但带 name/category，
// 调用方可据此与真实失败区分（例如不弹错误提示）。
function aiTaskCancelledError(
  message = "已请求停止本次任务。正在进行的模型或工具请求返回后才会停止。",
) {
  return Object.assign(new Error(message), {
    name: "AbortError",
    category: "cancelled",
    retryable: true,
  });
}

function aiTaskDetachedError() {
  return Object.assign(new Error("AI 任务轮询已转交给新的页面实例。"), {
    name: "AbortError",
    category: "detached",
    retryable: false,
  });
}

// 停止请求未被后端确认（RPC 失败或快照未置 cancel_requested）：后台任务可能仍在运行。
// 保留原错误的 name/message/code/retryable，只补 category，调用方据此不要按“已停止”回滚。
function aiTaskCancelUnconfirmedError(error: unknown) {
  const base =
    error instanceof Error
      ? error
      : new Error("停止请求未被后端确认，请稍后重试。");
  return Object.assign(base, { category: "cancel_unconfirmed" });
}

function aiTaskResumeUnconfirmedError(error: unknown) {
  const base =
    error instanceof Error
      ? error
      : new Error("AI 任务状态暂时无法确认，请稍后重试。");
  return Object.assign(base, { category: "resume_unconfirmed" });
}

const aiTaskReads = createBoundedReadPool(15_000);
async function boundedAiTaskRequest(
  action: "ai_task_status" | "ai_task_cancel",
  args: { task_id: string; after_sequence?: number },
  options: { pollSignal?: AbortSignal; signal?: AbortSignal } = {},
) {
  const controller = new AbortController();
  const abort = () => controller.abort();
  const signals = [options.pollSignal, options.signal].filter(
    (signal): signal is AbortSignal => Boolean(signal),
  );
  for (const signal of signals) {
    signal.addEventListener("abort", abort, { once: true });
    if (signal.aborted) abort();
  }
  try {
    return await aiTaskReads<import("@/lib/types").AITaskSnapshot>(
      action + ":" + args.task_id,
      () => invoke(action, args),
      controller.signal,
      "AI 任务状态请求未响应，后台任务状态待确认，请稍后恢复。",
      action === "ai_task_status" ? String(args.after_sequence ?? 0) : action,
    );
  } catch (error) {
    if (options.pollSignal?.aborted) throw aiTaskDetachedError();
    if (options.signal?.aborted)
      throw Object.assign(new Error("已请求停止轮询等待。"), {
        category: "stop_requested",
      });
    if (error instanceof BridgeInvocationError) throw error;
    throw aiTaskResumeUnconfirmedError(error);
  } finally {
    for (const signal of signals) signal.removeEventListener("abort", abort);
  }
}

async function requestAiTaskCancel(taskId: string, pollSignal?: AbortSignal) {
  let transientFailures = 0;
  for (;;) {
    try {
      return await boundedAiTaskRequest(
        "ai_task_cancel",
        { task_id: taskId },
        { pollSignal },
      );
    } catch (error) {
      if (
        isTransientTaskPollError(error) &&
        transientFailures < MAX_TRANSIENT_TASK_POLL_FAILURES
      ) {
        transientFailures += 1;
        await waitForTaskPoll(250 * transientFailures);
        continue;
      }
      throw error;
    }
  }
}

const aiStreamCursors = new Map<string, number>();

function emitAIStreamEvents(
  snapshot: import("@/lib/types").AITaskSnapshot,
  taskId: string,
  sessionId: string,
) {
  const key = JSON.stringify([sessionId, taskId]);
  let cursor = aiStreamCursors.get(key) ?? -1;
  for (const event of snapshot.events) {
    if (Number.isFinite(event.sequence)) {
      if (event.sequence <= cursor) continue;
      cursor = event.sequence;
      aiStreamCursors.delete(key);
      aiStreamCursors.set(key, cursor);
      if (aiStreamCursors.size > 128)
        aiStreamCursors.delete(aiStreamCursors.keys().next().value!);
    }
    if (event.kind === "steering_applied") {
      emitAIStream({
        ...event.payload,
        type: "steering_applied",
        task_id: taskId,
        session_id: sessionId,
      });
    }
    if (
      event.kind === "content_delta" ||
      event.kind === "reasoning_delta" ||
      event.kind === "progress_delta" ||
      event.kind === "answer_start" ||
      event.kind === "response_reset"
    ) {
      emitAIStream({
        type: event.kind,
        task_id: taskId,
        session_id: sessionId,
        delta: event.payload.delta,
      });
    }
    if (event.kind === "tool") {
      emitAIStream({
        type: "tool",
        task_id: taskId,
        session_id: sessionId,
        sequence: event.sequence,
        created_at: event.created_at,
        run: {
          ...event.payload,
          task_id: taskId,
          session_id: sessionId,
          sequence: event.sequence,
          created_at: event.created_at,
        },
      });
    }
    if (event.kind === "configuration_resolved") {
      window.dispatchEvent(
        new CustomEvent(AI_CONFIG_RESOLVED_EVENT, {
          detail: { ...event.payload, session_id: sessionId },
        }),
      );
      if (event.payload.status === "applied")
        window.dispatchEvent(new Event(SETTINGS_CHANGED_EVENT));
      emitAIStream({
        type: "configuration_resolved",
        session_id: sessionId,
        task_id: taskId,
        configuration: event.payload,
      });
    }
    if (event.kind === "status") {
      // 模型请求 / 自动重试等进度，让长时间等待时界面有明确反馈。
      emitAIStream({
        type: "status",
        task_id: taskId,
        session_id: sessionId,
        status: event.payload,
      });
    }
  }
}

function chatSnapshotAfter(
  snapshot: import("@/lib/types").AITaskSnapshot,
  afterSequence?: number,
) {
  if (afterSequence === undefined) return snapshot;
  return {
    ...snapshot,
    next_sequence: Math.max(afterSequence, snapshot.next_sequence),
    events: snapshot.events.filter((event) => event.sequence > afterSequence),
  };
}

async function pollAiChatTask(
  sessionId: string,
  initialSnapshot: import("@/lib/types").AITaskSnapshot,
  options: {
    signal?: AbortSignal;
    pollSignal?: AbortSignal;
    afterSequence?: number;
  },
): Promise<import("@/lib/types").AIChatSendResult> {
  // 已转交的轮询不能再向全局重放事件：新页面实例监听同一事件，会把重复 delta 追加到流式消息。
  if (options.pollSignal?.aborted) throw aiTaskDetachedError();
  let snapshot = chatSnapshotAfter(initialSnapshot, options.afterSequence);
  const taskId = snapshot.task.id;
  let sequence = snapshot.next_sequence;
  emitAIStream({
    type: "start",
    task_id: taskId,
    session_id: sessionId,
    // 恢复轮询时也能从后端真实开始时刻计时，而不是从页面重新挂载时算起。
    started_at:
      snapshot.task.started_at ?? snapshot.task.created_at ?? undefined,
  });
  emitAIStreamEvents(snapshot, taskId, sessionId);
  // 空闲超时：只要任务仍在产出事件或状态变化就续期，避免长回答在流式输出中被误取消；
  // 另设绝对上限防止任务永久挂起。
  const idleTimeoutMs = 180_000;
  // 长会话：后端整轮上限 5 分钟，最后一步流式输出还可能持续数分钟。
  let hardDeadline = Date.now() + 900_000;
  let deadline = Math.min(Date.now() + idleTimeoutMs, hardDeadline);
  let lastStatus = snapshot.task.status;
  let transientPollFailures = 0;
  let cancelRequested = Boolean(snapshot.task.cancel_requested);
  let waitingForConfiguration = false;
  let lastClock = Date.now();
  const observeWait = () => {
    for (const event of snapshot.events) {
      if (event.kind === "status" && typeof event.payload.state === "string")
        waitingForConfiguration =
          event.payload.state === "waiting_confirmation";
      if (event.kind === "configuration_resolved")
        waitingForConfiguration = false;
    }
  };
  observeWait();
  // 先处理最近一次快照的终态，再判断截止：截止前最后一次轮询若已 completed/failed，
  // 不能被当作超时丢弃（否则已入库的回答会被前端回滚、用户重发造成重复）。
  for (;;) {
    if (options.pollSignal?.aborted) throw aiTaskDetachedError();
    if (snapshot.task.status === "completed") {
      const result = snapshot.task.result?.chat_result;
      if (!result) {
        emitAIStream({
          type: "unavailable",
          task_id: taskId,
          session_id: sessionId,
        });
        throw Object.assign(
          new Error("AI 任务已完成，但暂时无法读取对话结果。"),
          {
            category: "completed_result_unavailable",
            retryable: false,
            task_id: taskId,
          },
        );
      }
      emitAIStream({
        type: "complete",
        task_id: taskId,
        session_id: sessionId,
        session_title: result.session?.title,
        summary: aiTaskSummary(result.assistant_message?.content) || undefined,
      });
      return result;
    }
    if (snapshot.task.status === "failed") {
      const failure = snapshot.task.result?.failure;
      const error = new Error(
        redactLocalPaths(
          failure?.message || snapshot.task.error || "AI 任务执行失败。",
        ),
      ) as Error & { category?: string; retryable?: boolean };
      error.category = failure?.category;
      error.retryable = failure?.retryable ?? true;
      emitAIStream({
        type: "failed",
        task_id: taskId,
        session_id: sessionId,
      });
      throw error;
    }
    if (snapshot.task.status === "cancelled") {
      emitAIStream({
        type: "cancelled",
        task_id: taskId,
        session_id: sessionId,
      });
      throw aiTaskCancelledError("AI 任务已取消。");
    }
    // 取消请求必须由后端确认；RPC 失败时保留真实错误，不能误报“已取消”。
    if (options.signal?.aborted && !cancelRequested) {
      try {
        snapshot = await requestAiTaskCancel(taskId, options.pollSignal);
      } catch (error) {
        if (options.pollSignal?.aborted) throw aiTaskDetachedError();
        throw aiTaskCancelUnconfirmedError(error);
      }
      cancelRequested = Boolean(snapshot.task.cancel_requested);
      if (
        !cancelRequested &&
        snapshot.task.status !== "completed" &&
        snapshot.task.status !== "failed" &&
        snapshot.task.status !== "cancelled"
      ) {
        throw aiTaskCancelUnconfirmedError(undefined);
      }
      continue;
    }
    const now = Date.now();
    // 用户确认不消耗执行期限；网络异常仍由独立、有界的失败重试处理。
    if (waitingForConfiguration) {
      hardDeadline += Math.max(0, now - lastClock);
      deadline = Math.min(now + idleTimeoutMs, hardDeadline);
    }
    lastClock = now;
    if (now >= deadline) break;
    await waitForTaskPoll();
    if (options.pollSignal?.aborted) throw aiTaskDetachedError();
    try {
      snapshot = await boundedAiTaskRequest(
        "ai_task_status",
        { task_id: taskId, after_sequence: sequence },
        {
          pollSignal: options.pollSignal,
          signal: cancelRequested ? undefined : options.signal,
        },
      );
      transientPollFailures = 0;
    } catch (error) {
      if (options.pollSignal?.aborted) throw aiTaskDetachedError();
      if (options.signal?.aborted && !cancelRequested) continue;
      if (
        isTransientTaskPollError(error) &&
        transientPollFailures < MAX_TRANSIENT_TASK_POLL_FAILURES
      ) {
        // 游标 sequence 未推进，重试不会丢事件；退避 250ms / 500ms。
        transientPollFailures += 1;
        await waitForTaskPoll(250 * transientPollFailures);
        continue;
      }
      // 轮询已转交新页面实例时不能代为取消：新实例正在接管同一任务。
      if (options.pollSignal?.aborted) throw aiTaskDetachedError();
      if (isTransientTaskPollError(error)) {
        emitAIStream({
          type: "unavailable",
          task_id: taskId,
          session_id: sessionId,
        });
        throw aiTaskResumeUnconfirmedError(error);
      }
      throw error;
    }
    if (options.pollSignal?.aborted) throw aiTaskDetachedError();
    snapshot = chatSnapshotAfter(snapshot, options.afterSequence);
    sequence = Math.max(sequence, snapshot.next_sequence);
    observeWait();
    if (snapshot.events.length > 0 || snapshot.task.status !== lastStatus) {
      deadline = Math.min(Date.now() + idleTimeoutMs, hardDeadline);
      lastStatus = snapshot.task.status;
    }
    emitAIStreamEvents(snapshot, taskId, sessionId);
  }
  // 只包住停止 RPC：递归轮询抛出的终态错误（已取消/失败分类）必须原样上抛，
  // 不能被改写成“停止请求失败”。
  let cancelled: import("@/lib/types").AITaskSnapshot;
  try {
    cancelled = await requestAiTaskCancel(taskId, options.pollSignal);
  } catch (error) {
    if (options.pollSignal?.aborted) throw aiTaskDetachedError();
    throw aiTaskCancelUnconfirmedError(
      new Error(
        `AI 任务等待超时，停止请求失败：${error instanceof Error ? error.message : "未知错误"}`,
      ),
    );
  }
  if (["completed", "failed", "cancelled"].includes(cancelled.task.status)) {
    return await pollAiChatTask(sessionId, cancelled, options);
  }
  if (!cancelled.task.cancel_requested) {
    throw aiTaskCancelUnconfirmedError(undefined);
  }
  throw Object.assign(new Error("AI 任务等待超时，已请求停止。"), {
    category: "timeout",
  });
}

export async function sendAiChatMessage(
  sessionId: string,
  content: string,
  model: import("@/lib/types").AIModel,
  thinkingDepth: import("@/lib/types").AIThinkingDepth,
  presetId: string,
  attachmentIds?: number[],
  options: {
    signal?: AbortSignal;
    pollSignal?: AbortSignal;
    onTaskStart?: (taskId: string) => void;
    skillIds?: string[];
  } = {},
) {
  // 已中止的 signal 不再启动后端任务（避免白白创建再取消）。
  if (options.signal?.aborted) throw aiTaskCancelledError();
  const pageContext = activeAIPageContext();
  const snapshot = await invoke<import("@/lib/types").AITaskSnapshot>(
    "ai_chat_stream_start",
    {
      session_id: sessionId,
      content,
      model,
      thinking_depth: thinkingDepth,
      preset_id: presetId,
      ...(options.skillIds?.length ? { skill_ids: options.skillIds } : {}),
      ...(attachmentIds ? { attachment_ids: attachmentIds } : {}),
      ...(pageContext ? { page_context: pageContext } : {}),
    },
  );
  const taskId = snapshot.task.id;
  options.onTaskStart?.(taskId);
  return pollAiChatTask(sessionId, snapshot, options);
}

// Explicit output continuation. Reattaching the read-only poll below never calls this.
export async function continueAiChatOutput(
  sessionId: string,
  taskId: string,
  revision: string,
  options: {
    signal?: AbortSignal;
    pollSignal?: AbortSignal;
    onTaskStart?: (afterSequence: number) => void;
  } = {},
) {
  if (options.pollSignal?.aborted) throw aiTaskDetachedError();
  if (options.signal?.aborted) throw aiTaskCancelledError();
  if (
    typeof revision !== "string" ||
    revision.length !== 64 ||
    /[^a-f0-9]/.test(revision)
  ) {
    throw new BridgeInvocationError("ai_chat_stream_start", {
      code: "resume_unavailable",
      message: "续写凭据已失效。",
    });
  }
  const snapshot = await invoke<
    import("@/lib/types").AITaskSnapshot & { after_sequence: number }
  >("ai_chat_stream_start", {
    session_id: sessionId,
    content: "继续",
    resume_task_id: taskId,
    resume_revision: revision,
  });
  const afterSequence = snapshot?.after_sequence;
  if (
    snapshot?.task?.id !== taskId ||
    !Number.isSafeInteger(afterSequence) ||
    afterSequence < 0
  ) {
    throw new Error("续写状态无法确认。请重新打开对话查看任务状态。");
  }
  options.onTaskStart?.(afterSequence);
  return pollAiChatTask(sessionId, snapshot, { ...options, afterSequence });
}

export async function resumeAiChatMessageTask(
  sessionId: string,
  taskId: string,
  options: {
    signal?: AbortSignal;
    pollSignal?: AbortSignal;
    afterSequence?: number;
  } = {},
) {
  const cancel = async () => {
    try {
      const value = await requestAiTaskCancel(taskId, options.pollSignal);
      if (
        !value.task.cancel_requested &&
        !["completed", "failed", "cancelled"].includes(value.task.status)
      )
        throw aiTaskCancelUnconfirmedError(undefined);
      return value;
    } catch (error) {
      if (options.pollSignal?.aborted) throw aiTaskDetachedError();
      throw aiTaskCancelUnconfirmedError(error);
    }
  };
  let snapshot: import("@/lib/types").AITaskSnapshot;
  let transientFailures = 0;
  for (;;) {
    if (options.pollSignal?.aborted) throw aiTaskDetachedError();
    if (options.signal?.aborted) {
      snapshot = await cancel();
      break;
    }
    try {
      snapshot = await boundedAiTaskRequest(
        "ai_task_status",
        { task_id: taskId, after_sequence: options.afterSequence ?? 0 },
        options,
      );
      break;
    } catch (error) {
      if (options.pollSignal?.aborted) throw aiTaskDetachedError();
      if (options.signal?.aborted) {
        snapshot = await cancel();
        break;
      }
      if (isTransientTaskPollError(error)) {
        if (transientFailures < MAX_TRANSIENT_TASK_POLL_FAILURES) {
          transientFailures += 1;
          await waitForTaskPoll(250 * transientFailures);
          continue;
        }
        emitAIStream({
          type: "unavailable",
          task_id: taskId,
          session_id: sessionId,
        });
        throw aiTaskResumeUnconfirmedError(error);
      }
      throw error;
    }
  }
  return pollAiChatTask(sessionId, snapshot, options);
}

export function pickAiAttachment() {
  return invoke<{
    cancelled: boolean;
    attachment?: import("@/lib/types").AIManagedAttachment;
  }>("ai_attachment_pick");
}

export function ingestAiAttachment(path: string) {
  return invoke<import("@/lib/types").AIManagedAttachment>(
    "ai_attachment_ingest",
    { path },
  );
}

export function revealAiAttachment(attachmentId: number) {
  return invoke<{
    id: number;
    status: "revealed";
    attachment: import("@/lib/types").AIManagedAttachment;
  }>("ai_attachment_reveal", { attachment_id: attachmentId });
}

export function listAiAttachments(limit = 100) {
  return invoke<{ items: import("@/lib/types").AIManagedAttachment[] }>(
    "ai_attachment_list",
    { limit },
  );
}

type PresetsResult = import("@/lib/types").AIAgentPresetsResult;

export function saveAiSkill(skill: import("@/lib/types").AISkillDraft) {
  return invoke<PresetsResult & { skill: { id: string } }>("ai_skill_save", {
    skill,
  });
}

export function deleteAiSkill(skillId: string) {
  return invoke<PresetsResult & { deleted: boolean }>("ai_skill_delete", {
    skill_id: skillId,
  });
}

export function getAiWorkspaceStatus() {
  return invoke<import("@/lib/types").AIWorkspaceStatus>("ai_workspace_status");
}

export function pickAiWorkspace() {
  return invoke<import("@/lib/types").AIWorkspaceStatus>("ai_workspace_pick");
}

export function clearAiWorkspace() {
  return invoke<import("@/lib/types").AIWorkspaceStatus>("ai_workspace_clear");
}

export function getAiFileChange(changeId: string) {
  return invoke<import("@/lib/types").AIFileChange>("ai_file_change_get", {
    change_id: changeId,
  });
}

export function applyAiFileChange(changeId: string) {
  return invoke<import("@/lib/types").AIFileChange>("ai_file_change_apply", {
    change_id: changeId,
  });
}

export function rejectAiFileChange(changeId: string) {
  return invoke<import("@/lib/types").AIFileChange>("ai_file_change_reject", {
    change_id: changeId,
  });
}

export function deleteAiChatSession(sessionId: string) {
  return invoke<{ deleted: boolean }>("ai_chat_delete", {
    session_id: sessionId,
  });
}

export function pickArchiveRoot() {
  return invoke<{
    cancelled: boolean;
    settings: import("@/lib/types").SettingsStatus;
  }>("settings_pick_archive_root");
}

export function organizeArchive() {
  return invoke<import("@/lib/types").ArchiveActionResult>("archive_organize");
}

export async function openExternal(url: string): Promise<{ status: string }> {
  if (!isSystemBrowserForced() && isBuiltInBrowserRegistered()) {
    const handled = await openInBuiltInBrowser(url);
    if (handled) return handled;
  }
  return invoke("open_external", { url });
}

export function getAssignments(
  category: import("@/lib/types").AssignmentCategory,
) {
  return invoke<{
    category: string;
    items: import("@/lib/types").AssignmentItem[];
  }>("assignments_list", { category });
}

export function getAssignmentDetail(courseId: number, assignmentId: number) {
  return invoke<import("@/lib/types").AssignmentItem>("detail", {
    course_id: courseId,
    assignment_id: assignmentId,
  });
}

export function submitAssignmentText(
  courseId: number,
  assignmentId: number,
  text: string,
) {
  return invoke<import("@/lib/types").SubmissionResult>("submit_text", {
    course_id: courseId,
    assignment_id: assignmentId,
    text,
  });
}

export function submitAssignmentUrl(
  courseId: number,
  assignmentId: number,
  url: string,
) {
  return invoke<import("@/lib/types").SubmissionResult>("submit_url", {
    course_id: courseId,
    assignment_id: assignmentId,
    url,
  });
}

export function pickAssignmentLocalFile() {
  return invoke<import("@/lib/types").PickedLocalFile>("pick_local_file");
}

export function registerAssignmentLocalFile(path: string, dropToken: string) {
  return invoke<import("@/lib/types").PickedLocalFile>("register_local_file", {
    path,
    drop_token: dropToken,
  });
}

export function submitAssignmentLocalFile(
  courseId: number,
  assignmentId: number,
  path: string,
) {
  return invoke<import("@/lib/types").SubmissionResult>("submit_local_file", {
    course_id: courseId,
    assignment_id: assignmentId,
    path,
  });
}

function panPathSegments(remotePath: string): string[] {
  return remotePath ? remotePath.split("/") : [];
}

export function getPanFiles(remotePath = "", page = 1, pageSize = 50) {
  return invoke<import("@/lib/types").PanPage>("pan_list", {
    remote_path: panPathSegments(remotePath),
    page,
    page_size: pageSize,
  });
}

// ---------------------------------------------------------------- 交大云盘文件管理

export function getDriveSpace() {
  return invoke<import("@/lib/types").DriveSpace>("drive_space");
}

export function listDrive(options: {
  path: string[];
  page?: number;
  pageSize?: number;
  sortBy?: import("@/lib/types").DriveSortField;
  order?: import("@/lib/types").DriveSortOrder;
  query?: string;
  refresh?: boolean;
}) {
  return invoke<import("@/lib/types").DrivePage>("drive_list", {
    path: options.path,
    page: options.page ?? 1,
    page_size: options.pageSize ?? 20,
    sort_by: options.sortBy ?? "name",
    order: options.order ?? "asc",
    query: options.query ?? "",
    refresh: options.refresh ?? false,
  });
}

export function createDriveFolder(parent: string[], name: string) {
  return invoke<import("@/lib/types").DriveItem>("drive_mkdir", {
    parent,
    name,
  });
}

export function renameDriveItem(
  path: string[],
  name: string,
  isDirectory: boolean,
) {
  return invoke<import("@/lib/types").DriveItem>("drive_rename", {
    path,
    name,
    is_directory: isDirectory,
  });
}

export function moveDriveItems(
  items: import("@/lib/types").DriveEntryRef[],
  destination: string[],
) {
  return invoke<import("@/lib/types").DriveBatchResult>("drive_move", {
    items,
    destination,
  });
}

export function copyDriveItems(
  items: import("@/lib/types").DriveEntryRef[],
  destination: string[],
) {
  return invoke<import("@/lib/types").DriveBatchResult>("drive_copy", {
    items,
    destination,
  });
}

export function deleteDriveItems(items: import("@/lib/types").DriveEntryRef[]) {
  return invoke<import("@/lib/types").DriveBatchResult>("drive_delete", {
    items,
  });
}

export function pickDriveUploadFiles() {
  return invoke<import("@/lib/types").DriveLocalPick>("drive_upload_pick");
}

export function pickDriveUploadFolder() {
  return invoke<import("@/lib/types").DriveLocalPick>(
    "drive_upload_pick_folder",
  );
}

export function registerDriveDropFile(path: string, dropToken: string) {
  return invoke<import("@/lib/types").DriveLocalFile>("drive_upload_register", {
    path,
    drop_token: dropToken,
  });
}

export function releaseDriveUploads(tokens: string[]) {
  return invoke<{ released: number }>("drive_upload_release", { tokens });
}

export function uploadDriveFile(options: {
  path: string;
  parent: string[];
  conflict?: import("@/lib/types").DriveConflictStrategy;
  transferId?: string;
  relativeDir?: string[];
}) {
  return invoke<import("@/lib/types").DriveUploadResult>("drive_upload", {
    path: options.path,
    parent: options.parent,
    conflict: options.conflict ?? "ask",
    ...(options.transferId ? { transfer_id: options.transferId } : {}),
    ...(options.relativeDir?.length
      ? { relative_dir: options.relativeDir }
      : {}),
  });
}

export function prepareDriveDownload(path: string[], transferId: string) {
  return invoke<{ transfer_id: string }>("drive_prepare_download", {
    path,
    transfer_id: transferId,
  });
}

export function downloadDriveItem(
  path: string[],
  transferId?: string,
  saveMode?: "dialog" | "downloads",
) {
  return invoke<import("@/lib/types").DriveDownloadResult>("drive_download", {
    path,
    ...(saveMode ? { save_mode: saveMode } : {}),
    ...(transferId ? { transfer_id: transferId } : {}),
  });
}

export function revealDriveDownload(transferId: string) {
  return invoke<{ transfer_id: string; status: string }>(
    "drive_reveal_download",
    { transfer_id: transferId },
  );
}

export function getDriveTransfers() {
  return invoke<{ items: import("@/lib/types").DriveTransfer[] }>(
    "drive_transfers",
  );
}

export function cancelDriveTransfer(transferId: string) {
  return invoke<{ transfer_id: string; cancelled: boolean }>("drive_cancel", {
    transfer_id: transferId,
  });
}

export function submitAssignmentCloudFile(
  courseId: number,
  assignmentId: number,
  remotePath: string,
) {
  return invoke<import("@/lib/types").SubmissionResult>("submit_cloud_file", {
    course_id: courseId,
    assignment_id: assignmentId,
    remote_path: panPathSegments(remotePath),
  });
}

export async function openExternalAssignment(
  courseId: number,
  assignmentId: number,
) {
  if (!isSystemBrowserForced() && isBuiltInBrowserRegistered()) {
    try {
      const detail = await invoke<import("@/lib/types").AssignmentItem>(
        "detail",
        {
          course_id: courseId,
          assignment_id: assignmentId,
        },
      );
      const htmlUrl =
        typeof detail?.html_url === "string" ? detail.html_url.trim() : "";
      if (htmlUrl && /^https:\/\//i.test(htmlUrl)) {
        const handled = await openInBuiltInBrowser(htmlUrl, {
          title: detail.name || "Canvas 作业",
        });
        if (handled) {
          return {
            verified: false,
            status: "requires_external_submission",
            message: "已在内置浏览器打开 Canvas 作业页面。",
            submission_type: detail.submission_types?.[0] ?? null,
            submission_id: null,
            submitted_at: null,
            attempt: null,
            attachments: [],
            workflow_state: null,
          } satisfies import("@/lib/types").SubmissionResult;
        }
      }
    } catch {
      // Fall back to backend handler if detail lookup or built-in browser fails.
    }
  }
  return invoke<import("@/lib/types").SubmissionResult>(
    "open_external_assignment",
    {
      course_id: courseId,
      assignment_id: assignmentId,
    },
  );
}

export function getBackupStatus() {
  return invoke<BackupStatus>("backup_status");
}

export function startCloudBackup(removeLocal: boolean) {
  return invoke<BackupStartResult>("backup_start", {
    remove_local: removeLocal,
  });
}

export function saveBackupToken(token: string) {
  return invoke<BackupTokenResult>("backup_token_save", { token });
}

export function deleteBackupToken() {
  return invoke<BackupTokenResult>("backup_token_delete");
}

export function getArchiveList(
  options: {
    limit?: number;
    offset?: number;
    query?: string;
    status?: string;
    sort?: string;
    cursor?: string;
  } = {},
) {
  return invoke<import("@/lib/types").ArchiveListResult>("archive_list", {
    limit: options.limit ?? 25,
    ...(options.offset !== undefined ? { offset: options.offset } : {}),
    ...(options.query ? { query: options.query } : {}),
    ...(options.status ? { status: options.status } : {}),
    ...(options.sort ? { sort: options.sort } : {}),
    ...(options.cursor ? { cursor: options.cursor } : {}),
  });
}

export function getArchiveDetail(entryId: string) {
  return invoke<import("@/lib/types").ArchiveEntry>("archive_detail", {
    entry_id: entryId,
  });
}

export function startArchive(idempotencyKey?: string) {
  return invoke<import("@/lib/types").ArchiveJob>("archive_start", {
    ...(idempotencyKey ? { idempotency_key: idempotencyKey } : {}),
  });
}

export function retryArchive(jobId: string) {
  return invoke<import("@/lib/types").ArchiveJob>("archive_retry", {
    job_id: jobId,
  });
}

export function getArchiveJobs(limit = 20, status?: string) {
  return invoke<{ items: import("@/lib/types").ArchiveJob[] }>("archive_jobs", {
    limit,
    ...(status ? { status } : {}),
  });
}

export function getArchiveJobEvents(jobId: string) {
  return invoke<{ items: import("@/lib/types").ArchiveJobEvent[] }>(
    "archive_job_events",
    { job_id: jobId },
  );
}

export function authorizeArchiveRoot() {
  return invoke<import("@/lib/types").ArchiveAuthorizedRoot>(
    "archive_authorize_root",
  );
}

export function planRestore(
  entryId: string,
  options: {
    versionId?: string;
    mode: "original" | "choose_location" | "save_as";
    authorizedRootId?: string;
  },
) {
  return invoke<import("@/lib/types").RestorePlan>("restore_plan", {
    entry_id: entryId,
    mode: options.mode,
    ...(options.versionId ? { version_id: options.versionId } : {}),
    ...(options.authorizedRootId
      ? { authorized_root_id: options.authorizedRootId }
      : {}),
  });
}

export function executeRestore(
  jobId: string,
  conflictPolicy: import("@/lib/types").ArchiveConflictPolicy,
  confirmCreateDirs = false,
) {
  return invoke<import("@/lib/types").ArchiveJob>("restore_execute", {
    job_id: jobId,
    conflict_policy: conflictPolicy,
    confirm_create_dirs: confirmCreateDirs,
  });
}

export interface RosterQuery {
  roles?: Array<"teacher" | "ta" | "student" | "observer" | "designer">;
  query?: string;
}

export function getCalendar(year: number, month: number, courseIds?: number[]) {
  return invoke<import("@/lib/types").CalendarResult>("calendar", {
    year,
    month,
    ...(courseIds?.length ? { course_ids: courseIds } : {}),
  });
}

export function getTimetableStatus() {
  return invoke<import("@/lib/types").TimetableStatus>("timetable_status");
}

export function getTimetableSchedule(startAt: string, endAt: string) {
  return invoke<import("@/lib/types").TimetableSchedule>("timetable_schedule", {
    startAt,
    endAt,
  });
}

export function previewTimetableFile() {
  return invoke<
    import("@/lib/types").TimetableImportPreview | { cancelled: true }
  >("timetable_preview_local_file");
}

export function previewTimetableSample() {
  return invoke<import("@/lib/types").TimetableImportPreview>(
    "timetable_load_bundled_sample",
  );
}

export function commitTimetableImport(previewId: string) {
  return invoke<import("@/lib/types").TimetableImportCommit>(
    "timetable_commit_preview",
    { previewId },
  );
}

export function importTimetableIcs() {
  return invoke<
    | (import("@/lib/types").TimetableImportCommit & {
        format: string;
        warnings: string[];
      })
    | { cancelled: true }
  >("timetable_import_ics");
}

export function getGradebook(courseId: number) {
  return invoke<import("@/lib/types").GradebookResult>("gradebook", {
    course_id: courseId,
  });
}

export function getRoster(courseId: number, query: RosterQuery = {}) {
  return invoke<import("@/lib/types").RosterResult>("roster", {
    course_id: courseId,
    ...(query.roles?.length ? { roles: query.roles } : {}),
    ...(query.query === undefined ? {} : { query: query.query }),
  });
}

export function exportRoster(courseId: number, userIds?: number[]) {
  return invoke<import("@/lib/types").ExportResult>("roster_export", {
    course_id: courseId,
    ...(userIds?.length ? { user_ids: userIds } : {}),
  });
}

export function revealAcademicExport(token: string) {
  return invoke<{ status: string; filename: string }>(
    "academic_export_reveal",
    {
      token,
    },
  );
}

export function getGrading(
  courseId: number,
  assignmentId: number,
  studentId?: number,
) {
  return invoke<
    | import("@/lib/types").GradingResult
    | import("@/lib/types").GradingSubmissionDto
  >("grading", {
    course_id: courseId,
    assignment_id: assignmentId,
    ...(studentId === undefined ? {} : { student_id: studentId }),
  });
}

export function updateGrading(
  courseId: number,
  assignmentId: number,
  studentId: number,
  update: { grade?: string | number | null; comment?: string },
) {
  return invoke<import("@/lib/types").GradingUpdateResult>("grading_update", {
    course_id: courseId,
    assignment_id: assignmentId,
    student_id: studentId,
    ...update,
  });
}

export function getCourseMedia(courseId: number, limit = 5000) {
  return invoke<import("@/lib/types").CourseMediaResult>("media", {
    course_id: courseId,
    limit: Math.min(5000, Math.max(1, Math.trunc(limit))),
  });
}

export function getMediaCapabilities() {
  return invoke<Record<string, import("@/lib/types").FeatureCapability>>(
    "media_capabilities",
  );
}

export function getMediaPreview(sourceId: string) {
  return invoke<import("@/lib/types").MediaPreviewResult>("media_preview", {
    source_id: sourceId,
  });
}

export function getVideoPlayback(sourceId: string) {
  return invoke<import("@/lib/types").MediaActionDescriptor>("video", {
    source_id: sourceId,
  });
}

export function getVideoSubtitles(sourceId: string) {
  return invoke<{
    status: "ready" | "empty" | "processing";
    message: string;
    content_type: string;
    vtt: string | null;
    cue_count: number;
  }>("video_subtitles", { source_id: sourceId });
}

export function getVideoSlides(sourceId: string) {
  return invoke<{
    status: "ready" | "empty" | "processing";
    message: string;
    pages: Array<{ index: number; time_ms: number | null }>;
  }>("video_slides_metadata", { source_id: sourceId });
}

export function getVideoSlideImage(sourceId: string, pageIndex: number) {
  return invoke<{ data_url: string }>("video_slide_image", {
    source_id: sourceId,
    page_index: pageIndex,
  });
}

export function createVideoSlidesPdf(sourceId: string) {
  return invoke<{
    status: string;
    filename: string;
    reveal_token: string;
    page_count: number;
    size: number;
  }>("video_slides_pdf", { source_id: sourceId });
}

export function createVideoScreenshotPdf(
  sourceId: string,
  intervalSeconds = 60,
) {
  return invoke<{
    status: string;
    filename: string;
    reveal_token: string;
    frame_count: number;
    size: number;
  }>("video_screenshot_pdf", {
    source_id: sourceId,
    interval_seconds: intervalSeconds,
  });
}

export interface DebugBundleExportResult {
  status: "created" | "cancelled";
  filename?: string;
  size?: number;
  entry_count?: number;
}

export function exportDebugBundle() {
  return invoke<DebugBundleExportResult>("debug_bundle_export");
}

export function checkForUpdates() {
  return invoke<import("@/lib/types").UpdateCheckResult>("update");
}

export function discoverUpdates(signal?: AbortSignal) {
  return invokeWithSignal<import("@/lib/types").UpdateCheckResult>(
    "update_discover",
    {},
    signal,
  );
}

export function startTranscriptBatch(courseId: number, sourceIds: string[]) {
  return invoke<import("@/lib/types").TranscriptBatch>(
    "transcript_batch_start",
    {
      course_id: courseId,
      source_ids: sourceIds,
    },
  );
}

export function syncAllSubtitles() {
  return invoke<{ status: string; scope: "all_courses" }>("subtitle_sync_all");
}

export function prepareTranscriptPlayback(
  courseId: number,
  sourceId: string,
  positionSeconds = 0,
  playbackRate = 1,
) {
  return invoke<import("@/lib/types").TranscriptBatch>(
    "transcript_playback_prepare",
    {
      course_id: courseId,
      source_id: sourceId,
      position_seconds: positionSeconds,
      playback_rate: playbackRate,
    },
  );
}

export function updateTranscriptPlayback(
  courseId: number,
  sourceId: string,
  positionSeconds: number,
  playbackRate = 1,
  seq = 0,
) {
  return invoke<{ source_id: string; seq?: number; stale?: boolean }>(
    "transcript_playback_update",
    {
      course_id: courseId,
      source_id: sourceId,
      position_seconds: positionSeconds,
      playback_rate: playbackRate,
      seq,
    },
  );
}

export function nextTranscriptPlaybackSequence(previous = 0, now = Date.now()) {
  return Math.max(now, previous + 1);
}

export interface TranscriptLearningSegmentsDto {
  document?: {
    status: string;
    content?: string;
    title?: string;
    message?: string;
    user_modified?: boolean;
  };
  status: "ready" | "processing" | "empty";
  message?: string;
  source_version?: string;
  is_processing?: boolean;
  /** C3 contract; optional so older responses use the legacy flags. */
  processing_state?: import("@/lib/types").TranscriptProcessingState | null;
  processing_done?: boolean;
  auto_retryable?: boolean;
  stage?: string | null;
  error_code?: string | null;
  error_message?: string | null;
  retryable?: boolean;
  retry_after?: string | null;
  updated_at?: string | null;
  source_raw_sha256?: string | null;
  learning_revision?: string;
  completed_segments?: number;
  failed_segments?: number;
  available_ranges?: [number, number][];
  segments: {
    id: string;
    start_ms: number;
    end_ms: number;
    title: string;
    content: string;
    kind?: string;
    source?: string;
    provisional?: boolean;
  }[];
}

export function getTranscriptLearningSegments(
  courseId: number,
  sourceId: string,
  signal?: AbortSignal,
) {
  return invokeWithSignal<TranscriptLearningSegmentsDto>(
    "transcript_learning_segments",
    {
      course_id: courseId,
      source_id: sourceId,
    },
    signal,
  );
}

export function getTranscriptBatch(batchId: string) {
  return invoke<import("@/lib/types").TranscriptBatch>("transcript_batch_get", {
    batch_id: batchId,
  });
}

export function getTranscriptJobs(courseId?: number) {
  return invoke<{ items: import("@/lib/types").TranscriptJob[] }>(
    "transcript_jobs",
    courseId === undefined ? {} : { course_id: courseId },
  );
}

export function retryTranscriptJob(jobId: string) {
  return invoke<import("@/lib/types").TranscriptBatch>("transcript_retry", {
    job_id: jobId,
  });
}

export function cancelTranscriptJob(jobId: string) {
  return invoke<import("@/lib/types").TranscriptBatch>("transcript_cancel", {
    job_id: jobId,
  });
}

export function getTranscriptArtifacts(jobId: string) {
  return invoke<{ items: import("@/lib/types").TranscriptArtifact[] }>(
    "transcript_artifacts",
    { job_id: jobId },
  );
}

export function readTranscriptArtifact(artifactId: string) {
  return invoke<import("@/lib/types").TranscriptArtifactContent>(
    "transcript_artifact_read",
    { artifact_id: artifactId },
  );
}

export function getTranscriptV2Artifacts(jobId: string) {
  return invoke<import("@/lib/types").Phase1ArtifactList>(
    "transcript_v2_artifacts",
    { job_id: jobId },
  );
}

export function readTranscriptV2Artifact(artifactId: string) {
  return invoke<import("@/lib/types").Phase1ArtifactRead>(
    "transcript_v2_artifact_read",
    { artifact_id: artifactId },
  );
}

export function revealTranscriptArtifact(artifactId: string) {
  return invoke<{ id: string; status: string }>("transcript_artifact_reveal", {
    artifact_id: artifactId,
  });
}

export function pickKnowledgeFolder() {
  return invoke<{ cancelled: boolean; path?: string; name?: string }>(
    "knowledge_compiler_pick_folder",
  );
}

export function inspectKnowledgeSource(sourceRoot: string) {
  return invoke<import("@/lib/types").KnowledgeCompilerInspection>(
    "knowledge_compiler_inspect",
    { source_root: sourceRoot },
  );
}

export function startKnowledgeCompiler(
  sourceRoot: string,
  targetRoot: string,
  mode: import("@/lib/types").KnowledgeCompilerMode,
) {
  return invoke<{
    status: "started" | "already_running";
    task: import("@/lib/types").KnowledgeCompilerTask;
  }>("knowledge_compiler_start", {
    source_root: sourceRoot,
    target_root: targetRoot,
    mode,
  });
}

export function getKnowledgeCompilerStatus(targetRoot?: string) {
  return invoke<import("@/lib/types").KnowledgeCompilerTask>(
    "knowledge_compiler_status",
    targetRoot === undefined ? {} : { target_root: targetRoot },
  );
}

export function cancelKnowledgeCompiler() {
  return invoke<import("@/lib/types").KnowledgeCompilerTask>(
    "knowledge_compiler_cancel",
  );
}
interface StorageStatus {
  sizes: Record<string, number>;
  released: number;
  queue?: {
    enabled: boolean;
    total: number;
    completed: number;
    pending: number;
    failed: number;
    issues?: string[];
  };
}
export const getStorage = () => invoke<StorageStatus>("storage_status");
export const cleanStorage = () => invoke<StorageStatus>("storage_cleanup");

export const getRecordingASRStatus = () =>
  invoke<import("@/lib/types").RecordingASRStatus>("recording_asr_status");
export const getRecordingASRJobs = (limit = 100) =>
  invoke<import("@/lib/types").RecordingASRJobs>("recording_asr_jobs", {
    limit,
  });
export const scanRecordingASR = (scope?: string) =>
  invoke<import("@/lib/types").RecordingASRStatus>(
    "recording_asr_scan",
    scope ? { scope } : {},
  );
export const startRecordingASR = (consent: boolean, scope?: string) =>
  invoke<import("@/lib/types").RecordingASRStatus>("recording_asr_start", {
    consent,
    ...(scope ? { scope } : {}),
  });
export const pauseRecordingASR = () =>
  invoke<import("@/lib/types").RecordingASRStatus>("recording_asr_pause");
export const resumeRecordingASR = () =>
  invoke<import("@/lib/types").RecordingASRStatus>("recording_asr_resume");
export const retryRecordingASR = (sourceId: string, confirmUnknown = false) =>
  invoke<import("@/lib/types").RecordingASRStatus>("recording_asr_retry", {
    source_id: sourceId,
    confirm_unknown: confirmUnknown,
  });

export const recoverCourseMarkdown = (
  sourceId: string,
  action: "retry" | "local_text" | "import_md",
) =>
  invoke<{ status?: string; cancelled?: boolean }>("course_markdown_recover", {
    source_id: sourceId,
    action,
    request_id: crypto.randomUUID(),
  });

export const startDictation = () =>
  invoke<{ recording_id: string }>("speech_input", { action: "start" });
export const finishDictation = (id: string) =>
  invoke<{ text: string }>("speech_input", {
    action: "finish",
    recording_id: id,
  });
export const cancelDictation = (id: string) =>
  invoke<{ cancelled: boolean }>("speech_input", {
    action: "cancel",
    recording_id: id,
  });
export async function uploadDictation(blob: Blob) {
  if (blob.size > 8 * 1024 * 1024)
    throw new Error("录音超过8 MiB，请分段录入。");
  const bytes = new Uint8Array(await blob.arrayBuffer());
  const parts: string[] = [];
  for (let i = 0; i < bytes.length; i += 32768)
    parts.push(String.fromCharCode(...bytes.subarray(i, i + 32768)));
  return invoke<{ text: string }>("speech_input", {
    action: "upload",
    content_base64: btoa(parts.join("")),
    mime_type: blob.type,
  });
}
export function maskAiConfigInput(
  sessionId: string,
  input:
    | { content: string }
    | { target: string; credential: string; api_url?: string; model?: string },
) {
  return invoke<{ text: string }>("ai_config_input_mask", {
    session_id: sessionId,
    ...input,
  });
}

export function getAiConfigChange(
  sessionId: string,
  proposalId: string,
  action: "get" | "apply" | "reject" = "get",
) {
  return invoke<import("@/lib/types").AIConfigChange>(
    `ai_config_change_${action}`,
    { session_id: sessionId, proposal_id: proposalId },
  );
}

export function createDriveShare(
  items: import("@/lib/types").DriveEntryRef[],
  options: {
    expiry_days: number;
    extraction_code: string;
    can_preview: boolean;
    can_download: boolean;
    can_save: boolean;
  },
) {
  return invoke<import("@/lib/types").DriveShare>("drive_share_create", {
    items,
    ...options,
  });
}
export function listDriveShares(page = 1) {
  return invoke<import("@/lib/types").DriveSharePage>("drive_shares", {
    page,
    page_size: 20,
  });
}
export function deleteDriveShare(id: string) {
  return invoke<{ id: string; revoked: boolean }>("drive_share_delete", { id });
}

export type CanvasWebConnection = {
  supported?: boolean;
  presentation?: import("@/lib/campusBrowserPresentation").CampusBrowserPresentation;
  status:
    | "signed_in"
    | "opening"
    | "needs_login"
    | "missing_token"
    | "invalid_token"
    | "forbidden"
    | "server_error"
    | "credential_unavailable"
    | "network_error"
    | "invalid_response"
    | "busy"
    | "cancelled"
    | "unsupported";
  site: "canvas";
  url?: string;
  reused?: boolean;
};
export const connectCanvasWeb = () =>
  invoke<CanvasWebConnection>("canvas_web_connect", {});

export function getKnowledgeCloudBackupStatus(refresh?: boolean) {
  return invoke<import("@/lib/types").KnowledgeCloudBackupStatus>(
    "knowledge_cloud_backup_status",
    refresh ? { refresh: true } : {},
  );
}

export function startKnowledgeCloudBackup() {
  return invoke<{ status: "started" | "already_running" }>(
    "knowledge_cloud_backup_start",
    {},
  );
}

export function startKnowledgeCloudRestore(backupName?: string) {
  return invoke<{ status: "started" | "already_running" }>(
    "knowledge_cloud_restore_start",
    backupName ? { backup_name: backupName } : {},
  );
}
