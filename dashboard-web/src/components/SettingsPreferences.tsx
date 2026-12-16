import type { SettingsStatus } from "@/lib/types";
import "@/v2/settings-preferences.css";
import { useId } from "react";

export type SettingsPreferenceChanges = Partial<
  Pick<
    SettingsStatus,
    | "ai_chat_font_size"
    | "ai_chat_send_shortcut"
    | "ai_reply_language"
    | "ai_attachment_context_budget"
    | "ai_code_line_numbers"
    | "mail_block_external_resources"
  >
>;

function PreferenceChoice({
  label,
  description,
  value,
  choices,
  busy,
  onChange,
}: {
  label: string;
  description?: string;
  value: string;
  choices: { value: string; label: string }[];
  busy: boolean;
  onChange: (value: string) => void;
}) {
  const id = useId();
  return (
    <div className="settings-preference-row">
      <div>
        <strong id={id}>{label}</strong>
        {description && <p>{description}</p>}
      </div>
      <div
        className="settings-preference-choices"
        role="radiogroup"
        aria-labelledby={id}
      >
        {choices.map((choice) => (
          <label
            key={choice.value}
            className={value === choice.value ? "is-selected" : ""}
          >
            <input
              className="sr-only"
              type="radio"
              name={id}
              value={choice.value}
              checked={value === choice.value}
              disabled={busy}
              onChange={() => onChange(choice.value)}
            />
            <span>{choice.label}</span>
          </label>
        ))}
      </div>
    </div>
  );
}

export function GeneralPreferences({
  status,
  busy,
  onChange,
}: {
  status: SettingsStatus;
  busy: boolean;
  onChange: (change: SettingsPreferenceChanges) => void;
}) {
  const mac = !/Win|Linux|Android/i.test(
    navigator.platform || navigator.userAgent,
  );
  return (
    <section
      className="settings-panel settings-preferences"
      aria-labelledby="general-settings-title"
    >
      <div className="section-header">
        <h3 id="general-settings-title">通用</h3>
      </div>
      <PreferenceChoice
        label="对话字号"
        value={status.ai_chat_font_size || "standard"}
        busy={busy}
        choices={[
          { value: "small", label: "小" },
          { value: "standard", label: "默认" },
          { value: "large", label: "大" },
        ]}
        onChange={(value) =>
          onChange({
            ai_chat_font_size: value as SettingsStatus["ai_chat_font_size"],
          })
        }
      />
      <div className="settings-reading-preview" aria-label="对话字号预览">
        <p className="ai-markdown">把课程资料、日程和想法整理在一起。</p>
      </div>
      <PreferenceChoice
        label="发送快捷键"
        description="组合键发送时，按 Enter 可以继续换行。"
        value={status.ai_chat_send_shortcut || "enter"}
        busy={busy}
        choices={[
          { value: "enter", label: "Enter" },
          { value: "cmd_enter", label: mac ? "⌘ + Enter" : "Ctrl + Enter" },
        ]}
        onChange={(value) =>
          onChange({
            ai_chat_send_shortcut:
              value as SettingsStatus["ai_chat_send_shortcut"],
          })
        }
      />
      <label className="settings-preference-row settings-preference-switch">
        <div>
          <strong>代码块行号</strong>
        </div>
        <input
          type="checkbox"
          role="switch"
          aria-label="代码块行号"
          checked={Boolean(status.ai_code_line_numbers)}
          disabled={busy}
          onChange={(event) =>
            onChange({ ai_code_line_numbers: event.target.checked })
          }
        />
      </label>
      <label className="settings-preference-row settings-preference-switch">
        <div>
          <strong>阻止邮件外部资源</strong>
          <p>阻止正文从外部服务器加载图片；邮件附件与内嵌图片可正常查看。</p>
        </div>
        <input
          type="checkbox"
          role="switch"
          aria-label="阻止邮件外部资源"
          checked={status.mail_block_external_resources ?? true}
          disabled={busy}
          onChange={(event) =>
            onChange({ mail_block_external_resources: event.target.checked })
          }
        />
      </label>
    </section>
  );
}

export function AIReplyPreferences({
  status,
  busy,
  onChange,
}: {
  status: SettingsStatus;
  busy: boolean;
  onChange: (change: SettingsPreferenceChanges) => void;
}) {
  return (
    <section
      className="settings-panel settings-preferences"
      aria-labelledby="ai-preferences-title"
    >
      <div className="section-header">
        <h3 id="ai-preferences-title">AI 偏好</h3>
      </div>
      <PreferenceChoice
        label="回复语言"
        value={status.ai_reply_language || "auto"}
        busy={busy}
        choices={[
          { value: "auto", label: "自动" },
          { value: "zh", label: "中文" },
          { value: "en", label: "英文" },
        ]}
        onChange={(value) =>
          onChange({
            ai_reply_language: value as SettingsStatus["ai_reply_language"],
          })
        }
      />
      <PreferenceChoice
        label="附件阅读深度"
        description="为长文分析保留更多上下文，或优先减少请求开销。"
        value={status.ai_attachment_context_budget || "balanced"}
        busy={busy}
        choices={[
          { value: "economy", label: "精简" },
          { value: "balanced", label: "均衡" },
          { value: "deep", label: "深入" },
        ]}
        onChange={(value) =>
          onChange({
            ai_attachment_context_budget:
              value as SettingsStatus["ai_attachment_context_budget"],
          })
        }
      />
    </section>
  );
}
