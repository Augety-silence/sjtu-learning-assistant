import {
  type ReactNode,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { AITaskNotifications } from "@/components/AITaskNotifications";
import { AppShell } from "@/components/AppShell";
import { AppUpdateNotice } from "@/components/AppUpdateNotice";
import type { AssignmentTarget } from "@/components/AssignmentsView";
import type { CalendarEventItem } from "@/components/CalendarView";
import { CampusWorkspace } from "@/components/CampusWorkspace";
import { DeadlinesView } from "@/components/DeadlinesView";
import { FacilityMonitorAlerts } from "@/components/FacilityMonitorAlerts";
import { lazyView } from "@/components/lazyView";
import { MarketSetupDialog } from "@/components/MarketSetupDialog";
import { OverviewView } from "@/components/OverviewView";
import { RetainedView } from "@/components/RetainedView";
import type { SidebarAIRequest } from "@/components/SidebarAssistant";
import { StartupGuide } from "@/components/StartupGuide";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/Button";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/Tabs";
import type { CourseVideoItem } from "@/components/VideosView";
import { WorkspaceTransition } from "@/components/WorkspaceTransition";
import { explainAIReadiness, getAICapabilities } from "@/lib/aiCapabilities";
import { type AIComposerDraft, AIComposerDraftContext } from "@/lib/aiDrafts";
import {
  authorizeUnifiedKeychain,
  cancelTranscriptJob,
  createVideoScreenshotPdf,
  createVideoSlidesPdf,
  getCalendar,
  getCourseMedia,
  getMediaCapabilities,
  getTranscriptJobs,
  getTranscriptLearningSegments,
  getVideoPlayback,
  getVideoSlideImage,
  getVideoSlides,
  getVideoSubtitles,
  invoke,
  nextTranscriptPlaybackSequence,
  prepareTranscriptPlayback,
  retryTranscriptJob,
  revealAcademicExport,
  revealTranscriptArtifact,
  startTranscriptBatch,
  syncAllSubtitles,
  updateTranscriptPlayback,
} from "@/lib/api";
import {
  type BoundedReadRequest,
  createBoundedReadPool,
} from "@/lib/boundedReadPool";
import { uniqueCalendarEventsById } from "@/lib/calendarEvents";
import { applyChatDisplay, SETTINGS_CHANGED_EVENT } from "@/lib/chatDisplay";
import { applyMailResourcePolicy } from "@/lib/mailResourcePolicy";
import { parseMessageLink } from "@/lib/messageLink";
import { useOnboarding } from "@/lib/onboarding";
import { applyThemeMode } from "@/lib/theme";
import type {
  AppCapabilities,
  CalendarEventDto,
  CourseCapabilities,
  CourseMediaItemDto,
  SettingsStatus,
  SyncStatus,
  ThemeMode,
  TranscriptArtifact,
  TranscriptJob,
  ViewName,
} from "@/lib/types";
import { uiClock } from "@/lib/uiClock";
import { useAIBackgroundTasks } from "@/lib/useAIBackgroundTasks";
import { useAppUpdateDiscovery } from "@/lib/useAppUpdateDiscovery";
import { useStartupGuide } from "@/lib/useStartupGuide";

const AIChatView = lazyView(() =>
  import("@/components/AIChatView").then((m) => m.AIChatView),
);
const VideosView = lazyView(
  () => import("@/components/VideosView").then((m) => m.VideosView),
  <section
    className="video-workbench"
    data-state="loading"
    aria-label="课程视频学习工作台"
    aria-busy="true"
  >
    <div role="status" className="state-box">
      正在准备视频工作台
    </div>
  </section>,
);
const SettingsView = lazyView(() =>
  import("@/components/SettingsView").then((m) => m.SettingsView),
);
const CloudDriveView = lazyView(() =>
  import("@/components/CloudDriveView").then((m) => m.CloudDriveView),
);
const KnowledgeCompilerView = lazyView(() =>
  import("@/components/KnowledgeCompilerView").then(
    (m) => m.KnowledgeCompilerView,
  ),
);
const OnboardingWorkspace = lazyView(() =>
  import("@/components/OnboardingWorkspace").then((m) => m.OnboardingWorkspace),
);
const AssignmentsView = lazyView<
  NonNullable<
    Parameters<typeof import("@/components/AssignmentsView").AssignmentsView>[0]
  >
>(() => import("@/components/AssignmentsView").then((m) => m.AssignmentsView));
const CourseMaterialsView = lazyView(() =>
  import("@/components/CourseMaterialsView").then((m) => m.CourseMaterialsView),
);
const MessagesView = lazyView(() =>
  import("@/components/MessagesView").then((m) => m.MessagesView),
);
const CampusWebView = lazyView(() =>
  import("@/components/CampusWebView").then((m) => m.CampusWebView),
);
const ScheduleView = lazyView(() =>
  import("@/components/ScheduleView").then((m) => m.ScheduleView),
);

const views: ViewName[] = [
  "overview",
  "calendar",
  "messages",
  "assignments",
  "materials",
  "videos",
  "backup",
  "knowledge",
  "ai-chat",
  "settings",
  "campus-web",
];
const baseViews: ViewName[] = [
  "overview",
  "calendar",
  "messages",
  "assignments",
  "materials",
  "videos",
  "backup",
  "knowledge",
  "ai-chat",
  "settings",
  "campus-web",
];
// 含未提交草稿的视图：后台同步完成后不自动用 key 重挂。
const draftViews: ViewName[] = ["assignments", "grades", "grading"];
// 同步进行中 sync_status 按 1.2s 轮询；连续失败约 10 次（≥12s）视为状态不可读。
const SYNC_STATUS_FAILURE_LIMIT = 10;
const pageAILabels: Record<ViewName, string> = {
  overview: "概览",
  calendar: "日程",
  messages: "消息",
  assignments: "作业中心",
  materials: "课程资料",
  grades: "成绩",
  roster: "花名册",
  grading: "作业批改",
  videos: "课程视频",
  backup: "交大云盘",
  knowledge: "课程知识库",
  "ai-chat": "AI 助手",
  settings: "设置",
  "campus-web": "校内网页",
};
type ReadRequest = BoundedReadRequest;
// 转写任务的终态集合：没有进行中任务时降低轮询频率，避免无谓后端调用。
// 注意与后端 transcript_service.FINAL_STATES 对齐：saved 是“为播放让路”的暂停态，
// 属于 ACTIVE_STATES，不能当作终态，否则暂停中的任务会饿死轮询。
const transcriptTerminalStatuses = new Set<string>([
  "completed",
  "completed_with_warnings",
  "partial",
  "failed",
  "waiting_for_ai",
  "interrupted",
  "cancelled",
]);
function useBoundedReadRequests(): ReadRequest {
  const pool = useRef<ReadRequest | null>(null);
  if (!pool.current) pool.current = createBoundedReadPool();
  return pool.current;
}
type ScheduleMode = "calendar" | "deadlines";
function initialView(): ViewName {
  const requested = window.location.hash.replace("#/", "");
  const aliases: Record<string, ViewName> = {
    deadlines: "calendar",
    "canvas-agent": "ai-chat",
  };
  const value = aliases[requested] ?? (requested as ViewName);
  return views.includes(value) ? value : "overview";
}
function initialThemeMode(): ThemeMode {
  const value = document.documentElement.dataset.themeMode;
  return value === "light" || value === "dark" || value === "system"
    ? value
    : "system";
}
function messageFrom(reason: unknown, fallback: string) {
  return reason instanceof Error ? reason.message : fallback;
}
function courseCapabilities(capabilities: AppCapabilities | null) {
  if (!capabilities) return [];
  return "items" in capabilities.courses
    ? capabilities.courses.items
    : [capabilities.courses];
}
function courseNumber(course: CourseCapabilities | undefined) {
  if (!course || !/^\d+$/.test(course.course_id)) return null;
  const value = Number(course.course_id);
  return Number.isSafeInteger(value) && value > 0 ? value : null;
}
function availableViewsFor(_capabilities: AppCapabilities | null): ViewName[] {
  return baseViews;
}
function eventDate(event: CalendarEventDto) {
  const assignment = event.assignment ?? {};
  const dueAt = assignment.due_at;
  return (
    event.start_at ?? event.end_at ?? (typeof dueAt === "string" ? dueAt : null)
  );
}
function optionalIsoDate(value: unknown): string | null {
  if (typeof value !== "string" || !value.trim()) return null;
  const raw = value.trim().endsWith("Z")
    ? `${value.trim().slice(0, -1)}+00:00`
    : value.trim();
  const date = new Date(raw);
  return Number.isNaN(date.getTime()) ? null : date.toISOString();
}
function positiveInteger(value: unknown): number | null {
  if (typeof value === "number" && Number.isSafeInteger(value) && value > 0) {
    return value;
  }
  if (typeof value !== "string" || !/^\d+$/.test(value)) return null;
  const number = Number(value);
  return Number.isSafeInteger(number) && number > 0 ? number : null;
}
function adaptCalendarEvent(
  event: CalendarEventDto,
  index: number,
): CalendarEventItem | null {
  const startAt = eventDate(event);
  if (!startAt) return null;
  const assignment = event.assignment ?? {};
  const assignmentName = assignment.name;
  const contextCode = event.context_code ?? "Canvas";
  const courseMatch = /^course_(\d+)$/.exec(contextCode);
  return {
    id: String(event.id ?? assignment.id ?? `${startAt}:${index}`),
    title:
      event.title ??
      (typeof assignmentName === "string" ? assignmentName : "课程事项"),
    courseName: event.context_name ?? contextCode.replace(/^course_/, "课程 "),
    startAt,
    endAt: event.end_at,
    status:
      event.workflow_state === "graded"
        ? "graded"
        : event.workflow_state === "submitted"
          ? "submitted"
          : undefined,
    eventType: "assignment",
    source: "canvas",
    assignmentCourseId: positiveInteger(courseMatch?.[1]),
    assignmentId: positiveInteger(assignment.id),
    publishedAt: optionalIsoDate(assignment.created_at),
    availableAt: optionalIsoDate(assignment.unlock_at),
    url:
      typeof event.html_url === "string"
        ? event.html_url
        : typeof assignment.html_url === "string"
          ? assignment.html_url
          : null,
  };
}
function ScheduleAdapter({
  mode,
  syncStatus,
  onNavigateAssignments,
  onAskAI,
}: {
  mode: ScheduleMode;
  syncStatus: SyncStatus | null;
  onNavigateAssignments: (target?: AssignmentTarget) => void;
  onAskAI: (prompt: string) => void;
}) {
  const [month, setMonth] = useState(
    () => new Date(new Date().getFullYear(), new Date().getMonth(), 1),
  );
  const [events, setEvents] = useState<CalendarEventItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const calendarRequest = useRef(0);
  const loadCanvas = useCallback(async () => {
    const request = ++calendarRequest.current;
    setLoading(true);
    setError(null);
    try {
      const result = await getCalendar(
        month.getFullYear(),
        month.getMonth() + 1,
      );
      if (calendarRequest.current !== request) return;
      setEvents(
        uniqueCalendarEventsById(
          [...result.month_events, ...result.upcoming_events]
            .map(adaptCalendarEvent)
            .filter((item): item is CalendarEventItem => item !== null),
        ),
      );
    } catch (reason) {
      if (calendarRequest.current === request)
        setError(messageFrom(reason, "Canvas 日历加载失败"));
    } finally {
      if (calendarRequest.current === request) setLoading(false);
    }
  }, [month]);
  // “待处理”页只展示本地截止事项，不应拉取 Canvas 月历。
  useEffect(() => {
    if (mode !== "calendar") return;
    void loadCanvas();
    return () => {
      calendarRequest.current += 1;
    };
  }, [loadCanvas, mode]);
  if (mode === "deadlines") return <DeadlinesView embedded />;
  return (
    <ScheduleView
      canvasEvents={events}
      canvasLoading={loading}
      canvasError={error}
      canvasSyncedAt={syncStatus?.last_canvas_success_at ?? null}
      month={month}
      onMonthChange={setMonth}
      onRetryCanvas={loadCanvas}
      onOpenCanvasEvent={(event) => {
        if (event.assignmentCourseId && event.assignmentId) {
          onNavigateAssignments({
            courseId: event.assignmentCourseId,
            assignmentId: event.assignmentId,
          });
          return;
        }
        onNavigateAssignments();
      }}
      onAskAI={onAskAI}
    />
  );
}
function videoDisplayTitle(item: CourseMediaItemDto) {
  const parts: string[] = [];
  if (item.week_number) parts.push(`第${item.week_number}周`);
  if (item.weekday_label) parts.push(item.weekday_label);
  else if (
    typeof item.weekday === "number" &&
    Number.isInteger(item.weekday) &&
    item.weekday >= 1 &&
    item.weekday <= 7
  )
    parts.push(`周${"一二三四五六日".charAt(item.weekday - 1)}`);
  if (item.lesson_number) parts.push(`第${item.lesson_number}节`);
  if (parts.length) return parts.join(" · ");
  const courseName = item.course_name || "";
  const withoutCourse =
    courseName && item.name.startsWith(courseName)
      ? item.name.slice(courseName.length).trim()
      : item.name;
  return withoutCourse || item.name;
}
function adaptVideo(item: CourseMediaItemDto): CourseVideoItem {
  const subtitle = item.subtitles?.find(
    (candidate) => typeof candidate.source_id === "string",
  );
  return {
    id: item.source_id,
    title: videoDisplayTitle(item),
    originalTitle: item.name,
    courseName: item.course_name ?? "未命名课程",
    source:
      item.source === "video_space" || item.source === "legacy"
        ? item.source
        : "canvas",
    recordedAt: item.recorded_at,
    duration: item.duration,
    teachingClass: item.teaching_class,
    classroom: item.classroom,
    playable: item.playback.available,
    downloadable: item.downloadable !== false,
    subtitleId:
      typeof subtitle?.source_id === "string" ? subtitle.source_id : undefined,
    supportsSubtitle: item.supports_subtitle ?? Boolean(subtitle),
    supportsSlidesPdf: item.supports_slides_pdf ?? false,
  };
}
function VideosAdapter({
  active = true,
  courseId,
  courseName,
  courseOptions,
  onCourseChange,
  courseResolved,
  courseResolutionFailed,
  courseResolutionMessage,
  onResolveCourseRetry,
  refreshVersion,
  readRequest,
}: {
  active?: boolean;
  courseId: number | null;
  courseName: string;
  courseOptions: Array<{
    id: number;
    name: string;
  }>;
  onCourseChange: (courseId: number) => void;
  courseResolved: boolean;
  courseResolutionFailed: boolean;
  courseResolutionMessage: string;
  onResolveCourseRetry: () => void;
  refreshVersion: number;
  readRequest: ReadRequest;
}) {
  // 与附件 URL 表同理：Map 惰性创建，避免每次渲染重建初始值。
  const playbackSeq = useRef<Map<string, number> | null>(null);
  if (playbackSeq.current === null) playbackSeq.current = new Map();
  const [videos, setVideos] = useState<CourseVideoItem[]>([]);
  const [loadedCourseId, setLoadedCourseId] = useState<number | null>(null);
  const [slidesPdfAvailable, setSlidesPdfAvailable] = useState(false);
  const [loading, setLoading] = useState(Boolean(courseId));
  const [error, setError] = useState<string | null>(null);
  const [toolError, setToolError] = useState<string | null>(null);
  const [transcriptError, setTranscriptError] = useState<string | null>(null);
  const [taskRetry, setTaskRetry] = useState(0);
  const [aiReadiness, setAIReadiness] = useState<{
    configured: boolean;
    message: string;
    model: string;
    connectionVerified: boolean;
    status: "checking" | "ready" | "blocked" | "unknown";
  }>(() => ({
    // 初始对象改惰性创建：useState 非函数初始值每次渲染都会构造，只是被丢弃。
    status: "checking",
    configured: false,
    message: "正在检查 AI 配置…",
    model: "",
    connectionVerified: false,
  }));
  useEffect(() => {
    const controller = new AbortController();
    void readRequest(
      "ai_capabilities:videos",
      () => getAICapabilities("videos"),
      controller.signal,
      "AI 配置读取超时，请检查设置。",
    )
      .then(({ preflight }) => {
        if (controller.signal.aborted) return;
        setAIReadiness({
          status: preflight.ready_for_request ? "ready" : "blocked",
          configured: preflight.ready_for_request,
          message: explainAIReadiness(preflight),
          model: preflight.model,
          connectionVerified: preflight.connection_verified,
        });
      })
      .catch((reason) => {
        if (controller.signal.aborted) return;
        setAIReadiness({
          status: "unknown",
          configured: false,
          message: messageFrom(reason, "AI 配置暂时无法读取，请检查设置。"),
          model: "",
          connectionVerified: false,
        });
      });
    return () => controller.abort();
  }, [readRequest, refreshVersion, taskRetry]);
  const [transcriptJobs, setTranscriptJobs] = useState<TranscriptJob[]>([]);
  const hasActiveTranscriptJobs = useRef(false);
  // 本地开始/重试/取消转写会改写活跃标记；在途轮询返回时若发现已被本地动作改写，
  // 不能用旧响应把标记覆盖回去，否则会让新任务饿死后续轮询。
  const transcriptLocalIntent = useRef(0);
  const [transcriptCourseId, setTranscriptCourseId] = useState<number | null>(
    null,
  );
  const mediaRequestSequence = useRef(0);
  const mediaWait = useRef<AbortController | null>(null);
  const activeCourseId = useRef(courseId);
  activeCourseId.current = courseId;
  const visibleRef = useRef(active);
  visibleRef.current = active;
  const load = useCallback(
    async (silent = false) => {
      const request = ++mediaRequestSequence.current;
      mediaWait.current?.abort();
      const controller = new AbortController();
      mediaWait.current = controller;
      if (!silent) setVideos([]);
      setSlidesPdfAvailable(false);
      setToolError(null);
      setError(null);
      if (!courseId) {
        setLoading(false);
        return;
      }
      if (!silent) setLoading(true);
      try {
        const result = await readRequest(
          `course_media:${courseId}`,
          () => getCourseMedia(courseId),
          controller.signal,
          "课程录像读取超时，请检查连接后重新加载。",
        );
        if (
          mediaRequestSequence.current !== request ||
          activeCourseId.current !== courseId
        )
          return;
        setLoadedCourseId(courseId);
        setSlidesPdfAvailable(false);
        setVideos(
          result.items
            .filter((item) => item.media_kind === "video")
            .map((item) => {
              const video = adaptVideo(item);
              return {
                ...video,
                supportsSlidesPdf:
                  video.source === "video_space"
                    ? video.supportsSlidesPdf
                    : false,
              };
            }),
        );
        // Optional tooling must not delay showing the already loaded videos.
        void readRequest(
          "media_capabilities",
          getMediaCapabilities,
          controller.signal,
          "视频工具能力读取超时。",
        )
          .then((capabilities) => {
            if (
              controller.signal.aborted ||
              mediaRequestSequence.current !== request ||
              activeCourseId.current !== courseId
            )
              return;
            const canCreateSlides = Boolean(
              capabilities.video_screenshot_pdf?.available,
            );
            setSlidesPdfAvailable(canCreateSlides);
            setVideos((current) =>
              current.map((video) =>
                video.source === "canvas"
                  ? { ...video, supportsSlidesPdf: canCreateSlides }
                  : video,
              ),
            );
          })
          .catch((reason) => {
            if (
              !controller.signal.aborted &&
              mediaRequestSequence.current === request
            ) {
              setToolError(messageFrom(reason, "视频导出工具暂不可用。"));
            }
          });
      } catch (reason) {
        if (
          mediaRequestSequence.current === request &&
          activeCourseId.current === courseId
        )
          setError(messageFrom(reason, "课程视频加载失败"));
      } finally {
        if (
          mediaRequestSequence.current === request &&
          activeCourseId.current === courseId
        )
          setLoading(false);
      }
    },
    [courseId, refreshVersion, readRequest],
  );
  useEffect(() => {
    void load();
    return () => {
      mediaRequestSequence.current += 1;
      mediaWait.current?.abort();
    };
  }, [load]);
  useEffect(() => {
    setTranscriptCourseId(null);
    hasActiveTranscriptJobs.current = false;
    if (!courseId) {
      setTranscriptJobs([]);
      return;
    }
    let active = true;
    let pending = false;
    let lastSuccessfulRead: number | null = null;
    const controller = new AbortController();
    const refresh = async (force = false) => {
      if (!active || !visibleRef.current || pending || document.hidden) return;
      // 空闲时仍每 10 秒探测后端自动重试；初读失败不得关闭后续轮询。
      if (
        !force &&
        !hasActiveTranscriptJobs.current &&
        lastSuccessfulRead !== null &&
        performance.now() - lastSuccessfulRead < 10000
      )
        return;
      // 记录本次读取启动时的本地动作版本，返回时用于识别在途期间的本地写入。
      const localIntent = transcriptLocalIntent.current;
      pending = true;
      try {
        const result = await readRequest(
          `transcript_jobs:${courseId}`,
          () => getTranscriptJobs(courseId),
          controller.signal,
          "学习材料状态读取超时，视频仍可播放。",
        );
        if (active && transcriptLocalIntent.current === localIntent) {
          lastSuccessfulRead = performance.now();
          setTranscriptCourseId(courseId);
          setTranscriptError(null);
          if (transcriptLocalIntent.current === localIntent) {
            hasActiveTranscriptJobs.current = result.items.some(
              (item) => !transcriptTerminalStatuses.has(item.status),
            );
          }
          setTranscriptJobs((current) =>
            JSON.stringify(current) === JSON.stringify(result.items)
              ? current
              : result.items,
          );
        }
      } catch (reason) {
        if (active)
          setTranscriptError(
            messageFrom(reason, "学习材料状态读取失败，视频仍可播放。"),
          );
      } finally {
        pending = false;
      }
    };
    void refresh();
    const timer = uiClock.setInterval(() => void refresh(), 2500);
    const onVisibilityChange = () => void refresh(true);
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      active = false;
      controller.abort();
      uiClock.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [courseId, readRequest, taskRetry]);
  const visibleVideos = loadedCourseId === courseId ? videos : [];
  const loadSlides = useCallback(async (video: CourseVideoItem) => {
    const result = await getVideoSlides(video.id);
    return {
      status: result.status,
      message: result.message,
      pages: result.pages.map(({ index, time_ms }) => ({
        index,
        timeMs: time_ms,
      })),
    };
  }, []);
  const loadSlideImage = useCallback(
    async (video: CourseVideoItem, pageIndex: number) =>
      (await getVideoSlideImage(video.id, pageIndex)).data_url,
    [],
  );
  return (
    <>
      <VideosView
        active={active}
        videos={visibleVideos}
        onSyncAllSubtitles={async () => {
          await syncAllSubtitles();
        }}
        syncIssue={transcriptError || toolError}
        onRetrySync={() => {
          setTaskRetry((value) => value + 1);
          if (toolError) void load(true);
        }}
        aiReadiness={aiReadiness}
        onLoadSlides={loadSlides}
        onLoadSlideImage={loadSlideImage}
        courseId={courseId}
        courseName={courseName}
        courseOptions={courseOptions}
        onCourseChange={onCourseChange}
        transcriptJobs={transcriptCourseId === courseId ? transcriptJobs : []}
        loading={
          !courseResolved ||
          (Boolean(courseId) &&
            (loading || (!error && loadedCourseId !== courseId)))
        }
        error={
          courseResolutionFailed
            ? courseResolutionMessage ||
              "暂时无法确认课程视频权限，请重新检查。"
            : error
        }
        permissionDenied={
          courseResolved && !courseResolutionFailed && !courseId
        }
        onRetry={courseResolutionFailed ? onResolveCourseRetry : load}
        onPrepareVideo={async (video, position) => {
          if (
            !courseId ||
            activeCourseId.current !== courseId ||
            !visibleVideos.some((item) => item.id === video.id)
          )
            return;
          const batch = await prepareTranscriptPlayback(
            courseId,
            video.id,
            position.positionSeconds,
            position.playbackRate,
          );
          if (activeCourseId.current !== courseId) return;
          setTranscriptCourseId(courseId);
          hasActiveTranscriptJobs.current = true;
          transcriptLocalIntent.current += 1;
          setTranscriptJobs((current) => [
            ...batch.jobs,
            ...current.filter(
              (item) => !batch.jobs.some((job) => job.id === item.id),
            ),
          ]);
        }}
        onUpdatePlayback={async (video, position) => {
          if (
            !courseId ||
            activeCourseId.current !== courseId ||
            !visibleVideos.some((item) => item.id === video.id)
          )
            return;
          const seq = nextTranscriptPlaybackSequence(
            playbackSeq.current?.get(video.id) ?? 0,
          );
          playbackSeq.current?.set(video.id, seq);
          await updateTranscriptPlayback(
            courseId,
            video.id,
            position.positionSeconds,
            position.playbackRate,
            seq,
          );
        }}
        onLoadLearningSegments={async (video, signal) => {
          if (!courseId || !visibleVideos.some((item) => item.id === video.id))
            return { status: "empty", segments: [] };
          const result = await getTranscriptLearningSegments(
            courseId,
            video.id,
            signal,
          );
          return {
            status: result.status,
            message: result.message,
            document: result.document,
            isProcessing: result.is_processing,
            processingState: result.processing_state,
            processingDone: result.processing_done,
            autoRetryable: result.auto_retryable,
            stage: result.stage,
            errorCode: result.error_code,
            errorMessage: result.error_message,
            retryable: result.retryable,
            retryAfter: result.retry_after,
            updatedAt: result.updated_at,
            sourceRawSha256: result.source_raw_sha256,
            learningRevision: result.learning_revision,
            completedSegments: result.completed_segments,
            failedSegments: result.failed_segments,
            sourceVersion: result.source_version,
            availableRanges: result.available_ranges,
            segments: result.segments.map((segment) => ({
              id: segment.id,
              startMs: segment.start_ms,
              endMs: segment.end_ms,
              title: segment.title,
              content: segment.content,
              kind: segment.kind,
              source: segment.source,
              provisional: segment.provisional,
            })),
          };
        }}
        onStartTranscript={async (selectedVideos) => {
          if (!courseId) throw new Error("请先选择课程。");
          if (
            loadedCourseId !== courseId ||
            selectedVideos.some(
              (selectedVideo) =>
                !visibleVideos.some((video) => video.id === selectedVideo.id),
            )
          )
            throw new Error("课程已切换，请在当前课程重新选择录像。");
          const batch = await startTranscriptBatch(
            courseId,
            selectedVideos.map((video) => video.id),
          );
          if (activeCourseId.current !== courseId) return;
          setTranscriptCourseId(courseId);
          hasActiveTranscriptJobs.current = true;
          transcriptLocalIntent.current += 1;
          setTranscriptJobs((current) => [...batch.jobs, ...current]);
        }}
        onRetryTranscript={async (job) => {
          const batch = await retryTranscriptJob(job.id);
          if (activeCourseId.current !== courseId) return;
          setTranscriptCourseId(courseId);
          hasActiveTranscriptJobs.current = true;
          transcriptLocalIntent.current += 1;
          setTranscriptJobs((current) => [...batch.jobs, ...current]);
        }}
        onCancelTranscript={async (job) => {
          const batch = await cancelTranscriptJob(job.id);
          if (activeCourseId.current !== courseId) return;
          setTranscriptCourseId(courseId);
          // 此响应仅含一个批次，下一轮必须重读整个课程，不能停掉其他批次。
          hasActiveTranscriptJobs.current = true;
          transcriptLocalIntent.current += 1;
          setTranscriptJobs((current) => [
            ...batch.jobs,
            ...current.filter((item) => item.id !== job.id),
          ]);
        }}
        onRevealTranscript={async (artifact: TranscriptArtifact) => {
          await revealTranscriptArtifact(artifact.id);
        }}
        onPlay={async (video) => {
          const playback = await getVideoPlayback(video.id);
          if (!playback.available) {
            throw new Error("该视频当前不可播放。");
          }
          if (
            playback.action === "play_remote_video" &&
            typeof playback.url === "string"
          ) {
            return { url: playback.url, urls: playback.urls };
          }
          if (playback.action !== "play_course_media") {
            throw new Error("该视频当前不可播放。");
          }
          await invoke("material_open", { source_id: playback.source_id });
          return { kind: "external_opened" as const };
        }}
        onLoadSubtitles={async (video) => {
          try {
            const subtitles = await getVideoSubtitles(video.id);
            return {
              subtitleVtt: subtitles.vtt,
              subtitleStatus: subtitles.status,
              subtitleMessage: subtitles.message,
            };
          } catch (reason) {
            return {
              subtitleStatus: "error" as const,
              subtitleMessage: messageFrom(
                reason,
                "字幕加载失败，请稍后重试。",
              ),
            };
          }
        }}
        onDownload={(video) =>
          invoke("material_download", { source_id: video.id })
        }
        onDownloadSubtitle={(video) => {
          if (!video.subtitleId) throw new Error("该视频没有可下载的字幕。");
          return invoke("material_download", { source_id: video.subtitleId });
        }}
        onCreateSlidesPdf={async (video) => {
          if (video.source !== "video_space" && !slidesPdfAvailable) {
            throw new Error("本地视频截图 PDF 当前不可用。");
          }
          const result =
            video.source === "video_space"
              ? await createVideoSlidesPdf(video.id)
              : await createVideoScreenshotPdf(video.id);
          return {
            scope: "video" as const,
            open: async () => {
              await revealAcademicExport(result.reveal_token);
            },
          };
        }}
      />
    </>
  );
}
export default function App() {
  const aiDrafts = useRef(new Map<string, AIComposerDraft>());
  const aiTarget = useRef<HTMLDivElement>(null);
  const aiRequestSequence = useRef(0);
  const [aiRequestRevision, setAIRequestRevision] = useState(0);
  const [requestedAISession, setRequestedAISession] = useState<
    { sessionId: string; revision: number } | undefined
  >();
  const [activeAISession, setActiveAISession] = useState<string | null>(null);
  const [marketActive, setMarketActive] = useState(false);
  const { notices: aiNotices, foreground: aiForeground } =
    useAIBackgroundTasks();
  const readRequest = useBoundedReadRequests();
  const [view, setViewState] = useState<ViewName>(initialView);
  const videoTarget = useRef<HTMLDivElement>(null);
  // SPA 无整页导航，视图切换时同步 document.title，满足 WCAG 2.2 SC 2.4.2 页面标题要求。
  useEffect(() => {
    document.title = `${pageAILabels[view]} · SJTU 学习助手`;
  }, [view]);
  const [scheduleMode, setScheduleMode] = useState<ScheduleMode>("calendar");
  const [assignmentTarget, setAssignmentTarget] =
    useState<AssignmentTarget | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [syncStatus, setSyncStatus] = useState<SyncStatus | null>(null);
  const [syncRequested, setSyncRequested] = useState(false);
  const [dataVersion, setDataVersion] = useState(0);
  const [themeMode, setThemeMode] = useState<ThemeMode>(initialThemeMode);
  const [settingsVisitKey] = useState(0);
  const [settingsInitialSection, setSettingsInitialSection] = useState<
    string | undefined
  >();
  const [capabilities, setCapabilities] = useState<AppCapabilities | null>(
    null,
  );
  const [capabilitiesInitialized, setCapabilitiesInitialized] = useState(false);
  const [capabilitiesFailed, setCapabilitiesFailed] = useState(false);
  const [capabilitiesError, setCapabilitiesError] = useState("");
  const { showToast, dismissToast } = useToast();
  const availableViews = useMemo(
    () => availableViewsFor(capabilities),
    [capabilities],
  );
  const learnerCourses = courseCapabilities(capabilities).filter((course) =>
    course.roles.some((role) => ["student", "teacher", "ta"].includes(role)),
  );
  const [selectedLearnerCourseId, setSelectedLearnerCourseId] = useState<
    number | null
  >(null);
  const learnerCourseIds = learnerCourses.flatMap((course) => {
    const id = courseNumber(course);
    return id ? [id] : [];
  });
  const learnerCourseId =
    selectedLearnerCourseId &&
    learnerCourseIds.includes(selectedLearnerCourseId)
      ? selectedLearnerCourseId
      : (learnerCourseIds[0] ?? null);
  const setView = (next: ViewName) => {
    if (next !== "settings") setSettingsInitialSection(undefined);
    window.location.hash = `/${next}`;
    setViewState(next);
  };
  const openSidebarAI = (request: SidebarAIRequest = {}) => {
    try {
      for (const key of [
        "ai-chat-pending-prompt",
        "ai-chat-pending-context",
        "ai-chat-pending-session",
        "ai-chat-new-session",
        "ai-chat-auto-submit",
      ]) {
        window.localStorage.removeItem(key);
      }
      if (request.sessionId) {
        window.localStorage.setItem(
          "ai-chat-pending-session",
          request.sessionId,
        );
      } else if (request.newSession) {
        window.localStorage.setItem("ai-chat-new-session", "true");
      }
      if (request.prompt) {
        const selection: Record<string, string | number | boolean | null> = {};
        if (view === "calendar") selection.schedule_mode = scheduleMode;
        window.localStorage.setItem("ai-chat-pending-prompt", request.prompt);
        window.localStorage.setItem("ai-chat-auto-submit", "true");
        window.localStorage.setItem(
          "ai-chat-pending-context",
          JSON.stringify({
            page_id: view,
            source: "sidebar",
            title: pageAILabels[view],
            ...(Object.keys(selection).length > 0 ? { selection } : {}),
          }),
        );
      }
    } catch {
      showToast({
        kind: "error",
        message: "浏览器存储不可用，无法把当前内容交给 AI 助手。",
      });
      return;
    }
    const revision = ++aiRequestSequence.current;
    setAIRequestRevision(revision);
    setRequestedAISession(
      request.sessionId
        ? { sessionId: request.sessionId, revision }
        : undefined,
    );
    setDrawerOpen(false);
    setView("ai-chat");
  };
  useEffect(() => {
    const open = () => {
      setDrawerOpen(false);
      setView("ai-chat");
    };
    window.addEventListener("sjtu-open-mcp-assistant", open);
    return () => window.removeEventListener("sjtu-open-mcp-assistant", open);
  }, []);
  const acceptSettings = useCallback((settings: SettingsStatus) => {
    setThemeMode(settings.theme_mode);
    applyChatDisplay(settings);
    applyMailResourcePolicy(settings);
  }, []);
  const onboarding = useOnboarding();
  const updates = useAppUpdateDiscovery();
  const guide = useStartupGuide(acceptSettings, onboarding.verification);
  const guideStep = guide.progress?.step ?? 1;
  const [guideActionBusy, setGuideActionBusy] = useState(false);
  const [guideCredentialRetryError, setGuideCredentialRetryError] =
    useState("");
  const retryGuideCredentials = async () => {
    if (guideActionBusy || guide.settingsChecking) return;
    setGuideActionBusy(true);
    setGuideCredentialRetryError("");
    try {
      await authorizeUnifiedKeychain();
      guide.refresh();
      await onboarding.refresh();
    } catch (reason) {
      setGuideCredentialRetryError(
        reason instanceof Error
          ? reason.message
          : "本机配置重试失败，请稍后重试。",
      );
    } finally {
      setGuideActionBusy(false);
    }
  };
  useEffect(() => setGuideActionBusy(false), [guideStep, guide.visible]);
  const returnToGuide = () => {
    guide.open();
    void onboarding.refresh();
  };
  const configuredGuide = (target: "canvas" | "ai") => {
    void guide.refresh();
    void onboarding.verify(target);
  };
  const headerActions: ReactNode = (
    <>
      <AppUpdateNotice discovery={updates} />
      <Button type="button" variant="ghost" onClick={returnToGuide}>
        {guide.progress && guide.progress.status !== "completed"
          ? "继续使用引导"
          : "使用引导"}
      </Button>
      {view === "calendar" && (
        <Tabs
          value={scheduleMode}
          onValueChange={(value) => setScheduleMode(value as ScheduleMode)}
        >
          <TabsList className="calm-seg-list" aria-label="日程视图">
            <TabsTrigger className="calm-seg-trigger" value="calendar">
              月历
            </TabsTrigger>
            <TabsTrigger className="calm-seg-trigger" value="deadlines">
              待处理
            </TabsTrigger>
          </TabsList>
        </Tabs>
      )}
    </>
  );
  useLayoutEffect(() => applyThemeMode(themeMode), [themeMode]);
  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    setCapabilitiesInitialized(false);
    setCapabilitiesFailed(false);
    setCapabilitiesError("");
    void readRequest(
      "capabilities",
      () => invoke<AppCapabilities>("capabilities"),
      controller.signal,
      "课程权限确认超时，请重新检查。",
    )
      .then((result) => {
        if (active) {
          setCapabilities(result);
          setCapabilitiesInitialized(true);
        }
      })
      .catch((reason) => {
        if (active) {
          setCapabilities(null);
          setCapabilitiesFailed(true);
          setCapabilitiesError(
            messageFrom(reason, "暂时无法确认课程视频权限，请重新检查。"),
          );
          setCapabilitiesInitialized(true);
        }
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [dataVersion, readRequest]);
  useEffect(() => {
    if (capabilities && !availableViews.includes(view)) setView("overview");
  }, [availableViews, capabilities, view]);
  useEffect(() => {
    if (window.location.hash === `#/${view}`) return;
    window.history.replaceState(
      null,
      "",
      `${window.location.pathname}${window.location.search}#/${view}`,
    );
  }, [view]);
  useEffect(() => {
    const openMessage = (event: Event) => {
      const href = (event as CustomEvent).detail;
      if (typeof href !== "string" || !parseMessageLink(href)) return;
      window.sessionStorage.setItem("sjtu-message-citation", href);
      setViewState("messages");
      window.dispatchEvent(new Event("sjtu-message-citation-ready"));
    };
    window.addEventListener("sjtu-open-message", openMessage);
    return () => window.removeEventListener("sjtu-open-message", openMessage);
  }, []);
  useEffect(() => {
    const configured = () => {
      window.location.hash = "/overview";
      setViewState("overview");
      setDataVersion((value) => value + 1);
    };
    window.addEventListener("sjtu-campus-configured", configured);
    return () =>
      window.removeEventListener("sjtu-campus-configured", configured);
  }, []);
  useEffect(() => {
    const onHash = () => setViewState(initialView());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  useEffect(() => {
    // macOS 原生拖放 hook 路径不会注入 document 级拦截：文件落在投放区外时阻止 WebView 默认打开文件并导航离开应用。
    // 不 stopPropagation，保证各投放区与 pywebview 的 drop 监听照常收到事件。
    const blockFileNavigation = (event: DragEvent) => {
      const transfer = event.dataTransfer;
      if (!transfer || !Array.from(transfer.types).includes("Files")) return;
      // 投放区已 preventDefault 时保留其 dropEffect；区外显示“不可投放”光标。
      if (event.type === "dragover" && !event.defaultPrevented) {
        transfer.dropEffect = "none";
      }
      event.preventDefault();
    };
    window.addEventListener("dragover", blockFileNavigation);
    window.addEventListener("drop", blockFileNavigation);
    return () => {
      window.removeEventListener("dragover", blockFileNavigation);
      window.removeEventListener("drop", blockFileNavigation);
    };
  }, []);
  useEffect(() => {
    // 离开作业中心时丢弃未消费的日历定向目标，保证下次普通进入仍默认“全部”。
    if (view !== "assignments") setAssignmentTarget(null);
  }, [view]);
  // 必须保持引用稳定：AssignmentsView 的定向 effect 依赖它，变化会丢弃进行中的详情请求。
  const clearAssignmentTarget = useCallback(
    () => setAssignmentTarget(null),
    [],
  );
  const statusRequestPending = useRef(false);
  const syncAccepted = useRef(false);
  const syncGeneration = useRef(0);
  const syncOperation = useRef<{
    id: string | null;
    baseline: string;
    startedAt: number;
    observedRunning: boolean;
  } | null>(null);
  const latestSyncStatus = useRef<SyncStatus | null>(null);
  useEffect(
    () => () => {
      syncGeneration.current += 1;
      syncAccepted.current = false;
      syncOperation.current = null;
    },
    [],
  );
  // 已受理的同步期间 sync_status 连续失败次数；达到上限即结束“同步中”，避免按钮永久禁用。
  const statusFailures = useRef(0);
  // 因状态不可读而提前结束“同步中”后，状态恢复时仍补报结果并刷新数据。
  const statusLost = useRef(false);
  const observedSyncing = useRef(false);
  const currentView = useRef(view);
  // 草稿页上推迟的同步刷新：离开草稿页时补上，避免 capabilities 等停留在同步前。
  const [syncRefreshDeferred, setSyncRefreshDeferred] = useState(false);
  const deferredRefreshToast = useRef(false);
  if (syncRefreshDeferred && !draftViews.includes(view)) {
    // 渲染期调整状态（幂等写法）：新视图直接以新 key 挂载，不会先挂旧 key 再重挂。
    setSyncRefreshDeferred(false);
    setDataVersion(dataVersion + 1);
  }
  // layout effect 在提交阶段同步执行，异步的 sync_status 回调不会读到旧视图。
  useLayoutEffect(() => {
    currentView.current = view;
    if (deferredRefreshToast.current && !draftViews.includes(view)) {
      // 已随离开自动刷新，“刷新当前页”不再适用，收起该常驻提示。
      deferredRefreshToast.current = false;
      dismissToast("sync-operation");
    }
  }, [dismissToast, view]);
  const loadStatus = useCallback(async () => {
    if (statusRequestPending.current) return;
    statusRequestPending.current = true;
    const generation = syncGeneration.current;
    try {
      const accepted = syncAccepted.current;
      const next = await invoke<SyncStatus>("sync_status");
      // 新同步开始前发出的读取不能更新新操作的状态或结果。
      if (generation !== syncGeneration.current) return;
      latestSyncStatus.current = next;
      observedSyncing.current = next.status === "syncing";
      if (next.status === "syncing" && syncOperation.current)
        syncOperation.current.observedRunning = true;
      statusFailures.current = 0;
      setSyncStatus((current) =>
        JSON.stringify(current) === JSON.stringify(next) ? current : next,
      );
      // 读 await 之后的 ref 当前值；期间若已发起新同步，triggerSync 会清除该标记。
      const recovering = statusLost.current;
      if (
        ((syncRequested && accepted) || recovering) &&
        next.status === "idle"
      ) {
        const operation = syncOperation.current;
        let result: string | null = null;
        if (operation?.id) {
          if (next.operation_id !== operation.id) return;
          if (
            next.operation_status === "accepted" ||
            next.operation_status === "running"
          )
            return;
          result = next.operation_status ?? "unknown";
        } else {
          const runKey = JSON.stringify([
            next.last_run_id ?? null,
            next.last_run_at,
          ]);
          if (
            operation &&
            runKey === operation.baseline &&
            !operation.observedRunning &&
            Date.now() - operation.startedAt < 30_000
          )
            return;
          result =
            operation && runKey === operation.baseline
              ? "unknown"
              : (next.operation_status ?? next.last_run_status);
        }
        statusLost.current = false;
        syncAccepted.current = false;
        syncOperation.current = null;
        setSyncRequested(false);
        // 作业/评分页可能有未提交草稿，key 重挂会清空；改为由用户点击刷新。
        const keepDrafts = draftViews.includes(currentView.current);
        const succeeded = result === "success";
        const partial = result === "partial";
        const failed = result === "failed";
        // 失败时只报错不提供刷新按钮；推迟的刷新仍会在离开草稿页时补上。
        const offerRefresh = keepDrafts && (succeeded || partial);
        deferredRefreshToast.current = offerRefresh;
        showToast({
          id: "sync-operation",
          kind: succeeded ? "success" : failed ? "error" : "info",
          message: `${
            succeeded
              ? "同步完成，数据已更新。"
              : partial
                ? "同步部分完成，已更新可用数据；部分项目未完成，请查看最近运行状态。"
                : failed
                  ? "同步失败，请查看最近运行状态。"
                  : "同步进程已结束，暂未取得本轮完整结果；请查看最近运行状态。"
          }${offerRefresh ? "为保留未提交内容，当前页面未自动刷新。" : ""}`,
          ...(offerRefresh
            ? {
                duration: 0,
                persistent: true,
                action: {
                  label: "刷新当前页",
                  onClick: () => {
                    deferredRefreshToast.current = false;
                    setSyncRefreshDeferred(false);
                    setDataVersion((value) => value + 1);
                  },
                },
              }
            : {}),
        });
        setSyncRefreshDeferred(keepDrafts);
        if (!keepDrafts) setDataVersion((value) => value + 1);
      }
    } catch {
      if (generation !== syncGeneration.current) return;
      // 瞬时读取失败保留上次状态，避免“上次同步”时间戳与同步指示闪烁；
      // 连续失败达到上限时再以 idle 占位解除按钮禁用，时间戳仍保留。
      if (observedSyncing.current || (syncRequested && syncAccepted.current)) {
        statusFailures.current += 1;
        if (statusFailures.current >= SYNC_STATUS_FAILURE_LIMIT) {
          statusFailures.current = 0;
          observedSyncing.current = false;
          syncAccepted.current = false;
          statusLost.current = true;
          deferredRefreshToast.current = false;
          setSyncStatus((current) =>
            current
              ? {
                  ...current,
                  status: "idle",
                }
              : current,
          );
          setSyncRequested(false);
          showToast({
            id: "sync-operation",
            kind: "info",
            message:
              "暂时无法读取同步状态，后台可能仍在运行；状态恢复后会自动提示结果，也可稍后重新同步。",
          });
        }
      }
    } finally {
      statusRequestPending.current = false;
    }
  }, [showToast, syncRequested]);
  useEffect(() => {
    let active = true;
    let pending = false;
    const refresh = async () => {
      if (!active || pending || document.hidden) return;
      pending = true;
      try {
        await loadStatus();
      } finally {
        pending = false;
      }
    };
    void refresh();
    const timer = uiClock.setInterval(
      () => void refresh(),
      syncRequested || syncStatus?.status === "syncing" ? 1200 : 20000,
    );
    document.addEventListener("visibilitychange", refresh);
    return () => {
      active = false;
      uiClock.clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [loadStatus, syncRequested, syncStatus?.status]);
  const triggerSync = async () => {
    const generation = ++syncGeneration.current;
    const baseline = latestSyncStatus.current;
    syncOperation.current = {
      id: null,
      baseline: JSON.stringify([
        baseline?.last_run_id ?? null,
        baseline?.last_run_at ?? null,
      ]),
      startedAt: Date.now(),
      observedRunning: false,
    };
    syncAccepted.current = false;
    statusFailures.current = 0;
    statusLost.current = false;
    // 新同步会原位替换 sync-operation 提示，旧的“刷新当前页”状态随之失效。
    deferredRefreshToast.current = false;
    setSyncRequested(true);
    showToast({
      id: "sync-operation",
      kind: "info",
      message: "正在提交同步请求…",
      duration: 0,
    });
    try {
      const result = await invoke<{
        status: string;
        operation_id?: string | null;
      }>("sync_trigger");
      if (generation !== syncGeneration.current) return;
      if (syncOperation.current)
        syncOperation.current.id = result.operation_id ?? null;
      syncAccepted.current = true;
      showToast({
        id: "sync-operation",
        kind: "info",
        message:
          result.status === "already_running"
            ? "同步已在运行。"
            : "同步请求已接受，正在后台执行。",
        duration: 0,
      });
    } catch (reason) {
      if (generation !== syncGeneration.current) return;
      syncOperation.current = null;
      setSyncRequested(false);
      showToast({
        id: "sync-operation",
        kind: "error",
        message: reason instanceof Error ? reason.message : "同步触发失败",
      });
    }
  };
  const syncing = syncRequested || syncStatus?.status === "syncing";
  return (
    <>
      {guide.visible && (
        <StartupGuide
          suspended={marketActive}
          initialStep={guideStep}
          canvasKeySaved={guide.credentials.canvas}
          aiKeySaved={guide.credentials.ai}
          verification={onboarding.verification}
          checking={onboarding.checking}
          actionBusy={guideActionBusy || onboarding.loading}
          onVerify={(target) => void onboarding.verify(target)}
          content={
            <>
              {(guide.settingsError || guideCredentialRetryError) && (
                <p role="alert">
                  {guideCredentialRetryError || guide.settingsError}
                  <Button
                    type="button"
                    variant="outline"
                    disabled={guide.settingsChecking || guideActionBusy}
                    onClick={() => void retryGuideCredentials()}
                  >
                    重新读取配置
                  </Button>
                </p>
              )}
              <OnboardingWorkspace
                step={guideStep}
                verified={
                  guideStep === 2
                    ? onboarding.verification?.checks.canvas.verified
                    : guideStep === 3
                      ? onboarding.verification?.checks.ai.verified
                      : false
                }
                error={onboarding.error}
                onVerify={(target) => void onboarding.verify(target)}
                onRefresh={() => {
                  void guide.refresh();
                  void onboarding.refresh();
                }}
                onConfigured={configuredGuide}
                onThemeModeChange={setThemeMode}
                onBusyChange={setGuideActionBusy}
              />
            </>
          }
          onStepChange={guide.onStepChange}
          onDismiss={guide.dismiss}
          onComplete={() => {
            if (guide.complete()) setView("overview");
          }}
        />
      )}
      <CampusWorkspace>
        <WorkspaceTransition
          mode={view === "ai-chat" ? "assistant" : "workbench"}
        >
          {view === "ai-chat" ? (
            <div ref={aiTarget} className="ai-execution-target" />
          ) : (
            <AppShell
              view={view}
              availableViews={availableViews}
              setView={setView}
              drawerOpen={drawerOpen}
              setDrawerOpen={setDrawerOpen}
              syncStatus={syncStatus}
              syncing={syncing}
              onSync={() => void triggerSync()}
              onOpenAI={openSidebarAI}
              headerActions={headerActions}
            >
              <div key={view} className="view-transition">
                {view === "overview" && (
                  <OverviewView
                    key={dataVersion}
                    navigate={setView}
                    onAssignment={(target) => {
                      setAssignmentTarget(target);
                      setView("assignments");
                    }}
                    onAskAI={(prompt) =>
                      openSidebarAI({ prompt, newSession: true })
                    }
                  />
                )}
                {view === "calendar" && (
                  <ScheduleAdapter
                    key={dataVersion}
                    mode={scheduleMode}
                    syncStatus={syncStatus}
                    onNavigateAssignments={(target) => {
                      setAssignmentTarget(target ?? null);
                      setView("assignments");
                    }}
                    onAskAI={(prompt) => {
                      try {
                        for (const key of [
                          "ai-chat-pending-prompt",
                          "ai-chat-pending-context",
                          "ai-chat-pending-session",
                          "ai-chat-new-session",
                          "ai-chat-auto-submit",
                        ]) {
                          window.localStorage.removeItem(key);
                        }
                        window.localStorage.setItem(
                          "ai-chat-pending-prompt",
                          prompt,
                        );
                        window.localStorage.setItem(
                          "ai-chat-pending-context",
                          JSON.stringify({
                            page_id: "calendar",
                            source: "calendar-selection",
                            title: "日程",
                            selection: { schedule_mode: scheduleMode },
                          }),
                        );
                        window.localStorage.setItem(
                          "ai-chat-auto-submit",
                          "true",
                        );
                      } catch {
                        showToast({
                          kind: "error",
                          message: "浏览器存储不可用，无法将日程交给 AI 助手。",
                        });
                        return;
                      }
                      setView("ai-chat");
                    }}
                  />
                )}
                {view === "messages" && <MessagesView key={dataVersion} />}
                {view === "assignments" && (
                  <AssignmentsView
                    key={dataVersion}
                    initialTarget={assignmentTarget}
                    onInitialTargetHandled={clearAssignmentTarget}
                  />
                )}
                {view === "materials" && (
                  <CourseMaterialsView key={dataVersion} />
                )}
                {view === "videos" && <div ref={videoTarget} />}
                {view === "backup" && <CloudDriveView />}
                {view === "knowledge" && (
                  <KnowledgeCompilerView syncing={syncing} />
                )}
                {view === "campus-web" && <CampusWebView />}
                {view === "settings" && (
                  <SettingsView
                    key={settingsVisitKey}
                    initialSection={settingsInitialSection}
                    onArchiveChanged={() => {
                      // 整理可能在用户已切到作业/评分页后才完成，同样不能重挂清空草稿。
                      if (draftViews.includes(currentView.current))
                        setSyncRefreshDeferred(true);
                      else setDataVersion((value) => value + 1);
                    }}
                    onThemeModeChange={setThemeMode}
                    onBusyChange={setGuideActionBusy}
                  />
                )}
              </div>
            </AppShell>
          )}
        </WorkspaceTransition>
        <RetainedView active={view === "videos"} target={videoTarget}>
          <VideosAdapter
            active={view === "videos"}
            courseId={learnerCourseId}
            courseName={
              learnerCourses.find(
                (course) => courseNumber(course) === learnerCourseId,
              )?.course_name || "未命名课程"
            }
            courseOptions={learnerCourses.flatMap((course) => {
              const id = courseNumber(course);
              return id
                ? [
                    {
                      id,
                      name: course.course_name || `课程 ${course.course_id}`,
                    },
                  ]
                : [];
            })}
            onCourseChange={setSelectedLearnerCourseId}
            readRequest={readRequest}
            courseResolved={capabilitiesInitialized}
            courseResolutionFailed={capabilitiesFailed}
            courseResolutionMessage={capabilitiesError}
            onResolveCourseRetry={() => setDataVersion((value) => value + 1)}
            refreshVersion={dataVersion}
          />
        </RetainedView>
        <RetainedView active={view === "ai-chat"} target={aiTarget}>
          <AIComposerDraftContext.Provider value={aiDrafts.current}>
            <AIChatView
              visible={view === "ai-chat"}
              requestedSession={requestedAISession}
              requestRevision={aiRequestRevision}
              onActiveSessionChange={setActiveAISession}
              onBack={() => setView("overview")}
              onOpenSettings={() => setView("settings")}
            />
          </AIComposerDraftContext.Provider>
        </RetainedView>
      </CampusWorkspace>
      <MarketSetupDialog
        onOpenSettings={() => setView("settings")}
        onActiveChange={setMarketActive}
      />
      <FacilityMonitorAlerts />
      <AITaskNotifications
        notices={aiNotices}
        isAIViewActive={view === "ai-chat" && aiForeground}
        activeSessionId={activeAISession}
        onOpenSession={(sessionId) => openSidebarAI({ sessionId })}
      />
    </>
  );
}
