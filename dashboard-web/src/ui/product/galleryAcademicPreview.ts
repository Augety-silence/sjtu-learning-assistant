import type {
  ExportResult,
  GradingSubmissionDto,
  MaterialMoveResult,
  MaterialNode,
  RosterMemberDto,
  TimetableEvent,
  TimetableImportCommit,
  TimetableImportPreview,
} from "@/lib/types";
import { personalCalendarICS } from "@/v2/calendarExport";
import { createCalendarPreview } from "./calendarPreview";
import type { ProductData } from "./fixtures";

const copy = <T>(value: T): T => structuredClone(value);
const csvCell = (value: unknown) => {
  let text = String(value ?? "");
  if (/^[=+\-@]/.test(text)) text = "'" + text;
  return '"' + text.replaceAll('"', '""') + '"';
};
function dataUrl(content: string, mime: string) {
  const bytes = new TextEncoder().encode(content);
  return (
    "data:" +
    mime +
    ";base64," +
    btoa(Array.from(bytes, (byte) => String.fromCharCode(byte)).join(""))
  );
}
function sendExport(name: string, mime: string, content: string) {
  const url = dataUrl(content, mime);
  if (typeof window !== "undefined")
    window.dispatchEvent(
      new CustomEvent("sjtu-gallery-artwork-export", {
        detail: { name, mime, data_url: url },
      }),
    );
  return url;
}

/** 使用既有ICS序列化器产生可下载、可再次导入的合成课表。 */
export function galleryTimetableSample(data: ProductData) {
  return personalCalendarICS(
    [
      {
        id: "gallery-timetable-modeling",
        personal: true,
        title: "建模与优化 · 合成课表练习",
        courseName: "建模与优化",
        startAt: data.daysFromNow(1, 14),
        endAt: data.daysFromNow(1, 16),
        location: "东上院 201 · 仿真地点",
        description: "合成课表课程：建模与优化",
      },
      {
        id: "gallery-timetable-database",
        personal: true,
        title: "数据库原理 · 合成课表练习",
        courseName: "数据库原理与系统",
        startAt: data.daysFromNow(2, 10),
        endAt: data.daysFromNow(2, 12),
        location: "东中院 302 · 仿真地点",
        description: "合成课表课程：数据库原理与系统",
      },
    ],
    data.now,
  );
}

function parseTimetableICS(content: string): TimetableEvent[] {
  if (content.length > 200000 || !content.includes("BEGIN:VCALENDAR"))
    throw new Error("课表ICS内容无效或过大，请重新选择合成示例。");
  const lines = content.replace(/\r?\n[ \t]/g, "").split(/\r?\n/);
  const unescape = (text: string) =>
    text.replace(/\\([nN,;\\])/g, (_, value) =>
      value.toLowerCase() === "n" ? "\n" : value,
    );
  const timestamp = (text: string) => {
    const match = text.match(/^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z$/);
    if (!match)
      throw new Error("演示课表仅支持UTC时间的独立课程，请使用内置ICS示例。");
    const value = `${match[1]}-${match[2]}-${match[3]}T${match[4]}:${match[5]}:${match[6]}.000Z`;
    const date = new Date(value);
    if (!Number.isFinite(date.getTime()) || date.toISOString() !== value)
      throw new Error("课表日期无效，请修正后重试。");
    return value;
  };
  const events: TimetableEvent[] = [];
  let fields: Record<string, string> | null = null;
  for (const line of lines) {
    if (line === "BEGIN:VEVENT") {
      if (fields) throw new Error("课表事件结构无效。");
      fields = {};
    } else if (line === "END:VEVENT") {
      if (!fields?.UID || !fields.SUMMARY || !fields.DTSTART)
        throw new Error("课表事件缺少标识、标题或开始时间。");
      const startAt = timestamp(fields.DTSTART);
      const endAt = fields.DTEND
        ? timestamp(fields.DTEND)
        : new Date(new Date(startAt).getTime() + 3600000).toISOString();
      if (new Date(endAt) <= new Date(startAt))
        throw new Error("课表结束时间须晚于开始时间。");
      const id = "gallery-ics:" + fields.UID;
      if (events.some((item) => item.id === id))
        throw new Error("课表事件标识重复。");
      events.push({
        id,
        title: unescape(fields.SUMMARY),
        courseName:
          unescape(fields.DESCRIPTION || "").replace(/^合成课表课程：/, "") ||
          unescape(fields.SUMMARY),
        startAt,
        endAt,
        location: fields.LOCATION ? unescape(fields.LOCATION) : null,
        periodLabel: "ICS导入 · 隔离演示",
        eventType: "course",
        source: "gallery-ics",
        canonicalCourseId: null,
      });
      fields = null;
    } else if (fields) {
      const colon = line.indexOf(":");
      if (colon < 0) continue;
      const key = line.slice(0, colon);
      if (
        key === "RRULE" ||
        key.startsWith("DTSTART;") ||
        key.startsWith("DTEND;")
      )
        throw new Error("该演示不展开重复课程或本地时区，请使用内置ICS示例。");
      fields[key] = line.slice(colon + 1);
    }
  }
  if (
    fields ||
    !events.length ||
    events.length > 128 ||
    !lines.includes("END:VCALENDAR")
  )
    throw new Error("课表没有完整可导入的课程事件。");
  return events;
}

