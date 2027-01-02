export type ViewName =
  | "overview"
  | "calendar"
  | "messages"
  | "assignments"
  | "materials"
  | "grades"
  | "roster"
  | "grading"
  | "videos"
  | "backup"
  | "knowledge"
  | "ai-chat"
  | "settings"
  | "campus-web";

export interface CompiledKnowledgeSource {
  id: string;
  name: string;
  kind: "automatic" | "project";
  root: string;
  count: number;
}

export interface CompiledKnowledgeDocument {
  id: string;
  source_id: string;
  source_name: string;
  title: string;
  relative_path: string;
  status: "completed" | "pending" | "failed" | "compiled";
  match_offset?: number;
  snippet?: string;
  folder?: string;
  contract?: string;
  source_type?: string;
  review_status?: string;
  timed?: boolean;
  timestamps?: string;
  provenance?: Record<string, unknown>;
  error?: string | null;
  course_id?: string;
  course_name?: string;
  term_id?: string;
  term_name?: string;
}

export interface CompiledKnowledgePage extends CompiledKnowledgeDocument {
  source_ids?: string[];
  content_sha256?: string;
  text: string;
  offset: number;
  next_offset: number | null;
  total_chars: number;
  section: string;
  citation: string;
  truncated: boolean;
}

export interface CompiledKnowledgeSearch {
  folders?: {
    source_id: string;
    path: string;
    name: string;
    count: number;
    source_names?: string[];
  }[];
  items: CompiledKnowledgeDocument[];
  count: number;
  next_offset: number | null;
  issues: string[];
  truncated: boolean;
}

export type AIModel =
  | "auto"
  | "deepseek-chat"
  | "deepseek-reasoner"
  | "minimax"
  | "minimax-m2.7"
  | "qwen"
  | "qwen3.8-27b";
export type AIThinkingDepth = "quick" | "standard" | "deep";
export type AIChatSendShortcut = "enter" | "cmd_enter";
export type AIReplyLanguage = "auto" | "zh" | "en";
export type AIAttachmentContextBudget = "economy" | "balanced" | "deep";
export type ThemeMode = "light" | "dark" | "system";

export interface AIChatPreferences {
  ai_chat_send_shortcut: AIChatSendShortcut;
  ai_reply_language: AIReplyLanguage;
  ai_attachment_context_budget: AIAttachmentContextBudget;
  ai_auto_open_activity: boolean;
  ai_code_line_numbers: boolean;
}

export type AIToolRunPhase = "prefetch" | "model";
export type AIToolRunStatus = "ok" | "rejected";

export interface AIToolRun {
  tool_name: string;
  phase: AIToolRunPhase;
  status: AIToolRunStatus;
  arguments_summary: unknown;
  result_summary: unknown;
  /** 单次工具执行耗时（毫秒）；旧记录没有该字段。 */
  duration_ms?: number | null;
  /** 模型公开的执行说明；不包含 reasoning_content。 */
  progress_text?: string;
  /** 已持久化的任务事件关联；旧轨迹没有这些字段。 */
  task_id?: string;
  session_id?: string;
  sequence?: number;
  call_id?: string;
  /** created_at 是事件记录时间，不能替代工具实际执行时间。 */
  created_at?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
}

/** 后端推送的本轮进度（模型请求、自动重试）。 */
export interface AIAgentLiveStatus {
  state:
    | "model_call"
    | "retrying"
    | "continuing"
    | "long_thread"
    | "recovering"
    | "waiting_confirmation"
    | "output_loop_blocked";
  /** continuing：当前是长回答的第几段 / 最多几段。 */
  part?: number;
  max_parts?: number;
  step?: number;
  step_limit?: number;
  attempt?: number;
  max_attempts?: number;
  reason?: string;
  delay_seconds?: number;
  /** 前端收到该状态的时刻（毫秒）。 */
  received_at: number;
}

export interface AIAgentTrace {
  id: string;
  preset_id: string;
  status: string;
  steps: number;
  tool_runs: AIToolRun[];
  /** 当前模型段落尚未确认是最终答复，暂存于执行时间线。 */
  pending_text?: string;
  created_at?: string | null;
  /** 本轮从发送到完成的耗时（毫秒）；未知时为空。 */
  duration_ms?: number | null;
}

export interface AIAgentPreset {
  id: string;
  name: string;
  description: string;
  allowed_tools: string[];
  is_default: boolean;
  /** builtin：内置助手；user：用户自建技能（可编辑）。 */
  source?: "builtin" | "user";
  instructions?: string;
  reference_attachment_ids?: number[];
}

export interface AISkillDraft {
  id?: string;
  name: string;
  description: string;
  instructions: string;
  allowed_tools: string[];
  reference_attachment_ids: number[];
}

export interface AIWorkspaceStatus {
  configured: boolean;
  available: boolean;
  name: string | null;
  path: string | null;
  reason: string | null;
  cancelled?: boolean;
}

export interface AIFileChange {
  change_id: string;
  path: string;
  workspace?: string | null;
  mode: "create" | "modify";
  summary: string;
  added: number;
  removed: number;
  diff: string;
  diff_truncated: boolean;
  status: "pending" | "applied" | "rejected" | "conflict" | "failed";
  created_at?: string | null;
  resolved_at?: string | null;
  error?: string | null;
  artifact?: {
    artifact_id: string;
    name: string;
    format: "docx" | "pptx" | "xlsx";
    size: number;
    sha256: string;
    unit_count: number;
    validation: string;
  };
}

export interface AIAgentPresetsResult {
  default_preset_id: string;
  items: AIAgentPreset[];
  skills?: AIExtensionSkill[];
}

export interface AIExtensionSkill {
  id: string;
  name: string;
  description: string;
  source: "builtin" | "user";
  enabled: boolean;
  allow_scripts: boolean;
  instructions: string;
  entry?: string;
  files: string[];
  allowed_tools?: string[];
  reference_attachment_ids?: number[];
}

export interface ExternalMCPService {
  id: string;
  name: string;
  enabled: boolean;
  permission: "read_only" | "all";
  transport: string;
  command: string;
  url: string;
  env_keys: string[];
  error: string;
  tools: {
    name: string;
    model_name: string;
    description: string;
    enabled: boolean;
    read_only: boolean;
    inputSchema: Record<string, unknown>;
  }[];
}

