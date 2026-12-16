export type CampusBrowserState = {
  profile?: string;
  phase?: string;
};

export function campusBrowserPhase(value: unknown, profile: string) {
  if (!value || typeof value !== "object") return undefined;
  const states = (value as { states?: unknown }).states;
  if (!Array.isArray(states)) return undefined;
  const state = states.find(
    (row): row is CampusBrowserState =>
      row !== null && typeof row === "object" && row.profile === profile,
  );
  return typeof state?.phase === "string" ? state.phase : undefined;
}

export function campusBrowserFailure(value: unknown, profile: string) {
  const phase = campusBrowserPhase(value, profile);
  if (phase === "failed")
    return "应用内校园网页启动或加载失败，请重新打开官方页面。";
  if (phase === "closed") return "应用内校园网页已关闭，请重新打开官方页面。";
  if (phase === "blocked") return "官方网页导航被阻止，请重新打开官方页面。";
  return null;
}
