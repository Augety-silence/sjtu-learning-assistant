import type { SettingsStatus } from "./types";

export const SETTINGS_CHANGED_EVENT = "sjtu-settings-changed";
export function applyChatDisplay(
  settings: Pick<SettingsStatus, "ai_chat_font_size">,
) {
  if (typeof document === "undefined") return;
  document.documentElement.dataset.chatFontSize =
    settings.ai_chat_font_size || "standard";
}
