import type {
  AIWorkspaceStatus,
  SettingsStatus,
  UpdateCheckResult,
} from "@/lib/types";
import { version } from "../../../package.json";
import type { ProductData } from "./fixtures";

export const gallerySettingsMessage =
  "演示配置仅保存在当前 HTML 内存中；不修改真实配置、登录或系统钥匙串。";
const booleans = new Set([
  "auto_download_current_term",
  "course_markdown_enabled",
  "organize_by_category",
  "ai_enabled",
  "ai_auto_open_activity",
  "ai_code_line_numbers",
  "mail_block_external_resources",
]);
const choices: Record<string, readonly string[]> = {
  ai_chat_send_shortcut: ["enter", "cmd_enter"],
  ai_chat_font_size: ["small", "standard", "large"],
  ai_reply_language: ["auto", "zh", "en"],
  ai_attachment_context_budget: ["economy", "balanced", "deep"],
  asr_provider: ["siliconflow", "sjtu"],
  theme_mode: ["light", "dark", "system", "aime"],
};
const strings = new Set([
  "mail_account",
  "ai_base_url",
  "ai_model",
  "asr_endpoint",
  "asr_model",
]);
const credentialFlags = {
  canvas: "canvas_token_saved",
  mail: "mail_password_saved",
  cloud: "cloud_token_saved",
  ai: "ai_key_saved",
  asr: "asr_key_saved",
} as const;

function validateChanges(payload: Record<string, unknown>) {
  const validated: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(payload)) {
    if (booleans.has(key)) {
      if (typeof value !== "boolean") throw new Error(`${key}须为开关值`);
      validated[key] = value;
    } else if (choices[key]) {
      if (typeof value !== "string" || !choices[key].includes(value))
        throw new Error(`${key}选项无效，请重新选择`);
      validated[key] = value;
    } else if (strings.has(key)) {
      if (
        typeof value !== "string" ||
        value.length > 2048 ||
        (key !== "mail_account" && !value.trim())
      )
        throw new Error(`${key}不能为空或超出长度限制`);
      const text = value.trim();
      if (key === "ai_base_url" || key === "asr_endpoint") {
        let url: URL;
        try {
          url = new URL(text);
        } catch {
          throw new Error(`${key}须为有效 HTTP 或 HTTPS 地址`);
        }
        if (
          !["http:", "https:"].includes(url.protocol) ||
          url.username ||
          url.password
        )
          throw new Error(`${key}须为不含账户信息的 HTTP 或 HTTPS 地址`);
      }
      validated[key] = text;
    } else if (key === "course_markdown_daily_calls") {
      if (
        typeof value !== "number" ||
        !Number.isInteger(value) ||
        value < 0 ||
        value > 100000
      )
        throw new Error("每日调用上限须为0至100000的整数");
      validated[key] = value;
    } else if (key === "canvas_skipped_course_ids") {
      if (
        !Array.isArray(value) ||
        value.length > 1000 ||
        value.some(
          (id) => typeof id !== "string" || !id.trim() || id.length > 200,
        )
      )
        throw new Error("课程排除列表须为有效课程编号");
      validated[key] = [...new Set(value)];
    } else throw new Error(`演示不支持设置字段：${key}`);
  }
  return validated;
}

