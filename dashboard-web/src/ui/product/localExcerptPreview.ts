import type { AssignmentItem, MessageItem } from "@/lib/types";
import type { ProductData } from "./fixtures";

export type LocalExcerpts = {
  capturedAt: string;
  source: string;
  profile: string;
  scope: string;
  counts: {
    courses: number;
    assignments: number;
    files: number;
    emails: number;
  };
  courses: { source_id: string; name: string; term_name: string | null }[];
  assignments: {
    name: string;
    due_at: string | null;
    submission_state: string | null;
    course: string;
  }[];
  files: {
    name: string;
    size: number | null;
    download_status: string;
    course: string;
  }[];
  announcements: { title: string; posted_at: string | null; course: string }[];
};
declare global {
  interface Window {
    __SJTU_LOCAL_EXCERPTS__?: LocalExcerpts | null;
  }
}
export function getLocalExcerpts(): LocalExcerpts | null {
  try {
    return (
      window.__SJTU_LOCAL_EXCERPTS__ ||
      window.top?.__SJTU_LOCAL_EXCERPTS__ ||
      null
    );
  } catch {
    return null;
  }
}
// 缓存日期是历史事实，保留UTC时间；不改成演示当天的截止日期。
export function localCacheDate(value: string | null): string | null {
  return value
    ? value.includes("T")
      ? value
      : value.replace(" ", "T") + "Z"
    : null;
}
export function localAssignmentItems(
  template: AssignmentItem,
): AssignmentItem[] {
  return (getLocalExcerpts()?.assignments || []).map((item, index) => ({
    ...template,
    id: String(900001 + index),
    course_id: String(910001 + index),
    name: item.name,
    course_name: item.course,
    description:
      "本机缓存节选：仅展示作业名称、课程、原截止时间与提交状态。未导出要求正文；此演示不会提交作业。",
    due_at: localCacheDate(item.due_at),
    unlock_at: null,
    html_url: null,
    can_submit: false,
    categories: ["all"],
    submission: {
      id: null,
      submission_type: null,
      submitted_at: null,
      attempt: null,
      missing: false,
      late: false,
      score: null,
      grade: null,
      attachments: [],
      ...template.submission,
      workflow_state: item.submission_state || "unknown",
    },
  }));
}
export function applyLocalExcerpts(data: ProductData): void {
  const excerpts = getLocalExcerpts();
  if (!excerpts) return;
  const localMessages: MessageItem[] = excerpts.announcements.map(
    (item, index) => ({
      source_id: "local-announcement-" + index,
      kind: "announcement",
      title: item.title,
      preview: "本机缓存 · 课程公告标题与发布时间节选",
      source_label: item.course,
      occurred_at: localCacheDate(item.posted_at),
      is_unread: false,
      url: null,
    }),
  );
  data.messages.push(...localMessages);
  data.overview.courses = excerpts.counts.courses;
  data.settings.credential_storage_name = "本机数据节选 + 隔离仿真操作";
  data.materialTree.root.children?.push({
    id: "local-cache-term",
    kind: "term",
    name: "本机课程资料节选",
    children: [...new Set(excerpts.files.map((item) => item.course))].map(
      (course, courseIndex) => ({
        id: "local-course-" + courseIndex,
        kind: "course",
        name: course,
        course_id: "local-course-" + courseIndex,
        children: excerpts.files
          .filter((item) => item.course === course)
          .map((item, index) => ({
            id: "local-file-" + courseIndex + "-" + index,
            kind: "file",
            name: item.name,
            source_id: "local-file-" + courseIndex + "-" + index,
            course_id: "local-course-" + courseIndex,
            category: "courseware",
            size: item.size,
            download_status:
              item.download_status === "downloaded"
                ? "downloaded"
                : item.download_status === "failed"
                  ? "failed"
                  : "pending",
            can_open: false,
            can_preview: false,
          })),
      }),
    ),
  });
}
