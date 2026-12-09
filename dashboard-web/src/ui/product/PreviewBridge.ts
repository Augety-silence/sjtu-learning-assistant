import type { BridgeResponse } from "@/lib/api";
import type { ThemeMode } from "@/lib/types";
import { version } from "../../../package.json";
import { createAIPreview } from "./aiPreview";
import { createCalendarPreview } from "./calendarPreview";
import { createCommunityPreview } from "./communityPreview";
import { slideDataUrl } from "./documentPreview";
import { createDrivePreview } from "./drivePreview";
import { extraProductData } from "./extraProductData";
import { createProductData } from "./fixtures";
import { createKnowledgePreview } from "./knowledgePreview";
import { createProductReader } from "./readProductData";

export type PreviewScenario = "ready" | "empty" | "error" | "loading";
export function createPreviewBridge(
  theme: ThemeMode = "light",
  scenario: PreviewScenario = "ready",
) {
  const data = createProductData(theme);
  const readers = [
    createAIPreview(data),
    createCommunityPreview(),
    createCalendarPreview(data),
    createDrivePreview(),
    createKnowledgePreview(),
    createProductReader(data),
  ];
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
        if (action === "campus_web_status")
          return succeed({
            supported: true,
            profiles: [
              { id: "default", label: "默认账户" },
              { id: "secondary", label: "备用账户" },
            ],
            sites: [
              {
                id: "community",
                label: "水源社区",
                url: "https://shuiyuan.sjtu.edu.cn/",
              },
              { id: "canvas", label: "Canvas", url: "https://oc.sjtu.edu.cn" },
              {
                id: "mail",
                label: "交大邮箱",
                url: "https://mail.sjtu.edu.cn",
              },
              {
                id: "drive",
                label: "交大云盘",
                url: "https://pan.sjtu.edu.cn",
              },
              {
                id: "questionnaire",
                label: "交大问卷",
                url: "https://wj.sjtu.edu.cn",
              },
            ],
            states: [],
            platform_scope: "仅预览校内网页入口",
          });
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
          let value = reader(action, payload);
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
