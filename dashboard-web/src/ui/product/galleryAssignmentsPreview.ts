import type { AssignmentItem, SubmissionResult } from "@/lib/types";
import type { ProductData } from "./fixtures";
import {
  getGalleryLocalResources,
  getGalleryResource,
} from "./galleryLocalResources";
import { localAssignmentItems } from "./localExcerptPreview";
/** 只有自编作业42可以提交；真实本机作业始终只读。 */
export function createGalleryAssignmentsPreview(data: ProductData) {
  const assignment = data.assignment;
  assignment.submission_types = [
    "online_text_entry",
    "online_url",
    "online_upload",
  ];
  const results = new Map<string, SubmissionResult>();
  const picked = new Set<string>();
  const find = (p: Record<string, unknown>) => {
    if (
      String(p.course_id) !== assignment.course_id ||
      String(p.assignment_id) !== assignment.id
    )
      throw new Error(
        "此作业仅展示本机元数据，不允许演示提交；请选择自编实验报告。",
      );
    return assignment;
  };
  return async (
    action: string,
    p: Record<string, unknown> = {},
  ): Promise<unknown> => {
    if (action === "assignments_list") {
      const items = [assignment, ...localAssignmentItems(assignment)];
      return {
        category: p.category || "all",
        items: items.filter(
          (i) =>
            !p.category ||
            p.category === "all" ||
            i.categories.includes(p.category as never),
        ),
      };
    }
    if (action === "detail") {
      const id = String(p.assignment_id || p.id || p.source_id);
      if (
        id === assignment.id &&
        (!p.course_id || String(p.course_id) === assignment.course_id)
      )
        return assignment;
      const local = localAssignmentItems(assignment).find((i) => i.id === id);
      if (!local) throw new Error("此作业不存在，请返回列表重新选择。");
      return local;
    }
    if (action === "can_submit") {
      const allowed =
        String(p.assignment_id) === assignment.id &&
        String(p.course_id) === assignment.course_id;
      return {
        can_submit: allowed,
        requires_external_submission: false,
        submission_types: allowed ? assignment.submission_types : [],
      };
    }
    if (action === "pick_local_file") {
      const bundle = getGalleryLocalResources();
      if (!bundle?.resources.length)
        throw new Error("本次HTML没有读取实际文件，请重新导出资源。");
      const id = window.__SJTU_GALLERY_PICK_LOCAL_RESOURCE__
        ? await window.__SJTU_GALLERY_PICK_LOCAL_RESOURCE__()
        : bundle.resources[0].id;
      if (!id) return { cancelled: true };
      const file = getGalleryResource(id);
      if (!file) throw new Error("所选本机文件缺失。");
      const path = `/gallery-resources/${file.id}/${file.name}`;
      picked.add(path);
      return { cancelled: false, path, name: file.name, size: file.bytes };
    }
    if (action === "register_local_file")
      throw new Error(
        "演示无法读取拖入文件的本机路径，请用选择本地文件挑选已嵌入资源。",
      );
    if (
      ![
        "submit_text",
        "submit_url",
        "submit_local_file",
        "submit_cloud_file",
        "open_external_assignment",
      ].includes(action)
    )
      return undefined;
    find(p);
    if (action === "open_external_assignment")
      throw new Error("此自编作业在演示内提交，无外部提交入口。");
    if (action === "submit_cloud_file")
      throw new Error("真实云盘提交需要正常软件；演示请选择已嵌入的本机文件。");
    let content = "",
      type = "",
      attachments: SubmissionResult["attachments"] = [];
    if (action === "submit_text") {
      content = String(p.text || "").trim();
      type = "online_text_entry";
      if (!content) throw new Error("文本内容不能为空，请填写报告后重试。");
      if (content.length > 100000)
        throw new Error("演示文本请控制在10万字以内。");
    } else if (action === "submit_url") {
      const url = new URL(String(p.url || ""));
      if (
        !["https:", "http:"].includes(url.protocol) ||
        url.username ||
        url.password
      )
        throw new Error("请输入有效HTTP或HTTPS作业网址。");
      content = url.href;
      type = "online_url";
    } else {
      content = String(p.path || "");
      type = "online_upload";
      if (!picked.has(content))
        throw new Error("请先选择当前HTML已读取的本机文件，再确认提交。");
      attachments = [
        { id: content, name: content.split("/").at(-1) || "附件" },
      ];
    }
    const signature = JSON.stringify([action, content]);
    const existing = results.get(signature);
    if (existing) return existing;
    const attempt = (assignment.submission?.attempt || 0) + 1;
    const result: SubmissionResult = {
      preview: true,
      verified: true,
      status: "submitted",
      message: "仿真提交已验证，仅更新当前HTML内存，未向Canvas发送。",
      submission_type: type,
      submission_id: `gallery-submission-${attempt}`,
      submitted_at: new Date().toISOString(),
      attempt,
      attachments,
      workflow_state: "submitted",
    };
    assignment.submission = {
      ...assignment.submission!,
      id: result.submission_id,
      workflow_state: "submitted",
      submission_type: type,
      submitted_at: result.submitted_at,
      attempt,
      attachments,
    };
    assignment.categories = ["submitted"];
    results.set(signature, result);
    return result;
  };
}