export interface AIManagedAttachment {
  id: number;
  name: string;
  size: number;
  sha256: string;
  status: "local" | "cloud_only" | "failed";
  cloud_ready: boolean;
  summary: string | null;
  tags: string[];
  text_status: "pending" | "ready" | "unsupported" | "failed" | "unavailable";
  created_at?: string | null;
  updated_at?: string | null;
}

export interface AIChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  reasoning_content?: string | null;
  model?: string | null;
  trace_id?: string | null;
  tool_runs?: AIToolRun[];
  attachments?: AIManagedAttachment[];
  created_at?: string | null;
}

export interface AIChatSessionSummary {
  task_state?: "running" | "completed" | "failed" | "incomplete" | "unknown";
  id: string;
  title: string;
  model: string;
  thinking_depth: AIThinkingDepth;
  preset_id: string;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface SurveyOperationReceipt {
  id: string;
  action: "survey_read" | "survey_save" | "survey_publish";
  title: string;
  questionnaire_id: number;
  revision: string;
  question_count: number;
  answer_field_count: number;
  published: boolean;
  answer_count: number;
  fill_url: string;
  source: "campus_native";
  created_at?: string | null;
}

export interface LibraryOperationReceipt {
  id: string;
  action: "library_query" | "library_reserve" | "library_cancel";
  title: string;
  status: string;
  verified: true;
  booking_id?: string;
  date?: string;
  start_time?: string;
  end_time?: string;
  seat?: string;
  complete_verified?: boolean;
  absence_verified?: boolean;
  count?: number;
  source: "campus_native";
  result_source: "library_platform_api";
  business_status?:
    | "approved"
    | "active"
    | "scheduled"
    | "awaiting_review"
    | "ended";
  ended?: boolean;
  cancellation_mode?: "cancel" | "end_early";
  created_at?: string | null;
}

export type CampusOperationReceipt =
  | SurveyOperationReceipt
  | LibraryOperationReceipt;

export interface ResumableOutputUsage {
  output_limit: number;
  output_charged: number;
  output_pending_reserved: number | null;
  output_remaining: number;
  input_reported: number;
  input_estimate: number | null;
  input_estimate_basis: string;
}

export interface AIChatSession extends AIChatSessionSummary {
  resumable_output_usage?: ResumableOutputUsage | null;
  resumable_output_mode?: "plain_text" | "verified_read_only" | null;
  operation_receipts?: CampusOperationReceipt[];
  resumable_output_task_id?: string | null;
  resumable_output_revision?: string | null;
  active_task?: {
    id: string;
    status: "queued" | "running";
    user_message_id: string;
    cancel_requested: boolean;
    after_sequence?: number;
  } | null;
  messages: AIChatMessage[];
  traces: AIAgentTrace[];
}

export interface AIChatSendResult {
  session: AIChatSessionSummary;
  trace: AIAgentTrace;
  user_message: AIChatMessage;
  assistant_message: AIChatMessage;
}

export interface AIChatSteerResult {
  task_id: string;
  user_message: AIChatMessage;
}

export interface AIPageContext {
  page_id: ViewName;
  source?: string;
  title?: string;
  entity_ids?: Array<string | number>;
  selection?: Record<
    string,
    string | number | boolean | null | Array<string | number | boolean | null>
  >;
}

export interface AITaskEvent {
  sequence: number;
  kind: string;
  payload: Record<string, unknown>;
  created_at?: string | null;
}

export interface AITaskSnapshot {
  task: {
    id: string;
    page_id: ViewName;
    capability_id: string;
    status: "queued" | "running" | "completed" | "failed" | "cancelled";
    model?: string | null;
    context: AIPageContext;
    result?: {
      chat_result?: AIChatSendResult;
      failure?: {
        message: string;
        category: string;
        retryable: boolean;
      };
    } | null;
    error?: string | null;
    cancel_requested?: boolean;
    created_at?: string | null;
    updated_at?: string | null;
    started_at?: string | null;
    finished_at?: string | null;
    budget: {
      input_tokens: number;
      output_tokens: number;
      max_model_calls: number;
    };
    usage: {
      model_calls: number;
      prompt_tokens: number;
      completion_tokens: number;
      total_tokens: number;
      charged_output_tokens: number;
      unknown_usage_calls: number;
      status: string;
    };
  };
  events: AITaskEvent[];
  next_sequence: number;
}

export interface AIChatResult {
  reply: string;
  model: string;
}

export interface Deadline {
  source_id: string;
  title: string;
  course: string;
  due_at: string | null;
  published_at?: string | null;
  unlock_at?: string | null;
  submission_state: string;
  url: string | null;
}

export type MessageKind = "email" | "announcement" | "assignment";
export type MessageFilter = "all" | MessageKind;

export interface MessagePage {
  items: MessageItem[];
  total?: number;
  unread?: number;
  next_offset?: number | null;
}

export interface MessageItem {
  preview?: string;
  attachment_count?: number;
  source_id: string;
  kind: MessageKind;
  title: string;
  source_label: string;
  occurred_at: string | null;
  is_unread: boolean;
  url: string | null;
}

export interface MessageResource {
  requires_consent?: boolean;
  id: string;
  type: "image";
}

export interface MailMessageAttachment {
  id: string;
  name: string;
  type: string | null;
  size: number;
  is_inline: boolean;
  available: boolean;
  inline_data_url: string | null;
}

export interface CanvasMessageAttachment {
  name: string;
  type?: string | null;
  size: number | null;
  url: string;
}

export interface MessageDetail {
  title: string;
  source_label: string;
  occurred_at: string | null;
  body: string;
  body_html: string | null;
  format: "html" | "text";
  pending_body_sync: boolean;
  attachments: Array<MailMessageAttachment | CanvasMessageAttachment>;
  resources: MessageResource[];
  url: string | null;
  is_unread: boolean;
}

export interface MailAttachmentActionResult {
  source_id: string;
  attachment_id: string;
  status: "opened" | "revealed";
}

export interface MessageMarkReadPayload extends Record<string, unknown> {
  kind: MessageFilter;
  ids?: string[];
  all?: boolean;
  query?: string;
}

export interface MaterialNode {
  id: string;
  kind: "root" | "term" | "course" | "category" | "folder" | "file";
  name: string;
  children?: MaterialNode[];
  source_id?: string;
  course_id?: string;
  category?: string;
  manual_override?: boolean;
  size?: number | null;
  updated_at?: string | null;
  download_status?: "pending" | "downloaded" | "failed" | "cloud_only";
  markdown_ready?: boolean;
  can_open?: boolean;
  can_preview?: boolean;
  local_path?: string | null;
  cloud_path?: string | null;
  cloud_status?: "cloud" | null;
  cloud_ready?: boolean;
}

export interface SpreadsheetCellPreview {
  display: string;
  kind: "text" | "number" | "formula";
  formula?: string;
  calculated?: boolean;
  style: {
    color: string;
    background: string;
    bold: boolean;
    italic: boolean;
    indent: number;
    align: "left" | "center" | "right";
    rule: "" | "thin" | "double";
  };
}
export interface SpreadsheetChartPreview {
  type: "bar" | "line" | "pie";
  title: string;
  labels: string[];
  series: { name: string; values: number[] }[];
}
export interface SpreadsheetSheetPreview {
  name: string;
  rows: string[][];
  cells?: SpreadsheetCellPreview[][];
  row_count: number;
  column_count: number;
  truncated: boolean;
  column_widths?: number[];
  frozen_rows?: number;
  frozen_columns?: number;
  charts?: SpreadsheetChartPreview[];
}

export type MaterialPreview =
  | {
      kind: "spreadsheet";
      name: string;
      format: "xlsx";
      sheets: SpreadsheetSheetPreview[];
      note?: string;
    }
  | {
      kind: "office";
      name: string;
      format: "docx" | "pptx";
      data_url: string;
      note?: string;
    }
  | { kind: "text"; name: string; text: string }
  | { kind: "image"; name: string; data_url: string }
  | {
      kind: "pdf";
      name: string;
      data_url: string;
      search_pages?: { page: number; text: string }[];
      search_note?: string;
    };

export interface MaterialTree {
  root: MaterialNode;
  categories: Array<{ id: string; label: string }>;
  download_statuses: string[];
}

export interface OverviewData {
  courses: number;
  upcoming_deadlines: number;
  unread_emails: number;
  deadlines: Deadline[];
  messages: MessageItem[];
}

export interface SyncStatus {
  status: "idle" | "syncing";
  last_success_at: string | null;
  last_canvas_success_at?: string | null;
  last_run_status: string | null;
  last_run_at: string | null;
  last_run_id?: number | null;
  operation_id?: string | null;
  operation_status?:
    | "accepted"
    | "running"
    | "success"
    | "partial"
    | "failed"
    | "unknown"
    | null;
}

export interface SettingsStatus {
  canvas_skipped_course_ids?: string[];
  mail_block_external_resources?: boolean;
  ai_chat_font_size?: "small" | "standard" | "large";
  unified_keychain?: {
    supported: boolean;
    state:
      | "not_initialized"
      | "ready"
      | "locked"
      | "migration_required"
      | "platform_store";
    message: string;
    pending: number;
  };
  asr_endpoint?: string;
  asr_model?: string;
  asr_key_saved?: boolean;
  asr_provider?: "siliconflow" | "sjtu";
  recording_asr_enabled?: boolean;
  recording_asr_paused?: boolean;
  recording_asr_scope?: string;
  material_scope?: string;
  material_terms?: { id: string; name: string }[];
  original_policy?: "knowledge" | "cloud" | "local";
  course_markdown_enabled: boolean;
  current_term_md_enabled?: boolean;
  course_markdown_daily_calls: number;
  archive_root_ready: boolean;
  archive_root: string;
  credential_storage_name: string;
  auto_download_current_term: boolean;
  organize_by_category: boolean;
  mail_account: string;
  canvas_token_saved: boolean;
  mail_password_saved: boolean;
  cloud_token_saved: boolean;
  credential_status_error: string | null;
  ai_enabled: boolean;
  ai_base_url: string;
  ai_model: string;
  ai_key_saved: boolean;
  ai_chat_send_shortcut: AIChatSendShortcut;
  ai_reply_language: AIReplyLanguage;
  ai_attachment_context_budget: AIAttachmentContextBudget;
  ai_auto_open_activity: boolean;
  ai_code_line_numbers: boolean;
  theme_mode: ThemeMode;
}

export interface CourseWikiTopic {
  id: string;
  title: string;
  aliases?: string[];
  source_ids?: string[];
}

export type UserMemoryDomain =
  | "library"
  | "study"
  | "interaction"
  | "productivity";
export interface UserMemoryItem {
  domain: UserMemoryDomain;
  key: string;
  value: string;
  source: "user_explicit" | "verified_behavior";
  confidence: number;
  version: number;
  updated_at: number;
  expires_at: number;
  enabled?: boolean;
}
export interface UserMemoryStatus {
  enabled: boolean;
  domain_enabled: Record<UserMemoryDomain, boolean>;
  items: UserMemoryItem[];
  total: number;
  schema_version: number;
}
export interface CourseWikiProfileContact {
  role: string;
  name: string;
  emails: string[];
  office?: string;
  office_hours?: string;
}
export interface CourseWikiProfileRule {
  category: string;
  category_label: string;
  summary: string;
}
export interface CourseWikiProfile {
  contract?: string;
  course_key?: string;
  contacts: CourseWikiProfileContact[];
  classrooms: string[];
  schedule_and_location: string[];
  grading: string[];
  rules: CourseWikiProfileRule[];
  course_info?: Record<string, string>;
  sources_scanned_count?: number;
}
export interface CourseWikiCourse {
  id: string;
  term: string;
  course: string;
  term_id: string;
  course_id: string;
  status: string;
  page_id: string | null;
  profile_ref?: string;
  profile?: CourseWikiProfile;
  topics: CourseWikiTopic[];
  fallback_reason?: string;
  document_count: number;
  compiled_count: number;
  published_count: number;
  coverage: string;
  error?: string;
  more_topics?: boolean;
  total_topics?: number;
}
export interface CourseWikiDirectory {
  items: CourseWikiCourse[];
  count: number;
  next_offset: number | null;
  issues: string[];
  catalog_complete: boolean;
  truncated: boolean;
}
export interface CourseWikiPage {
  id: string;
  title: string;
  text: string;
  offset: number;
  next_offset: number | null;
  total_chars: number;
  source_ids: string[];
  citation: string;
  term_id: string;
  course_id: string;
  status: string;
  topics?: CourseWikiTopic[];
  truncated: boolean;
  content_sha256?: string;
}
export interface CourseWikiQuery {
  scope?: "current_term" | "all";
  include_topics?: "all";
  query?: string;
  page_id?: string;
  term_id?: string;
  course_id?: string;
  offset?: number;
  limit?: number;
  max_chars?: number;
}

export interface CourseWikiStatus {
  reviewed_sources?: number;
  completed_batches?: number;
  total_batches?: number;
  current_course?: string | null;
  current_batch?: number | null;
  next_retry_at?: string | null;
  status: string;
  built: number;
  cached: number;
  failed: number;
  total_courses?: number;
  published_courses?: number;
  completed_courses?: number;
  partial_courses?: number;
  total_sources?: number;
  covered_sources?: number;
  pending_sources?: number;
  catalog_complete?: boolean;
  issues?: string[];
  error?: string;
}

export interface CourseMarkdownStatus {
  active?: boolean;
  stage?: string;
  progress_semantics?: string;
  wiki?: CourseWikiStatus;
  text_ready?: number;
  enabled: boolean;
  status: string;
  output_root: string;
  daily_limit: number;
  calls_today: number;
  total: number;
  completed: number;
  pending: number;
  failed: number;
  issues: string[];
  issue_items?: CourseSyncIssue[];
}
export interface CourseSyncIssue {
  retryable?: boolean;
  source_id: string;
  name: string;
  course: string;
  status: string;
  reason: string;
  advice: string;
  text_ready: boolean;
  last_recovery?: CourseRecoveryProgress;
}

export interface CourseRecoveryProgress {
  request_id?: string;
  strategy?: string;
  fallback_reason?: string;
  fallback_error?: string;
  outcome?: string;
  status: string;
  action: string;
  phase?: string;
  error?: string;
  calls?: number;
  max_calls?: number;
  attempt?: number;
  completed_pages?: number;
  total_pages?: number;
  current_page?: number;
  model?: string;
  started_at?: string;
  updated_at?: string;
  steps?: {
    phase: string;
    at: string;
    current_page?: number;
    calls?: number;
  }[];
}

export interface MarkdownProgressGroup {
  total: number;
  completed: number;
  pending: number;
  failed: number;
  unavailable?: number;
  ai_completed: number;
  ai_failed: number;
  ai_retrying?: number;
  issues: { name: string; code: string }[];
  truncated: boolean;
  tracked?: {
    total: number;
    completed: number;
    pending: number;
    failed: number;
    ai_completed: number;
    ai_failed: number;
    ai_retrying?: number;
    issues?: { name: string; code: string }[];
  };
  inventory?: {
    downloaded_records: number;
    local_originals: number;
    supported: number;
    unsupported_local: number;
    untracked_local: number;
    untracked_supported: number;
    missing_local: number;
    registered: number;
    unregistered: number;
    truncated: boolean;
    database_total?: number;
    not_downloaded?: number;
    markdown_only?: number;
  };
}

export interface MaterialSyncState {
  id: string;
  name: string;
  original_status: "local" | "cached" | "cloud" | "available" | "unverified";
  md_status:
    | "ready"
    | "pending"
    | "blocked"
    | "failed"
    | "unsupported"
    | "unverified";
  failure_code: string | null;
  wake_on: string[];
}

export interface MarkdownSyncProgressState {
  current_term_md?: {
    material_states?: MaterialSyncState[];
    material_states_total?: number;
    enabled: boolean;
    scope?: string;
    original_policy?: "knowledge" | "cloud" | "local";
    issues?: string[];
    status: string;
    total: number;
    existing: number;
    completed: number;
    pending: number;
    failed: number;
    original_only?: number;
    current_file?: string | null;
  } | null;
  recoveries?: CourseSyncIssue[];
  courses: MarkdownProgressGroup;
  transcripts: MarkdownProgressGroup;
  automatic: boolean;
  ai_ready: boolean;
  ai_model: string;
  current: {
    status: string | null;
    phase: string | null;
    current_file: string | null;
  };
  updated_at: string;
}

export type KnowledgeCompilerMode = "foundation" | "full" | "documents";
export type KnowledgeCompilerStatus =
  | "idle"
  | "running"
  | "completed"
  | "completed_with_warnings"
  | "cancelled"
  | "interrupted"
  | "failed";

export interface KnowledgeCompilerInspection {
  source_name: string;
  markdown_files: number;
  document_files?: number;
  total_bytes: number;
  image_references: number;
  courses: string[];
  truncated_courses: boolean;
}

export interface KnowledgeCompilerTask {
  status: KnowledgeCompilerStatus;
  task_id: string | null;
  source_name: string | null;
  target_name: string | null;
  mode: KnowledgeCompilerMode | null;
  phase_index: number;
  total_phases: number;
  current_phase: {
    id: string;
    label: string;
    model: string;
  } | null;
  progress: {
    done: number;
    total: number;
    current_file: string | null;
  };
  counts: {
    markdown_files: number;
    processed_files: number;
    generated_notes: number;
    warnings: number;
  };
  warnings: string[];
  events: Array<{
    time: string;
    level: "info" | "success" | "warning" | "error";
    message: string;
  }>;
  error: string | null;
  started_at: string | null;
  updated_at: string | null;
  finished_at: string | null;
}

export interface LocalProject {
  id: string;
  name: string;
  source_root: string;
  target_root: string;
  markdown_files: number;
  total_bytes: number;
  image_references: number;
  courses: string[];
  truncated_courses: boolean;
  available: boolean;
  issue: string | null;
  compile_status: KnowledgeCompilerStatus;
  phase_index: number;
  total_phases: number;
  last_compiled_at: string | null;
  compile_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface LocalProjectList {
  items: LocalProject[];
}

export interface MaterialMoveResult {
  source_id: string;
  status: "saved" | "moved" | "unchanged";
  local_path: string | null;
}

export interface ArchiveActionResult {
  knowledge_migrated?: number;
  knowledge_issues?: string[];
  wiki_paths_updated?: number;
  classified: number;
  reused: number;
  fallback: number;
  moved: number;
  unchanged: number;
  failed: number;
}

export type AssignmentCategory =
  | "all"
  | "today"
  | "upcoming"
  | "overdue"
  | "missing"
  | "unsubmitted"
  | "submitted"
  | "pending_review"
  | "graded";

export type NativeSubmissionType =
  | "online_text_entry"
  | "online_url"
  | "online_upload";

export interface AssignmentSubmission {
  id: number | string | null;
  workflow_state: string;
  submission_type: string | null;
  submitted_at: string | null;
  attempt: number | null;
  missing: boolean;
  late: boolean;
  score: number | null;
  grade: string | null;
  attachments: Array<{ id: number | string | null; name: string }>;
}

export interface AssignmentItem {
  course_id: string;
  course_name: string;
  id: string;
  name: string;
  description: string;
  due_at: string | null;
  unlock_at: string | null;
  lock_at: string | null;
  points_possible: number | null;
  html_url: string | null;
  submission_types: string[];
  submission: AssignmentSubmission | null;
  can_submit: boolean;
  requires_external_submission: boolean;
  categories: AssignmentCategory[];
}

export interface SubmissionResult {
  /** 隔离HTML仿真结果；正常Canvas响应没有此标记。 */
  preview?: boolean;
  verified: boolean;
  status: string;
  message: string | null;
  submission_type: string | null;
  submission_id: number | string | null;
  submitted_at: string | null;
  attempt: number | null;
  attachments: Array<{ id: number | string | null; name: string }>;
  workflow_state: string | null;
}

export interface PickedLocalFile {
  cancelled: boolean;
  path?: string;
  name?: string;
  size?: number;
}

export interface PanItem {
  remote_path: string;
  name: string;
  is_directory: boolean;
  size: number | null;
  modified_at: string | null;
}

export interface PanPage {
  remote_path: string;
  page: number;
  page_size: number;
  total: number;
  has_more: boolean;
  items: PanItem[];
}

export interface DriveSpace {
  capacity: number | null;
  used: number | null;
  available: number | null;
  has_personal_space: boolean;
}

export interface DriveItem {
  path: string[];
  name: string;
  is_directory: boolean;
  size: number | null;
  content_type: string | null;
  created_at: string | null;
  modified_at: string | null;
}

export type DriveSortField = "name" | "modified" | "size";
export type DriveSortOrder = "asc" | "desc";

export interface DrivePage {
  path: string[];
  page: number;
  page_size: number;
  total: number;
  pages: number;
  folder_count: number;
  file_count: number;
  truncated: boolean;
  query: string;
  sort: { by: DriveSortField; order: DriveSortOrder };
  items: DriveItem[];
}

export interface DriveEntryRef {
  path: string[];
  is_directory: boolean;
}

export interface DriveBatchFailure {
  path: string[];
  name: string;
  code: string;
  message: string;
}

export interface DriveBatchResult {
  done: string[][];
  failed: DriveBatchFailure[];
}

export interface DriveLocalFile {
  path: string;
  name: string;
  size: number;
  too_large: boolean;
  relative_dir: string[];
}

export interface DriveLocalPick {
  cancelled: boolean;
  folder?: string;
  files: DriveLocalFile[];
  skipped_count?: number;
}

export interface DriveUploadResult {
  transfer_id: string;
  item: DriveItem;
}

export interface DriveDownloadResult {
  status: "downloaded" | "cancelled";
  transfer_id?: string;
  name?: string;
  size?: number;
}

export type DriveTransferStatus =
  | "running"
  | "done"
  | "failed"
  | "cancelled"
  | "conflict";

export interface DriveTransfer {
  id: string;
  kind: "upload" | "download";
  name: string;
  total: number | null;
  done: number;
  status: DriveTransferStatus;
  message: string | null;
}

export type DriveConflictStrategy = "ask" | "overwrite" | "rename";

export interface BackupCounts {
  canvas: number;
  mail: number;
  ready: number;
  cloud_only: number;
  missing_local: number;
  total: number;
}

export interface BackupProgress {
  done: number;
  total: number;
  current_name: string | null;
  files?: { completed: number; pending: number; failed: number };
}

export interface BackupFailure {
  source: string;
  name: string;
  remote_path: string;
  error: string;
}

export interface BackupResult {
  started_at?: string | null;
  finished_at?: string | null;
  uploaded?: number;
  skipped_existing?: number;
  skipped_missing_local?: number;
  skipped_changed?: number;
  local_removed?: number;
  failed?: number;
  failures?: BackupFailure[];
}

export interface BackupStatus {
  status: "idle" | "running" | "finished";
  available: boolean;
  availability_message: string | null;
  counts: BackupCounts;
  progress: BackupProgress | null;
  last_result: BackupResult | null;
}

export interface BackupStartResult {
  status: "started" | "already_running";
}

export interface BackupTokenResult {
  configured: boolean;
}

export interface ArchiveEntry {
  id: string;
  filename: string;
  original_abs_path: string | null;
  archive_root_snapshot: string | null;
  relative_path: string | null;
  restore_capability:
    | "original_path"
    | "choose_location"
    | "managed_location"
    | string;
  source_kind: string;
  status: string;
  last_error: string | null;
  retry_count: number;
  created_at: string | null;
  updated_at: string | null;
  versions?: ArchiveVersion[];
}

export interface ArchiveListItem extends ArchiveEntry {
  entry_status: string;
  size_bytes: number | null;
  cloud_path: string[] | null;
  archived_at: string | null;
  sha256: string | null;
  version_status: string;
  current_version_id: string | null;
  current_version_number: number | null;
}

export interface ArchiveVersion {
  id: string;
  version_number: number;
  size: number;
  file_type: string | null;
  mtime_ns: number;
  archived_at: string | null;
  sha256: string;
  cloud_remote_id: string | null;
  cloud_remote_path: string[] | null;
  cloud_etag: string | null;
  status: string;
  last_error: string | null;
  retry_count: number;
}

export interface ArchiveListResult {
  items: ArchiveListItem[];
  limit: number;
  offset: number;
  total?: number;
  next_cursor?: string | null;
  has_more?: boolean;
}

export interface ArchiveJob {
  id: string;
  idempotency_key: string;
  kind: "archive" | "restore" | string;
  entry_id: string | null;
  version_id: string | null;
  status: string;
  bytes_total: number;
  bytes_done: number;
  conflict_policy: ArchiveConflictPolicy | null;
  last_error: string | null;
  attempt_count: number;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  retryable?: boolean;
  deduplicated?: boolean;
  reconciled?: boolean;
  in_progress?: boolean;
  target?: string;
  target_filename?: string | null;
  comparison?: {
    existing: ArchiveFileSignature | null;
    expected: ArchiveFileSignature;
  };
}

export interface ArchiveJobEvent {
  id: string;
  job_id: string;
  event_type: string;
  status: string;
  message: string | null;
  details: Record<string, unknown>;
  bytes_done: number;
  bytes_total: number;
  created_at: string | null;
}

export type ArchiveConflictPolicy =
  | "skip"
  | "save_as"
  | "overwrite"
  | "compare";

export interface ArchiveFileSignature {
  kind?: string;
  size: number | null;
  mtime_ns: number | null;
  sha256: string | null;
}

export interface ArchiveAuthorizedRoot {
  id: string;
  path: string;
  source: string;
}

export interface RestorePlan {
  job: ArchiveJob;
  target: string;
  missing_directories: string[];
  existing: ArchiveFileSignature | null;
  comparison: {
    size_matches: boolean;
    mtime_matches: boolean;
    hash_matches: boolean;
  } | null;
  expected: ArchiveFileSignature;
  requires_directory_confirmation: boolean;
}

export interface CourseCapabilities {
  course_id: string;
  course_name?: string;
  roles: string[];
  role_source: string;
  can_view_calendar: boolean;
  can_view_members: boolean;
  can_view_submissions: boolean;
  can_manage_grades: boolean;
  can_comment_submissions: boolean;
}

export interface FeatureCapability {
  capability?: string;
  available: boolean;
  status?: string;
  reason?: string | null;
}

export interface AppCapabilities {
  courses: { items: CourseCapabilities[] } | CourseCapabilities;
  media: Record<string, FeatureCapability>;
  update: { check_only: boolean; automatic_install: boolean };
  mcp: { transport: string; read_only: boolean };
}

export interface CalendarEventDto extends Record<string, unknown> {
  id?: string | number;
  title?: string;
  start_at?: string | null;
  end_at?: string | null;
  context_name?: string;
  context_code?: string;
  workflow_state?: string;
  assignment?: Record<string, unknown>;
}

export interface CalendarResult {
  month_start: string;
  month_end: string;
  month_events: CalendarEventDto[];
  upcoming_start: string;
  upcoming_end: string;
  upcoming_events: CalendarEventDto[];
}

export type TimetableConnectionState =
  | "loading"
  | "empty"
  | "awaiting_configuration"
  | "connected"
  | "ready"
  | "local"
  | "offline";

export interface TimetableStatus {
  state: TimetableConnectionState;
  provider: string;
  lastSyncedAt: string | null;
  message: string | null;
  supportsOAuth: boolean;
  hasLocalData: boolean;
}

export interface TimetableEvent {
  id: string;
  title: string;
  courseName: string;
  startAt: string;
  endAt: string | null;
  location: string | null;
  periodLabel: string | null;
  eventType: "course";
  source: string;
  canonicalCourseId: string | null;
}

export interface TimetableSchedule {
  events: TimetableEvent[];
}

export interface TimetablePreviewCourse {
  id?: string;
  name: string;
  location?: string | null;
  sessions?: number;
}

export interface TimetableImportPreview {
  previewId: string;
  format: "json" | "ics" | string;
  courses: number | Array<string | TimetablePreviewCourse>;
  sessions: number;
  warnings: string[];
}

export interface TimetableImportCommit {
  status: string;
  importedCourses: number;
  importedSessions: number;
  updatedSessions: number;
  deletedCourses?: number;
  deletedSessions?: number;
}

export interface GradebookAssignmentDto extends Record<string, unknown> {
  id: string | number;
  name?: string;
  points_possible?: number | null;
}

export interface GradebookStudentDto extends Record<string, unknown> {
  id: string | number;
  name?: string;
  login_id?: string | null;
}

export interface GradebookSubmissionDto extends Record<string, unknown> {
  assignment_id?: string | number;
  score?: number | null;
  grade?: string | null;
  workflow_state?: string;
  late?: boolean;
  missing?: boolean;
}

export interface GradebookSubmissionGroupDto extends Record<string, unknown> {
  user_id?: string | number;
  submissions?: GradebookSubmissionDto[];
}

export interface GradebookRowDto extends Record<string, unknown> {
  user_id: string | number;
  name?: string;
  login_id?: string | null;
  grades?: Record<string, string>;
}

export interface GradebookResult {
  course_id: string;
  assignments: GradebookAssignmentDto[];
  students: GradebookStudentDto[];
  submissions: GradebookSubmissionGroupDto[];
  rows: GradebookRowDto[];
  statistics: Record<string, unknown>;
}

export interface RosterMemberDto extends Record<string, unknown> {
  id: string | number;
  name?: string;
  sortable_name?: string | null;
  login_id?: string | null;
  email?: string | null;
  created_at?: string | null;
  academic_roles?: string[];
  enrollments?: Array<Record<string, unknown>>;
}

export interface RosterResult {
  items: RosterMemberDto[];
}

export interface GradingAttachmentDto extends Record<string, unknown> {
  id?: string | number;
  display_name?: string;
  filename?: string;
  size?: number | null;
  source_id?: string;
}

export interface GradingCommentDto extends Record<string, unknown> {
  id?: string | number;
  author_name?: string;
  author?: { display_name?: string };
  comment?: string;
  text_comment?: string;
  created_at?: string | null;
}

export interface GradingSubmissionDto extends Record<string, unknown> {
  id?: string | number;
  user_id?: string | number;
  user?: Record<string, unknown>;
  submitted_at?: string | null;
  workflow_state?: string;
  late?: boolean;
  missing?: boolean;
  score?: number | null;
  grade?: string | null;
  attempt?: number | null;
  body?: string | null;
  attachments?: GradingAttachmentDto[];
  submission_comments?: GradingCommentDto[];
}

export interface GradingResult {
  items: GradingSubmissionDto[];
}

export interface ExportResult {
  filename: string;
  content_type: string;
  row_count: number;
  status: string;
  reveal_token: string;
}

export interface GradingUpdateResult {
  submission: GradingSubmissionDto;
  grade_verified: boolean;
  comment_verified: boolean;
  recovered_after_uncertain_write: boolean;
}

export interface MediaActionDescriptor {
  available: boolean;
  status?: string;
  transport: string;
  action: string;
  source_id: string;
  media_kind?: string;
  content_type?: string | null;
  name?: string;
  download_name?: string;
  url?: string;
  urls?: string[];
}

export interface CourseMediaItemDto extends Record<string, unknown> {
  source_id: string;
  name: string;
  media_kind: "video" | "audio";
  content_type?: string | null;
  size?: number | null;
  source?: "canvas" | "video_space" | "legacy";
  course_name?: string;
  teaching_class?: string | null;
  week_number?: number | null;
  weekday?: number | null;
  weekday_label?: string | null;
  lesson_number?: number | null;
  recorded_at?: string | null;
  ended_at?: string | null;
  classroom?: string | null;
  duration?: number | null;
  downloadable?: boolean;
  supports_subtitle?: boolean;
  supports_slides_pdf?: boolean;
  playback: MediaActionDescriptor;
  subtitles?: Array<Record<string, unknown>>;
}

export interface CourseMediaResult {
  items: CourseMediaItemDto[];
  subtitles: Array<Record<string, unknown>>;
  unmatched_subtitles: Array<Record<string, unknown>>;
  counts: { video: number; audio: number; subtitle: number };
  warning?: string;
}

export interface MediaPreviewResult extends Record<string, unknown> {
  kind: string;
  name?: string;
  text?: string;
  data_url?: string;
}

export interface AppInstallationStatus {
  phase: string;
  message: string;
  delivery_mode?: "windows_manual" | "automatic";
  package_path?: string;
  file_name?: string;
  version?: string;
  received?: number;
  total?: number;
}

export interface UpdateCheckResult extends Record<string, unknown> {
  discovery?: {
    checked_at: string | null;
    last_success_at: string | null;
    next_check_at: string | null;
    cached: boolean;
    stale: boolean;
    error: { code: string; message: string; retryable: boolean } | null;
  };
  installation?: AppInstallationStatus;
  current_version: string;
  latest_version: string;
  update_available: boolean;
  automatic_install: boolean;
  delivery_mode?: "windows_manual" | "automatic";
  download_available?: boolean;
  release?: { page_url?: string; notes?: string; published_at?: string | null };
  download_plan?: {
    asset_name: string;
    download_url: string;
    size: number;
    sha256?: string | null;
    release_page_url: string;
    requires_sha256_verification: boolean;
  } | null;
}

export interface McpConfig {
  transport: "stdio";
  command: string;
  args: string[];
  read_only: boolean;
}

export type TranscriptJobStatus =
  | "unsaved"
  | "queued"
  | "fetching"
  | "saved"
  | "waiting_remote"
  | "waiting_for_ai"
  | "organizing"
  | "completed"
  | "completed_with_warnings"
  | "partial"
  | "failed"
  | "interrupted"
  | "cancelled";

/**
 * Overall per-recording state reported as `processing_state` by the
 * learning-segments payload. Values are listed in backend evaluation priority
 * order (first matching rule wins):
 *
 * - `not_started`: no job and no stored subtitle.
 * - `cancelled`: cancelled; overrides a stale active/organizing status.
 * - `processing`: queued / fetching / saved / organizing.
 * - `waiting_source`: no validated subtitle yet (remote generating or paused).
 * - `ai_unconfigured`: waiting for AI, or the stored draft was made without AI.
 * - `completed`: V1 clean and verified Phase1 quality passed.
 * - `finished_needs_review`: V1 clean, schema-valid Phase1 with only content
 *   uncertainty; finished, never re-run automatically.
 * - `recovering`: technical failure with a real pending automatic retry
 *   (`retry_after` is the scheduled time).
 * - `recovery_exhausted`: auto-recoverable technical failure whose automatic
 *   retry budget is used up; manual `retryable` may still apply.
 * - `failed`: technical failure that automatic recovery never applies to.
 *
 * Only `completed` / `finished_needs_review` imply `processing_done`; only
 * `recovering` implies `auto_retryable`. The field is optional so older
 * responses without it can fall back to the legacy boolean fields.
 */
export type TranscriptProcessingState =
  | "not_started"
  | "cancelled"
  | "processing"
  | "waiting_source"
  | "ai_unconfigured"
  | "completed"
  | "finished_needs_review"
  | "recovering"
  | "recovery_exhausted"
  | "failed";

export type Phase1PipelineStatus =
  | "completed"
  | "completed_with_warnings"
  | "partial"
  | "failed";

export interface Phase1QualityReport {
  score: number;
  passed: boolean;
  metrics: Record<string, number>;
  warnings: string[];
  schema_pass: boolean;
  critic_pass_rate: number;
  uncertain_rate: number;
  numeric_change_count: number;
  unsupported_change_count: number;
  status: Phase1PipelineStatus;
}

export interface TranscriptJob {
  lesson_notes_status?: "pending" | "completed" | "user_modified";
  id: string;
  batch_id: string;
  source_id: string;
  title: string;
  status: TranscriptJobStatus;
  stage: string;
  progress: number;
  attempts: number;
  message?: string | null;
  error?: string | null;
  error_code?: string | null;
  error_message?: string | null;
  retryable?: boolean;
  retry_after?: string | null;
  updated_at?: string | null;
  reused?: boolean;
  phase1_status?: Phase1PipelineStatus | null;
  pipeline_status?: Phase1PipelineStatus | null;
  quality?: Phase1QualityReport | null;
  phase1_reused?: boolean;
  phase1_warning?: string | null;
  partial_warning?: boolean;
  review_status?: "running" | "completed" | "needs_review" | "failed" | null;
  review_completed?: number;
  review_total?: number;
  /** Recoverable failure whose automatic retry budget is used up. */
  auto_retry_exhausted?: boolean;
}

export interface TranscriptBatch {
  id: string;
  course_id: string;
  course_name: string;
  status: TranscriptJobStatus;
  progress: number;
  created_at: string;
  updated_at: string;
  jobs: TranscriptJob[];
}

export interface TranscriptArtifact {
  id: string;
  kind:
    | "raw_vtt"
    | "cues"
    | "cleaned"
    | "summary_json"
    | "summary"
    | "lesson"
    | "lesson_summary"
    | "original";
  label: string;
  content_type: string;
}

export interface TranscriptArtifactContent {
  id: string;
  kind: TranscriptArtifact["kind"];
  content: string;
}

export type Phase1ArtifactKind =
  | "semantic_chunks"
  | "corrected_json"
  | "corrected"
  | "correction_diff"
  | "uncertain"
  | "quality"
  | "course_memory_version"
  | "pipeline_events"
  | "training_examples";

export type Phase1ArtifactContentType =
  | "application/json"
  | "application/x-ndjson"
  | "text/markdown";

export interface Phase1ArtifactItem {
  id: string | null;
  kind: Phase1ArtifactKind;
  label: string;
  content_type: Phase1ArtifactContentType;
  available: boolean;
  version: "v2";
  size?: number;
  sha256?: string;
}

export interface Phase1ArtifactList {
  available: boolean;
  status: Phase1PipelineStatus | null;
  pipeline_status: Phase1PipelineStatus | null;
  quality: Phase1QualityReport | null;
  warnings: string[];
  items: Phase1ArtifactItem[];
}

export interface Phase1ArtifactRead {
  id: string;
  kind: Phase1ArtifactKind;
  content: string;
  version: "v2";
  content_type: Phase1ArtifactContentType;
  size: number;
  sha256: string;
  data?: Record<string, unknown> | unknown[];
}

export interface Phase1CorrectionChange {
  original: string;
  corrected: string;
  type: string;
  confidence: number;
  reason: string;
  start: number;
  end: number;
  cue_ids: string[];
  evidence: string[];
}

export interface Phase1TermCandidate {
  original: string;
  canonical: string;
  category: string;
  confidence: number;
  source: string;
  cue_ids: string[];
  evidence: string[];
}

export interface Phase1UncertainSpan {
  text: string;
  candidates: Phase1TermCandidate[];
  confidence: number;
  start: number;
  end: number;
  cue_ids: string[];
}

export interface RecordingASRJob {
  source_id: string;
  provider?: "siliconflow" | "sjtu";
  remote_task_id?: string | null;
  next_poll_at?: number | string | null;
  needs_check?: boolean;
  title?: string;
  course_name?: string;
  status: string;
  error?: string | null;
  status_label?: string;
  chunks_completed?: number;
  chunks_total?: number;
  attempts?: number;
  retryable?: boolean;
}
export interface RecordingASRStatus {
  provider?: "siliconflow" | "sjtu";
  state?: string;
  error?: string | null;
  account_blocked?: boolean;
  draining?: boolean;
  safe_to_exit?: boolean;
  drain_error?: string | null;
  enabled: boolean;
  paused: boolean;
  busy?: boolean;
  in_flight?: number;
  scanning?: boolean;
  status?: string;
  scope?: string;
  counts?: Record<string, number>;
  coverage?: {
    scope_error?: string;
    status: string;
    total_courses: number | null;
    scanned_courses: number;
    missing_sources: number;
    inaccessible_courses: Array<{
      course_id: string;
      course_name: string;
      reason: string;
    }>;
  };
}
export interface RecordingASRJobs {
  items: Array<RecordingASRJob>;
  total?: number;
  truncated?: boolean;
}
export interface AIConfigChange {
  proposal_id: string;
  target: string;
  title: string;
  changes: Record<string, string | boolean | string[]>;
  before: Record<string, string | boolean | string[]>;
  status:
    | "pending"
    | "applied"
    | "rejected"
    | "expired"
    | "conflict"
    | "applying"
    | "failed";
  has_credential: boolean;
  error: string;
}

export interface DriveShare {
  id: string;
  name: string;
  url: string;
  expires_at: string;
  created_at: string;
  permanent: boolean;
  disabled: boolean;
  extraction_code: string;
  verified?: boolean;
  verification_pending?: boolean;
}
export interface DriveSharePage {
  items: DriveShare[];
  total: number;
  page: number;
  page_size: number;
}

export interface KnowledgeCloudBackupLocalSummary {
  total_files: number;
  markdown_files: number;
  wiki_files: number;
  system_files: number;
  estimated_bytes: number;
}

export interface KnowledgeCloudBackupRemoteItem {
  name: string;
  path: string[];
  size: number | null;
  created_at: string | null;
  modified_at: string | null;
}

export interface KnowledgeCloudBackupJobResult {
  remote_path: string[];
  file_name: string;
  size: number;
  file_count: number;
  raw_bytes: number;
  sha256: string;
  finished_at: string;
}

export interface KnowledgeCloudRestoreJobResult {
  backup_name: string;
  restored_files: number;
  unchanged_files: number;
  conflicted_files: number;
  preserved_local_files: number;
  conflict_backup_relpath: string | null;
  finished_at: string;
}

export type KnowledgeCloudJobStatus =
  | "idle"
  | "running"
  | "completed"
  | "failed";

export interface KnowledgeCloudJobState<TResult = unknown> {
  status: KnowledgeCloudJobStatus;
  phase: string;
  message: string | null;
  done: number;
  total: number;
  current_file: string | null;
  started_at: string | null;
  finished_at: string | null;
  result: TResult | null;
  error: string | null;
}

export interface KnowledgeCloudBackupStatus {
  available: boolean;
  availability_message: string | null;
  remote_folder: string;
  local_root_name: string;
  local_exists: boolean;
  local_summary: KnowledgeCloudBackupLocalSummary;
  remote_backups: KnowledgeCloudBackupRemoteItem[];
  backup_job: KnowledgeCloudJobState<KnowledgeCloudBackupJobResult>;
  restore_job: KnowledgeCloudJobState<KnowledgeCloudRestoreJobResult>;
}