/** 所有写操作仅修改生产App夹具内存；本机local-*资料与真实课程不进入写路径。 */
export function createGalleryAcademicPreview(data: ProductData) {
  const calendar = createCalendarPreview(data);
  const courseId = String(data.gradebook.course_id);
  const nodes = new Map<string, MaterialNode>();
  const origins = new Map<
    string,
    {
      parent: MaterialNode;
      category: string | undefined;
      path: string | null | undefined;
    }
  >();
  const visit = (node: MaterialNode, parent?: MaterialNode) => {
    nodes.set(node.id, node);
    if (
      parent &&
      node.kind === "file" &&
      node.source_id?.startsWith("audit-") &&
      node.course_id === courseId
    )
      origins.set(node.source_id, {
        parent,
        category: node.category,
        path: node.local_path,
      });
    for (const child of node.children || []) visit(child, node);
  };
  visit(data.materialTree.root);
  const requireCourse = (payload: Record<string, unknown>) => {
    if (String(payload.course_id) !== courseId || courseId !== "1001")
      throw new Error("本次教学演示仅操作合成课程1001，不修改真实课程。");
  };
  const submissions = new Map<string, GradingSubmissionDto[]>();
  for (const assignment of data.gradebook.assignments) {
    const items =
      String(assignment.id) === String(data.assignment.id)
        ? copy(data.grading.items)
        : [];
    for (const student of data.gradebook.students) {
      if (items.some((item) => String(item.user_id) === String(student.id)))
        continue;
      const prior = data.gradebook.submissions
        .find((group) => String(group.user_id) === String(student.id))
        ?.submissions?.find(
          (item) => String(item.assignment_id) === String(assignment.id),
        );
      items.push({
        id: `gallery-submission-${assignment.id}-${student.id}`,
        user_id: student.id,
        user: copy(student),
        ...copy(prior || {}),
        workflow_state: prior?.workflow_state || "unsubmitted",
        attachments: [],
        submission_comments: [],
      });
    }
    submissions.set(String(assignment.id), items);
  }
  const gradingItems = (payload: Record<string, unknown>) => {
    requireCourse(payload);
    const items = submissions.get(String(payload.assignment_id));
    if (!items) throw new Error("合成作业不存在，请重新选择课程作业。");
    return items;
  };
  const roster: RosterMemberDto[] = data.gradebook.students.map((student) => ({
    ...copy(student),
    academic_roles: ["学生"],
    email: String(student.login_id || "student") + "@example.invalid",
    created_at: data.daysFromNow(-30),
    enrollments: [{ course_section_id: "文本分析与大模型 01 班" }],
  }));
  const exports = new Map<string, { mime: string; content: string }>();
  const exportCSV = (
    filename: string,
    rows: unknown[][],
  ): ExportResult & { message: string } => {
    const mime = "text/csv;charset=utf-8";
    const content =
      "\uFEFF" +
      rows.map((row) => row.map(csvCell).join(",")).join("\r\n") +
      "\r\n";
    exports.set(filename, { mime, content });
    sendExport(filename, mime, content);
    return {
      filename,
      content_type: mime,
      row_count: rows.length - 1,
      status: "created",
      reveal_token: filename,
      message: "已生成合成CSV并发起浏览器下载。",
    };
  };
  const previews = new Map<string, TimetableEvent[]>();
  const committed = new Set<string>();
  const previewICS = (content: string): TimetableImportPreview => {
    const events = parseTimetableICS(content),
      previewId = crypto.randomUUID();
    if (previews.size >= 8) {
      const oldest = previews.keys().next().value;
      if (oldest) {
        previews.delete(oldest);
        committed.delete(oldest);
      }
    }
    previews.set(previewId, events);
    return {
      previewId,
      format: "ics",
      courses: [...new Set(events.map((event) => event.courseName))].map(
        (name) => ({
          name,
          sessions: events.filter((event) => event.courseName === name).length,
        }),
      ),
      sessions: events.length,
      warnings: ["合成课表示例：导入仅保存在当前演示内存。"],
    };
  };
  const commitICS = (previewId: string): TimetableImportCommit => {
    const events = previews.get(previewId);
    if (!events) throw new Error("课表预览已过期或不存在，请重新预览后导入。");
    if (committed.has(previewId))
      return {
        status: "unchanged",
        importedCourses: 0,
        importedSessions: 0,
        updatedSessions: 0,
      };
    let importedSessions = 0,
      updatedSessions = 0;
    for (const event of events) {
      const index = data.timetableSchedule.events.findIndex(
        (item) => item.id === event.id,
      );
      if (index < 0) {
        data.timetableSchedule.events.push(copy(event));
        importedSessions++;
      } else if (
        JSON.stringify(data.timetableSchedule.events[index]) !==
        JSON.stringify(event)
      ) {
        data.timetableSchedule.events[index] = copy(event);
        updatedSessions++;
      }
    }
    committed.add(previewId);
    Object.assign(data.timetableStatus, {
      state: "local",
      provider: "ICS · 隔离演示",
      hasLocalData: true,
      lastSyncedAt: new Date().toISOString(),
      message: "合成ICS课表已导入演示内存，可在日程页回读。",
    });
    return {
      status: importedSessions || updatedSessions ? "imported" : "unchanged",
      importedCourses: importedSessions
        ? new Set(events.map((event) => event.courseName)).size
        : 0,
      importedSessions,
      updatedSessions,
    };
  };
  return function readGalleryAcademic(
    action: string,
    payload: Record<string, unknown> = {},
  ): unknown {
    if (action === "material_move" || action === "material_restore_auto") {
      const sourceId = String(payload.source_id || "");
      if (sourceId.startsWith("local-"))
        throw new Error("本机真实资料只读，演示不会移动或重命名它们。");
      const origin = origins.get(sourceId);
      const source = [...nodes.values()].find(
        (node) => node.source_id === sourceId,
      );
      if (!source || !origin)
        throw new Error("此资料不属于可整理的合成演示资料。");
      const target =
        action === "material_restore_auto"
          ? origin.parent
          : nodes.get(String(payload.target_node_id));
      if (
        !target ||
        target.course_id !== courseId ||
        !["course", "category", "folder"].includes(target.kind) ||
        target.id.startsWith("local-")
      )
        throw new Error("请选择同一合成课程内的有效资料目录。");
      const current = [...nodes.values()].find((node) =>
        node.children?.includes(source),
      );
      if (!current) throw new Error("合成资料当前目录不可用，请重置演示。");
      const unchanged = current === target;
      if (unchanged)
        return {
          source_id: sourceId,
          status: "unchanged",
          local_path: source.local_path || null,
        } satisfies MaterialMoveResult;
      if (!unchanged) {
        current.children?.splice(current.children.indexOf(source), 1);
        (target.children ||= []).push(source);
      }
      source.category =
        action === "material_restore_auto"
          ? origin.category
          : target.category || source.category;
      source.local_path =
        action === "material_restore_auto"
          ? origin.path
          : "/product-preview/organized/" + encodeURIComponent(source.name);
      return {
        source_id: sourceId,
        status: unchanged ? "unchanged" : "moved",
        local_path: source.local_path || null,
      } satisfies MaterialMoveResult;
    }
    if (action === "grading") {
      const items = gradingItems(payload);
      if (payload.student_id === undefined) return { items: copy(items) };
      const item = items.find(
        (entry) => String(entry.user_id) === String(payload.student_id),
      );
      if (!item) throw new Error("合成学生不存在。");
      return copy(item);
    }
    if (action === "grading_update") {
      const items = gradingItems(payload);
      const item = items.find(
        (entry) => String(entry.user_id) === String(payload.student_id),
      );
      if (!item) throw new Error("合成学生不存在。");
      const hasGrade = Object.hasOwn(payload, "grade"),
        hasComment = Object.hasOwn(payload, "comment");
      if (!hasGrade && !hasComment) throw new Error("请输入分数或评语后保存。");
      const grade =
        payload.grade === null || payload.grade === ""
          ? null
          : Number(payload.grade);
      const maximum =
        data.gradebook.assignments.find(
          (assignment) =>
            String(assignment.id) === String(payload.assignment_id),
        )?.points_possible ?? 100;
      if (
        hasGrade &&
        grade !== null &&
        (!Number.isFinite(grade) || grade < 0 || grade > maximum)
      )
        throw new Error(`请输入0至${maximum}的有效分数。`);
      const comment = String(payload.comment || "").trim();
      if (hasComment && (!comment || comment.length > 4000))
        throw new Error("评语须为1至4000字。");
      if (hasGrade) {
        item.score = grade;
        item.grade = grade === null ? null : String(grade);
        item.workflow_state = grade === null ? "submitted" : "graded";
        const studentId = String(item.user_id),
          assignmentId = String(payload.assignment_id);
        const row = data.gradebook.rows.find(
          (entry) => String(entry.user_id) === studentId,
        );
        if (row) {
          row.grades ||= {};
          if (item.grade === null) delete row.grades[assignmentId];
          else row.grades[assignmentId] = item.grade;
        }
        let group = data.gradebook.submissions.find(
          (entry) => String(entry.user_id) === studentId,
        );
        if (!group) {
          group = { user_id: item.user_id, submissions: [] };
          data.gradebook.submissions.push(group);
        }
        group.submissions ||= [];
        const prior = group.submissions.find(
          (entry) => String(entry.assignment_id) === assignmentId,
        );
        const updated = {
          assignment_id: payload.assignment_id as string | number,
          score: item.score,
          grade: item.grade,
          workflow_state: item.workflow_state,
        };
        if (prior) Object.assign(prior, updated);
        else group.submissions.push(updated);
      }
      if (hasComment)
        (item.submission_comments ||= []).push({
          id: crypto.randomUUID(),
          author_name: "演示助教",
          comment,
          created_at: new Date().toISOString(),
        });
      return {
        submission: copy(item),
        grade_verified: hasGrade,
        comment_verified: hasComment,
        recovered_after_uncertain_write: false,
      };
    }
    if (action === "gradebook") {
      requireCourse(payload);
      return copy(data.gradebook);
    }
    if (action === "gradebook_export") {
      requireCourse(payload);
      return exportCSV("SJTU-合成成绩-1001.csv", [
        [
          "学生ID",
          "姓名",
          ...data.gradebook.assignments.map(
            (item) => item.name || String(item.id),
          ),
        ],
        ...data.gradebook.rows.map((row) => [
          row.user_id,
          row.name,
          ...data.gradebook.assignments.map(
            (item) => row.grades?.[String(item.id)] || "",
          ),
        ]),
      ]);
    }
    if (action === "roster" || action === "roster_export") {
      requireCourse(payload);
      const query = String(payload.query || "").toLowerCase();
      const roles = Array.isArray(payload.roles)
        ? payload.roles.map(String)
        : [];
      const items = roster.filter(
        (item) =>
          (!query ||
            `${item.name} ${item.login_id} ${item.email}`
              .toLowerCase()
              .includes(query)) &&
          (!roles.length ||
            roles.includes("student") ||
            roles.includes("学生")),
      );
      if (action === "roster") return { items: copy(items) };
      const ids = Array.isArray(payload.user_ids)
        ? payload.user_ids.map(String)
        : null;
      if (
        ids &&
        (ids.length === 0 ||
          ids.some((id) => !items.some((item) => String(item.id) === id)))
      )
        throw new Error("所选合成成员无效，请重新选择。");
      const selected = ids
        ? items.filter((item) => ids.includes(String(item.id)))
        : items;
      if (!selected.length) throw new Error("当前没有可导出的合成成员。");
      return exportCSV("SJTU-合成课程名单-1001.csv", [
        ["成员ID", "姓名", "学号", "角色"],
        ...selected.map((item) => [item.id, item.name, item.login_id, "学生"]),
      ]);
    }
    if (action === "academic_export_reveal") {
      const token = String(payload.token || ""),
        artifact = exports.get(token);
      if (!artifact) throw new Error("此合成导出不存在或已过期，请重新导出。");
      sendExport(token, artifact.mime, artifact.content);
      return {
        status: "revealed",
        filename: token,
        preview: true,
        message: "已重新发起合成文件的浏览器下载。",
      };
    }
    if (
      action === "timetable_load_bundled_sample" ||
      action === "timetable_preview_local_file"
    ) {
      if (payload.cancelled === true) return { cancelled: true };
      return previewICS(
        typeof payload.content === "string"
          ? payload.content
          : galleryTimetableSample(data),
      );
    }
    if (action === "timetable_commit_preview")
      return commitICS(String(payload.previewId || ""));
    if (action === "timetable_import_ics") {
      if (payload.cancelled === true) return { cancelled: true };
      const preview = previewICS(
        typeof payload.content === "string"
          ? payload.content
          : galleryTimetableSample(data),
      );
      return {
        ...commitICS(preview.previewId),
        format: preview.format,
        warnings: preview.warnings,
      };
    }
    if (action === "timetable_status") return copy(data.timetableStatus);
    if (action === "timetable_schedule") return calendar(action, payload);
    return undefined;
  };
}
