import type { BridgeResponse } from "@/lib/api";
import type { ThemeMode } from "@/lib/types";
import { version } from "../../../package.json";
import { createAIPreview } from "./aiPreview";
import { createCampusFacilitiesPreview } from "./campusFacilitiesPreview";
import { createCommunityPreview } from "./communityPreview";
import { slideDataUrl } from "./documentPreview";
import { createDrivePreview } from "./drivePreview";
import { extraProductData } from "./extraProductData";
import { createProductData } from "./fixtures";
import { createGalleryAcademicPreview } from "./galleryAcademicPreview";
import { createGalleryAISettingsPreview } from "./galleryAISettingsPreview";
import { createGalleryAssignmentsPreview } from "./galleryAssignmentsPreview";
import { createGalleryCalendarPreview } from "./galleryCalendarPreview";
import { createGalleryMailPreview } from "./galleryMailPreview";
import { createGalleryResourceReader } from "./galleryResourceReader";
import { createGallerySettingsPreview } from "./gallerySettingsPreview";
import { createGalleryWorkflowPreview } from "./galleryWorkflowPreview";
import { createKnowledgePreview } from "./knowledgePreview";
import { createProductReader } from "./readProductData";

export type PreviewScenario = "ready" | "empty" | "error" | "loading";
export function createPreviewBridge(
  theme: ThemeMode = "light",
  scenario: PreviewScenario = "ready",
) {
  const data = createProductData(theme);
  const aiReader = createAIPreview(
    data,
    typeof window !== "undefined" && window.__SJTU_GALLERY_SCENE__
      ? 3500
      : 1500,
  );
  const resourceReader = createGalleryResourceReader(data),
    workflowReader = createGalleryWorkflowPreview(data);
  const stateReaders = [
    createGallerySettingsPreview(data),
    createGalleryAISettingsPreview(data),
    createGalleryAcademicPreview(data),
    createGalleryAssignmentsPreview(data),
    resourceReader,
    workflowReader,
    createGalleryMailPreview(data),
  ];
  const readers = [
    aiReader,
    createCampusFacilitiesPreview(),
    createCommunityPreview(),
    createGalleryCalendarPreview(
      data,
      typeof window === "undefined" ||
        window.__SJTU_GALLERY_SCENE__?.id !== "product-calendar-connect",
    ),
    createDrivePreview(),
    createKnowledgePreview(),
    createProductReader(data),
  ];
  const campusSites = [
    {
      id: "community",
      label: "水源社区",
      url: "https://shuiyuan.sjtu.edu.cn/",
    },
    { id: "canvas", label: "Canvas", url: "https://oc.sjtu.edu.cn/" },
    { id: "mail", label: "交大邮箱", url: "https://mail.sjtu.edu.cn/" },
    { id: "drive", label: "交大云盘", url: "https://pan.sjtu.edu.cn/" },
    { id: "questionnaire", label: "交大问卷", url: "https://wj.sjtu.edu.cn/" },
    {
      id: "library",
      label: "图书馆馆藏",
      url: "https://86sjt-primo.hosted.exlibrisgroup.com.cn/primo-explore/search?vid=book",
    },
    {
      id: "library_seat",
      label: "图书馆选座",
      url: "https://libseat.sjtu.edu.cn/",
    },
    {
      id: "library_space",
      label: "图书馆空间",
      url: "https://libspace.sjtu.edu.cn/",
    },
    {
      id: "meeting",
      label: "学生中心会议室",
      url: "https://scseat.sjtu.edu.cn/",
    },
    { id: "portal", label: "交我办", url: "https://my.sjtu.edu.cn/" },
    { id: "web", label: "学校申请表", url: "https://form.sjtu.edu.cn/" },
  ];
  const campusStates = new Map<
    string,
    {
      profile: string;
      site: string;
      phase: string;
      host: string;
      url: string;
      display_url: string;
      auth: string;
      placement?: "detached" | "embedded" | "hidden";
      surface_mode?: "window" | "embedded" | "hidden";
    }
  >();
  const campusHistory = new Map<string, { urls: string[]; index: number }>();
  let accessMode = "full";
  const campusView = (payload: Record<string, unknown>) => {
    if (typeof document === "undefined") return;
    const viewport = document.querySelector(
      ".campus-login-viewport,.ai-browser-viewport",
    );
    if (!viewport) return;
    viewport.querySelector(".preview-campus-document")?.remove();
    if (payload.visible === false) return;
    const state = campusStates.get(String(payload.profile || "default"));
    if (state?.surface_mode === "window") return;
    const card = document.createElement("section");
    card.className = "preview-campus-document";
    card.setAttribute("role", "document");
    card.style.cssText =
      "padding:24px;min-height:180px;overflow-wrap:anywhere;line-height:1.7;background:var(--surface,#fff);border-radius:12px";
    const title = document.createElement("h2");
    title.textContent =
      "仿真来源预览 · " +
      (campusSites.find((item) => item.id === state?.site)?.label ||
        "校园网页");
    const url = document.createElement("p");
    url.textContent = state?.url || "尚未选择来源";
    const note = document.createElement("p");
    note.textContent =
      "已在演示中打开此来源地址。此页显示跳转结果与原文入口，不代表已经联网读取正文或完成真实登录。可使用顶部返回继续阅读。";
    card.append(title, url, note);
    viewport.append(card);
  };
  const campusNavigate = (payload: Record<string, unknown>) => {
    const profile = String(payload.profile || "default");
    const site = String(payload.site || "community");
    const selected = campusSites.find((item) => item.id === site);
    if (!selected) throw new Error("演示未提供此校园平台");
    const previous = campusStates.get(profile);
    const history = campusHistory.get(profile) || { urls: [], index: -1 };
    const action = String(payload.action || "url");
    let url: string;
    if (action === "back" || action === "forward") {
      history.index = Math.max(
        0,
        Math.min(
          history.urls.length - 1,
          history.index + (action === "back" ? -1 : 1),
        ),
      );
      url = history.urls[history.index] || previous?.url || selected.url;
    } else if (action === "reload") {
      url = previous?.url || selected.url;
    } else if (action === "url") {
      const source = new URL(String(payload.url || selected.url));
      if (
        source.protocol !== "https:" ||
        source.username ||
        source.password ||
        !campusSites.some(
          (item) => new URL(item.url).hostname === source.hostname,
        )
      )
        throw new Error("演示来源只支持已列出的校园 HTTPS 地址");
      url = source.href;
      history.urls = history.urls.slice(0, history.index + 1);
      if (history.urls[history.urls.length - 1] !== url) history.urls.push(url);
      history.index = history.urls.length - 1;
    } else throw new Error("演示不支持此导航动作");
    const next = {
      profile,
      site:
        campusSites.find(
          (item) => new URL(item.url).hostname === new URL(url).hostname,
        )?.id || site,
      phase: "loaded",
      host: new URL(url).hostname,
      url,
      display_url: url,
      auth: "unknown",
      placement: previous?.placement ?? ("embedded" as const),
      surface_mode: previous?.surface_mode ?? ("embedded" as const),
    };
    campusHistory.set(profile, history);
    campusStates.set(profile, next);
    campusView({ ...payload, visible: true });
    return next;
  };
  let fileChangeStatus = "pending";
  const calls: string[] = [],
    unsupported = new Set<string>();
  const succeed = <T>(value: unknown): BridgeResponse<T> => ({
    ok: true,
    data: structuredClone(value) as T,
  });
  const fail = <T>(
    message: string,
    code = "preview_only",
  ): BridgeResponse<T> => ({ ok: false, error: { code, message } });
  return {
    data,
    calls,
    unsupported,
    async invoke<T>(
      action: string,
      payload: Record<string, unknown> = {},
    ): Promise<BridgeResponse<T>> {
      calls.push(action);
      try {
        if (scenario === "loading")
          await new Promise((resolve) => setTimeout(resolve, 1800));
        if (
          scenario === "error" &&
          [
            "overview",
            "messages",
            "message_archive",
            "drive_list",
            "material_tree",
          ].includes(action)
        )
          return fail("演示：数据暂时无法读取，请重试。", "preview_read_error");
        if (
          action === "compiled_knowledge_sources" ||
          (action === "compiled_knowledge_search" && !payload.source_id)
        ) {
          const resource = await resourceReader(action, {
            ...payload,
            offset: 0,
            limit: 100,
          });
          const compiled = await workflowReader(action, {
            ...payload,
            offset: 0,
            limit: 100,
          });
          if (resource && compiled) {
            const first = resource as {
              items: { id: string }[];
              folders?: unknown[];
              issues?: unknown[];
            };
            const second = compiled as typeof first;
            const items = Array.from(
              new Map(
                [...first.items, ...second.items].map((item) => [
                  item.id,
                  item,
                ]),
              ).values(),
            );
            if (action === "compiled_knowledge_sources")
              return succeed({ ...first, items, count: items.length });
            const offset = Math.max(0, Number(payload.offset || 0)),
              limit = Math.max(1, Math.min(100, Number(payload.limit || 20)));
            return succeed({
              ...first,
              items: items.slice(offset, offset + limit),
              count: items.length,
              next_offset:
                offset + limit < items.length ? offset + limit : null,
              folders: [...(first.folders || []), ...(second.folders || [])],
              issues: [...(first.issues || []), ...(second.issues || [])],
            });
          }
        }
        if (action === "academic_export_reveal") {
          const value = await workflowReader(action, payload);
          if (value !== undefined) return succeed(value);
        }
        for (const reader of stateReaders) {
          const value = await reader(action, payload);
          if (value !== undefined) return succeed(value);
        }
        if (action.startsWith("ai_file_change_")) {
          const value = await aiReader(action, payload);
          if (value !== undefined) return succeed(value);
        }
        if (action === "update_status")
          return succeed({
            phase: "idle",
            message: "预览版本 " + version,
            version,
          });
        if (action === "settings_update") {
          const allowed = [
            "theme_mode",
            "ai_reply_language",
            "ai_chat_send_shortcut",
            "ai_auto_open_activity",
            "ai_code_line_numbers",
            "ai_attachment_context_budget",
            "course_markdown_enabled",
            "course_markdown_daily_calls",
          ];
          if (Object.keys(payload).some((key) => !allowed.includes(key)))
            return fail("此设置涉及本机配置；预览仅演示外观与对话设置。");
          Object.assign(data.settings, payload);
          return succeed(data.settings);
        }
        if (action === "messages" || action === "message_archive") {
          const items =
            scenario === "empty"
              ? []
              : data.messages.filter(
                  (item) =>
                    (!payload.kind ||
                      payload.kind === "all" ||
                      item.kind === payload.kind) &&
                    `${item.title} ${item.preview || ""}`.includes(
                      String(payload.query || ""),
                    ),
                );
          const offset = Number(payload.offset || 0),
            limit = Number(payload.limit || 60);
          return succeed({
            items: items.slice(offset, offset + limit),
            total: items.length,
            unread: items.filter((item) => item.is_unread).length,
            next_offset: offset + limit < items.length ? offset + limit : null,
          });
        }
        if (action === "message_mark_read") {
          let updated = 0;
          for (const item of data.messages)
            if (
              (!payload.kind ||
                payload.kind === "all" ||
                payload.kind === item.kind) &&
              (!payload.ids ||
                (payload.ids as string[]).includes(item.source_id)) &&
              item.is_unread
            ) {
              item.is_unread = false;
              updated++;
            }
          return succeed({ updated });
        }
        if (action === "sync_trigger")
          return succeed({ status: "idle", message: "演示数据已刷新" });
        if (action === "video_slides_metadata")
          return succeed({
            status: "ready",
            message: "已加载合成课件。",
            pages: [{ index: 0, time_ms: 0 }],
          });
        if (action === "video_slide_image")
          return succeed({ data_url: slideDataUrl });
        if (action === "transcript_learning_segments")
          return succeed({ items: [], status: "empty" });
        if (
          action === "transcript_playback_prepare" ||
          action === "transcript_playback_update"
        )
          return succeed({ status: "ready", jobs: [] });
        if (action === "school_model_status" || action === "school_model_check")
          return succeed({
            phase: "not_applied",
            stage: "done",
            applied: false,
            has_key: false,
            saved: false,
            active: false,
            text_verified: false,
            records: [],
            message:
              "仿真：未查询到已批准申请；可能仍在审批或未匹配。本页不会提交申请或签发密钥。",
          });
        if (action === "school_model_import")
          return fail("仿真未核实获批申请，不能导入或冒充模型连接通过。");
        if (action === "canvas_web_connect") {
          campusNavigate({
            site: "canvas",
            profile: "default",
            url: "https://oc.sjtu.edu.cn/",
          });
          return succeed({
            status: "needs_login",
            site: "canvas",
            preview: true,
          });
        }
        if (action === "campus_web_status")
          return succeed({
            supported: true,
            profiles: [
              { id: "default", label: "默认账户" },
              { id: "secondary", label: "备用账户" },
            ],
            sites: campusSites,
            states: Array.from(campusStates.values()),
            access_mode: accessMode,
            platform_scope: "仅预览校内网页入口；不建立真实登录会话",
          });
        if (action === "campus_web_open" || action === "campus_web_navigate")
          return succeed(campusNavigate(payload));
        if (action === "campus_web_present") {
          const profile = String(payload.profile || "default");
          const current = campusStates.get(profile);
          if (!current) return fail("请先打开校内网页。");
          if (!["window", "embedded", "hidden"].includes(String(payload.mode)))
            return fail("网页展示模式不可用。");
          const mode = payload.mode as "window" | "embedded" | "hidden";
          campusStates.set(profile, {
            ...current,
            surface_mode: mode,
            placement: mode === "window" ? "detached" : mode,
          });
          campusView({ profile, visible: mode === "embedded" });
          return succeed({
            supported: true,
            presentation: mode === "window" ? "detached" : "embedded",
            states: Array.from(campusStates.values()),
            preview: true,
          });
        }
        if (action === "campus_web_mount") {
          campusView(payload);
          return succeed({ mounted: payload.visible !== false, preview: true });
        }
        if (action === "campus_web_access") {
          if (payload.mode !== "full" && payload.mode !== "confirm")
            return fail("演示权限模式不可用");
          accessMode = payload.mode;
          return succeed({ access_mode: accessMode, preview: true });
        }
        if (action === "campus_sso_status")
          return succeed({
            configured: true,
            authorized: true,
            connected: true,
            mail_account: "student@example.invalid",
            mail_connected: true,
            cloud_connected: true,
            state: "connected",
          });
        if (action === "jaccount_status")
          return succeed({
            configured: true,
            authorized: true,
            client_id: "preview-client",
            redirect_uri: "https://example.invalid/callback",
            requested_scopes: ["profile", "lessons"],
            client_validated: true,
            last_ablation: null,
            profile: { name: "演示同学" },
            capabilities: {},
            state: "authorized",
          });
        if (
          action === "ai_file_change_get" ||
          action === "ai_file_change_apply" ||
          action === "ai_file_change_reject"
        ) {
          if (action.endsWith("apply")) fileChangeStatus = "applied";
          if (action.endsWith("reject")) fileChangeStatus = "rejected";
          const base = readers[readers.length - 1](
            "ai_file_change_get",
            payload,
          ) as Record<string, unknown>;
          return succeed({ ...base, status: fileChangeStatus });
        }
        if (action === "ai_file_change_preview")
          return succeed({
            kind: "text",
            name: "学习笔记.md",
            text: "# 学习笔记\n\n词袋与 TF-IDF 模型对比。",
          });
        for (const reader of readers) {
          let value = await reader(action, payload);
          if (value === undefined) continue;
          if (scenario === "empty" && action === "overview")
            value = {
              ...data.overview,
              messages: [],
              deadlines: [],
              upcoming_deadlines: 0,
              unread_emails: 0,
            };
          return succeed(value);
        }
        const extra = extraProductData(action);
        if (extra !== undefined) return succeed(extra);
        unsupported.add(action);
        return fail(
          `组件库预览尚未模拟「${action}」。请在桌面应用中执行此操作。`,
        );
      } catch (error) {
        return fail(error instanceof Error ? error.message : "演示操作失败");
      }
    },
  };
}
