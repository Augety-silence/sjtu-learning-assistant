export interface CalendarEventItem {
  id: string;
  title: string;
  courseName: string;
  startAt: string;
  endAt?: string | null;
  allDay?: boolean;
  deadlineAt?: string | null;
  status?: "upcoming" | "submitted" | "graded" | "overdue";
  url?: string | null;
  location?: string | null;
  periodLabel?: string | null;
  eventType?: "assignment" | "course";
  source?: string;
  calendarOrigin?: "local-sync" | "manual";
  canonicalCourseId?: string | null;
  assignmentCourseId?: number | null;
  assignmentId?: number | null;
  publishedAt?: string | null;
  availableAt?: string | null;
}
