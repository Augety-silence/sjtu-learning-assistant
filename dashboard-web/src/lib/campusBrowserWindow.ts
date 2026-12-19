import { invoke } from "@/lib/api";
import {
  browserProfilePresentation,
  browserWindowRequested,
  type CampusBrowserCapability,
  setBrowserWindowRequested,
} from "@/lib/campusBrowserPresentation";

export type CampusBrowserMode = "window" | "embedded" | "hidden";
export async function presentCampusBrowser(
  site: string,
  profile: string,
  mode: CampusBrowserMode,
  openSite = false,
) {
  const previous = browserWindowRequested(profile);
  // 先停止所有同账户的侧栏心跳；已发出的请求由原生层按账户展示模式处理。
  if (mode === "window") setBrowserWindowRequested(profile, true);
  try {
    if (openSite) await invoke("campus_web_open", { site, profile });
    const result = await invoke<CampusBrowserCapability>("campus_web_present", {
      site,
      profile,
      mode,
    });
    const presentation = browserProfilePresentation(
      result,
      profile,
      mode === "window" ? "detached" : "embedded",
      false,
    );
    if (presentation === "unavailable")
      throw new Error("当前设备无法切换网页窗口，请重试。");
    setBrowserWindowRequested(profile, presentation === "detached");
    return { result, presentation };
  } catch (error) {
    setBrowserWindowRequested(profile, previous);
    throw error;
  }
}
