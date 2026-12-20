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
  const previous = browserWindowRequested(profile, site);
  // 仅暂停当前业务的侧栏心跳，其他已打开业务保持各自展示模式。
  if (mode === "window") setBrowserWindowRequested(profile, true, site);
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
      site,
    );
    if (presentation === "unavailable")
      throw new Error("当前设备无法切换网页窗口，请重试。");
    setBrowserWindowRequested(profile, presentation === "detached", site);
    return { result, presentation };
  } catch (error) {
    setBrowserWindowRequested(profile, previous, site);
    throw error;
  }
}
