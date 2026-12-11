import type {
  AIChatSession,
  AIChatSessionSummary,
  AppCapabilities,
  ArchiveJob,
  ArchiveListResult,
  AssignmentItem,
  BackupStatus,
  CalendarResult,
  CourseMediaResult,
  GradebookResult,
  GradingResult,
  KnowledgeCompilerTask,
  LocalProjectList,
  MaterialTree,
  MessageDetail,
  MessageItem,
  OverviewData,
  RosterResult,
  SettingsStatus,
  ThemeMode,
  TimetableSchedule,
  TimetableStatus,
} from "@/lib/types";
import playerFixture from "../../test/assets/player-fixture.mp4";
import { applyLocalExcerpts } from "./localExcerptPreview";

export function createProductData(theme: ThemeMode = "light") {
  const now = new Date();
  const daysFromNow = (days: number, hour = 10) => {
    const date = new Date(now);
    date.setDate(date.getDate() + days);
    date.setHours(hour, 0, 0, 0);
    return date.toISOString();
  };

  const settings: SettingsStatus = {
    course_markdown_enabled: false,
    course_markdown_daily_calls: 100,
    archive_root_ready: true,
    archive_root: "/product-preview/archive",
    credential_storage_name: "仅本地合成数据",
    auto_download_current_term: true,
    organize_by_category: true,
    mail_account: "",
    canvas_token_saved: true,
    mail_password_saved: false,
    cloud_token_saved: true,
    credential_status_error: null,
    ai_enabled: true,
    ai_base_url: "https://example.invalid/v1",
    ai_model: "deepseek-chat",
    ai_key_saved: true,
    ai_chat_send_shortcut: "enter",
    ai_reply_language: "auto",
    ai_attachment_context_budget: "balanced",
    ai_auto_open_activity: true,
    ai_code_line_numbers: false,
    theme_mode: theme,
  };

  const courseCapabilities: AppCapabilities = {
    courses: {
      items: [
        {
          course_id: "1001",
          course_name: "文本分析与大模型",
          roles: ["teacher"],
          role_source: "product-preview",
          can_view_calendar: true,
          can_view_members: true,
          can_view_submissions: true,
          can_manage_grades: true,
          can_comment_submissions: true,
        },
      ],
    },
    media: {},
    update: { check_only: true, automatic_install: false },
    mcp: { transport: "stdio", read_only: true },
  };

  const messages: MessageItem[] = [
    {
      source_id: "audit-mail-1",
      kind: "email",
      title: "本周课程讨论安排",
      preview: "本周讨论围绕文本分类展开，请结合课程讲义准备阅读和实验报告。",
      attachment_count: 0,
      source_label: "课程助教",
      occurred_at: daysFromNow(-1, 15),
      is_unread: true,
      url: null,
    },
    {
      source_id: "audit-announcement-1",
      kind: "announcement",
      title: "论文阅读清单已更新",
      source_label: "文本分析与大模型",
      occurred_at: daysFromNow(-2, 9),
      is_unread: true,
      url: "https://example.invalid/course/1001/announcements/1",
    },
    {
      source_id: "audit-assignment-1",
      kind: "assignment",
      title: "实验报告：文本分类基线",
      source_label: "文本分析与大模型",
      occurred_at: daysFromNow(2, 23),
      is_unread: false,
      url: "https://example.invalid/course/1001/assignments/42",
    },
  ];

  const assignment: AssignmentItem = {
    course_id: "1001",
    course_name: "文本分析与大模型",
    id: "42",
    name: "实验报告：文本分类基线",
    description:
      "比较两种文本分类基线，说明数据划分、评价指标与误差来源。\n\n提交一份简短实验报告。",
    due_at: daysFromNow(2, 23),
    unlock_at: daysFromNow(-3, 9),
    lock_at: null,
    points_possible: 100,
    html_url: "https://example.invalid/course/1001/assignments/42",
    submission_types: ["online_text_entry"],
    submission: {
      id: null,
      workflow_state: "unsubmitted",
      submission_type: null,
      submitted_at: null,
      attempt: null,
      missing: false,
      late: false,
      score: null,
      grade: null,
      attachments: [],
    },
    can_submit: true,
    requires_external_submission: false,
    categories: ["upcoming", "unsubmitted"],
  };

  const materialTree: MaterialTree = {
    categories: [
      { id: "assignments", label: "课程作业" },
      { id: "courseware", label: "课件" },
      { id: "other", label: "其他" },
    ],
    download_statuses: ["all", "downloaded", "cloud_only", "pending", "failed"],
    root: {
      id: "root",
      kind: "root",
      name: "全部资料",
      children: [
        {
          id: "term:2026-fall",
          kind: "term",
          name: "2026 秋季学期",
          children: [
            {
              id: "course:1001",
              kind: "course",
              name: "文本分析与大模型",
              course_id: "1001",
              children: [
                {
                  id: "category:1001:courseware",
                  kind: "category",
                  name: "课件",
                  course_id: "1001",
                  category: "courseware",
                  children: [
                    {
                      id: "file:audit-lecture-notes",
                      kind: "file",
                      name: "第 3 周 · 文本表示与分类.pdf",
                      source_id: "audit-material-1",
                      course_id: "1001",
                      category: "courseware",
                      size: 842_752,
                      updated_at: daysFromNow(-2),
                      download_status: "downloaded",
                      can_open: true,
                      can_preview: true,
                      local_path: "/product-preview/lecture-notes.pdf",
                    },
                  ],
                },
                {
                  id: "category:1001:assignments",
                  kind: "category",
                  name: "课程作业",
                  course_id: "1001",
                  category: "assignments",
                  children: [],
                },
              ],
            },
          ],
        },
      ],
    },
  };

  const aiSessionSummary: AIChatSessionSummary = {
    id: "visual-session-1",
    title: "文本分类实验思路",
    model: "deepseek-chat",
    thinking_depth: "standard",
    preset_id: "general",
    created_at: daysFromNow(-1),
    updated_at: daysFromNow(-1),
  };

  const aiSession: AIChatSession = {
    ...aiSessionSummary,
    messages: [
      {
        id: "visual-user-message",
        role: "user",
        content: "如何比较文本分类基线的误差来源？",
        created_at: daysFromNow(-1, 14),
      },
      {
        id: "visual-assistant-message",
        role: "assistant",
        content:
          "可以先固定训练/验证划分，再比较词袋与 TF‑IDF 基线。报告中说明类别分布、宏平均 F1，并抽查误分类样本。",
        reasoning_content: null,
        model: "deepseek-chat",
        trace_id: "visual-trace-1",
        tool_runs: [],
        created_at: daysFromNow(-1, 14),
      },
    ],
    traces: [
      {
        id: "visual-trace-1",
        preset_id: "general",
        status: "completed",
        steps: 1,
        tool_runs: Array.from({ length: 6 }, (_, i) => ({
          tool_name:
            i % 2 ? "read_compiled_knowledge" : "search_compiled_knowledge",
          phase: "model" as const,
          status: "ok" as const,
          arguments_summary: { query: "编译进度与来源核对" },
          result_summary: {
            count: 3,
            preview: {
              version: 1,
              items: [
                {
                  title: "第三章文本表示与分类的课程讲义核对",
                  detail: "2026 秋季学期 · 来源已读取 · 本次查阅 3200 字符",
                },
              ],
              text: "已读取的学习资料包含词袋与 TF-IDF 定义、评价指标及本周实验要求。请按来源核对报告。",
            },
          },
          progress_text: "读取对应课件并核对本周任务",
          duration_ms: 312,
        })),
        created_at: daysFromNow(-1, 14),
      },
    ],
  };

  const backupStatus: BackupStatus = {
    status: "idle",
    available: true,
    availability_message: null,
    counts: {
      canvas: 18,
      mail: 4,
      ready: 19,
      cloud_only: 2,
      missing_local: 1,
      total: 22,
    },
    progress: null,
    last_result: {
      started_at: daysFromNow(-1, 9),
      finished_at: daysFromNow(-1, 9),
      uploaded: 3,
      skipped_existing: 16,
      skipped_missing_local: 1,
      local_removed: 0,
      failed: 0,
      failures: [],
    },
  };

  const archiveList: ArchiveListResult = {
    items: [
      {
        id: "visual-archive-entry-1",
        filename: "第 3 周 · 文本表示与分类.pdf",
        original_abs_path: "/product-preview/course-materials/lecture-03.pdf",
        archive_root_snapshot: "/product-preview/archive",
        relative_path: "文本分析与大模型/课件/lecture-03.pdf",
        restore_capability: "original_path",
        source_kind: "canvas",
        status: "archived",
        last_error: null,
        retry_count: 0,
        created_at: daysFromNow(-3),
        updated_at: daysFromNow(-1),
        entry_status: "archived",
        size_bytes: 842_752,
        cloud_path: ["sjtu-learning-assistant", "lecture-03.pdf"],
        archived_at: daysFromNow(-1),
        sha256: "visual-audit-sha256-placeholder",
        version_status: "archived",
        current_version_id: "visual-archive-version-1",
        current_version_number: 1,
      },
    ],
    limit: 25,
    offset: 0,
    total: 1,
    next_cursor: null,
    has_more: false,
  };

  const archiveJobs: ArchiveJob[] = [
    {
      id: "visual-archive-job-1",
      idempotency_key: "visual-audit-archive-job-1",
      kind: "archive",
      entry_id: "visual-archive-entry-1",
      version_id: "visual-archive-version-1",
      status: "completed",
      bytes_total: 842_752,
      bytes_done: 842_752,
      conflict_policy: null,
      last_error: null,
      attempt_count: 1,
      created_at: daysFromNow(-1, 16),
      started_at: daysFromNow(-1, 16),
      finished_at: daysFromNow(-1, 16),
      retryable: false,
    },
  ];

  const localProjects: LocalProjectList = {
    items: [
      {
        id: "visual-project-1",
        name: "文本分析课程笔记",
        source_root: "/product-preview/course-materials",
        target_root: "/product-preview/knowledge-vault",
        markdown_files: 24,
        total_bytes: 1_482_000,
        image_references: 7,
        courses: ["文本分析与大模型", "自然语言处理"],
        truncated_courses: false,
        available: true,
        issue: null,
        compile_status: "completed",
        phase_index: 6,
        total_phases: 6,
        last_compiled_at: daysFromNow(-1, 17),
        compile_error: null,
        created_at: daysFromNow(-12),
        updated_at: daysFromNow(-1, 17),
      },
    ],
  };

  const knowledgeTask: KnowledgeCompilerTask = {
    status: "completed",
    task_id: "visual-knowledge-task",
    source_name: "课程资料",
    target_name: "学习知识库",
    mode: "full",
    phase_index: 6,
    total_phases: 6,
    current_phase: null,
    progress: { done: 24, total: 24, current_file: null },
    counts: {
      markdown_files: 24,
      processed_files: 24,
      generated_notes: 18,
      warnings: 1,
    },
    warnings: ["1 份扫描版资料未提取到正文。"],
    events: [
      {
        time: daysFromNow(-1, 17),
        level: "success",
        message: "知识库编译完成，已生成 18 篇笔记。",
      },
    ],
    error: null,
    started_at: daysFromNow(-1, 16),
    updated_at: daysFromNow(-1, 17),
    finished_at: daysFromNow(-1, 17),
  };

  const calendar: CalendarResult = {
    month_start: new Date(now.getFullYear(), now.getMonth(), 1).toISOString(),
    month_end: new Date(now.getFullYear(), now.getMonth() + 1, 0).toISOString(),
    month_events: [
      {
        id: "calendar-audit-1",
        title: assignment.name,
        start_at: assignment.due_at,
        end_at: assignment.due_at,
        context_name: "文本分析与大模型",
        context_code: "course_1001",
        workflow_state: "unsubmitted",
        assignment: {
          id: 42,
          name: assignment.name,
          due_at: assignment.due_at,
          created_at: daysFromNow(-4),
          unlock_at: daysFromNow(-3),
          html_url: assignment.html_url,
        },
        html_url: assignment.html_url,
      },
    ],
    upcoming_start: now.toISOString(),
    upcoming_end: daysFromNow(14),
    upcoming_events: [],
  };

  const timetableStatus: TimetableStatus = {
    state: "local",
    provider: "本地课表",
    lastSyncedAt: daysFromNow(-1, 18),
    message: "显示本机导入的课程安排。",
    supportsOAuth: false,
    hasLocalData: true,
  };

  const timetableSchedule: TimetableSchedule = {
    events: [
      {
        id: "timetable-audit-1",
        title: "文本表示与分类",
        courseName: "文本分析与大模型",
        startAt: daysFromNow(1, 9),
        endAt: daysFromNow(1, 10),
        location: "闵行校区 · 教学楼",
        periodLabel: "第 3–4 节",
        eventType: "course",
        source: "product-preview",
        canonicalCourseId: "1001",
      },
    ],
  };

  const media: CourseMediaResult = {
    items: [
      {
        source_id: "visual-video-1",
        name: "课堂仿真：原问题与对偶问题",
        media_kind: "video",
        content_type: "video/mp4",
        size: 630_820,
        source: "video_space",
        course_name: "建模与优化",
        teaching_class: "课堂仿真",
        week_number: 3,
        weekday: 2,
        weekday_label: "周二",
        lesson_number: 1,
        recorded_at: daysFromNow(-3, 14),
        ended_at: new Date(
          new Date(daysFromNow(-3, 14)).getTime() + 30_000,
        ).toISOString(),
        classroom: "本机学习环境 · 课堂仿真",
        duration: 30,
        downloadable: false,
        supports_subtitle: true,
        supports_slides_pdf: true,
        playback: {
          available: true,
          status: "available",
          transport: "fixture",
          action: "play_remote_video",
          source_id: "visual-video-1",
          media_kind: "video",
          content_type: "video/mp4",
          name: "课堂仿真：原问题与对偶问题",
          url: playerFixture,
        },
        subtitles: [],
      },
    ],
    subtitles: [],
    unmatched_subtitles: [],
    counts: { video: 1, audio: 0, subtitle: 0 },
  };

  const gradebook: GradebookResult = {
    course_id: "1001",
    assignments: [
      { id: 42, name: assignment.name, points_possible: 100 },
      { id: 43, name: "课堂练习：特征表示", points_possible: 20 },
    ],
    students: [
      { id: 2001, name: "林同学", login_id: "student-audit-1" },
      { id: 2002, name: "周同学", login_id: "student-audit-2" },
    ],
    submissions: [
      {
        user_id: 2001,
        submissions: [
          {
            assignment_id: 42,
            score: 88,
            grade: "88",
            workflow_state: "graded",
          },
        ],
      },
    ],
    rows: [
      {
        user_id: 2001,
        name: "林同学",
        login_id: "student-audit-1",
        grades: { "42": "88" },
      },
      {
        user_id: 2002,
        name: "周同学",
        login_id: "student-audit-2",
        grades: {},
      },
    ],
    statistics: {},
  };

  const grading: GradingResult = {
    items: [
      {
        id: 9001,
        user_id: 2002,
        user: { id: 2002, name: "周同学", login_id: "student-audit-2" },
        submitted_at: daysFromNow(-1, 20),
        workflow_state: "submitted",
        late: false,
        missing: false,
        score: null,
        grade: null,
        attempt: 1,
        body: "本次实验使用 TF-IDF 与线性分类器作为比较基线。",
        attachments: [],
        submission_comments: [],
      },
    ],
  };

  const overview: OverviewData = {
    courses: 1,
    upcoming_deadlines: 1,
    unread_emails: 1,
    deadlines: [
      {
        source_id: "deadline-audit-1",
        title: assignment.name,
        course: "文本分析与大模型",
        due_at: assignment.due_at,
        unlock_at: assignment.unlock_at,
        published_at: daysFromNow(-4),
        url: assignment.html_url,
        submission_state: "unsubmitted",
      },
    ],
    messages,
  };

  const data = {
    now,
    daysFromNow,
    settings,
    courseCapabilities,
    messages,
    assignment,
    materialTree,
    aiSession,
    aiSessionSummary,
    backupStatus,
    archiveList,
    archiveJobs,
    localProjects,
    knowledgeTask,
    calendar,
    timetableStatus,
    timetableSchedule,
    media,
    gradebook,
    grading,
    overview,
  };
  applyLocalExcerpts(data);
  return data;
}
export type ProductData = ReturnType<typeof createProductData>;
