import {
  ArrowDown,
  ArrowUp,
  PanelLeftOpen,
  PanelRightOpen,
} from "lucide-react";
import {
  AnimatePresence,
  motion,
  useIsPresent,
  useReducedMotion,
} from "motion/react";
import {
  type DragEvent as ReactDragEvent,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import aiAgentLogo from "@/assets/ai-agent-logo.png";
import aiChatNewIllustration from "@/assets/empty-states/ai-chat-new.webp";
import { AIChatComposer } from "@/components/AIChatComposer";
import { AIChatMessageBubble } from "@/components/AIChatMessageBubble";
import { AIChatOperationReceipts } from "@/components/AIChatOperationReceipts";
import {
  AIConfigChangeCard,
  configChangeIds,
} from "@/components/AIConfigChangeCard";
import { InlineAgentExecution } from "@/components/AIExecutionCard";
import {
  AIWorkspaceNavigation,
  type AIWorkspacePage,
} from "@/components/AIWorkspaceNavigation";
import { AIWorkspacePanel } from "@/components/AIWorkspacePanel";
import { AIWorkspaceSidePanel } from "@/components/AIWorkspaceSidePanel";
import { ContentReveal } from "@/components/ContentReveal";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/Button";
import {
  AIComposerDraftContext,
  composerDrafts,
  draftSession,
} from "@/lib/aiDrafts";
import {
  AI_CHAT_STREAM_EVENT,
  clearAiWorkspace,
  continueAiChatOutput,
  createAiChatSession,
  deleteAiChatSession,
  getAiChatSession,
  getAiChatSessions,
  getAiPresets,
  getAiWorkspaceStatus,
  getSettings,
  ingestAiAttachment,
  maskAiConfigInput,
  openExternal,
  pickAiAttachment,
  pickAiWorkspace,
  resumeAiChatMessageTask,
  revealAiAttachment,
  sendAiChatMessage,
  steerAiChatTask,
} from "@/lib/api";
import {
  readCampusStorage,
  useCampusSidePanel,
  writeCampusStorage,
} from "@/lib/campusSidePanel";
import { SETTINGS_CHANGED_EVENT } from "@/lib/chatDisplay";
import {
  type CompletedResultIssue,
  chatPreferences,
  persistCompletedResultIssues,
  readCompletedResultIssues,
} from "@/lib/chatResultRecovery";
import {
  CHAT_TASK_CHANGED_EVENT,
  clearPersistedChatTask,
  type PendingChatRequest,
  persistChatTask,
  readPersistedChatTask,
  reconcileChatTask,
} from "@/lib/chatTaskRecovery";
import { motionDuration, motionEase } from "@/lib/motion";
import { requestSchoolModelSetup } from "@/lib/schoolModelSetup";
import { mayContainCredential } from "@/lib/sensitiveConfig";
import type {
  AIAgentPreset,
  AIAgentTrace,
  AIChatMessage,
  AIChatPreferences,
  AIChatSendResult,
  AIChatSession,
  AIChatSessionSummary,
  AIExtensionSkill,
  AIManagedAttachment,
  AIModel,
  AIThinkingDepth,
  AIWorkspaceStatus,
} from "@/lib/types";
import { useChatMeasure } from "@/lib/useChatMeasure";
import { useChatSessionSnapshots } from "@/lib/useChatSessionSnapshots";
import { useChatSessionTasks } from "@/lib/useChatSessionTasks";
import { useMainSidebar } from "@/lib/useMainSidebar";
import { useResizablePanes } from "@/lib/useResizablePanes";

const NATIVE_FILE_DROP_EVENT = "sjtu-native-file-drop";
const starters = [
  "列出本周所有课程的截止事项，并按紧急程度排序",
  "搜索最近的课程消息，告诉我有哪些需要处理",
  "梳理每门课程的文件，并给出本周复习建议",
];
const models: Array<{
  value: AIModel;
  label: string;
  detail: string;
}> = [
  { value: "auto", label: "自动", detail: "按任务自动匹配模型" },
  { value: "deepseek-chat", label: "DeepSeek Flash", detail: "快速通用对话" },
  {
    value: "deepseek-reasoner",
    label: "DeepSeek Reasoner",
    detail: "复杂推理任务",
  },
  { value: "minimax-m2.7", label: "MiniMax M2.7", detail: "长文本理解" },
  { value: "qwen3.8-27b", label: "Qwen 3.8", detail: "均衡通用能力" },
];
const depths: Array<{
  value: AIThinkingDepth;
  label: string;
  detail: string;
}> = [
  { value: "quick", label: "快速", detail: "更快响应" },
  { value: "standard", label: "标准", detail: "速度与质量平衡" },
  { value: "deep", label: "深度", detail: "更多推理步骤" },
];
const defaultPreferences: AIChatPreferences = {
  ai_chat_send_shortcut: "enter",
  ai_reply_language: "auto",
  ai_attachment_context_budget: "balanced",
  ai_auto_open_activity: false,
  ai_code_line_numbers: false,
};
interface FailedChatRequest {
  request: PendingChatRequest;
  message: string;
  retryable: boolean;
}
const RESUME_RETRY_NOTICE = "暂时无法确认后台任务状态，正在自动重新连接…";
const PENDING_STEERING_PREFIX = "ai-chat-pending-steering:";
const STEERING_RETRY_NOTICE =
  "补充指令暂未确认，已保留；重新连接后将按原标识重试。";
function ResumeDetails({ session }: { session: AIChatSession }) {
  const usage = session.resumable_output_usage;
  const tokens = (value: unknown) =>
    typeof value === "number" && Number.isSafeInteger(value) && value >= 0
      ? String(value)
      : "未知";
  return (
    <div className="ai-resume-details" aria-label="本次续写的范围和用量">
      {session.resumable_output_mode === "plain_text" ? (
        <p>安全范围：仅继续生成纯文本回答，不执行工具或外部操作。</p>
      ) : session.resumable_output_mode === "verified_read_only" ? (
        <p>
          安全范围：只使用已经重新验证的只读中间证据继续生成回答，不重放工具或写入操作。
        </p>
      ) : (
        <p>安全范围：未提供详情，能否继续由服务端再次校验。</p>
      )}
      {usage ? (
        <>
          <p>
            输出用量（tokens）：已用 {tokens(usage.output_charged)} / 上限{" "}
            {tokens(usage.output_limit)}； 未回执预留{" "}
            {usage.output_pending_reserved === null
              ? "未核对 / 已封存"
              : tokens(usage.output_pending_reserved)}
            ； 可用余额 {tokens(usage.output_remaining)}。
          </p>
          <p>
            输入用量（tokens）：已上报 {tokens(usage.input_reported)}；输入估算{" "}
            {tokens(usage.input_estimate)}。
            仅统计已上报的输入，未上报部分未知；不预测下一轮，也不是输入硬上限。
          </p>
        </>
      ) : (
        <p>尚无可核对的用量数据。</p>
      )}
    </div>
  );
}

export function AIChatView({
  onBack,
  onOpenSettings,
  visible = true,
  requestedSession,
  requestRevision = 0,
  onActiveSessionChange,
}: {
  onBack: () => void;
  onOpenSettings?: () => void;
  visible?: boolean;
  requestedSession?: { sessionId: string; revision: number };
  requestRevision?: number;
  onActiveSessionChange?: (sessionId: string | null) => void;
}) {
  const [configPage, setConfigPage] = useState<AIWorkspacePage | null>(null);
  const { conversationRef, readingStyle } = useChatMeasure(true, !configPage);
  const inheritedDrafts = useContext(AIComposerDraftContext);
  const [presets, setPresets] = useState<AIAgentPreset[]>([]);
  const [skills, setSkills] = useState<AIExtensionSkill[]>([]);
  const [selectedSkills, setSelectedSkills] = useState<string[]>([]);
  const skillsBySession = useRef(new Map<string, string[]>());
  const changeSelectedSkills = (ids: string[]) => {
    setSelectedSkills(ids);
    if (activeSessionIdRef.current) {
      skillsBySession.current.set(activeSessionIdRef.current, ids);
      window.localStorage.setItem(
        `ai-chat-skills:${activeSessionIdRef.current}`,
        JSON.stringify(ids),
      );
    }
  };
  const [selectedPresetId, setSelectedPresetId] = useState("");
  const [sessions, setSessions] = useState<AIChatSessionSummary[]>([]);
  const {
    active,
    setActive,
    updateSession,
    mergeSession,
    markTaskCompleted,
    resolveMessageId,
    aliasMessage,
    dropSession,
  } = useChatSessionSnapshots();
  const [draft, setDraft] = useState("");
  const maskingRef = useRef(false);
  const [contextTitle, setContextTitle] = useState<string | null>(null);
  const [model, setModel] = useState<AIModel>("auto");
  const [depth, setDepth] = useState<AIThinkingDepth>("standard");
  const sessionTasks = useChatSessionTasks();
  const activeTask = active ? sessionTasks.tasks.current.get(active.id) : null;
  const busy = Boolean(activeTask || active?.active_task);
  const stopping =
    activeTask?.stopping ?? active?.active_task?.cancel_requested ?? false;
  const runningTaskId = activeTask?.taskId ?? active?.active_task?.id ?? null;
  const runningStartedAt = activeTask?.startedAt ?? null;
  const liveStatus = activeTask?.liveStatus ?? null;
  // 自定义技能管理与 AI 工作区。
  const [] = useState<{
    skillId: string | null;
  } | null>(null);
  const [workspace, setWorkspace] = useState<AIWorkspaceStatus | null>(null);
  const [workspaceBusy, setWorkspaceBusy] = useState(false);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    // 放进 then 中调用：旧版桥接或测试替身缺少该动作时只当作“未设置工作区”。
    Promise.resolve()
      .then(() => getAiWorkspaceStatus())
      .then((status) => {
        if (!cancelled) setWorkspace(status);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);
  const changeWorkspace = async (action: "pick" | "clear") => {
    if (workspaceBusy) return;
    setWorkspaceBusy(true);
    setWorkspaceError(null);
    try {
      const status = await (action === "pick"
        ? pickAiWorkspace()
        : clearAiWorkspace());
      if (!status.cancelled) setWorkspace(status);
    } catch (reason) {
      const message =
        reason instanceof Error ? reason.message : "设置 AI 工作区失败。";
      setWorkspaceError(message);
      setError(message);
    } finally {
      setWorkspaceBusy(false);
    }
  };
  const [attachmentBusy, setAttachmentBusy] = useState(false);
  const [attachments, setAttachments] = useState<AIManagedAttachment[]>([]);
  const [dragActive, setDragActive] = useState(false);
  const [preferences, setPreferences] =
    useState<AIChatPreferences>(defaultPreferences);
  const [aiKeySaved, setAIKeySaved] = useState<boolean | null>(null);
  const settingsReadVersionRef = useRef(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const { showToast } = useToast();
  const [canRetry, setCanRetry] = useState(false);
  const [completedResultIssues, setCompletedResultIssues] = useState(
    readCompletedResultIssues,
  );
  const completedResultIssuesRef = useRef(completedResultIssues);
  function rememberCompletedResult(
    request: PendingChatRequest,
    taskId: string | null,
    message: string,
  ) {
    const next = new Map(completedResultIssuesRef.current);
    next.set(request.sessionId, { request, taskId, message });
    completedResultIssuesRef.current = next;
    setCompletedResultIssues(next);
    // 配额或存储异常时保留原运行记录；本页的完成提示会阻止自动重连。
    if (persistCompletedResultIssues(next))
      clearPersistedChatTask(request.sessionId, taskId);
  }
  function forgetCompletedResult(sessionId: string, taskId: string | null) {
    const next = new Map(completedResultIssuesRef.current);
    next.delete(sessionId);
    completedResultIssuesRef.current = next;
    setCompletedResultIssues(next);
    persistCompletedResultIssues(next);
    clearPersistedChatTask(sessionId, taskId);
  }
  const [historyOpen, setHistoryOpen] = useState(false);
  const [motionMessageIds, setMotionMessageIds] = useState<string[]>([]);
  const campusPanel = useCampusSidePanel();
  const [sideOpen, setSideOpen] = useState(
    () => readCampusStorage("sjtu.ai.activity-open") === "true",
  );
  useEffect(() => {
    writeCampusStorage("sjtu.ai.activity-open", String(sideOpen));
  }, [sideOpen]);
  const browserOpen = campusPanel.browserOpen;
  useEffect(() => {
    if (!campusPanel.open) return;
    setSideOpen(false);
    setConfigPage(null);
    setHistoryOpen(false);
  }, [campusPanel.open]);
  const [sideMaxWidth, setSideMaxWidth] = useState(() =>
    Math.max(320, window.innerWidth - 570),
  );
  const [resumeRetryTick, setResumeRetryTick] = useState(0);
  const pendingQueueRef = useRef<PendingChatRequest[]>([]);
  const steeringInFlightRef = useRef(new Set<string>());
  const steeringFlushingRef = useRef(new Set<string>());
  const composerBySessionRef = useRef(inheritedDrafts ?? composerDrafts);
  // Failed requests whose session was no longer active; restored on reopen.
  const failedRequestsRef = useRef(new Map<string, FailedChatRequest[]>());
  const deletedSessionIdsRef = useRef(new Set<string>());
  const activeSessionIdRef = useRef<string | null>(null);
  activeSessionIdRef.current = active?.id ?? null;
  const pendingMessageCounterRef = useRef(0);
  const restoreComposerFocusRef = useRef(false);
  const transitionPresent = useIsPresent();
  const isPresent = transitionPresent && visible;
  const isPresentRef = useRef(isPresent);
  isPresentRef.current = isPresent;
  const shouldReduceMotion = useReducedMotion();
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const activityToggleRef = useRef<HTMLButtonElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const stickToBottomRef = useRef(true);
  const [showScrollBottom, setShowScrollBottom] = useState(false);
  const lastThreadScrollTopRef = useRef(0);
  const pendingComposerFocusRef = useRef(false);
  const restoredFailedRequestIdsRef = useRef(new Set<string>());
  const sessionLoadSequenceRef = useRef(0);
  const nativeDropTimerRef = useRef<number | null>(null);
  const nativeDropSeenRef = useRef(false);
  const sidebarAutoSubmitRef = useRef<string | null>(null);
  const resumeRetryRef = useRef(
    new Map<
      string,
      {
        taskId: string | null;
        failures: number;
        request: PendingChatRequest;
        notBefore: number;
        cancel: boolean;
      }
    >(),
  );
  if (active)
    composerBySessionRef.current.set(active.id, {
      draft,
      attachments,
      model,
      depth,
    });
  const resumeTimersRef = useRef(new Map<string, number>());
  const outputResumeCursors = useRef(
    new Map<string, { taskId: string; afterSequence: number }>(),
  );
  const continuationTasksRef = useRef(new Map<string, unknown>());
  const lifecycleRef = useRef({ mounted: false, epoch: 0 });
  const consumePendingRef = useRef<(() => void) | null>(null);
  const handledWorkspaceRequestRef = useRef<string | null>(null);
  const handledSessionRequestRef = useRef<number | null>(null);
  const focusIfPresent = useCallback((target: HTMLElement | null) => {
    if (
      !isPresentRef.current ||
      !target?.isConnected ||
      target.closest("[inert]")
    )
      return false;
    target.focus({ preventScroll: true });
    return true;
  }, []);
  useEffect(() => {
    isPresentRef.current = isPresent;
    return () => {
      isPresentRef.current = false;
    };
  }, [isPresent]);
  useEffect(() => {
    const lifecycle = lifecycleRef.current;
    const tasks = sessionTasks.tasks.current;
    const timers = resumeTimersRef.current;
    const flushing = steeringFlushingRef.current;
    const inFlight = steeringInFlightRef.current;
    lifecycle.mounted = true;
    lifecycle.epoch += 1;
    return () => {
      lifecycle.mounted = false;
      lifecycle.epoch += 1;
      flushing.clear();
      inFlight.clear();
      // Leaving the workspace must not cancel the in-flight Agent task: after
      // unmount there is no composer to restore the prompt or show the stop
      // notice, so aborting here would silently drop the user's question.
      // The backend task finishes and persists; only explicit "停止" cancels.
      // Stop only this component's poller. The backend task remains active and
      // the next AIChatView instance resumes it from the persisted task id.
      for (const task of tasks.values()) {
        task.pollController.abort();
      }
      for (const timer of timers.values()) window.clearTimeout(timer);
      timers.clear();
    };
  }, [sessionTasks.tasks]);
  useEffect(() => {
    const consume = () => {
      const pendingPrompt = window.localStorage.getItem(
        "ai-chat-pending-prompt",
      );
      const pendingContext = window.localStorage.getItem(
        "ai-chat-pending-context",
      );
      if (pendingContext) {
        window.localStorage.setItem("ai-chat-active-context", pendingContext);
        window.localStorage.removeItem("ai-chat-pending-context");
        try {
          const parsed = JSON.parse(pendingContext) as {
            title?: unknown;
          };
          if (typeof parsed.title === "string") setContextTitle(parsed.title);
        } catch {
          window.localStorage.removeItem("ai-chat-active-context");
        }
      } else {
        window.localStorage.removeItem("ai-chat-active-context");
      }
      const autoSubmit =
        window.localStorage.getItem("ai-chat-auto-submit") === "true";
      window.localStorage.removeItem("ai-chat-auto-submit");
      if (pendingPrompt) {
        window.localStorage.removeItem("ai-chat-pending-prompt");
        const replaceDraft =
          window.localStorage.getItem("ai-chat-pending-replace-draft") ===
          "true";
        window.localStorage.removeItem("ai-chat-pending-replace-draft");
        setDraft((current) =>
          replaceDraft
            ? pendingPrompt
            : [current, pendingPrompt].filter(Boolean).join("\n\n"),
        );
        if (autoSubmit) sidebarAutoSubmitRef.current = pendingPrompt;
        else pendingComposerFocusRef.current = true;
      }
    };
    consumePendingRef.current = consume;
    consume();
    const openMCP = (event: Event) => {
      setConfigPage(null);
      setHistoryOpen(false);
      const session = (event as CustomEvent<{ session?: AIChatSession }>).detail
        ?.session;
      if (!isPresentRef.current) return;
      if (session) applySession(session);
      else if (
        window.localStorage.getItem("ai-chat-new-session") === "true" ||
        window.localStorage.getItem("ai-chat-pending-session")
      )
        return;
      window.localStorage.removeItem("ai-chat-pending-session");
      consume();
    };
    window.addEventListener("sjtu-open-mcp-assistant", openMCP);
    return () => window.removeEventListener("sjtu-open-mcp-assistant", openMCP);
  }, []);
  useEffect(() => {
    const receive = (rawEvent: Event) => {
      const detail = (rawEvent as CustomEvent<Record<string, unknown>>).detail;
      if (!detail) return;
      const sessionId = detail.session_id;
      const taskId = detail.task_id;
      if (typeof sessionId !== "string" || typeof taskId !== "string") return;
      const task = sessionTasks.tasks.current.get(sessionId);
      if (!task || (task.taskId && task.taskId !== taskId)) return;
      if (!task.taskId && detail.type !== "start") return;
      const streamId = `stream-${taskId}`;
      if (
        detail.type === "steering_applied" ||
        detail.type === "response_reset"
      ) {
        updateSession(sessionId, (current) =>
          current?.id === sessionId
            ? {
                ...current,
                messages: current.messages.filter(
                  (message) => message.id !== streamId,
                ),
                traces: current.traces.map((trace) =>
                  trace.id === streamId
                    ? { ...trace, pending_text: "" }
                    : trace,
                ),
              }
            : current,
        );
        sessionTasks.update(sessionId, { liveStatus: null });
        return;
      }
      if (detail.type === "configuration_resolved") {
        const result = detail.configuration as
          | { proposal_id?: string; status?: string }
          | undefined;
        if (!result?.proposal_id) return;
        updateSession(sessionId, (current) =>
          current?.id === sessionId
            ? {
                ...current,
                traces: current.traces.map((trace) => ({
                  ...trace,
                  tool_runs: trace.tool_runs.map((run) => {
                    const summary = run.result_summary as Record<
                      string,
                      unknown
                    >;
                    return summary?.proposal_id === result.proposal_id
                      ? {
                          ...run,
                          result_summary: {
                            ...summary,
                            status: result.status,
                            approval: result.status,
                          },
                        }
                      : run;
                  }),
                })),
              }
            : current,
        );
        return;
      }
      if (detail.type === "status") {
        const raw = detail.status;
        if (!raw || typeof raw !== "object") return;
        const value = raw as Record<string, unknown>;
        if (
          value.state !== "model_call" &&
          value.state !== "retrying" &&
          value.state !== "continuing" &&
          value.state !== "long_thread" &&
          value.state !== "waiting_confirmation" &&
          value.state !== "recovering" &&
          value.state !== "output_loop_blocked"
        )
          return;
        const number = (key: string) =>
          typeof value[key] === "number" ? (value[key] as number) : undefined;
        sessionTasks.update(sessionId, {
          liveStatus: {
            taskId,
            status: {
              state: value.state,
              step: number("step"),
              step_limit: number("step_limit"),
              attempt: number("attempt"),
              max_attempts: number("max_attempts"),
              reason:
                typeof value.reason === "string" ? value.reason : undefined,
              delay_seconds: number("delay_seconds"),
              part: number("part"),
              max_parts: number("max_parts"),
              received_at: Date.now(),
            },
          },
        });
        return;
      }
      if (detail.type === "start") {
        sessionTasks.update(sessionId, {
          taskId,
          startedAt:
            typeof detail.started_at === "string" && detail.started_at
              ? detail.started_at
              : Date.now(),
          liveStatus:
            task.liveStatus?.taskId === taskId ? task.liveStatus : null,
        });
        return;
      }
      if (detail.type === "progress_delta" || detail.type === "answer_start") {
        const delta = detail.delta;
        if (detail.type === "progress_delta" && typeof delta !== "string")
          return;
        updateSession(sessionId, (current) => {
          if (current?.id !== sessionId) return current;
          const existing = current.traces.findIndex(
            (trace) => trace.id === streamId,
          );
          const trace: import("@/lib/types").AIAgentTrace =
            existing >= 0
              ? current.traces[existing]
              : {
                  id: streamId,
                  preset_id: current.preset_id,
                  status: "running",
                  steps: 0,
                  tool_runs: [],
                };
          const next = {
            ...trace,
            pending_text:
              detail.type === "answer_start"
                ? ""
                : ((trace.pending_text ?? "") + delta).slice(0, 2000),
          };
          const traces = [...current.traces];
          if (existing >= 0) traces[existing] = next;
          else traces.push(next);
          return { ...current, traces };
        });
        return;
      }
      if (
        detail.type === "tool" &&
        detail.run &&
        typeof detail.run === "object"
      ) {
        const run = detail.run as import("@/lib/types").AIToolRun;
        updateSession(sessionId, (current) => {
          if (current?.id !== sessionId) return current;
          // A tool event can arrive after the first content/reasoning delta
          // (replayed snapshot ordering, or streamed tool runs mid-answer);
          // only recycle an empty placeholder stream message, never visible text.
          const messages = current.messages.filter(
            (message) =>
              message.id !== streamId ||
              Boolean(
                message.content.trim() || message.reasoning_content?.trim(),
              ),
          );
          const existing = current.traces.findIndex(
            (trace) => trace.id === streamId,
          );
          const trace =
            existing >= 0
              ? current.traces[existing]
              : {
                  id: streamId,
                  preset_id: current.preset_id,
                  status: "running",
                  steps: 0,
                  tool_runs: [],
                };
          const traces = [...current.traces];
          const next = {
            ...trace,
            pending_text: "",
            tool_runs: [...trace.tool_runs, run],
          };
          if (existing >= 0) traces[existing] = next;
          else traces.push(next);
          return { ...current, messages, traces };
        });
        return;
      }
      if (detail.type !== "content_delta" && detail.type !== "reasoning_delta")
        return;
      const delta = detail.delta;
      if (typeof delta !== "string" || !delta) return;
      updateSession(sessionId, (current) => {
        if (current?.id !== sessionId) return current;
        const existing = current.messages.findIndex(
          (message) => message.id === streamId,
        );
        if (existing < 0) {
          const streamingMessage: AIChatMessage = {
            id: streamId,
            role: "assistant",
            content: detail.type === "content_delta" ? delta : "",
            reasoning_content: detail.type === "reasoning_delta" ? delta : null,
          };
          return {
            ...current,
            messages: [...current.messages, streamingMessage],
          };
        }
        const messages = [...current.messages];
        if (detail.type === "reasoning_delta") {
          messages[existing] = {
            ...messages[existing],
            reasoning_content:
              (messages[existing].reasoning_content ?? "") + delta,
          };
          return { ...current, messages };
        }
        messages[existing] = {
          ...messages[existing],
          content: messages[existing].content + delta,
        };
        return { ...current, messages };
      });
    };
    window.addEventListener(AI_CHAT_STREAM_EVENT, receive);
    return () => window.removeEventListener(AI_CHAT_STREAM_EVENT, receive);
  }, []);
  useEffect(() => {
    if (!isPresent || !pendingComposerFocusRef.current) return;
    const timer = window.setTimeout(() => {
      focusIfPresent(textareaRef.current);
      pendingComposerFocusRef.current = false;
    }, 60);
    return () => window.clearTimeout(timer);
  }, [isPresent, focusIfPresent]);
  const dragDepthRef = useRef(0);
  const {
    rightWidth,
    style: paneStyle,
    beginResize,
    resizeWithKeyboard,
  } = useResizablePanes({
    rightMin: 320,
    rightMax: sideMaxWidth,
    rightDefault: 500,
    rightStorageKey: "sjtu.ai.activity-width",
  });
  const mainSidebar = useMainSidebar();
  const toggleBrowser = () => {
    setHistoryOpen(false);
    setConfigPage(null);
    setSideOpen(false);
    if (configPage) campusPanel.openBrowser();
    else campusPanel.toggleBrowser();
  };
  const refreshSessions = useCallback(async () => {
    const epoch = lifecycleRef.current.epoch;
    const result = await getAiChatSessions();
    if (lifecycleRef.current.mounted && lifecycleRef.current.epoch === epoch)
      setSessions(result.items);
    return result.items;
  }, []);
  const restoreFailedRequest = useCallback((failed: FailedChatRequest) => {
    const { request } = failed;
    const alreadyRestored = restoredFailedRequestIdsRef.current.has(
      request.optimisticId,
    );
    restoredFailedRequestIdsRef.current.add(request.optimisticId);
    if (!alreadyRestored) {
      setDraft((current) =>
        !current.trim() ? request.text : [current, request.text].join("\n\n"),
      );
    }
    setAttachments((current) => {
      const restored = [...current];
      for (const attachment of request.attachments) {
        if (!restored.some((item) => item.id === attachment.id)) {
          restored.push(attachment);
        }
      }
      return restored;
    });
    setCanRetry(failed.retryable);
    setError(failed.message);
  }, []);
  function persistPendingSteering(sessionId: string) {
    const pending = pendingQueueRef.current.filter(
      (request) => request.sessionId === sessionId,
    );
    const key = `${PENDING_STEERING_PREFIX}${sessionId}`;
    if (pending.length)
      window.localStorage.setItem(key, JSON.stringify(pending));
    else window.localStorage.removeItem(key);
  }
  function restorePendingSteering(sessionId: string) {
    try {
      const raw = window.localStorage.getItem(
        `${PENDING_STEERING_PREFIX}${sessionId}`,
      );
      const pending: PendingChatRequest[] = raw ? JSON.parse(raw) : [];
      if (!Array.isArray(pending)) return;
      for (const item of pending) {
        if (
          item &&
          item.sessionId === sessionId &&
          typeof item.optimisticId === "string" &&
          typeof item.text === "string" &&
          Array.isArray(item.attachments) &&
          item.attachments.every(
            (attachment) => attachment && typeof attachment.id === "number",
          ) &&
          !pendingQueueRef.current.some(
            (existing) => existing.optimisticId === item.optimisticId,
          )
        ) {
          pendingQueueRef.current.push(item);
        }
      }
    } catch {}
  }
  function preserveSteeringDraft(request: PendingChatRequest, message: string) {
    updateSession(request.sessionId, (current) =>
      current?.id === request.sessionId
        ? {
            ...current,
            messages: current.messages.filter(
              (item) => item.id !== request.optimisticId,
            ),
          }
        : current,
    );
    const failed = { request, message, retryable: false };
    if (
      activeSessionIdRef.current === request.sessionId &&
      isPresentRef.current
    ) {
      restoreFailedRequest(failed);
    } else if (!deletedSessionIdsRef.current.has(request.sessionId)) {
      const saved = failedRequestsRef.current.get(request.sessionId) ?? [];
      failedRequestsRef.current.set(request.sessionId, [...saved, failed]);
    }
  }
  async function flushSteering(sessionId: string, taskId: string) {
    if (!lifecycleRef.current.mounted) return;
    const epoch = lifecycleRef.current.epoch;
    const ownsUi = () =>
      lifecycleRef.current.mounted && lifecycleRef.current.epoch === epoch;
    if (steeringFlushingRef.current.has(sessionId)) return;
    steeringFlushingRef.current.add(sessionId);
    try {
      for (;;) {
        if (!ownsUi()) return;
        const request = pendingQueueRef.current.find(
          (item) => item.sessionId === sessionId,
        );
        if (!request) return;
        if (sessionTasks.tasks.current.get(sessionId)?.stopping) return;
        if (request.steeringTaskId && request.steeringTaskId !== taskId) {
          pendingQueueRef.current = pendingQueueRef.current.filter(
            (item) => item !== request,
          );
          persistPendingSteering(sessionId);
          preserveSteeringDraft(
            request,
            "原任务已结束，补充指令已保留为草稿。请确认后发送。",
          );
          continue;
        }
        request.steeringTaskId = taskId;
        persistPendingSteering(sessionId);
        steeringInFlightRef.current.add(request.optimisticId);
        try {
          const result = await steerAiChatTask(
            sessionId,
            taskId,
            request.text,
            request.optimisticId,
            request.attachments.map((item) => item.id),
          );
          if (!ownsUi()) return;
          pendingQueueRef.current = pendingQueueRef.current.filter(
            (item) => item !== request,
          );
          persistPendingSteering(sessionId);
          if (activeSessionIdRef.current === sessionId) {
            setError((current) =>
              current === STEERING_RETRY_NOTICE ? null : current,
            );
          }
          updateSession(sessionId, (current) => {
            if (current?.id !== sessionId) return current;
            if (
              current.messages.some(
                (item) => item.id === result.user_message.id,
              )
            ) {
              return {
                ...current,
                messages: current.messages.filter(
                  (item) => item.id !== request.optimisticId,
                ),
              };
            }
            const messages = current.messages.filter(
              (item) => item.id !== result.user_message.id,
            );
            const index = messages.findIndex(
              (item) => item.id === request.optimisticId,
            );
            if (index >= 0) messages[index] = result.user_message;
            else messages.push(result.user_message);
            return { ...current, messages };
          });
        } catch (reason) {
          if (!ownsUi()) return;
          if (
            (
              reason as {
                category?: string;
              }
            )?.category === "steering_unconfirmed"
          ) {
            if (activeSessionIdRef.current === sessionId) {
              setError(STEERING_RETRY_NOTICE);
            }
            return;
          }
          pendingQueueRef.current = pendingQueueRef.current.filter(
            (item) => item !== request,
          );
          persistPendingSteering(sessionId);
          updateSession(sessionId, (current) =>
            current?.id === sessionId
              ? {
                  ...current,
                  messages: current.messages.filter(
                    (item) => item.id !== request.optimisticId,
                  ),
                }
              : current,
          );
          preserveSteeringDraft(
            request,
            reason instanceof Error
              ? reason.message
              : "补充指令未被接受，草稿已保留。",
          );
        } finally {
          if (ownsUi())
            steeringInFlightRef.current.delete(request.optimisticId);
        }
      }
    } finally {
      if (ownsUi()) steeringFlushingRef.current.delete(sessionId);
    }
  }
  const applySession = useCallback(
    (session: AIChatSession) => {
      let snapshot = mergeSession(session);
      const serverTask = session.active_task;
      const serverCursor = serverTask?.after_sequence;
      snapshot.resumable_output_usage = session.resumable_output_usage ?? null;
      snapshot.resumable_output_mode = session.resumable_output_mode ?? null;
      snapshot.resumable_output_revision =
        session.resumable_output_revision ?? null;
      snapshot.resumable_output_task_id =
        session.resumable_output_task_id ?? null;
      if (
        snapshot.active_task &&
        serverTask &&
        typeof serverCursor === "number" &&
        Number.isSafeInteger(serverCursor) &&
        serverCursor >= 0
      ) {
        outputResumeCursors.current.set(session.id, {
          taskId: serverTask.id,
          afterSequence: serverCursor,
        });
      }
      if (snapshot.resumable_output_task_id) {
        clearPersistedChatTask(session.id, snapshot.resumable_output_task_id);
        if (
          resumeRetryRef.current.get(session.id)?.taskId ===
          snapshot.resumable_output_task_id
        ) {
          resumeRetryRef.current.delete(session.id);
          const timer = resumeTimersRef.current.get(session.id);
          if (timer !== undefined) window.clearTimeout(timer);
          resumeTimersRef.current.delete(session.id);
        }
      }
      const retry = resumeRetryRef.current.get(session.id);
      const lastMessage = session.messages[session.messages.length - 1];
      let lastUser: AIChatMessage | undefined;
      for (let index = session.messages.length - 1; index >= 0; index -= 1) {
        if (session.messages[index].role === "user") {
          lastUser = session.messages[index];
          break;
        }
      }
      if (
        retry?.taskId &&
        !session.active_task &&
        lastMessage?.role === "assistant" &&
        lastMessage.content.trim() &&
        !lastMessage.id.startsWith("stream-") &&
        lastUser?.id ===
          resolveMessageId(session.id, retry.request.optimisticId)
      ) {
        resumeRetryRef.current.delete(session.id);
        const timer = resumeTimersRef.current.get(session.id);
        if (timer !== undefined) window.clearTimeout(timer);
        resumeTimersRef.current.delete(session.id);
        markTaskCompleted(session.id, retry.taskId);
        clearPersistedChatTask(session.id, retry.taskId);
        snapshot = mergeSession(session, retry.taskId);
      } else if (
        retry &&
        retry.failures > 3 &&
        retry.taskId === snapshot.active_task?.id
      ) {
        snapshot.active_task = null;
      }
      reconcileChatTask(snapshot);
      if (
        snapshot.active_task &&
        serverTask &&
        typeof serverCursor === "number" &&
        Number.isSafeInteger(serverCursor) &&
        serverCursor >= 0
      ) {
        const saved = readPersistedChatTask(session.id);
        if (saved?.taskId === serverTask.id) {
          const request: PendingChatRequest & { outputAfterSequence: number } =
            {
              ...saved.request,
              outputAfterSequence: serverCursor,
            };
          persistChatTask(serverTask.id, request);
        }
      }
      if (
        activeSessionIdRef.current &&
        activeSessionIdRef.current !== session.id
      ) {
        const saved = composerBySessionRef.current.get(session.id);
        setDraft(saved?.draft ?? "");
        setAttachments(saved?.attachments ?? []);
      } else if (!activeSessionIdRef.current) {
        const saved = composerBySessionRef.current.get(session.id);
        if (saved) {
          setDraft((current) => (current.trim() ? current : saved.draft));
          setAttachments(saved.attachments);
        }
      }
      setMotionMessageIds([]);
      stickToBottomRef.current = true;
      setShowScrollBottom(false);
      activeSessionIdRef.current = session.id;
      setActive(snapshot);
      const remembered = composerBySessionRef.current.get(session.id);
      setModel(remembered?.model ?? (session.model as AIModel) ?? "auto");
      setDepth(remembered?.depth ?? session.thinking_depth);
      window.localStorage.setItem("ai-chat-last-active", session.id);
      setSelectedPresetId(session.preset_id);
      let attached = skillsBySession.current.get(session.id);
      if (!attached) {
        try {
          const saved = JSON.parse(
            window.localStorage.getItem(`ai-chat-skills:${session.id}`) || "[]",
          );
          attached = Array.isArray(saved)
            ? saved
                .filter((id): id is string => typeof id === "string")
                .slice(0, 8)
            : [];
        } catch {
          attached = [];
        }
        skillsBySession.current.set(session.id, attached);
      }
      setSelectedSkills(attached);
      setCanRetry(false);
      const failed = failedRequestsRef.current.get(session.id);
      if (failed) {
        failedRequestsRef.current.delete(session.id);
        for (const item of failed) restoreFailedRequest(item);
      }
    },
    [
      restoreFailedRequest,
      mergeSession,
      setActive,
      resolveMessageId,
      markTaskCompleted,
    ],
  );
  const openSession = useCallback(
    async (sessionId: string) => {
      const sequence = ++sessionLoadSequenceRef.current;
      setLoading(true);
      setError(null);
      try {
        const session = await getAiChatSession(sessionId);
        if (sequence !== sessionLoadSequenceRef.current) return;
        applySession(session);
        setHistoryOpen(false);
        return true;
      } catch (reason) {
        if (sequence === sessionLoadSequenceRef.current) {
          const message =
            reason instanceof Error ? reason.message : "对话读取失败";
          setError(message);
          if (configPage) showToast({ kind: "error", message });
        }
        return false;
      } finally {
        if (sequence === sessionLoadSequenceRef.current) setLoading(false);
      }
    },
    [applySession, configPage, showToast],
  );
  const newSession = useCallback(
    async (presetId = selectedPresetId) => {
      if (!presetId) return;
      const sequence = ++sessionLoadSequenceRef.current;
      setLoading(true);
      setError(null);
      try {
        const session = draftSession(presetId);
        if (sequence !== sessionLoadSequenceRef.current) return;
        applySession(session);
        setHistoryOpen(false);
        return true;
      } catch (reason) {
        if (sequence === sessionLoadSequenceRef.current)
          setError(reason instanceof Error ? reason.message : "无法创建新对话");
        return false;
      } finally {
        if (sequence === sessionLoadSequenceRef.current) setLoading(false);
      }
    },
    [applySession, refreshSessions, selectedPresetId],
  );
  useEffect(() => {
    onActiveSessionChange?.(
      visible && !configPage ? (active?.id ?? null) : null,
    );
  }, [active?.id, visible, configPage, onActiveSessionChange]);
  useEffect(() => {
    if (!visible) {
      handledWorkspaceRequestRef.current = null;
      return;
    }
    if (loading || !active) return;
    const key = `${requestRevision}:${requestedSession?.revision ?? ""}`;
    if (handledWorkspaceRequestRef.current === key) return;
    handledWorkspaceRequestRef.current = key;
    const requested =
      requestedSession &&
      handledSessionRequestRef.current !== requestedSession.revision
        ? requestedSession
        : null;
    const sessionId =
      requested?.sessionId ||
      window.localStorage.getItem("ai-chat-pending-session");
    if (requested) handledSessionRequestRef.current = requested.revision;
    const forceNew =
      window.localStorage.getItem("ai-chat-new-session") === "true";
    const hasPrompt = Boolean(
      window.localStorage.getItem("ai-chat-pending-prompt"),
    );
    if (!sessionId && !forceNew && !hasPrompt) return;
    window.localStorage.removeItem("ai-chat-pending-session");
    window.localStorage.removeItem("ai-chat-new-session");
    void (async () => {
      const opened = sessionId
        ? await openSession(sessionId)
        : forceNew
          ? await newSession()
          : true;
      if (opened === false) {
        window.localStorage.removeItem("ai-chat-auto-submit");
        return;
      }
      if (sessionId && opened === true) setConfigPage(null);
      consumePendingRef.current?.();
    })();
  }, [
    visible,
    loading,
    requestRevision,
    requestedSession?.revision,
    requestedSession?.sessionId,
    active?.id,
    openSession,
    newSession,
  ]);
  useEffect(() => {
    let cancelled = false;
    const initialLoad = async () => {
      try {
        const [presetResult, sessionResult] = await Promise.all([
          getAiPresets(),
          getAiChatSessions(),
        ]);
        if (cancelled) return;
        setPresets(presetResult.items);
        setSkills(presetResult.skills ?? []);
        setSessions(sessionResult.items);
        const defaultPresetId =
          presetResult.default_preset_id || presetResult.items[0]?.id || "";
        setSelectedPresetId(defaultPresetId);
        if (!defaultPresetId) throw new Error("没有可用的 Agent 预设。");
        const requestedSessionId = window.localStorage.getItem(
          "ai-chat-pending-session",
        );
        const forceNewSession =
          window.localStorage.getItem("ai-chat-new-session") === "true";
        window.localStorage.removeItem("ai-chat-pending-session");
        window.localStorage.removeItem("ai-chat-new-session");
        const rememberedId = window.localStorage.getItem("ai-chat-last-active");
        const fallbackSession = () =>
          rememberedId?.startsWith("draft-")
            ? Promise.resolve(
                draftSession(
                  presetResult.items.some(
                    (preset) => `draft-${preset.id}` === rememberedId,
                  )
                    ? rememberedId.slice(6)
                    : defaultPresetId,
                ),
              )
            : sessionResult.items.length
              ? getAiChatSession(
                  sessionResult.items.find((item) => item.id === rememberedId)
                    ?.id ?? sessionResult.items[0].id,
                ).catch(() => draftSession(defaultPresetId))
              : Promise.resolve(draftSession(defaultPresetId));
        let session: AIChatSession;
        let fallbackNotice: string | null = null;
        if (forceNewSession) {
          session = draftSession(defaultPresetId);
        } else if (requestedSessionId) {
          try {
            session = await getAiChatSession(requestedSessionId);
          } catch {
            sidebarAutoSubmitRef.current = null;
            session = await fallbackSession();
            fallbackNotice =
              "指定的对话无法读取，已打开最近对话；请确认后再发送消息。";
          }
        } else {
          session = await fallbackSession();
        }
        if (cancelled) return;
        applySession(session);
        if (fallbackNotice) setError(fallbackNotice);
        if (forceNewSession || !sessionResult.items[0]) await refreshSessions();
      } catch (reason) {
        if (!cancelled) {
          setError(
            reason instanceof Error ? reason.message : "AI 工作区加载失败",
          );
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    void initialLoad();
    return () => {
      cancelled = true;
    };
  }, [applySession, refreshSessions]);
  useEffect(() => {
    let cancelled = false;
    const version = settingsReadVersionRef.current;
    void getSettings()
      .then((settings) => {
        if (!cancelled && version === settingsReadVersionRef.current) {
          setPreferences(chatPreferences(settings));
          setAIKeySaved(
            typeof settings.ai_key_saved === "boolean"
              ? settings.ai_key_saved
              : null,
          );
        }
      })
      .catch((reason) => {
        if (!cancelled && version === settingsReadVersionRef.current) {
          setError(
            reason instanceof Error
              ? `设置读取失败：${reason.message}`
              : "设置读取失败，正在使用默认值。",
          );
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);
  useEffect(() => {
    if (!isPresent) return;
    const handleWorkspaceResize = () => {
      setSideMaxWidth(Math.max(320, window.innerWidth - 570));
      if (window.innerWidth >= 1050) setHistoryOpen(false);
    };
    const handleEscape = (event: KeyboardEvent) => {
      // A nested popover (settings menu etc.) already handled this Escape.
      if (event.defaultPrevented) return;
      // IME composition (e.g. 微软拼音 Esc 撤销候选词) must not close panels.
      if (event.isComposing || event.keyCode === 229) return;
      if (event.key === "Escape") {
        setHistoryOpen(false);
        if (sideOpen) {
          setSideOpen(false);
          window.requestAnimationFrame(() =>
            focusIfPresent(activityToggleRef.current),
          );
        }
      }
    };
    window.addEventListener("resize", handleWorkspaceResize);
    window.addEventListener("keydown", handleEscape);
    return () => {
      window.removeEventListener("resize", handleWorkspaceResize);
      window.removeEventListener("keydown", handleEscape);
    };
  }, [sideOpen, isPresent, focusIfPresent]);
  useEffect(() => {
    // 流式渐显时内容逐帧增高、messages 并不变化；运行中观察消息列表尺寸，
    // 仅当用户停留在底部时保持贴底（直接设置 scrollTop，避免平滑滚动抖动）。
    if (!busy || !isPresent || typeof ResizeObserver === "undefined") return;
    const end = endRef.current;
    const list = end?.parentElement;
    const thread = end?.closest(".ai-chat-thread") as HTMLElement | null;
    if (!list || !thread) return;
    const observer = new ResizeObserver(() => {
      if (stickToBottomRef.current) thread.scrollTop = thread.scrollHeight;
    });
    observer.observe(list);
    return () => observer.disconnect();
  }, [busy, isPresent]);
  useEffect(() => {
    if (!isPresent || !stickToBottomRef.current) return;
    endRef.current?.scrollIntoView?.({
      behavior: shouldReduceMotion ? "auto" : "smooth",
      block: "end",
    });
  }, [active?.messages, busy, shouldReduceMotion, isPresent]);
  useEffect(() => {
    let alive = true;
    const onSettingsChanged = (event: Event) => {
      const detail = (
        event as CustomEvent<AIChatPreferences & { ai_key_saved?: boolean }>
      ).detail;
      if (detail && typeof detail === "object") {
        setPreferences(chatPreferences(detail));
        if (typeof detail.ai_key_saved === "boolean") {
          settingsReadVersionRef.current += 1;
          setAIKeySaved(detail.ai_key_saved);
        }
      } else {
        // 配置卡片发出的是刷新通知；读取本地实际保存的设置。
        const version = ++settingsReadVersionRef.current;
        setAIKeySaved(null);
        getSettings()
          .then((settings) => {
            if (alive && version === settingsReadVersionRef.current) {
              setPreferences(chatPreferences(settings));
              setAIKeySaved(
                typeof settings.ai_key_saved === "boolean"
                  ? settings.ai_key_saved
                  : null,
              );
            }
          })
          .catch(() => undefined);
      }
    };
    window.addEventListener(SETTINGS_CHANGED_EVENT, onSettingsChanged);
    return () => {
      alive = false;
      window.removeEventListener(SETTINGS_CHANGED_EVENT, onSettingsChanged);
    };
  }, []);
  const isFileDrag = (event: ReactDragEvent) =>
    Array.from(event.dataTransfer.types).includes("Files");
  const handleDragEnter = (event: ReactDragEvent<HTMLElement>) => {
    if (!isFileDrag(event)) return;
    event.preventDefault();
    // A new drag gesture starts: forget native paths seen by a previous drop.
    if (dragDepthRef.current === 0) nativeDropSeenRef.current = false;
    dragDepthRef.current += 1;
    setDragActive(true);
  };
  const handleDragOver = (event: ReactDragEvent<HTMLElement>) => {
    if (!isFileDrag(event)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
  };
  const handleDragLeave = (event: ReactDragEvent<HTMLElement>) => {
    if (!isFileDrag(event)) return;
    event.preventDefault();
    dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
    if (dragDepthRef.current === 0) setDragActive(false);
  };
  const pickAttachment = async () => {
    if (attachmentBusy || attachments.length >= 20) return;
    setAttachmentBusy(true);
    setError(null);
    try {
      const result = await pickAiAttachment();
      if (!result.cancelled && result.attachment) {
        setAttachments((current) =>
          current.some((item) => item.id === result.attachment?.id)
            ? current
            : [...current, result.attachment as AIManagedAttachment],
        );
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "附件上传或解析失败");
    } finally {
      setAttachmentBusy(false);
      window.setTimeout(() => focusIfPresent(textareaRef.current), 0);
    }
  };
  const ingestDroppedPaths = useCallback(
    async (paths: string[]) => {
      if (paths.length === 0) return;
      if (attachmentBusy) {
        setError("附件处理中，请稍候再拖入文件。");
        return;
      }
      const availableSlots = 20 - attachments.length;
      if (availableSlots <= 0) {
        setError("一次最多添加 20 个附件，请先移除部分附件。");
        return;
      }
      setAttachmentBusy(true);
      setError(null);
      const ingested: AIManagedAttachment[] = [];
      const failures: string[] = [];
      for (const path of paths.slice(0, availableSlots)) {
        try {
          ingested.push(await ingestAiAttachment(path as string));
        } catch (reason) {
          failures.push(
            `${path.split(/[\\/]/).pop()}: ${reason instanceof Error ? reason.message : "附件安全摄取失败"}`,
          );
        }
      }
      if (ingested.length > 0) {
        setAttachments((current) => {
          const next = [...current];
          for (const attachment of ingested) {
            if (!next.some((item) => item.id === attachment.id))
              next.push(attachment);
          }
          return next.slice(0, 20);
        });
      }
      if (failures.length > 0) {
        setError(`部分附件未能添加：${failures.join("；")}`);
      } else if (paths.length > availableSlots) {
        setError(
          `只添加了前 ${availableSlots} 个文件；每段对话最多添加 20 个附件。`,
        );
      }
      setAttachmentBusy(false);
      window.setTimeout(() => focusIfPresent(textareaRef.current), 0);
    },
    [attachmentBusy, attachments.length, focusIfPresent],
  );
  useEffect(() => {
    const handleNativeDrop = (event: Event) => {
      const detail = (event as CustomEvent<unknown>).detail;
      if (
        typeof detail !== "object" ||
        detail === null ||
        !("paths" in detail) ||
        !Array.isArray(detail.paths) ||
        detail.paths.some((path) => typeof path !== "string")
      )
        return;
      if (
        "source" in detail &&
        detail.source === "paste" &&
        (!("target" in detail) || detail.target !== "ai-attachments")
      )
        return;
      nativeDropSeenRef.current = true;
      if (nativeDropTimerRef.current !== null) {
        window.clearTimeout(nativeDropTimerRef.current);
        nativeDropTimerRef.current = null;
      }
      void ingestDroppedPaths(detail.paths);
    };
    window.addEventListener(NATIVE_FILE_DROP_EVENT, handleNativeDrop);
    return () => {
      window.removeEventListener(NATIVE_FILE_DROP_EVENT, handleNativeDrop);
      if (nativeDropTimerRef.current !== null)
        window.clearTimeout(nativeDropTimerRef.current);
    };
  }, [ingestDroppedPaths]);
  const handleDrop = (event: ReactDragEvent<HTMLElement>) => {
    if (!isFileDrag(event)) return;
    event.preventDefault();
    dragDepthRef.current = 0;
    setDragActive(false);
    const paths = Array.from(event.dataTransfer.files).flatMap((file) => {
      const path = (
        file as File & {
          path?: string;
        }
      ).path;
      return path ? [path] : [];
    });
    // Native pywebview drops omit File.path in JavaScript. Its DOM bridge emits
    // NATIVE_FILE_DROP_EVENT with OS-validated paths immediately after this event.
    // On macOS the native event can also arrive *before* this DOM drop (see
    // AssignmentsView); those paths are already being ingested, so do not arm
    // the "path not ready" timer that would report a false error.
    if (paths.length > 0) {
      void ingestDroppedPaths(paths);
    } else if (!nativeDropSeenRef.current) {
      nativeDropTimerRef.current = window.setTimeout(() => {
        nativeDropTimerRef.current = null;
        if (!nativeDropSeenRef.current) {
          setError(
            "桌面文件路径尚未就绪；请使用“添加本地附件”选择文件，或稍后重试拖放。",
          );
        }
      }, 900);
    }
  };
  const revealAttachment = useCallback(async (attachmentId: number) => {
    try {
      await revealAiAttachment(attachmentId);
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "无法在文件夹中显示附件",
      );
    }
  }, []);
  const openActivity = useCallback(() => {
    campusPanel.close();
    setConfigPage(null);
    setSideOpen(true);
  }, [campusPanel.close]);
  const cancelCurrentTask = () => {
    const sessionId = activeSessionIdRef.current;
    const task = sessionId ? sessionTasks.tasks.current.get(sessionId) : null;
    const controller = task?.controller;
    if (controller && !controller.signal.aborted) {
      sessionTasks.update(sessionId as string, { stopping: true });
      controller.abort();
    }
    const queued = pendingQueueRef.current.filter(
      (request) =>
        request.sessionId === sessionId &&
        !request.steeringTaskId &&
        !steeringInFlightRef.current.has(request.optimisticId),
    );
    const queuedIds = new Set(queued.map((request) => request.optimisticId));
    pendingQueueRef.current = pendingQueueRef.current.filter(
      (request) => !queuedIds.has(request.optimisticId),
    );
    if (sessionId) persistPendingSteering(sessionId);
    for (const request of queued)
      preserveSteeringDraft(request, "尚未提交的补充指令已保留为草稿。");
    setActive((current) =>
      current?.id === sessionId
        ? {
            ...current,
            resumable_output_task_id: null,
            messages: current.messages.filter(
              (message) => !queuedIds.has(message.id),
            ),
          }
        : current,
    );
  };
  async function runSubmission(
    request: PendingChatRequest & { outputAfterSequence?: number },
    resumeTaskId: string | null = null,
    mode: "attach" | { revision: string } = "attach",
  ) {
    if (!lifecycleRef.current.mounted || (mode !== "attach" && !resumeTaskId))
      return;
    const epoch = lifecycleRef.current.epoch;
    const cursor = outputResumeCursors.current.get(request.sessionId);
    const afterSequence =
      resumeTaskId && cursor?.taskId === resumeTaskId
        ? cursor.afterSequence
        : request.outputAfterSequence;
    const dispatchingContinuation = mode !== "attach";
    const outputContinuation =
      dispatchingContinuation || afterSequence !== undefined;
    const readingCompletedResult = Boolean(
      !dispatchingContinuation &&
        resumeTaskId &&
        completedResultIssuesRef.current.get(request.sessionId)?.taskId ===
          resumeTaskId,
    );
    const attachmentIds = request.attachments.map(
      (attachment) => attachment.id,
    );
    const task = sessionTasks.begin(
      request.sessionId,
      dispatchingContinuation ? null : resumeTaskId,
    );
    if (!task) return;
    if (outputContinuation) {
      continuationTasksRef.current.set(request.sessionId, task);
    }
    if (dispatchingContinuation) {
      resumeRetryRef.current.delete(request.sessionId);
      const timer = resumeTimersRef.current.get(request.sessionId);
      if (timer !== undefined) window.clearTimeout(timer);
      resumeTimersRef.current.delete(request.sessionId);
      clearPersistedChatTask(request.sessionId, resumeTaskId);
      forgetCompletedResult(request.sessionId, resumeTaskId);
    }
    updateSession(request.sessionId, (current) =>
      current?.id === request.sessionId
        ? { ...current, active_task: null, resumable_output_task_id: null }
        : current,
    );
    const { controller, pollController } = task;
    const ownsUi = () =>
      lifecycleRef.current.mounted &&
      lifecycleRef.current.epoch === epoch &&
      !pollController.signal.aborted;
    let trackedTaskId = dispatchingContinuation ? null : resumeTaskId;
    let retryScheduled = false;
    if (activeSessionIdRef.current === request.sessionId) setCanRetry(false);
    if (resumeTaskId && !outputContinuation) {
      restorePendingSteering(request.sessionId);
      void flushSteering(request.sessionId, resumeTaskId);
      updateSession(request.sessionId, (current) => {
        if (
          current?.id !== request.sessionId ||
          readingCompletedResult ||
          current.messages.some(
            (message) =>
              message.id === request.optimisticId ||
              (message.role === "user" && message.content === request.text),
          )
        )
          return current;
        return {
          ...current,
          messages: [
            ...current.messages,
            {
              id: request.optimisticId,
              role: "user",
              content: request.text,
              attachments: request.attachments,
            },
          ],
        };
      });
    }
    try {
      let result: AIChatSendResult | undefined;
      try {
        result =
          dispatchingContinuation && resumeTaskId
            ? await continueAiChatOutput(
                request.sessionId,
                resumeTaskId,
                mode.revision,
                {
                  signal: controller.signal,
                  pollSignal: pollController.signal,
                  onTaskStart: (startedAfterSequence) => {
                    trackedTaskId = resumeTaskId;
                    if (!ownsUi()) return;
                    outputResumeCursors.current.set(request.sessionId, {
                      taskId: resumeTaskId,
                      afterSequence: startedAfterSequence,
                    });
                    sessionTasks.update(request.sessionId, {
                      taskId: resumeTaskId,
                    });
                    const continuedRequest: typeof request = {
                      ...request,
                      outputAfterSequence: startedAfterSequence,
                    };
                    persistChatTask(resumeTaskId, continuedRequest);
                  },
                },
              )
            : resumeTaskId
              ? await resumeAiChatMessageTask(request.sessionId, resumeTaskId, {
                  signal: controller.signal,
                  pollSignal: pollController.signal,
                  ...(afterSequence !== undefined ? { afterSequence } : {}),
                })
              : attachmentIds.length > 0
                ? await sendAiChatMessage(
                    request.sessionId,
                    request.text,
                    request.model,
                    request.depth,
                    request.presetId,
                    attachmentIds,
                    {
                      signal: controller.signal,
                      pollSignal: pollController.signal,
                      skillIds: request.skillIds,
                      onTaskStart: (taskId) => {
                        trackedTaskId = taskId;
                        if (ownsUi())
                          sessionTasks.update(request.sessionId, { taskId });
                        if (typeof window !== "undefined")
                          persistChatTask(taskId, request);
                        if (ownsUi())
                          void flushSteering(request.sessionId, taskId);
                      },
                    },
                  )
                : await sendAiChatMessage(
                    request.sessionId,
                    request.text,
                    request.model,
                    request.depth,
                    request.presetId,
                    undefined,
                    {
                      signal: controller.signal,
                      pollSignal: pollController.signal,
                      skillIds: request.skillIds,
                      onTaskStart: (taskId) => {
                        trackedTaskId = taskId;
                        if (ownsUi())
                          sessionTasks.update(request.sessionId, { taskId });
                        if (typeof window !== "undefined")
                          persistChatTask(taskId, request);
                        if (ownsUi())
                          void flushSteering(request.sessionId, taskId);
                      },
                    },
                  );
      } catch (reason) {
        const completedError = reason as {
          category?: string;
          task_id?: string;
        };
        if (completedError?.category !== "completed_result_unavailable")
          throw reason;
        if (typeof completedError.task_id === "string")
          trackedTaskId = completedError.task_id;
      }
      if (!ownsUi()) return;
      // 任务已完成。异常结果只能读取同一任务，不能恢复成待重发请求。
      const completion = result as Partial<AIChatSendResult> | undefined;
      const assistant = completion?.assistant_message;
      const resultTrace = completion?.trace;
      const hasAnswer =
        typeof assistant?.content === "string" &&
        Boolean(assistant.content.trim());
      const completeFields = Boolean(
        typeof assistant?.id === "string" &&
          typeof completion?.user_message?.id === "string" &&
          typeof completion?.user_message?.content === "string" &&
          completion?.session?.id === request.sessionId &&
          typeof resultTrace?.id === "string" &&
          Array.isArray(resultTrace?.tool_runs),
      );
      const issue = !completeFields
        ? "任务已完成，但回复数据不完整。已保留已有内容和执行记录。"
        : !hasAnswer
          ? "任务已完成，但未返回回答正文。已保留已有内容和执行记录。"
          : null;
      const messageId =
        typeof assistant?.id === "string" &&
        assistant.id &&
        !assistant.id.startsWith("stream-")
          ? assistant.id
          : `completed-${trackedTaskId ?? request.optimisticId}`;
      resumeRetryRef.current.delete(request.sessionId);
      markTaskCompleted(request.sessionId, trackedTaskId);
      if (issue) rememberCompletedResult(request, trackedTaskId, issue);
      else forgetCompletedResult(request.sessionId, trackedTaskId);
      if (activeSessionIdRef.current === request.sessionId) {
        setCanRetry(false);
        setError((current) =>
          readingCompletedResult || current === RESUME_RETRY_NOTICE
            ? null
            : current,
        );
        setMotionMessageIds([messageId]);
      }
      const requestMessageId = resolveMessageId(
        request.sessionId,
        request.optimisticId,
      );
      updateSession(request.sessionId, (current) => {
        if (current?.id !== request.sessionId) return current;
        const streamId = trackedTaskId ? `stream-${trackedTaskId}` : null;
        const stream = streamId
          ? current.messages.find((message) => message.id === streamId)
          : [...current.messages]
              .reverse()
              .find((message) => message.id.startsWith("stream-"));
        const streamTrace = streamId
          ? current.traces.find((trace) => trace.id === streamId)
          : [...current.traces]
              .reverse()
              .find((trace) => trace.id.startsWith("stream-"));
        const observedRuns = [...(streamTrace?.tool_runs ?? [])];
        const finalRuns = resultTrace?.tool_runs?.map((run) => {
          const index = observedRuns.findIndex((observed) =>
            run.call_id && observed.call_id
              ? run.call_id === observed.call_id
              : run.tool_name === observed.tool_name &&
                run.phase === observed.phase,
          );
          if (index < 0) return run;
          const observed = observedRuns.splice(index, 1)[0];
          // 只补充事件关联和时间；最终业务结果始终来自后端完成轨迹。
          return {
            ...run,
            task_id: run.task_id ?? observed.task_id,
            session_id: run.session_id ?? observed.session_id,
            sequence: run.sequence ?? observed.sequence,
            call_id: run.call_id ?? observed.call_id,
            created_at: run.created_at ?? observed.created_at,
            started_at: run.started_at ?? observed.started_at,
            finished_at: run.finished_at ?? observed.finished_at,
          };
        });
        const finalTrace: AIAgentTrace = {
          ...streamTrace,
          ...resultTrace,
          id:
            typeof resultTrace?.id === "string" &&
            resultTrace.id &&
            !resultTrace.id.startsWith("stream-")
              ? resultTrace.id
              : `completed-trace-${trackedTaskId ?? request.optimisticId}`,
          preset_id: resultTrace?.preset_id || current.preset_id,
          status: "completed",
          steps:
            typeof resultTrace?.steps === "number" &&
            (resultTrace.steps > 0 || !issue)
              ? resultTrace.steps
              : (streamTrace?.steps ?? 0),
          tool_runs:
            Array.isArray(finalRuns) && (finalRuns.length > 0 || !issue)
              ? finalRuns
              : (streamTrace?.tool_runs ?? []),
        };
        const user = completion?.user_message;
        const userMessage: AIChatMessage = {
          ...user,
          id:
            typeof user?.id === "string" && user.id
              ? user.id
              : requestMessageId,
          role: "user",
          content:
            typeof user?.content === "string" ? user.content : request.text,
          attachments: Array.isArray(user?.attachments)
            ? user.attachments
            : request.attachments,
        };
        const assistantMessage: AIChatMessage = {
          ...assistant,
          id: messageId,
          role: "assistant",
          content: hasAnswer ? assistant!.content : (stream?.content ?? ""),
          reasoning_content:
            typeof assistant?.reasoning_content === "string"
              ? assistant.reasoning_content
              : stream?.reasoning_content,
          model:
            typeof assistant?.model === "string"
              ? assistant.model
              : (stream?.model ?? request.model),
          trace_id: finalTrace.id,
          tool_runs: Array.isArray(assistant?.tool_runs)
            ? assistant.tool_runs
            : finalTrace.tool_runs,
        };
        let replacedUser = false;
        const messages = current.messages
          .filter(
            (message) =>
              !message.id.startsWith("stream-") && message.id !== messageId,
          )
          .flatMap((message) => {
            if (
              message.id !== request.optimisticId &&
              message.id !== requestMessageId &&
              message.id !== userMessage.id
            )
              return [message];
            if (replacedUser) return [];
            replacedUser = true;
            return [userMessage];
          });
        if (
          !replacedUser &&
          (!(readingCompletedResult || outputContinuation) ||
            typeof user?.id === "string")
        )
          messages.push(userMessage);
        messages.push(assistantMessage);
        return {
          ...current,
          ...(completion?.session?.id === current.id ? completion.session : {}),
          active_task: null,
          resumable_output_task_id: null,
          messages,
          traces: [
            ...current.traces.filter(
              (trace) =>
                !trace.id.startsWith("stream-") && trace.id !== finalTrace.id,
            ),
            finalTrace,
          ],
        };
      });
      aliasMessage(
        request.sessionId,
        request.optimisticId,
        typeof completion?.user_message?.id === "string"
          ? completion.user_message.id
          : requestMessageId,
      );
      try {
        await refreshSessions();
      } catch (reason) {
        if (ownsUi() && activeSessionIdRef.current === request.sessionId) {
          setCanRetry(false);
          setError(
            `回复已完成，但对话列表刷新失败：${
              reason instanceof Error ? reason.message : "请稍后刷新对话列表。"
            }`,
          );
        }
      }
    } catch (reason) {
      const category =
        reason instanceof Error
          ? (
              reason as Error & {
                category?: string;
              }
            ).category
          : undefined;
      if (!ownsUi() || category === "detached") {
        // The backend may still own and complete this task. Keep its persisted
        // identity and optimistic message so the view can resume polling it.
        return;
      }
      if (readingCompletedResult) {
        if (activeSessionIdRef.current === request.sessionId) {
          setCanRetry(false);
          setError(
            `完成结果读取失败：${reason instanceof Error ? reason.message : "请稍后读取。"}`,
          );
        }
        return;
      }
      if (
        category === "cancel_unconfirmed" ||
        category === "resume_unconfirmed"
      ) {
        const previous = resumeRetryRef.current.get(request.sessionId);
        const sameTask = previous?.taskId === trackedTaskId;
        const failures = sameTask ? previous.failures + 1 : 1;
        resumeRetryRef.current.set(request.sessionId, {
          taskId: trackedTaskId,
          failures,
          request,
          notBefore:
            Date.now() + Math.min(5000, 500 * 2 ** Math.min(failures - 1, 4)),
          // Keep an unconfirmed stop (user or timeout) alive across retries;
          // otherwise the reconnect silently resumes a task the user stopped.
          cancel:
            category === "cancel_unconfirmed" ||
            controller.signal.aborted ||
            (sameTask && previous.cancel),
        });
        // Keep already displayed content; the API deduplicates replayed events.
        const previousTimer = resumeTimersRef.current.get(request.sessionId);
        if (previousTimer !== undefined) window.clearTimeout(previousTimer);
        resumeTimersRef.current.delete(request.sessionId);
        retryScheduled = failures <= 3 && Boolean(trackedTaskId);
        if (retryScheduled) {
          const retry = resumeRetryRef.current.get(request.sessionId)!;
          const timer = window.setTimeout(
            () => {
              resumeTimersRef.current.delete(request.sessionId);
              if (
                !ownsUi() ||
                resumeRetryRef.current.get(request.sessionId) !== retry ||
                sessionTasks.tasks.current.has(request.sessionId)
              )
                return;
              void runSubmission(request, trackedTaskId);
              if (retry.cancel) {
                sessionTasks.update(request.sessionId, { stopping: true });
                sessionTasks.tasks.current
                  .get(request.sessionId)
                  ?.controller.abort();
              }
            },
            Math.max(0, retry.notBefore - Date.now()),
          );
          resumeTimersRef.current.set(request.sessionId, timer);
        }
        if (activeSessionIdRef.current === request.sessionId) {
          setCanRetry(false);
          setError((current) =>
            current === RESUME_RETRY_NOTICE ? null : current,
          );
        }
        setResumeRetryTick((value) => value + 1);
        return;
      }
      resumeRetryRef.current.delete(request.sessionId);
      clearPersistedChatTask(request.sessionId, trackedTaskId);
      if (activeSessionIdRef.current === request.sessionId)
        setMotionMessageIds([]);
      updateSession(request.sessionId, (current) =>
        current?.id === request.sessionId
          ? {
              ...current,
              messages: current.messages.filter(
                (item) =>
                  item.id !== request.optimisticId &&
                  !item.id.startsWith("stream-"),
              ),
              traces: current.traces.filter(
                (item) => !item.id.startsWith("stream-"),
              ),
            }
          : current,
      );
      if (category === "interrupted" && !controller.signal.aborted) {
        try {
          const session = await getAiChatSession(request.sessionId);
          if (!ownsUi()) return;
          if (
            session.id === request.sessionId &&
            !session.active_task &&
            session.resumable_output_task_id === trackedTaskId &&
            trackedTaskId
          ) {
            updateSession(request.sessionId, (current) =>
              current
                ? {
                    ...current,
                    resumable_output_task_id: trackedTaskId,
                    resumable_output_usage:
                      session.resumable_output_usage ?? null,
                    resumable_output_mode:
                      session.resumable_output_mode ?? null,
                    resumable_output_revision:
                      session.resumable_output_revision ?? null,
                  }
                : current,
            );
            if (activeSessionIdRef.current === request.sessionId)
              setError(null);
            return;
          }
        } catch {
          // No authoritative candidate: do not offer output continuation.
        }
      }
      if (outputContinuation) {
        // A rejected continuation must never populate the ordinary resend flow.
        if (activeSessionIdRef.current === request.sessionId) {
          setCanRetry(false);
          const code =
            reason instanceof Error && "code" in reason ? reason.code : null;
          setError(
            code === "resume_cancelled" || category === "cancelled"
              ? "已取消：原任务不能继续。"
              : code === "resume_unavailable"
                ? "已失效：此续写入口不再可用。请重新打开对话查看当前状态。"
                : reason instanceof Error
                  ? reason.message
                  : "无法确认续写状态，请重新打开对话。",
          );
        }
        return;
      }
      const failed: FailedChatRequest = {
        request,
        message:
          reason instanceof Error
            ? reason.message
            : "Agent 暂时无法完成检索，请稍后重试。",
        retryable:
          !(reason instanceof Error) ||
          (
            reason as Error & {
              retryable?: boolean;
            }
          ).retryable !== false,
      };
      if (activeSessionIdRef.current === request.sessionId) {
        restoreFailedRequest(failed);
      } else if (deletedSessionIdsRef.current.has(request.sessionId)) {
      } else {
        // The user switched conversations meanwhile: keep the draft and
        // attachments with their own session instead of the visible composer,
        // so "重试本次" can never send them to the wrong conversation.
        const stash = failedRequestsRef.current.get(request.sessionId) ?? [];
        failedRequestsRef.current.set(request.sessionId, [...stash, failed]);
      }
    } finally {
      if (continuationTasksRef.current.get(request.sessionId) === task) {
        continuationTasksRef.current.delete(request.sessionId);
      }
      sessionTasks.finish(request.sessionId, task);
      if (
        ownsUi() &&
        !retryScheduled &&
        !readPersistedChatTask(request.sessionId)
      ) {
        const unsent = pendingQueueRef.current.filter(
          (item) =>
            item.sessionId === request.sessionId &&
            !item.steeringTaskId &&
            !steeringInFlightRef.current.has(item.optimisticId),
        );
        for (const item of unsent)
          preserveSteeringDraft(
            item,
            "原任务已结束，未确认的补充指令已保留为草稿。",
          );
        const ids = new Set(unsent.map((item) => item.optimisticId));
        pendingQueueRef.current = pendingQueueRef.current.filter(
          (item) => !ids.has(item.optimisticId),
        );
        persistPendingSteering(request.sessionId);
      }
      if (
        ownsUi() &&
        isPresentRef.current &&
        activeSessionIdRef.current === request.sessionId
      ) {
        window.setTimeout(() => {
          if (
            !ownsUi() ||
            !isPresentRef.current ||
            activeSessionIdRef.current !== request.sessionId
          )
            return;
          // Background reconnect attempts must not pull focus back every few
          // seconds; only recover focus that was lost with the stop button.
          const focused = document.activeElement;
          if (retryScheduled && focused && focused !== document.body) return;
          focusIfPresent(textareaRef.current);
        }, 0);
      }
    }
  }
  useEffect(() => {
    if (loading || !active || active.resumable_output_task_id) return;
    const taskId = sessionTasks.tasks.current.get(active.id)?.taskId;
    const cursor = outputResumeCursors.current.get(active.id);
    if (
      cursor &&
      (cursor.taskId === taskId || cursor.taskId === active.active_task?.id)
    )
      return;
    restorePendingSteering(active.id);
    if (taskId) void flushSteering(active.id, taskId);
    else {
      const request = pendingQueueRef.current.find(
        (item) => item.sessionId === active.id,
      );
      if (request?.steeringTaskId)
        void flushSteering(active.id, request.steeringTaskId);
    }
  }, [active?.id, loading, busy]);
  useEffect(() => {
    if (
      loading ||
      !active ||
      active.resumable_output_task_id ||
      sessionTasks.tasks.current.has(active.id) ||
      completedResultIssuesRef.current.has(active.id) ||
      resumeTimersRef.current.has(active.id)
    )
      return;
    const persisted = readPersistedChatTask(active.id);
    if (!persisted) return;
    const retry = resumeRetryRef.current.get(active.id);
    const retryMatchesTask = retry?.taskId === persisted.taskId;
    if (retryMatchesTask && retry.failures > 3) return;
    if (retryMatchesTask && retry.notBefore > Date.now()) {
      const timer = window.setTimeout(
        () => setResumeRetryTick((value) => value + 1),
        retry.notBefore - Date.now(),
      );
      return () => window.clearTimeout(timer);
    }
    void runSubmission(persisted.request, persisted.taskId);
    if (retryMatchesTask && retry.cancel) {
      // runSubmission installs its AbortController synchronously; abort it so
      // the resumed poll re-sends the stop request once the backend answers.
      sessionTasks.update(active.id, { stopping: true });
      sessionTasks.tasks.current.get(active.id)?.controller.abort();
    }
  }, [
    active?.id,
    active?.active_task?.id,
    loading,
    busy,
    resumeRetryTick,
    completedResultIssues,
  ]);
  useEffect(() => {
    const reconnect = (event: Event) => {
      const sessionId = (event as CustomEvent<{ sessionId: string }>).detail
        ?.sessionId;
      if (sessionId === activeSessionIdRef.current)
        setResumeRetryTick((value) => value + 1);
    };
    window.addEventListener(CHAT_TASK_CHANGED_EVENT, reconnect);
    return () => window.removeEventListener(CHAT_TASK_CHANGED_EVENT, reconnect);
  }, []);
  const submit = async (content: string) => {
    let text =
      content.trim() ||
      (attachments.length > 0 ? "请总结并分析这些附件。" : "");
    if (Array.from(text).length > 4000) {
      setCanRetry(false);
      setError("问题最多 4000 字符，请删减后再发送。");
      return;
    }
    if (!text || attachmentBusy || !active || !selectedPresetId) return;
    if (maskingRef.current) return;
    if (continuationTasksRef.current.has(active.id)) {
      setCanRetry(false);
      setError("当前正恢复纯文本回复，补充未发送；请等待结束后重新发送。");
      return;
    }
    const completedIssue = completedResultIssuesRef.current.get(active.id);
    if (completedIssue?.request?.text === text) {
      setCanRetry(false);
      setError("本次任务已完成，请读取已有结果；也可以发送新的问题。");
      return;
    }
    if (completedIssue) forgetCompletedResult(active.id, completedIssue.taskId);
    let targetSession = active;
    if (active.id.startsWith("draft-")) {
      maskingRef.current = true;
      try {
        targetSession = await createAiChatSession(
          model,
          depth,
          selectedPresetId,
        );
        if (activeSessionIdRef.current !== active.id) return;
        composerBySessionRef.current.set(
          targetSession.id,
          composerBySessionRef.current.get(active.id) ?? {
            draft,
            attachments,
            model,
            depth,
          },
        );
        composerBySessionRef.current.set(active.id, {
          draft: "",
          attachments: [],
        });
        skillsBySession.current.set(targetSession.id, selectedSkills);
        applySession(targetSession);
      } catch (reason) {
        setError(
          reason instanceof Error
            ? reason.message
            : "无法创建对话，草稿已保留。",
        );
        return;
      } finally {
        maskingRef.current = false;
      }
    }
    if (mayContainCredential(text)) {
      const origin = targetSession.id;
      maskingRef.current = true;
      try {
        text = (await maskAiConfigInput(origin, { content: text })).text;
        if (activeSessionIdRef.current !== origin) return;
      } catch {
        setError(
          "本地脱敏未完成，消息尚未发送。请重试，或到设置 → 账户与连接中保存配置。",
        );
        return;
      } finally {
        maskingRef.current = false;
      }
    }
    if (!busy && readPersistedChatTask(targetSession.id)) {
      setError(
        resumeRetryRef.current.get(targetSession.id)?.failures &&
          resumeRetryRef.current.get(targetSession.id)!.failures > 3
          ? "任务状态尚未确认，请先读取任务状态，或新建对话。"
          : "这段对话仍有任务在运行，正在重新连接，请稍候。",
      );
      return;
    }
    pendingMessageCounterRef.current += 1;
    const optimisticId = `pending-${Date.now()}-${pendingMessageCounterRef.current}`;
    const selectedAttachments = attachments;
    const optimistic: AIChatMessage = {
      id: optimisticId,
      role: "user",
      content: text,
      attachments: selectedAttachments,
    };
    const request: PendingChatRequest = {
      sessionId: targetSession.id,
      text,
      optimisticId,
      attachments: selectedAttachments,
      model,
      depth,
      presetId: selectedPresetId,
      skillIds: selectedSkills.filter((id) =>
        skills.some((skill) => skill.id === id && skill.enabled),
      ),
    };
    stickToBottomRef.current = true;
    setMotionMessageIds([optimisticId]);
    setActive((current) =>
      current?.id === request.sessionId
        ? { ...current, messages: [...current.messages, optimistic] }
        : current,
    );
    setDraft((current) => (current === draft ? "" : current));
    setAttachments([]);
    if (!sessions.some((session) => session.id === targetSession.id)) {
      setSessions((current) => [
        { ...targetSession, title: text.slice(0, 36), task_state: "running" },
        ...current,
      ]);
    }
    setError(null);
    setCanRetry(false);
    const running = sessionTasks.tasks.current.get(request.sessionId);
    if (running) {
      if (running.stopping) {
        preserveSteeringDraft(
          request,
          "当前任务正在停止，补充指令已保留为草稿。",
        );
        return;
      }
      request.steeringTaskId = running.taskId ?? undefined;
      pendingQueueRef.current.push(request);
      persistPendingSteering(request.sessionId);
      if (running.taskId) void flushSteering(request.sessionId, running.taskId);
      window.setTimeout(() => focusIfPresent(textareaRef.current), 0);
      return;
    }
    void runSubmission(request);
  };
  useEffect(() => {
    const prompt = sidebarAutoSubmitRef.current;
    if (
      !prompt ||
      !visible ||
      loading ||
      !active ||
      !selectedPresetId ||
      window.localStorage.getItem("ai-chat-new-session") === "true" ||
      window.localStorage.getItem("ai-chat-pending-session")
    )
      return;
    sidebarAutoSubmitRef.current = null;
    submit(prompt);
  }, [active, visible, loading, selectedPresetId, submit]);
  const toggleActivity = () => {
    campusPanel.close();
    const input = textareaRef.current;
    const selectionStart = input?.selectionStart ?? null;
    const selectionEnd = input?.selectionEnd ?? null;
    setConfigPage(null);
    setSideOpen((open) => !open);
    if (restoreComposerFocusRef.current) {
      window.requestAnimationFrame(() => {
        if (
          focusIfPresent(input) &&
          selectionStart !== null &&
          selectionEnd !== null
        ) {
          input?.setSelectionRange(selectionStart, selectionEnd);
        }
      });
    }
  };
  const closeActivity = () => {
    setSideOpen(false);
    window.requestAnimationFrame(() =>
      focusIfPresent(activityToggleRef.current),
    );
  };
  const removeSession = async (sessionId: string) => {
    if (!window.confirm("确定删除这段历史对话？")) return;
    try {
      await deleteAiChatSession(sessionId);
      deletedSessionIdsRef.current.add(sessionId);
      dropSession(sessionId);
      failedRequestsRef.current.delete(sessionId);
      resumeRetryRef.current.delete(sessionId);
      pendingQueueRef.current = pendingQueueRef.current.filter(
        (request) => request.sessionId !== sessionId,
      );
      window.localStorage.removeItem(`${PENDING_STEERING_PREFIX}${sessionId}`);
      sessionTasks.tasks.current.get(sessionId)?.pollController.abort();
      const remaining = await refreshSessions();
      if (sessionId !== active?.id) return;
      if (remaining[0]) await openSession(remaining[0].id);
      else await newSession();
      window.requestAnimationFrame(() => focusIfPresent(textareaRef.current));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "删除对话失败");
    }
  };
  const selectedPreset =
    presets.find((preset) => preset.id === selectedPresetId) ?? null;
  const hasMessages = Boolean(active?.messages.length);
  const visibleBusy = busy;
  const candidate = active?.resumable_output_task_id;
  const revision = active?.resumable_output_revision;
  const continuationTaskId =
    !loading &&
    !busy &&
    typeof candidate === "string" &&
    candidate.trim() &&
    typeof revision === "string" &&
    revision.length === 64 &&
    !/[^a-f0-9]/.test(revision)
      ? candidate
      : null;
  const completedResultIssue = active
    ? completedResultIssues.get(active.id)
    : null;
  const uncertainTask = active ? resumeRetryRef.current.get(active.id) : null;
  const taskStatusUnknown = Boolean(
    uncertainTask && uncertainTask.failures > 3,
  );
  const hasUnansweredMessage = Boolean(
    !loading &&
      !taskStatusUnknown &&
      !visibleBusy &&
      !error &&
      !canRetry &&
      !completedResultIssue &&
      !continuationTaskId &&
      active &&
      !failedRequestsRef.current.has(active.id) &&
      active.messages[active.messages.length - 1]?.role === "user",
  );
  const hasVisibleStream = Boolean(
    active?.messages.some(
      (message) =>
        message.id.startsWith("stream-") && Boolean(message.content.trim()),
    ),
  );
  // Streaming deltas are kept quiet by aria-live="off" on the stream bubble
  // (AIChatMessageBubble). aria-busy on this live region is avoided on purpose:
  // NVDA/JAWS on Chromium never announce the region after busy clears.
  // 运行中的临时轨迹（stream-<task>）；任务标识尚未回传时取最近一条临时轨迹。
  // 不用 Array.prototype.findLast/at：旧版 WKWebView 未实现。
  const liveStreamTrace = useMemo(() => {
    const traces = active?.traces ?? [];
    if (runningTaskId) {
      const exact = traces.find(
        (trace) => trace.id === `stream-${runningTaskId}`,
      );
      if (exact) return exact;
    }
    for (let index = traces.length - 1; index >= 0; index -= 1) {
      if (traces[index].id.startsWith("stream-")) return traces[index];
    }
    return null;
  }, [active?.traces, runningTaskId]);
  const currentLiveStatus =
    liveStatus && liveStatus.taskId === runningTaskId
      ? liveStatus.status
      : null;
  const tracesById = useMemo(
    () => new Map(active?.traces.map((trace) => [trace.id, trace]) ?? []),
    [active?.traces],
  );
  const navigationSessions = sessions.map((session) => {
    // 每段对话独立执行；切换页面不能让旧列表的完成状态覆盖在途任务。
    if (
      sessionTasks.tasks.current.has(session.id) ||
      resumeTimersRef.current.has(session.id) ||
      (session.id === active?.id && visibleBusy)
    )
      return { ...session, task_state: "running" as const };
    if (resumeRetryRef.current.has(session.id))
      return { ...session, task_state: "unknown" as const };
    return session;
  });
  return (
    <ContentReveal
      as="main"
      sequence="manual"
      className="ai-workspace"
      data-navigation-open={historyOpen}
      onDragEnter={handleDragEnter}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
    >
      <div
        style={{ ...paneStyle, ...mainSidebar.style }}
        className={
          sideOpen && !configPage && !campusPanel.open
            ? "ai-workspace-body has-side-panel"
            : "ai-workspace-body activity-closed"
        }
      >
        {
          <AIWorkspaceNavigation
            open={historyOpen}
            onClose={() => setHistoryOpen(false)}
            onBack={onBack}
            onOpenSettings={onOpenSettings ?? onBack}
            onNew={() => {
              setConfigPage(null);
              void newSession();
            }}
            presets={presets}
            selectedPresetId={selectedPresetId}
            onSelectPreset={setSelectedPresetId}
            sessions={navigationSessions}
            activeSessionId={active?.id}
            onOpenSession={(id) => {
              setConfigPage(null);
              void openSession(id);
            }}
            onDeleteSession={(id) => void removeSession(id)}
            browserOpen={browserOpen}
            onBrowser={toggleBrowser}
            page={configPage}
            onPage={(page) => {
              campusPanel.close();
              setConfigPage(page);
            }}
          />
        }

        <div
          className="ai-pane-resizer ai-pane-resizer-left"
          role="separator"
          aria-label="调整历史会话栏宽度"
          aria-orientation="vertical"
          aria-valuemin={192}
          aria-valuemax={340}
          aria-valuenow={mainSidebar.width}
          tabIndex={0}
          onPointerDown={(event) => mainSidebar.begin("resize", event, "left")}
          onKeyDown={(event) => {
            if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key))
              return;
            event.preventDefault();
            mainSidebar.resize(
              event.key === "Home"
                ? 192
                : event.key === "End"
                  ? 340
                  : mainSidebar.width +
                    (event.key === "ArrowRight" ? 1 : -1) *
                      (event.shiftKey ? 24 : 8),
            );
          }}
        >
          <span aria-hidden="true" />
        </div>
        <AnimatePresence>
          {historyOpen && (
            <motion.button
              type="button"
              className="ai-drawer-backdrop ai-sidebar-backdrop"
              aria-label="关闭对话导航"
              tabIndex={-1}
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: motionDuration.control }}
              onClick={() => setHistoryOpen(false)}
            />
          )}
        </AnimatePresence>

        {configPage && (
          <AIWorkspacePanel
            key={configPage}
            page={configPage}
            onClose={() => setConfigPage(null)}
            skills={skills}
            onSkillsSaved={(result) => {
              setPresets(result.items);
              setSkills(result.skills ?? []);
              changeSelectedSkills(
                selectedSkills.filter((id) =>
                  result.skills?.some(
                    (skill) => skill.id === id && skill.enabled,
                  ),
                ),
              );
            }}
            sessions={navigationSessions}
            onOpenSession={(id) => {
              setConfigPage(null);
              void openSession(id);
            }}
            workspace={workspace}
            workspaceBusy={workspaceBusy}
            workspaceError={workspaceError}
            onPickWorkspace={() => void changeWorkspace("pick")}
            onClearWorkspace={() => void changeWorkspace("clear")}
          />
        )}
        <section
          hidden={Boolean(configPage)}
          ref={conversationRef}
          style={readingStyle}
          className={
            hasMessages
              ? "ai-conversation has-messages"
              : "ai-conversation is-empty"
          }
          aria-label="AI Agent 对话"
        >
          <header
            className="ai-conversation-header"
            data-page-reveal-part="heading"
          >
            <Button
              variant="ghost"
              size="icon"
              className="ai-panel-toggle ai-left-toggle"
              aria-label="打开对话导航"
              onClick={() => setHistoryOpen(true)}
            >
              <PanelLeftOpen />
            </Button>
            <div className="ai-conversation-heading">
              <img src={aiAgentLogo} alt="" aria-hidden="true" />
              <span>
                <span className="ai-header-agent">
                  {selectedPreset?.name ?? "学习 Agent"}
                </span>
                <strong>{active?.title ?? "新对话"}</strong>
              </span>
            </div>
            <Button
              ref={activityToggleRef}
              variant={sideOpen ? "outline" : "ghost"}
              size="sm"
              className="ai-activity-toggle"
              aria-expanded={sideOpen && !configPage}
              aria-controls="ai-side-panel"
              aria-label="切换辅助侧栏"
              title="执行轨迹"
              onPointerDown={() => {
                restoreComposerFocusRef.current =
                  document.activeElement === textareaRef.current;
              }}
              onClick={toggleActivity}
            >
              <PanelRightOpen aria-hidden="true" />
            </Button>
          </header>

          {active && continuationTaskId && revision && (
            <section
              className="ai-result-notice ai-resume-notice"
              aria-label="续写原回答"
            >
              <div className="ai-resume-notice-head">
                <div className="ai-resume-notice-title">
                  <strong className="ai-resume-badge">可继续</strong>
                  <p>上一次回答中断，可以从原任务继续。</p>
                </div>
                <Button
                  type="button"
                  variant="default"
                  size="sm"
                  className="ai-resume-cta"
                  onClick={() => {
                    if (
                      activeSessionIdRef.current !== active.id ||
                      sessionTasks.tasks.current.has(active.id)
                    )
                      return;
                    setError(null);
                    void runSubmission(
                      {
                        sessionId: active.id,
                        // The backend owns the original message; do not guess
                        // which message belongs to the task from chat history.
                        text: "",
                        optimisticId: `output-user-${continuationTaskId}`,
                        attachments: [],
                        model: active.model as AIModel,
                        depth: active.thinking_depth,
                        presetId: active.preset_id,
                      },
                      continuationTaskId,
                      { revision },
                    );
                    focusIfPresent(textareaRef.current);
                  }}
                >
                  继续回答
                </Button>
              </div>
              <ResumeDetails session={active} />
            </section>
          )}

          {dragActive && (
            <div className="ai-file-drop-overlay" role="status">
              <div>
                <strong>将文件拖拽到这里</strong>
                <span>
                  支持 TXT、Markdown、CSV / JSON、常见代码文件与图片；2GB
                  是摄取上限，附件摘要和可分析内容受限
                </span>
              </div>
            </div>
          )}

          <ContentReveal
            variant="detail"
            ready={!loading}
            className="ai-chat-thread"
            data-page-reveal-part="thread"
            role="log"
            aria-live="polite"
            onScroll={(event) => {
              const thread = event.currentTarget;
              const distanceFromBottom =
                thread.scrollHeight - thread.scrollTop - thread.clientHeight;
              const nearBottom = distanceFromBottom < 48;
              if (nearBottom) {
                stickToBottomRef.current = true;
                setShowScrollBottom(false);
              } else if (
                thread.scrollTop <
                lastThreadScrollTopRef.current - 2
              ) {
                stickToBottomRef.current = false;
                if (distanceFromBottom > 160) setShowScrollBottom(true);
              }
              lastThreadScrollTopRef.current = thread.scrollTop;
            }}
          >
            {loading ? (
              <motion.div
                className="ai-thinking ai-initial-loading"
                role="status"
                initial={shouldReduceMotion ? false : { opacity: 0.72 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                transition={{ duration: motionDuration.enter }}
              >
                <span aria-hidden="true" />
                正在准备本地学习 Agent…
              </motion.div>
            ) : !hasMessages ? (
              <div className="ai-chat-empty">
                <img
                  className="ai-chat-empty-illustration"
                  src={aiChatNewIllustration}
                  alt=""
                  aria-hidden="true"
                />
                <h1>{"今天想一起完成什么？"}</h1>
                <p>
                  {selectedPreset?.name ?? "学习 Agent"}
                  会按需调用只读工具，查询课程、课程文件、截止日期、消息和资料树；每一步都可在
                  Activity 中核验。
                </p>
                {aiKeySaved === false && (
                  <>
                    <p>尚未连接 AI 模型。可以先填写问题，连接后再发送。</p>
                    <Button
                      type="button"
                      className="self-center"
                      onClick={() => {
                        requestSchoolModelSetup();
                        if (onOpenSettings) onOpenSettings();
                        else window.location.hash = "/settings";
                      }}
                    >
                      申请并连接学校模型
                    </Button>
                  </>
                )}
                {contextTitle && (
                  <span className="ai-context-chip">来自：{contextTitle}</span>
                )}
                <div className="ai-chat-starters">
                  {starters.map((starter) => (
                    <button
                      key={starter}
                      type="button"
                      onClick={() => void submit(starter)}
                    >
                      <span>{starter}</span>
                      <ArrowUp aria-hidden="true" />
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="ai-chat-messages">
                {active?.messages.map((message) => {
                  const streaming = message.id.startsWith("stream-");
                  // 还没有正文的流式占位由下方的运行卡片表示，避免出现空白气泡。
                  if (streaming && !message.content.trim()) return null;
                  // 流式消息与其临时轨迹共用 stream-<task> 标识，正文出现后执行详情不丢失。
                  const trace = streaming
                    ? tracesById.get(message.id)
                    : message.trace_id
                      ? tracesById.get(message.trace_id)
                      : null;
                  return (
                    <AIChatMessageBubble
                      key={message.id}
                      message={message}
                      sessionId={active.id}
                      trace={trace}
                      agentName={selectedPreset?.name ?? "学习 Agent"}
                      onOpenActivity={openActivity}
                      onRevealAttachment={revealAttachment}
                      showCodeLineNumbers={preferences.ai_code_line_numbers}
                      animateEntry={motionMessageIds.includes(message.id)}
                      queued={false}
                      running={streaming && visibleBusy}
                      startedAt={streaming ? runningStartedAt : undefined}
                      liveStatus={streaming ? currentLiveStatus : undefined}
                    />
                  );
                })}
                <AIChatOperationReceipts
                  key={active?.id}
                  receipts={active?.operation_receipts}
                  onOpen={(url) => {
                    void openExternal(url).catch((reason) =>
                      setError(
                        reason instanceof Error
                          ? reason.message
                          : "填写链接未打开",
                      ),
                    );
                  }}
                />
                {taskStatusUnknown && uncertainTask && (
                  <section
                    role="status"
                    aria-label="AI 任务状态提示"
                    className="ai-reply-notice"
                  >
                    <p>暂时无法确认任务状态，已保留已有内容。</p>
                    <Button
                      type="button"
                      size="sm"
                      disabled={busy}
                      onClick={() => {
                        if (uncertainTask.taskId)
                          void runSubmission(
                            uncertainTask.request,
                            uncertainTask.taskId,
                          );
                      }}
                    >
                      读取任务状态
                    </Button>
                  </section>
                )}
                {hasUnansweredMessage && (
                  <section
                    className="ai-result-notice"
                    role="status"
                    aria-label="AI 回复提示"
                  >
                    <p>这条消息暂无回复。</p>
                    <Button
                      type="button"
                      variant="link"
                      size="sm"
                      onClick={openActivity}
                    >
                      查看执行记录
                    </Button>
                  </section>
                )}
                {completedResultIssue && (
                  <section
                    className="ai-result-notice"
                    role="status"
                    aria-label="AI 结果提示"
                    data-completed-task-id={
                      completedResultIssue.taskId ?? undefined
                    }
                  >
                    <p>{completedResultIssue.message}</p>
                    <Button
                      type="button"
                      variant="link"
                      size="sm"
                      disabled={busy}
                      onClick={() => {
                        if (completedResultIssue.taskId)
                          void runSubmission(
                            completedResultIssue.request ?? {
                              sessionId: active!.id,
                              text: "",
                              optimisticId: `completed-user-${completedResultIssue.taskId}`,
                              attachments: [],
                              model,
                              depth,
                              presetId: selectedPresetId,
                            },
                            completedResultIssue.taskId,
                          );
                        else void openSession(active!.id);
                      }}
                    >
                      读取结果
                    </Button>
                  </section>
                )}
                <AnimatePresence>
                  {visibleBusy && !hasVisibleStream && (
                    <motion.div
                      className="ai-inline-execution ai-message ai-message-assistant"
                      initial={
                        shouldReduceMotion ? false : { opacity: 0.72, y: 3 }
                      }
                      animate={{ opacity: 1, y: 0 }}
                      exit={{ opacity: 0, y: 2 }}
                      transition={{
                        duration: motionDuration.control,
                        ease: motionEase.out,
                      }}
                    >
                      <div className="ai-message-body">
                        <header className="ai-message-author">
                          <img src={aiAgentLogo} alt="" aria-hidden="true" />
                          <strong>
                            {selectedPreset?.name ?? "学习 Agent"}
                          </strong>
                        </header>
                        <InlineAgentExecution
                          running
                          trace={liveStreamTrace}
                          startedAt={runningStartedAt}
                          liveStatus={currentLiveStatus}
                          agentName={selectedPreset?.name ?? "学习 Agent"}
                          onOpenActivity={openActivity}
                        />
                        {active &&
                          configChangeIds(liveStreamTrace?.tool_runs).map(
                            (proposalId) => (
                              <AIConfigChangeCard
                                key={proposalId}
                                sessionId={active.id}
                                proposalId={proposalId}
                              />
                            ),
                          )}
                      </div>
                    </motion.div>
                  )}
                </AnimatePresence>
                <div ref={endRef} />
              </div>
            )}
          </ContentReveal>

          {hasMessages && showScrollBottom && (
            <div className="ai-scroll-bottom-wrap">
              <button
                type="button"
                className="ai-scroll-bottom"
                aria-label="回到最新消息"
                onClick={() => {
                  stickToBottomRef.current = true;
                  setShowScrollBottom(false);
                  endRef.current?.scrollIntoView?.({
                    behavior: shouldReduceMotion ? "auto" : "smooth",
                    block: "end",
                  });
                }}
              >
                <ArrowDown aria-hidden="true" />
                <span>回到最新</span>
              </button>
            </div>
          )}

          <AIChatComposer
            sessionId={active?.id}
            draft={draft}
            workspace={workspace}
            onOpenWorkspace={() => setConfigPage("workspace")}
            onOpenResources={setConfigPage}
            onChangeWorkspace={(action) => void changeWorkspace(action)}
            workspaceBusy={workspaceBusy}
            workspaceError={workspaceError}
            error={error}
            attachmentBusy={attachmentBusy}
            attachments={attachments}
            active={Boolean(active)}
            presets={presets}
            selectedPresetId={selectedPresetId}
            skills={skills}
            selectedSkills={selectedSkills.filter((id) =>
              skills.some((skill) => skill.id === id && skill.enabled),
            )}
            onSelectSkills={changeSelectedSkills}
            model={model}
            depth={depth}
            models={models}
            depths={depths}
            hasMessages={hasMessages}
            sendShortcut={preferences.ai_chat_send_shortcut}
            textareaRef={textareaRef}
            onDraftChange={setDraft}
            onSelectPreset={setSelectedPresetId}
            onModelChange={setModel}
            onDepthChange={setDepth}
            onPickAttachment={() => void pickAttachment()}
            onRemoveAttachment={(id) =>
              setAttachments((current) =>
                current.filter((attachment) => attachment.id !== id),
              )
            }
            onSubmit={(value) => void submit(value)}
            busy={busy}
            stopping={stopping}
            onCancel={cancelCurrentTask}
            retryDisabled={busy}
            onRetry={
              canRetry && draft.trim() && !attachmentBusy
                ? () => submit(draft)
                : undefined
            }
          />
        </section>

        <AIWorkspaceSidePanel
          open={sideOpen && !configPage && !campusPanel.open}
          active={isPresent}
          onClose={closeActivity}
          width={rightWidth}
          onResize={(event) => beginResize("right", event)}
          onResizeKey={(event) => resizeWithKeyboard("right", event)}
          preset={selectedPreset}
          traces={active?.traces ?? []}
          busy={visibleBusy}
          runningTaskId={visibleBusy ? runningTaskId : null}
        />
      </div>
    </ContentReveal>
  );
}