/** 一个实例对应一次 HTML 会话；所有写操作仅改变此实例内存。 */
export function createGallerySettingsPreview(data: ProductData) {
  Object.assign(data.settings, {
    ai_chat_font_size: data.settings.ai_chat_font_size ?? "standard",
    mail_block_external_resources:
      data.settings.mail_block_external_resources ?? true,
    asr_provider: data.settings.asr_provider ?? "siliconflow",
    asr_endpoint:
      data.settings.asr_endpoint ??
      "https://api.siliconflow.cn/v1/audio/transcriptions",
    asr_model: data.settings.asr_model ?? "XingChenAGI/XingChenASR-V3.2-Ultra",
    asr_key_saved: data.settings.asr_key_saved ?? false,
    credential_storage_name: "演示内存（仅保留保存标志，不保留明文凭据）",
    unified_keychain: {
      supported: true,
      state: "not_initialized",
      pending: 0,
      message: "演示钥匙串尚未授权，仅在 HTML 内存中模拟。",
    },
  });
  const settings = () =>
    structuredClone({
      ...data.settings,
      preview: true,
      preview_message: gallerySettingsMessage,
    });
  let workspace: AIWorkspaceStatus = {
    configured: true,
    available: true,
    name: "演示学习工作区",
    path: "/演示工作区/本机资料节选",
    reason: null,
  };
  const workspaceStatus = (cancelled = false) =>
    structuredClone({
      ...workspace,
      ...(cancelled ? { cancelled: true } : {}),
      preview: true,
      preview_message: gallerySettingsMessage,
    });
  const credentialKind = (payload: Record<string, unknown>) => {
    if (
      typeof payload.kind !== "string" ||
      !Object.hasOwn(credentialFlags, payload.kind)
    )
      throw new Error("演示凭据类型无效");
    return payload.kind as keyof typeof credentialFlags;
  };
  const idleUpdate = () => ({
    phase: "idle",
    message: "演示更新检查已完成；仅展示当前版本，不下载或安装。",
    version,
    preview: true,
  });

  return (action: string, payload: Record<string, unknown> = {}): unknown => {
    switch (action) {
      case "settings_status":
        return settings();
      case "settings_update": {
        const validated = validateChanges(payload);
        Object.assign(data.settings, validated);
        return settings();
      }
      case "settings_credential_save": {
        const kind = credentialKind(payload);
        if (typeof payload.value !== "string" || !payload.value.trim())
          throw new Error("请填写演示凭据；仅保留保存标志");
        if (kind === "mail") {
          if (typeof payload.account !== "string" || !payload.account.trim())
            throw new Error("请填写演示邮箱账户");
          data.settings.mail_account = payload.account.trim();
        }
        data.settings[credentialFlags[kind]] = true;
        return settings();
      }
      case "settings_credential_delete": {
        const kind = credentialKind(payload);
        data.settings[credentialFlags[kind]] = false;
        return settings();
      }
      case "settings_ai_test":
        if (!data.settings.ai_enabled)
          throw new Error("演示 AI 已关闭，请先开启 AI");
        if (!data.settings.ai_key_saved)
          throw new Error("演示 AI 未保存密钥，请先保存演示凭据后重试");
        return {
          ok: true,
          model: data.settings.ai_model,
          category: "HTML 内存仿真连接检查",
          preview: true,
          message: "仿真连接检查通过；未调用真实模型。",
        };
      case "speech_provider_status":
        return {
          provider: "sjtu",
          connected: true,
          preview: true,
          message: "仿真交大转录连接可用；未读取或更改真实登录态。",
        };
      case "settings_asr_transcribe":
        if (payload.cancelled === true)
          return { cancelled: true, preview: true };
        if (
          data.settings.asr_provider !== "sjtu" &&
          !data.settings.asr_key_saved
        )
          throw new Error("演示语音服务未保存密钥，请先保存演示凭据");
        return {
          ok: true,
          model: data.settings.asr_model,
          text: "【仿真转写结果】先阅读本机课件节选，再整理课程问题与本周学习日程。此文字为演示样例，未选择或上传真实音频。",
          preview: true,
        };
      case "settings_pick_archive_root":
        if (payload.cancelled !== true)
          Object.assign(data.settings, {
            archive_root: "/演示归档/本机资料节选",
            archive_root_ready: true,
          });
        return {
          cancelled: payload.cancelled === true,
          settings: settings(),
          preview: true,
          message: gallerySettingsMessage,
        };
      case "ai_workspace_status":
        return workspaceStatus();
      case "ai_workspace_pick":
        if (payload.cancelled === true) return workspaceStatus(true);
        workspace = {
          configured: true,
          available: true,
          name: "演示学习工作区",
          path: "/演示工作区/本机资料节选",
          reason: null,
        };
        return workspaceStatus();
      case "ai_workspace_clear":
        workspace = {
          configured: false,
          available: false,
          name: null,
          path: null,
          reason: "演示工作区已清除，可重新选择。",
        };
        return workspaceStatus();
      case "settings_keychain_authorize":
        data.settings.unified_keychain = {
          supported: true,
          state: "ready",
          pending: 0,
          message: "演示钥匙串授权成功；仅模拟状态，未访问系统钥匙串。",
        };
        return settings();
      case "update_status":
      case "update_cancel":
        return idleUpdate();
      case "update_discover": {
        if (Object.keys(payload).length)
          throw new Error("演示版本发现不接受参数");
        const checked = Date.now();
        return {
          current_version: version,
          latest_version: version,
          update_available: false,
          automatic_install: false,
          download_plan: null,
          discovery: {
            checked_at: new Date(checked).toISOString(),
            last_success_at: new Date(checked).toISOString(),
            next_check_at: new Date(checked + 4 * 60 * 60 * 1000).toISOString(),
            cached: false,
            stale: false,
            error: null,
          },
          preview: true,
          message:
            "演示只读版本发现；时间元数据仅存在于本次响应，未联网或安装。",
        } satisfies UpdateCheckResult;
      }
      case "update":
        return {
          current_version: version,
          latest_version: version,
          update_available: false,
          automatic_install: false,
          installation: idleUpdate(),
          preview: true,
          message: "演示更新检查结果；未联网核验真实最新版本。",
        };
      default:
        return undefined;
    }
  };
}
