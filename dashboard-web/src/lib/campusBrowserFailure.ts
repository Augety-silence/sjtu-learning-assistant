export type CampusBrowserState = {
  profile?: string;
  phase?: string;
};

export function campusBrowserPhase(
  value: unknown,
  profile: string,
  site?: string,
) {
  if (!value || typeof value !== "object") return undefined;
  const state = campusBrowserContextState(
    value as CampusBrowserCapability,
    profile,
    site,
  );
  return typeof state?.phase === "string" ? state.phase : undefined;
}

export function campusBrowserFailure(
  value: unknown,
  profile: string,
  site?: string,
) {
  const phase = campusBrowserPhase(value, profile, site);
  if (phase === "failed")
    return "应用内校园网页启动或加载失败，请重新打开官方页面。";
  if (phase === "closed") return "应用内校园网页已关闭，请重新打开官方页面。";
  if (phase === "blocked") return "官方网页导航被阻止，请重新打开官方页面。";
  return null;
}

import {
  type CampusBrowserCapability,
  campusBrowserContextState,
} from "@/lib/campusBrowserPresentation";
